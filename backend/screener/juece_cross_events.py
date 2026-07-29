"""
决策曲线 Juece 穿越事件（与 TradingView Pine 一致）：

- 上穿 36 → 买入 (B)
- 上穿 44 → 加仓 (A)
- 下穿 56 → 卖出 (S)
- 下穿 71 → 清盘 (C)

`ta.crossover(a,b)`：上一根 a ≤ b、当根 a > b。
`ta.crossunder(a,b)`：上一根 a ≥ b、当根 a < b（同 `crossover(b,a)`）。
"""

from __future__ import annotations

import math
from typing import Any, Literal

from indicators.decision_curve import DecisionCurveParams

_DEFAULT = DecisionCurveParams()


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def juece_crossover(prev: float | None, curr: float | None, line: float) -> bool:
    """Juece 上穿 line。"""
    p, c = _f(prev), _f(curr)
    if p is None or c is None:
        return False
    return p <= line and c > line


def juece_crossunder(prev: float | None, curr: float | None, line: float) -> bool:
    """Juece 下穿 line。"""
    p, c = _f(prev), _f(curr)
    if p is None or c is None:
        return False
    return p >= line and c < line


def juece_cross_on_last_bar(
    prev_juece: float | None,
    curr_juece: float | None,
    lines: DecisionCurveParams | None = None,
) -> dict[str, bool]:
    L = lines or _DEFAULT
    return {
        "B": juece_crossover(prev_juece, curr_juece, L.line_b),
        "A": juece_crossover(prev_juece, curr_juece, L.line_a),
        "S": juece_crossunder(prev_juece, curr_juece, L.line_s),
        "C": juece_crossunder(prev_juece, curr_juece, L.line_c),
    }


def juece_cross_labels(cross: dict[str, bool]) -> list[str]:
    order: list[tuple[str, str]] = [("B", "买入B"), ("A", "加仓A"), ("S", "卖出S"), ("C", "清盘C")]
    return [label for key, label in order if cross.get(key)]


def scan_decision_from_juece_cross(cross: dict[str, bool]) -> str:
    """SSE `scanDecision` 主标签（同根多信号按优先级：C > S > B > A）。"""
    if cross.get("C"):
        return "clear"
    if cross.get("S"):
        return "sell"
    if cross.get("B"):
        return "buy"
    if cross.get("A"):
        return "add"
    return "none"


def mid_green_to_red_on_last_bar(prev_diff: float | None, curr_diff: float | None) -> bool:
    """中期方向：绿柱→红柱，即 DIFF 由 ≤0 转为 >0。"""
    p, c = _f(prev_diff), _f(curr_diff)
    if p is None or c is None:
        return False
    return p <= 0.0 and c > 0.0


def sat_appeared_on_last_bar(prev_sat: float | None, curr_sat: float | None) -> bool:
    """饱和度由 0→1（刚出现 hot）。"""
    p, c = _f(prev_sat), _f(curr_sat)
    if p is None or c is None:
        return False
    return p < 0.5 and c >= 0.5


def green_to_red_sat_hit(
    *,
    green_to_red: bool,
    sat_hot: bool,
    sat_appeared: bool,
    require_sat_appear: bool = False,
) -> bool:
    """Finviz 后精筛：绿转红 + 饱和度 hot；`require_sat_appear=True` 时须 sat 0→1。"""
    if not green_to_red:
        return False
    if require_sat_appear:
        return sat_appeared
    return sat_hot

def scan_emit_hit(
    *,
    intersect_with_indicators: bool,
    scan_mode: str,
    juece_cross: dict[str, bool],
    green_to_red_sat_hit_flag: bool,
    mid_green_detach_hit_flag: bool = False,
    mid_red_detach_upper_hit_flag: bool = False,
    tri_buy_hit: bool,
    tri_sell_hit: bool,
) -> bool:
    mode = (scan_mode or "default").strip().lower()
    if mode == "green_to_red_sat" or mode == "green_to_red_sat_strict":
        return green_to_red_sat_hit_flag
    if mode == "mid_green_detach":
        return mid_green_detach_hit_flag
    if mode == "mid_red_detach":
        return mid_red_detach_upper_hit_flag

    any_juece = any(juece_cross.get(k) for k in ("B", "A", "S", "C"))
    if not intersect_with_indicators:
        return True
    return any_juece or tri_buy_hit or tri_sell_hit or green_to_red_sat_hit_flag or mid_green_detach_hit_flag
