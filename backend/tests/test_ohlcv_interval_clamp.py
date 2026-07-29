"""Yahoo interval/range clamp for intraday OHLCV."""

from data.ohlcv import clamp_yahoo_interval_range, normalize_interval_range


def test_normalize_daily_unchanged():
    assert normalize_interval_range("1d", "5y") == ("1d", "5y")


def test_clamp_60m_range_to_2y():
    i, p, clamped = clamp_yahoo_interval_range("60m", "5y")
    assert i == "60m"
    assert p == "2y"
    assert clamped is True


def test_normalize_60m_auto_clamps():
    assert normalize_interval_range("60m", "5y") == ("60m", "2y")


def test_clamp_1m_range_to_7d():
    i, p, clamped = clamp_yahoo_interval_range("1m", "1mo")
    assert i == "1m"
    assert p == "7d"
    assert clamped is True
