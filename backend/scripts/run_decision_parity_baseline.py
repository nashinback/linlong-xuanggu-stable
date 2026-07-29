#!/usr/bin/env python3
"""
Run decision-curve Pine baseline and generate a gap report.

This script does not require TradingView CSV. It builds a stable local baseline
for selected symbols, and optionally compares with TV CSVs if provided.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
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


@dataclass
class SymbolReport:
    symbol: str
    provider: str
    rows: int
    p_min: float | None
    p_max: float | None
    p_mean: float | None
    b_count: int
    a_count: int
    s_count: int
    c_count: int
    tv_rows: int
    tv_overlap_rows: int
    tv_p_mae: float | None
    tv_juece_mae: float | None
    error: str | None = None


def _cross_counts(df: pd.DataFrame, params: DecisionCurveParams) -> tuple[int, int, int, int]:
    j = pd.to_numeric(df["juece"], errors="coerce")
    prev = j.shift(1)
    b = ((prev <= params.line_b) & (j > params.line_b)).fillna(False).sum()
    a = ((prev <= params.line_a) & (j > params.line_a)).fillna(False).sum()
    s = ((prev >= params.line_s) & (j < params.line_s)).fillna(False).sum()
    c = ((prev >= params.line_c) & (j < params.line_c)).fillna(False).sum()
    return int(b), int(a), int(s), int(c)


def _load_symbol(sym: str, interval: str, range_key: str) -> tuple[pd.DataFrame, str]:
    candles, provider = fetch_ohlcv_with_fallback(
        sym, interval, range_key, stooq_fallback=ohlcv_stooq_fallback_enabled()
    )
    if not candles:
        raise RuntimeError("no OHLCV")
    candles = candles_ohlcv_finite_rows(candles)
    if not candles:
        raise RuntimeError("no finite OHLCV rows")
    ohlcv_df = candles_to_ohlcv_df(candles)
    if ohlcv_df.empty:
        raise RuntimeError("empty frame")
    return ohlcv_df, provider


def _load_tv_csv(tv_dir: Path, symbol: str) -> pd.DataFrame | None:
    if not tv_dir.exists():
        return None
    candidates = sorted(tv_dir.glob(f"{symbol.upper()}*_tv.csv"))
    if not candidates:
        candidates = sorted(tv_dir.glob(f"{symbol.upper()}*.csv"))
    if not candidates:
        return None
    raw = pd.read_csv(candidates[0])
    cols = {str(c).lower().strip(): c for c in raw.columns}
    t_col = cols.get("time") or cols.get("date")
    p_col = cols.get("p_total") or cols.get("p")
    j_col = cols.get("juece")
    if not t_col or not p_col or not j_col:
        return None
    out = pd.DataFrame(
        {
            "time": pd.to_datetime(raw[t_col], errors="coerce").dt.strftime("%Y-%m-%d"),
            "p_tv": pd.to_numeric(raw[p_col], errors="coerce"),
            "j_tv": pd.to_numeric(raw[j_col], errors="coerce"),
        }
    ).dropna(subset=["time"])
    return out


def _run_one(symbol: str, interval: str, range_key: str, tv_dir: Path | None) -> SymbolReport:
    params = DecisionCurveParams()
    try:
        ohlcv_df, provider = _load_symbol(symbol, interval, range_key)
        dc = compute_decision_frame(ohlcv_df, params)
        parts = compute_p_pine_components(ohlcv_df)
        p = pd.to_numeric(parts["P_total"], errors="coerce")
        b, a, s, c = _cross_counts(dc, params)

        ts_src = ohlcv_df["_ts"] if "_ts" in ohlcv_df.columns else pd.Series(ohlcv_df.index, index=ohlcv_df.index)
        time_s = pd.to_datetime(ts_src, errors="coerce").dt.strftime("%Y-%m-%d")
        local = pd.DataFrame(
            {
                "time": time_s,
                "p_local": p,
                "j_local": pd.to_numeric(dc["juece"], errors="coerce"),
            }
        ).dropna(subset=["time"])

        tv_rows = 0
        tv_overlap = 0
        tv_p_mae = None
        tv_j_mae = None
        if tv_dir is not None:
            tv = _load_tv_csv(tv_dir, symbol)
            if tv is not None and not tv.empty:
                tv_rows = int(len(tv))
                merged = local.merge(tv, on="time", how="inner")
                tv_overlap = int(len(merged))
                if tv_overlap:
                    tv_p_mae = float((merged["p_local"] - merged["p_tv"]).abs().mean())
                    tv_j_mae = float((merged["j_local"] - merged["j_tv"]).abs().mean())

        return SymbolReport(
            symbol=symbol,
            provider=provider,
            rows=int(len(local)),
            p_min=float(p.min()) if not p.empty else None,
            p_max=float(p.max()) if not p.empty else None,
            p_mean=float(p.mean()) if not p.empty else None,
            b_count=b,
            a_count=a,
            s_count=s,
            c_count=c,
            tv_rows=tv_rows,
            tv_overlap_rows=tv_overlap,
            tv_p_mae=tv_p_mae,
            tv_juece_mae=tv_j_mae,
        )
    except Exception as e:  # noqa: BLE001
        return SymbolReport(
            symbol=symbol,
            provider="",
            rows=0,
            p_min=None,
            p_max=None,
            p_mean=None,
            b_count=0,
            a_count=0,
            s_count=0,
            c_count=0,
            tv_rows=0,
            tv_overlap_rows=0,
            tv_p_mae=None,
            tv_juece_mae=None,
            error=str(e),
        )


def _load_symbols(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"symbols file not found: {path}")
    out: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        s = raw.strip().lstrip("\ufeff")
        if not s or s.startswith("#"):
            continue
        out.append(s.upper())
    if not out:
        raise ValueError("no symbols in baseline file")
    return out


def _write_markdown(out_md: Path, reports: list[SymbolReport], interval: str, range_key: str) -> None:
    ok = [r for r in reports if not r.error]
    err = [r for r in reports if r.error]
    tv_ready = [r for r in ok if r.tv_overlap_rows > 0]
    lines = [
        "# 决策曲线 Pine 对表基线报告",
        "",
        f"- 周期: `{interval}`",
        f"- 区间: `{range_key}`",
        f"- 成功: **{len(ok)}** / {len(reports)}",
        f"- 失败: **{len(err)}**",
        f"- TV 可比较样本: **{len(tv_ready)}**",
        "",
        "## 样本结果",
        "",
        "| Symbol | Rows | P[min,max,mean] | B/A/S/C | TV overlap | TV P MAE | TV Juece MAE | Error |",
        "|---|---:|---|---|---:|---:|---:|---|",
    ]
    for r in reports:
        p_txt = "—" if r.p_min is None else f"{r.p_min:.1f}, {r.p_max:.1f}, {r.p_mean:.2f}"
        cross_txt = f"{r.b_count}/{r.a_count}/{r.s_count}/{r.c_count}"
        lines.append(
            f"| {r.symbol} | {r.rows} | {p_txt} | {cross_txt} | {r.tv_overlap_rows} | "
            f"{'—' if r.tv_p_mae is None else f'{r.tv_p_mae:.4f}'} | "
            f"{'—' if r.tv_juece_mae is None else f'{r.tv_juece_mae:.4f}'} | "
            f"{r.error or ''} |"
        )
    if err:
        lines += ["", "## 失败样本", ""]
        for r in err:
            lines.append(f"- `{r.symbol}`: {r.error}")
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run local baseline for decision-curve Pine parity.")
    parser.add_argument(
        "--symbols-file",
        type=Path,
        default=Path(__file__).resolve().parent / "pine_baseline_symbols.txt",
        help="one symbol per line",
    )
    parser.add_argument("--interval", default="1d")
    parser.add_argument("--range", dest="range_key", default="1y")
    parser.add_argument(
        "--tv-csv-dir",
        type=Path,
        default=None,
        help="optional folder of TradingView CSV exports (if present, compute MAE)",
    )
    parser.add_argument(
        "-o",
        "--out-dir",
        type=Path,
        default=Path("out_pine_baseline"),
        help="output directory",
    )
    args = parser.parse_args()

    interval, range_key = normalize_interval_range(args.interval, args.range_key)
    symbols = _load_symbols(args.symbols_file)
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    reports = [_run_one(sym, interval, range_key, args.tv_csv_dir) for sym in symbols]
    json_path = out_dir / f"baseline_{interval}_{range_key}.json"
    md_path = out_dir / f"baseline_{interval}_{range_key}.md"
    json_path.write_text(
        json.dumps(
            {
                "interval": interval,
                "range": range_key,
                "count": len(reports),
                "reports": [asdict(r) for r in reports],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    _write_markdown(md_path, reports, interval, range_key)

    ok = sum(1 for r in reports if not r.error)
    print(f"done: {ok}/{len(reports)} symbols")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

