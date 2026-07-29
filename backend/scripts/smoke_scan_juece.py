#!/usr/bin/env python3
"""
冒烟：用与扫描页相同的 `scan_symbol_indicators` 拉末根 Juece / 穿越 / 三指标买。

在 backend 目录、项目 .venv 下运行::

  .\\.venv\\Scripts\\python.exe scripts\\smoke_scan_juece.py
  .\\.venv\\Scripts\\python.exe scripts\\smoke_scan_juece.py AAPL JPM MSFT
  .\\.venv\\Scripts\\python.exe scripts\\smoke_scan_juece.py --compare-tv AAPL JPM

需要 Yahoo（或 Stooq 回退）与 `backend/.env` 代理可用，与线上一致。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

DEFAULT_SYMBOLS = ("AAPL", "JPM", "MSFT", "AMD", "TSLA")


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test scan path: Juece + crosses on last bar.")
    parser.add_argument(
        "symbols",
        nargs="*",
        default=list(DEFAULT_SYMBOLS),
        help=f"tickers (default: {' '.join(DEFAULT_SYMBOLS)})",
    )
    parser.add_argument(
        "--compare-tv",
        action="store_true",
        help="if bar date has a TV manual Juece sample, print |local-tv|",
    )
    parser.add_argument("--tolerance", type=float, default=0.55, help="TV compare warn threshold")
    args = parser.parse_args()

    from core.config import get_scan_ohlcv_period
    from indicators.decision_curve import decision_curve_meta
    from screener.engine import scan_symbol_indicators
    from screener.juece_cross_events import juece_cross_labels, scan_decision_from_juece_cross
    from tests.tv_juece_manual_samples import TV_JUECE_BY_SYMBOL

    syms = [s.upper().strip() for s in args.symbols if s.strip()]
    if not syms:
        print("error: no symbols", file=sys.stderr)
        return 1

    meta = decision_curve_meta()
    period = get_scan_ohlcv_period()
    print(f"algorithm={meta.get('algorithm')}  scan_period={period}")
    print()

    ok_count = 0
    tv_hits = 0
    tv_warn = 0

    for sym in syms:
        r = scan_symbol_indicators(sym)
        if not r.get("ok"):
            print(f"FAIL {sym}: {r.get('error', '?')} provider={r.get('provider', '—')}")
            continue
        ok_count += 1
        scores = r.get("scores") or {}
        bar = str(scores.get("barDate") or "")[:10]
        juece = scores.get("juece")
        p = scores.get("p")
        trend = scores.get("trend")
        sat = scores.get("satSignal")
        crosses = r.get("jueceCrossLabels") or juece_cross_labels(r.get("jueceCross") or {})
        decision = r.get("jueceScanDecision") or scan_decision_from_juece_cross(r.get("jueceCross") or {})
        tri_buy = bool(r.get("triBuyHit"))
        tri_sell = bool(r.get("triSellHit"))
        would_emit = bool(r.get("hit"))
        j_str = f"{float(juece):.2f}" if juece is not None else "—"
        p_str = str(p) if p is not None else "—"

        tv_note = ""
        if args.compare_tv:
            tv_map = TV_JUECE_BY_SYMBOL.get(sym, {})
            if bar in tv_map and juece is not None:
                tv = float(tv_map[bar])
                err = abs(float(juece) - tv)
                tv_hits += 1
                flag = "ok" if err <= args.tolerance else "WARN"
                if err > args.tolerance:
                    tv_warn += 1
                tv_note = f"  TV@{bar}={tv:.2f} err={err:.2f} [{flag}]"
            elif bar in tv_map:
                tv_note = f"  TV@{bar}={tv_map[bar]:.2f} (local juece missing)"

        print(
            f"OK  {sym}  bar={bar}  J={j_str}  P={p_str}  "
            f"trend={trend} sat={sat}  "
            f"cross=[{','.join(crosses) or '—'}]  decision={decision}  "
            f"triBuy={tri_buy} triSell={tri_sell} hit={would_emit}  "
            f"provider={r.get('provider')} {int(r.get('duration_ms', 0))}ms"
            f"{tv_note}"
        )

    print()
    print(f"summary: {ok_count}/{len(syms)} symbols loaded")
    if args.compare_tv:
        print(f"TV compare on last bar: {tv_hits} matched dates, {tv_warn} over tolerance {args.tolerance}")

    if ok_count == 0:
        print("hint: check backend/.env HTTPS_PROXY / YFINANCE_PROXY; or run scan-page warmup first.", file=sys.stderr)
        return 1
    if tv_warn:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
