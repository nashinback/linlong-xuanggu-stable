"""优先复用本地缓存的最长可用日线序列（回测/追踪器与扫描预热共用）。"""

from __future__ import annotations

from typing import Any

import pandas as pd

from core.config import get_ohlcv_cache_ttl_seconds
from data.ohlcv import normalize_interval_range
from db.ohlcv_cache import get_best_cached_ohlcv
from indicators.mid_direction import candles_to_ohlcv_df
from screener.engine import _load_scan_ohlcv

_PERIOD_TRY = ("max", "5y", "2y", "1y", "6mo", "3mo")


def load_best_daily_df(
    symbol: str,
    *,
    purpose: str = "chart",
    end: str | pd.Timestamp | None = None,
    min_bars: int = 60,
) -> pd.DataFrame:
    """返回截至 end 的最长可用日线 DataFrame（不过早按暖机截断）。"""
    sym = symbol.strip().upper()
    if not sym:
        return pd.DataFrame()
    end_ts = pd.Timestamp(str(end)[:10]) if end is not None else pd.Timestamp.today().normalize()
    ttl = get_ohlcv_cache_ttl_seconds()

    best: pd.DataFrame | None = None
    for period in _PERIOD_TRY:
        interval_n, period_n = normalize_interval_range("1d", period)
        candles, _ = _load_scan_ohlcv(
            sym,
            interval_n,
            period_n,
            cache_ttl_seconds=ttl,
            purpose=purpose,  # type: ignore[arg-type]
        )
        if not candles:
            continue
        cand = _candles_to_df(candles)
        cand = cand[cand.index <= end_ts]
        if len(cand) >= min_bars and (best is None or len(cand) > len(best)):
            best = cand

    if best is None or len(best) < min_bars:
        cached, _prov, _rk = get_best_cached_ohlcv(sym, "1d")
        if cached:
            cand = _candles_to_df(cached)
            cand = cand[cand.index <= end_ts]
            if len(cand) >= min_bars:
                best = cand

    return best if best is not None else pd.DataFrame()


def _candles_to_df(candles: list[dict[str, Any]]) -> pd.DataFrame:
    df = candles_to_ohlcv_df(candles)
    if df.empty:
        return df
    if not isinstance(df.index, pd.DatetimeIndex):
        if df.index.dtype in (int, "int64") and len(df) > 0:
            return pd.DataFrame()
    return df.sort_index()
