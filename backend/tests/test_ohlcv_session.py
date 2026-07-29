from datetime import datetime
from zoneinfo import ZoneInfo

from data.market_calendar import (
    is_us_equity_post_close,
    is_us_equity_regular_session,
    needs_intraday_ohlcv_refresh,
)
from screener.ohlcv_session import needs_ohlcv_network_fetch

ET = ZoneInfo("America/New_York")


def _candles(day: str):
    return [{"time": day, "open": 1, "high": 1, "low": 1, "close": 1}]


def test_regular_session_weekday_noon():
    noon = datetime(2026, 6, 22, 12, 0, tzinfo=ET)
    assert is_us_equity_regular_session(now=noon) is True
    assert is_us_equity_post_close(now=noon) is False
    assert needs_intraday_ohlcv_refresh(now=noon) is True


def test_post_close_weekday_evening():
    evening = datetime(2026, 6, 22, 17, 0, tzinfo=ET)
    assert is_us_equity_regular_session(now=evening) is False
    assert is_us_equity_post_close(now=evening) is True
    assert needs_intraday_ohlcv_refresh(now=evening) is False


def test_scan_uses_cache_post_close_when_bar_current():
    evening = datetime(2026, 6, 22, 17, 0, tzinfo=ET)
    candles = _candles("2026-06-22")
    assert needs_ohlcv_network_fetch(candles, "1d", purpose="scan", now=evening) is False


def test_scan_refreshes_post_close_when_intraday_cache():
    evening = datetime(2026, 6, 22, 17, 0, tzinfo=ET)
    noon = datetime(2026, 6, 22, 12, 0, tzinfo=ET)
    candles = _candles("2026-06-22")
    meta = {"fetchedAt": noon.timestamp()}
    assert needs_ohlcv_network_fetch(candles, "1d", purpose="scan", now=evening, cache_meta=meta) is True


def test_scan_refreshes_intraday_when_cache_stale():
    noon = datetime(2026, 6, 22, 12, 0, tzinfo=ET)
    candles = _candles("2026-06-22")
    old_meta = {"fetchedAt": noon.timestamp() - 3600}
    assert needs_ohlcv_network_fetch(candles, "1d", purpose="scan", now=noon, cache_meta=old_meta) is True


def test_scan_skips_intraday_when_cache_fresh():
    noon = datetime(2026, 6, 22, 12, 0, tzinfo=ET)
    candles = _candles("2026-06-22")
    fresh_meta = {"fetchedAt": noon.timestamp() - 60}
    assert (
        needs_ohlcv_network_fetch(candles, "1d", purpose="scan", now=noon, cache_meta=fresh_meta)
        is False
    )


def test_scan_refreshes_intraday_even_when_bar_current_without_meta():
    noon = datetime(2026, 6, 22, 12, 0, tzinfo=ET)
    candles = _candles("2026-06-22")
    assert needs_ohlcv_network_fetch(candles, "1d", purpose="scan", now=noon) is True


def test_warmup_skips_intraday_when_bar_current():
    noon = datetime(2026, 6, 22, 12, 0, tzinfo=ET)
    candles = _candles("2026-06-22")
    assert needs_ohlcv_network_fetch(candles, "1d", purpose="warmup", now=noon) is False
