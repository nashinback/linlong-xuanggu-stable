#!/usr/bin/env python3
"""
Show P subcomponents on worst Juece gap days (component hunting).

Usage:
  .\\.venv\\Scripts\\python.exe scripts\\diagnose_component_gaps.py --p-parts out_pine_dump\\AAPL_1d_1y_p_parts.csv --top 12
  .\\.venv\\Scripts\\python.exe scripts\\diagnose_component_gaps.py --p-parts out_pine_dump\\AAPL_1d_1y_p_parts.csv --ohlcv out_pine_dump\\AAPL_1d_1y_ohlcv.csv
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from indicators.decision_curve_pine import _ema, _highest, _lowest, _sum_roll
from tests.tv_juece_manual_samples import TV_JUECE_BY_SYMBOL, juece_from_p

_SYM_RE = re.compile(r"^([A-Z][A-Z0-9.\-]*)_.*_p_parts\.csv$", re.I)
_FOCUS = ("P14_BB", "P15_BRAR", "P16_VR", "P07_DMI_ADX", "P22_MASS", "P24_VHF", "P_total")
_CANDIDATES = (3.0, 2.0, -2.0, -3.0)


def _brar_raw(ohlc: pd.DataFrame, length: int) -> tuple[pd.Series, pd.Series]:
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    o = ohlc["open"].astype(float)
    c = ohlc["close"].astype(float)
    sum_h = _sum_roll(h, length)
    sum_c = _sum_roll(c, length)
    sum_l = _sum_roll(low, length)
    sum_o = _sum_roll(o, length)
    br = (sum_h - sum_c) / (sum_c - sum_l).replace(0, np.nan) * 100.0
    ar = (sum_h - sum_o) / (sum_o - sum_l).replace(0, np.nan) * 100.0
    return br, ar


def _vr_raw(close: pd.Series, vol: pd.Series, length: int) -> pd.Series:
    ch = close.diff()
    v = vol.fillna(0.0)
    th = _sum_roll(v.where(ch > 0, 0.0), length)
    tl = _sum_roll(v.where(ch < 0, 0.0), length)
    tq = _sum_roll(v.where((ch == 0) & ch.notna(), 0.0), length)
    den = (tl * 2.0 + tq).replace(0, np.nan)
    return 100.0 * (th * 2.0 + tq) / den


def _mass_raw(ohlc: pd.DataFrame, sum_len: int = 25) -> pd.Series:
    hl = ohlc["high"].astype(float) - ohlc["low"].astype(float)
    e9 = _ema(hl, 9)
    return _sum_roll(e9 / _ema(e9, 9), sum_len)


def _vhf_raw(ohlc: pd.DataFrame) -> pd.Series:
    c = ohlc["close"].astype(float)
    h = ohlc["high"].astype(float)
    low = ohlc["low"].astype(float)
    num = (_highest(h, 28) - _lowest(low, 28)).abs()
    den = c.diff().abs().rolling(28, min_periods=28).sum().replace(0, np.nan)
    return num / den


def _fit_dp_hint(dp: float) -> str:
    best: list[str] = []
    for a in _CANDIDATES:
        for b in _CANDIDATES:
            if abs(a + b - dp) < 0.51:
                best.append(f"{a:+.0f}+{b:+.0f}")
    for a in _CANDIDATES:
        if abs(a - dp) < 0.51:
            best.append(f"{a:+.0f}")
    return ",".join(best[:4]) if best else "?"


def main() -> int:
    parser = argparse.ArgumentParser(description="P components on worst TV Juece gaps.")
    parser.add_argument("--p-parts", type=Path, required=True)
    parser.add_argument("--ohlcv", type=Path, default=None, help="optional paired OHLCV CSV for BR/AR/VR raw")
    parser.add_argument("--symbol", default="")
    parser.add_argument("--top", type=int, default=12)
    args = parser.parse_args()

    sym = (args.symbol or (_SYM_RE.match(args.p_parts.name) or [None, None])[1] or "").upper()
    if not sym or sym not in TV_JUECE_BY_SYMBOL:
        print("error: cannot resolve symbol", file=sys.stderr)
        return 1

    df = pd.read_csv(args.p_parts)
    part_cols = [c for c in df.columns if c.startswith("P0") or c.startswith("P2")]
    focus = [c for c in _FOCUS if c in df.columns]
    tv_map = TV_JUECE_BY_SYMBOL[sym]

    ohlc_idx: dict[str, int] = {}
    br26 = ar26 = br14 = ar14 = vr26 = vr14 = mass25 = vhf_v = None
    if args.ohlcv and args.ohlcv.is_file():
        ohlc = pd.read_csv(args.ohlcv)
        tcol = "time" if "time" in ohlc.columns else "date"
        ohlc[tcol] = ohlc[tcol].astype(str).str[:10]
        ohlc_idx = {str(r[tcol]): i for i, r in ohlc.iterrows()}
        sub_ohlc = ohlc.rename(
            columns={
                c: c.lower()
                for c in ohlc.columns
                if str(c).lower() in ("open", "high", "low", "close", "volume")
            }
        )
        c = sub_ohlc["close"].astype(float)
        v = sub_ohlc["volume"].astype(float) if "volume" in sub_ohlc.columns else pd.Series(0.0, index=sub_ohlc.index)
        br26, ar26 = _brar_raw(sub_ohlc, 26)
        br14, ar14 = _brar_raw(sub_ohlc, 14)
        vr26 = _vr_raw(c, v, 26)
        vr14 = _vr_raw(c, v, 14)
        mass25 = _mass_raw(sub_ohlc, 25)
        vhf_v = _vhf_raw(sub_ohlc)

    rows = []
    for day, tv in tv_map.items():
        r = df[df["time"] == day]
        if r.empty:
            continue
        p = float(r.iloc[0]["P_total"])
        local = juece_from_p(p)
        tv_p = tv / 1.36 - 36.0
        dp = round(tv_p - p, 2)
        nz = {c: float(r.iloc[0][c]) for c in part_cols if c != "P_total" and float(r.iloc[0][c]) != 0.0}
        row = {
            "time": day,
            "tv": tv,
            "local": round(local, 2),
            "err": round(local - tv, 2),
            "abs_err": abs(local - tv),
            "dp": dp,
            "p_local": p,
            "p_tv": round(tv_p, 2),
            "nz_parts": ",".join(f"{k}={v:+.0f}" for k, v in sorted(nz.items())),
            "dp_hint": _fit_dp_hint(dp),
            **{c: float(r.iloc[0][c]) for c in focus if c != "P_total"},
        }
        if day in ohlc_idx and br26 is not None:
            i = ohlc_idx[day]
            row["BR26"] = round(float(br26.iloc[i]), 1)
            row["AR26"] = round(float(ar26.iloc[i]), 1)
            row["BR14"] = round(float(br14.iloc[i]), 1)
            row["AR14"] = round(float(ar14.iloc[i]), 1)
            row["VR26"] = round(float(vr26.iloc[i]), 1)
            row["VR14"] = round(float(vr14.iloc[i]), 1)
            row["MI25"] = round(float(mass25.iloc[i]), 2)
            row["VHFv"] = round(float(vhf_v.iloc[i]), 3)
        rows.append(row)
    if not rows:
        print("no overlapping dates")
        return 1

    out = pd.DataFrame(rows).sort_values("abs_err", ascending=False).head(max(1, args.top))
    base_cols = ["time", "tv", "local", "err", "dp", "p_local", "p_tv", "dp_hint", "nz_parts"]
    extra = [c for c in focus if c in out.columns and c != "P_total"]
    raw_cols = [c for c in ("BR26", "AR26", "BR14", "AR14", "VR26", "VR14", "MI25", "VHFv") if c in out.columns]
    print(f"=== {sym} worst gaps + components ===")
    print(out[base_cols + extra + raw_cols].to_string(index=False))
    print()
    print("what-if (replace P22/P24 only on shown days, for dp hunting):")
    for _, r in out.iterrows():
        p22 = float(r.get("P22_MASS", 0.0))
        p24 = float(r.get("P24_VHF", 0.0))
        best_hint: tuple[float, str] | None = None
        for p22_new in (p22, 0.0, 2.0, -2.0):
            for p24_new in (p24, 0.0, 2.0):
                if p22_new == p22 and p24_new == p24:
                    continue
                p_new = r["p_local"] - p22 - p24 + p22_new + p24_new
                err = abs(juece_from_p(p_new) - r["tv"])
                if err < r["abs_err"] - 0.4:
                    label = f"P22{p22:+.0f}->{p22_new:+.0f} P24{p24:+.0f}->{p24_new:+.0f} err->{err:.2f}"
                    if best_hint is None or err < best_hint[0]:
                        best_hint = (err, label)
        if best_hint:
            print(
                f"  {r['time']} dp={r['dp']:+.2f} MI25={r.get('MI25', '?')} VHFv={r.get('VHFv', '?')}: "
                f"{best_hint[1]}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
