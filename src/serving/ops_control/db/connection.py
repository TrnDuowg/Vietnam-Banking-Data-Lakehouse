"""
src/serving/ops_control/db/connection.py
========================================
Centralized Database Connection Provider for Ops Control & Security.
Enforces WAL mode, busy_timeout=10000ms, and foreign_keys=ON.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from config.paths import SQLITE_OPERATIONAL_PATH


def get_sqlite_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Return a hardened, thread-safe SQLite connection for Ops Control."""
    target = str(db_path or SQLITE_OPERATIONAL_PATH)
    conn = sqlite3.connect(target, timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def get_sqlite_readonly_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Return a read-only SQLite connection without acquiring write/WAL-init locks."""
    target = Path(db_path or SQLITE_OPERATIONAL_PATH).resolve()
    if target.exists():
        uri = f"file:{target.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    else:
        conn = sqlite3.connect(str(target), timeout=5.0)
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn
