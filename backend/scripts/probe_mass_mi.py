#!/usr/bin/env python3
"""
Probe MASS (P22) index on a single day — OHLC matches TV but MI may differ
due to warm-up window or formula params.

Usage:
  .\\.venv\\Scripts\\python.exe scripts\\probe_mass_mi.py ^
    --ohlcv out_pine_dump\\AAPL_1d_1y_ohlcv.csv ^
    --date 2026-04-17
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from indicators.decision_curve_pine import _ema, _sum_roll


def _mi(ohlc: pd.DataFrame, ema_span: int, sum_len: int) -> pd.Series:
    hl = ohlc["high"].astype(float) - ohlc["low"].astype(float)
    e1 = _ema(hl, ema_span)
    ratio = e1 / _ema(e1, ema_span)
    return _sum_roll(ratio, sum_len)


def _p22_level(mi: float, thr: float) -> float:
    if mi > thr:
        return 2.0
    if mi < thr:
        return -2.0
    return 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe MASS MI on one date.")
    parser.add_argument("--ohlcv", type=Path, required=True)
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    args = parser.parse_args()

    raw = pd.read_csv(args.ohlcv)
    tcol = "time" if "time" in raw.columns else "date"
    raw[tcol] = raw[tcol].astype(str).str[:10]
    ohlc = raw.rename(
        columns={c: c.lower() for c in raw.columns if str(c).lower() in ("open", "high", "low", "close", "volume")}
    )
    day = args.date[:10]
    if day not in set(ohlc[tcol]):
        print(f"error: {day} not in OHLCV", file=sys.stderr)
        return 1
    i = int(ohlc.index[ohlc[tcol] == day][0])
    row = ohlc.iloc[i]
    print(f"=== {day} OHLC (from CSV) ===")
    print(f"  O={float(row['open']):.4f} H={float(row['high']):.4f} L={float(row['low']):.4f} C={float(row['close']):.4f}")
    print(f"  bars in file: {len(ohlc)} (warm-up affects EMA/SUM)")
    print()

    print("=== default (ema=9, sum=25, thr=26.5) ===")
    mi_def = _mi(ohlc, 9, 25)
    v = float(mi_def.iloc[i])
    print(f"  MI={v:.4f}  P22={_p22_level(v, 26.5):+.0f}  (need MI>26.5 for +2)")
    print()

    print("=== sweep ema_span x sum_len (MI on target day) ===")
    best_hi = None
    for ema_span in (7, 8, 9, 10, 12):
        for sum_len in (9, 12, 18, 22, 24, 25, 26):
            mi_s = _mi(ohlc, ema_span, sum_len)
            val = float(mi_s.iloc[i])
            if np.isnan(val):
                continue
            p22 = _p22_level(val, 26.5)
            tag = " <-- +2" if p22 > 0 else ""
            if p22 > 0 and (best_hi is None or abs(val - 26.5) < best_hi[0]):
                best_hi = (abs(val - 26.5), ema_span, sum_len, val)
            if ema_span == 9 and sum_len in (24, 25, 26):
                print(f"  ema={ema_span} sum={sum_len}: MI={val:.4f} P22={p22:+.0f}{tag}")

    if best_hi:
        _, es, sl, val = best_hi
        print()
        print(f"closest params giving P22=+2 at thr=26.5: ema={es} sum={sl} MI={val:.4f}")

    print()
    print("=== threshold sweep (default MI formula) ===")
    for thr in (24.0, 24.5, 25.0, 25.5, 26.0, 26.5, 27.0):
        print(f"  thr={thr:.1f}: P22={_p22_level(v, thr):+.0f}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
