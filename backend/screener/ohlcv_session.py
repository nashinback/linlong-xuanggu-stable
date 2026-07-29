"""OHLCV 加载策略：预热复用、盘中刷新、收盘终态、无数据负缓存。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Literal

from core.config import (
    get_intraday_ohlcv_refresh_seconds,
    get_scan_ohlcv_period,
    get_scan_ohlcv_refresh_seconds,
)
from data.market_calendar import (
    candle_last_day_key,
    et_session_day_key,
    expected_latest_us_daily_bar_key,
    is_us_equity_post_close,
    needs_intraday_ohlcv_refresh,
    ohlcv_bars_behind,
    ohlcv_daily_bars_behind,
    ohlcv_weekly_bars_behind,
    needs_daily_bar_finalize_refresh,
)
from data.ohlcv import normalize_interval_range
from db.ohlcv_cache import get_cached_with_meta_full
from db.ohlcv_miss_cache import is_ohlcv_miss

OhlcvLoadPurpose = Literal["warmup", "scan", "chart", "auto"]


def needs_ohlcv_network_fetch(
    candles: list[dict[str, Any]],
    interval: str,
    *,
    purpose: OhlcvLoadPurpose = "auto",
    now: datetime | None = None,
    cache_meta: dict[str, Any] | None = None,
    strict_freshness: bool = False,
) -> bool:
    """
    是否应向数据源拉取/增量合并。
    - 末根落后：必须拉
    - 盘后且末根已对齐：扫描/预热可仅用缓存（收盘终态）
    - 盘中：扫描在缓存较新时可跳过（默认 30 分钟内不重复拉网）；chart/auto 仍按 15 分钟规则刷新
    """
    if not candles:
        return True
    interval_l = (interval or "1d").strip().lower()

    if interval_l == "1wk":
        if ohlcv_weekly_bars_behind(candles, now=now):
            return True
        if purpose in ("chart", "auto"):
            if needs_intraday_ohlcv_refresh(now=now):
                fetched_at = cache_meta.get("fetchedAt") if cache_meta else None
                if fetched_at is not None:
                    try:
                        ref_ts = (now or datetime.now()).timestamp()
                        age = ref_ts - float(fetched_at)
                        if age < get_intraday_ohlcv_refresh_seconds():
                            return False
                    except (TypeError, ValueError):
                        pass
                return True
        return False

    if ohlcv_daily_bars_behind(candles, interval_l, now=now):
        return True

    if needs_daily_bar_finalize_refresh(candles, cache_meta, now=now):
        return True

    if purpose == "warmup":
        return False

    if needs_intraday_ohlcv_refresh(now=now):
        if purpose in ("scan", "chart", "auto"):
            if strict_freshness:
                return True
            fetched_at = cache_meta.get("fetchedAt") if cache_meta else None
            if fetched_at is not None:
                try:
                    ref_ts = (now or datetime.now()).timestamp()
                    age = ref_ts - float(fetched_at)
                    refresh_s = (
                        get_scan_ohlcv_refresh_seconds()
                        if purpose == "scan"
                        else get_intraday_ohlcv_refresh_seconds()
                    )
                    if age < refresh_s:
                        return False
                except (TypeError, ValueError):
                    pass
            return True
        return False

    return False


def is_warmup_cache_reusable(
    candles: list[dict[str, Any]],
    interval: str,
    *,
    now: datetime | None = None,
) -> bool:
    """预热可跳过网络：末根已对齐且（盘后终态，或盘中已有当日 bar）。"""
    if not candles:
        return False
    if ohlcv_daily_bars_behind(candles, interval, now=now):
        return False
    if is_us_equity_post_close(now=now):
        return True
    last = candle_last_day_key(candles)
    expected = expected_latest_us_daily_bar_key(now=now)
    return bool(last and expected and last >= expected)


def _cache_stat_one(
    sym: str,
    interval_n: str,
    period_n: str,
    *,
    now: datetime | None,
) -> str:
    """返回 ready | miss | need_fetch。"""
    if is_ohlcv_miss(sym, interval_n, period_n):
        return "miss"
    cached, _prov, meta, _stale = get_cached_with_meta_full(sym, interval_n, period_n, allow_stale=False)
    if cached and not needs_ohlcv_network_fetch(
        cached, interval_n, purpose="scan", now=now, cache_meta=meta
    ):
        return "ready"
    return "need_fetch"


def scan_pool_cache_stats(
    symbols: list[str],
    *,
    period: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """扫描开始前统计：多少标的可直接用预热缓存、多少无数据已标记、多少仍需拉取。"""
    interval_n, period_n = normalize_interval_range("1d", period or get_scan_ohlcv_period())
    syms = [str(raw).upper().strip() for raw in symbols if str(raw).upper().strip()]
    ready = 0
    miss = 0
    need_fetch = 0

    if len(syms) <= 200:
        for sym in syms:
            st = _cache_stat_one(sym, interval_n, period_n, now=now)
            if st == "miss":
                miss += 1
            elif st == "ready":
                ready += 1
            else:
                need_fetch += 1
    else:
        workers = min(8, max(2, (len(syms) + 499) // 500))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(_cache_stat_one, s, interval_n, period_n, now=now): s for s in syms}
            for fut in as_completed(futs):
                try:
                    st = fut.result()
                except Exception:
                    st = "need_fetch"
                if st == "miss":
                    miss += 1
                elif st == "ready":
                    ready += 1
                else:
                    need_fetch += 1
    post_close = is_us_equity_post_close(now=now)
    intraday = needs_intraday_ohlcv_refresh(now=now)
    return {
        "total": len(symbols),
        "cacheReady": ready,
        "missMarked": miss,
        "needFetch": need_fetch,
        "postClose": post_close,
        "intraday": intraday,
        "sessionDay": et_session_day_key(now=now),
        "expectedBarDate": expected_latest_us_daily_bar_key(now=now),
        "noteZh": (
            f"盘后终态：{ready} 只可直接用预热缓存；盘中将实时增量拉取。"
            if post_close
            else f"盘中模式：{ready} 只已有当日 bar 缓存，扫描时仍会刷新最新价。"
        ),
    }
