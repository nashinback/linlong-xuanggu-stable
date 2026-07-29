import time

from db.ohlcv_miss_cache import clear_ohlcv_miss, is_ohlcv_miss, mark_ohlcv_miss


def test_ohlcv_miss_same_session():
    mark_ohlcv_miss("ZZZZ", "1d", "6mo", session_day="2099-01-01")
    assert is_ohlcv_miss("ZZZZ", "1d", "6mo", session_day="2099-01-01") is True
    clear_ohlcv_miss("ZZZZ", "1d", "6mo", session_day="2099-01-01")
    assert is_ohlcv_miss("ZZZZ", "1d", "6mo", session_day="2099-01-01") is False


def test_ohlcv_miss_expires():
    mark_ohlcv_miss("YYYY", "1d", "6mo", session_day="2000-01-01")
    assert is_ohlcv_miss("YYYY", "1d", "6mo", session_day="2000-01-01") is False
