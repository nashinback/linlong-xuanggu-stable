"""回测日期比较：UTC DatetimeIndex 与 naive 区间边界。"""

import pandas as pd

from backtest.engine import run_backtest


def test_backtest_counts_buy_signals_with_utc_index(monkeypatch):
    idx = pd.date_range("2023-01-03", periods=260, freq="B", tz="UTC")
    ohlcv = pd.DataFrame(
        {
            "open": [100.0] * len(idx),
            "high": [101.0] * len(idx),
            "low": [99.0] * len(idx),
            "close": [100.5] * len(idx),
            "volume": [1_000_000.0] * len(idx),
        },
        index=idx,
    )
    mid = pd.DataFrame({"trend": ["up"] * len(idx), "diff": [1.0] * len(idx), "upper": [0.5] * len(idx)}, index=idx)
    sat = pd.DataFrame({"sat": [1.0] * len(idx), "sat_signal": ["hot"] * len(idx)}, index=idx)
    dec = pd.DataFrame({"juece": [50.0] * len(idx), "p": [10.0] * len(idx)}, index=idx)

    def fake_load(sym, start, end):
        return ohlcv, mid, sat, dec

    monkeypatch.setattr("backtest.engine._load_symbol_frames", fake_load)
    out = run_backtest(
        ["TEST"],
        "2023-06-01",
        "2024-06-01",
        buy_conditions={"mid_red": True, "sat_hot": True},
        buy_logic="AND",
        sell_conditions={"mid_green": True},
        max_hold_days=30,
        max_loss_pct=10.0,
        max_gain_pct=None,
    )
    diag = out["diagnostics"]
    assert diag["symbolsWithData"] == 1
    assert diag["buySignalBars"] > 0
    assert len(out["trades"]) > 0
