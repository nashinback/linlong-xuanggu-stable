"""Optional Yahoo OHLCV check before adding watchlist / portfolio rows."""

from __future__ import annotations

import re

from core.config import symbol_validate_on_create
from data.ohlcv import fetch_ohlcv_yfinance, normalize_interval_range

# US tickers: letters/digits/dot/dash, typical length (BRK.B); excludes spaces / random strings.
_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,10}[A-Z0-9]$|^[A-Z0-9]$")

_SYMBOL_JUNK = ("'", "'", "`", "\u2019", "\u2018", " ")


def strip_symbol_junk(raw: str) -> str:
    """Remove CSV/Excel noise (e.g. Finviz A'RO'C → AROC)."""
    sym = raw.strip().upper().replace("\ufeff", "")
    for ch in _SYMBOL_JUNK:
        sym = sym.replace(ch, "")
    return sym.strip()


def is_valid_equity_symbol(sym: str) -> bool:
    s = strip_symbol_junk(sym)
    return bool(s) and bool(_SYMBOL_RE.fullmatch(s))


def sanitize_equity_symbols(symbols: list[str]) -> list[str]:
    """去噪、格式校验、去重（保持顺序）。"""
    out: list[str] = []
    seen: set[str] = set()
    for raw in symbols:
        sym = strip_symbol_junk(str(raw))
        if not sym or not _SYMBOL_RE.fullmatch(sym):
            continue
        if sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    return out


def _has_local_ohlcv(sym: str) -> bool:
    try:
        from data.ohlcv import candles_ohlcv_finite_rows
        from db.ohlcv_cache import get_cached_with_meta_full, symbol_has_any_ohlcv_cache

        if symbol_has_any_ohlcv_cache(sym):
            return True
        for period in ("5d", "1mo", "3mo", "6mo", "1y", "2y", "5y"):
            interval, range_key = normalize_interval_range("1d", period)
            cached, _, _, _ = get_cached_with_meta_full(sym, interval, range_key, allow_stale=True)
            if cached and candles_ohlcv_finite_rows(list(cached)):
                return True
    except Exception:
        pass
    return False


def normalize_equity_symbol(raw: str) -> str:
    """仅格式校验，不访问 Yahoo。"""
    sym = strip_symbol_junk(raw)
    if not sym:
        raise ValueError("empty symbol")
    if not _SYMBOL_RE.fullmatch(sym):
        raise ValueError(
            f"代码格式无效: {sym}。请使用美股常见代码（如 AAPL、MSFT、BRK.B），勿含空格或特殊字符。"
        )
    return sym


def validate_equity_symbol_for_create(raw: str) -> str:
    """
    Normalize symbol; optionally require recent 1d OHLCV from Yahoo (same path as charts).
    Raises ValueError with user-facing Chinese message when invalid or no data.
    """
    sym = strip_symbol_junk(raw)
    if not sym:
        raise ValueError("empty symbol")
    if not _SYMBOL_RE.fullmatch(sym):
        raise ValueError(
            f"代码格式无效: {sym}。请使用美股常见代码（如 AAPL、MSFT、BRK.B），勿含空格或特殊字符。"
        )
    if not symbol_validate_on_create():
        return sym
    if _has_local_ohlcv(sym):
        return sym
    rows = fetch_ohlcv_yfinance(sym, "1d", "5d")
    if not rows:
        raise ValueError(
            f"无法添加 {sym}：未从 Yahoo 拉到该代码的近期日线（可能不存在、笔误、已退市，或当前网络/代理无法访问 Yahoo）。"
            "请核对代码或稍后再试；可在 backend/.env 设置 DISABLE_SYMBOL_VALIDATE=1 跳过校验。"
        )
    return sym
