"""SQLite file location; DESIGN.md section 12."""

from __future__ import annotations

import os
from pathlib import Path

from core.config import get_data_dir


def sqlite_db_path() -> Path:
    raw = get_data_dir()
    if raw:
        p = Path(raw)
        if p.suffix.lower() == ".db":
            return p
        p.mkdir(parents=True, exist_ok=True)
        return p / "data.db"
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        out = base / "us-stock-screener" / "data.db"
        out.parent.mkdir(parents=True, exist_ok=True)
        return out
    out = Path.home() / ".local" / "share" / "us-stock-screener" / "data.db"
    out.parent.mkdir(parents=True, exist_ok=True)
    return out
