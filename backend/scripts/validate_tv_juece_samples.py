#!/usr/bin/env python3
"""
Compare local Juece (from p_parts CSV) against user-provided TradingView Juece samples.

Usage:
  .\\.venv\\Scripts\\python.exe scripts\\validate_tv_juece_samples.py --p-parts out_pine_dump\\AAPL_1d_1y_p_parts.csv
  .\\.venv\\Scripts\\python.exe scripts\\validate_tv_juece_samples.py --fixture-dir out_pine_dump
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tests.tv_juece_manual_samples import TV_JUECE_BY_SYMBOL, juece_from_p

_SYM_RE = re.compile(r"^([A-Z][A-Z0-9.\-]*)_.*_p_parts\.csv$", re.I)


def _symbol_from_path(path: Path) -> str | None:
    m = _SYM_RE.match(path.name)
    return m.group(1).upper() if m else None


def _validate_one(path: Path, symbol: str, tolerance: float) -> tuple[pd.DataFrame, bool]:
    tv_map = TV_JUECE_BY_SYMBOL.get(symbol)
    if not tv_map:
        print(f"warn: no TV samples for {symbol}, skip", file=sys.stderr)
        return pd.DataFrame(), True

    df = pd.read_csv(path)
    rows = []
    for day, tv in sorted(tv_map.items()):
        row = df[df["time"] == day]
        if row.empty:
            rows.append(
                {
                    "symbol": symbol,
                    "time": day,
                    "tv": tv,
                    "local": None,
                    "err": None,
                    "status": "missing",
                }
            )
            continue
        local = juece_from_p(float(row.iloc[0]["P_total"]))
        err = abs(local - tv)
        rows.append(
            {
                "symbol": symbol,
                "time": day,
                "tv": tv,
                "local": round(local, 2),
                "err": round(err, 2),
                "status": "ok" if err <= tolerance else "fail",
            }
        )
    out = pd.DataFrame(rows)
    matched = out[out["status"].isin(("ok", "fail"))]
    ok = bool((matched["status"] == "ok").all()) if not matched.empty else True
    return out, ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate local Juece vs TV manual samples.")
    parser.add_argument("--p-parts", type=Path, default=None, help="single p_parts CSV")
    parser.add_argument("--fixture-dir", type=Path, default=None, help="folder of SYMBOL_*_p_parts.csv")
    parser.add_argument("--symbol", default="", help="override symbol for --p-parts")
    parser.add_argument("--tolerance", type=float, default=0.55, help="max per-day abs error")
    args = parser.parse_args()

    paths: list[tuple[str, Path]] = []
    if args.p_parts:
        sym = (args.symbol or _symbol_from_path(args.p_parts) or "").upper()
        if not sym:
            print("error: cannot infer symbol; pass --symbol", file=sys.stderr)
            return 1
        paths.append((sym, args.p_parts))
    elif args.fixture_dir:
        for p in sorted(args.fixture_dir.glob("*_p_parts.csv")):
            sym = _symbol_from_path(p)
            if sym:
                paths.append((sym, p))
    else:
        print("error: pass --p-parts or --fixture-dir", file=sys.stderr)
        return 1

    all_ok = True
    for sym, path in paths:
        if not path.is_file():
            print(f"error: not found: {path}", file=sys.stderr)
            return 1
        out, ok = _validate_one(path, sym, args.tolerance)
        if out.empty:
            continue
        print(f"\n=== {sym} ({path.name}) ===")
        show = out.copy()
        show["ok"] = show["status"] == "ok"
        print(show.to_string(index=False))
        matched = out[out["status"].isin(("ok", "fail"))]
        missing = int((out["status"] == "missing").sum())
        if not matched.empty:
            mae = matched["err"].astype(float).mean()
            mx = matched["err"].astype(float).max()
            fail = int((matched["status"] == "fail").sum())
            print(
                f"matched={len(matched)} missing={missing} "
                f"MAE={mae:.3f} max={mx:.3f} fail_days={fail}/{len(matched)}"
            )
        else:
            print(f"matched=0 missing={missing} (try --range 2y when dumping p_parts)")
        if missing:
            miss_days = out.loc[out["status"] == "missing", "time"].tolist()
            print(f"missing sample dates: {', '.join(miss_days[:8])}{'...' if len(miss_days) > 8 else ''}")
        all_ok = all_ok and ok

    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
