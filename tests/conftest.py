"""
tests/conftest.py
=================
Shared Pytest fixtures and path configuration for the Banking Data Lakehouse test suite.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
import pytest

# Fail-closed serving defaults in src.serving.api disable Ops/Graph planes unless
# explicitly enabled; unit/integration suites opt in before importing the app.
os.environ.setdefault("ENABLE_OPS_PLANE", "true")
os.environ.setdefault("ENABLE_GRAPH_PLANE", "true")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(scope="session")
def project_root_path() -> Path:
    """Return the canonical project root directory (`da2-banking-lakehouse`)."""
    return PROJECT_ROOT


@pytest.fixture(scope="session")
def duckdb_read_only_conn():
    """Provide a shared read-only DuckDB connection to the Banking Lakehouse."""
    from src.foundation.catalog_manager import get_duckdb_connection

    conn = get_duckdb_connection(read_only=True)
    try:
        yield conn
    finally:
        conn.close()
