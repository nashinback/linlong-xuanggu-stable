"""OHLCV 异常尖峰裁剪。"""

from data.ohlcv import clamp_ohlcv_outlier_bars


def test_clamp_ohlcv_outlier_bars_spike():
    candles = [
        {"time": "2025-07-15", "open": 10, "high": 10.5, "low": 9.8, "close": 10.2},
        {"time": "2025-07-16", "open": 10.1, "high": 10.6, "low": 9.9, "close": 10.3},
        {"time": "2025-07-17", "open": 10.2, "high": 120.0, "low": 10.0, "close": 10.4},
        {"time": "2025-07-18", "open": 10.3, "high": 10.7, "low": 10.0, "close": 10.5},
    ]
    out = clamp_ohlcv_outlier_bars(candles)
    assert out[2]["high"] < 20
    assert out[2]["close"] == 10.4
