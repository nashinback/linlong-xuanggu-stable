"""K 线 /indicators 与信号追踪共用的「指定交易日三指标」快照。"""

from __future__ import annotations

from typing import Any

import pandas as pd

from core.config import decision_juece_a_span, get_chart_ohlcv_period, get_ohlcv_cache_ttl_seconds
from data.ohlcv import normalize_interval_range
from indicators.decision_curve import (
    DecisionCurveParams,
    compute_decision_frame,
    decision_curve_rows_for_api,
)
from indicators.mid_direction import (
    candles_to_ohlcv_df,
    compute_mid_direction_frame,
    mid_direction_rows_for_api,
)
from indicators.saturation import compute_saturation_frame, saturation_rows_for_api
from screener.engine import _load_scan_ohlcv
from screener.juece_cross_events import juece_cross_labels, juece_cross_on_last_bar


def _bar_date_key(ts: Any) -> str:
    if hasattr(ts, "strftime"):
        return ts.strftime("%Y-%m-%d")
    return str(ts)[:10]


def _parse_date(s: str) -> pd.Timestamp | None:
    try:
        return pd.Timestamp(str(s).strip()[:10])
    except Exception:
        return None


def _row_on_date(rows: list[dict[str, Any]], bar_key: str) -> dict[str, Any] | None:
    for r in rows:
        t = r.get("time")
        if t is None:
            continue
        if str(t)[:10] == bar_key:
            return r
    return None


def load_chart_daily_candles(
    symbol: str,
    *,
    ohlcv_range: str | None = None,
) -> tuple[list[dict[str, Any]], str, str]:
    """与 GET /api/stock/{sym}/indicators 默认日线窗口一致。"""
    sym = symbol.strip().upper()
    range_alias = (ohlcv_range or get_chart_ohlcv_period()).strip() or "6mo"
    interval_n, period_n = normalize_interval_range("1d", range_alias)
    candles, provider = _load_scan_ohlcv(
        sym,
        interval_n,
        period_n,
        cache_ttl_seconds=get_ohlcv_cache_ttl_seconds(),
        purpose="chart",
    )
    return candles, provider, period_n


def indicator_values_on_date(
    symbol: str,
    scan_date: str,
    *,
    ohlcv_range: str | None = None,
) -> dict[str, Any]:
    """
    取 scan_date（或之前最近交易日）的三指标，序列化与 /indicators API 相同。
  """
    target = _parse_date(scan_date)
    if target is None:
        return {"ok": False, "error": "invalid scan_date"}
    sym = symbol.strip().upper()
    if not sym:
        return {"ok": False, "error": "empty symbol"}

    candles, provider, period_n = load_chart_daily_candles(sym, ohlcv_range=ohlcv_range)
    if not candles:
        return {"ok": False, "error": "no OHLCV"}
    df = candles_to_ohlcv_df(candles)
    if df.empty or not isinstance(df.index, pd.DatetimeIndex):
        return {"ok": False, "error": "no OHLCV"}

    idx = df.index[df.index.normalize() <= target.normalize()]
    if len(idx) == 0:
        return {"ok": False, "error": f"no bar on or before {scan_date}"}
    bar_ts = idx[-1]
    bar_key = _bar_date_key(bar_ts)

    dp = DecisionCurveParams(juece_a_span=decision_juece_a_span())
    mid_rows = mid_direction_rows_for_api(df)
    dec_rows = decision_curve_rows_for_api(df, params=dp)
    sat_rows = saturation_rows_for_api(df)

    mr = _row_on_date(mid_rows, bar_key)
    dr = _row_on_date(dec_rows, bar_key)
    sr = _row_on_date(sat_rows, bar_key)
    if mr is None or dr is None or sr is None:
        return {"ok": False, "error": f"no indicator row for {bar_key}"}

    mid = compute_mid_direction_frame(df)
    dec = compute_decision_frame(df, dp)
    if bar_ts not in mid.index:
        return {"ok": False, "error": f"no indicator row for {bar_key}"}
    bar_loc = mid.index.get_loc(bar_ts)
    if isinstance(bar_loc, slice):
        bar_loc = int(bar_loc.stop or 0) - 1
    if bar_loc < 1:
        return {"ok": False, "error": "insufficient history for cross"}

    mrow = mid.iloc[bar_loc]
    drow = dec.iloc[bar_loc]
    prev_d = dec.iloc[bar_loc - 1]
    juece = dr.get("juece")
    prev_j = prev_d.get("juece")
    try:
        juece_f = float(juece) if juece is not None and pd.notna(juece) else None
    except (TypeError, ValueError):
        juece_f = None
    try:
        prev_j_f = float(prev_j) if prev_j is not None and pd.notna(prev_j) else None
    except (TypeError, ValueError):
        prev_j_f = None

    cross = juece_cross_on_last_bar(prev_j_f, juece_f)
    cross_signals = juece_cross_labels(cross)
    state_signals: list[str] = []
    sat_v = sr.get("sat")
    try:
        sat_f = float(sat_v) if sat_v is not None else None
    except (TypeError, ValueError):
        sat_f = None
    if str(sr.get("satSignal")) == "hot" or (sat_f is not None and sat_f >= 1.0):
        state_signals.append("sat热")
    diff_v = mr.get("diff")
    try:
        diff_f = float(diff_v) if diff_v is not None else None
    except (TypeError, ValueError):
        diff_f = None
    if str(mrow.get("trend")) == "up" or (diff_f or 0) > 0:
        state_signals.append("方向红柱")
    signals = cross_signals + [s for s in state_signals if s not in cross_signals]

    return {
        "ok": True,
        "symbol": sym,
        "scan_date": bar_key,
        "scan_close_price": float(df.loc[bar_ts, "close"]),
        "diff_value": diff_f,
        "juece_value": juece_f,
        "juece_a_value": dr.get("jueceA"),
        "sat_value": sat_f,
        "triggered_signals": signals,
        "cross_signals": cross_signals,
        "state_signals": state_signals,
        "trend": str(mrow.get("trend") or ""),
        "ohlcv_range": period_n,
        "provider": provider,
    }
