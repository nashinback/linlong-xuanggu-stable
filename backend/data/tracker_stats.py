"""信号追踪器汇总统计。"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

_PERIOD_KEYS = [
    ("1d", "return_1d"),
    ("2d", "return_2d"),
    ("3d", "return_3d"),
    ("4d", "return_4d"),
    ("1w", "return_1w"),
    ("2w", "return_2w"),
    ("1m", "return_1m"),
]


def _signal_key(signals: list[str]) -> str:
    if not signals:
        return "（无信号）"
    return "+".join(sorted(signals))


# 信号追踪器仅验证买入侧穿越；卖出 S/C 由持仓/扫描卖出提示承担
_JUECE_BUY_CROSS_LABELS = ("买入B", "加仓A")


def _parse_signals(raw: Any) -> list[str]:
    sigs = raw or []
    if isinstance(sigs, str):
        try:
            sigs = json.loads(sigs)
        except json.JSONDecodeError:
            sigs = []
    if not isinstance(sigs, list):
        return []
    return [str(s) for s in sigs if s]


def compute_juece_cross_stats(
    rows: list[dict[str, Any]],
    *,
    period: str = "1w",
) -> list[dict[str, Any]]:
    """按 Juece 买入穿越标签（B/A）统计胜率；一条记录可计入多个标签。"""
    period_map = {k: rk for k, rk in _PERIOD_KEYS}
    ret_key = period_map.get(period, "return_1w")
    out: list[dict[str, Any]] = []
    for label in _JUECE_BUY_CROSS_LABELS:
        vals: list[float] = []
        for r in rows:
            if label not in _parse_signals(r.get("triggered_signals")):
                continue
            rv = r.get(ret_key)
            if rv is None:
                continue
            vals.append(float(rv))
        if not vals:
            out.append({"label": label, "count": 0, "winRate": None, "avgReturn": None})
            continue
        wins = sum(1 for v in vals if v > 0)
        out.append(
            {
                "label": label,
                "count": len(vals),
                "winRate": round(wins / len(vals) * 100.0, 1),
                "avgReturn": round(sum(vals) / len(vals), 2),
            }
        )
    return out


def compute_tracker_summary(
    rows: list[dict[str, Any]],
    *,
    period: str = "1w",
) -> dict[str, Any]:
    total = len(rows)
    period_map = {k: rk for k, rk in _PERIOD_KEYS}
    ret_key = period_map.get(period, "return_1w")

    period_stats: dict[str, dict[str, Any]] = {}
    best_period = "1w"
    best_win = -1.0

    for label, rk in _PERIOD_KEYS:
        vals = [float(r[rk]) for r in rows if r.get(rk) is not None]
        if not vals:
            period_stats[label] = {"count": 0, "winRate": None, "avgReturn": None}
            continue
        wins = sum(1 for v in vals if v > 0)
        wr = round(wins / len(vals) * 100.0, 1)
        avg = round(sum(vals) / len(vals), 2)
        period_stats[label] = {"count": len(vals), "winRate": wr, "avgReturn": avg}
        if wr > best_win:
            best_win = wr
            best_period = label

    sel = period_stats.get(period, period_stats.get("1w", {}))
    win_rate = sel.get("winRate")
    avg_return = sel.get("avgReturn")
    result_count = sel.get("count") or 0

    combo_counts: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        sigs = _parse_signals(r.get("triggered_signals"))
        rk_val = r.get(ret_key)
        if rk_val is None:
            continue
        combo_counts[_signal_key(sigs)].append(float(rk_val))

    excellent: list[str] = []
    for combo, vals in combo_counts.items():
        if len(vals) >= 20:
            wr = sum(1 for v in vals if v > 0) / len(vals) * 100.0
            if wr >= 70.0:
                excellent.append(f"「{combo}」{len(vals)} 条 · 胜率 {wr:.0f}%")

    monthly: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        sd = str(r.get("scan_date") or "")[:7]
        rv = r.get(ret_key)
        if sd and rv is not None:
            monthly[sd].append(float(rv))

    monthly_trend = []
    for mo in sorted(monthly.keys()):
        vals = monthly[mo]
        wins = sum(1 for v in vals if v > 0)
        monthly_trend.append(
            {
                "month": mo,
                "count": len(vals),
                "winRate": round(wins / len(vals) * 100.0, 1) if vals else None,
                "avgReturn": round(sum(vals) / len(vals), 2) if vals else None,
            }
        )

    loss_rows = [r for r in rows if r.get(ret_key) is not None and float(r[ret_key]) < 0]
    loss_note = None
    if loss_rows:
        loss_note = f"亏损记录 {len(loss_rows)} 条（占已有结果 {result_count} 条的 {round(len(loss_rows)/max(result_count,1)*100)}%）"

    return {
        "total": total,
        "period": period,
        "resultCount": result_count,
        "winRate": win_rate,
        "avgReturn": avg_return,
        "bestPeriod": best_period,
        "periodStats": period_stats,
        "monthlyTrend": monthly_trend,
        "excellentCombos": excellent,
        "lossAttributionNote": loss_note,
        "jueceCrossStats": compute_juece_cross_stats(rows, period=period),
    }
