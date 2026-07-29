"""Fetch OHLCV from Yahoo via yfinance; optional Stooq US daily fallback when Yahoo is empty/blocked."""

from __future__ import annotations

import io
import logging
import math
import time
import urllib.error
import urllib.request
from urllib.request import ProxyHandler, build_opener
from typing import Any

import pandas as pd
import yfinance as yf

from core.config import (
    get_ohlcv_yfinance_retries,
    get_yfinance_proxy_url,
    ohlcv_stooq_direct_fetch,
)

_log = logging.getLogger(__name__)


def clamp_ohlcv_outlier_bars(
    candles: list[dict[str, Any]],
    *,
    ratio_threshold: float = 4.0,
    neighbor_window: int = 3,
) -> list[dict[str, Any]]:
    """
    修正单根 K 线 OHLC 相对邻柱的异常尖峰（Yahoo 权证/小盘股偶发脏数据）。
    仅当 high/low 同时远超邻域参考价时才裁剪到实体附近。
    """
    if len(candles) < 3:
        return candles
    win = min(neighbor_window, max(1, (len(candles) - 1) // 2))
    out: list[dict[str, Any]] = []
    for i, c in enumerate(candles):
        row = dict(c)
        try:
            o = float(row["open"])
            h = float(row["high"])
            lo = float(row["low"])
            cl = float(row["close"])
        except (KeyError, TypeError, ValueError):
            out.append(row)
            continue
        if not all(math.isfinite(x) for x in (o, h, lo, cl)):
            out.append(row)
            continue
        i0 = max(0, i - win)
        i1 = min(len(candles) - 1, i + win)
        ref_closes: list[float] = []
        ref_highs: list[float] = []
        ref_lows: list[float] = []
        for j in range(i0, i1 + 1):
            if j == i:
                continue
            try:
                nb = candles[j]
                ref_closes.append(float(nb["close"]))
                ref_highs.append(float(nb["high"]))
                ref_lows.append(float(nb["low"]))
            except (KeyError, TypeError, ValueError):
                continue
        if not ref_closes:
            out.append(row)
            continue
        ref_hi = max(max(ref_highs), max(ref_closes))
        ref_lo = min(min(ref_lows), min(ref_closes))
        ref_mid = (ref_hi + ref_lo) / 2.0
        if ref_mid <= 0:
            out.append(row)
            continue
        body_hi = max(o, cl)
        body_lo = min(o, cl)
        if h > ref_hi * ratio_threshold and h > body_hi * ratio_threshold:
            row["high"] = max(body_hi, ref_hi * 1.03)
        if lo > 0 and lo < ref_lo / ratio_threshold and lo < body_lo / ratio_threshold:
            row["low"] = min(body_lo, ref_lo / 1.03) if ref_lo > 0 else body_lo
        row["high"] = max(float(row["high"]), body_hi)
        row["low"] = min(float(row["low"]), body_lo)
        if float(row["low"]) > body_lo:
            row["low"] = body_lo
        out.append(row)
    return out


def candles_ohlcv_finite_rows(candles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Drop bars with missing/non-finite OHLC (same rules as /api/stock/.../data).
    Scan engine uses this so 持仓卖出扫描与 K 线页面对齐，避免 NaN 柱导致指标异常或 ok=false。
    """
    out: list[dict[str, Any]] = []
    for c in candles:
        if not isinstance(c, dict):
            continue
        try:
            o = float(c["open"])
            h = float(c["high"])
            lo = float(c["low"])
            cl = float(c["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in (o, h, lo, cl)):
            continue
        t_raw = c.get("time")
        if isinstance(t_raw, bool):
            continue
        if isinstance(t_raw, int):
            t_out: str | int = t_raw
        elif isinstance(t_raw, float) and math.isfinite(t_raw):
            t_out = int(t_raw)
        else:
            t_out = str(t_raw) if t_raw is not None else ""
        if t_out == "" or (isinstance(t_out, str) and not str(t_out).strip()):
            continue
        row: dict[str, Any] = {"time": t_out, "open": o, "high": h, "low": lo, "close": cl}
        if "volume" in c:
            try:
                v = float(c["volume"])
                row["volume"] = v if math.isfinite(v) else 0.0
            except (TypeError, ValueError):
                row["volume"] = 0.0
        else:
            row["volume"] = 0.0
        out.append(row)
    return clamp_ohlcv_outlier_bars(out)


def _urlopen_with_proxy(
    req: urllib.request.Request,
    timeout: float = 45,
    *,
    direct: bool = False,
) -> Any:
    """urllib urlopen; uses proxy env unless direct=True (no proxy)."""
    if direct:
        return urllib.request.urlopen(req, timeout=timeout)
    proxy = get_yfinance_proxy_url()
    if proxy:
        opener = build_opener(ProxyHandler({"http": proxy, "https": proxy}))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def _build_yfinance_session(proxy_url: str | None):
    """
    Yahoo often returns non-JSON (HTML / block) to plain requests TLS fingerprint.
    Prefer curl_cffi browser impersonation when installed.
    """
    try:
        from curl_cffi import requests as cf_requests  # type: ignore[import-untyped]

        s = cf_requests.Session(impersonate="chrome")
        if proxy_url:
            s.proxies = {"http": proxy_url, "https": proxy_url}
        return s
    except Exception as e:
        _log.info("yfinance: curl_cffi not used (%s); using requests.Session", e)

    import requests

    s = requests.Session()
    s.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    if proxy_url:
        s.proxies = {"http": proxy_url, "https": proxy_url}
    return s


# yfinance-supported knobs (whitelist to avoid odd strings)
ALLOWED_INTERVALS = frozenset(
    {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "1d", "5d", "1wk", "1mo", "3mo"}
)
ALLOWED_PERIODS = frozenset({"1d", "5d", "7d", "60d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"})

_STOOQ_PERIOD_DAYS = {
    "1d": 2,
    "5d": 7,
    "7d": 7,
    "60d": 60,
    "1mo": 35,
    "3mo": 98,
    "6mo": 190,
    "1y": 370,
    "2y": 750,
    "5y": 1900,
    "10y": 3800,
    "ytd": 400,
    "max": 365 * 40,
}


_INTERVAL_MAX_PERIOD: dict[str, str] = {
    "1m": "7d",
    "2m": "60d",
    "5m": "60d",
    "15m": "60d",
    "30m": "60d",
    "60m": "2y",
    "90m": "2y",
    "1h": "2y",
}


def _period_span_days(period: str) -> int:
    if period == "ytd":
        return 400
    return _STOOQ_PERIOD_DAYS.get(period, 370)


def clamp_yahoo_interval_range(interval: str, period: str) -> tuple[str, str, bool]:
    """Clamp ``range`` to Yahoo/yfinance limits for intraday intervals."""
    max_p = _INTERVAL_MAX_PERIOD.get(interval)
    if not max_p:
        return interval, period, False
    if _period_span_days(period) <= _period_span_days(max_p):
        return interval, period, False
    return interval, max_p, True


def normalize_interval_range(interval: str | None, range_key: str | None) -> tuple[str, str]:
    i = (interval or "1d").strip()
    r = (range_key or "1y").strip()
    if i not in ALLOWED_INTERVALS:
        i = "1d"
    if r not in ALLOWED_PERIODS:
        r = "1y"
    i, r, _ = clamp_yahoo_interval_range(i, r)
    return i, r


def yahoo_equity_ticker(display_sym: str) -> str:
    """
    Map US broker display symbols to Yahoo Finance / yfinance tickers.

    Yahoo uses ASCII hyphen for class-share dots (e.g. **BRK.B → BRK-B**, **BF.B → BF-B**).
    Stooq US CSV already uses the same ``.`` → ``-`` rule in ``fetch_ohlcv_stooq_us``.
    """
    return display_sym.upper().strip().replace(".", "-")


def _row_time(ts: Any, interval: str) -> str | int:
    t = pd.Timestamp(ts)
    if interval in ("1d", "5d", "1wk", "1mo", "3mo"):
        return t.strftime("%Y-%m-%d")
    return int(t.timestamp())


def fetch_ohlcv_yfinance(symbol: str, interval: str, period: str) -> list[dict[str, Any]]:
    """
    Blocking call. Returns candles: time, open, high, low, close, volume.
    Empty list if no rows (Yahoo blocked, delisted, etc.).
    """
    sym = symbol.upper().strip()
    interval, period = normalize_interval_range(interval, period)
    y_sym = yahoo_equity_ticker(sym)
    proxy_url = get_yfinance_proxy_url()
    df: pd.DataFrame | None = None
    retries = get_ohlcv_yfinance_retries()
    for attempt in range(retries):
        session = _build_yfinance_session(proxy_url)
        try:
            # yfinance 1.x removed proxy= from Ticker(); proxy is set on session only (see _build_yfinance_session).
            t = yf.Ticker(y_sym, session=session)
            df = t.history(
                period=period,
                interval=interval,
                auto_adjust=False,
                timeout=45,
            )
        except Exception as e:
            _log.warning("yfinance %s (yahoo=%s) attempt %s failed: %s", sym, y_sym, attempt + 1, e)
            df = None
        finally:
            try:
                session.close()
            except Exception:
                pass
        if df is not None and not df.empty:
            break
        if attempt + 1 < retries:
            time.sleep(min(2.0 * (attempt + 1), 6.0))
    if df is None or df.empty:
        return []

    # Flatten possible MultiIndex columns (usually from multi-ticker download; harmless for single)
    if isinstance(df.columns, pd.MultiIndex):
        # Prefer OHLC field names on the last level when present
        last = df.columns.get_level_values(-1)
        first = df.columns.get_level_values(0)
        if set(map(str, last)) >= {"Open", "High", "Low", "Close"}:
            df = df.copy()
            df.columns = last
        elif set(map(str, first)) >= {"Open", "High", "Low", "Close"}:
            df = df.copy()
            df.columns = first
        else:
            df = df.copy()
            df.columns = df.columns.droplevel(-1)

    rename = {c: str(c).title() for c in df.columns}
    df = df.rename(columns=rename)
    for need in ("Open", "High", "Low", "Close"):
        if need not in df.columns:
            return []
    vol_col = "Volume" if "Volume" in df.columns else None

    out: list[dict[str, Any]] = []
    for idx, row in df.iterrows():
        candle: dict[str, Any] = {
            "time": _row_time(idx, interval),
            "open": float(row["Open"]),
            "high": float(row["High"]),
            "low": float(row["Low"]),
            "close": float(row["Close"]),
        }
        if vol_col:
            v = row[vol_col]
            candle["volume"] = float(v) if pd.notna(v) else 0.0
        else:
            candle["volume"] = 0.0
        out.append(candle)
    return out


def _stooq_period_cutoff(period: str) -> pd.Timestamp:
    days = _STOOQ_PERIOD_DAYS.get(period, 370)
    return pd.Timestamp.now().normalize() - pd.Timedelta(days=days)


def fetch_ohlcv_stooq_us(symbol: str, period: str) -> list[dict[str, Any]]:
    """
    Stooq free daily CSV for US symbols (suffix .us). Useful when Yahoo is unreachable.
    Only supports daily-like history; symbol must be plain ticker (e.g. AAPL).
    Note: Stooq may require browser/JS in some regions; treat as best-effort.
    """
    sym = symbol.upper().strip()
    if not sym or not sym.replace(".", "").isalnum():
        return []
    stooq_ticker = sym.lower().replace(".", "-")

    for host in ("https://stooq.com", "https://stooq.pl"):
        url = f"{host}/q/d/l/?s={stooq_ticker}.us&i=d"
        rows = _stooq_fetch_csv(url)
        if rows:
            return _stooq_filter_period(rows, period)
    return []


def _stooq_fetch_csv(url: str) -> list[dict[str, Any]] | None:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    try:
        stooq_direct = ohlcv_stooq_direct_fetch()
        with _urlopen_with_proxy(req, timeout=45, direct=stooq_direct) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        _log.info("Stooq HTTP failed for %s: %s", url, e)
        return None

    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if not lines or not lines[0].lower().startswith("date"):
        return None

    df = pd.read_csv(io.StringIO("\n".join(lines)))
    if df.empty:
        return None

    date_col = "Date" if "Date" in df.columns else None
    if date_col is None:
        return None

    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df = df.dropna(subset=[date_col])

    def pick(*names: str) -> str | None:
        lower = {str(c).lower(): c for c in df.columns}
        for n in names:
            if n.lower() in lower:
                return lower[n.lower()]
        return None

    c_open = pick("Open")
    c_high = pick("High")
    c_low = pick("Low")
    c_close = pick("Close")
    c_vol = pick("Volume")
    if not all([c_open, c_high, c_low, c_close]):
        return None

    out: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        ts = row[date_col]
        vol = 0.0
        if c_vol:
            v = row.get(c_vol, float("nan"))
            vol = float(v) if pd.notna(v) else 0.0
        out.append(
            {
                "_ts": pd.Timestamp(ts),
                "time": pd.Timestamp(ts).strftime("%Y-%m-%d"),
                "open": float(row[c_open]),
                "high": float(row[c_high]),
                "low": float(row[c_low]),
                "close": float(row[c_close]),
                "volume": vol,
            }
        )
    return out


def _stooq_filter_period(rows: list[dict[str, Any]], period: str) -> list[dict[str, Any]]:
    cutoff = _stooq_period_cutoff(period)
    filtered = [r for r in rows if r["_ts"] >= cutoff]
    filtered.sort(key=lambda r: r["_ts"])
    for r in filtered:
        r.pop("_ts", None)
    return filtered


def fetch_ohlcv_with_fallback(
    symbol: str,
    interval: str,
    period: str,
    *,
    stooq_fallback: bool,
) -> tuple[list[dict[str, Any]], str]:
    """
    Try Yahoo first; if empty and allowed, try Stooq US daily.
    Returns (candles, provider) where provider is yahoo|stooq|none.
    """
    sym = symbol.upper().strip()
    interval_n, period_n = normalize_interval_range(interval, period)
    rows = fetch_ohlcv_yfinance(sym, interval_n, period_n)
    if rows:
        return rows, "yahoo"
    if stooq_fallback and interval_n == "1d":
        rows2 = fetch_ohlcv_stooq_us(sym, period_n)
        if rows2:
            _log.info("Using Stooq fallback for %s (Yahoo returned no rows)", sym)
            return rows2, "stooq"
    return [], "none"
