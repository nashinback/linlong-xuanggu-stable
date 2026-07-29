#!/usr/bin/env python3
"""
Export a day-by-day alignment sheet for Decision Curve parity checks.

Output columns:
- time
- p_total
- juece
- juece_a
- cross_B / cross_A / cross_S / cross_C
- primary_label (priority: C > S > B > A)

Usage (from backend):
  .\\.venv\\Scripts\\python.exe scripts\\export_juece_alignment_sheet.py AAPL --interval 1d --range 1y --tail 80 -o out_pine_dump
  .\\.venv\\Scripts\\python.exe scripts\\export_juece_alignment_sheet.py --input-csv .\\AAPL_ohlcv.csv --label AAPL_LOCAL -o out_pine_dump
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.config import ohlcv_stooq_fallback_enabled
from data.ohlcv import candles_ohlcv_finite_rows, fetch_ohlcv_with_fallback, normalize_interval_range
from indicators.decision_curve import DecisionCurveParams, compute_decision_frame
from indicators.decision_curve_pine import compute_p_pine_components
from indicators.mid_direction import candles_to_ohlcv_df


def _cross_flags(j: pd.Series, params: DecisionCurveParams) -> pd.DataFrame:
    prev = j.shift(1)
    cross_b = ((prev <= params.line_b) & (j > params.line_b)).fillna(False)
    cross_a = ((prev <= params.line_a) & (j > params.line_a)).fillna(False)
    cross_s = ((prev >= params.line_s) & (j < params.line_s)).fillna(False)
    cross_c = ((prev >= params.line_c) & (j < params.line_c)).fillna(False)

    primary = pd.Series("", index=j.index, dtype=object)
    primary = primary.mask(cross_a, "A")
    primary = primary.mask(cross_b, "B")
    primary = primary.mask(cross_s, "S")
    primary = primary.mask(cross_c, "C")

    return pd.DataFrame(
        {
            "cross_B": cross_b,
            "cross_A": cross_a,
            "cross_S": cross_s,
            "cross_C": cross_c,
            "primary_label": primary,
        },
        index=j.index,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Export Decision Curve day-by-day alignment sheet.")
    parser.add_argument("symbol", nargs="?", default="", help="Ticker symbol (e.g. AAPL), omit if --input-csv")
    parser.add_argument("--interval", default="1d")
    parser.add_argument("--range", dest="range_key", default="1y")
    parser.add_argument("--tail", type=int, default=80, help="Keep last N rows (default: 80)")
    parser.add_argument(
        "--input-csv",
        type=Path,
        default=None,
        help="Local OHLCV CSV with columns: time/date, open, high, low, close, optional volume",
    )
    parser.add_argument("--label", default="", help="Output label when using --input-csv")
    parser.add_argument("-o", "--out-dir", type=Path, default=Path("out_pine_dump"))
    args = parser.parse_args()

    interval, range_key = normalize_interval_range(args.interval, args.range_key)
    provider = "csv"
    if args.input_csv is not None:
        if not args.input_csv.is_file():
            print(f"error: --input-csv not found: {args.input_csv}", file=sys.stderr)
            return 1
        raw = pd.read_csv(args.input_csv)
        colmap = {str(c).lower().strip(): c for c in raw.columns}
        time_col = colmap.get("time") or colmap.get("date")
        if not time_col:
            print("error: CSV needs a time or date column", file=sys.stderr)
            return 1
        for need in ("open", "high", "low", "close"):
            if need not in colmap:
                print(f"error: CSV missing column: {need}", file=sys.stderr)
                return 1
        candles: list[dict] = []
        for _, row in raw.iterrows():
            t = row[time_col]
            if pd.isna(t):
                continue
            ts = str(t).strip()[:10]
            rec: dict = {
                "time": ts,
                "open": float(row[colmap["open"]]),
                "high": float(row[colmap["high"]]),
                "low": float(row[colmap["low"]]),
                "close": float(row[colmap["close"]]),
            }
            if "volume" in colmap:
                v = row[colmap["volume"]]
                rec["volume"] = float(v) if pd.notna(v) else 0.0
            candles.append(rec)
        symbol = (args.label or "FROM_CSV").upper().strip().replace(" ", "_") or "FROM_CSV"
    else:
        symbol = args.symbol.upper().strip()
        if not symbol:
            print("error: SYMBOL required unless --input-csv", file=sys.stderr)
            return 1
        candles, provider = fetch_ohlcv_with_fallback(
            symbol,
            interval,
            range_key,
            stooq_fallback=ohlcv_stooq_fallback_enabled(),
        )
        if not candles:
            print(f"error: no OHLCV for {symbol} ({interval}/{range_key})", file=sys.stderr)
            return 1

    candles = candles_ohlcv_finite_rows(candles)
    if not candles:
        print("error: no finite OHLCV rows", file=sys.stderr)
        return 1
    ohlcv = candles_to_ohlcv_df(candles)
    if ohlcv.empty:
        print("error: empty OHLCV frame", file=sys.stderr)
        return 1

    params = DecisionCurveParams()
    dc = compute_decision_frame(ohlcv, params)
    parts = compute_p_pine_components(ohlcv)
    p_total = pd.to_numeric(parts["P_total"], errors="coerce")
    j = pd.to_numeric(dc["juece"], errors="coerce")
    j_a = pd.to_numeric(dc["juece_a"], errors="coerce")

    ts_src = ohlcv["_ts"] if "_ts" in ohlcv.columns else pd.Series(ohlcv.index, index=ohlcv.index)
    time_s = pd.to_datetime(ts_src, errors="coerce").dt.strftime("%Y-%m-%d")

    flags = _cross_flags(j, params)
    out = pd.DataFrame(
        {
            "time": time_s,
            "p_total": p_total,
            "juece": j,
            "juece_a": j_a,
        },
        index=ohlcv.index,
    ).join(flags)
    out = out.dropna(subset=["time"]).copy()
    if args.tail > 0:
        out = out.tail(int(args.tail))

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{symbol}_{interval}_{range_key}_alignment_sheet.csv"
    out.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"wrote {out_path} (rows={len(out)}, provider={provider})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

