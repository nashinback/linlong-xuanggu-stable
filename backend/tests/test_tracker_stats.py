"""信号追踪器统计。"""

from data.tracker_stats import compute_tracker_summary


def test_tracker_summary_win_rate():
    rows = [
        {"scan_date": "2025-01-15", "return_1w": 5.0, "triggered_signals": ["买入B"]},
        {"scan_date": "2025-02-10", "return_1w": -2.0, "triggered_signals": ["买入B"]},
        {"scan_date": "2025-03-01", "return_1w": 3.0, "triggered_signals": ["买入A"]},
    ]
    out = compute_tracker_summary(rows, period="1w")
    assert out["total"] == 3
    assert out["winRate"] == 66.7
    assert out["avgReturn"] == 2.0
