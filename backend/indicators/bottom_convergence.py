"""
中期方向线 · 底部收敛（Stage 0）

绿区深度负值 + 带宽挤压：Upper / DIFF / Lower 均在 0 以下，且通道宽度处于近段低分位。
不要求当日同时绿区脱离（那是 Stage 0 → Alert 1 的演化）。
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

SQUEEZE_LOOKBACK = 60
SQUEEZE_PERCENTILE = 0.25
MIN_LOOKBACK_BARS = 25


def _f(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def _all_below_zero(mid: pd.DataFrame) -> bool:
    if mid is None or mid.empty:
        return False
    row = mid.iloc[-1]
    for col in ("upper", "diff", "lower"):
        v = _f(row.get(col))
        if v is None or v >= 0.0:
            return False
    return True


def _band_widths(mid: pd.DataFrame) -> np.ndarray:
    upper = pd.to_numeric(mid["upper"], errors="coerce")
    lower = pd.to_numeric(mid["lower"], errors="coerce")
    widths = (upper - lower).to_numpy(dtype=float)
    return widths[~np.isnan(widths)]


def bottom_convergence_tag(
    mid: pd.DataFrame,
    *,
    lookback: int = SQUEEZE_LOOKBACK,
    squeeze_percentile: float = SQUEEZE_PERCENTILE,
) -> bool:
    """
    末根：Upper/DIFF/Lower 均 < 0，且 (upper-lower) 处于近 lookback 根宽度的低分位（默认 25%）。
    """
    if mid is None or len(mid) < MIN_LOOKBACK_BARS:
        return False
    if not _all_below_zero(mid):
        return False

    widths = _band_widths(mid)
    if len(widths) < MIN_LOOKBACK_BARS:
        return False

    tail = widths[-lookback:] if len(widths) >= lookback else widths
    curr = float(widths[-1])
    if curr <= 0.0:
        return False

    thr = float(np.percentile(tail, squeeze_percentile * 100.0))
    return curr <= thr
