"""Per-bar MSFT red-detach diagnosis + full-market last-bar scan."""

from __future__ import annotations

import json
import sqlite3
import sys
import time
import urllib.request
from typing import Any

from db.ohlcv_cache import get_cached_with_meta_full
from db.paths import sqlite_db_path
from indicators.mid_direction import candles_to_ohlcv_df, compute_mid_direction_frame
from indicators.mid_red_detach_upper import mid_red_detach_upper_hit


def diagnose_symbol(sym: str, start: str = "2026-05-20", end: str = "2026-06-15") -> None:
    candles, *_ = get_cached_with_meta_full(sym, "1d", "2y", allow_stale=True)
    if not candles:
        print(f"{sym}: no cache")
        return
    mid = compute_mid_direction_frame(candles_to_ohlcv_df(candles))
    print(f"\n=== {sym} per-day hit (slice to that bar) ===")
    for i in range(len(mid)):
        bar = str(mid.index[i])[:10]
        if bar < start or bar > end:
            continue
        sub = mid.iloc[: i + 1]
        hit = mid_red_detach_upper_hit(sub)
        row = sub.iloc[-1]
        d, u = float(row["diff"]), float(row["upper"])
        gap = u - d
        mark = " <<< HIT" if hit else ""
        print(f"{bar}  diff={d:8.4f}  upper={u:8.4f}  gap={gap:8.4f}  red={d>0}{mark}")


def sp500_from_wiki() -> list[str]:
    import re

    url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
    syms: list[str] = []
    for m in re.finditer(r"data-sort-value=\"([A-Z][A-Z0-9\.\-]+)\"", html):
        s = m.group(1).replace(".", "-")
        if 1 <= len(s) <= 6:
            syms.append(s)
    return list(dict.fromkeys(syms))


def yahoo_daily(sym: str) -> list[dict[str, Any]]:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=2y"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read())
    r = data["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    out: list[dict[str, Any]] = []
    for i, t in enumerate(r["timestamp"]):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        out.append(
            {
                "time": time.strftime("%Y-%m-%d", time.gmtime(t)),
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 0,
            }
        )
    return out


def scan_market(syms: list[str]) -> list[tuple]:
    hits: list[tuple] = []
    for i, sym in enumerate(syms, 1):
        try:
            rows = yahoo_daily(sym)
            if len(rows) < 40:
                continue
            mid = compute_mid_direction_frame(candles_to_ohlcv_df(rows))
            if mid_red_detach_upper_hit(mid):
                row = mid.iloc[-1]
                hits.append(
                    (
                        sym,
                        str(mid.index[-1])[:10],
                        float(row["diff"]),
                        float(row["upper"]),
                        float(row["upper"]) - float(row["diff"]),
                    )
                )
                print(f"HIT {sym} {hits[-1][1:]}", flush=True)
        except Exception as e:
            if i <= 3:
                print(f"ERR {sym}: {e}", flush=True)
        if i % 50 == 0:
            print(f"... {i}/{len(syms)} hits={len(hits)}", flush=True)
        time.sleep(0.22)
    return hits


def cached_symbols() -> list[str]:
    db = sqlite_db_path()
    if not db.exists():
        return []
    with sqlite3.connect(str(db)) as cx:
        return [
            r[0]
            for r in cx.execute(
                "SELECT DISTINCT symbol FROM ohlcv_cache WHERE interval='1d' ORDER BY symbol"
            ).fetchall()
        ]


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "msft"
    if mode == "msft":
        diagnose_symbol("MSFT")
        return
    if mode == "scan":
        try:
            syms = sp500_from_wiki()
            print(f"SP500 {len(syms)} symbols", flush=True)
        except Exception as e:
            print(f"Wiki failed ({e}), using cache+extras", flush=True)
            syms = cached_symbols()
            extras = """
            NVDA TSLA AMD INTC MU SMCI PLTR SOFI F BAC XOM CVX SLB OXY DVN APA COP EOG
            HAL VLO MPC PSX CHGG RPD FINV RRC AR EQT CNX CTRA MTDR CRK SM COIN HOOD MARA
            RIOT NET CRM ORCL ADBE NOW PANW CRWD ZS DDOG SNOW UBER ABNB BKNG GME AMC CVNA
            """.split()
            syms = list(dict.fromkeys(syms + extras))
        hits = scan_market(syms)
        print("\n=== TODAY LAST-BAR HITS ===")
        for h in hits:
            print(h)
        if not hits:
            print("(none)")
        return
    print("usage: msft | scan")


if __name__ == "__main__":
    main()
