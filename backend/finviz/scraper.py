"""Finviz 美股筛选器数据抓取模块。"""

from __future__ import annotations

import json
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from data.symbol_validate import strip_symbol_junk, is_valid_equity_symbol

import requests
from lxml import html as lxml_html

try:
    from curl_cffi import requests as curl_requests

    HAS_CURL_CFFI = True
except ImportError:
    HAS_CURL_CFFI = False

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
SCREENER_URL = "https://finviz.com/screener.ashx"
ROWS_PER_PAGE = 20
USA_FILTER = "geo_usa"
REQUEST_DELAY = 1.2
COOLDOWN_EVERY_PAGES = 25
COOLDOWN_SECONDS = 4.0
MAX_RETRIES = 10
PAGE_ATTEMPTS = 5

FILTERS_PATH = Path(__file__).parent / "filters.json"

SIGNALS = {
    "无（全部股票）": "",
    "涨幅榜 Top Gainers": "ta_topgainers",
    "跌幅榜 Top Losers": "ta_toplosers",
    "创新高 New High": "ta_newhigh",
    "创新低 New Low": "ta_newlow",
    "高波动 Most Volatile": "ta_mostvolatile",
    "最活跃 Most Active": "ta_mostactive",
    "异常成交量 Unusual Volume": "ta_unusualvolume",
    "超买 Overbought": "ta_overbought",
    "超卖 Oversold": "ta_oversold",
    "评级下调 Downgrades": "ta_downgrades",
    "评级上调 Upgrades": "ta_upgrades",
    "财报前 Earnings Before": "n_earningsbefore",
    "财报后 Earnings After": "n_earningsafter",
    "内部人买入 Recent Insider Buying": "it_latestbuys",
    "内部人卖出 Recent Insider Selling": "it_latestsales",
    "重大新闻 Major News": "n_majornews",
}

_RETRY_EXCEPTIONS = (
    requests.exceptions.SSLError,
    requests.exceptions.ConnectionError,
    requests.exceptions.ChunkedEncodingError,
    requests.exceptions.Timeout,
    requests.exceptions.ReadTimeout,
)


@dataclass
class FetchResult:
    tickers: list[str]
    complete: bool
    pages_done: int
    pages_total: int
    error: str | None = None


def _request_headers() -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Referer": "https://finviz.com/screener.ashx",
    }


def _fetch_page_html(params: dict[str, str]) -> str:
    """抓取单页 HTML，每次使用新连接并带重试。curl_cffi TLS 失败时回退 requests。"""
    last_error: Exception | None = None
    curl_disabled = False

    for attempt in range(MAX_RETRIES):
        clients: list[str] = []
        if HAS_CURL_CFFI and not curl_disabled:
            clients.append("curl")
        clients.append("requests")

        for client in clients:
            try:
                if client == "curl":
                    response = curl_requests.get(
                        SCREENER_URL,
                        params=params,
                        headers=_request_headers(),
                        impersonate="chrome120",
                        timeout=60,
                    )
                else:
                    response = requests.get(
                        SCREENER_URL,
                        params=params,
                        headers=_request_headers(),
                        timeout=60,
                    )
                response.raise_for_status()
                return response.text
            except _RETRY_EXCEPTIONS as exc:
                last_error = exc
                if client == "curl":
                    curl_disabled = True
            except Exception as exc:
                last_error = exc
                if client == "curl":
                    curl_disabled = True
                else:
                    break

        if attempt < MAX_RETRIES - 1:
            wait = min(30.0, (2**attempt) + random.uniform(1.0, 2.5))
            time.sleep(wait)

    assert last_error is not None
    raise last_error


def _fetch_page_with_page_retries(params: dict[str, str]) -> str:
    """对单页进行多次完整重试（用于长任务中的顽固网络错误）。"""
    last_error: Exception | None = None

    for attempt in range(PAGE_ATTEMPTS):
        try:
            return _fetch_page_html(params)
        except _RETRY_EXCEPTIONS as exc:
            last_error = exc
            if attempt < PAGE_ATTEMPTS - 1:
                time.sleep(5 + attempt * 5 + random.uniform(0, 3))

    assert last_error is not None
    raise last_error


def load_filters(reload: bool = False) -> dict[str, dict[str, str]]:
    """加载 Finviz 筛选条件字典。"""
    if not reload and FILTERS_PATH.is_file():
        with open(FILTERS_PATH, encoding="utf-8") as fp:
            return json.load(fp)

    html_text = _fetch_page_with_page_retries({"ft": "4"})
    tree = lxml_html.fromstring(html_text)

    filters_table = None
    for td in tree.iter("td"):
        if td.text_content().strip() == "Exchange":
            parent = td.getparent()
            while parent is not None:
                if parent.tag == "table":
                    filters_table = parent
                    break
                parent = parent.getparent()
            break

    if filters_table is None:
        raise RuntimeError("无法从 Finviz 页面解析筛选条件")

    filter_dict: dict[str, dict[str, str]] = {}
    td_list = list(filters_table.iter("td"))

    for i in range(0, len(td_list) - 1, 2):
        filter_text = td_list[i].text_content().strip()
        if not filter_text:
            continue

        select_elem = td_list[i + 1].find(".//select")
        if select_elem is None:
            continue

        filter_name = select_elem.get("data-filter", "").strip()
        options: dict[str, str] = {}

        for opt in select_elem.findall("option"):
            value = opt.get("value", "").strip()
            text = (opt.text_content() or "").strip()
            if not value or "Elite" in text:
                continue
            options[text] = f"{filter_name}_{value}"

        filter_dict[filter_text] = options

    with open(FILTERS_PATH, "w", encoding="utf-8") as fp:
        json.dump(filter_dict, fp, ensure_ascii=False, indent=2)

    return filter_dict


def _parse_total_rows(html_text: str) -> int:
    match = re.search(r"#\d+\s*/\s*(\d+)\s*Total", html_text)
    if match:
        return int(match.group(1))
    return 0


def _normalize_ticker(raw: str) -> str | None:
    sym = strip_symbol_junk(raw)
    if sym and is_valid_equity_symbol(sym):
        return sym
    return None


def _parse_tickers_from_ts(html_text: str) -> list[str]:
    """Finviz 页底 <!-- TS 块：每行 TICKER|price|volume。"""
    match = re.search(r"<!--\s*TS\s*\n(.*?)-->", html_text, re.DOTALL)
    if not match:
        return []
    tickers: list[str] = []
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        sym = _normalize_ticker(line.split("|", 1)[0])
        if sym:
            tickers.append(sym)
    return tickers


def _parse_tickers_from_table(html_text: str) -> list[str]:
    """从 screener 表格解析；Finviz 新版 ticker 在 tab-link / data-boxover-ticker，勿取 logo 首字。"""
    tree = lxml_html.fromstring(html_text)
    tickers: list[str] = []

    for td in tree.xpath("//table[contains(@class,'screener_table')]//td[@data-boxover-ticker]"):
        sym = _normalize_ticker(td.get("data-boxover-ticker") or "")
        if sym:
            tickers.append(sym)
    if tickers:
        return tickers

    for anchor in tree.xpath("//table[contains(@class,'screener_table')]//a[contains(@class,'tab-link')]"):
        sym = _normalize_ticker(anchor.text_content() or "")
        if sym:
            tickers.append(sym)
    if tickers:
        return tickers

    # 旧版 HTML：第二列第一个 quote 链接
    for row in tree.xpath("//table[contains(@class,'styled-table-new')]//tr[td]"):
        cells = row.xpath("./td")
        if len(cells) < 2:
            continue
        for anchor in cells[1].xpath(".//a[contains(@href,'stock?t=')]"):
            href = anchor.get("href") or ""
            m = re.search(r"[?&]t=([A-Z0-9.\-]+)", href, re.I)
            if m:
                sym = _normalize_ticker(m.group(1))
                if sym:
                    tickers.append(sym)
                    break
    return tickers


def _parse_tickers(html_text: str) -> list[str]:
    tickers = _parse_tickers_from_ts(html_text)
    if tickers:
        return tickers
    return _parse_tickers_from_table(html_text)


def _build_filter_list(selected: dict[str, str], force_usa: bool = False) -> list[str]:
    filters = [value for value in selected.values() if value]
    if force_usa and USA_FILTER not in filters:
        filters.insert(0, USA_FILTER)
    return filters


def fetch_tickers(
    selected_filters: dict[str, str],
    signal: str = "",
    force_usa: bool = False,
    progress_callback: Callable[[int, int], None] | None = None,
) -> FetchResult:
    """
    根据筛选条件从 Finviz 抓取全部股票代码。

    若中途网络失败，返回已抓取的部分结果（complete=False）。
    """
    filters = _build_filter_list(selected_filters, force_usa=force_usa)
    params: dict[str, str] = {
        "v": "111",
        "f": ",".join(filters),
        "o": "ticker",
    }
    if signal:
        params["s"] = signal

    first_html = _fetch_page_with_page_retries(params)
    total_rows = _parse_total_rows(first_html)
    if total_rows == 0:
        return FetchResult([], True, 0, 0)

    total_pages = (total_rows + ROWS_PER_PAGE - 1) // ROWS_PER_PAGE
    all_tickers: list[str] = []
    seen: set[str] = set()

    for page in range(total_pages):
        if progress_callback:
            progress_callback(page + 1, total_pages)

        if page > 0:
            time.sleep(REQUEST_DELAY + random.uniform(0, 0.4))
            if page % COOLDOWN_EVERY_PAGES == 0:
                time.sleep(COOLDOWN_SECONDS)

        start_row = page * ROWS_PER_PAGE + 1
        page_params = params if page == 0 else {**params, "r": str(start_row)}

        try:
            page_html = first_html if page == 0 else _fetch_page_with_page_retries(page_params)
        except _RETRY_EXCEPTIONS as exc:
            return FetchResult(
                tickers=all_tickers,
                complete=False,
                pages_done=page,
                pages_total=total_pages,
                error=str(exc),
            )

        for ticker in _parse_tickers(page_html):
            if ticker not in seen:
                seen.add(ticker)
                all_tickers.append(ticker)

    return FetchResult(
        tickers=all_tickers,
        complete=True,
        pages_done=total_pages,
        pages_total=total_pages,
    )


def tickers_to_csv(tickers: list[str]) -> str:
    """将股票代码列表转为 CSV 字符串（仅含 Ticker 列）。"""
    lines = ["Ticker"] + tickers
    return "\n".join(lines)
