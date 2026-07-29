from pathlib import Path

from finviz.scraper import _parse_tickers, _parse_total_rows

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "finviz_screener_sample.html"


def test_parse_total_rows_sample():
    html = FIXTURE.read_text(encoding="utf-8")
    assert _parse_total_rows(html) == 3583


def test_parse_tickers_not_logo_letters():
    html = FIXTURE.read_text(encoding="utf-8")
    tickers = _parse_tickers(html)
    assert len(tickers) >= 20
    assert tickers[0] == "A"
    assert tickers[1] == "AA"
    assert "AAPL" in tickers
    assert "ABR" in tickers
    assert all(len(t) >= 1 for t in tickers)
    assert sum(1 for t in tickers if len(t) == 1) <= 3
