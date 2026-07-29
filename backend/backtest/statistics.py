"""回测结果统计。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def zero_result_hint_zh(
    diagnostics: dict[str, Any] | None,
    *,
    buy_conditions: dict[str, bool] | None = None,
    buy_logic: str = "AND",
) -> str | None:
    if not diagnostics:
        return None
    attempted = int(diagnostics.get("symbolsAttempted") or 0)
    with_data = int(diagnostics.get("symbolsWithData") or 0)
    buy_bars = int(diagnostics.get("buySignalBars") or 0)
    if attempted <= 0:
        return None
    if with_data == 0:
        return (
            f"已尝试 {attempted} 只股票，均无可用日线数据。"
            "请检查 backend/.env 的 HTTPS_PROXY / YFINANCE_PROXY；"
            "或在扫描页完成「预热/全市场扫描」写入本地缓存后再回测。"
        )
    if buy_bars == 0:
        active = [k for k, on in (buy_conditions or {}).items() if on]
        cross_keys = {"juece_cross_b", "juece_cross_a", "diff_golden_cross"}
        strict_cross = len(cross_keys.intersection(active)) >= 2 and (buy_logic or "AND").upper() == "AND"
        hint = (
            f"有 {with_data}/{attempted} 只股票有日线，但回测区间内没有同时满足全部买入条件的交易日。"
        )
        if strict_cross:
            hint += " 多个「上穿/金叉」条件在 AND 下很难同日成立，可减少勾选或改为 OR。"
        return hint
    return (
        f"共出现 {buy_bars} 个买入信号日，但未形成完整交易记录；"
        "请检查卖出条件、最长持有天数或止损比例是否过严。"
    )


def summarize_backtest(
    trades: list[dict[str, Any]],
    *,
    diagnostics: dict[str, Any] | None = None,
    buy_conditions: dict[str, bool] | None = None,
    buy_logic: str = "AND",
) -> dict[str, Any]:
    if not trades:
        out: dict[str, Any] = {
            "totalTrades": 0,
            "winRate": None,
            "avgReturn": None,
            "avgHoldDays": None,
            "maxWin": None,
            "maxLoss": None,
            "maxLossStreak": 0,
            "stopLossRate": None,
            "bySymbol": [],
            "monthly": [],
            "cumulativeCurve": [],
            "signalComboStats": [],
        }
        if diagnostics:
            out["diagnostics"] = diagnostics
            hint = zero_result_hint_zh(
                diagnostics, buy_conditions=buy_conditions, buy_logic=buy_logic
            )
            if hint:
                out["zeroResultHintZh"] = hint
        return out

    rets = [float(t["return_pct"]) for t in trades]
    wins = sum(1 for r in rets if r > 0)
    holds = [int(t.get("hold_days") or 0) for t in trades]
    stop_n = sum(1 for t in trades if t.get("exit_reason") == "stop_loss")

    streak = max_streak = 0
    for t in trades:
        if not t.get("win"):
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0

    by_sym: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in trades:
        by_sym[str(t["symbol"])].append(t)

    by_symbol = []
    for sym, rows in sorted(by_sym.items()):
        rs = [float(r["return_pct"]) for r in rows]
        w = sum(1 for r in rs if r > 0)
        by_symbol.append(
            {
                "symbol": sym,
                "count": len(rows),
                "winRate": round(w / len(rs) * 100.0, 1),
                "avgReturn": round(sum(rs) / len(rs), 2),
                "avgHoldDays": round(sum(int(r.get("hold_days") or 0) for r in rows) / len(rows), 1),
                "best": max(rs),
                "worst": min(rs),
                "trades": rows,
            }
        )

    monthly: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        mo = str(t.get("exit_date") or "")[:7]
        if mo:
            monthly[mo].append(float(t["return_pct"]))
    monthly_stats = []
    for mo in sorted(monthly.keys()):
        vals = monthly[mo]
        w = sum(1 for v in vals if v > 0)
        monthly_stats.append(
            {
                "month": mo,
                "count": len(vals),
                "winRate": round(w / len(vals) * 100.0, 1),
                "avgReturn": round(sum(vals) / len(vals), 2),
            }
        )

    cum = 100.0
    curve = []
    for t in sorted(trades, key=lambda x: str(x.get("exit_date") or "")):
        cum *= 1.0 + float(t["return_pct"]) / 100.0
        curve.append({"date": t.get("exit_date"), "equity": round(cum, 2)})

    combo_map: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        key = "+".join(t.get("entry_signals") or []) or "—"
        combo_map[key].append(float(t["return_pct"]))
    combo_stats = []
    for k, vals in combo_map.items():
        w = sum(1 for v in vals if v > 0)
        combo_stats.append(
            {
                "combo": k,
                "count": len(vals),
                "winRate": round(w / len(vals) * 100.0, 1),
                "avgReturn": round(sum(vals) / len(vals), 2),
            }
        )
    combo_stats.sort(key=lambda x: -x["count"])

    return {
        "totalTrades": len(trades),
        "winRate": round(wins / len(rets) * 100.0, 1),
        "avgReturn": round(sum(rets) / len(rets), 2),
        "avgHoldDays": round(sum(holds) / len(holds), 1),
        "maxWin": round(max(rets), 2),
        "maxLoss": round(min(rets), 2),
        "maxLossStreak": max_streak,
        "stopLossRate": round(stop_n / len(trades) * 100.0, 1),
        "bySymbol": by_symbol,
        "monthly": monthly_stats,
        "cumulativeCurve": curve,
        "signalComboStats": combo_stats,
    }
