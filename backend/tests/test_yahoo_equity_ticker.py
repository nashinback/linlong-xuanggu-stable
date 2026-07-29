"""Yahoo slug for US display symbols (class shares use hyphen on Yahoo)."""

from data.ohlcv import yahoo_equity_ticker


def test_brk_b_maps_to_brk_hyphen_b():
    assert yahoo_equity_ticker("BRK.B") == "BRK-B"
    assert yahoo_equity_ticker("brk.b") == "BRK-B"


def test_plain_ticker_unchanged():
    assert yahoo_equity_ticker("AAPL") == "AAPL"
