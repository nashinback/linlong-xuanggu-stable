"""US equities daily bar calendar helpers (America/New_York)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")


def expected_latest_us_daily_bar_key(*, now: datetime | None = None) -> str:
    """
    扫描/展示用的「应有最新日线」日期（美东日历日，周末回退到周五）。
    不处理交易所假日；缺 bar 时由增量拉取补齐。
    """
    cur = now or datetime.now(_ET)
    d = cur.date()
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def candle_time_to_day_key(t: Any) -> str | None:
    """Normalize OHLCV ``time`` to ``YYYY-MM-DD`` for daily comparison."""
    if t is None:
        return None
    if isinstance(t, bool):
        return None
    if isinstance(t, (int, float)):
        dt = datetime.fromtimestamp(int(t), tz=_ET)
        return dt.strftime("%Y-%m-%d")
    s = str(t).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_ET)
        else:
            dt = dt.astimezone(_ET)
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return None


def candle_last_day_key(candles: list[dict[str, Any]]) -> str | None:
    if not candles:
        return None
    return candle_time_to_day_key(candles[-1].get("time"))


def ohlcv_daily_bars_behind(
    candles: list[dict[str, Any]],
    interval: str,
    *,
    now: datetime | None = None,
) -> bool:
    """True when cached daily OHLCV last bar is older than expected latest US session day."""
    if (interval or "1d").strip().lower() != "1d" or not candles:
        return False
    last = candle_last_day_key(candles)
    expected = expected_latest_us_daily_bar_key(now=now)
    if not last:
        return True
    return last < expected


def _week_start_monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def ohlcv_weekly_bars_behind(
    candles: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> bool:
    """
    True when cached Yahoo ``1wk`` last bar does not cover the week of the latest US session day.
    Yahoo 周线标签多为该周末日；若末根早于「应有最新交易日」所在周的周一，则视为落后。
    """
    if not candles:
        return True
    last = candle_last_day_key(candles)
    exp_d = parse_day_key(expected_latest_us_daily_bar_key(now=now))
    last_d = parse_day_key(last or "")
    if not exp_d:
        return False
    if not last_d:
        return True
    week_start = _week_start_monday(exp_d)
    return last_d < week_start


def ohlcv_bars_behind(
    candles: list[dict[str, Any]],
    interval: str,
    *,
    now: datetime | None = None,
) -> bool:
    """日线 / 周线是否落后于当前应有末根（供缓存刷新策略共用）。"""
    interval_l = (interval or "1d").strip().lower()
    if interval_l == "1wk":
        return ohlcv_weekly_bars_behind(candles, now=now)
    return ohlcv_daily_bars_behind(candles, interval, now=now)


def et_session_day_key(*, now: datetime | None = None) -> str:
    """美东日历日，用于当日 miss 标记与预热会话键。"""
    return (now or datetime.now(_ET)).strftime("%Y-%m-%d")


def is_us_equity_regular_session(*, now: datetime | None = None) -> bool:
    """美东常规交易时段（周一至周五 09:30–16:00）。"""
    cur = now or datetime.now(_ET)
    if cur.weekday() >= 5:
        return False
    mins = cur.hour * 60 + cur.minute
    return 9 * 60 + 30 <= mins < 16 * 60


def is_us_equity_extended_pre(*, now: datetime | None = None) -> bool:
    cur = now or datetime.now(_ET)
    if cur.weekday() >= 5:
        return False
    mins = cur.hour * 60 + cur.minute
    return 4 * 60 <= mins < 9 * 60 + 30


def is_us_equity_extended_post(*, now: datetime | None = None) -> bool:
    cur = now or datetime.now(_ET)
    if cur.weekday() >= 5:
        return False
    mins = cur.hour * 60 + cur.minute
    return 16 * 60 <= mins < 20 * 60


def us_equity_market_phase(*, now: datetime | None = None) -> str:
    """pre | regular | post | closed"""
    cur = now or datetime.now(_ET)
    if cur.weekday() >= 5:
        return "closed"
    if is_us_equity_extended_pre(now=cur):
        return "pre"
    if is_us_equity_regular_session(now=cur):
        return "regular"
    if is_us_equity_extended_post(now=cur):
        return "post"
    return "closed"


def is_us_equity_post_close(*, now: datetime | None = None) -> bool:
    """
    非盘中：周末、盘前、盘后。此时若末根 bar 已对齐「应有最新交易日」，可视为当日最终日线。
    """
    cur = now or datetime.now(_ET)
    if cur.weekday() >= 5:
        return True
    mins = cur.hour * 60 + cur.minute
    return mins < 9 * 60 + 30 or mins >= 16 * 60


def needs_intraday_ohlcv_refresh(*, now: datetime | None = None) -> bool:
    """盘中扫描/K 线需拉取最新 incomplete daily bar。"""
    return is_us_equity_regular_session(now=now)


def needs_daily_bar_finalize_refresh(
    candles: list[dict[str, Any]],
    cache_meta: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> bool:
    """
    盘后：末根已是「应有交易日」，但缓存写入于该日美东 16:00 之前 → 再拉一次拿最终 OHLC。
    避免盘中缓存的不完整日线在收盘后仍被当作终态（RPD 等 H/C 与 TV 不一致）。
    """
    if not candles or not is_us_equity_post_close(now=now):
        return False
    last = candle_last_day_key(candles)
    expected = expected_latest_us_daily_bar_key(now=now)
    if not last or last != expected:
        return False
    fetched_at = (cache_meta or {}).get("fetchedAt")
    if fetched_at is None:
        return False
    try:
        ft = datetime.fromtimestamp(float(fetched_at), tz=_ET)
    except (TypeError, ValueError, OSError):
        return False
    exp_d = parse_day_key(expected)
    if not exp_d:
        return False
    close_dt = datetime(exp_d.year, exp_d.month, exp_d.day, 16, 0, tzinfo=_ET)
    cur = now or datetime.now(_ET)
    return ft < close_dt and cur >= close_dt


def parse_day_key(s: str) -> date | None:
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def daily_bar_calendar_gap_days(
    last_bar_key: str | None,
    *,
    expected_bar_key: str | None = None,
) -> int | None:
    """Calendar days from cached last bar to expected latest session day (>=0)."""
    if not last_bar_key:
        return None
    last_d = parse_day_key(last_bar_key)
    exp_d = parse_day_key(expected_bar_key or expected_latest_us_daily_bar_key())
    if not last_d or not exp_d:
        return None
    return max(0, (exp_d - last_d).days)


# yfinance period 近似日历跨度（与 data.ohlcv._STOOQ_PERIOD_DAYS 对齐）
_PERIOD_SPAN_DAYS: dict[str, int] = {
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

_PERIOD_BY_SPAN: list[tuple[str, int]] = sorted(
    ((k, v) for k, v in _PERIOD_SPAN_DAYS.items() if k in ("5d", "7d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max")),
    key=lambda x: x[1],
)


def period_span_days(period: str) -> int:
    return _PERIOD_SPAN_DAYS.get((period or "5d").strip().lower(), 370)


def period_for_gap_days(gap_days: int, *, buffer_days: int = 7) -> str:
    """
    选择从「今天」往回拉的 yfinance period，使窗口能覆盖末根 bar 至今的缺口。
    ``gap_days`` 为末根日期到应有最新日的日历天差。
    """
    gap = max(0, int(gap_days))
    if gap <= 0:
        return "5d"
    # 隔几天再用：5d/7d 交易日窗口足以覆盖短缺口（勿对小 gap 叠加大 buffer）
    if gap <= 7:
        return "5d"
    if gap <= 14:
        return "7d"
    need = gap + max(0, buffer_days)
    for key, span in _PERIOD_BY_SPAN:
        if span >= need:
            return key
    return "max"


def incremental_daily_fetch_period(
    last_bar_key: str | None,
    *,
    expected_bar_key: str | None = None,
    floor_period: str = "5d",
    ceiling_period: str | None = None,
) -> str:
    """
    按末根 K 线日期决定增量拉取范围（非固定 5d）。
    - 隔几天再用：通常 5d / 7d
    - 隔几周：1mo / 3mo
    - 隔数月：6mo / 1y …
    ``ceiling_period`` 为扫描配置的历史长度（如 6mo），作第二档回退，不缩小已选更大窗口。
    """
    gap = daily_bar_calendar_gap_days(last_bar_key, expected_bar_key=expected_bar_key)
    if gap is None:
        return floor_period
    if gap <= 0:
        return floor_period
    picked = period_for_gap_days(gap)
    if ceiling_period:
        ceil_p = ceiling_period.strip().lower()
        if period_span_days(ceil_p) > period_span_days(picked):
            # 缺口大时允许拉到与扫描配置同宽的历史（合并后保留更长上下文）
            gap_need = gap + 7
            if gap_need > period_span_days(picked) * 0.85:
                picked = ceil_p
    return picked
