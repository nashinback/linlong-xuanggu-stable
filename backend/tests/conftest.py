"""Pytest: disable background scheduler during API tests."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("DISABLE_SCHEDULER", "1")
os.environ.setdefault("DISABLE_SYMBOL_VALIDATE", "1")


@pytest.fixture(autouse=True)
def _ensure_sqlite_schema():
    """
    TestClient(app) without lifespan skips main.init_user_data_schema().
    Warmup status and other routes need string_cache / portfolio tables (CI uses a fresh DB).
    """
    from db.user_data import init_user_data_schema

    init_user_data_schema()
