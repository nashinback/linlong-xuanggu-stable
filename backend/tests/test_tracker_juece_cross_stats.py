"""Juece 买入穿越标签胜率统计。"""

from data.tracker_stats import compute_juece_cross_stats, compute_tracker_summary


def test_juece_cross_stats_buy_labels_only():
    rows = [
        {"scan_date": "2025-01-15", "return_1w": 5.0, "triggered_signals": ["买入B", "方向红柱"]},
        {"scan_date": "2025-02-10", "return_1w": -2.0, "triggered_signals": ["买入B"]},
        {"scan_date": "2025-03-01", "return_1w": 3.0, "triggered_signals": ["加仓A"]},
        {"scan_date": "2025-04-01", "return_1w": 1.0, "triggered_signals": ["清盘C", "卖出S"]},
    ]
    stats = compute_juece_cross_stats(rows, period="1w")
    by_label = {s["label"]: s for s in stats}
    assert list(by_label.keys()) == ["买入B", "加仓A"]
    assert by_label["买入B"]["count"] == 2
    assert by_label["买入B"]["winRate"] == 50.0
    assert by_label["加仓A"]["count"] == 1
    assert "卖出S" not in by_label
    assert "清盘C" not in by_label


def test_tracker_summary_includes_juece_cross_stats():
    rows = [
        {"scan_date": "2025-01-15", "return_1w": 5.0, "triggered_signals": ["买入B"]},
    ]
    out = compute_tracker_summary(rows, period="1w")
    assert "jueceCrossStats" in out
    assert len(out["jueceCrossStats"]) == 2
