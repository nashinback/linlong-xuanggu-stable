"""Scan live OHLCV for mid_red_detach_upper_hit (1d, last bar + recent)."""

from __future__ import annotations

import sys
import time

from data.ohlcv import fetch_ohlcv_with_fallback
from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame
from indicators.mid_red_detach_upper import mid_red_detach_upper_hit
from screener.universe_fetch import fetch_sp500_symbols


def last_hit(mid, lookback: int = 30) -> tuple[str, bool, float, float] | None:
    n = len(mid)
    start = max(28, n - lookback)
    for i in range(n - 1, start - 1, -1):
        sub = mid.iloc[: i + 1]
        if mid_red_detach_upper_hit(sub):
            row = sub.iloc[-1]
            return str(sub.index[-1])[:10], i == n - 1, float(row["diff"]), float(row["upper"])
    return None


def main() -> None:
    universe = (sys.argv[1] if len(sys.argv) > 1 else "SP500").upper()
    lookback = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    max_n = int(sys.argv[3]) if len(sys.argv) > 3 else 0

    if universe != "SP500":
        print("Only SP500 supported for now")
        return

    syms = fetch_sp500_symbols()
    if max_n > 0:
        syms = syms[:max_n]
    print(f"Scanning {len(syms)} symbols (lookback={lookback})...", flush=True)

    today: list[tuple] = []
    recent: list[tuple] = []
    errors = 0

    for i, sym in enumerate(syms, 1):
        try:
            candles, prov = fetch_ohlcv_with_fallback(sym, "1d", "2y", stooq_fallback=True)
            if len(candles) < 40:
                continue
            mid = compute_mid_direction_frame(candles_to_ohlcv_df(candles))
            r = last_hit(mid, lookback=lookback)
            if not r:
                continue
            item = (sym, prov, *r)
            if r[1]:
                today.append(item)
                print(f"HIT_LAST {item}", flush=True)
            else:
                recent.append(item)
        except Exception:
            errors += 1
        if i % 25 == 0:
            print(f"... {i}/{len(syms)} last={today[-1][0] if today else '-'}", flush=True)
        time.sleep(0.15)

    print(f"\n=== 末根命中: {len(today)} ===")
    for x in today:
        print(x)
    print(f"\n=== 近 {lookback} 根内: {len(recent)} (show 20) ===")
    for x in recent[:20]:
        print(x)
    print(f"errors={errors}")


if __name__ == "__main__":
    main()
