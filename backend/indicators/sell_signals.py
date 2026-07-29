"""
PRD 15 类卖出信号 — **基线实现**（与麟龙三指标快照组合推导）。

- 每条信号：`id`（稳定英文码）、`labelZh`、`stars`（1～3）。
- `urgency_score`：0～100，由触发条目的星级与数量加权后封顶。
- **S08（饱和度过热）已停用**：作者 TradingView「饱和度」为真时表示买入参考，不再作为「过热卖出」触发。
- 与三指标或产品说明冲突时，以 `docs/SPEC_AUTHORITY.md` 为准调整触发条件。
"""

from __future__ import annotations

from typing import Any, TypedDict

from indicators.decision_curve import DecisionCurveParams


class SellSignalHit(TypedDict):
    id: str
    labelZh: str
    stars: int


CATALOG_VERSION = "baseline_v1"

# 15 条：与 evaluate 逻辑一一对应，供 `/docs` 与前端展示「可配置清单」。
SELL_SIGNAL_CATALOG: list[dict[str, Any]] = [
    {"id": "S01_MID_BEAR", "labelZh": "中期方向转空", "stars": 3},
    {"id": "S02_MID_FLAT_WEAK", "labelZh": "中期走平且决策偏弱", "stars": 1},
    {"id": "S03_P_EXTREME", "labelZh": "决策分 P 极低", "stars": 3},
    {"id": "S04_P_LOW", "labelZh": "决策分 P 偏低", "stars": 2},
    {"id": "S05_P_MOD_EXIT", "labelZh": "P 中等偏弱且非多头", "stars": 1},
    {"id": "S06_JUECE_BREAK_C", "labelZh": "决策值跌破 C 线", "stars": 3},
    {"id": "S07_JUECE_BELOW_AVE", "labelZh": "决策值低于平滑线", "stars": 2},
    {"id": "S08_SAT_THERMAL", "labelZh": "饱和度极端过热", "stars": 3},
    {"id": "S09_SAT_HOT_NOT_UP", "labelZh": "量能偏热但中期非涨", "stars": 2},
    {"id": "S10_SAT_COLD_DOWN", "labelZh": "量能偏冷叠加中期向下", "stars": 2},
    {"id": "S11_SAT_COLD_FLAT", "labelZh": "量能偏冷且中期走平", "stars": 1},
    {"id": "S12_PRICE_UPPER_BAND", "labelZh": "贴近中期上沿（超买压力）", "stars": 2},
    {"id": "S13_PRICE_LOWER_BAND", "labelZh": "贴近中期下沿（破位风险）", "stars": 3},
    {"id": "S14_DOUBLE_MID_P", "labelZh": "中期向下且 P 走弱", "stars": 2},
    {"id": "S15_BULL_PULLBACK", "labelZh": "中期仍涨但 P 回落（获利回吐预警）", "stars": 2},
]

# C 线：Juece 下穿 71 → 弱势警示（与 TV / DecisionCurveParams.line_c 一致）
_LINE_C = float(DecisionCurveParams().line_c)


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v:  # NaN
        return None
    return v


def _i(x: Any) -> int | None:
    if x is None:
        return None
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def sell_toggles_from_prefs(prefs: dict[str, Any] | None) -> dict[str, bool] | None:
    """
    Read `sellSignalToggles` from user prefs: { signal_id: bool }.
    False = user disabled that signal for portfolio scan / indicators / SSE.
    Missing keys default to enabled inside `evaluate_sell_snapshot`.
    Returns None if prefs omit toggles or object is empty (all signals on).
    """
    if not prefs:
        return None
    raw = prefs.get("sellSignalToggles")
    if not isinstance(raw, dict) or not raw:
        return None
    out: dict[str, bool] = {}
    for k, v in raw.items():
        if not isinstance(k, str):
            continue
        if isinstance(v, bool):
            out[k] = v
        elif isinstance(v, (int, float)) and v in (0, 1):
            out[k] = bool(int(v))
        elif isinstance(v, str):
            low = v.strip().lower()
            if low in ("0", "false", "no", "off", ""):
                out[k] = False
            elif low in ("1", "true", "yes", "on"):
                out[k] = True
    return out if out else None


def evaluate_sell_snapshot(
    scores: dict[str, Any],
    toggles: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """
    Input: last-bar `scores` from screener engine (trend, sat, satSignal, p, juece, jueceA, close, diff, mb, upper, lower).
    Optional `toggles`: signal id -> False 则不计入 signals 与 urgency_score。
    Output: { signals: [SellSignalHit, ...], urgency_score: int, catalogVersion: str }
    """
    trend = str(scores.get("trend") or "flat")
    p = _i(scores.get("p"))
    sat = _f(scores.get("sat"))
    sig = str(scores.get("satSignal") or "no_volume")
    juece = _f(scores.get("juece"))
    juece_a = _f(scores.get("jueceA"))
    close = _f(scores.get("close"))
    upper = _f(scores.get("upper"))
    lower = _f(scores.get("lower"))

    hits: list[SellSignalHit] = []

    def add(hit_id: str, label_zh: str, stars: int) -> None:
        hits.append({"id": hit_id, "labelZh": label_zh, "stars": max(1, min(3, stars))})

    # S01
    if trend == "down":
        add("S01_MID_BEAR", "中期方向转空", 3)
    # S02
    if trend == "flat" and p is not None and p <= 8:
        add("S02_MID_FLAT_WEAK", "中期走平且决策偏弱", 1)
    # S03 / S04 / S05 (mutually exclusive bands on p)
    if p is not None:
        if p <= 5:
            add("S03_P_EXTREME", "决策分 P 极低", 3)
        elif p <= 9:
            add("S04_P_LOW", "决策分 P 偏低", 2)
        elif p <= 12 and trend != "up":
            add("S05_P_MOD_EXIT", "P 中等偏弱且非多头", 1)
    # S06 / S07
    if juece is not None and juece < _LINE_C:
        add("S06_JUECE_BREAK_C", "决策值跌破 C 线", 3)
    elif juece is not None and juece_a is not None and juece < juece_a:
        add("S07_JUECE_BELOW_AVE", "决策值低于平滑线", 2)
    # S08 已停用：旧基线将高 SAT 当作「过热卖出」；作者 TV 饱和度为真表示买入参考，不再触发本项。
    if sig == "hot" and trend != "up":
        add("S09_SAT_HOT_NOT_UP", "量能偏热但中期非涨", 2)
    # S10 / S11
    if sig == "cold" and trend == "down":
        add("S10_SAT_COLD_DOWN", "量能偏冷叠加中期向下", 2)
    elif sig == "cold" and trend == "flat":
        add("S11_SAT_COLD_FLAT", "量能偏冷且中期走平", 1)
    # S12 / S13
    if close is not None and upper is not None and upper != 0 and close >= upper * 0.998:
        add("S12_PRICE_UPPER_BAND", "贴近中期上沿（超买压力）", 2)
    if close is not None and lower is not None and close <= lower * 1.002:
        add("S13_PRICE_LOWER_BAND", "贴近中期下沿（破位风险）", 3)
    # S14 / S15
    if trend == "down" and p is not None and p <= 15:
        add("S14_DOUBLE_MID_P", "中期向下且 P 走弱", 2)
    if trend == "up" and p is not None and p <= 10:
        add("S15_BULL_PULLBACK", "中期仍涨但 P 回落（获利回吐预警）", 2)

    # De-duplicate by id (keep max stars)
    by_id: dict[str, SellSignalHit] = {}
    for h in hits:
        hid = h["id"]
        if hid not in by_id or h["stars"] > by_id[hid]["stars"]:
            by_id[hid] = h
    uniq = list(by_id.values())

    if toggles:
        uniq = [h for h in uniq if toggles.get(h["id"], True)]

    # Urgency: stars sum + breadth; cap 100
    star_sum = sum(h["stars"] for h in uniq)
    breadth = len(uniq)
    urgency = min(100, star_sum * 5 + breadth * 3)

    return {
        "signals": uniq,
        "urgency_score": int(urgency),
        "catalogVersion": CATALOG_VERSION,
    }


def catalog_for_api() -> dict[str, Any]:
    return {"version": CATALOG_VERSION, "items": list(SELL_SIGNAL_CATALOG)}
