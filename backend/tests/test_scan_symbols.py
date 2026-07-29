"""扫描股票池解析：分批 CUSTOM 不应被 max_symbols 截断。"""

from routers.scan import _explicit_custom_symbols


def test_explicit_custom_symbols_respects_full_batch():
    batch = [f"S{i}" for i in range(120)]
    got = _explicit_custom_symbols(batch)
    assert len(got) == 120
    assert got[0] == "S0"
    assert got[-1] == "S119"


def test_explicit_custom_symbols_caps_at_200():
    batch = [f"T{i}" for i in range(250)]
    assert len(_explicit_custom_symbols(batch)) == 200
