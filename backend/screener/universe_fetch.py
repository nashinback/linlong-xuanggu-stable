"""
Universe symbol lists: Wikipedia (S&P500, Nasdaq-100), Nasdaq Trader file (ALL_US / RUSSELL2000 proxy).
Results cached in SQLite `string_cache` (TTL from env UNIVERSE_CACHE_TTL_SECONDS).
"""

from __future__ import annotations

import io
import json
import logging
import re
from typing import Any

import pandas as pd

from core.config import get_universe_cache_ttl_seconds
from db.prd_cache import string_cache_get, string_cache_set

_log = logging.getLogger(__name__)

_UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}

_SYMBOL_COL_HINTS = ("symbol", "ticker", "nasdaq symbol", "ticker symbol")


def _http_text(url: str, timeout: float = 90.0) -> str:
    import httpx

    with httpx.Client(headers=_UA, follow_redirects=True, timeout=timeout) as client:
        r = client.get(url)
        r.raise_for_status()
        return r.text


def _norm_sym(s: str) -> str | None:
    t = str(s).strip().upper().replace(".", "-")
    if not t or len(t) > 8:
        return None
    if not re.match(r"^[A-Z0-9\-]+$", t):
        return None
    return t


def _flatten_column_name(col: Any) -> str:
    if isinstance(col, tuple):
        parts = [str(x).strip() for x in col if str(x).strip() and str(x).lower() != "nan"]
        return " ".join(parts).strip()
    return str(col).strip()


def _column_looks_like_symbol(name: str) -> bool:
    n = name.strip().lower()
    if not n:
        return False
    return any(h in n for h in _SYMBOL_COL_HINTS)


def _symbols_from_series(raw: list[str]) -> list[str]:
    out: list[str] = []
    for x in raw:
        sym = _norm_sym(str(x).split("—")[0].split("–")[0].split("/")[0])
        if sym:
            out.append(sym)
    return list(dict.fromkeys(out))


def _best_symbol_column(tbl: pd.DataFrame) -> list[str]:
    """Pick the column that yields the most valid ticker symbols."""
    best: list[str] = []
    for i in range(tbl.shape[1]):
        syms = _symbols_from_series(tbl.iloc[:, i].dropna().astype(str).tolist())
        if len(syms) > len(best):
            best = syms
    return best


def _read_wikipedia_table_symbols(html: str, prefer_cols: tuple[str, ...]) -> list[str]:
    tables = pd.read_html(io.StringIO(html))
    prefer_lower = {c.lower() for c in prefer_cols}
    best: list[str] = []

    for tbl in tables:
        if tbl is None or tbl.empty:
            continue
        flat_cols = [_flatten_column_name(c) for c in tbl.columns]

        for want in prefer_cols:
            for i, col_name in enumerate(flat_cols):
                if col_name == want or col_name.lower() == want.lower():
                    syms = _symbols_from_series(tbl.iloc[:, i].dropna().astype(str).tolist())
                    if len(syms) > len(best):
                        best = syms

        for i, col_name in enumerate(flat_cols):
            if _column_looks_like_symbol(col_name) or col_name.lower() in prefer_lower:
                syms = _symbols_from_series(tbl.iloc[:, i].dropna().astype(str).tolist())
                if len(syms) > len(best):
                    best = syms

        scored = _best_symbol_column(tbl)
        if len(scored) > len(best):
            best = scored

    return best


def _fetch_nasdaq100_from_nasdaq_api() -> list[str]:
    import httpx

    url = "https://api.nasdaq.com/api/quote/list-type/nasdaq100"
    with httpx.Client(headers=_UA, follow_redirects=True, timeout=90.0) as client:
        r = client.get(url)
        r.raise_for_status()
        payload = r.json()
    rows = (
        payload.get("data", {})
        .get("data", {})
        .get("rows", [])
    )
    out: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = _norm_sym(str(row.get("symbol") or row.get("Symbol") or ""))
        if sym:
            out.append(sym)
    return list(dict.fromkeys(out))


def fetch_sp500_symbols() -> list[str]:
    key = "universe:SP500:v3"
    hit = string_cache_get(key)
    if hit:
        return json.loads(hit)
    html = _http_text("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")
    syms = _read_wikipedia_table_symbols(html, ("Symbol", "Ticker symbol", "Ticker"))
    if len(syms) < 400:
        raise RuntimeError("S&P500 table parse failed")
    string_cache_set(key, json.dumps(syms), get_universe_cache_ttl_seconds())
    return syms


def fetch_nasdaq100_symbols() -> list[str]:
    key = "universe:NASDAQ100:v4"
    hit = string_cache_get(key)
    if hit:
        return json.loads(hit)
    syms: list[str] = []
    try:
        html = _http_text("https://en.wikipedia.org/wiki/Nasdaq-100")
        syms = _read_wikipedia_table_symbols(html, ("Ticker", "Symbol", "Ticker symbol"))
        if len(syms) < 90:
            syms = _read_wikipedia_table_symbols(html, ("Ticker",))
    except Exception as exc:
        _log.warning("Nasdaq-100 Wikipedia fetch failed: %s", exc)
    if len(syms) < 90:
        try:
            api_syms = _fetch_nasdaq100_from_nasdaq_api()
            if len(api_syms) > len(syms):
                syms = api_syms
        except Exception as exc:
            _log.warning("Nasdaq-100 API fallback failed: %s", exc)
    if len(syms) < 90:
        raise RuntimeError("Nasdaq-100 table parse failed")
    string_cache_set(key, json.dumps(syms), get_universe_cache_ttl_seconds())
    return syms


def fetch_nasdaq_traded_equities(*, exclude_test: bool = True, exclude_etf: bool = True) -> list[str]:
    """
    Nasdaq consolidated symbol directory (pipe). RUSSELL2000 / ALL_US use this as a **US-listed proxy**,
    not the formal Russell membership (would need licensed vendor).
    """
    key = f"universe:NASDAQTRADED:etf{int(exclude_etf)}:test{int(exclude_test)}:v1"
    hit = string_cache_get(key)
    if hit:
        return json.loads(hit)
    text = _http_text("https://nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt", timeout=120.0)
    lines = text.splitlines()
    if len(lines) < 2:
        raise RuntimeError("nasdaqtraded empty")
    header = lines[0].split("|")
    idx = {name: i for i, name in enumerate(header)}
    sym_i = idx.get("Symbol")
    if sym_i is None:
        sym_i = idx.get("NASDAQ Symbol")
    if sym_i is None:
        sym_i = 1
    etf_i = idx.get("ETF")
    test_i = idx.get("Test Issue")
    out: list[str] = []
    for line in lines[1:]:
        parts = line.split("|")
        if len(parts) <= sym_i:
            continue
        if exclude_test and test_i is not None and test_i < len(parts) and parts[test_i] == "Y":
            continue
        if exclude_etf and etf_i is not None and etf_i < len(parts) and parts[etf_i] == "Y":
            continue
        sym = _norm_sym(parts[sym_i])
        if sym:
            out.append(sym)
    out = list(dict.fromkeys(out))
    string_cache_set(key, json.dumps(out), get_universe_cache_ttl_seconds())
    return out


def load_universe_symbols(universe: str, max_symbols: int) -> list[str]:
    full = load_universe_symbols_full(universe)
    max_n = max(1, int(max_symbols))
    return full[:max_n]


def load_universe_symbols_full(universe: str) -> list[str]:
    """完整列表，供统计与前端分批扫描。"""
    u = (universe or "SP500").strip().upper()
    if u == "SP500":
        return fetch_sp500_symbols()
    if u == "NASDAQ100":
        return fetch_nasdaq100_symbols()
    if u in ("ALL_US", "RUSSELL2000"):
        return fetch_nasdaq_traded_equities()
    if u == "CUSTOM":
        return []
    return []
