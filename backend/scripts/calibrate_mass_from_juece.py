#!/usr/bin/env python3
"""
用 OHLCV + TV Juece 样本，扫描 P22 MASS 阈值/语义（仅替换 P22，其它 P 不变）。

Usage:
  .\\.venv\\Scripts\\python.exe scripts\\calibrate_mass_from_juece.py ^
    --ohlcv out_pine_dump\\AAPL_1d_1y_ohlcv.csv ^
    --p-parts out_pine_dump\\AAPL_1d_1y_p_parts.csv ^
    --symbol AAPL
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
from tests.tv_juece_manual_samples import TV_JUECE_BY_SYMBOL, juece_from_p


def _mass_index(ohlc: pd.DataFrame, sum_len: int) -> pd.Series:
    hl = ohlc["high"].astype(float) - ohlc["low"].astype(float)
    e9 = _ema(hl, 9)
    return _sum_roll(e9 / _ema(e9, 9), sum_len)


def _p22_level(mi: pd.Series, thr: float, mag: float = 2.0) -> pd.Series:
    return pd.Series(np.where(mi > thr, mag, np.where(mi < thr, -mag, 0.0)), index=mi.index)


def _p22_cross(mi: pd.Series, thr: float, mag: float = 2.0) -> pd.Series:
    cross_up = (mi > thr) & (mi.shift(1) <= thr)
    cross_dn = (mi < thr) & (mi.shift(1) >= thr)
    return pd.Series(np.where(cross_up, mag, np.where(cross_dn, -mag, 0.0)), index=mi.index)


def _p22_pos_neg_cross(mi: pd.Series, thr: float, mag: float = 2.0) -> pd.Series:
    """高位持续 +mag；仅下穿阈值当根 -mag；低位横盘 0。"""
    cross_dn = (mi < thr) & (mi.shift(1) >= thr)
    return pd.Series(np.where(mi > thr, mag, np.where(cross_dn, -mag, 0.0)), index=mi.index)


def _p22_pos_only(mi: pd.Series, thr: float, mag: float = 2.0) -> pd.Series:
    return pd.Series(np.where(mi > thr, mag, 0.0), index=mi.index)


_MODES = {
    "level": _p22_level,
    "cross": _p22_cross,
    "pos_neg_cross": _p22_pos_neg_cross,
    "pos_only": _p22_pos_only,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate P22 MASS from TV Juece + OHLCV.")
    parser.add_argument("--ohlcv", type=Path, required=True)
    parser.add_argument("--p-parts", type=Path, required=True)
    parser.add_argument("--symbol", default="AAPL")
    args = parser.parse_args()

    sym = args.symbol.upper()
    tv_map = TV_JUECE_BY_SYMBOL.get(sym)
    if not tv_map:
        print(f"error: no TV samples for {sym}", file=sys.stderr)
        return 1

    ohlc = pd.read_csv(args.ohlcv)
    tcol = "time" if "time" in ohlc.columns else "date"
    ohlc[tcol] = ohlc[tcol].astype(str).str[:10]
    ohlc = ohlc.rename(
        columns={c: c.lower() for c in ohlc.columns if str(c).lower() in ("open", "high", "low", "close", "volume")}
    )
    parts = pd.read_csv(args.p_parts)
    idx = {str(r[tcol]): i for i, r in ohlc.iterrows()}

    base_rows = []
    for day, tv in tv_map.items():
        if day not in idx:
            continue
        pr = parts[parts["time"] == day]
        if pr.empty:
            continue
        p0 = float(pr.iloc[0]["P_total"])
        p22_0 = float(pr.iloc[0].get("P22_MASS", 0.0))
        base_rows.append(
            {
                "time": day,
                "tv": tv,
                "p0": p0,
                "j0": juece_from_p(p0),
                "p22_0": p22_0,
                "i": idx[day],
            }
        )
    if not base_rows:
        print("no overlap")
        return 1

    base = pd.DataFrame(base_rows)
    base["err0"] = (base["j0"] - base["tv"]).abs()
    base["dp"] = base["tv"] / 1.36 - 36.0 - base["p0"]
    peak = base["dp"] > 1.5
    base_mae = float(base["err0"].mean())
    print(f"=== {sym} baseline: n={len(base)} MAE={base_mae:.3f} fail={int((base['err0']>0.55).sum())} ===")
    print("worst peak-under (dp>1.5), current P22:")
    show = base.loc[peak].sort_values("dp", ascending=False).head(8)
    for _, r in show.iterrows():
        print(f"  {r['time']} dp={r['dp']:+.2f} p22={r['p22_0']:+.0f} err={r['err0']:.2f}")
    print()

    best: tuple[float, str, int, float] | None = None
    for sum_len in range(20, 27):
        mi = _mass_index(ohlc, sum_len)
        for mode, fn in _MODES.items():
            for thr in np.arange(22.0, 28.5, 0.5):
                p22_s = fn(mi, thr)
                errs = []
                for _, r in base.iterrows():
                    p22 = float(p22_s.iloc[r["i"]])
                    p_new = r["p0"] - r["p22_0"] + p22
                    errs.append(abs(juece_from_p(p_new) - r["tv"]))
                mae = float(np.mean(errs))
                if best is None or mae < best[0]:
                    best = (mae, mode, sum_len, float(thr))

    if best:
        mae, mode, sum_len, thr = best
        p22_s = _MODES[mode](_mass_index(ohlc, sum_len), thr)
        errs = []
        for _, r in base.iterrows():
            p22 = float(p22_s.iloc[r["i"]])
            p_new = r["p0"] - r["p22_0"] + p22
            errs.append(abs(juece_from_p(p_new) - r["tv"]))
        base["err1"] = errs
        peak_mae = float(base.loc[peak, "err1"].mean()) if peak.any() else mae
        print(f"best full-sample MAE={mae:.3f} (baseline {base_mae:.3f})")
        print(f"  mode={mode} sum_len={sum_len} thr={thr}")
        print(f"  peak-under MAE={peak_mae:.3f}")
        if mae >= base_mae:
            print("结论: 仅调 P22 无法优于 baseline → 需结合其它分项或公式语义再查。")
        else:
            print("结论: 可将 _mass_score 按上述参数更新后重跑 validate。")
        print()
        print("04-17 / 04-20 with best P22:")
        for day in ("2026-04-17", "2026-04-20"):
            row = base[base["time"] == day]
            if row.empty:
                continue
            r = row.iloc[0]
            p22 = float(p22_s.iloc[r["i"]])
            p_new = r["p0"] - r["p22_0"] + p22
            print(f"  {day} p22 {r['p22_0']:+.0f}->{p22:+.0f} err {r['err0']:.2f}->{abs(juece_from_p(p_new)-r['tv']):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
