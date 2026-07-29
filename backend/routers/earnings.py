"""财报日历摘要（yfinance + SQLite TTL）。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Query

from core.config import get_ohlcv_cache_ttl_seconds, get_scan_ohlcv_period
from data.earnings_analysis import build_earnings_analysis_block
from data.earnings_fetch import fetch_earnings_payload
from data.ohlcv import normalize_interval_range
from screener.engine import _load_scan_ohlcv

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/earnings", tags=["earnings"])


@router.get("/{symbol}")
async def earnings(
    symbol: str,
    trend: str | None = Query(None, description="中期方向 trend：up/down/flat"),
    juece: float | None = Query(None, description="末根决策曲线 Juece"),
    include_analysis: bool = Query(True, description="是否附带历史统计与综合判断"),
    refresh: bool = Query(False, description="跳过缓存重新拉取 Yahoo"),
):
    payload = await asyncio.to_thread(fetch_earnings_payload, symbol, force_refresh=refresh)
    if not include_analysis:
        return payload

    sym = symbol.strip().upper()
    candles: list[dict[str, Any]] = []
    if sym:
        try:
            period = get_scan_ohlcv_period()
            interval_n, period_n = normalize_interval_range("1d", period)
            ttl = get_ohlcv_cache_ttl_seconds()
            candles, _prov = await asyncio.to_thread(
                _load_scan_ohlcv,
                sym,
                interval_n,
                period_n,
                cache_ttl_seconds=ttl,
                purpose="scan",
            )
        except Exception as e:
            _log.debug("earnings analysis ohlcv %s: %s", sym, e)

    upcoming = payload.get("upcoming") or []
    eps_est = None
    if upcoming and isinstance(upcoming[0], dict):
        try:
            raw = upcoming[0].get("epsEstimate")
            eps_est = float(raw) if raw is not None else None
        except (TypeError, ValueError):
            eps_est = None

    analysis = build_earnings_analysis_block(
        symbol=sym,
        days_until=payload.get("daysUntilNext"),
        next_date=payload.get("nextEarningsDate"),
        eps_estimate=eps_est,
        events=payload.get("events") or [],
        candles=candles,
        trend=trend,
        juece=juece,
    )
    return {**payload, **analysis}
