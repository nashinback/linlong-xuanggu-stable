"""Serialize indicator row timestamps for REST / lightweight-charts."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

DAILY_INTERVALS = frozenset({"1d", "5d", "1wk", "1mo", "3mo"})


def is_intraday_interval(interval: str | None) -> bool:
    i = (interval or "1d").strip().lower()
    return bool(i) and i not in DAILY_INTERVALS


def api_time_from_ts(ts: Any, *, intraday: bool) -> str | int | None:
    """Daily → ``YYYY-MM-DD``; intraday → unix seconds (matches Yahoo OHLCV)."""
    if ts is None or pd.isna(ts):
        return None
    if isinstance(ts, (int, np.integer)) and not intraday:
        if int(ts) > 1_000_000_000:
            tsn = pd.to_datetime(int(ts), unit="s", utc=True)
            return tsn.strftime("%Y-%m-%d")
        return None
    if isinstance(ts, (int, np.integer)) and intraday:
        return int(ts)
    tsn = pd.Timestamp(ts)
    if intraday:
        if tsn.tzinfo is None:
            tsn = tsn.tz_localize("UTC")
        else:
            tsn = tsn.tz_convert("UTC")
        return int(tsn.timestamp())
    return tsn.strftime("%Y-%m-%d")
