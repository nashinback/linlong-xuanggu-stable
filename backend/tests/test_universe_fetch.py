"""Universe symbol list parsing (no network)."""

from __future__ import annotations

from screener.universe_fetch import _read_wikipedia_table_symbols

NASDAQ100_SAMPLE_HTML = """
<html><body>
<table class="wikitable">
<tr><th>Company</th><th>Ticker</th><th>Industry</th></tr>
<tr><td>Apple Inc.</td><td>AAPL</td><td>Technology</td></tr>
<tr><td>Microsoft</td><td>MSFT</td><td>Technology</td></tr>
<tr><td>NVIDIA</td><td>NVDA</td><td>Technology</td></tr>
</table>
</body></html>
"""

MULTIINDEX_SAMPLE_HTML = """
<html><body>
<table>
<tr><th colspan="2">Company</th><th>Ticker</th></tr>
<tr><td colspan="2">Amazon</td><td>AMZN</td></tr>
<tr><td colspan="2">Meta</td><td>META</td></tr>
</table>
</body></html>
"""


def test_read_wikipedia_table_symbols_ticker_column():
    syms = _read_wikipedia_table_symbols(NASDAQ100_SAMPLE_HTML, ("Ticker",))
    assert syms == ["AAPL", "MSFT", "NVDA"]


def test_read_wikipedia_table_symbols_multiindex_header():
    syms = _read_wikipedia_table_symbols(MULTIINDEX_SAMPLE_HTML, ("Ticker",))
    assert syms == ["AMZN", "META"]
