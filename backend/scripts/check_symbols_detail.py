#!/usr/bin/env python3
"""逐项核对扫描结果：Juece 穿越、P、三指标买、形态参考。"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import pandas as pd

from core.config import get_scan_ohlcv_period, decision_juece_a_span
from indicators.decision_curve import DecisionCurveParams, compute_decision_frame
from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame
from screener.chart_context_tags import (
    STRUCTURE_WINDOW,
    _diff_red_streak,
    _linreg_slope,
)
from screener.engine import _load_scan_ohlcv, scan_symbol_indicators
from screener.juece_cross_events import juece_cross_labels, scan_decision_from_juece_cross


def check(sym: str) -> None:
    print("=" * 60)
    print(f"  {sym}")
    print("=" * 60)
    period = get_scan_ohlcv_period()
    r = scan_symbol_indicators(sym)
    if not r.get("ok"):
        print(f"FAIL: {r.get('error')} provider={r.get('provider')}")
        print()
        return

    scores = r.get("scores") or {}
    cross = r.get("jueceCross") or {}
    bar = str(scores.get("barDate") or "")[:10]
    p = scores.get("p")
    trend = scores.get("trend")
    sat = scores.get("satSignal")
    diff = scores.get("diff")
    mb = scores.get("mb")
    close = scores.get("close")
    curr_juece = scores.get("juece")
    crosses = juece_cross_labels(cross)
    decision = scan_decision_from_juece_cross(cross)
    tri = bool(r.get("triBuyHit"))
    tags = r.get("chartTagsZh") or []
    desc = bool(r.get("descendingStructure"))
    asc = bool(r.get("ascendingStructure"))
    bounce = bool(r.get("bounceUnconfirmed"))
    bounce_ok = bool(r.get("bounceConfirmed"))
    pullback = bool(r.get("pullbackUnconfirmed"))
    exhaust = bool(r.get("ascendingExhaustion"))

    candles, provider = _load_scan_ohlcv(sym, "1d", period, purpose="scan")
    df = candles_to_ohlcv_df(candles)
    mid = compute_mid_direction_frame(df)
    dec = compute_decision_frame(df, DecisionCurveParams(juece_a_span=decision_juece_a_span()))
    prev_juece = float(dec["juece"].iloc[-2]) if len(dec) >= 2 else None

    tail = df.tail(STRUCTURE_WINDOW)
    h_slope = _linreg_slope(pd.to_numeric(tail["high"], errors="coerce").to_numpy())
    l_slope = _linreg_slope(pd.to_numeric(tail["low"], errors="coerce").to_numpy())
    streak = _diff_red_streak(mid["diff"])
    mb_lt0 = mb is not None and float(mb) < 0.0

    print(f"数据: provider={provider}  末根日期={bar}  收盘={close:.2f}")
    print(f"Juece: 前一根={prev_juece:.2f}  末根={curr_juece:.2f}  P={p}")
    print(f"中期: trend={trend}  DIFF={diff:.4f}  MB={mb:.4f}")
    sat_v = scores.get("sat")
    print(f"饱和度: satSignal={sat}  sat={sat_v}")
    print(f"穿越: {cross}  标签={crosses or ['—']}  decision={decision}")
    print()
    print("三指标买逐项:")
    print(f"  1) trend==up          -> {trend == 'up'}  ({trend})")
    print(f"  2) satSignal==hot     -> {sat == 'hot'}  ({sat})")
    print(f"  3) 上穿B(36)或A(44)   -> B={cross.get('B')} A={cross.get('A')}")
    if cross.get("B"):
        print(f"     B穿越: {prev_juece:.2f} <= 36 且 {curr_juece:.2f} > 36")
    if cross.get("A"):
        print(f"     A穿越: {prev_juece:.2f} <= 44 且 {curr_juece:.2f} > 44")
    print(f"  => triBuyHit = {tri}")
    print()
    print("形态参考:")
    print(f"  下降结构: {desc}  (20日高斜率={h_slope:.6f}, 低斜率={l_slope:.6f}, 均需<0)")
    print(f"  上升结构: {asc}  (20日高斜率={h_slope:.6f}, 低斜率={l_slope:.6f}, 均需>0)")
    print(f"  反弹未确认: {bounce}  (MB<0={mb_lt0}, DIFF连红={streak}根, <=3触发)")
    print(f"  反弹确认: {bounce_ok}")
    print(f"  回调未确认: {pullback}")
    print(f"  上升乏力: {exhaust}")
    print(f"  chartTagsZh={tags or ['—']}")
    print()


def main() -> int:
    syms = [s.upper().strip() for s in sys.argv[1:]] or ["BEAM", "THG"]
    print(f"scan_period={get_scan_ohlcv_period()}\n")
    for s in syms:
        check(s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
