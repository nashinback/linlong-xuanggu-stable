"""P25 VCI / P27 CSI：麟龙 26 项采样补齐项。"""

import numpy as np
import pandas as pd


def _sample_ohlcv(n: int = 200) -> pd.DataFrame:
    rng = np.random.default_rng(99)
    t = pd.date_range("2022-01-01", periods=n, freq="D")
    c = 50 + np.cumsum(rng.normal(0, 1.2, size=n))
    h = c + rng.uniform(0.5, 3.0, size=n)
    low = c - rng.uniform(0.5, 3.0, size=n)
    o = np.roll(c, 1)
    o[0] = c[0]
    v = rng.uniform(1e6, 8e6, size=n)
    return pd.DataFrame(
        {"open": o, "high": h, "low": low, "close": c, "volume": v},
        index=t,
    )


def test_pine_submetric_names_includes_vci_and_csi():
    from indicators.decision_curve_pine import pine_submetric_names

    names = pine_submetric_names()
    assert len(names) == 27
    assert "P25_VCI" in names
    assert "P27_CSI" in names
    assert names.index("P25_VCI") == 24
    assert names.index("P27_CSI") == 26


def test_vci_and_csi_scores_are_bounded():
    from indicators.decision_curve_pine import compute_p_pine_components

    comp = compute_p_pine_components(_sample_ohlcv(200))
    for col in ("P25_VCI", "P27_CSI"):
        vals = comp[col].dropna().unique().tolist()
        assert set(vals).issubset({-1.0, 0.0, 1.0}), col


def test_p_total_includes_new_components():
    from indicators.decision_curve_pine import compute_p_pine, compute_p_pine_components

    df = _sample_ohlcv(200)
    p = compute_p_pine(df)
    comp = compute_p_pine_components(df)
    diff = (comp["P_total"] - p).abs().dropna()
    assert (diff < 1e-9).all()
