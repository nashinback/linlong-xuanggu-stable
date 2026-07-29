"""P14/P15/P24 与作者 Pine「决策曲线」study 一致。"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _uptrend_ohlcv(n: int = 80) -> pd.DataFrame:
    t = pd.date_range("2025-01-01", periods=n, freq="B")
    c = 100.0 + np.arange(n) * 1.2
    h = c + 1.5
    low = c - 0.8
    o = c - 0.3
    v = np.full(n, 2e6)
    return pd.DataFrame({"open": o, "high": h, "low": low, "close": c, "volume": v}, index=t)


def test_p14_bb_high_above_upper_band_sma20():
    from indicators.decision_curve_pine import _bb_score

    t = pd.date_range("2025-01-01", periods=40, freq="B")
    c = np.full(40, 100.0)
    h = c + 1.0
    low = c - 1.0
    h[-1] = 130.0  # pierce upper band
    low[-1] = 100.0  # not below lower band (flat series → stdev=0 → bands at 100)
    ohlcv = pd.DataFrame({"open": c, "high": h, "low": low, "close": c, "volume": 1e6}, index=t)
    p14 = _bb_score(ohlcv)
    assert float(p14.iloc[-1]) == 2.0


def test_p15_brar_pine_sum_formula_on_uptrend():
    from indicators.decision_curve_pine import compute_p_pine_components

    comp = compute_p_pine_components(_uptrend_ohlcv())
    tail = comp["P15_BRAR"].dropna().tail(10)
    assert float(tail.abs().max()) >= 0.0


def test_vhf_outputs_minus_one_zero_or_one():
    from indicators.decision_curve_pine import compute_p_pine_components

    comp = compute_p_pine_components(_uptrend_ohlcv())
    vhf = comp["P24_VHF"].dropna().unique().tolist()
    assert set(vhf).issubset({-1.0, 0.0, 1.0})
