#!/usr/bin/env python3
"""
用 Yahoo/Stooq OHLCV + TV Juece 样本，反推 P15/P16 较合理的阈值（无需 TV 导出 CSV）。

思路：峰值日本地偏低时，BR/AR/VR 在 Yahoo 上常只有 90~180，达不到文献里的 350/180，
      可用本脚本在现有 OHLCV 上扫阈值，看哪组能缩小 Juece MAE。

Usage:
  .\\.venv\\Scripts\\python.exe scripts\\calibrate_brar_vr_from_juece.py ^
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

from indicators.decision_curve_pine import _sum_roll, _vr_score
from tests.tv_juece_manual_samples import TV_JUECE_BY_SYMBOL, juece_from_p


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


def _score_or(br: float, ar: float, br_hi: float, ar_hi: float, mag: float = 3.0) -> float:
    if br > br_hi or ar > ar_hi:
        return mag
    if br < 45 or ar < 45:
        return -mag
    return 0.0


def _score_add(br: float, ar: float, br_hi: float, ar_hi: float, mag: float = 3.0) -> float:
    s = 0.0
    if br > br_hi:
        s += mag
    elif br < 45:
        s -= mag
    if ar > ar_hi:
        s += mag
    elif ar < 45:
        s -= mag
    return s


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate BRAR/VR thresholds from TV Juece + local OHLCV.")
    parser.add_argument("--ohlcv", type=Path, required=True)
    parser.add_argument("--p-parts", type=Path, required=True)
    parser.add_argument("--symbol", default="AAPL")
    parser.add_argument("--length", type=int, default=26)
    args = parser.parse_args()

    sym = args.symbol.upper()
    tv_map = TV_JUECE_BY_SYMBOL.get(sym)
    if not tv_map:
        print(f"error: no TV samples for {sym}", file=sys.stderr)
        return 1

    ohlc = pd.read_csv(args.ohlcv)
    tcol = "time" if "time" in ohlc.columns else "date"
    ohlc[tcol] = ohlc[tcol].astype(str).str[:10]
    ohlc = ohlc.rename(columns={c: c.lower() for c in ohlc.columns if str(c).lower() in ("open", "high", "low", "close", "volume")})
    parts = pd.read_csv(args.p_parts)
    br, ar = _brar_raw(ohlc, args.length)
    vr = _vr_score(ohlc["close"].astype(float), ohlc["volume"].astype(float).fillna(0.0))
    # recompute VR with custom length by inline (only for scan)
    ch = ohlc["close"].astype(float).diff()
    vol = ohlc["volume"].astype(float).fillna(0.0)
    th = _sum_roll(vol.where(ch > 0, 0.0), args.length)
    tl = _sum_roll(vol.where(ch < 0, 0.0), args.length)
    tq = _sum_roll(vol.where((ch == 0) & ch.notna(), 0.0), args.length)
    vr = 100.0 * (th * 2.0 + tq) / (tl * 2.0 + tq).replace(0, np.nan)

    idx = {str(r[tcol]): i for i, r in ohlc.iterrows()}
    base_rows = []
    for day, tv in tv_map.items():
        if day not in idx:
            continue
        pr = parts[parts["time"] == day]
        if pr.empty:
            continue
        i = idx[day]
        p0 = float(pr.iloc[0]["P_total"])
        p15_0 = float(pr.iloc[0].get("P15_BRAR", 0.0))
        p16_0 = float(pr.iloc[0].get("P16_VR", 0.0))
        base_rows.append(
            {
                "time": day,
                "tv": tv,
                "p0": p0,
                "j0": juece_from_p(p0),
                "p15_0": p15_0,
                "p16_0": p16_0,
                "br": float(br.iloc[i]),
                "ar": float(ar.iloc[i]),
                "vr": float(vr.iloc[i]),
            }
        )
    if not base_rows:
        print("no overlap")
        return 1

    base = pd.DataFrame(base_rows)
    base["dp"] = base["tv"] / 1.36 - 36.0 - base["p0"]

    base["err0"] = (base["j0"] - base["tv"]).abs()
    fail_mask = base["err0"] > 0.55
    peak_mask = base["dp"] > 1.5
    print(f"=== {sym} baseline: n={len(base)} MAE={base['err0'].mean():.3f} ===")
    print(f"fail days (|err|>0.55): n={int(fail_mask.sum())} MAE={base.loc[fail_mask, 'err0'].mean():.3f}")
    print(f"peak-under (dp>1.5):   n={int(peak_mask.sum())} MAE={base.loc[peak_mask, 'err0'].mean():.3f}")
    print("peak-under days (dp>1.5):", base.loc[peak_mask, ["time", "tv", "j0", "dp", "br", "ar", "vr"]].to_string(index=False))
    print()

    def _eval_combo(mode: str, br_hi: float, ar_hi: float, vr_hi: float, mag: float) -> tuple[float, pd.Series]:
        score_fn = _score_or if mode == "or" else _score_add
        errs = []
        for _, r in base.iterrows():
            p15 = score_fn(r["br"], r["ar"], br_hi, ar_hi, mag)
            p16 = mag if r["vr"] > vr_hi else (-mag if r["vr"] < 45 else 0.0)
            p_new = r["p0"] - r["p15_0"] - r["p16_0"] + p15 + p16
            errs.append(abs(juece_from_p(p_new) - r["tv"]))
        return float(np.mean(errs)), pd.Series(errs, index=base.index)

    best_all: tuple[float, str, float, float, float, float, str] | None = None
    best_fail: tuple[float, str, float, float, float, float, str] | None = None
    for mag in (2.0, 3.0):
        for mode in ("or", "add"):
            for br_hi in range(80, 165, 5):
                for ar_hi in range(80, 155, 5):
                    for vr_hi in range(120, 280, 10):
                        mae_all, errs = _eval_combo(mode, br_hi, ar_hi, vr_hi, mag)
                        label = f"BR>{br_hi} AR>{ar_hi} VR>{vr_hi} mag={mag:g} ({mode})"
                        if best_all is None or mae_all < best_all[0]:
                            best_all = (mae_all, mode, br_hi, ar_hi, vr_hi, mag, label)
                        mae_fail = float(errs[fail_mask].mean()) if fail_mask.any() else mae_all
                        if best_fail is None or mae_fail < best_fail[0]:
                            best_fail = (mae_fail, mode, br_hi, ar_hi, vr_hi, mag, label)

    base_mae = float(base["err0"].mean())
    base_fail_mae = float(base.loc[fail_mask, "err0"].mean()) if fail_mask.any() else base_mae

    if best_all:
        print(f"best full-sample MAE={best_all[0]:.3f} (baseline {base_mae:.3f}) with {best_all[6]}")
    if best_fail:
        print(f"best fail-only  MAE={best_fail[0]:.3f} (baseline {base_fail_mae:.3f}) with {best_fail[6]}")
    print()

    if best_all:
        _, errs_best = _eval_combo(best_all[1], best_all[2], best_all[3], best_all[4], best_all[5])
        worst = base.assign(err_best=errs_best).sort_values("err0", ascending=False).head(8)
        print("worst 8 days — baseline err vs best-scan err (full-sample winner):")
        for _, r in worst.iterrows():
            i = int(r.name)
            fired = []
            if r["br"] > best_all[2] or r["ar"] > best_all[3]:
                fired.append("P15")
            if r["vr"] > best_all[4]:
                fired.append("P16")
            tag = "+".join(fired) if fired else "—"
            print(
                f"  {r['time']} dp={r['dp']:+.2f} err {r['err0']:.2f}->{errs_best.iloc[i]:.2f} "
                f"BR={r['br']:.0f} AR={r['ar']:.0f} VR={r['vr']:.0f} [{tag}]"
            )
        print()
        if best_all[0] >= base_mae:
            print("结论: 全样本最优仍 ≥ baseline → 勿整体替换 P15/P16 阈值。")
        n_peak_no_fire = int(
            (
                peak_mask
                & (base["br"] <= best_all[2])
                & (base["ar"] <= best_all[3])
                & (base["vr"] <= best_all[4])
            ).sum()
        )
        if n_peak_no_fire:
            print(f"峰值偏低日中 {n_peak_no_fire}/{int(peak_mask.sum())} 天在「全样本最优」阈值下 P15/P16 仍不触发 → 缺口主要在其它分项。")
    print("(仅替换 P15/P16 的启发式扫描；全量 P 仍以 decision_curve_pine 为准)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
