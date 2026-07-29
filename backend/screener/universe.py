"""Resolve symbol lists for scan tasks (PRD pools + CUSTOM + network-backed universes)."""

from __future__ import annotations

import logging
import re

from screener.universe_fetch import load_universe_symbols

_log = logging.getLogger(__name__)

# Liquid mega-caps / ETFs — fallback when network universes fail.
DEFAULT_SCAN_SAMPLE: list[str] = [
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "META",
    "NVDA",
    "JPM",
    "V",
    "UNH",
    "XOM",
    "JNJ",
    "WMT",
    "PG",
    "MA",
    "HD",
    "DIS",
    "BAC",
    "ADBE",
    "CRM",
    "NFLX",
    "INTC",
    "CSCO",
    "PFE",
    "KO",
    "PEP",
]


def resolve_scan_symbols(
    universe: str,
    *,
    custom_symbols: list[str] | None,
    max_symbols: int,
) -> list[str]:
    u = (universe or "SP500").strip().upper()
    if u == "CUSTOM":
        if not custom_symbols:
            return []
        out: list[str] = []
        for s in custom_symbols:
            t = str(s).strip().upper()
            if t and re.match(r"^[A-Z0-9.\-]{1,12}$", t):
                out.append(t.replace(".", "-"))
        return out[:max_symbols]

    if u in ("SP500", "NASDAQ100", "ALL_US", "RUSSELL2000"):
        try:
            remote = load_universe_symbols(u, max_symbols)
            if remote:
                return remote
        except Exception as e:
            _log.warning("universe %s remote load failed, fallback sample: %s", u, e)

    return list(DEFAULT_SCAN_SAMPLE)[:max_symbols]
