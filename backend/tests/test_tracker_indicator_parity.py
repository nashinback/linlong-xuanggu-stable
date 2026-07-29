"""追踪器三指标须与 K 线 /indicators API 序列化一致。"""

from __future__ import annotations

import numpy as np
import pandas as pd

from indicators.chart_snapshot import indicator_values_on_date
from indicators.decision_curve import DecisionCurveParams, decision_curve_rows_for_api
from indicators.mid_direction import candles_to_ohlcv_df, mid_direction_rows_for_api
from indicators.saturation import saturation_rows_for_api
from core.config import decision_juece_a_span


def _synthetic_candles(n: int = 90, *, start: str = "2026-01-02") -> list[dict]:
    idx = pd.bdate_range(start, periods=n)
    rows: list[dict] = []
    price = 100.0
    for i, d in enumerate(idx):
        price += np.sin(i / 7.0) * 0.8 + 0.05
        o = price - 0.2
        h = price + 0.5
        low = price - 0.6
        c = price
        rows.append(
            {
                "time": d.strftime("%Y-%m-%d"),
                "open": o,
                "high": h,
                "low": low,
                "close": c,
                "volume": 1_000_000 + i * 1000,
            }
        )
    return rows


def test_indicator_snapshot_matches_api_rows(monkeypatch):
    candles = _synthetic_candles()
    scan_date = candles[-3]["time"]

    def fake_load(sym, ohlcv_range=None):
        return candles, "test", "6mo"

    monkeypatch.setattr("indicators.chart_snapshot.load_chart_daily_candles", fake_load)

    snap = indicator_values_on_date("TEST", scan_date, ohlcv_range="6mo")
    assert snap["ok"] is True
    assert snap["scan_date"] == scan_date

    df = candles_to_ohlcv_df(candles)
    dp = DecisionCurveParams(juece_a_span=decision_juece_a_span())
    mr = next(r for r in mid_direction_rows_for_api(df) if str(r["time"])[:10] == scan_date)
    dr = next(r for r in decision_curve_rows_for_api(df, params=dp) if str(r["time"])[:10] == scan_date)
    sr = next(r for r in saturation_rows_for_api(df) if str(r["time"])[:10] == scan_date)

    assert snap["diff_value"] == mr["diff"]
    assert snap["juece_value"] == dr["juece"]
    assert snap["sat_value"] == sr["sat"]


def test_chart_snapshot_ignores_scan_ohlcv_range(monkeypatch):
    """追踪/K 线三指标用 CHART_OHLCV_RANGE（默认 6mo），不因 SCAN_OHLCV_RANGE=5y 漂移。"""
    from core.config import get_chart_ohlcv_period, get_scan_ohlcv_period

    monkeypatch.setenv("SCAN_OHLCV_RANGE", "5y")
    monkeypatch.delenv("CHART_OHLCV_RANGE", raising=False)
    assert get_scan_ohlcv_period() == "5y"
    assert get_chart_ohlcv_period() == "6mo"

    candles = _synthetic_candles()
    scan_date = candles[-3]["time"]
    seen: list[str | None] = []

    def fake_load(sym, ohlcv_range=None):
        seen.append(ohlcv_range)
        return candles, "test", ohlcv_range or "6mo"

    monkeypatch.setattr("indicators.chart_snapshot.load_chart_daily_candles", fake_load)

    from data.tracker_snapshot import indicator_snapshot_on_date

    snap = indicator_snapshot_on_date("TEST", scan_date)
    assert snap["ok"] is True
    assert seen == ["6mo"]
    assert snap["ohlcv_range"] == "6mo"
