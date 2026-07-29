"""决策曲线 TV Pine P：冒烟测试（需 numpy/pandas）。"""

import numpy as np
import pandas as pd


def _sample_ohlcv(n: int = 320) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    t = pd.date_range("2020-01-01", periods=n, freq="D")
    c = 100 + np.cumsum(rng.normal(0, 0.8, size=n))
    h = c + rng.uniform(0.2, 1.5, size=n)
    low = c - rng.uniform(0.2, 1.5, size=n)
    o = np.roll(c, 1)
    o[0] = c[0]
    v = rng.uniform(1e6, 5e6, size=n)
    return pd.DataFrame(
        {"open": o, "high": h, "low": low, "close": c, "volume": v, "_ts": t},
        index=t,
    )


def test_compute_p_pine_runs_and_finite_tail():
    from indicators.decision_curve_pine import compute_p_pine

    df = _sample_ohlcv(320)
    p = compute_p_pine(df)
    assert len(p) == len(df)
    tail = p.iloc[-5:].dropna()
    assert len(tail) >= 1
    assert np.all(np.isfinite(tail.to_numpy()))


def test_compute_p_pine_components_matches_total():
    from indicators.decision_curve_pine import compute_p_pine, compute_p_pine_components, pine_submetric_names

    df = _sample_ohlcv(320)
    p = compute_p_pine(df)
    comp = compute_p_pine_components(df)
    assert list(comp.columns)[-1] == "P_total"
    assert set(pine_submetric_names()).issubset(comp.columns)
    diff = (comp["P_total"] - p).abs().dropna()
    assert (diff < 1e-9).all()


def test_compute_p_pine_components_column_order_matches_names():
    from indicators.decision_curve_pine import compute_p_pine_components, pine_submetric_names

    df = _sample_ohlcv(80)
    comp = compute_p_pine_components(df)
    names = pine_submetric_names()
    assert len(names) == 27
    assert list(comp.columns[: len(names)]) == names


def test_compute_decision_frame_default_uses_pine_p(monkeypatch):
    monkeypatch.delenv("DECISION_CURVE_LEGACY_24_RULES", raising=False)
    from indicators.decision_curve import compute_decision_frame

    out = compute_decision_frame(_sample_ohlcv(320))
    assert "p" in out.columns and "juece" in out.columns
    pv = out["p"].dropna()
    assert len(pv) > 0
    assert np.isfinite(float(pv.iloc[-1]))
    assert np.isfinite(float(out["juece"].reindex(pv.index).iloc[-1]))


def test_legacy_24_rules_clip_p(monkeypatch):
    monkeypatch.setenv("DECISION_CURVE_LEGACY_24_RULES", "1")
    # re-import to pick env... decision_curve reads env at call time not import
    from indicators.decision_curve import compute_decision_frame

    out = compute_decision_frame(_sample_ohlcv(200))
    assert 0 <= float(out["p"].iloc[-1]) <= 24
