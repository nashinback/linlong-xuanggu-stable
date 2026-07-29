"""PE/PB 仓位建议单元测试。"""

import pandas as pd

from data.valuation_position import (
    _find_stmt_row,
    _median,
    _normalize_financial_df,
    _pe_pb_samples_from_income,
    compute_valuation_position,
    _combine_position,
)


def test_pe_pb_both_slightly_high_combined_70():
    out = compute_valuation_position(
        pe=30.0,
        pb=1.5,
        pe_median=20.0,
        pb_median=1.0,
        sector="Consumer Cyclical",
        industry="Retail",
        max_position_pct=100.0,
    )
    assert out["peTierZh"] == "略偏高"
    assert out["pbTierZh"] == "略偏高"
    assert out["combinedPositionPct"] == 70


def test_both_extremely_high_combined_30():
    out = compute_valuation_position(
        pe=50.0,
        pb=4.0,
        pe_median=20.0,
        pb_median=1.5,
        sector="Consumer Cyclical",
        industry="Retail",
        max_position_pct=120.0,
    )
    assert out["peTierZh"] == "极度偏高"
    assert out["pbTierZh"] == "极度偏高"
    assert out["combinedPositionPct"] == 30


def test_ignore_pb_for_auto_manufacturers():
    out = compute_valuation_position(
        pe=50.0,
        pb=18.0,
        pe_median=30.0,
        pb_median=5.0,
        sector="Consumer Cyclical",
        industry="Auto Manufacturers",
        max_position_pct=100.0,
    )
    assert out["ignorePb"] is True
    assert "参考性弱" in out["valueNoteZh"]
    assert "PB 18.00" in out["valueNoteZh"]
    assert "历史中位数 5.00" in out["valueNoteZh"]


def test_ignore_pb_for_technology_sector():
    out = compute_valuation_position(
        pe=22.0,
        pb=8.0,
        pe_median=20.0,
        pb_median=3.0,
        sector="Technology",
        industry="Software",
        max_position_pct=100.0,
    )
    assert out["ignorePb"] is True
    assert out["pbTierZh"] == "PB 参考性弱"
    assert out["peTierZh"] == "正常"
    assert out["combinedPositionPct"] == 100


def test_pe_invalid_uses_pb_only():
    out = compute_valuation_position(
        pe=-5.0,
        pb=1.2,
        pe_median=15.0,
        pb_median=1.0,
        sector="Financial Services",
        industry="Banks",
        max_position_pct=100.0,
    )
    assert out["peTierZh"] == "PE 无效"
    assert out["combinedPositionPct"] == 100


def test_pe_pb_without_median_no_fake_normal():
    """无 5 年中位数时不应以当前 PE/PB 冒充中位数。"""
    out = compute_valuation_position(
        pe=8.5,
        pb=1.03,
        pe_median=None,
        pb_median=None,
        sector="Financial Services",
        industry="Asset Management",
        max_position_pct=100.0,
    )
    assert out["peTierZh"] == "无历史中位数"
    assert out["pbTierZh"] == "无历史中位数"
    assert out["combinedPositionPct"] is None
    assert out.get("peMedianEstimated") is True
    assert out.get("pbMedianEstimated") is True


def test_low_pe_and_low_pb_caps_at_max_position():
    combined = _combine_position(
        pe_pct=120,
        pb_pct=120,
        pe_label="偏低",
        pb_label="偏低",
        pe_active=True,
        pb_active=True,
        max_position_pct=100.0,
    )
    assert combined == 100


def test_normalize_financial_df_metrics_stay_in_index():
    """yfinance 常见形状：行=科目，列=季度日期；不得转置成日期在 index。"""
    idx = ["Total Revenue", "Net Income", "Diluted EPS"] + [f"metric_{i}" for i in range(20)]
    cols = pd.to_datetime(
        ["2024-09-30", "2024-06-30", "2024-03-31", "2023-12-31", "2023-09-30"]
    )
    raw = pd.DataFrame({c: [float(i)] * len(idx) for i, c in enumerate(cols)}, index=idx)
    norm = _normalize_financial_df(raw)
    assert norm is not None
    assert "Diluted EPS" in norm.index
    assert _find_stmt_row(norm, ("Diluted EPS",)) is not None


def test_pe_samples_from_annual_income():
    idx = ["Diluted EPS"]
    cols = pd.to_datetime(["2024-09-30", "2023-09-30", "2022-09-30", "2021-09-30", "2020-09-30"])
    inc = pd.DataFrame({c: [5.0 + i * 0.2] for i, c in enumerate(cols)}, index=idx)
    inc = _normalize_financial_df(inc)
    hist_idx = pd.date_range("2020-01-01", periods=2000, freq="D")
    hist = pd.DataFrame({"Close": [100.0 + i * 0.05 for i in range(len(hist_idx))]}, index=hist_idx)
    from data.valuation_position import _pe_samples_from_annual_income

    pes = _pe_samples_from_annual_income(inc, hist, shares=1.0)
    assert len(pes) >= 3


def test_pe_samples_from_normalized_income_ttm():
    idx = ["Diluted EPS"]
    cols = pd.to_datetime(
        ["2024-09-30", "2024-06-30", "2024-03-31", "2023-12-31", "2023-09-30"]
    )
    inc = pd.DataFrame({c: [2.0 + i * 0.1] for i, c in enumerate(cols)}, index=idx)
    inc = _normalize_financial_df(inc)
    hist_idx = pd.date_range("2023-01-01", periods=400, freq="D")
    hist = pd.DataFrame({"Close": [100.0 + i * 0.1 for i in range(len(hist_idx))]}, index=hist_idx)
    pes = _pe_pb_samples_from_income(inc, hist, shares=1.0)
    assert len(pes) >= 2


def test_current_ttm_eps_from_quarterly_income():
    from data.valuation_position import _current_ttm_eps

    class _T:
        @property
        def quarterly_income_stmt(self):
            idx = ["Diluted EPS"]
            cols = pd.to_datetime(
                ["2024-09-30", "2024-06-30", "2024-03-31", "2023-12-31"]
            )
            return _normalize_financial_df(
                pd.DataFrame([[2.0, 2.1, 2.2, 2.3]], index=idx, columns=cols)
            )

    eps = _current_ttm_eps(_T(), shares=1.0)
    assert eps is not None
    assert abs(eps - 8.6) < 0.01


def test_pb_median_from_current_bvps_local():
    from data.valuation_position import _ensure_pe_pb_medians, _pb_samples_from_current_bvps

    hist_idx = pd.date_range("2020-01-01", periods=800, freq="D")
    hist = pd.DataFrame({"Close": [50.0 + i * 0.02 for i in range(len(hist_idx))]}, index=hist_idx)
    pbs = _pb_samples_from_current_bvps(hist, 10.0)
    assert len(pbs) >= 3
    assert _median(pbs) is not None


def test_pe_median_fallback_after_filter_clears_bad_samples():
    from data.valuation_position import _filter_pe_samples, _pe_samples_from_current_ttm_eps

    hist_idx = pd.date_range("2020-01-01", periods=800, freq="D")
    hist = pd.DataFrame({"Close": [120.0 + i * 0.05 for i in range(len(hist_idx))]}, index=hist_idx)
    pes = _filter_pe_samples([1.0, 2.0], hist)
    assert len(pes) < 3
    fallback = _pe_samples_from_current_ttm_eps(hist, 6.0)
    fixed = _filter_pe_samples(pes + fallback, hist)
    assert len(fixed) >= 3
