"""Finviz filter list building."""

from finviz.scraper import USA_FILTER, _build_filter_list


def test_build_filter_list_no_force_usa():
    selected = {"Industry": "ind_stocksonly", "IPO Date": "ipodate_more1"}
    out = _build_filter_list(selected, force_usa=False)
    assert USA_FILTER not in out
    assert "ind_stocksonly" in out


def test_build_filter_list_force_usa():
    selected = {"Industry": "ind_stocksonly"}
    out = _build_filter_list(selected, force_usa=True)
    assert out[0] == USA_FILTER
