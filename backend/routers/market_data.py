"""轻量行情：最近收盘价 + 尽力盘前盘后（yfinance）。"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from data.quick_quote import fetch_market_snapshot

router = APIRouter(prefix="/market_data", tags=["market_data"])


@router.get("/{symbol}")
async def market_data(symbol: str):
    snap = await asyncio.to_thread(fetch_market_snapshot, symbol)
    return {
        "symbol": snap["symbol"],
        "last": snap.get("last"),
        "preMarket": snap.get("preMarket"),
        "postMarket": snap.get("postMarket"),
        "preMarketLast": snap.get("preMarketLast"),
        "postMarketLast": snap.get("postMarketLast"),
        "marketPhase": snap.get("marketPhase"),
        "extendedHintZh": snap.get("extendedHintZh"),
        "extendedPrice": snap.get("extendedPrice"),
        "error": snap.get("error"),
        "placeholder": False,
    }
