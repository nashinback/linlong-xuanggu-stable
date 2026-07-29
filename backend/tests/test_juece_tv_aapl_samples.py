"""AAPL TradingView Juece samples (user-provided, Juece-only parity)."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pytest

from tests.tv_juece_manual_samples import TV_JUECE_BY_SYMBOL, juece_from_p

AAPL_TV_JUECE = TV_JUECE_BY_SYMBOL["AAPL"]

_FIXTURE = os.getenv("AAPL_P_PARTS_FIXTURE", "").strip()


def _juece_from_p(p: float) -> float:
    return juece_from_p(p)


@pytest.mark.skipif(not _FIXTURE, reason="set AAPL_P_PARTS_FIXTURE to p_parts CSV path")
def test_aapl_tv_juece_mae_within_tolerance():
    path = Path(_FIXTURE)
    if not path.is_file():
        pytest.skip(f"fixture not found: {path}")
    df = pd.read_csv(path)
    sub = df[df["time"].isin(AAPL_TV_JUECE)].copy()
    assert len(sub) == len(AAPL_TV_JUECE)
    sub["tv"] = sub["time"].map(AAPL_TV_JUECE)
    sub["j_local"] = sub["P_total"].map(_juece_from_p)
    err = (sub["j_local"] - sub["tv"]).abs()
    # TV 显示两位小数；Pine ±1@0.3 VHF 与 TV 一致时目标 MAE < 0.5，单日 < 0.8
    assert float(err.mean()) < 0.5, err.to_dict()
    assert float(err.max()) < 0.8, err.to_dict()


def test_vhf_score_outputs_minus_one_zero_or_one():
    import numpy as np

    from indicators.decision_curve_pine import compute_p_pine_components

    n = 120
    t = pd.date_range("2024-01-01", periods=n, freq="D")
    rng = np.random.default_rng(7)
    c = 100 + np.cumsum(rng.normal(0, 0.6, size=n))
    ohlcv = pd.DataFrame(
        {
            "open": c,
            "high": c + 1,
            "low": c - 1,
            "close": c,
            "volume": 1e6,
        },
        index=t,
    )
    comp = compute_p_pine_components(ohlcv)
    vhf = comp["P24_VHF"].dropna().unique().tolist()
    assert set(vhf).issubset({-1.0, 0.0, 1.0})
