"""Indicator API timestamps for intraday OHLCV."""

from indicators.api_time import api_time_from_ts, is_intraday_interval


def test_api_time_intraday_unix():
    import pandas as pd

    ts = pd.Timestamp("2024-06-15 14:30:00", tz="UTC")
    assert api_time_from_ts(ts, intraday=True) == int(ts.timestamp())
    assert api_time_from_ts(ts, intraday=False) == "2024-06-15"


def test_is_intraday_interval():
    assert is_intraday_interval("60m") is True
    assert is_intraday_interval("1d") is False
