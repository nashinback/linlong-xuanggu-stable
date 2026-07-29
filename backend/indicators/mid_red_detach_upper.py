"""
中期方向线 · 红区脱离上轨（阶段高点 / 卖出参考）

红柱（DIFF>0）上行时 DIFF 常贴近 UPPER（MB+1.96*stdev）；当 DIFF 开始向下脱离 UPPER、
间距拉大，往往对应阶段高点附近的卖出参考。

与绿区脱离下轨对称：曾贴轨 + 间距明显拉大；可连续多日命中。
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


def _red_detach_upper_core_hit(
    mid: pd.DataFrame,
    *,
    hug_lookback: int = 6,
    hug_ratio: float = 0.12,
    detach_ratio: float = 1.35,
) -> bool:
    """末根红区脱离上轨（不含周末过滤）。"""
    if mid is None or len(mid) < max(25, hug_lookback + 3):
        return False

    tail = mid.tail(hug_lookback + 3)
    diffs: list[float] = []
    uppers: list[float] = []
    gaps: list[float] = []
    for _, row in tail.iterrows():
        d = _f(row.get("diff"))
        up = _f(row.get("upper"))
        if d is None or up is None:
            return False
        diffs.append(d)
        uppers.append(up)
        gaps.append(up - d)

    if len(diffs) < hug_lookback + 2:
        return False

    curr_d, prev_d = diffs[-1], diffs[-2]
    curr_gap, prev_gap = gaps[-1], gaps[-2]
    if curr_d <= 0 or curr_d >= prev_d:
        return False
    if curr_gap <= prev_gap:
        return False

    ref_up = abs(uppers[-2]) or abs(uppers[-1]) or 1.0
    hug_thr = max(0.015, ref_up * hug_ratio)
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


def mid_red_detach_upper_hit(
    mid: pd.DataFrame,
    *,
    hug_lookback: int = 6,
    hug_ratio: float = 0.12,
    detach_ratio: float = 1.35,
) -> bool:
    """
    末根：仍在红区（DIFF>0）、DIFF 回落，且与 UPPER 的间距由「贴近」转为「脱离」。
    末根若为美东周末则不命中。
    """
    if mid is None or len(mid) < 1:
        return False
    if _is_us_weekend(mid.index[-1]):
        return False
    return _red_detach_upper_core_hit(
        mid,
        hug_lookback=hug_lookback,
        hug_ratio=hug_ratio,
        detach_ratio=detach_ratio,
    )


def mid_red_detach_upper_consecutive_days(
    mid: pd.DataFrame,
    *,
    hug_lookback: int = 6,
    hug_ratio: float = 0.12,
    detach_ratio: float = 1.35,
) -> int:
    """
    末根处于红区脱离上轨命中时，向前统计连续命中交易日数（跨周末不断档，周末不计入天数）。
    末根未命中时返回 0。
    """
    if mid is None or len(mid) < 1 or not mid_red_detach_upper_hit(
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
        if not _red_detach_upper_core_hit(
            sub,
            hug_lookback=hug_lookback,
            hug_ratio=hug_ratio,
            detach_ratio=detach_ratio,
        ):
            break
        count += 1
    return count
