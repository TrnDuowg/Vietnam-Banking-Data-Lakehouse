"""
src/foundation/catalog_manager.py
=================================
Centralized Catalog Manager for the 5-Schema DuckDB Analytical Warehouse
(`mdm`, `bronze`, `silver`, `quarantine`, `gold`) and SQLite WAL Operational State.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, List, Optional

import duckdb

from config.paths import DUCKDB_LAKEHOUSE_PATH, SQLITE_OPERATIONAL_PATH

LAKEHOUSE_SCHEMAS: List[str] = ["mdm", "bronze", "silver", "quarantine", "gold"]


def get_duckdb_connection(
    read_only: bool = True,
    db_path: Optional[Path] = None,
) -> duckdb.DuckDBPyConnection:
    """Return a DuckDB connection to banking_lakehouse.duckdb."""
    target = str(db_path or DUCKDB_LAKEHOUSE_PATH)
    return duckdb.connect(target, read_only=read_only)


def ensure_five_schemas(con: duckdb.DuckDBPyConnection) -> None:
    """Ensure all 5 canonical Medallion & MDM schemas exist in DuckDB."""
    for schema_name in LAKEHOUSE_SCHEMAS:
        con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name}")


def get_sqlite_connection(
    db_path: Optional[Path] = None,
) -> sqlite3.Connection:
    """Return a WAL-enabled, foreign-key enforced SQLite connection to banking_database.sqlite."""
    target = str(db_path or SQLITE_OPERATIONAL_PATH)
    conn = sqlite3.connect(target, timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def get_schema_inventory(read_only: bool = True) -> List[dict[str, Any]]:
    """Return an inventory of all tables/views across the 5 DuckDB schemas (< 5ms via metadata tables)."""
    con = get_duckdb_connection(read_only=read_only)
    try:
        query = """
            SELECT schema, "table", type, row_count
            FROM (
                SELECT
                    schema_name AS schema,
                    table_name AS "table",
                    'BASE TABLE' AS type,
                    estimated_size AS row_count
                FROM duckdb_tables()
                WHERE schema_name IN ('mdm', 'bronze', 'silver', 'quarantine', 'gold')
                UNION ALL
                SELECT
                    schema_name AS schema,
                    view_name AS "table",
                    'VIEW' AS type,
                    0 AS row_count
                FROM duckdb_views()
                WHERE schema_name IN ('mdm', 'bronze', 'silver', 'quarantine', 'gold')
            )
            ORDER BY
                CASE schema
                    WHEN 'mdm' THEN 1
                    WHEN 'bronze' THEN 2
                    WHEN 'silver' THEN 3
                    WHEN 'quarantine' THEN 4
                    WHEN 'gold' THEN 5
                    ELSE 6
                END,
                "table"
        """
        rows = con.execute(query).fetchall()
        inventory = []
        for schema_name, table_name, table_type, row_count in rows:
            cnt = row_count
            if table_type == "VIEW":
                try:
                    cnt = con.execute(f"SELECT COUNT(*) FROM {schema_name}.{table_name}").fetchone()[0]
                except Exception:
                    cnt = 0
            inventory.append(
                {
                    "schema": schema_name,
                    "table": table_name,
                    "type": table_type,
                    "row_count": cnt,
                }
            )
        return inventory
    finally:
        con.close()
