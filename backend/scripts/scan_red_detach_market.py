"""Full-market red detach scan using project OHLCV fetch (yfinance+stooq)."""

from __future__ import annotations

import json
import sqlite3
import sys
import time

from data.ohlcv import fetch_ohlcv_with_fallback
from db.paths import sqlite_db_path
from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame
from indicators.mid_red_detach_upper import mid_red_detach_upper_hit
from screener.universe_fetch import load_universe_symbols


def symbol_list() -> list[str]:
    for uni in ("SP500", "NASDAQ100"):
        try:
            syms = load_universe_symbols(uni, max_symbols=600)
            if len(syms) >= 100:
                print(f"Using {uni}: {len(syms)} symbols")
                return syms
        except Exception as e:
            print(f"{uni} load failed: {e}")
    db = sqlite_db_path()
    if db.exists():
        with sqlite3.connect(str(db)) as cx:
            r = cx.execute(
                "SELECT payload FROM string_cache WHERE cache_key='universe:SP500:v2'"
            ).fetchone()
            if r:
                syms = json.loads(r[0])
                if syms:
                    print(f"Using cached SP500: {len(syms)}")
                    return syms
    from screener.universe import DEFAULT_SCAN_SAMPLE

    return DEFAULT_SCAN_SAMPLE


def main() -> None:
    delay = float(sys.argv[1]) if len(sys.argv) > 1 else 0.8
    max_n = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    syms = symbol_list()
    if max_n > 0:
        syms = syms[:max_n]

    hits: list[tuple] = []
    last_dates: set[str] = set()
    for i, sym in enumerate(syms, 1):
        try:
            candles, prov = fetch_ohlcv_with_fallback(sym, "1d", "2y", stooq_fallback=True)
            if len(candles) < 40:
                continue
            last_dates.add(candles[-1]["time"][:10])
            mid = compute_mid_direction_frame(candles_to_ohlcv_df(candles))
            if mid_red_detach_upper_hit(mid):
                row = mid.iloc[-1]
                item = (
                    sym,
                    prov,
                    str(mid.index[-1])[:10],
                    float(row["diff"]),
                    float(row["upper"]),
                )
                hits.append(item)
                print("HIT", item, flush=True)
        except Exception as e:
            if i <= 5:
                print("ERR", sym, e, flush=True)
        if i % 25 == 0:
            print(f"... {i}/{len(syms)} hits={len(hits)}", flush=True)
        time.sleep(delay)

    print("\n=== LAST-BAR HITS ===")
    for h in hits:
        print(h)
    print(f"data last dates sample: {sorted(last_dates)[-5:]}")
    print(f"total scanned ok-ish: {i}, hits: {len(hits)}")


if __name__ == "__main__":
    main()
