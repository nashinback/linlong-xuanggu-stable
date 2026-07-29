"""
收盘后 / 手动：并行预拉 universe 内各股 OHLCV 写入 SQLite 缓存，白天扫描走本地数据。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any

from core.config import (
    get_scan_ohlcv_period,
    get_scan_warmup_parallel,
    get_scan_warmup_universe,
    get_warmup_ohlcv_cache_ttl_seconds,
)
from data.ohlcv import normalize_interval_range
from db.ohlcv_miss_cache import is_ohlcv_miss, mark_ohlcv_miss
from db.prd_cache import string_cache_get, string_cache_set
from screener.engine import _load_scan_ohlcv
from screener.universe_fetch import load_universe_symbols_full

_log = logging.getLogger(__name__)

_STATUS_KEY = "warmup:status:v1"
_STATUS_TTL = 7 * 24 * 3600

_lock = threading.Lock()
_cancel_requested = False
_running = False


def _default_status() -> dict[str, Any]:
    return {
        "running": False,
        "universe": get_scan_warmup_universe(),
        "total": 0,
        "done": 0,
        "ok": 0,
        "failed": 0,
        "cacheHits": 0,
        "missSkipped": 0,
        "startedAt": None,
        "finishedAt": None,
        "lastSymbol": None,
        "trigger": None,
        "ohlcvRange": get_scan_ohlcv_period(),
        "cacheTtlHours": round(get_warmup_ohlcv_cache_ttl_seconds() / 3600, 1),
        "messageZh": "尚未预热",
    }


def _persist_status(st: dict[str, Any]) -> None:
    try:
        string_cache_set(_STATUS_KEY, json.dumps(st, ensure_ascii=False), _STATUS_TTL)
    except Exception as e:
        _log.warning("warmup status persist failed: %s", e)


def get_warmup_status() -> dict[str, Any]:
    with _lock:
        if _running:
            hit = string_cache_get(_STATUS_KEY)
            if hit:
                try:
                    return json.loads(hit)
                except json.JSONDecodeError:
                    pass
        hit = string_cache_get(_STATUS_KEY)
        if hit:
            try:
                st = json.loads(hit)
                if isinstance(st, dict):
                    st["running"] = _running
                    return st
            except json.JSONDecodeError:
                pass
        st = _default_status()
        st["running"] = _running
        return st


def request_warmup_cancel() -> bool:
    global _cancel_requested
    with _lock:
        if not _running:
            return False
        _cancel_requested = True
        return True


def _warmup_progress_message(
    st: dict[str, Any], *, final: bool = False, cancelled: bool = False
) -> str:
    """进度文案；保证 成功+失败+无数据跳过 == done。"""
    done = int(st.get("done") or 0)
    total = int(st.get("total") or 0)
    ok = int(st.get("ok") or 0)
    failed = int(st.get("failed") or 0)
    miss = int(st.get("missSkipped") or 0)
    cache = int(st.get("cacheHits") or 0)
    body = f"（成功 {ok}，失败 {failed}，无数据跳过 {miss}，缓存命中 {cache}）"
    if final:
        dur_note = ""
        finish_note = ""
        if st.get("finishedAt") and st.get("startedAt"):
            dur_min = int((float(st["finishedAt"]) - float(st["startedAt"])) / 60)
            dur_note = f"，耗时约 {dur_min} 分钟"
        if st.get("finishedAt"):
            try:
                finish_note = f"，完成于 {datetime.fromtimestamp(float(st['finishedAt'])).strftime('%Y-%m-%d %H:%M')}"
            except (TypeError, ValueError, OSError):
                finish_note = ""
        head = "预热已停止" if cancelled else "预热完成"
        return f"{head}：{done}/{total} 已处理{body}{dur_note}{finish_note}"
    return f"预热中 {done}/{total}{body}"


def _apply_warmup_row(st: dict[str, Any], row: dict[str, Any]) -> None:
    """更新 done/ok/failed/missSkipped；done == ok + failed + missSkipped。"""
    st["done"] = int(st.get("done") or 0) + 1
    if row.get("ok"):
        st["ok"] = int(st.get("ok") or 0) + 1
        if row.get("cached"):
            st["cacheHits"] = int(st.get("cacheHits") or 0) + 1
    elif row.get("miss"):
        if row.get("cached"):
            st["missSkipped"] = int(st.get("missSkipped") or 0) + 1
        else:
            st["failed"] = int(st.get("failed") or 0) + 1
    else:
        st["failed"] = int(st.get("failed") or 0) + 1


def _warm_one_symbol(sym: str, interval_n: str, period_n: str, cache_ttl: int) -> dict[str, Any]:
    from db.ohlcv_cache import get_cached_with_meta_full
    from screener.ohlcv_session import is_warmup_cache_reusable

    if is_ohlcv_miss(sym, interval_n, period_n):
        return {"symbol": sym, "ok": False, "cached": True, "miss": True, "error": "no OHLCV (miss_cache)"}

    cached, _prov, _meta, _ = get_cached_with_meta_full(sym, interval_n, period_n, allow_stale=False)
    if cached and is_warmup_cache_reusable(cached, interval_n):
        return {"symbol": sym, "ok": True, "cached": True}

    candles, provider = _load_scan_ohlcv(
        sym,
        interval_n,
        period_n,
        cache_ttl_seconds=cache_ttl,
        purpose="warmup",
    )
    if candles:
        return {"symbol": sym, "ok": True, "cached": False, "provider": provider, "bars": len(candles)}
    mark_ohlcv_miss(sym, interval_n, period_n)
    return {"symbol": sym, "ok": False, "error": "no OHLCV", "miss": True}


def run_ohlcv_warmup_sync(*, universe: str | None = None, trigger: str = "manual") -> dict[str, Any]:
    """同步执行预热（线程池内调用）；若已在跑则返回当前状态。"""
    global _cancel_requested, _running

    u = (universe or get_scan_warmup_universe()).strip().upper() or "ALL_US"
    with _lock:
        if _running:
            return {**get_warmup_status(), "skipped": True, "reasonZh": "已有预热任务在进行"}
        _running = True
        _cancel_requested = False

    interval_n, period_n = normalize_interval_range("1d", get_scan_ohlcv_period())
    cache_ttl = get_warmup_ohlcv_cache_ttl_seconds()
    parallel = get_scan_warmup_parallel()
    t0 = time.time()

    st: dict[str, Any] = {
        **_default_status(),
        "running": True,
        "universe": u,
        "trigger": trigger,
        "startedAt": t0,
        "finishedAt": None,
        "messageZh": f"正在预热 {u}…",
    }

    try:
        symbols = load_universe_symbols_full(u)
    except Exception as e:
        with _lock:
            _running = False
        st["running"] = False
        st["finishedAt"] = time.time()
        st["messageZh"] = f"拉取 {u} 列表失败：{e}"
        _persist_status(st)
        return st

    st["total"] = len(symbols)
    _persist_status(st)
    _log.info("warmup start universe=%s symbols=%s parallel=%s", u, len(symbols), parallel)

    try:
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            futures = {
                pool.submit(_warm_one_symbol, sym, interval_n, period_n, cache_ttl): sym for sym in symbols
            }
            for fut in as_completed(futures):
                if _cancel_requested:
                    for pending in futures:
                        pending.cancel()
                    st["messageZh"] = "预热已取消"
                    break

                sym = futures[fut]
                try:
                    row = fut.result()
                except Exception as e:
                    _log.warning("warmup symbol %s failed: %s", sym, e)
                    row = {"symbol": sym, "ok": False, "error": str(e)}

                st["lastSymbol"] = sym
                _apply_warmup_row(st, row)

                if st["done"] % 25 == 0 or st["done"] == st["total"]:
                    st["messageZh"] = _warmup_progress_message(st)
                    _persist_status(st)

    finally:
        st["running"] = False
        st["finishedAt"] = time.time()
        if _cancel_requested:
            st["messageZh"] = _warmup_progress_message(st, final=True, cancelled=True)
        else:
            st["messageZh"] = _warmup_progress_message(st, final=True)
        _persist_status(st)
        with _lock:
            _running = False
            _cancel_requested = False

    _log.info(
        "warmup done universe=%s ok=%s failed=%s cache_hits=%s",
        u,
        st["ok"],
        st["failed"],
        st.get("cacheHits", 0),
    )
    return st


async def run_scheduled_ohlcv_warmup() -> None:
    import asyncio

    await asyncio.to_thread(run_ohlcv_warmup_sync, trigger="scheduler")
