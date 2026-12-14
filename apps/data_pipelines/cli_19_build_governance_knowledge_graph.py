"""CLI Stage 19: Build Gold Governance & Ownership Knowledge Graph Parquets + DuckDB Views.

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_KG_BANK_METRICS_PARQUET,
    GOLD_KG_CROSS_OWNERSHIP_PARQUET,
    GOLD_KG_DIR,
    GOLD_KG_EDGES_PARQUET,
    GOLD_KG_NODES_PARQUET,
    GOLD_KG_TCTD_COMPLIANCE_PARQUET,
    ensure_lakehouse_directories,
)
from src.layer3_gold_analytics.knowledge_graph.graph_builder import (
    GovernanceGraphBuilder,
    compute_fallback_networkx_metrics,
)


def _write_parquet_atomic(df: pd.DataFrame, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(target)


def register_kg_duckdb_views(
    duckdb_path: Path = DUCKDB_LAKEHOUSE_PATH,
    parquet_overrides: dict[str, Path] | None = None,
) -> None:
    """Register all 5 gold_kg_* Parquets as gold.kg_* DuckDB Views."""
    con = duckdb.connect(str(duckdb_path), read_only=False)
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS gold;")
        existing_tables = {
            r[0]
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'gold' AND table_type = 'BASE TABLE'"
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


def build_and_materialize_kg(duckdb_path: Path = DUCKDB_LAKEHOUSE_PATH) -> dict[str, int]:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    t0 = time.perf_counter()
    ensure_lakehouse_directories()
    GOLD_KG_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        banks = con.execute("SELECT * FROM mdm.banks").fetchdf()
        insiders = con.execute("SELECT * FROM silver.governance_insiders").fetchdf()
        related = con.execute("SELECT * FROM silver.governance_related_parties").fetchdf()
        transactions = con.execute("SELECT * FROM silver.governance_transactions").fetchdf()
        leadership = con.execute("SELECT * FROM gold.leadership_directory").fetchdf()
        ownership_1pct = con.execute("SELECT * FROM gold.ownership_1pct_disclosures").fetchdf()
        subsidiaries = con.execute("SELECT * FROM gold.dim_subsidiaries").fetchdf()
        dim_ownership = con.execute("SELECT * FROM gold.dim_ownership").fetchdf()
    finally:
        con.close()

    builder = GovernanceGraphBuilder(
        banks=banks,
        insiders=insiders,
        related=related,
        transactions=transactions,
        leadership=leadership,
        ownership_1pct=ownership_1pct,
        subsidiaries=subsidiaries,
        dim_ownership=dim_ownership,
    )
    nodes_df, edges_df, bank_metrics_df, cross_df, comp_df = builder.build_all()
    nodes_df, bank_metrics_df, cross_df = compute_fallback_networkx_metrics(
        nodes_df, edges_df, bank_metrics_df, cross_df
    )

    _write_parquet_atomic(nodes_df, GOLD_KG_NODES_PARQUET)
    _write_parquet_atomic(edges_df, GOLD_KG_EDGES_PARQUET)
    _write_parquet_atomic(bank_metrics_df, GOLD_KG_BANK_METRICS_PARQUET)
    _write_parquet_atomic(cross_df, GOLD_KG_CROSS_OWNERSHIP_PARQUET)
    _write_parquet_atomic(comp_df, GOLD_KG_TCTD_COMPLIANCE_PARQUET)
    register_kg_duckdb_views(duckdb_path)

    elapsed = time.perf_counter() - t0
    stats = {
        "nodes": len(nodes_df),
        "hairball_hidden": int(nodes_df["is_hairball_leaf"].sum()) if not nodes_df.empty else 0,
        "edges": len(edges_df),
        "bank_metrics": len(bank_metrics_df),
        "cross_bridges": len(cross_df),
        "tctd_rows": len(comp_df),
    }
    print("=" * 72)
    print(f"STAGE 19: BUILT GOVERNANCE KNOWLEDGE GRAPH ({elapsed:.2f}s)")
    print(f"  Nodes: {stats['nodes']:,} (hairball_leaf hidden default: {stats['hairball_hidden']:,})")
    print(f"  Edges: {stats['edges']:,} | Bank Metrics: {stats['bank_metrics']} banks")
    print(f"  Cross-Bank Bridges: {stats['cross_bridges']:,} | TCTD 2024 Rows: {stats['tctd_rows']:,}")
    print("=" * 72)
    return stats


if __name__ == "__main__":
    build_and_materialize_kg()
