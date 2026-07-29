"""
中期方向线 · 绿区脱离下轨（阶段低点参考）

绿柱（DIFF<0）下行时 DIFF 常贴近 LOWER（MB-1.96*stdev）；当 DIFF 开始向上脱离 LOWER、
间距拉大，往往对应图示「黑圈」附近的阶段低点。
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

import pandas as pd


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


def _index_to_date(ts: Any) -> date | None:
    if ts is None:
        return None
    if isinstance(ts, pd.Timestamp):
        return ts.date()
    if isinstance(ts, datetime):
        return ts.date()
    if isinstance(ts, date):
        return ts
    s = str(ts).strip()[:10]
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    return None


def _is_us_weekend(ts: Any) -> bool:
    d = _index_to_date(ts)
    return d is not None and d.weekday() >= 5


def _green_detach_lower_core_hit(
    mid: pd.DataFrame,
    *,
    hug_lookback: int = 6,
    hug_ratio: float = 0.12,
    detach_ratio: float = 1.35,
) -> bool:
    """末根绿区脱离下轨（不含周末过滤）。"""
    if mid is None or len(mid) < max(25, hug_lookback + 3):
        return False

    tail = mid.tail(hug_lookback + 3)
    diffs: list[float] = []
    lowers: list[float] = []
    gaps: list[float] = []
    for _, row in tail.iterrows():
        d = _f(row.get("diff"))
        lo = _f(row.get("lower"))
        if d is None or lo is None:
            return False
        diffs.append(d)
        lowers.append(lo)
        gaps.append(d - lo)

    if len(diffs) < hug_lookback + 2:
        return False

    curr_d, prev_d = diffs[-1], diffs[-2]
    curr_gap, prev_gap = gaps[-1], gaps[-2]
    if curr_d is None or prev_d is None:
        return False
    if curr_d >= 0 or curr_d <= prev_d:
        return False
    if curr_gap <= prev_gap:
        return False

    ref_lo = abs(lowers[-2]) or abs(lowers[-1]) or 1.0
    hug_thr = max(0.015, ref_lo * hug_ratio)
    prior = gaps[-(hug_lookback + 1) : -1]
    if not prior:
        return False
    was_hugging = min(prior) <= hug_thr
    if not was_hugging:
        return False
    prior_min = min(prior)
    prior_max = max(prior)
    widened_from_hug = curr_gap >= max(
        prior_max * detach_ratio, prior_min + hug_thr * 0.5
    )
    return widened_from_hug


def mid_green_detach_lower_hit(
    mid: pd.DataFrame,
    *,
    hug_lookback: int = 6,
    hug_ratio: float = 0.12,
    detach_ratio: float = 1.35,
) -> bool:
    """
    末根：仍在绿区（DIFF<0）、DIFF 回升，且与 LOWER 的间距由「贴近」转为「脱离」。
    """
    return _green_detach_lower_core_hit(
        mid,
        hug_lookback=hug_lookback,
        hug_ratio=hug_ratio,
        detach_ratio=detach_ratio,
    )


def mid_green_detach_lower_consecutive_days(
    mid: pd.DataFrame,
    *,
    hug_lookback: int = 6,
    hug_ratio: float = 0.12,
    detach_ratio: float = 1.35,
) -> int:
    """
    末根处于绿区脱离下轨命中时，向前统计连续命中交易日数（跨周末不断档，周末不计入天数）。
    末根未命中时返回 0。
    """
    if mid is None or len(mid) < 1 or not mid_green_detach_lower_hit(
        mid,
        hug_lookback=hug_lookback,
        hug_ratio=hug_ratio,
        detach_ratio=detach_ratio,
    ):
        return 0

    count = 0
    for i in range(len(mid) - 1, -1, -1):
        if _is_us_weekend(mid.index[i]):
            continue
        sub = mid.iloc[: i + 1]
        if not _green_detach_lower_core_hit(
            sub,
            hug_lookback=hug_lookback,
            hug_ratio=hug_ratio,
            detach_ratio=detach_ratio,
        ):
            break
        count += 1
    return count
