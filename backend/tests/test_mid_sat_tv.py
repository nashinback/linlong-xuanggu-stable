"""中期方向线、饱和度与作者 TradingView Pine 对齐的回归测试。"""

import numpy as np
import pandas as pd


def _df(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def test_saturation_tv_ratio_hot():
    """(V/C)/(HV/HC) > 1 → sat=1, satSignal=hot（见 MID_AND_SAT_TRADINGVIEW.md）。"""
    from indicators.saturation import compute_saturation_frame, SaturationParams

    df = _df(
        [
            {"close": 50.0, "volume": 5000.0, "_ts": pd.Timestamp("2024-01-01")},
            {"close": 1.0, "volume": 200.0, "_ts": pd.Timestamp("2024-01-02")},
        ]
    )
    out = compute_saturation_frame(df, SaturationParams(n=2))
    last = out.iloc[-1]
    assert float(last["sat"]) == 1.0
    assert last["sat_signal"] == "hot"


def test_saturation_tv_ratio_neutral():
    from indicators.saturation import compute_saturation_frame, SaturationParams

    df = _df(
        [
            {"close": 10.0, "volume": 100.0, "_ts": pd.Timestamp("2024-01-01")},
            {"close": 10.0, "volume": 100.0, "_ts": pd.Timestamp("2024-01-02")},
        ]
    )
    out = compute_saturation_frame(df, SaturationParams(n=2))
    last = out.iloc[-1]
    assert float(last["sat"]) == 0.0
    assert last["sat_signal"] == "neutral"


def test_mid_direction_mb_span_20_and_band_196():
    from indicators.mid_direction import compute_mid_direction_frame, MidDirectionParams

    rng = np.random.default_rng(0)
    n = 80
    walk = 100 + np.cumsum(rng.normal(0, 0.5, size=n))
    df = pd.DataFrame(
        {
            "open": walk,
            "high": walk + 0.2,
            "low": walk - 0.2,
            "close": walk,
            "volume": rng.uniform(1e6, 2e6, size=n),
            "_ts": pd.date_range("2024-01-01", periods=n, freq="D"),
        }
    )
    p = MidDirectionParams()
    assert p.mb_span == 20
    assert p.band_mult == 1.96
    out = compute_mid_direction_frame(df, p)
    row = out.iloc[-1]
    diff = float(row["diff"])
    mb = float(row["mb"])
    upper = float(row["upper"])
    lower = float(row["lower"])
    assert np.isfinite(diff) and np.isfinite(mb)
    std = float(out["diff"].rolling(20, min_periods=20).std(ddof=0).iloc[-1])
    assert np.isclose(upper, mb + 1.96 * std)
    assert np.isclose(lower, mb - 1.96 * std)
    tr = row["trend"]
    assert tr in ("up", "down", "flat")
    assert tr == ("up" if diff > 0 else "down" if diff < 0 else "flat")


def test_mid_direction_and_saturation_api_rows_align_with_long_df():
    """与 decision_curve 一致：长 OHLCV 时不再截成固定 300/320 根。"""
    from indicators.mid_direction import mid_direction_rows_for_api
    from indicators.saturation import saturation_rows_for_api

    rng = np.random.default_rng(2)
    n = 450
    walk = 50 + np.cumsum(rng.normal(0, 0.3, size=n))
    df = pd.DataFrame(
        {
            "open": walk,
            "high": walk + 0.15,
            "low": walk - 0.15,
            "close": walk,
            "volume": rng.uniform(1e5, 2e5, size=n),
            "_ts": pd.date_range("2022-01-01", periods=n, freq="D"),
        }
    )
    assert len(mid_direction_rows_for_api(df)) == 450
    assert len(saturation_rows_for_api(df)) == 450
    assert len(mid_direction_rows_for_api(df, tail=40)) == 40
    assert len(saturation_rows_for_api(df, max_rows=100)) == 100
