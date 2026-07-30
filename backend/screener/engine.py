"""Synchronous per-symbol OHLCV + three-indicator snapshot for scan worker threads."""

from __future__ import annotations

import logging
import time
from typing import Any

import pandas as pd

from core.config import (
    decision_juece_a_span,
    get_ohlcv_cache_ttl_seconds,
    get_scan_ohlcv_period,
    ohlcv_stooq_fallback_enabled,
)
from data.market_calendar import (
    candle_last_day_key,
    expected_latest_us_daily_bar_key,
    incremental_daily_fetch_period,
    ohlcv_bars_behind,
    ohlcv_daily_bars_behind,
)
from data.ohlcv import candles_ohlcv_finite_rows, fetch_ohlcv_with_fallback, normalize_interval_range
from data.symbol_validate import strip_symbol_junk
from db.ohlcv_cache import set_cached
from db.ohlcv_miss_cache import clear_ohlcv_miss, is_ohlcv_miss, mark_ohlcv_miss
from screener.ohlcv_session import OhlcvLoadPurpose, needs_ohlcv_network_fetch
from indicators.api_time import api_time_from_ts
from indicators.decision_curve import DecisionCurveParams, compute_decision_frame
from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame
from indicators.mid_green_detach import (
    mid_green_detach_lower_consecutive_days,
    mid_green_detach_lower_hit,
)
from indicators.mid_red_detach_upper import (
    mid_red_detach_upper_consecutive_days,
    mid_red_detach_upper_hit,
)
from data.fundamentals_fetch import fundamentals_snapshot
from data.quick_quote import resolve_live_price
from indicators.price_zones import compute_price_zones_snapshot, flatten_price_zones_snapshot
from indicators.saturation import compute_saturation_frame
from indicators.sell_signals import evaluate_sell_snapshot
from screener.juece_cross_events import (
    green_to_red_sat_hit,
    juece_cross_labels,
    juece_cross_on_last_bar,
    mid_green_to_red_on_last_bar,
    sat_appeared_on_last_bar,
    scan_decision_from_juece_cross,
)
from screener.chart_context_tags import compute_chart_context_tags
from screener.sanzu_scan_decision import tri_indicator_buy_hit, tri_indicator_sell_hit

_log = logging.getLogger(__name__)


def _merge_ohlcv_candles(
    older: list[dict[str, Any]], newer: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """按 time 合并 OHLCV；新数据覆盖同日期旧 bar。"""
    by_time: dict[str, dict[str, Any]] = {}
    for c in older:
        t = str(c.get("time", "")).strip()
        if t:
            by_time[t] = c
    for c in newer:
        t = str(c.get("time", "")).strip()
        if t:
            by_time[t] = c
    return [by_time[k] for k in sorted(by_time.keys())]


def _merge_incremental_ohlcv(
    sym: str,
    base: list[dict[str, Any]],
    base_provider: str | None,
    interval_n: str,
    period_n: str,
    ttl: int,
) -> tuple[list[dict[str, Any]], str] | None:
    if interval_n == "1d":
        last_key = candle_last_day_key(base)
        periods: list[str] = [incremental_daily_fetch_period(last_key, ceiling_period=period_n)]
        if period_n not in periods:
            periods.append(period_n)
    else:
        periods = [period_n]

    working = base
    prov_acc = str(base_provider or "merge")
    for inc_period in periods:
        fresh, provider = fetch_ohlcv_with_fallback(
            sym,
            interval_n,
            inc_period,
            stooq_fallback=ohlcv_stooq_fallback_enabled(),
        )
        fresh = candles_ohlcv_finite_rows(fresh)
        if not fresh:
            continue
        merged = candles_ohlcv_finite_rows(_merge_ohlcv_candles(working, fresh))
        if not merged:
            continue
        working = merged
        prov_acc = str(provider or prov_acc)
        if interval_n != "1d" or not ohlcv_bars_behind(working, interval_n):
            break

    if working is base:
        return None
    try:
        set_cached(sym, interval_n, period_n, ttl, working, prov_acc)
    except Exception as e:
        _log.warning("OHLCV cache merge write failed for %s: %s", sym, e)
    return working, prov_acc


def _tail_fetch_daily_if_behind(
    sym: str,
    base: list[dict[str, Any]],
    base_provider: str | None,
    interval_n: str,
    period_n: str,
    ttl: int,
) -> tuple[list[dict[str, Any]], str] | None:
    """K 线末根仍落后时，用短窗口 (5d/7d/1mo) 再拉一次尾部 bar。"""
    if interval_n != "1d" or not ohlcv_daily_bars_behind(base, interval_n):
        return None
    working = base
    prov_acc = str(base_provider or "merge")
    for tail_period in ("5d", "7d", "1mo"):
        fresh, provider = fetch_ohlcv_with_fallback(
            sym,
            interval_n,
            tail_period,
            stooq_fallback=ohlcv_stooq_fallback_enabled(),
        )
        fresh = candles_ohlcv_finite_rows(fresh)
        if not fresh:
            continue
        merged = candles_ohlcv_finite_rows(_merge_ohlcv_candles(working, fresh))
        if not merged:
            continue
        working = merged
        prov_acc = str(provider or prov_acc)
        if not ohlcv_daily_bars_behind(working, interval_n):
            break
    if working is base:
        return None
    try:
        set_cached(sym, interval_n, period_n, ttl, working, prov_acc)
    except Exception as e:
        _log.warning("OHLCV tail fetch cache write failed for %s: %s", sym, e)
    return working, prov_acc


def _load_scan_ohlcv(
    sym: str,
    interval_n: str,
    period_n: str,
    *,
    cache_ttl_seconds: int | None = None,
    purpose: OhlcvLoadPurpose = "auto",
    strict_freshness: bool = False,
    expected_bar_date: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """与 K 线 API 共用 SQLite OHLCV 缓存；按会话策略决定是否走网络。"""
    ttl = cache_ttl_seconds if cache_ttl_seconds is not None else get_ohlcv_cache_ttl_seconds()
    sym_u = sym.upper().strip()

    if purpose in ("scan", "warmup") and is_ohlcv_miss(sym_u, interval_n, period_n):
        return [], "miss_cache"

    from db.ohlcv_cache import get_cached_with_meta_full

    cached, cached_provider, cached_meta, _ = get_cached_with_meta_full(sym_u, interval_n, period_n, allow_stale=False)
    if cached is not None:
        safe = candles_ohlcv_finite_rows(list(cached))
        if safe:
            if needs_ohlcv_network_fetch(
                safe,
                interval_n,
                purpose=purpose,
                cache_meta=cached_meta,
                strict_freshness=strict_freshness,
            ):
                if ohlcv_bars_behind(safe, interval_n):
                    merged = _merge_incremental_ohlcv(
                        sym_u, safe, cached_provider, interval_n, period_n, ttl
                    )
                    if merged:
                        clear_ohlcv_miss(sym_u, interval_n, period_n)
                        return merged
                    tail = _tail_fetch_daily_if_behind(
                        sym_u, safe, cached_provider, interval_n, period_n, ttl
                    )
                    if tail:
                        clear_ohlcv_miss(sym_u, interval_n, period_n)
                        return tail
                elif purpose in ("chart", "auto", "warmup", "scan"):
                    merged = _merge_incremental_ohlcv(
                        sym_u, safe, cached_provider, interval_n, period_n, ttl
                    )
                    if merged:
                        clear_ohlcv_miss(sym_u, interval_n, period_n)
                        return merged
            else:
                last_key = candle_last_day_key(safe)
                exp = (expected_bar_date or "").strip()[:10] or expected_latest_us_daily_bar_key()
                if purpose in ("scan", "chart") and last_key and last_key < exp:
                    merged = _merge_incremental_ohlcv(
                        sym_u, safe, cached_provider, interval_n, period_n, ttl
                    )
                    if merged:
                        clear_ohlcv_miss(sym_u, interval_n, period_n)
                        return merged
                    tail = _tail_fetch_daily_if_behind(
                        sym_u, safe, cached_provider, interval_n, period_n, ttl
                    )
                    if tail:
                        clear_ohlcv_miss(sym_u, interval_n, period_n)
                        return tail
                return safe, str(cached_provider or "cache")

    stale, stale_provider, _stale_meta, _ = get_cached_with_meta_full(
        sym_u, interval_n, period_n, allow_stale=True
    )

    if stale:
        merged = _merge_incremental_ohlcv(
            sym_u, stale, stale_provider, interval_n, period_n, ttl
        )
        if merged:
            clear_ohlcv_miss(sym_u, interval_n, period_n)
            return merged

    candles, provider = fetch_ohlcv_with_fallback(
        sym_u,
        interval_n,
        period_n,
        stooq_fallback=ohlcv_stooq_fallback_enabled(),
    )
    candles = candles_ohlcv_finite_rows(candles)
    if candles and interval_n == "1d" and ohlcv_daily_bars_behind(candles, interval_n):
        tail = _tail_fetch_daily_if_behind(sym_u, candles, provider, interval_n, period_n, ttl)
        if tail:
            candles, provider = tail
    if candles:
        try:
            set_cached(sym_u, interval_n, period_n, ttl, candles, provider, meta_extra={"purpose": purpose})
            clear_ohlcv_miss(sym_u, interval_n, period_n)
        except Exception as e:
            _log.warning("OHLCV cache write failed for %s: %s", sym_u, e)
    elif purpose in ("warmup", "scan"):
        mark_ohlcv_miss(sym_u, interval_n, period_n)
    return candles, provider


def scan_symbol_indicators(
    symbol: str,
    *,
    interval: str = "1d",
    period: str | None = None,
    sell_signal_toggles: dict[str, bool] | None = None,
    scan_mode: str = "default",
    include_fundamentals: bool = False,
    fundamentals_allow_network: bool = True,
    use_live_price: bool | None = None,
    include_price_zones: bool = False,
    expected_bar_date: str | None = None,
    ohlcv_purpose: OhlcvLoadPurpose = "scan",
    ohlcv_strict_freshness: bool | None = None,
) -> dict[str, Any]:
    """
    Fetch OHLCV (Yahoo/Stooq), compute last-bar snapshot. Returns dict with ok, scores, hit, error.

    **命中 `hit`**：三指标组合**买入**（与 `buyHit` 相同，兼容旧前端字段名）。
    **`buyHit` / `sellHit` / `addHit` / `clearHit`**：末根 Juece 穿越 B/A/S/C（见 `juece_cross_events.py`）。
    **`triBuyHit` / `triSellHit`**：麟龙三条件末根快照（见 `sanzu_scan_decision.py`）。
    `signals` / `urgency_score`：15 类基线卖出信号（可与三指标卖讯并列参考）。
    """
    sym = strip_symbol_junk(symbol)
    if not sym:
        return {"symbol": symbol, "ok": False, "error": "empty symbol", "hit": False}

    if period is None:
        period = get_scan_ohlcv_period()
    interval_n, period_n = normalize_interval_range(interval, period)

    mode_l = (scan_mode or "default").strip().lower()
    grs_mode = mode_l in ("green_to_red_sat", "green_to_red_sat_strict")
    mgd_mode = mode_l == "mid_green_detach"
    mrd_mode = mode_l == "mid_red_detach"
    scan_expected_bar = (expected_bar_date or "").strip()[:10] or None
    # 与 default 扫描共用同一套 OHLCV 新鲜度；仅「严格 sat 0→1」模式强制拉最新 K 线
    strict_fetch = (
        mode_l == "green_to_red_sat_strict"
        if ohlcv_strict_freshness is None
        else bool(ohlcv_strict_freshness)
    )

    t0 = time.perf_counter()
    try:
        candles, provider = _load_scan_ohlcv(
            sym,
            interval_n,
            period_n,
            purpose=ohlcv_purpose,
            strict_freshness=strict_fetch,
            expected_bar_date=scan_expected_bar,
        )
    except Exception as e:
        return {
            "symbol": sym,
            "ok": False,
            "error": str(e),
            "hit": False,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }

    if not candles:
        err = "no OHLCV (miss_cache)" if provider == "miss_cache" else "no OHLCV"
        return {
            "symbol": sym,
            "ok": False,
            "error": err,
            "hit": False,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
            "provider": provider,
        }

    try:
        df = candles_to_ohlcv_df(candles)
        if df.empty:
            return {"symbol": sym, "ok": False, "error": "empty frame", "hit": False}

        mid = compute_mid_direction_frame(df)
        sat = compute_saturation_frame(df)
        dec = compute_decision_frame(df, DecisionCurveParams(juece_a_span=decision_juece_a_span()))
        last = mid.index[-1]
        mrow = mid.loc[last]
        srow = sat.loc[last]
        drow = dec.loc[last]

        prev_mrow = mid.iloc[-2] if len(mid) >= 2 else None
        prev_srow = sat.iloc[-2] if len(sat) >= 2 else None
        prev_drow = dec.iloc[-2] if len(dec) >= 2 else None

        trend = str(mrow.get("trend", "flat"))
        sat_v = srow.get("sat")
        sat_sig = str(srow.get("sat_signal", "no_volume"))
        p_val = drow.get("p")
        juece = drow.get("juece")
        juece_a = drow.get("juece_a")

        prev_juece = prev_drow.get("juece") if prev_drow is not None else None
        prev_diff = prev_mrow.get("diff") if prev_mrow is not None else None
        prev_sat = prev_srow.get("sat") if prev_srow is not None else None
        curr_diff = mrow.get("diff")

        juece_cross = juece_cross_on_last_bar(
            float(prev_juece) if prev_juece is not None and pd.notna(prev_juece) else None,
            float(juece) if juece is not None and pd.notna(juece) else None,
        )
        green_to_red = mid_green_to_red_on_last_bar(
            float(prev_diff) if prev_diff is not None and pd.notna(prev_diff) else None,
            float(curr_diff) if curr_diff is not None and pd.notna(curr_diff) else None,
        )
        sat_hot = sat_sig == "hot"
        sat_appeared = sat_appeared_on_last_bar(
            float(prev_sat) if prev_sat is not None and pd.notna(prev_sat) else None,
            float(sat_v) if sat_v is not None and pd.notna(sat_v) else None,
        )
        grs_strict = mode_l == "green_to_red_sat_strict"
        grs_hit = green_to_red_sat_hit(
            green_to_red=green_to_red,
            sat_hot=sat_hot,
            sat_appeared=sat_appeared,
            require_sat_appear=grs_strict,
        )
        mgd_hit = mid_green_detach_lower_hit(mid)
        mgd_consec = mid_green_detach_lower_consecutive_days(mid) if mgd_hit else 0
        mru_hit = mid_red_detach_upper_hit(mid)
        mru_consec = mid_red_detach_upper_consecutive_days(mid) if mru_hit else 0

        p_int = int(p_val) if pd.notna(p_val) else None
        juece_f = float(juece) if juece is not None and pd.notna(juece) else None
        juece_a_f = float(juece_a) if juece_a is not None and pd.notna(juece_a) else None
        close_last = float(df["close"].iloc[-1])
        bar_date = api_time_from_ts(last, intraday=False)
        bar_date_key = (bar_date or "")[:10]
        bar_date_mismatch = bool(
            scan_expected_bar and bar_date_key and bar_date_key != scan_expected_bar
        )
        scores: dict[str, Any] = {
            "trend": trend,
            "barDate": bar_date,
            "sat": float(sat_v) if sat_v is not None and pd.notna(sat_v) else None,
            "satSignal": sat_sig,
            "p": p_int,
            "juece": juece_f,
            "jueceA": juece_a_f,
            "close": close_last,
            "diff": float(mrow["diff"]) if pd.notna(mrow.get("diff")) else None,
            "mb": float(mrow["mb"]) if pd.notna(mrow.get("mb")) else None,
            "upper": float(mrow["upper"]) if pd.notna(mrow.get("upper")) else None,
            "lower": float(mrow["lower"]) if pd.notna(mrow.get("lower")) else None,
        }
        sell_out = (
            evaluate_sell_snapshot(scores, sell_signal_toggles)
            if mode_l
            not in (
                "green_to_red_sat",
                "green_to_red_sat_strict",
                "mid_green_detach",
                "mid_red_detach",
            )
            else {"signals": [], "urgency_score": 0, "catalogVersion": None}
        )
        tri_buy_hit = tri_indicator_buy_hit(scores, juece_cross=juece_cross)
        tri_sell_hit = tri_indicator_sell_hit(scores, juece_cross=juece_cross)
        sat_hot = str(srow.get("sat_signal", "no_volume")) == "hot"
        chart_tags = compute_chart_context_tags(df, mid, sat_hot=sat_hot)
        from backtest.sell_snapshot import backtest_sell_snapshot

        bt_sell = backtest_sell_snapshot(mid, sat, dec, df)
        buy_hit = bool(juece_cross.get("B"))
        add_hit = bool(juece_cross.get("A"))
        sell_hit = bool(juece_cross.get("S"))
        clear_hit = bool(juece_cross.get("C"))
        hit = buy_hit or add_hit or sell_hit or clear_hit or tri_buy_hit or tri_sell_hit
        if mode_l == "mid_green_detach":
            hit = mgd_hit
        elif mode_l == "mid_red_detach":
            hit = mru_hit
        elif mode_l in ("green_to_red_sat", "green_to_red_sat_strict"):
            hit = grs_hit
        live = use_live_price if use_live_price is not None else include_fundamentals
        current_price = resolve_live_price(sym, close_last) if live else close_last
        price_zones_out: dict[str, Any] = {}
        if include_price_zones:
            pz = compute_price_zones_snapshot(df, current_price=current_price)
            price_zones_out = flatten_price_zones_snapshot(pz, current_price)
        if include_fundamentals:
            try:
                fund = fundamentals_snapshot(
                    sym,
                    current_price=current_price if current_price and current_price > 0 else None,
                    allow_network=fundamentals_allow_network,
                )
                if fund.get("pe") is not None:
                    price_zones_out["pe"] = fund["pe"]
                if fund.get("pb") is not None:
                    price_zones_out["pb"] = fund["pb"]
                if fund.get("valueNoteZh"):
                    price_zones_out["valueNoteZh"] = fund["valueNoteZh"]
                for k in (
                    "peMedian5y",
                    "pbMedian5y",
                    "peTierZh",
                    "pbTierZh",
                    "combinedPositionPct",
                ):
                    if fund.get(k) is not None:
                        price_zones_out[k] = fund[k]
            except Exception:
                pass
        return {
            "symbol": sym,
            "ok": True,
            "scores": scores,
            "priceZones": price_zones_out,
            "signals": sell_out["signals"],
            "urgency_score": sell_out["urgency_score"],
            "sellCatalogVersion": sell_out.get("catalogVersion"),
            "hit": hit,
            "buyHit": buy_hit,
            "addHit": add_hit,
            "sellHit": sell_hit,
            "clearHit": clear_hit,
            "triBuyHit": tri_buy_hit,
            "triSellHit": tri_sell_hit,
            "backtestSellHit": bt_sell["backtestSellHit"],
            "backtestSellHits": bt_sell["backtestSellHits"],
            "backtestSellHitsZh": bt_sell["backtestSellHitsZh"],
            "jueceCross": juece_cross,
            "jueceCrossLabels": juece_cross_labels(juece_cross),
            "jueceScanDecision": scan_decision_from_juece_cross(juece_cross),
            "greenToRed": green_to_red,
            "satHot": sat_hot,
            "satAppeared": sat_appeared,
            "greenToRedSatHit": grs_hit,
            "midGreenDetachHit": mgd_hit,
            "midGreenDetachConsecutiveDays": mgd_consec,
            "midRedDetachUpperHit": mru_hit,
            "midRedDetachConsecutiveDays": mru_consec,
            "scanMode": scan_mode,
            "provider": provider,
            "barDate": bar_date,
            "barDateMismatch": bar_date_mismatch,
            "expectedBarDate": scan_expected_bar,
            "descendingStructure": chart_tags["descendingStructure"],
            "ascendingStructure": chart_tags["ascendingStructure"],
            "bounceUnconfirmed": chart_tags["bounceUnconfirmed"],
            "bounceConfirmed": chart_tags["bounceConfirmed"],
            "pullbackUnconfirmed": chart_tags["pullbackUnconfirmed"],
            "ascendingExhaustion": chart_tags["ascendingExhaustion"],
            "chartTagsZh": chart_tags["chartTagsZh"],
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    except Exception as e:
        return {
            "symbol": sym,
            "ok": False,
            "error": str(e),
            "hit": False,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
