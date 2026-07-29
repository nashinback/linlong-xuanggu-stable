"""Watchlist buy_scan label helpers."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from routers.watchlist import _buy_scan_row
from screener.buy_signal_labels import buy_label_zh


def test_buy_label_zh_tri_buy():
    can, label = buy_label_zh({"triBuyHit": True, "buyHit": True})
    assert can is True
    assert label == "可买入·三指标买"


def test_buy_label_zh_juece_only():
    can, label = buy_label_zh({"triBuyHit": False, "buyHit": True, "addHit": False})
    assert can is True
    assert label == "可关注·买B"


def test_buy_label_zh_none():
    can, label = buy_label_zh({"triBuyHit": False, "buyHit": False, "addHit": False})
    assert can is False
    assert label == "暂不可买"


def test_buy_scan_row_includes_price_zones():
    row = _buy_scan_row(
        "AAPL",
        "id1",
        {
            "ok": True,
            "triBuyHit": True,
            "buyHit": True,
            "addHit": False,
            "scores": {"p": 42, "close": 100.5},
            "priceZones": {"lastClose": 100.5, "buyLo": 95.0, "buyHi": 102.0},
            "jueceCrossLabels": ["买入B"],
        },
    )
    assert row["canBuy"] is True
    assert row["buyLo"] == 95.0
    assert row["buyHi"] == 102.0
    assert row["p"] == 42


def test_buy_scan_row_includes_chart_tags():
    row = _buy_scan_row(
        "AAPL",
        "id1",
        {
            "ok": True,
            "triBuyHit": False,
            "chartTagsZh": ["下降结构"],
            "descendingStructure": True,
            "bounceUnconfirmed": False,
            "scores": {"p": 42, "close": 100.5},
            "priceZones": {"lastClose": 100.5, "buyLo": 95.0, "buyHi": 102.0},
            "jueceCrossLabels": [],
        },
    )
    assert row["chartTagsZh"] == ["下降结构"]
    assert row["descendingStructure"] is True
    assert row["bounceUnconfirmed"] is False


def test_watchlist_buy_scan_endpoint_empty():
    client = TestClient(app)
    with patch("routers.watchlist.watchlist_list_items", return_value=[]):
        r = client.post("/api/watchlist/buy_scan")
    assert r.status_code == 200
    j = r.json()
    assert j.get("results") == []
    assert "run_at" in j
