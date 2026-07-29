"""Yahoo quote 辅助：trailing P/E 与现价/EPS 一致。"""

from data.yahoo_quote_summary import _trailing_pe_from_price_eps


def test_trailing_pe_prefers_price_over_eps():
    pe = _trailing_pe_from_price_eps(178.2, 5.0, 37.3)
    assert pe is not None
    assert abs(pe - 35.64) < 0.01


def test_trailing_pe_falls_back_to_reported():
    assert _trailing_pe_from_price_eps(None, None, 22.5) == 22.5


def test_trailing_pe_not_locked_by_reported_when_eps_present():
    """reported PE=37.3 但 price/eps=35.64 时应信任 price/eps。"""
    pe = _trailing_pe_from_price_eps(257.5, 7.22, 37.3)
    assert pe is not None
    assert abs(pe - 35.66) < 0.1
    assert abs(pe - 37.3) > 0.5
