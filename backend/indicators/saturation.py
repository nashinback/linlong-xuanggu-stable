"""
饱和度 — 与策略作者 TradingView study「饱和度test」Pine v4 对齐（overlay）。

Pine（N 默认 20）：
  HighestVol = highest(volume, N)
  HighestClose = highest(close, N)
  SAT = (volume/close)/(HighestVol/HighestClose)*100 > 100
等价于 (volume/close) / (HighestVol/HighestClose) > 1（量价比相对 N 日极值）。

用法（作者）：饱和度为真（1）时可考虑买入 — API 中 `sat`=1、`satSignal`=`hot`。

权威见 `docs/MID_AND_SAT_TRADINGVIEW.md`、`docs/SPEC_AUTHORITY.md`。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

from indicators.api_time import api_time_from_ts

SatSignal = Literal["hot", "neutral", "cold", "no_volume"]


def _saturation_n_default() -> int:
    raw = os.getenv("SATURATION_N", "").strip()
    if not raw:
        return 20
    try:
        n = int(raw)
    except ValueError:
        return 20
    return max(1, min(n, 100))


@dataclass(frozen=True)
class SaturationParams:
    """N：Pine `input` days，默认 20，范围 1–100；可用环境变量 `SATURATION_N` 覆盖默认值。"""

    n: int = 20


def compute_saturation_frame(
    ohlcv: pd.DataFrame,
    params: SaturationParams | None = None,
) -> pd.DataFrame:
    """
    Adds columns:
    - `sat`: 1.0 when Pine SAT true, 0.0 when false, NaN when undefined
    - `sat_signal`: hot | neutral | no_volume
    """
    p = params or SaturationParams(n=_saturation_n_default())
    if ohlcv.empty:
        return pd.DataFrame()

    out = ohlcv.copy()
    close = pd.to_numeric(out["close"], errors="coerce").astype(float)
    vol = pd.to_numeric(out["volume"], errors="coerce").astype(float)

    n = max(1, min(int(p.n), 100))
    hv = vol.rolling(window=n, min_periods=n).max()
    hc = close.rolling(window=n, min_periods=n).max()

    inner = (vol / close) / (hv / hc)
    inner = inner.replace([np.inf, -np.inf], np.nan)

    ready = (
        vol.notna()
        & close.notna()
        & (close > 0)
        & hv.notna()
        & (hv > 0)
        & hc.notna()
        & (hc > 0)
    )

    sat_true = ready & (inner > 1.0)
    sat_false = ready & (inner <= 1.0)

    sat_vals = np.where(sat_true, 1.0, np.where(sat_false, 0.0, np.nan))
    sat = pd.Series(sat_vals, index=out.index, dtype=float)

    sig = np.full(len(out), "no_volume", dtype=object)
    sig[sat_true.to_numpy()] = "hot"
    sig[sat_false.to_numpy()] = "neutral"

    out["sat"] = sat
    out["sat_signal"] = pd.Series(sig, index=out.index)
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


def saturation_rows_for_api(
    ohlcv: pd.DataFrame,
    params: SaturationParams | None = None,
    *,
    tail: int | None = None,
    max_rows: int = 8000,
    intraday: bool = False,
) -> list[dict[str, Any]]:
    """
    Serialize rows for REST JSON.

    - ``tail=None``: all computed bars up to ``max_rows`` (align with long ``range`` OHLCV).
    - ``tail=N``: last N bars (still capped by ``max_rows``).
    """
    full = compute_saturation_frame(ohlcv, params)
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

        s = r.get("sat_signal", "no_volume")
        if s not in ("hot", "neutral", "cold", "no_volume"):
            s = "no_volume"

        rows.append(
            {
                "time": time_v,
                "sat": _json_float(r.get("sat")),
                "satSignal": s,
            }
        )
    return rows


def saturation_meta(params: SaturationParams | None = None) -> dict[str, Any]:
    p = params or SaturationParams(n=_saturation_n_default())
    return {
        "algorithm": "tv_saturation_zhugu_v4",
        "note": "SAT = (V/C)/(HV/HC)>1 with N-day highest volume & close; sat=1 hot=buy hint per author.",
        "params": {
            "n": p.n,
            "envSaturationN": os.getenv("SATURATION_N", "").strip() or None,
        },
    }
