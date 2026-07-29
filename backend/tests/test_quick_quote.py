"""盘前/盘后展示按交易时段选择。"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from data.quick_quote import _pick_extended_price, resolve_extended_quote_hint

_ET = ZoneInfo("America/New_York")


def _et(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=_ET)


def test_closed_after_post_prefers_post_last():
    out = resolve_extended_quote_hint(
        pre_market=None,
        post_market=None,
        pre_market_last=180.0,
        post_market_last=182.5,
        pre_market_ts=pd.Timestamp("2026-06-18 08:00", tz=_ET),
        post_market_ts=pd.Timestamp("2026-06-18 19:00", tz=_ET),
        now=_et(2026, 6, 18, 21, 30),
    )
    assert out["marketPhase"] == "closed"
    assert out["extendedHintZh"] == "最近盘后 182.50"


def test_post_session_live_post_market():
    out = resolve_extended_quote_hint(
        pre_market=179.0,
        post_market=181.2,
        pre_market_last=178.0,
        post_market_last=180.0,
        now=_et(2026, 6, 18, 17, 0),
    )
    assert out["marketPhase"] == "post"
    assert out["extendedHintZh"] == "盘后 181.20"


def test_pre_session_does_not_use_stale_pre_last():
    out = resolve_extended_quote_hint(
        pre_market=None,
        post_market=None,
        pre_market_last=178.0,
        post_market_last=None,
        pre_market_ts=pd.Timestamp("2026-06-17 08:00", tz=_ET),
        now=_et(2026, 6, 18, 8, 0),
    )
    assert out["marketPhase"] == "pre"
    assert out["extendedHintZh"] == "最近盘前 178.00"


def test_pick_extended_price_prefers_first_source():
    assert _pick_extended_price(714.22, 712.66) == 714.22
    assert _pick_extended_price(None, 23.62) == 23.62
    assert _pick_extended_price(None, 714.22, 712.66) == 714.22


def test_closed_phase_prefers_live_post_market():
    out = resolve_extended_quote_hint(
        pre_market=None,
        post_market=714.22,
        pre_market_last=None,
        post_market_last=712.66,
        post_market_ts=pd.Timestamp("2026-06-18 19:30", tz=_ET),
        now=_et(2026, 6, 18, 21, 30),
    )
    assert out["marketPhase"] == "closed"
    assert out["extendedHintZh"] == "盘后 714.22"


def test_regular_session_no_hint():
    out = resolve_extended_quote_hint(
        pre_market=179.0,
        post_market=181.2,
        pre_market_last=178.0,
        post_market_last=180.0,
        now=_et(2026, 6, 18, 11, 0),
    )
    assert out["marketPhase"] == "regular"
    assert out["extendedHintZh"] is None
