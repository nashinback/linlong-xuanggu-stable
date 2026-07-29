"""Portfolio CRUD backed by SQLite (local single-user)."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from data.quote_enrich import apply_quote_fields, fetch_quotes_for_symbols
from db.user_data import portfolio_create, portfolio_delete, portfolio_list_items, portfolio_update
from data.symbol_validate import validate_equity_symbol_for_create

router = APIRouter(prefix="/portfolio", tags=["portfolio"])
_log = logging.getLogger(__name__)


class PortfolioCreate(BaseModel):
    symbol: str = Field(..., examples=["AAPL"])
    shares: float | None = None
    cost_basis: float | None = None
    note: str | None = None


class PortfolioPatch(BaseModel):
    shares: float | None = None
    cost_basis: float | None = None
    note: str | None = None


@router.get("/")
async def portfolio_list(
    enrich: bool = Query(False, description="为每条持仓合并最近价 / 盘前盘后（yfinance，较慢）"),
):
    items = await asyncio.to_thread(portfolio_list_items)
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
        _log.exception("portfolio enrich failed")
        return {
            "items": items,
            "placeholder": False,
            "enrichFailed": True,
            "enrichError": str(e),
        }


@router.post("/")
async def portfolio_create_route(body: PortfolioCreate):
    try:
        sym = await asyncio.to_thread(validate_equity_symbol_for_create, body.symbol)
        row = await asyncio.to_thread(
            portfolio_create,
            sym,
            body.shares,
            body.cost_basis,
            note=body.note,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        _log.exception("portfolio create")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return row


@router.patch("/{item_id}")
async def portfolio_patch(item_id: str, body: PortfolioPatch):
    try:
        row = await asyncio.to_thread(
            portfolio_update, item_id, body.shares, body.cost_basis, note=body.note
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="not found") from None
    except Exception as e:
        _log.exception("portfolio patch")
        raise HTTPException(status_code=500, detail=str(e)) from e
    return row


@router.delete("/{item_id}")
async def portfolio_delete_route(item_id: str):
    ok = await asyncio.to_thread(portfolio_delete, item_id)
    if not ok:
        raise HTTPException(status_code=404, detail="not found")
    return {"ok": True, "id": item_id}
