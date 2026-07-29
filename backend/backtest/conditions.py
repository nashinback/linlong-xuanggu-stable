"""回测买入/卖出条件判断。"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from indicators.decision_curve import DecisionCurveParams
from screener.juece_cross_events import juece_crossover, juece_crossunder
from screener.sanzu_scan_decision import tri_indicator_buy_hit, tri_indicator_sell_hit

_DEFAULT = DecisionCurveParams()


def _f(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def _row_val(row: pd.Series, key: str) -> float | None:
    return _f(row.get(key))


def _prev_val(frame: pd.DataFrame, i: int, key: str) -> float | None:
    if i <= 0:
        return None
    return _f(frame.iloc[i - 1].get(key))


def _juece_cross_flags(dec: pd.DataFrame, i: int) -> dict[str, bool]:
    d = dec.iloc[i]
    prev_d = dec.iloc[i - 1] if i > 0 else d
    pj = _row_val(prev_d, "juece")
    j = _row_val(d, "juece")
    return {
        "B": juece_crossover(pj, j, _DEFAULT.line_b),
        "A": juece_crossover(pj, j, _DEFAULT.line_a),
        "S": juece_crossunder(pj, j, _DEFAULT.line_s),
        "C": juece_crossunder(pj, j, _DEFAULT.line_c),
    }


def _scores_at_bar(mid: pd.Series, sat: pd.Series) -> dict[str, Any]:
    return {
        "trend": str(mid.get("trend") or ""),
        "satSignal": str(sat.get("sat_signal") or ""),
        "mb": mid.get("mb"),
    }


def check_buy_conditions(
    mid: pd.DataFrame,
    sat: pd.DataFrame,
    dec: pd.DataFrame,
    ohlcv: pd.DataFrame,
    i: int,
    conditions: dict[str, bool],
    logic: str,
) -> tuple[bool, list[str]]:
    """返回 (是否满足, 触发标签列表)。"""
    active = [k for k, on in conditions.items() if on]
    if not active:
        return False, []
    m = mid.iloc[i]
    s = sat.iloc[i]
    d = dec.iloc[i]
    hits: list[str] = []
    prev_d = dec.iloc[i - 1] if i > 0 else d
    prev_m = mid.iloc[i - 1] if i > 0 else m

    for cond in active:
        ok = False
        if cond == "mid_red":
            ok = str(m.get("trend") or "") == "up" or (_row_val(m, "diff") or 0) > 0
            label = "方向红柱"
        elif cond == "sat_hot":
            sat_v = _row_val(s, "sat")
            ok = str(s.get("sat_signal") or "") == "hot" or (sat_v is not None and sat_v >= 1.0)
            label = "sat热"
        elif cond == "juece_cross_b":
            ok = juece_crossover(_row_val(prev_d, "juece"), _row_val(d, "juece"), _DEFAULT.line_b)
            label = "Juece上穿36"
        elif cond == "juece_cross_a":
            ok = juece_crossover(_row_val(prev_d, "juece"), _row_val(d, "juece"), _DEFAULT.line_a)
            label = "Juece上穿44"
        elif cond == "diff_golden_cross":
            ok = juece_crossover(_row_val(prev_m, "diff"), _row_val(m, "diff"), 0.0)
            label = "DIFF上穿0"
        elif cond == "juece_44_71":
            jv = _row_val(d, "juece")
            ok = jv is not None and 44.0 <= jv <= 71.0
            label = "Juece44-71"
        elif cond == "tri_indicator_buy":
            ok = tri_indicator_buy_hit(_scores_at_bar(m, s), juece_cross=_juece_cross_flags(dec, i))
            label = "三指标买"
        else:
            label = cond
        if ok:
            hits.append(label)

    if logic.upper() == "OR":
        return len(hits) > 0, hits
    return len(hits) == len(active), hits


def _mid_red_to_green(prev_m: pd.Series, m: pd.Series) -> bool:
    """S-MD-01：DIFF 由正（红柱）转负（绿柱）当日。"""
    p = _row_val(prev_m, "diff")
    c = _row_val(m, "diff")
    if p is not None and c is not None:
        return p > 0 and c < 0
    prev_up = str(prev_m.get("trend") or "") == "up"
    curr_down = str(m.get("trend") or "") == "down"
    return prev_up and curr_down


def _upper_cross_below_zero(prev_m: pd.Series, m: pd.Series) -> bool:
    """S-MD-02：UPPER 由 ≥0 跌破零轴当日。"""
    p = _row_val(prev_m, "upper")
    c = _row_val(m, "upper")
    if p is None or c is None:
        return False
    return p >= 0 and c < 0


def check_sell_conditions(
    mid: pd.DataFrame,
    sat: pd.DataFrame,
    dec: pd.DataFrame,
    ohlcv: pd.DataFrame,
    i: int,
    conditions: dict[str, bool],
) -> tuple[bool, list[str]]:
    active = [k for k, on in conditions.items() if on]
    if not active:
        return False, []
    m = mid.iloc[i]
    s = sat.iloc[i]
    d = dec.iloc[i]
    prev_d = dec.iloc[i - 1] if i > 0 else d
    prev_m = mid.iloc[i - 1] if i > 0 else m
    hits: list[str] = []

    for cond in active:
        ok = False
        if cond == "mid_green":
            ok = _mid_red_to_green(prev_m, m)
            label = "方向转绿"
        elif cond == "juece_cross_s":
            ok = juece_crossunder(_row_val(prev_d, "juece"), _row_val(d, "juece"), _DEFAULT.line_s)
            label = "Juece下穿56"
        elif cond == "juece_cross_c":
            ok = juece_crossunder(_row_val(prev_d, "juece"), _row_val(d, "juece"), _DEFAULT.line_c)
            label = "Juece下穿71"
        elif cond == "upper_below_zero":
            ok = _upper_cross_below_zero(prev_m, m)
            label = "黄线跌破0"
        elif cond == "red_divergence":
            ok = _red_bar_divergence(mid, ohlcv, i)
            label = "红柱顶背离"
        elif cond == "tri_indicator_sell":
            ok = tri_indicator_sell_hit(_scores_at_bar(m, s), juece_cross=_juece_cross_flags(dec, i))
            label = "三指标卖"
        else:
            label = cond
        if ok:
            hits.append(label)
    return len(hits) > 0, hits


def _red_bar_divergence(mid: pd.DataFrame, ohlcv: pd.DataFrame, i: int) -> bool:
    """简化：最近两个红柱峰 DIFF 降低而收盘价创新高。"""
    if i < 3:
        return False
    peaks: list[tuple[int, float, float]] = []
    for j in range(max(1, i - 40), i + 1):
        diff = _row_val(mid.iloc[j], "diff")
        if diff is None or diff <= 0:
            continue
        cl = _f(ohlcv.iloc[j].get("close"))
        if cl is None:
            continue
        peaks.append((j, diff, cl))
    if len(peaks) < 2:
        return False
    p1, p2 = peaks[-2], peaks[-1]
    return p2[1] < p1[1] and p2[2] > p1[2]
