"""
环境变量与默认值。与设计文档 docs/DESIGN.md 第 14 节对齐。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None  # type: ignore[misc, assignment]

# backend/.env — loaded on first import so CLI / uvicorn both see proxy vars.
if load_dotenv is not None:
    _env_path = Path(__file__).resolve().parent.parent / ".env"
    if _env_path.is_file():
        load_dotenv(_env_path, override=False)


def _split_origins(raw: str | None) -> list[str]:
    if not raw or raw.strip() == "*":
        return ["*"]
    return [o.strip() for o in raw.split(",") if o.strip()]


@lru_cache
def get_cors_origins() -> list[str]:
    return _split_origins(os.getenv("CORS_ORIGINS"))


def get_scan_batch_size() -> int:
    return int(os.getenv("SCAN_BATCH_SIZE", "80"))


def get_scan_parallel() -> int:
    """全网/专项扫描并发（默认 16；易限流可 4–8）。"""
    return max(1, min(32, int(os.getenv("SCAN_PARALLEL", "16"))))


def get_ui_scan_parallel() -> int:
    """持仓 sell_scan / 自选 buy_scan 并发（与全网扫描分离，默认 6）。"""
    return max(1, min(16, int(os.getenv("UI_SCAN_PARALLEL", "6"))))


def get_fundamentals_parallel() -> int:
    """PE/PB 拉取并发（Yahoo quoteSummary 易 429，默认 2）。"""
    return max(1, min(8, int(os.getenv("FUNDAMENTALS_PARALLEL", "2"))))


def get_scan_ohlcv_refresh_seconds() -> float:
    """扫描批量时 OHLCV 缓存复用窗口（默认 30 分钟，减少盘中重复拉网）。"""
    return max(60.0, float(os.getenv("SCAN_OHLCV_REFRESH_SECONDS", "1800")))


def get_scan_progress_sse_every() -> int:
    """SSE progress 事件节流：每完成 N 只推送一次（命中/grs 仍实时）。"""
    return max(1, min(500, int(os.getenv("SCAN_PROGRESS_SSE_EVERY", "50"))))


def get_scan_max_symbols() -> int:
    """MVP scan: cap symbols per task (env SCAN_MAX_SYMBOLS, max 200)."""
    return max(1, min(200, int(os.getenv("SCAN_MAX_SYMBOLS", "25"))))


def get_scan_ohlcv_period() -> str:
    """Default yfinance period for scan fetches (env SCAN_OHLCV_RANGE, e.g. 6mo)."""
    v = (os.getenv("SCAN_OHLCV_RANGE") or "6mo").strip()
    return v if v else "6mo"


def get_chart_ohlcv_period() -> str:
    """
    K 线页 / 信号追踪三指标默认日线窗口（env CHART_OHLCV_RANGE，默认 6mo）。
    与 SCAN_OHLCV_RANGE 分离：扫描可用 5y 提高指标准度，但图表与追踪须与前端 chartRange 一致。
    """
    v = (os.getenv("CHART_OHLCV_RANGE") or "6mo").strip()
    return v if v else "6mo"


def get_data_dir() -> str | None:
    """未设置时由 db 层按 OS 默认路径解析。"""
    v = os.getenv("DATA_DIR") or os.getenv("DATABASE_URL")
    return v.strip() if v else None


def get_ohlcv_cache_ttl_seconds() -> int:
    """OHLCV SQLite 缓存 TTL；默认约 20 年（长期保留，靠末根 bar 增量刷新而非过期删除）。"""
    default = str(20 * 365 * 24 * 3600)
    return max(60, int(os.getenv("OHLCV_CACHE_TTL_SECONDS", default)))


def get_warmup_ohlcv_cache_ttl_seconds() -> int:
    """与扫描共用同一份 OHLCV 缓存；未单独配置时与 OHLCV_CACHE_TTL_SECONDS 一致。"""
    raw = os.getenv("WARMUP_OHLCV_CACHE_TTL_SECONDS")
    if raw is not None and str(raw).strip() != "":
        return max(300, int(raw))
    return get_ohlcv_cache_ttl_seconds()


def get_intraday_ohlcv_refresh_seconds() -> int:
    """盘中扫描/K 线：距上次写入缓存超过此秒数才再拉网（默认 15 分钟）。"""
    return max(60, int(os.getenv("INTRADAY_OHLCV_REFRESH_SECONDS", "900")))


def scan_warmup_enabled() -> bool:
    """收盘后自动预热 OHLCV；DISABLE_SCAN_WARMUP=1 关闭。"""
    if os.getenv("DISABLE_SCAN_WARMUP", "").lower() in ("1", "true", "yes"):
        return False
    return scheduler_enabled()


def get_scan_warmup_universe() -> str:
    return (os.getenv("SCAN_WARMUP_UNIVERSE") or "ALL_US").strip().upper() or "ALL_US"


def get_scan_warmup_parallel() -> int:
    return max(1, min(16, int(os.getenv("SCAN_WARMUP_PARALLEL", "16"))))


def get_scan_warmup_cron_et() -> tuple[int, int]:
    """美东收盘后预热时刻，默认 17:30 ET（周一至周五）。"""
    hour = max(0, min(23, int(os.getenv("SCAN_WARMUP_HOUR_ET", "17"))))
    minute = max(0, min(59, int(os.getenv("SCAN_WARMUP_MINUTE_ET", "30"))))
    return hour, minute


def ohlcv_stooq_fallback_enabled() -> bool:
    """When Yahoo returns empty, try Stooq US daily (.us) CSV (good when Yahoo is blocked)."""
    return os.getenv("OHLCV_DISABLE_STOOQ_FALLBACK", "").lower() not in ("1", "true", "yes")


def ohlcv_stooq_direct_fetch() -> bool:
    """
    If true, Stooq CSV is fetched without HTTP proxy (urllib direct).
    Use when VPN HTTP proxy breaks Stooq but direct internet can reach stooq.com.
    Yahoo/yfinance still uses YFINANCE_PROXY / HTTPS_PROXY.
    """
    return os.getenv("OHLCV_STOOQ_DIRECT", "").lower() in ("1", "true", "yes")


def get_ohlcv_yfinance_retries() -> int:
    """Retries when Yahoo returns empty rows (not for hard exceptions)."""
    return max(1, int(os.getenv("OHLCV_YFINANCE_RETRIES", "3")))


def get_universe_cache_ttl_seconds() -> int:
    """Wikipedia / nasdaqtraded universe lists cache TTL (default 24h)."""
    return max(300, int(os.getenv("UNIVERSE_CACHE_TTL_SECONDS", str(24 * 3600))))


def get_earnings_cache_ttl_seconds() -> int:
    return max(300, int(os.getenv("EARNINGS_CACHE_TTL_SECONDS", str(6 * 3600))))


def scheduler_enabled() -> bool:
    return os.getenv("DISABLE_SCHEDULER", "").lower() not in ("1", "true", "yes")


def get_scheduler_portfolio_minutes() -> int:
    return max(1, int(os.getenv("SCHEDULER_PORTFOLIO_MINUTES", "15")))


def get_quote_snapshot_max_age_seconds() -> float:
    """Portfolio enrich prefers SQLite quote_snapshots when newer than this age."""
    return max(30.0, float(os.getenv("QUOTE_SNAPSHOT_MAX_AGE_SECONDS", "300")))


def symbol_validate_on_create() -> bool:
    """POST watchlist/portfolio: verify symbol has Yahoo OHLCV (DISABLE_SYMBOL_VALIDATE=1 to skip)."""
    return os.getenv("DISABLE_SYMBOL_VALIDATE", "").lower() not in ("1", "true", "yes")


def get_yfinance_proxy_url() -> str | None:
    """
    Proxy URL passed explicitly into yfinance (env alone is often NOT enough for history()).
    Precedence: YFINANCE_PROXY, then HTTPS_PROXY / https_proxy / HTTP_PROXY / http_proxy / ALL_PROXY.
    """
    for key in (
        "YFINANCE_PROXY",
        "HTTPS_PROXY",
        "https_proxy",
        "HTTP_PROXY",
        "http_proxy",
        "ALL_PROXY",
        "all_proxy",
    ):
        v = os.getenv(key)
        if v and str(v).strip():
            return str(v).strip()
    return None


def decision_juece_legacy_parentheses() -> bool:
    """
    决策值 Juece 与 P 的合成方式：

    - **默认 True**：`Juece = (36 + P) * 1.36`，与策略作者在 TradingView「决策曲线」study 中一致。
    - **False**：`Juece = 36 + P * 1.36`（分配律展开式；相同 P 下与 TV 数值不同）。

    环境变量（后者优先于 `DECISION_JUECE_LEGACY_PARENTHESES`）：

    - **`DECISION_JUECE_LINEAR_FORM=1`**（或 `true`/`yes`）：使用展开式（等价于 legacy=False）。
    - **`DECISION_JUECE_LINEAR_FORM=0`**：显式使用括号式（TV）。
    - **`DECISION_JUECE_LEGACY_PARENTHESES=0`**：使用展开式（兼容旧说明里「关闭括号式」的写法）。
    - **`DECISION_JUECE_LEGACY_PARENTHESES=1`**：括号式（与默认相同）。
    """
    linear = os.getenv("DECISION_JUECE_LINEAR_FORM", "").strip().lower()
    if linear in ("1", "true", "yes"):
        return False
    if linear in ("0", "false", "no"):
        return True

    leg = os.getenv("DECISION_JUECE_LEGACY_PARENTHESES", "").strip().lower()
    if leg in ("1", "true", "yes"):
        return True
    if leg in ("0", "false", "no"):
        return False
    return True


def decision_curve_use_legacy_24_rules() -> bool:
    """
    决策曲线 P 的计算方式：

    - **默认 false**：使用作者 TradingView「决策曲线」**P01…P24+P25+P26+P27** 完整子项（`decision_curve_pine.compute_p_pine`）。
    - **true**：使用历史占位 **24 条 OHLCV 布尔规则**（仅用于对照旧扫描/旧图）。

    环境变量：`DECISION_CURVE_LEGACY_24_RULES=1` 启用占位规则。
    """
    return os.getenv("DECISION_CURVE_LEGACY_24_RULES", "").lower() in ("1", "true", "yes")


def decision_juece_a_span() -> int:
    """
    JueceA（决策平滑线）的 EMA span，与 `DecisionCurveParams.juece_a_span` 一致。
    默认 5；可通过 `DECISION_JUECE_A_SPAN` 在 2–99 范围内微调以靠近 TradingView 观感。
    """
    raw = os.getenv("DECISION_JUECE_A_SPAN", "").strip()
    if not raw:
        return 5
    try:
        n = int(raw)
    except ValueError:
        return 5
    return max(2, min(n, 99))
