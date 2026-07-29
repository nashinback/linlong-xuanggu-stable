"""
麟龙中期方向线 — 与策略作者 TradingView study「中期方向线」Pine v4 对齐。

Pine 摘要：
- EMADIFF = ema(close,12) - ema(close,50)
- MB = ema(EMADIFF, 20)
- UPPER = MB + 1.96 * stdev(EMADIFF, 20)
- LOWER = MB - 1.96 * stdev(EMADIFF, 20)

`trend`（供扫描/API）：与柱体红绿一致 — EMADIFF > 0 为 **up**（红），< 0 为 **down**（绿），否则 **flat**。
权威与用法说明见 `docs/MID_AND_SAT_TRADINGVIEW.md`、`docs/SPEC_AUTHORITY.md`。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

from indicators.api_time import api_time_from_ts

Trend = Literal["up", "down", "flat"]


@dataclass(frozen=True)
class MidDirectionParams:
    fast: int = 12
    slow: int = 50
    """Pine: MB = ema(EMADIFF, 20)"""
    mb_span: int = 20
    """Pine: stdev(EMADIFF, 20) 与上下轨窗口一致"""
    band_period: int = 20
    """Pine: 1.96 * stdev"""
    band_mult: float = 1.96
    """保留字段：当前趋势按 DIFF 与 0 比较，不启用中性带。"""
    neutral_band_pct: float = 0.0


def candles_to_ohlcv_df(candles: list[dict[str, Any]]) -> pd.DataFrame:
    """Normalize API candle list (from /api/stock/.../data) to a sorted DataFrame."""
    if not candles:
        return pd.DataFrame()
    df = pd.DataFrame(candles)
    colmap = {c.lower(): c for c in df.columns}
    close_k = colmap.get("close")
    if not close_k:
        raise ValueError("candles must include 'close'")
    out = pd.DataFrame(
        {
            "open": df[colmap.get("open", close_k)].astype(float),
            "high": df[colmap.get("high", close_k)].astype(float),
            "low": df[colmap.get("low", close_k)].astype(float),
            "close": df[close_k].astype(float),
        }
    )
    if "volume" in colmap:
        out["volume"] = df[colmap["volume"]].astype(float)
    else:
        out["volume"] = np.nan

    time_col = colmap.get("time")
    if time_col is None:
        out["_ts"] = pd.RangeIndex(len(out))
    else:
        t = df[time_col]
        if pd.api.types.is_numeric_dtype(t):
            med = float(t.dropna().median()) if t.notna().any() else 0.0
            if med > 1e9:
                out["_ts"] = pd.to_datetime(t, unit="s", utc=True, errors="coerce")
            else:
                out["_ts"] = pd.to_datetime(t, errors="coerce", utc=True)
        elif t.dtype == object or pd.api.types.is_string_dtype(t):
            parsed = pd.to_datetime(t, errors="coerce", utc=True)
            if parsed.notna().all():
                out["_ts"] = parsed
            else:
                out["_ts"] = t
        else:
            out["_ts"] = pd.to_datetime(t, errors="coerce", utc=True)
    if "_ts" in out.columns:
        idx = pd.to_datetime(out["_ts"], errors="coerce", utc=True)
        out = out.drop(columns=["_ts"])
        if idx.notna().sum() >= max(1, len(out) // 2):
            out.index = idx
            out = out.sort_index()
            out = out.loc[out.index.notna()]
            if isinstance(out.index, pd.DatetimeIndex) and out.index.tz is not None:
                out.index = out.index.tz_convert("UTC").tz_localize(None)
            return out
    return out.reset_index(drop=True)


def _ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False, min_periods=span).mean()


def compute_mid_direction_frame(
    ohlcv: pd.DataFrame,
    params: MidDirectionParams | None = None,
) -> pd.DataFrame:
    """
    Input: DataFrame from candles_to_ohlcv_df (columns open, high, low, close, volume, _ts).
    Output: same index + exp12, exp50, diff, mb, upper, lower, trend (string).
    """
    p = params or MidDirectionParams()
    if ohlcv.empty:
        return pd.DataFrame()
    close = ohlcv["close"].astype(float)
    exp12 = _ema(close, p.fast)
    exp50 = _ema(close, p.slow)
    diff = exp12 - exp50
    mb = _ema(diff, p.mb_span)
    roll = diff.rolling(window=p.band_period, min_periods=p.band_period)
    # TradingView stdev(series, length) 与 rolling 总体标准差（ddof=0）对齐
    std = roll.std(ddof=0)
    upper = mb + p.band_mult * std
    lower = mb - p.band_mult * std

    ok = diff.notna()
    trend = pd.Series(
        np.where(ok & (diff > 0), "up", np.where(ok & (diff < 0), "down", "flat")),
        index=close.index,
    )

    out = ohlcv.copy()
    out["exp12"] = exp12
    out["exp50"] = exp50
    out["diff"] = diff
    out["mb"] = mb
    out["upper"] = upper
    out["lower"] = lower
    out["trend"] = trend
    return out


def _json_float(x: Any) -> float | None:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if np.isnan(v) or np.isinf(v):
        return None
    return v


def mid_direction_rows_for_api(
    ohlcv: pd.DataFrame,
    params: MidDirectionParams | None = None,
    *,
    tail: int | None = None,
    max_rows: int = 8000,
    intraday: bool = False,
) -> list[dict[str, Any]]:
    """
    Serialize rows for REST JSON (camelCase keys for frontend).

    - ``tail=None``: all computed bars up to ``max_rows`` (align with long ``range`` OHLCV).
    - ``tail=N``: last N bars (still capped by ``max_rows``).
    """
    full = compute_mid_direction_frame(ohlcv, params)
    if full.empty:
        return []
    n = len(full)
    cap = max(1, int(max_rows))
    if tail is None:
        t = min(n, cap)
    else:
        t = min(max(1, int(tail)), n, cap)
    tail_df = full.iloc[-t:].copy()
    rows: list[dict[str, Any]] = []
    for idx, r in tail_df.iterrows():
        ts = r.get("_ts")
        if ts is None or (isinstance(ts, float) and pd.isna(ts)):
            ts = idx
        time_v = api_time_from_ts(ts, intraday=intraday)

        tr = r.get("trend", "flat")
        if tr not in ("up", "down", "flat"):
            tr = "flat"

        rows.append(
            {
                "time": time_v,
                "exp12": _json_float(r.get("exp12")),
                "exp50": _json_float(r.get("exp50")),
                "diff": _json_float(r.get("diff")),
                "mb": _json_float(r.get("mb")),
                "upper": _json_float(r.get("upper")),
                "lower": _json_float(r.get("lower")),
                "trend": tr,
            }
        )
    return rows


def mid_direction_meta(params: MidDirectionParams | None = None) -> dict[str, Any]:
    p = params or MidDirectionParams()
    return {
        "algorithm": "tv_mid_direction_zhugu_v4",
        "note": "Matches TradingView study 中期方向线: MB=ema(DIFF,20), band=1.96*stdev(DIFF,20); trend=sign(DIFF).",
        "params": {
            "fast": p.fast,
            "slow": p.slow,
            "mbSpan": p.mb_span,
            "bandPeriod": p.band_period,
            "bandMult": p.band_mult,
            "neutralBandPct": p.neutral_band_pct,
        },
    }
