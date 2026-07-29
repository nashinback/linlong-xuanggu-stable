"""yfinance PE/PB 价值参考 + 5 年偏离度仓位建议。"""

from __future__ import annotations

import json
import logging
from typing import Any

from db.prd_cache import string_cache_get, string_cache_set, user_prefs_get
from data.valuation_position import fetch_valuation_snapshot

_log = logging.getLogger(__name__)

_CACHE_TTL = 86400 * 3  # 3 天


def _cache_key(sym: str) -> str:
    return f"fundamentals:v28:{sym.upper()}"


def _cache_stale_no_median(data: dict[str, Any]) -> bool:
    """旧缓存可能只有当前 PE/PB、无历史中位数（财报表转置 bug 时期）。"""
    if not data.get("pe") and not data.get("pb"):
        return False
    if (data.get("pe") or data.get("pb")) and not data.get("sector") and not data.get("industry"):
        return True
    need_pe_med = data.get("pe") is not None and not data.get("ignorePe")
    need_pb_med = data.get("pb") is not None and not data.get("ignorePb")
    if need_pe_med and data.get("peMedian5y") is None:
        return True
    if need_pb_med and data.get("pbMedian5y") is None:
        return True
    note = str(data.get("valueNoteZh") or "")
    if "无历史中位数" in note or "历史中位数暂不可用" in note:
        return True
    dbg = data.get("medianDebug") if isinstance(data.get("medianDebug"), dict) else {}
    if dbg.get("peSource") == "financials" or data.get("peSource") == "financials":
        return True
    if "季报与本地日线估算" in note:
        return True
    return False


def _max_position_pct_from_prefs() -> float:
    try:
        prefs = user_prefs_get() or {}
        raw = prefs.get("maxPositionPct", 100)
        v = float(raw)
        return max(40.0, min(120.0, v))
    except (TypeError, ValueError):
        return 100.0


def fundamentals_snapshot(
    symbol: str,
    *,
    max_position_pct: float | None = None,
    current_price: float | None = None,
    allow_network: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    sym = symbol.strip().upper()
    if not sym:
        return {}
    cap = max_position_pct if max_position_pct is not None else _max_position_pct_from_prefs()
    if not force_refresh:
        cached = string_cache_get(_cache_key(sym))
        if cached:
            try:
                data = json.loads(cached)
                note = str(data.get("valueNoteZh") or "") if isinstance(data, dict) else ""
                stale_failure = isinstance(data, dict) and "暂不可用" in note and not data.get("pe") and not data.get("pb")
                if (
                    isinstance(data, dict)
                    and data.get("maxPositionPct") == cap
                    and not stale_failure
                    and not (allow_network and _cache_stale_no_median(data))
                ):
                    return data
            except json.JSONDecodeError:
                pass
    elif allow_network:
        try:
            string_cache_set(_cache_key(sym), "", ttl_seconds=1)
        except Exception:
            pass
    if not allow_network:
        return {}
    out: dict[str, Any] = {}
    for attempt in range(3):
        out = fetch_valuation_snapshot(sym, max_position_pct=cap, current_price=current_price)
        if out.get("pe") is not None or out.get("pb") is not None:
            break
        if attempt < 2:
            import time

            time.sleep(0.6 * (attempt + 1))
    need_pe_med = out.get("pe") is not None and not out.get("ignorePe")
    need_pb_med = out.get("pb") is not None and not out.get("ignorePb")
    median_incomplete = (need_pe_med and out.get("peMedian5y") is None) or (
        need_pb_med and out.get("pbMedian5y") is None
    )
    has_signal = (
        out.get("peMedian5y") is not None
        or out.get("pbMedian5y") is not None
        or out.get("combinedPositionPct") is not None
        or (out.get("pe") is not None and out.get("ignorePe"))
        or (out.get("pb") is not None and out.get("ignorePb"))
    )
    if has_signal and not median_incomplete and "暂不可用" not in str(out.get("valueNoteZh", "")):
        try:
            string_cache_set(_cache_key(sym), json.dumps(out, ensure_ascii=False), ttl_seconds=_CACHE_TTL)
        except Exception:
            pass
    elif out.get("pe") is not None or out.get("pb") is not None:
        try:
            string_cache_set(_cache_key(sym), json.dumps(out, ensure_ascii=False), ttl_seconds=3600)
        except Exception:
            pass
    elif "暂不可用" in str(out.get("valueNoteZh", "")):
        try:
            string_cache_set(_cache_key(sym), json.dumps(out, ensure_ascii=False), ttl_seconds=300)
        except Exception:
            pass
    return out
