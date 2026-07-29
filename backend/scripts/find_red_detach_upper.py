"""Scan local OHLCV cache for mid_red_detach_upper_hit (1d)."""

from __future__ import annotations

import sqlite3
import sys

import pandas as pd

from db.ohlcv_cache import get_cached_with_meta_full
from db.paths import sqlite_db_path
from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame
from indicators.mid_red_detach_upper import mid_red_detach_upper_hit


def find_hit_on_frame(mid, *, lookback: int = 20) -> tuple[bool, str, bool]:
    """Return (found, bar_date, is_last_bar)."""
    if mid is None or len(mid) < 28:
        return False, "", False
    n = len(mid)
    start = max(28, n - lookback)
    for i in range(n - 1, start - 1, -1):
        sub = mid.iloc[: i + 1]
        if mid_red_detach_upper_hit(sub):
            return True, str(sub.index[-1])[:10], i == n - 1
    return False, "", False


def main() -> None:
    lookback = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    db = sqlite_db_path()
    print(f"DB: {db} (exists={db.exists()})")
    if not db.exists():
        print("No local data.db — run a scan or load charts first.")
        return

    with sqlite3.connect(str(db)) as cx:
        rows = cx.execute(
            "SELECT DISTINCT symbol, interval FROM ohlcv_cache ORDER BY symbol"
        ).fetchall()

    print(f"Cached symbols: {len(rows)} (lookback={lookback} bars)")

    last_bar_hits: list[dict] = []
    recent_hits: list[dict] = []

    for sym, interval in rows:
        if interval != "1d":
            continue
        candles = None
        range_used = ""
        for range_key in ("2y", "1y", "5y", "max", "6mo"):
            c, _prov, _meta, stale = get_cached_with_meta_full(
                sym, "1d", range_key, allow_stale=True
            )
            if c and len(c) >= 30:
                candles = c
                range_used = range_key
                break
        if not candles:
            continue

        df = candles_to_ohlcv_df(candles)
        if df.empty:
            continue
        mid = compute_mid_direction_frame(df)
        found, bar, is_last = find_hit_on_frame(mid, lookback=lookback)
        if not found:
            continue
        # bar row at signal
        bar_idx = next(i for i, ts in enumerate(mid.index) if str(ts)[:10] == bar)
        row = mid.iloc[bar_idx]
        entry = {
            "symbol": sym,
            "range": range_used,
            "signalBar": bar,
            "lastBar": str(mid.index[-1])[:10],
            "onLastBar": is_last,
            "diff": round(float(row["diff"]), 4) if pd.notna(row.get("diff")) else None,
            "upper": round(float(row["upper"]), 4) if pd.notna(row.get("upper")) else None,
        }
        if is_last:
            last_bar_hits.append(entry)
        else:
            recent_hits.append(entry)

    print(f"\n=== 末根命中（今日可测持仓告警）: {len(last_bar_hits)} ===")
    for h in last_bar_hits:
        print(h)

    print(f"\n=== 近 {lookback} 根内曾出现（K 线回看）: {len(recent_hits)} ===")
    for h in recent_hits[:15]:
        print(h)


if __name__ == "__main__":
    main()
