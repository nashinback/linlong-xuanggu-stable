from data.symbol_validate import normalize_equity_symbol, strip_symbol_junk


def test_strip_symbol_junk_finviz_apostrophes():
    assert strip_symbol_junk("A'RO'C") == "AROC"
    assert strip_symbol_junk("  brk.b  ") == "BRK.B"


def test_normalize_equity_symbol_strips_junk():
    assert normalize_equity_symbol("A'RO'C") == "AROC"


def test_sanitize_equity_symbols():
    from data.symbol_validate import sanitize_equity_symbols

    assert sanitize_equity_symbols(["AAPL", "A'RO'C", "msft", "B'BA'R", ""]) == ["AAPL", "AROC", "MSFT", "BBAR"]
