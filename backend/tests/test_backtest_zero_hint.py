"""回测零结果提示。"""

from backtest.statistics import zero_result_hint_zh


def test_zero_hint_no_data():
    hint = zero_result_hint_zh(
        {"symbolsAttempted": 500, "symbolsWithData": 0, "buySignalBars": 0},
    )
    assert hint is not None
    assert "均无可用日线" in hint


def test_zero_hint_strict_conditions():
    hint = zero_result_hint_zh(
        {"symbolsAttempted": 10, "symbolsWithData": 10, "buySignalBars": 0},
        buy_conditions={"sat_hot": True, "juece_cross_b": True, "diff_golden_cross": True},
        buy_logic="AND",
    )
    assert hint is not None
    assert "上穿/金叉" in hint
