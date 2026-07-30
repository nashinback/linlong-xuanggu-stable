"""Watchlist 备注在删除后重加时仍保留。"""

from __future__ import annotations

import pytest

from db import user_data


@pytest.fixture(autouse=True)
def _fresh_watchlist_db(tmp_path, monkeypatch):
    db = tmp_path / "watchlist.db"
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr("db.user_data.sqlite_db_path", lambda: db)
    user_data.init_user_data_schema()
    yield


def test_watchlist_note_restored_after_delete_and_readd():
    created = user_data.watchlist_create("AAPL", note="长期观察")
    assert created["note"] == "长期观察"
    user_data.watchlist_delete(created["id"])
    restored = user_data.watchlist_create("AAPL")
    assert restored["note"] == "长期观察"


def test_watchlist_note_archive_kept_when_cleared_on_row():
    created = user_data.watchlist_create("MSFT", note="等回调")
    user_data.watchlist_update(created["id"], tags=None, note="")
    user_data.watchlist_delete(created["id"])
    restored = user_data.watchlist_create("MSFT")
    assert restored["note"] == "等回调"


def test_watchlist_note_update_overwrites_archive():
    created = user_data.watchlist_create("NVDA", note="旧备注")
    user_data.watchlist_update(created["id"], tags=None, note="新备注")
    user_data.watchlist_delete(created["id"])
    restored = user_data.watchlist_create("NVDA")
    assert restored["note"] == "新备注"
