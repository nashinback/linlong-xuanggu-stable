"""Scheduled portfolio quote warm-up → SQLite quote_snapshots."""

from __future__ import annotations

import logging

from data.quote_enrich import fetch_quotes_for_symbols
from db.prd_cache import quote_snapshots_upsert
from db.user_data import portfolio_list_items

_log = logging.getLogger(__name__)


def run_portfolio_quote_snapshot() -> dict[str, int]:
    items = portfolio_list_items()
    syms = [str(i.get("symbol", "")).strip().upper() for i in items if i.get("symbol")]
    if not syms:
        _log.info("scheduler: no portfolio symbols to refresh")
        return {"symbols": 0}
    quotes = fetch_quotes_for_symbols(syms)
    _log.info("scheduler: updated quote_snapshots for %s symbols", len(quotes))
    return {"symbols": len(quotes)}
