"""买点流水线 API 冒烟。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from main import app


def test_pipeline_status_endpoint():
    client = TestClient(app)
    r = client.get("/api/pipeline/status")
    assert r.status_code == 200
    j = r.json()
    assert "runDate" in j
    assert "activeByStage" in j
    assert "history" in j
