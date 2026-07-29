"""回测条件单元测试。"""

import pandas as pd

from backtest.conditions import check_buy_conditions, check_sell_conditions


def _frames():
    mid = pd.DataFrame(
        {
            "trend": ["down", "up"],
            "diff": [-0.5, 0.5],
            "mb": [0.0, 1.0],
            "upper": [0.1, 0.2],
        }
    )
    sat = pd.DataFrame({"sat": [0.0, 1.0], "sat_signal": ["neutral", "hot"]})
    dec = pd.DataFrame({"juece": [35.0, 37.0], "p": [10, 12]})
    ohlcv = pd.DataFrame({"Open": [10.0, 11.0], "Close": [10.5, 11.5]})
    return mid, sat, dec, ohlcv


def test_buy_and_logic():
    mid, sat, dec, ohlcv = _frames()
    ok, hits = check_buy_conditions(
        mid, sat, dec, ohlcv, 1, {"mid_red": True, "sat_hot": True}, "AND"
    )
    assert ok is True
    assert "方向红柱" in hits
    assert "sat热" in hits


def test_buy_or_logic():
    mid, sat, dec, ohlcv = _frames()
    ok, _ = check_buy_conditions(mid, sat, dec, ohlcv, 0, {"mid_red": True, "sat_hot": True}, "OR")
    assert ok is False
    ok2, _ = check_buy_conditions(mid, sat, dec, ohlcv, 1, {"mid_red": True, "sat_hot": True}, "OR")
    assert ok2 is True


def test_sell_mid_green():
    mid, sat, dec, ohlcv = _frames()
    ok, hits = check_sell_conditions(mid, sat, dec, ohlcv, 0, {"mid_green": True})
    assert ok is False
    mid2 = pd.DataFrame(
        {
            "trend": ["up", "down"],
            "diff": [0.5, -0.5],
            "mb": [1.0, 0.0],
            "upper": [0.2, -0.1],
        }
    )
    ok2, hits2 = check_sell_conditions(mid2, sat, dec, ohlcv, 1, {"mid_green": True})
    assert ok2 is True
    assert hits2


def test_sell_upper_below_zero_transition_only():
    mid, sat, dec, ohlcv = _frames()
    mid2 = pd.DataFrame(
        {
            "trend": ["up", "down"],
            "diff": [0.5, -0.5],
            "mb": [1.0, 0.0],
            "upper": [-0.2, -0.3],
        }
    )
    ok, _ = check_sell_conditions(mid2, sat, dec, ohlcv, 1, {"upper_below_zero": True})
    assert ok is False
    mid3 = pd.DataFrame(
        {
            "trend": ["up", "down"],
            "diff": [0.5, -0.5],
            "mb": [1.0, 0.0],
            "upper": [0.1, -0.1],
        }
    )
    ok2, hits2 = check_sell_conditions(mid3, sat, dec, ohlcv, 1, {"upper_below_zero": True})
    assert ok2 is True
    assert hits2


def test_tri_indicator_buy_matches_sanzu():
    mid = pd.DataFrame({"trend": ["up", "up"], "diff": [0.5, 0.5], "mb": [1.0, 1.0], "upper": [0.2, 0.2]})
    sat = pd.DataFrame({"sat": [1.0, 1.0], "sat_signal": ["hot", "hot"]})
    dec = pd.DataFrame({"juece": [35.0, 37.0], "p": [12, 14]})
    ohlcv = pd.DataFrame({"Open": [10.0, 11.0], "Close": [10.5, 11.5]})
    ok, hits = check_buy_conditions(mid, sat, dec, ohlcv, 1, {"tri_indicator_buy": True}, "AND")
    assert ok is True
    assert "三指标买" in hits


def test_tri_indicator_sell_matches_sanzu():
    mid = pd.DataFrame({"trend": ["down", "down"], "diff": [-0.5, -0.5], "mb": [-0.1, -0.1], "upper": [-0.1, -0.1]})
    sat = pd.DataFrame({"sat": [0.5, 0.5], "sat_signal": ["neutral", "neutral"]})
    dec = pd.DataFrame({"juece": [57.0, 55.0], "p": [8, 6]})
    ohlcv = pd.DataFrame({"Open": [10.0, 11.0], "Close": [10.5, 11.5]})
    ok, hits = check_sell_conditions(mid, sat, dec, ohlcv, 1, {"tri_indicator_sell": True})
    assert ok is True
    assert "三指标卖" in hits
