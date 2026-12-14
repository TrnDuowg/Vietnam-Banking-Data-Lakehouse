"""
apps/data_pipelines/cli_06_query_lakehouse_sql.py
=================================================
Interactive / CLI SQL Runner across the 5 DuckDB Lakehouse Schemas
(`mdm`, `bronze`, `silver`, `quarantine`, `gold`).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.foundation.catalog_manager import get_duckdb_connection


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Run SQL query against banking_lakehouse.duckdb")
    parser.add_argument(
        "sql",
        nargs="?",
        default="SELECT table_schema, table_name, table_type FROM information_schema.tables WHERE table_schema IN ('mdm','bronze','silver','quarantine','gold') ORDER BY 1, 2",
        help="SQL query to execute (READ-ONLY)",
    )
    args = parser.parse_args()
    con = get_duckdb_connection(read_only=True)
    try:
        rel = con.sql(args.sql)
        rel.show(max_rows=100, max_width=160)
    finally:
        con.close()


if __name__ == "__main__":
    main()
