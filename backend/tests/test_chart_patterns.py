"""双底 W / 双顶 M 形态检测单元测试。"""

from indicators.mid_direction import candles_to_ohlcv_df
from indicators.price_zones import _bar_dates


def test_bar_dates_from_ts_column():
    candles = [
        {"time": "2026-01-15", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 1000},
        {"time": "2026-02-20", "open": 10.5, "high": 11.5, "low": 10, "close": 11, "volume": 1000},
    ]
    df = candles_to_ohlcv_df(candles)
    dates = _bar_dates(df)
    assert dates[0].startswith("2026-01")
    assert dates[1].startswith("2026-02")
