"""持仓 / 自选行情 enrich：仅合并最近价（已移除盘前/盘后）。"""

from __future__ import annotations

from typing import Any

from data.quick_quote import _finite_or_none, fetch_last_prices_batch, ohlcv_cache_last_close
from db.prd_cache import quote_snapshots_upsert


def finalize_quote_snapshot(q: dict[str, Any], **_: Any) -> dict[str, Any]:
    """仅保留 last；盘前/盘后字段恒为 null。"""
    out = dict(q)
    out["last"] = _finite_or_none(q.get("last"))
    out["preMarket"] = None
    out["postMarket"] = None
    out["preMarketLast"] = None
    out["postMarketLast"] = None
    out["marketPhase"] = None
    out["extendedHintZh"] = None
    out["extendedPrice"] = None
    return out


def fetch_quotes_for_symbols(symbols: list[str]) -> dict[str, dict[str, Any]]:
    uniq: list[str] = []
    seen: set[str] = set()
    for s in symbols:
        u = (s or "").strip().upper()
        if u and u not in seen:
            seen.add(u)
            uniq.append(u)
    if not uniq:
        return {}
    raw = fetch_last_prices_batch(uniq)
    out: dict[str, dict[str, Any]] = {}
    for sym, q in raw.items():
        out[sym] = finalize_quote_snapshot(q)
    if out:
        try:
            quote_snapshots_upsert(out)
        except Exception:
            pass
    return out


def apply_quote_fields(row: dict[str, Any], sym: str, quotes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out = dict(row)
    u = sym.strip().upper()
    q = quotes.get(u, {})
    out["last"] = _finite_or_none(q.get("last"))
    out["quoteSource"] = "live" if q else "missing"
    if q.get("error"):
        out["quoteError"] = q["error"]
    else:
        out.pop("quoteError", None)
    if out["last"] is None:
        fb = ohlcv_cache_last_close(u)
        if fb is not None:
            out["last"] = fb
            out["quoteSource"] = "ohlcv_cache"
            out.pop("quoteError", None)
    return out
