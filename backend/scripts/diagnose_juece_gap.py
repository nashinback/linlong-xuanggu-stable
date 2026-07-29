#!/usr/bin/env python3
"""
List worst Juece gaps vs TV samples and implied P delta (for component hunting).

Usage:
  .\\.venv\\Scripts\\python.exe scripts\\diagnose_juece_gap.py --p-parts out_pine_dump\\AAPL_1d_1y_p_parts.csv --top 15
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

from indicators.decision_curve_pine import compute_p_pine_components, pine_submetric_names

_SYM_RE = re.compile(r"^([A-Z][A-Z0-9.\-]*)_.*_p_parts\.csv$", re.I)
_PART_COLS = pine_submetric_names()


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnose largest TV Juece gaps.")
    parser.add_argument("--p-parts", type=Path, required=True)
    parser.add_argument("--symbol", default="")
    parser.add_argument("--top", type=int, default=12)
    args = parser.parse_args()

    sym = (args.symbol or (_SYM_RE.match(args.p_parts.name) or [None, None])[1] or "").upper()
    if not sym or sym not in TV_JUECE_BY_SYMBOL:
        print("error: cannot resolve symbol", file=sys.stderr)
        return 1

    df = pd.read_csv(args.p_parts)
    part_cols = [c for c in df.columns if c.startswith("P0") or c.startswith("P2")]
    tv_map = TV_JUECE_BY_SYMBOL[sym]
    rows = []
    for day, tv in tv_map.items():
        r = df[df["time"] == day]
        if r.empty:
            continue
        p = float(r.iloc[0]["P_total"])
        local = juece_from_p(p)
        tv_p = tv / 1.36 - 36.0
        rows.append(
            {
                "time": day,
                "tv": tv,
                "local": round(local, 2),
                "err": round(local - tv, 2),
                "abs_err": abs(local - tv),
                "p_local": p,
                "p_tv_implied": round(tv_p, 2),
                "dp": round(tv_p - p, 2),
            }
        )
    if not rows:
        print("no overlapping dates")
        return 1

    out = pd.DataFrame(rows).sort_values("abs_err", ascending=False).head(max(1, args.top))
    print(f"=== {sym} worst gaps (positive err = local too high) ===")
    print(out[["time", "tv", "local", "err", "dp", "p_local", "p_tv_implied"]].to_string(index=False))
    print()
    over = out[out["err"] > 0.5]
    under = out[out["err"] < -0.5]
    if not over.empty:
        print(f"local TOO HIGH ({len(over)} in top): {', '.join(over['time'].tolist())}")
    if not under.empty:
        print(f"local TOO LOW  ({len(under)} in top): {', '.join(under['time'].tolist())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
