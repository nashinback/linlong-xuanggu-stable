"""Watchlist CRUD backed by SQLite."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core.config import get_ui_scan_parallel
from data.quote_enrich import apply_quote_fields, fetch_quotes_for_symbols
from db.user_data import (
    watchlist_create,
    watchlist_delete,
    watchlist_list_items,
    watchlist_reorder,
    watchlist_update,
)
from data.symbol_validate import normalize_equity_symbol, validate_equity_symbol_for_create
from screener.buy_signal_labels import buy_fields_from_snap
from screener.engine import scan_symbol_indicators

router = APIRouter(prefix="/watchlist", tags=["watchlist"])
_log = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _buy_scan_row(sym: str, watchlist_id: str | None, snap: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "symbol": sym,
        "watchlistId": watchlist_id,
        "ok": bool(snap.get("ok")),
        "error": snap.get("error"),
    }
    if not snap.get("ok"):
        row["canBuy"] = False
        row["buyLabelZh"] = "—"
        return row
    row.update(buy_fields_from_snap(snap))
    row["triSellHit"] = bool(snap.get("triSellHit"))
    row["sellHit"] = bool(snap.get("sellHit"))
    row["clearHit"] = bool(snap.get("clearHit"))
    row["jueceCrossLabels"] = list(snap.get("jueceCrossLabels") or [])
    row["jueceScanDecision"] = snap.get("jueceScanDecision")
    row["chartTagsZh"] = list(snap.get("chartTagsZh") or [])
    row["descendingStructure"] = bool(snap.get("descendingStructure"))
    row["ascendingStructure"] = bool(snap.get("ascendingStructure"))
    row["bounceUnconfirmed"] = bool(snap.get("bounceUnconfirmed"))
    row["bounceConfirmed"] = bool(snap.get("bounceConfirmed"))
    row["pullbackUnconfirmed"] = bool(snap.get("pullbackUnconfirmed"))
    row["ascendingExhaustion"] = bool(snap.get("ascendingExhaustion"))
    scores = snap.get("scores") or {}
    row["trend"] = scores.get("trend")
    row["satSignal"] = scores.get("satSignal")
    return row


class WatchlistCreate(BaseModel):
    symbol: str = Field(..., examples=["AAPL"])
    trust_scan_cache: bool = Field(
        False,
        description="为 true 时：若本地已有该代码 OHLCV 缓存（扫描/图表写入），跳过 Yahoo 在线校验",
    )
    tags: list[str] | None = None
    note: str | None = None
    chart_tags: list[str] | None = None


class WatchlistPatch(BaseModel):
    tags: list[str] | None = None
    note: str | None = None
    chart_tags: list[str] | None = None
    pinned: bool | None = None


class WatchlistReorder(BaseModel):
    ids: list[str] = Field(..., min_length=1, description="自选 id 按新顺序排列")


@router.get("/")
async def watchlist_list(
    enrich: bool = Query(False, description="为每条自选合并最近价（yfinance，较慢）"),
):
    items = await asyncio.to_thread(watchlist_list_items)
    if not enrich:
        return {"items": items, "placeholder": False}
    syms = [str(i.get("symbol", "")).strip().upper() for i in items if i.get("symbol")]

    def _enrich() -> list[dict]:
        quotes = fetch_quotes_for_symbols(syms)
        out_local: list[dict] = []
        for it in items:
            sym = str(it.get("symbol", "")).strip().upper()
            out_local.append(apply_quote_fields(dict(it), sym, quotes))
        return out_local

    try:
        out = await asyncio.to_thread(_enrich)
        return {"items": out, "placeholder": False}
    except Exception as e:
        _log.exception("watchlist enrich failed")
        return {
            "items": items,
            "placeholder": False,
            "enrichFailed": True,
            "enrichError": str(e),
        }


class BuyScanRequest(BaseModel):
    symbols: list[str] | None = Field(default=None, examples=[["MSFT"]])
    refresh: bool = Field(default=False, description="清除无数据负缓存并重新拉取 OHLCV")


@router.post("/buy_scan")
async def watchlist_buy_scan(body: BuyScanRequest | None = None):
    """逐股三指标快照 + 日线支撑/阻力参考区间，供自选页展示可否买入与参考价位。"""
    from core.config import get_scan_ohlcv_period
    from data.ohlcv import normalize_interval_range
    from data.symbol_validate import strip_symbol_junk
    from db.ohlcv_miss_cache import clear_ohlcv_miss

    items = await asyncio.to_thread(watchlist_list_items)
    if body and body.symbols:
        want = {strip_symbol_junk(str(s)) for s in body.symbols if str(s).strip()}
        if want:
            items = [
                it
                for it in items
                if strip_symbol_junk(str(it.get("symbol", ""))) in want
            ]
    parallel = get_ui_scan_parallel()
    sem = asyncio.Semaphore(parallel)
    refresh = bool(body and body.refresh)
    interval_n, period_n = normalize_interval_range("1d", get_scan_ohlcv_period())

    async def one(it: dict[str, Any]) -> dict[str, Any]:
        sym = strip_symbol_junk(str(it.get("symbol", "")))
        wid = it.get("id")
        if not sym:
            return _buy_scan_row(sym, wid, {"ok": False, "error": "empty symbol"})
        if refresh:
            await asyncio.to_thread(clear_ohlcv_miss, sym, interval_n, period_n)
        async with sem:
            snap = await asyncio.to_thread(
                scan_symbol_indicators,
                sym,
                include_price_zones=True,
                use_live_price=False,
                ohlcv_purpose="chart" if refresh else "auto",
            )
        if snap.get("ok") and wid:
            chart_tags = list(snap.get("chartTagsZh") or [])
            try:
                await asyncio.to_thread(watchlist_update, wid, None, None, chart_tags, None)
            except Exception:
                _log.warning("watchlist chart_tags persist failed for %s", sym, exc_info=True)
        return _buy_scan_row(sym, wid, snap)

    results = list(await asyncio.gather(*(one(it) for it in items)))
    return {"run_at": _utc_now(), "results": results, "placeholder": False}


@router.post("/")
async def watchlist_create_route(body: WatchlistCreate):
    try:
        if body.trust_scan_cache:
            sym = normalize_equity_symbol(body.symbol)
            from data.symbol_validate import _has_local_ohlcv

            if not _has_local_ohlcv(sym):
                sym = await asyncio.to_thread(validate_equity_symbol_for_create, body.symbol)
        else:
            sym = await asyncio.to_thread(validate_equity_symbol_for_create, body.symbol)
        row = await asyncio.to_thread(
            watchlist_create,
            sym,
            tags=body.tags,
            note=body.note,
            chart_tags=body.chart_tags,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        _log.exception("watchlist create")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return row


@router.patch("/{item_id}")
async def watchlist_patch(item_id: str, body: WatchlistPatch):
    try:
        row = await asyncio.to_thread(
            watchlist_update, item_id, body.tags, body.note, body.chart_tags, body.pinned
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="not found") from None
    except Exception as e:
        _log.exception("watchlist patch")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return row


@router.post("/reorder")
async def watchlist_reorder_route(body: WatchlistReorder):
    try:
        await asyncio.to_thread(watchlist_reorder, body.ids)
    except Exception as e:
        _log.exception("watchlist reorder")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return {"ok": True, "count": len(body.ids)}


@router.delete("/{item_id}")
async def watchlist_delete_route(item_id: str):
    ok = await asyncio.to_thread(watchlist_delete, item_id)
    if not ok:
        raise HTTPException(status_code=404, detail="not found")
    return {"ok": True, "id": item_id}
