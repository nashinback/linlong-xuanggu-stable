"""Debug pine-p endpoint smoke test."""

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_pine_p_debug_endpoint_shape():
    r = client.get("/api/debug/pine-p/AAPL?range=1mo&bars=2")
    assert r.status_code == 200
    j = r.json()
    assert j.get("symbol") == "AAPL"
    assert "ok" in j
    if j.get("ok"):
        assert isinstance(j.get("bars"), list)
        assert isinstance(j.get("submetricNames"), list)
