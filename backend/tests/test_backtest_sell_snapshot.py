"""Tests for portfolio backtest sell snapshot."""

from __future__ import annotations

import pandas as pd

from backtest.sell_snapshot import DEFAULT_PORTFOLIO_SELL_CONDITIONS, backtest_sell_snapshot
from indicators.decision_curve import DecisionCurveParams, compute_decision_frame
from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame
from indicators.saturation import compute_saturation_frame


def _frames_from_closes(closes: list[float]):
    candles = [
        {"time": f"2024-01-{i+1:02d}", "open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1e6}
        for i, c in enumerate(closes)
    ]
    df = candles_to_ohlcv_df(candles)
    mid = compute_mid_direction_frame(df)
    sat = compute_saturation_frame(df)
    dec = compute_decision_frame(df, DecisionCurveParams(juece_a_span=5))
    return mid, sat, dec, df


def test_backtest_sell_snapshot_empty_frames():
    empty = pd.DataFrame()
    out = backtest_sell_snapshot(empty, empty, empty, empty)
    assert out["backtestSellHit"] is False
    assert out["backtestSellHits"] == []


def test_default_portfolio_sell_has_five_conditions():
    assert len(DEFAULT_PORTFOLIO_SELL_CONDITIONS) == 5
    assert DEFAULT_PORTFOLIO_SELL_CONDITIONS["mid_green"] is True
    assert DEFAULT_PORTFOLIO_SELL_CONDITIONS["juece_cross_c"] is True


def test_backtest_sell_snapshot_returns_dict_keys():
    mid, sat, dec, df = _frames_from_closes([100.0 + i * 0.5 for i in range(30)])
    out = backtest_sell_snapshot(mid, sat, dec, df)
    assert "backtestSellHit" in out
    assert "backtestSellHits" in out
    assert "backtestSellHitsZh" in out
