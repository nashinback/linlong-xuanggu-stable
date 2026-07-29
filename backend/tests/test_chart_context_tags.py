"""K 线形态参考标签（结构 / 动能，可多标签并存）。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from indicators.mid_direction import compute_mid_direction_frame
from screener.chart_context_tags import (
    TAG_ASCENDING_EXHAUSTION,
    TAG_ASCENDING_STRUCTURE,
    TAG_BOUNCE_CONFIRMED,
    TAG_BOUNCE_UNCONFIRMED,
    TAG_DESCENDING_STRUCTURE,
    TAG_PULLBACK_UNCONFIRMED,
    ascending_exhaustion_tag,
    ascending_structure_tag,
    bounce_confirmed_tag,
    bounce_unconfirmed_tag,
    compute_chart_context_tags,
    descending_structure_tag,
    pullback_unconfirmed_tag,
)


def _declining_channel_ohlcv(n: int = 30) -> pd.DataFrame:
    t = pd.date_range("2024-01-01", periods=n, freq="D")
    i = np.arange(n, dtype=float)
    c = 100.0 - i * 1.2
    h = c + 2.0 - i * 0.05
    low = c - 2.0 - i * 0.05
    return pd.DataFrame(
        {"open": c, "high": h, "low": low, "close": c, "volume": 1e6},
        index=t,
    )


def _uptrend_ohlcv(n: int = 30) -> pd.DataFrame:
    t = pd.date_range("2024-01-01", periods=n, freq="D")
    i = np.arange(n, dtype=float)
    c = 50.0 + i * 0.8
    h = c + 1.5
    low = c - 1.0
    return pd.DataFrame(
        {"open": c, "high": h, "low": low, "close": c, "volume": 1e6},
        index=t,
    )


def test_descending_structure_on_declining_highs_lows():
    assert descending_structure_tag(_declining_channel_ohlcv()) is True


def test_descending_structure_false_on_uptrend():
    assert descending_structure_tag(_uptrend_ohlcv()) is False


def test_ascending_structure_on_uptrend():
    assert ascending_structure_tag(_uptrend_ohlcv()) is True


def test_ascending_structure_false_on_decline():
    assert ascending_structure_tag(_declining_channel_ohlcv()) is False


def test_bounce_unconfirmed_when_mb_negative():
    ohlc = _uptrend_ohlcv(60)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-1], "mb"] = -0.5
    assert bounce_unconfirmed_tag(mid) is True
    assert bounce_confirmed_tag(mid) is False


def test_bounce_unconfirmed_when_diff_red_few_bars():
    ohlc = _uptrend_ohlcv(60)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-3:], "diff"] = [0.0, 0.1, 0.2]
    mid.loc[mid.index[-1], "mb"] = 0.5
    assert bounce_unconfirmed_tag(mid) is True
    assert bounce_confirmed_tag(mid) is False


def test_bounce_confirmed_when_mb_positive_and_diff_red_many_bars():
    ohlc = _uptrend_ohlcv(60)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-4:], "diff"] = [0.1, 0.2, 0.3, 0.4]
    mid.loc[mid.index[-1], "mb"] = 0.5
    assert bounce_unconfirmed_tag(mid) is False
    assert bounce_confirmed_tag(mid) is True


def test_pullback_unconfirmed_when_mb_positive_and_diff_green_few_bars():
    ohlc = _uptrend_ohlcv(60)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-2:], "diff"] = [-0.1, -0.05]
    mid.loc[mid.index[-1], "mb"] = 0.8
    assert pullback_unconfirmed_tag(mid) is True


def test_ascending_exhaustion_on_uptrend_with_shrinking_diff():
    ohlc = _uptrend_ohlcv(30)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-4:], "diff"] = [0.8, 0.5, 0.3, 0.1]
    assert ascending_exhaustion_tag(ohlc, mid, sat_hot=False) is True


def test_ascending_exhaustion_false_when_sat_hot():
    ohlc = _uptrend_ohlcv(30)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-4:], "diff"] = [0.8, 0.5, 0.3, 0.1]
    assert ascending_exhaustion_tag(ohlc, mid, sat_hot=True) is False


def test_compute_chart_context_tags_merges_multiple_labels():
    ohlc = _declining_channel_ohlcv()
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-1], "mb"] = -0.1
    out = compute_chart_context_tags(ohlc, mid)
    assert out["descendingStructure"] is True
    assert out["bounceUnconfirmed"] is True
    assert TAG_DESCENDING_STRUCTURE in out["chartTagsZh"]
    assert TAG_BOUNCE_UNCONFIRMED in out["chartTagsZh"]


def test_compute_chart_context_tags_ascending_with_pullback():
    ohlc = _uptrend_ohlcv(30)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-2:], "diff"] = [-0.1, -0.05]
    mid.loc[mid.index[-1], "mb"] = 0.6
    out = compute_chart_context_tags(ohlc, mid)
    assert out["ascendingStructure"] is True
    assert out["pullbackUnconfirmed"] is True
    assert TAG_ASCENDING_STRUCTURE in out["chartTagsZh"]
    assert TAG_PULLBACK_UNCONFIRMED in out["chartTagsZh"]


def test_compute_chart_context_tags_bounce_confirmed_and_exhaustion():
    ohlc = _uptrend_ohlcv(30)
    mid = compute_mid_direction_frame(ohlc)
    mid.loc[mid.index[-4:], "diff"] = [0.6, 0.4, 0.2, 0.1]
    mid.loc[mid.index[-1], "mb"] = 0.5
    out = compute_chart_context_tags(ohlc, mid, sat_hot=False)
    assert out["ascendingStructure"] is True
    assert out["bounceConfirmed"] is True
    assert out["ascendingExhaustion"] is True
    assert TAG_ASCENDING_STRUCTURE in out["chartTagsZh"]
    assert TAG_BOUNCE_CONFIRMED in out["chartTagsZh"]
    assert TAG_ASCENDING_EXHAUSTION in out["chartTagsZh"]
