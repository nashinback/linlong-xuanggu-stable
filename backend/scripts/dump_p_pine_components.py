#!/usr/bin/env python3
"""
导出决策曲线 P 的 27 个子项 + P_total，及对齐用 OHLCV，便于与 TradingView 按日期对表。

与 K 线页 / 扫描一致的数据源：Yahoo（yfinance）→ 可选 Stooq 日线回退；OHLCV 经 `candles_ohlcv_finite_rows`
过滤后再算指标（与 `data.ohlcv` / `mid_direction.candles_to_ohlcv_df` 一致）。

用法（在 backend 目录、使用项目 .venv）::

  .\\.venv\\Scripts\\python.exe scripts\\dump_p_pine_components.py AAPL --interval 1d --range 6mo -o .\\out_pine

生成::

  <out>/SYMBOL_interval_range_ohlcv.csv   # 给 TV 或表格对齐用
  <out>/SYMBOL_interval_range_p_parts.csv  # P01…P27 + P_total

**代码写法**：美股常见 **BRK.B** 等带点类股，Yahoo / yfinance 使用 **连字符**（**BRK-B**）。脚本与 **``GET /api/stock/.../data``** 同源，会自动把 ``.`` 转为 ``-`` 再拉 Yahoo；你在命令行里写 **BRK.B** 或 **BRK-B** 均可。

可选从本地 CSV 读 OHLCV（列名含 open,high,low,close；可选 volume、time/date）::

  .\\.venv\\Scripts\\python.exe scripts\\dump_p_pine_components.py --input-csv .\\my.csv --label AAPL_TV -o .\\out_pine
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 以「backend」为包根运行
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description="Dump P pine subcomponents + OHLCV CSV for TV alignment.")
    parser.add_argument("symbol", nargs="?", default="", help="Ticker e.g. AAPL (omit if --input-csv)")
    parser.add_argument("--interval", default="1d", help="yfinance interval, default 1d")
    parser.add_argument("--range", dest="range_key", default="6mo", help="yfinance period, default 6mo")
    parser.add_argument("-o", "--out-dir", type=Path, default=Path("out_pine_dump"), help="Output directory")
    parser.add_argument(
        "--input-csv",
        type=Path,
        default=None,
        help="Local OHLCV CSV instead of Yahoo (columns: time or date, open, high, low, close, optional volume)",
    )
    parser.add_argument(
        "--label",
        default="",
        help="Output filename stem when using --input-csv (default: FROM_CSV). Example: --label AAPL_TV",
    )
    args = parser.parse_args()

    import pandas as pd

    from core.config import ohlcv_stooq_fallback_enabled
    from data.ohlcv import candles_ohlcv_finite_rows, fetch_ohlcv_with_fallback, normalize_interval_range
    from indicators.decision_curve_pine import compute_p_pine_components
    from indicators.mid_direction import candles_to_ohlcv_df

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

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
            if hasattr(t, "strftime"):
                ts = t.strftime("%Y-%m-%d")
            else:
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
        sym = (args.label or "FROM_CSV").upper().strip().replace(" ", "_") or "FROM_CSV"
        interval_n, range_n = normalize_interval_range(args.interval, args.range_key)
        provider = "csv"
    else:
        sym = args.symbol.upper().strip()
        if not sym:
            print("error: SYMBOL required unless --input-csv", file=sys.stderr)
            return 1
        interval_n, range_n = normalize_interval_range(args.interval, args.range_key)
        candles, provider = fetch_ohlcv_with_fallback(
            sym,
            interval_n,
            range_n,
            stooq_fallback=ohlcv_stooq_fallback_enabled(),
        )
        if not candles:
            print(f"error: no OHLCV for {sym} ({interval_n}/{range_n}), provider={provider}", file=sys.stderr)
            return 1

    candles = candles_ohlcv_finite_rows(candles)
    if not candles:
        print("error: no finite OHLCV rows after filter", file=sys.stderr)
        return 1

    ohlcv_df = candles_to_ohlcv_df(candles)
    if ohlcv_df.empty:
        print("error: empty OHLCV frame", file=sys.stderr)
        return 1

    # 对齐用 OHLCV（与 API 字段一致）；部分环境 candles_to_ohlcv_df 无 _ts，回退 index
    if "_ts" in ohlcv_df.columns:
        time_series = ohlcv_df["_ts"]
    else:
        time_series = pd.Series(ohlcv_df.index, index=ohlcv_df.index)
    if pd.api.types.is_datetime64_any_dtype(time_series):
        time_str = pd.to_datetime(time_series).dt.strftime("%Y-%m-%d")
    else:
        time_str = time_series.astype(str).str.slice(0, 10)

    ohlcv_out = pd.DataFrame(
        {
            "time": time_str,
            "open": ohlcv_df["open"],
            "high": ohlcv_df["high"],
            "low": ohlcv_df["low"],
            "close": ohlcv_df["close"],
            "volume": ohlcv_df["volume"].fillna(0.0),
        }
    )
    base = f"{sym}_{interval_n}_{range_n}".replace("/", "-")
    ohlcv_path = out_dir / f"{base}_ohlcv.csv"
    ohlcv_out.to_csv(ohlcv_path, index=False, encoding="utf-8-sig")

    parts = compute_p_pine_components(ohlcv_df)
    parts.insert(0, "time", time_str.values)
    parts_path = out_dir / f"{base}_p_parts.csv"
    parts.to_csv(parts_path, index=False, encoding="utf-8-sig")

    print(f"wrote {ohlcv_path} ({len(ohlcv_out)} rows, provider={provider})")
    print(f"wrote {parts_path} (columns: {list(parts.columns)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
