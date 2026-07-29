"""yfinance 财报日历摘要（同步；线程池调用）；SQLite string_cache TTL。"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pandas as pd
import yfinance as yf

from core.config import get_earnings_cache_ttl_seconds, get_yfinance_proxy_url
from data.ohlcv import _build_yfinance_session, yahoo_equity_ticker
from data.yahoo_quote_summary import resolve_listing_cutoff_date
from db.prd_cache import string_cache_get, string_cache_set

_log = logging.getLogger(__name__)


def _cache_key(sym: str) -> str:
    return f"earnings:{sym.upper()}:v4"


def _parse_ymd(text: str) -> date | None:
    s = str(text).strip()
    if not s:
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    try:
        ts = pd.Timestamp(s)
        if pd.isna(ts):
            return None
        return ts.date()
    except Exception:
        return None


def _event_date_key(ev: dict[str, Any]) -> str:
    d = _parse_ymd(str(ev.get("date") or ""))
    return d.isoformat() if d else ""


def _days_until(d: date, *, today: date) -> int:
    return (d - today).days


def _events_from_calendar_df(cal: pd.DataFrame) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if cal is None or cal.empty:
        return out
    for col in cal.columns:
        cl = str(col).lower().replace(" ", "")
        if "earnings" not in cl or "date" not in cl:
            continue
        for v in cal[col].dropna().tolist()[:12]:
            d = _parse_ymd(str(v))
            if d:
                out.append({"type": "calendar", "date": d.isoformat(), "labelZh": "日历"})
        break
    return out


def _events_from_earnings_dates_df(ed: pd.DataFrame) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if ed is None or ed.empty:
        return out
    dated: list[tuple[date, dict[str, Any]]] = []
    for idx in ed.index:
        d = _parse_ymd(str(idx))
        if not d:
            continue
        row: dict[str, Any] = {"type": "history", "date": d.isoformat(), "labelZh": "披露"}
        try:
            s = ed.loc[idx]
            if isinstance(s, pd.Series):
                for col in s.index:
                    key = str(col).strip().lower()
                    val = s[col]
                    if val is None or (isinstance(val, float) and pd.isna(val)):
                        continue
                    if "eps estimate" in key or key == "eps estimate":
                        row["epsEstimate"] = float(val)
                    elif "reported eps" in key or key == "reported eps":
                        row["reportedEps"] = float(val)
                    elif "surprise" in key:
                        row["surprisePct"] = float(val)
        except Exception:
            pass
        dated.append((d, row))
    dated.sort(key=lambda x: x[0], reverse=True)
    for _, row in dated[:24]:
        out.append(row)
    return out


def _filter_events_after_listing(
    events: list[dict[str, Any]],
    listing: date | None,
) -> list[dict[str, Any]]:
    """剔除上市前的旧代码/并购残留财报（如 AIMD 2022 上市却出现 2006 记录）。"""
    if listing is None:
        return events
    floor = listing - timedelta(days=30)
    out: list[dict[str, Any]] = []
    for ev in events:
        d = _parse_ymd(str(ev.get("date") or ""))
        if d is None or d < floor:
            continue
        out.append(ev)
    return out


def _dedupe_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for ev in events:
        key = _event_date_key(ev)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(ev)
    out.sort(key=lambda e: _event_date_key(e))
    return out


def build_earnings_summary(
    events: list[dict[str, Any]],
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """将原始 events 分为 upcoming / recentPast，并生成 summaryZh。"""
    ref = today or datetime.now(timezone.utc).date()
    upcoming: list[dict[str, Any]] = []
    past: list[dict[str, Any]] = []
    for ev in events:
        d = _parse_ymd(str(ev.get("date") or ""))
        if not d:
            continue
        enriched = {**ev, "date": d.isoformat(), "daysFromToday": _days_until(d, today=ref)}
        if d >= ref:
            upcoming.append(enriched)
        else:
            past.append(enriched)
    upcoming.sort(key=_event_date_key)
    past.sort(key=_event_date_key, reverse=True)

    next_ev = upcoming[0] if upcoming else None
    next_date = next_ev.get("date") if next_ev else None
    days_until = next_ev.get("daysFromToday") if next_ev else None

    parts: list[str] = []
    if next_date:
        if days_until == 0:
            parts.append(f"下次财报：{next_date}（今日或即将公布）")
        elif days_until is not None and days_until > 0:
            parts.append(f"下次财报：{next_date}（约 {days_until} 天后）")
        else:
            parts.append(f"下次财报：{next_date}")
    recent_past = [str(e.get("date")) for e in past[:3] if e.get("date")]
    if recent_past:
        parts.append(f"近期已披露：{'、'.join(recent_past)}")
    summary_zh = "；".join(parts) if parts else "Yahoo 未返回可用财报日期"

    return {
        "nextEarningsDate": next_date,
        "daysUntilNext": days_until if isinstance(days_until, int) else None,
        "upcoming": upcoming[:6],
        "recentPast": past[:6],
        "summaryZh": summary_zh,
    }


def fetch_earnings_payload(symbol: str, *, today: date | None = None, force_refresh: bool = False) -> dict[str, Any]:
    sym = symbol.strip().upper()
    if not sym:
        return {"symbol": "", "events": [], "error": "empty symbol", "placeholder": False}

    ck = _cache_key(sym)
    if not force_refresh:
        hit = string_cache_get(ck)
        if hit:
            try:
                cached = json.loads(hit)
                has_data = bool(cached.get("events")) or bool(
                    str(cached.get("summaryZh") or "").strip()
                    and "未返回" not in str(cached.get("summaryZh") or "")
                )
                if has_data:
                    cached["fromCache"] = True
                    return cached
            except json.JSONDecodeError:
                pass

    proxy = get_yfinance_proxy_url()
    session = _build_yfinance_session(proxy)
    t = yf.Ticker(yahoo_equity_ticker(sym), session=session)
    events: list[dict[str, Any]] = []

    try:
        cal = getattr(t, "calendar", None)
        if isinstance(cal, pd.DataFrame) and not cal.empty:
            events.extend(_events_from_calendar_df(cal))
    except Exception as e:
        _log.debug("earnings calendar %s: %s", sym, e)

    try:
        fn = getattr(t, "get_earnings_dates", None)
        if callable(fn):
            ed = fn(limit=40)
            if isinstance(ed, pd.DataFrame) and not ed.empty:
                events.extend(_events_from_earnings_dates_df(ed))
    except Exception as e:
        _log.debug("earnings_dates %s: %s", sym, e)

    listing = resolve_listing_cutoff_date(t, sym, session)
    events = _filter_events_after_listing(events, listing)
    events = _dedupe_events(events)
    summary = build_earnings_summary(events, today=today)
    out: dict[str, Any] = {
        "symbol": sym,
        "events": events[:20],
        "placeholder": False,
        "fromCache": False,
        "listingCutoffDate": listing.isoformat() if listing else None,
        **summary,
    }
    if not events:
        out["noteZh"] = "部分标的 Yahoo 不返回财报日历，可稍后在 TradingView / 券商查看。"
    string_cache_set(ck, json.dumps(out, ensure_ascii=False), get_earnings_cache_ttl_seconds())
    return out
