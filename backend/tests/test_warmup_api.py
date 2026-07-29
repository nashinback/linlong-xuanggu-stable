"""OHLCV warmup API smoke tests."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app


def test_warmup_config_endpoint():
    client = TestClient(app)
    r = client.get("/api/scan/warmup/config")
    assert r.status_code == 200
    j = r.json()
    assert "enabled" in j
    assert j.get("universe") == "ALL_US"


def test_warmup_status_default():
    client = TestClient(app)
    r = client.get("/api/scan/warmup/status")
    assert r.status_code == 200
    j = r.json()
    assert "running" in j
    assert "messageZh" in j


def test_warm_one_symbol_does_not_raise_name_error():
    from jobs.ohlcv_warmup import _warm_one_symbol

    with patch("jobs.ohlcv_warmup._load_scan_ohlcv", return_value=([{"time": "2026-06-20", "open": 1, "high": 1, "low": 1, "close": 1}], "yfinance")):
        with patch("jobs.ohlcv_warmup.is_ohlcv_miss", return_value=False):
            with patch("db.ohlcv_cache.get_cached_with_meta_full", return_value=(None, None, {}, False)):
                row = _warm_one_symbol("AAPL", "1d", "6mo", 3600)
    assert row.get("ok") is True
    assert row.get("symbol") == "AAPL"
    client = TestClient(app)
    with patch("jobs.ohlcv_warmup._running", True):
        with patch(
            "jobs.ohlcv_warmup.get_warmup_status",
            return_value={"running": True, "messageZh": "busy"},
        ):
            r = client.post("/api/scan/warmup/start")
    assert r.status_code == 200
    assert r.json().get("accepted") is False
