"""CLI 12: Governance & Ownership Knowledge Graph Pipeline (Build Parquets & Sync Neo4j GDS)."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import duckdb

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
from src.layer3_gold_analytics.knowledge_graph.kg_storage import (
    register_kg_duckdb_views,
    write_parquet_atomic,
)
from src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync import (
    Neo4jSyncConfig,
    sync_neo4j_gds_and_write_back,
)


def build_and_materialize_kg(duckdb_path: Path = DUCKDB_LAKEHOUSE_PATH) -> dict[str, int]:
    """Build Gold KG Parquets from DuckDB tables and register `gold.kg_*` views."""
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

    write_parquet_atomic(nodes_df, GOLD_KG_NODES_PARQUET)
    write_parquet_atomic(edges_df, GOLD_KG_EDGES_PARQUET)
    write_parquet_atomic(bank_metrics_df, GOLD_KG_BANK_METRICS_PARQUET)
    write_parquet_atomic(cross_df, GOLD_KG_CROSS_OWNERSHIP_PARQUET)
    write_parquet_atomic(comp_df, GOLD_KG_TCTD_COMPLIANCE_PARQUET)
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
    print(f"CLI 12 [STEP=BUILD]: BUILT GOVERNANCE KNOWLEDGE GRAPH ({elapsed:.2f}s)")
    print(f"  Nodes: {stats['nodes']:,} (hairball_leaf hidden default: {stats['hairball_hidden']:,})")
    print(f"  Edges: {stats['edges']:,} | Bank Metrics: {stats['bank_metrics']} banks")
    print(f"  Cross-Bank Bridges: {stats['cross_bridges']:,} | TCTD 2024 Rows: {stats['tctd_rows']:,}")
    print("=" * 72)
    return stats


def sync_neo4j_gds() -> dict:
    """Sync Knowledge Graph to Neo4j 5, execute GDS algorithms, and write back metrics."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    t0 = time.perf_counter()
    cfg = Neo4jSyncConfig.from_env()
    summary = sync_neo4j_gds_and_write_back(config=cfg)
    elapsed = time.perf_counter() - t0
    print("=" * 72)
    print(f"CLI 12 [STEP=SYNC-NEO4J]: NEO4J 5 + GDS SYNC COMPLETE ({elapsed:.2f}s)")
    print(f"  Metrics Engine: {summary['metrics_engine']}")
    print(f"  Nodes Synced: {summary['nodes_synced']:,} | Edges Synced: {summary['edges_synced']:,}")
    print(f"  Cycles Detected: {summary['cycles_detected']}")
    print("=" * 72)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="CLI 12: Governance Knowledge Graph Build & Neo4j GDS Sync")
    parser.add_argument(
        "--step",
        choices=["build", "sync-neo4j", "all"],
        default="build",
        help="Pipeline step: build (Parquet + DuckDB views), sync-neo4j, or all.",
    )
    args = parser.parse_args()

    if args.step in ("build", "all"):
        build_and_materialize_kg()
    if args.step in ("sync-neo4j", "all"):
        sync_neo4j_gds()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
