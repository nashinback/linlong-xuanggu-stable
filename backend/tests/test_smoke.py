from __future__ import annotations

from fastapi.testclient import TestClient

from main import app


def test_health_ok():
    c = TestClient(app)
    r = c.get("/api/health")
    assert r.status_code == 200
    assert r.json().get("status") == "ok"


def test_scan_env_debug_shape():
    c = TestClient(app)
    r = c.get("/api/debug/scan-env")
    assert r.status_code == 200
    j = r.json()
    assert "get_scan_max_symbols" in j
    assert isinstance(j["get_scan_max_symbols"], int)
    assert "get_scan_ohlcv_range" in j
    assert isinstance(j["get_scan_ohlcv_range"], str)
    assert j["get_scan_ohlcv_range"]
    assert "get_scan_parallel" in j
    assert "symbolValidateOnCreate" in j
    assert isinstance(j["symbolValidateOnCreate"], bool)


def test_symbol_validate_debug_shape():
    c = TestClient(app)
    r = c.get("/api/debug/symbol-validate")
    assert r.status_code == 200
    j = r.json()
    assert "symbolValidateOnCreate" in j
    assert isinstance(j["symbolValidateOnCreate"], bool)
