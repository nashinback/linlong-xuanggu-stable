"""财报历史统计 + 三指标规则引擎（K 线财报日历展示）。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any


def _parse_event_date(raw: str | None) -> date | None:
    if not raw or not str(raw).strip():
        return None
    s = str(raw).strip()[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _next_trading_close_after(
    candles: list[dict[str, Any]] | None,
    event_day: date,
) -> float | None:
    if not candles:
        return None
    best: float | None = None
    best_d: date | None = None
    for c in candles:
        d = _parse_event_date(str(c.get("time") or c.get("date") or ""))
        if d is None or d < event_day:
            continue
        try:
            cl = float(c.get("close") or c.get("Close") or 0)
        except (TypeError, ValueError):
            continue
        if cl <= 0:
            continue
        if best_d is None or d < best_d:
            best_d = d
            best = cl
    return best


def compute_earnings_history_stats(
    events: list[dict[str, Any]],
    candles: list[dict[str, Any]] | None,
    *,
    today: date | None = None,
    max_events: int = 8,
) -> dict[str, Any]:
    """过去最多 8 次已披露财报的胜率、次日涨幅均值、波动幅度均值。"""
    today = today or date.today()
    past = []
    for e in events or []:
        d = _parse_event_date(e.get("date"))
        if d is None or d > today:
            continue
        past.append((d, e))
    past.sort(key=lambda x: x[0], reverse=True)
    past = past[:max_events]

    rets: list[float] = []
    beats = 0
    beat_known = 0
    for d, e in past:
        cl0 = _next_trading_close_after(candles, d)
        cl1 = _next_trading_close_after(candles, d + timedelta(days=1))
        if cl0 is not None and cl1 is not None and cl0 > 0:
            rets.append((cl1 - cl0) / cl0)
        sp = e.get("surprisePct")
        if sp is not None:
            try:
                beat_known += 1
                if float(sp) > 0:
                    beats += 1
            except (TypeError, ValueError):
                pass
        else:
            rep = e.get("reportedEps")
            est = e.get("epsEstimate")
            try:
                if rep is not None and est is not None:
                    beat_known += 1
                    if float(rep) > float(est):
                        beats += 1
            except (TypeError, ValueError):
                pass

    n = len(past)
    win_rate = round(beats / beat_known * 100.0, 1) if beat_known else None
    avg_ret: float | None = None
    avg_abs: float | None = None
    if rets:
        avg_ret = round(sum(rets) / len(rets) * 100.0, 2)
        avg_abs = round(sum(abs(x) for x in rets) / len(rets) * 100.0, 2)

    return {
        "sampleCount": n,
        "beatCount": beats if beat_known else None,
        "beatKnownCount": beat_known,
        "winRatePct": win_rate,
        "avgNextDayReturnPct": avg_ret,
        "avgAbsMovePct": avg_abs,
        "returnSampleCount": len(rets),
    }


def _mid_trend_zh(trend: str | None) -> str:
    t = (trend or "").strip().lower()
    if t == "up":
        return "红"
    if t == "down":
        return "绿"
    return "平"


def _technical_buckets(*, trend: str | None, juece: float | None) -> tuple[bool, bool]:
    """(方向线红, 决策曲线健康 44–71)。"""
    red = (trend or "").strip().lower() == "up"
    healthy = False
    if juece is not None:
        try:
            jv = float(juece)
            healthy = 44.0 <= jv <= 71.0
        except (TypeError, ValueError):
            healthy = False
    return red, healthy


def earnings_combined_verdict_zh(
    stats: dict[str, Any],
    *,
    trend: str | None,
    juece: float | None,
) -> str:
    n = int(stats.get("sampleCount") or 0)
    win = stats.get("winRatePct")
    if n < 4:
        return "历史财报数据不足，无法给出统计参考，请结合三指标自行判断"

    red, healthy = _technical_buckets(trend=trend, juece=juece)
    weak = False
    if juece is not None:
        try:
            weak = float(juece) < 36
        except (TypeError, ValueError):
            weak = False
    tech_weak = (not red) or weak
    tech_strong = red and healthy

    high_win = win is not None and float(win) >= 60.0
    low_win = win is not None and float(win) < 60.0

    if high_win and tech_strong:
        return "历史数据偏正面，技术面健康，可考虑持有到财报"
    if high_win and tech_weak:
        return "历史数据偏正面，但近期技术面转弱，建议谨慎评估"
    if low_win and tech_strong:
        return "技术面健康，但历史财报表现不稳定，财报本身风险较高"
    if low_win and tech_weak:
        return "历史数据和技术面均偏弱，建议考虑财报前减仓"
    if tech_strong:
        return "技术面健康，但历史财报表现不稳定，财报本身风险较高"
    if tech_weak:
        return "历史数据和技术面均偏弱，建议考虑财报前减仓"
    return "历史财报数据不足，无法给出统计参考，请结合三指标自行判断"


def build_earnings_analysis_block(
    *,
    symbol: str,
    days_until: int | None,
    next_date: str | None,
    eps_estimate: float | None,
    events: list[dict[str, Any]],
    candles: list[dict[str, Any]] | None,
    trend: str | None = None,
    juece: float | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    stats = compute_earnings_history_stats(events, candles, today=today)
    within = days_until is not None and 0 <= int(days_until) <= 14
    trend_zh = _mid_trend_zh(trend)
    juece_s = f"{float(juece):.1f}" if juece is not None else "—"
    verdict = earnings_combined_verdict_zh(stats, trend=trend, juece=juece)
    validity_suffix = "" if within else "（仅在财报日前14天内有效）"

    calendar_lines: list[str] = []

    n = stats.get("sampleCount") or 0
    if n > 0:
        bc = stats.get("beatCount")
        bk = stats.get("beatKnownCount")
        wr = stats.get("winRatePct")
        ar = stats.get("avgNextDayReturnPct")
        ab = stats.get("avgAbsMovePct")
        hist_parts = [f"过去 {n} 次财报"]
        if bc is not None and wr is not None and bk:
            hist_parts.append(f"{bc} 次高于预期（占可统计 {bk} 次的 {wr:.0f}%）")
        if ar is not None:
            sign = "+" if ar >= 0 else ""
            hist_parts.append(f"平均次日涨幅 {sign}{ar:.1f}%")
        if ab is not None:
            hist_parts.append(f"平均波动幅度 ±{ab:.1f}%")
        calendar_lines.append("历史表现：" + "，".join(hist_parts))

    if trend is not None or juece is not None:
        calendar_lines.append(
            f"当前技术面：方向线[{trend_zh}]，决策曲线 {juece_s}{validity_suffix}"
        )
        if verdict:
            calendar_lines.append(f"综合参考：{verdict}{validity_suffix}")

    return {
        "earningsCalendarEpsZh": "\n".join(calendar_lines) if calendar_lines else None,
        "earningsAnalysisZh": "\n".join(calendar_lines) if calendar_lines else None,
        "earningsVerdictZh": verdict,
        "earningsHistoryStats": stats,
        "showFullAnalysis": within,
        "analysisWithin14d": within,
    }
