"""Tests for backtest history SQLite store."""

from __future__ import annotations

import pytest

from db.backtest_history_store import (
    backtest_history_delete,
    backtest_history_list,
    backtest_history_save,
    backtest_last_result_get,
    backtest_last_result_save,
    init_backtest_history_table,
)


@pytest.fixture(autouse=True)
def _fresh_backtest_history(tmp_path, monkeypatch):
    db = tmp_path / "t.db"
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("db.backtest_history_store.sqlite_db_path", lambda: db)
    init_backtest_history_table()
    yield


def test_backtest_history_roundtrip():
    backtest_history_save(
        "id-1",
        created_at=1000,
        form={"pool": "single", "symbol": "AAPL"},
        summary={"totalTrades": 3, "winRate": 66.7},
        disclaimer="test",
    )
    items = backtest_history_list()
    assert len(items) == 1
    assert items[0]["id"] == "id-1"
    assert items[0]["summary"]["totalTrades"] == 3
    assert backtest_history_delete("id-1") is True
    assert backtest_history_list() == []


def test_backtest_last_result_roundtrip():
    assert backtest_last_result_get() is None
    backtest_last_result_save(
        form={"pool": "SP500"},
        summary={"totalTrades": 10},
        disclaimer="d",
    )
    row = backtest_last_result_get()
    assert row is not None
    assert row["summary"]["totalTrades"] == 10
