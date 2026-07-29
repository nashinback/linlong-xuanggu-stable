"""yfinance 分红日期（同步；线程池调用）；SQLite string_cache TTL。"""

from __future__ import annotations

import json
import logging
from typing import Any

import pandas as pd
import yfinance as yf

from core.config import get_earnings_cache_ttl_seconds, get_yfinance_proxy_url
from data.ohlcv import _build_yfinance_session, yahoo_equity_ticker
from db.prd_cache import string_cache_get, string_cache_set

_log = logging.getLogger(__name__)


def _cache_key(sym: str) -> str:
    return f"dividends:{sym.upper()}:v2"


def _series_to_rows(divs: pd.Series) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if divs is None or divs.empty:
        return rows
    for ts, amt in divs.items():
        try:
            val = float(amt)
        except (TypeError, ValueError):
            continue
        if val <= 0:
            continue
        try:
            d = pd.Timestamp(ts)
            if d.tz is not None:
                d = d.tz_convert("UTC").tz_localize(None)
            rows.append({"date": d.strftime("%Y-%m-%d"), "amount": round(val, 4)})
        except (TypeError, ValueError):
            continue
    rows.sort(key=lambda x: x["date"])
    return rows


def _extract_dividend_series(ticker: yf.Ticker) -> pd.Series:
    """多路径拉取分红序列（yfinance 不同版本/股票字段不一致）。"""
    try:
        divs = ticker.dividends
        if divs is not None and not divs.empty:
            return divs
    except Exception as e:
        _log.debug("ticker.dividends failed: %s", e)

    for method_name in ("get_dividends",):
        fn = getattr(ticker, method_name, None)
        if not callable(fn):
            continue
        try:
            divs = fn(period="max")
            if divs is not None and not divs.empty:
                return divs
        except TypeError:
            try:
                divs = fn()
                if divs is not None and not divs.empty:
                    return divs
            except Exception as e:
                _log.debug("ticker.%s() failed: %s", method_name, e)
        except Exception as e:
            _log.debug("ticker.%s failed: %s", method_name, e)

    try:
        actions = ticker.actions
        if actions is not None and not actions.empty:
            for col in ("Dividends", "Dividend"):
                if col in actions.columns:
                    s = actions[col].dropna()
                    s = s[s > 0]
                    if not s.empty:
                        return s
    except Exception as e:
        _log.debug("ticker.actions dividends failed: %s", e)

    return pd.Series(dtype=float)


def fetch_dividend_dates(symbol: str, *, force_refresh: bool = False) -> dict[str, Any]:
    """返回指定股票历史分红日期列表（含金额）。"""
    sym = symbol.strip().upper()
    if not sym:
        return {"symbol": "", "dividends": []}

    if not force_refresh:
        cached = string_cache_get(_cache_key(sym))
        if cached:
            try:
                return json.loads(cached)
            except json.JSONDecodeError:
                pass

    out: dict[str, Any] = {"symbol": sym, "dividends": []}
    try:
        session = _build_yfinance_session(get_yfinance_proxy_url())
        ysym = yahoo_equity_ticker(sym)
        ticker = yf.Ticker(ysym, session=session)
        rows = _series_to_rows(_extract_dividend_series(ticker))
        if not rows:
            # 部分环境 Ticker.dividends 为空，用 download(actions) 再试一次
            try:
                df = yf.download(
                    ysym,
                    period="max",
                    interval="1d",
                    actions=True,
                    auto_adjust=False,
                    progress=False,
                    threads=False,
                    session=session,
                )
                if df is not None and not df.empty:
                    div_col = None
                    for col in ("Dividends", "Dividend"):
                        if col in df.columns:
                            div_col = col
                            break
                    if div_col:
                        s = df[div_col].dropna()
                        s = s[s > 0]
                        rows = _series_to_rows(s)
            except Exception as e:
                _log.debug("yf.download dividends %s: %s", sym, e)
        out["dividends"] = rows
    except Exception as e:
        _log.debug("dividends fetch %s: %s", sym, e)

    if rows := out.get("dividends"):
        try:
            string_cache_set(
                _cache_key(sym),
                json.dumps(out, ensure_ascii=False),
                ttl_seconds=get_earnings_cache_ttl_seconds(),
            )
        except Exception:
            pass
    return out
