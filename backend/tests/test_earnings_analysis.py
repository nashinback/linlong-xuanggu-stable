"""财报历史统计与规则引擎测试。"""

from datetime import date

from data.earnings_analysis import (
    build_earnings_analysis_block,
    compute_earnings_history_stats,
    earnings_combined_verdict_zh,
)


def _candles_from_closes(pairs: list[tuple[str, float]]):
    return [{"time": d, "close": c} for d, c in pairs]


def test_earnings_win_rate_and_returns():
    events = [
        {"date": "2025-01-15", "reportedEps": 2.0, "epsEstimate": 1.8},
        {"date": "2024-10-15", "reportedEps": 1.5, "epsEstimate": 1.6},
    ]
    candles = _candles_from_closes(
        [
            ("2025-01-14", 100),
            ("2025-01-16", 101),
            ("2025-01-17", 103),
            ("2024-10-14", 90),
            ("2024-10-16", 91),
            ("2024-10-17", 90.5),
        ]
    )
    stats = compute_earnings_history_stats(events, candles, today=date(2025, 6, 1))
    assert stats["sampleCount"] == 2
    assert stats["beatCount"] == 1
    assert stats["winRatePct"] == 50.0
    assert stats["returnSampleCount"] == 2


def test_verdict_high_win_healthy_tech():
    stats = {"sampleCount": 8, "winRatePct": 65.0}
    assert (
        earnings_combined_verdict_zh(stats, trend="up", juece=50.0)
        == "历史数据偏正面，技术面健康，可考虑持有到财报"
    )


def test_verdict_insufficient_history():
    stats = {"sampleCount": 2, "winRatePct": 100.0}
    assert "历史财报数据不足" in earnings_combined_verdict_zh(stats, trend="up", juece=50.0)


def test_build_analysis_within_14_days():
    out = build_earnings_analysis_block(
        symbol="AAPL",
        days_until=10,
        next_date="2026-07-30",
        eps_estimate=1.89,
        events=[{"date": "2025-10-30", "reportedEps": 1.85, "epsEstimate": 1.8}],
        candles=_candles_from_closes([("2025-10-29", 100), ("2025-10-31", 101), ("2025-11-01", 102)]),
        trend="up",
        juece=48.0,
        today=date(2026, 7, 20),
    )
    assert out["showFullAnalysis"] is True
    assert "当前技术面" in (out.get("earningsAnalysisZh") or "")
    assert "综合参考" in (out.get("earningsAnalysisZh") or "")
    assert "EPS 预期" not in (out.get("earningsCalendarEpsZh") or "")
    assert out.get("earningsCalendarEpsZh")


def test_build_analysis_outside_14_days_shows_tech_with_validity_note():
    out = build_earnings_analysis_block(
        symbol="AAPL",
        days_until=29,
        next_date="2026-07-30",
        eps_estimate=1.89,
        events=[{"date": "2025-10-30", "reportedEps": 1.85, "epsEstimate": 1.8}],
        candles=_candles_from_closes([("2025-10-29", 100), ("2025-10-31", 101), ("2025-11-01", 102)]),
        trend="down",
        juece=35.0,
        today=date(2026, 7, 1),
    )
    assert out["showFullAnalysis"] is False
    block = out.get("earningsCalendarEpsZh") or ""
    assert "当前技术面" in block
    assert "综合参考" in block
    assert "仅在财报日前14天内有效" in block
