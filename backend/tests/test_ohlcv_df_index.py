"""OHLCV DataFrame 日期索引。"""

from indicators.mid_direction import candles_to_ohlcv_df


def test_candles_to_ohlcv_df_uses_real_dates_not_1970():
    candles = [
        {"time": "2026-06-20", "open": 10, "high": 11, "low": 9, "close": 10.5, "volume": 1000},
        {"time": "2026-06-23", "open": 10.5, "high": 11.2, "low": 10.2, "close": 11.0, "volume": 1200},
    ]
    df = candles_to_ohlcv_df(candles)
    assert not df.empty
    assert str(df.index[-1])[:10] == "2026-06-23"
    assert str(df.index[0])[:10] != "1970-01-01"
