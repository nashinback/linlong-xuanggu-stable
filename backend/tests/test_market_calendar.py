from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from data.market_calendar import (
    candle_last_day_key,
    expected_latest_us_daily_bar_key,
    incremental_daily_fetch_period,
    needs_daily_bar_finalize_refresh,
    ohlcv_daily_bars_behind,
    ohlcv_weekly_bars_behind,
    period_for_gap_days,
)

ET = ZoneInfo("America/New_York")


def test_expected_bar_weekday():
    mon = datetime(2026, 6, 22, 15, 0, tzinfo=ET)
    assert expected_latest_us_daily_bar_key(now=mon) == "2026-06-22"


def test_expected_bar_saturday_rolls_to_friday():
    sat = datetime(2026, 6, 20, 12, 0, tzinfo=ET)
    assert expected_latest_us_daily_bar_key(now=sat) == "2026-06-19"


def test_ohlcv_daily_bars_behind():
    expected = expected_latest_us_daily_bar_key()
    from data.market_calendar import parse_day_key

    ed = parse_day_key(expected)
    assert ed is not None
    prev = ed
    for _ in range(5):
        prev -= timedelta(days=1)
        if prev.weekday() < 5:
            break
    candles = [{"time": prev.strftime("%Y-%m-%d"), "open": 1, "high": 1, "low": 1, "close": 1}]
    assert ohlcv_daily_bars_behind(candles, "1d") is True
    assert (
        ohlcv_daily_bars_behind(
            [{"time": expected, "open": 1, "high": 1, "low": 1, "close": 1}],
            "1d",
        )
        is False
    )


def test_candle_last_day_key_unix():
    candles = [{"time": 1718841600, "open": 1, "high": 1, "low": 1, "close": 1}]
    k = candle_last_day_key(candles)
    assert k is not None and len(k) == 10


def test_incremental_period_short_gap():
    p = incremental_daily_fetch_period("2026-06-19", expected_bar_key="2026-06-22")
    assert p == "5d"


def test_incremental_period_multi_week_gap():
    p = incremental_daily_fetch_period("2026-05-01", expected_bar_key="2026-06-22")
    assert p in ("3mo", "6mo")


def test_incremental_period_long_absence():
    p = incremental_daily_fetch_period("2025-01-15", expected_bar_key="2026-06-22")
    assert p in ("2y", "5y", "10y", "max")


def test_ohlcv_weekly_bars_behind():
    tue = datetime(2026, 7, 14, 10, 0, tzinfo=ET)
    candles_old = [{"time": "2026-07-06", "open": 1, "high": 1, "low": 1, "close": 1}]
    assert ohlcv_weekly_bars_behind(candles_old, now=tue) is True
    candles_ok = [{"time": "2026-07-13", "open": 1, "high": 1, "low": 1, "close": 1}]
    assert ohlcv_weekly_bars_behind(candles_ok, now=tue) is False


def test_ohlcv_bars_behind_weekly():
    from data.market_calendar import ohlcv_bars_behind

    tue = datetime(2026, 7, 14, 10, 0, tzinfo=ET)
    candles = [{"time": "2026-07-06", "open": 1, "high": 1, "low": 1, "close": 1}]
    assert ohlcv_bars_behind(candles, "1wk", now=tue) is True


def test_daily_bar_finalize_refresh_without_meta():
    evening = datetime(2026, 6, 22, 17, 0, tzinfo=ET)
    candles = [{"time": "2026-06-22", "open": 1, "high": 1, "low": 1, "close": 1}]
    assert needs_daily_bar_finalize_refresh(candles, None, now=evening) is False


def test_daily_bar_finalize_refresh_intraday_cache_post_close():
    evening = datetime(2026, 6, 22, 17, 0, tzinfo=ET)
    noon = datetime(2026, 6, 22, 12, 0, tzinfo=ET)
    candles = [{"time": "2026-06-22", "open": 1, "high": 1, "low": 1, "close": 1}]
    meta = {"fetchedAt": noon.timestamp()}
    assert needs_daily_bar_finalize_refresh(candles, meta, now=evening) is True


def test_daily_bar_finalize_refresh_post_close_cache():
    evening = datetime(2026, 6, 22, 17, 30, tzinfo=ET)
    after_close = datetime(2026, 6, 22, 16, 30, tzinfo=ET)
    candles = [{"time": "2026-06-22", "open": 1, "high": 1, "low": 1, "close": 1}]
    meta = {"fetchedAt": after_close.timestamp()}
    assert needs_daily_bar_finalize_refresh(candles, meta, now=evening) is False
