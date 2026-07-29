"""决策值 Juece 与 P 的合成：默认 (36+P)*1.36（作者 TV）；可选 DECISION_JUECE_LINEAR_FORM 用 36+P*1.36。"""


def test_default_juece_formula_is_tv_parentheses(monkeypatch):
    monkeypatch.delenv("DECISION_JUECE_LEGACY_PARENTHESES", raising=False)
    monkeypatch.delenv("DECISION_JUECE_LINEAR_FORM", raising=False)
    from indicators.decision_curve import decision_curve_meta

    meta = decision_curve_meta()
    assert meta["jueceFormula"] == "(36 + P) * 1.36"
    assert meta.get("legacyParentheses") is True


def test_linear_form_env_uses_expansion(monkeypatch):
    monkeypatch.delenv("DECISION_JUECE_LEGACY_PARENTHESES", raising=False)
    monkeypatch.setenv("DECISION_JUECE_LINEAR_FORM", "1")
    from indicators.decision_curve import decision_curve_meta

    meta = decision_curve_meta()
    assert meta["jueceFormula"] == "36 + P * 1.36"
    assert meta.get("legacyParentheses") is False


def test_legacy_parentheses_zero_uses_linear(monkeypatch):
    monkeypatch.setenv("DECISION_JUECE_LEGACY_PARENTHESES", "0")
    monkeypatch.delenv("DECISION_JUECE_LINEAR_FORM", raising=False)
    from indicators.decision_curve import decision_curve_meta

    meta = decision_curve_meta()
    assert meta["jueceFormula"] == "36 + P * 1.36"
    assert meta.get("legacyParentheses") is False


def test_reference_lines_match_tv_hlines():
    from indicators.decision_curve import decision_curve_meta

    meta = decision_curve_meta()
    assert meta["referenceLines"] == {"B": 36.0, "A": 44.0, "S": 56.0, "C": 71.0}


def test_juece_a_span_in_meta_from_params():
    from indicators.decision_curve import DecisionCurveParams, decision_curve_meta

    m = decision_curve_meta(DecisionCurveParams(juece_a_span=9))
    assert m["params"]["jueceASpan"] == 9


def test_decision_juece_a_span_from_env(monkeypatch):
    monkeypatch.setenv("DECISION_JUECE_A_SPAN", "11")
    from core.config import decision_juece_a_span

    assert decision_juece_a_span() == 11


def test_decision_juece_a_span_clamped_high(monkeypatch):
    monkeypatch.setenv("DECISION_JUECE_A_SPAN", "500")
    from core.config import decision_juece_a_span

    assert decision_juece_a_span() == 99


def test_decision_juece_a_span_clamped_low(monkeypatch):
    monkeypatch.setenv("DECISION_JUECE_A_SPAN", "1")
    from core.config import decision_juece_a_span

    assert decision_juece_a_span() == 2


def test_decision_curve_rows_for_api_aligns_with_ohlcv_length(monkeypatch):
    """曾固定 tail=320：长 range 时漏掉早期 bar，柱上 C 等穿越会凭空变少。"""
    monkeypatch.delenv("DECISION_CURVE_LEGACY_24_RULES", raising=False)
    import numpy as np
    import pandas as pd

    from indicators.decision_curve import decision_curve_rows_for_api

    n = 600
    rng = np.random.default_rng(1)
    t = pd.date_range("2018-06-01", periods=n, freq="D")
    c = 100 + np.cumsum(rng.normal(0, 0.5, size=n))
    h = c + rng.uniform(0.2, 1.2, size=n)
    low = c - rng.uniform(0.2, 1.2, size=n)
    o = np.roll(c, 1)
    o[0] = c[0]
    v = rng.uniform(1e6, 5e6, size=n)
    df = pd.DataFrame({"open": o, "high": h, "low": low, "close": c, "volume": v, "_ts": t}, index=t)

    rows = decision_curve_rows_for_api(df)
    assert len(rows) == 600

    rows_cap = decision_curve_rows_for_api(df, max_rows=100)
    assert len(rows_cap) == 100

    rows_tail = decision_curve_rows_for_api(df, tail=50)
    assert len(rows_tail) == 50
