"""
扫描命中行的 K 线形态参考标签（不改 triBuyHit / triSellHit）。

结构类（近 N 日高低点线性回归）：
- **下降结构**：高点、低点斜率均 < 0
- **上升结构**：高点、低点斜率均 > 0

动能类（中期方向线 DIFF / MB）：
- **反弹未确认**：MB < 0，或 DIFF 翻红 ≤ 3 根
- **反弹确认**：MB ≥ 0 且 DIFF 翻红 ≥ 4 根（与反弹未确认互斥）
- **回调未确认**：MB > 0 且 DIFF 翻绿 1–3 根
- **上升乏力**：上升结构 + 饱和度非 hot + 末根 DIFF>0 且连续 3 根柱缩短
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

STRUCTURE_WINDOW = 20
BOUNCE_MAX_RED_BARS = 3
BOUNCE_CONFIRM_MIN_RED_BARS = 4
PULLBACK_MAX_GREEN_BARS = 3
DIFF_SHRINK_BARS = 3

TAG_DESCENDING_STRUCTURE = "下降结构"
TAG_ASCENDING_STRUCTURE = "上升结构"
TAG_BOUNCE_UNCONFIRMED = "反弹未确认"
TAG_BOUNCE_CONFIRMED = "反弹确认"
TAG_PULLBACK_UNCONFIRMED = "回调未确认"
TAG_ASCENDING_EXHAUSTION = "上升乏力"


def _linreg_slope(y: np.ndarray) -> float:
    """y 对 x=0..n-1 的 OLS 斜率。"""
    n = len(y)
    if n < 2:
        return float("nan")
    x = np.arange(n, dtype=float)
    x_mean = x.mean()
    y_mean = float(np.nanmean(y))
    denom = float(((x - x_mean) ** 2).sum())
    if denom == 0.0:
        return 0.0
    return float(((x - x_mean) * (y - y_mean)).sum() / denom)


def descending_structure_tag(ohlcv: pd.DataFrame, *, window: int = STRUCTURE_WINDOW) -> bool:
    """近 window 根 K 线：高点、低点回归斜率均 < 0。"""
    if ohlcv is None or len(ohlcv) < window:
        return False
    tail = ohlcv.tail(window)
    h = pd.to_numeric(tail["high"], errors="coerce").to_numpy(dtype=float)
    low = pd.to_numeric(tail["low"], errors="coerce").to_numpy(dtype=float)
    if np.isnan(h).any() or np.isnan(low).any():
        return False
    return _linreg_slope(h) < 0.0 and _linreg_slope(low) < 0.0


def ascending_structure_tag(ohlcv: pd.DataFrame, *, window: int = STRUCTURE_WINDOW) -> bool:
    """近 window 根 K 线：高点、低点回归斜率均 > 0。"""
    if ohlcv is None or len(ohlcv) < window:
        return False
    tail = ohlcv.tail(window)
    h = pd.to_numeric(tail["high"], errors="coerce").to_numpy(dtype=float)
    low = pd.to_numeric(tail["low"], errors="coerce").to_numpy(dtype=float)
    if np.isnan(h).any() or np.isnan(low).any():
        return False
    return _linreg_slope(h) > 0.0 and _linreg_slope(low) > 0.0


def _diff_red_streak(diff: pd.Series) -> int:
    """末根起连续 DIFF>0 的根数（末根非红则 0）。"""
    arr = pd.to_numeric(diff, errors="coerce").to_numpy(dtype=float)
    if len(arr) == 0 or np.isnan(arr[-1]) or arr[-1] <= 0.0:
        return 0
    streak = 0
    for v in reversed(arr):
        if np.isnan(v) or v <= 0.0:
            break
        streak += 1
    return streak


def _diff_green_streak(diff: pd.Series) -> int:
    """末根起连续 DIFF≤0 的根数（末根非绿则 0）。"""
    arr = pd.to_numeric(diff, errors="coerce").to_numpy(dtype=float)
    if len(arr) == 0 or np.isnan(arr[-1]) or arr[-1] > 0.0:
        return 0
    streak = 0
    for v in reversed(arr):
        if np.isnan(v) or v > 0.0:
            break
        streak += 1
    return streak


def _last_mb(mid: pd.DataFrame) -> float | None:
    if mid is None or mid.empty:
        return None
    mb = mid.iloc[-1].get("mb")
    if mb is None or not pd.notna(mb):
        return None
    return float(mb)


def bounce_unconfirmed_tag(
    mid: pd.DataFrame,
    *,
    max_red_bars: int = BOUNCE_MAX_RED_BARS,
) -> bool:
    """MB<0，或末根 DIFF 翻红不超过 max_red_bars 根。"""
    if mid is None or mid.empty or "diff" not in mid.columns:
        return False
    mb = _last_mb(mid)
    if mb is not None and mb < 0.0:
        return True
    streak = _diff_red_streak(mid["diff"])
    return 0 < streak <= max_red_bars


def bounce_confirmed_tag(
    mid: pd.DataFrame,
    *,
    min_red_bars: int = BOUNCE_CONFIRM_MIN_RED_BARS,
) -> bool:
    """MB≥0 且 DIFF 翻红 ≥ min_red_bars 根（与反弹未确认互斥）。"""
    if mid is None or mid.empty or "diff" not in mid.columns:
        return False
    if bounce_unconfirmed_tag(mid):
        return False
    mb = _last_mb(mid)
    if mb is None or mb < 0.0:
        return False
    return _diff_red_streak(mid["diff"]) >= min_red_bars


def pullback_unconfirmed_tag(
    mid: pd.DataFrame,
    *,
    max_green_bars: int = PULLBACK_MAX_GREEN_BARS,
) -> bool:
    """MB>0 且末根 DIFF 翻绿 1–max_green_bars 根（涨中浅回调）。"""
    if mid is None or mid.empty or "diff" not in mid.columns:
        return False
    mb = _last_mb(mid)
    if mb is None or mb <= 0.0:
        return False
    streak = _diff_green_streak(mid["diff"])
    return 0 < streak <= max_green_bars


def ascending_exhaustion_tag(
    ohlcv: pd.DataFrame,
    mid: pd.DataFrame,
    *,
    sat_hot: bool = False,
    shrink_bars: int = DIFF_SHRINK_BARS,
) -> bool:
    """上升结构 + 非 sat 热 + 末根 DIFF>0 且连续 shrink_bars 根柱缩短。"""
    if not ascending_structure_tag(ohlcv):
        return False
    if sat_hot:
        return False
    if mid is None or mid.empty or "diff" not in mid.columns:
        return False
    diff = pd.to_numeric(mid["diff"], errors="coerce")
    need = shrink_bars + 1
    if len(diff) < need:
        return False
    tail = diff.iloc[-need:]
    if any(pd.isna(tail)):
        return False
    if float(tail.iloc[-1]) <= 0.0:
        return False
    vals = [float(x) for x in tail]
    for i in range(1, len(vals)):
        if vals[i] >= vals[i - 1]:
            return False
    return True


def compute_chart_context_tags(
    ohlcv: pd.DataFrame,
    mid: pd.DataFrame,
    *,
    sat_hot: bool = False,
) -> dict[str, Any]:
    """返回布尔标记 + 中文标签列表（供扫描 SSE / API）；允许多标签并存。"""
    descending = descending_structure_tag(ohlcv)
    ascending = ascending_structure_tag(ohlcv)
    bounce_unconf = bounce_unconfirmed_tag(mid)
    bounce_conf = bounce_confirmed_tag(mid)
    pullback_unconf = pullback_unconfirmed_tag(mid)
    ascending_exhaust = ascending_exhaustion_tag(ohlcv, mid, sat_hot=sat_hot)

    tags_zh: list[str] = []
    if descending:
        tags_zh.append(TAG_DESCENDING_STRUCTURE)
    if ascending:
        tags_zh.append(TAG_ASCENDING_STRUCTURE)
    if bounce_unconf:
        tags_zh.append(TAG_BOUNCE_UNCONFIRMED)
    if bounce_conf:
        tags_zh.append(TAG_BOUNCE_CONFIRMED)
    if pullback_unconf:
        tags_zh.append(TAG_PULLBACK_UNCONFIRMED)
    if ascending_exhaust:
        tags_zh.append(TAG_ASCENDING_EXHAUSTION)

    return {
        "descendingStructure": descending,
        "ascendingStructure": ascending,
        "bounceUnconfirmed": bounce_unconf,
        "bounceConfirmed": bounce_conf,
        "pullbackUnconfirmed": pullback_unconf,
        "ascendingExhaustion": ascending_exhaust,
        "chartTagsZh": tags_zh,
    }
