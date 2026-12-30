"""Atomic Parquet ZSTD writer and DuckDB view registration helpers for Gold Knowledge Graph tables."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_KG_BANK_METRICS_PARQUET,
    GOLD_KG_CROSS_OWNERSHIP_PARQUET,
    GOLD_KG_EDGES_PARQUET,
    GOLD_KG_NODES_PARQUET,
    GOLD_KG_TCTD_COMPLIANCE_PARQUET,
)


def write_parquet_atomic(df: pd.DataFrame, target: Path) -> None:
    """Persist DataFrame as ZSTD Parquet via atomic temp file replacement."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(target)


def register_kg_duckdb_views(
    duckdb_path: Path = DUCKDB_LAKEHOUSE_PATH,
    parquet_overrides: dict[str, Path] | None = None,
) -> None:
    """Register all 5 gold_kg_* Parquets as gold.kg_* DuckDB views."""
    con = duckdb.connect(str(duckdb_path), read_only=False)
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS gold;")
        existing_tables = {
            r[0]
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'gold' AND table_type = 'BASE TABLE'"
            ).fetchall()
        }
        default_mappings = [
            ("kg_nodes", GOLD_KG_NODES_PARQUET),
            ("kg_edges", GOLD_KG_EDGES_PARQUET),
            ("kg_bank_metrics", GOLD_KG_BANK_METRICS_PARQUET),
            ("kg_cross_ownership", GOLD_KG_CROSS_OWNERSHIP_PARQUET),
            ("kg_tctd_compliance", GOLD_KG_TCTD_COMPLIANCE_PARQUET),
        ]
        mappings = [
            (tbl, (parquet_overrides or {}).get(tbl, pq))
            for tbl, pq in default_mappings
        ]
        for tbl, pq in mappings:
            if not pq.exists():
                continue
            if tbl in existing_tables:
                con.execute(f"DROP TABLE IF EXISTS gold.{tbl};")
            pq_sql = pq.as_posix().replace("'", "''")
            con.execute(f"CREATE OR REPLACE VIEW gold.{tbl} AS SELECT * FROM read_parquet('{pq_sql}');")
    finally:
        con.close()


_write_parquet_atomic = write_parquet_atomic
