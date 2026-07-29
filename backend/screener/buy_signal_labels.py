"""麟龙买入侧标签与 scan 快照字段（自选 buy_scan / 持仓 sell_scan 共用）。"""

from __future__ import annotations

from typing import Any


def buy_label_zh(snap: dict[str, Any]) -> tuple[bool, str]:
    """返回 (canBuy, 中文标签)。"""
    tri = bool(snap.get("triBuyHit"))
    buy = bool(snap.get("buyHit"))
    add = bool(snap.get("addHit"))
    if tri:
        return True, "可买入·三指标买"
    if buy and add:
        return True, "可关注·买B+加仓A"
    if buy:
        return True, "可关注·买B"
    if add:
        return True, "可关注·加仓A"
    return False, "暂不可买"


def buy_reason_zh(snap: dict[str, Any]) -> str:
    """人类可读的买入标签成因（与三指标买、Juece 穿越区分）。"""
    if not snap.get("ok"):
        return "数据未成功计算"
    scores = snap.get("scores") or {}
    trend = str(scores.get("trend") or "—")
    sat = str(scores.get("satSignal") or "—")
    jx = snap.get("jueceCrossLabels") or []
    tri = bool(snap.get("triBuyHit"))
    buy = bool(snap.get("buyHit"))
    add = bool(snap.get("addHit"))

    if tri:
        return (
            "三指标买（triBuyHit）：中期红柱 trend=up + 饱和度 sat=hot + 末根 Juece 上穿买B(36)或加仓A(44) 同时成立。"
            f" 当前：中期={trend}，sat={sat}"
            + (f"，Juece {','.join(jx)}" if jx else "")
        )

    parts: list[str] = []
    if buy:
        parts.append("末根 Juece 上穿 36（买B 线）— 仅决策曲线单信号")
    if add:
        parts.append("末根 Juece 上穿 44（加仓A 线）")
    if parts:
        gaps: list[str] = []
        if trend != "up":
            gaps.append(f"中期={trend}（三指标买须 up/红柱，绿柱时即使买B也仅为「可关注」）")
        if sat != "hot":
            gaps.append(f"sat={sat}（三指标买须 hot）")
        if not buy and not add:
            gaps.append("末根无 Juece 上穿 B/A")
        suffix = f" 未达三指标买：{'；'.join(gaps)}" if gaps else ""
        return "；".join(parts) + suffix

    missing: list[str] = []
    if trend != "up":
        missing.append(f"中期非红柱(当前 {trend})")
    if sat != "hot":
        missing.append(f"饱和度非 hot(当前 {sat})")
    if not buy and not add:
        missing.append("末根无 Juece 上穿买B/加仓A")
    return "暂不可买：" + ("；".join(missing) if missing else "三指标与 Juece 买入信号均未满足")


def buy_fields_from_snap(snap: dict[str, Any]) -> dict[str, Any]:
    """从 scan_symbol_indicators 快照提取买卖侧价带与标签字段。"""
    if not snap.get("ok"):
        return {"canBuy": False, "buyLabelZh": "—"}
    can_buy, label = buy_label_zh(snap)
    scores = snap.get("scores") or {}
    pz = snap.get("priceZones") or {}
    return {
        "canBuy": can_buy,
        "buyLabelZh": label,
        "buyReasonZh": buy_reason_zh(snap),
        "triBuyHit": bool(snap.get("triBuyHit")),
        "buyHit": bool(snap.get("buyHit")),
        "addHit": bool(snap.get("addHit")),
        "p": scores.get("p"),
        "currentPrice": pz.get("currentPrice") or pz.get("lastClose") or scores.get("close"),
        "lastClose": pz.get("lastClose") or pz.get("currentPrice") or scores.get("close"),
        "buyLo": pz.get("buyLo"),
        "buyHi": pz.get("buyHi"),
        "sellLo": pz.get("sellLo"),
        "sellHi": pz.get("sellHi"),
        "supportNoteZh": pz.get("supportNoteZh"),
        "resistanceNoteZh": pz.get("resistanceNoteZh"),
        "weeklySupportLo": pz.get("weeklySupportLo"),
        "weeklySupportHi": pz.get("weeklySupportHi"),
        "weeklyResistanceLo": pz.get("weeklyResistanceLo"),
        "weeklyResistanceHi": pz.get("weeklyResistanceHi"),
        "weeklySupportNoteZh": pz.get("weeklySupportNoteZh"),
        "weeklyResistanceNoteZh": pz.get("weeklyResistanceNoteZh"),
        "zoneSummaryZh": pz.get("zoneSummaryZh"),
        "pe": pz.get("pe"),
        "pb": pz.get("pb"),
        "peMedian5y": pz.get("peMedian5y"),
        "pbMedian5y": pz.get("pbMedian5y"),
        "peTierZh": pz.get("peTierZh"),
        "pePositionPct": pz.get("pePositionPct"),
        "pbTierZh": pz.get("pbTierZh"),
        "pbPositionPct": pz.get("pbPositionPct"),
        "combinedPositionPct": pz.get("combinedPositionPct"),
        "valueNoteZh": pz.get("valueNoteZh"),
    }
