"""Idempotent Neo4j 5 + Graph Data Science (GDS) Sync & Write-Back Engine (SPEC_25).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import pandas as pd

from apps.data_pipelines.cli_19_build_governance_knowledge_graph import (
    _write_parquet_atomic,
    register_kg_duckdb_views,
)
from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_KG_BANK_METRICS_PARQUET,
    GOLD_KG_CROSS_OWNERSHIP_PARQUET,
    GOLD_KG_EDGES_PARQUET,
    GOLD_KG_NODES_PARQUET,
    GOLD_KG_TCTD_COMPLIANCE_PARQUET,
)

ALLOWED_NODE_LABELS: Dict[str, str] = {
    "BANK": "Bank",
    "PERSON": "Person",
    "ENTERPRISE": "Enterprise",
    "FUND": "Fund",
    "REGULATOR": "Regulator",
}

ALLOWED_EDGE_TYPES: frozenset[str] = frozenset({
    "OWNS_1PCT",
    "HOLDS_SHARES",
    "INSIDER_OF",
    "RELATED_FAMILY",
    "RELATED_ORG",
    "SUBSIDIARY_OF",
    "TRANSACTED_IN",
})


def sanitize_neo4j_label(raw_label: Any) -> str:
    """Validate and map node_label strictly through an allowlist before Cypher usage."""
    key = str(raw_label or "").strip().upper()
    if key not in ALLOWED_NODE_LABELS:
        raise ValueError(f"Unsupported Neo4j node_label rejected by allowlist: {raw_label!r}")
    return ALLOWED_NODE_LABELS[key]


def sanitize_neo4j_edge_type(raw_edge_type: Any) -> str:
    """Validate edge_type strictly against the SPEC_25 allowlist."""
    key = str(raw_edge_type or "").strip().upper()
    if key not in ALLOWED_EDGE_TYPES:
        raise ValueError(f"Unsupported Neo4j edge_type rejected by allowlist: {raw_edge_type!r}")
    return key


@dataclass(frozen=True)
class Neo4jSyncConfig:
    """Connection config loaded strictly from environment variables (zero plaintext fallback)."""

    uri: str
    user: str
    password: str
    database: str = "neo4j"
    batch_size: int = 1000

    @classmethod
    def from_env(cls) -> "Neo4jSyncConfig":
        password = (os.getenv("NEO4J_PASSWORD") or "").strip()
        if not password:
            raise ValueError(
                "Missing required environment variable NEO4J_PASSWORD. Set it in shell or .env before Neo4j sync."
            )
        uri = (os.getenv("NEO4J_URI") or "bolt://localhost:7687").strip()
        user = (os.getenv("NEO4J_USER") or "neo4j").strip()
        database = (os.getenv("NEO4J_DATABASE") or "neo4j").strip()
        return cls(uri=uri, user=user, password=password, database=database)


def _chunk_list(items: Sequence[Dict[str, Any]], size: int) -> Iterable[List[Dict[str, Any]]]:
    step = max(1, int(size))
    for i in range(0, len(items), step):
        yield list(items[i : i + step])


def _safe_float(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    return float(val)


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or pd.isna(val):
        return default
    return int(val)


def _ensure_schema_and_indexes(session: Any) -> None:
    statements = (
        "CREATE CONSTRAINT kg_entity_node_id IF NOT EXISTS FOR (n:KGEntity) REQUIRE n.node_id IS UNIQUE",
        "CREATE INDEX kg_entity_symbol IF NOT EXISTS FOR (n:KGEntity) ON (n.primary_symbol)",
        "CREATE INDEX kg_entity_label IF NOT EXISTS FOR (n:KGEntity) ON (n.node_label)",
    )
    for stmt in statements:
        session.run(stmt)


def _sync_nodes(session: Any, nodes_df: pd.DataFrame, batch_size: int) -> int:
    if nodes_df.empty:
        return 0
    rows_by_label: Dict[str, List[Dict[str, Any]]] = {}
    for rec in nodes_df.to_dict("records"):
        neo_label = sanitize_neo4j_label(rec.get("node_label"))
        rows_by_label.setdefault(neo_label, []).append(
            {
                "node_id": str(rec["node_id"]),
                "node_label": str(rec["node_label"]),
                "display_name": str(rec.get("display_name") or ""),
                "normalized_name": str(rec.get("normalized_name") or ""),
                "primary_symbol": str(rec.get("primary_symbol") or ""),
                "board_group": str(rec.get("board_group") or "NONE"),
                "current_position": str(rec.get("current_position") or ""),
                "is_current_leader": bool(rec.get("is_current_leader", False)),
                "is_shareholder_1pct": bool(rec.get("is_shareholder_1pct", False)),
                "is_hairball_leaf": bool(rec.get("is_hairball_leaf", False)),
                "banks_connected_count": _safe_int(rec.get("banks_connected_count"), 1),
                "tx_count": _safe_int(rec.get("tx_count"), 0),
                "first_year": _safe_int(rec.get("first_year"), 2025),
                "last_year": _safe_int(rec.get("last_year"), 2025),
            }
        )

    total = 0
    for neo_label, label_rows in rows_by_label.items():
        cypher = (
            f"UNWIND $rows AS row "
            f"MERGE (n:KGEntity {{node_id: row.node_id}}) "
            f"SET n:{neo_label}, "
            f"n.node_label = row.node_label, "
            f"n.display_name = row.display_name, "
            f"n.normalized_name = row.normalized_name, "
            f"n.primary_symbol = row.primary_symbol, "
            f"n.board_group = row.board_group, "
            f"n.current_position = row.current_position, "
            f"n.is_current_leader = row.is_current_leader, "
            f"n.is_shareholder_1pct = row.is_shareholder_1pct, "
            f"n.is_hairball_leaf = row.is_hairball_leaf, "
            f"n.banks_connected_count = row.banks_connected_count, "
            f"n.tx_count = row.tx_count, "
            f"n.first_year = row.first_year, "
            f"n.last_year = row.last_year"
        )
        for batch in _chunk_list(label_rows, batch_size):
            session.run(cypher, rows=batch)
            total += len(batch)
    return total


def _sync_edges(session: Any, edges_df: pd.DataFrame, batch_size: int) -> int:
    if edges_df.empty:
        return 0
    rows: List[Dict[str, Any]] = []
    for rec in edges_df.to_dict("records"):
        etype = sanitize_neo4j_edge_type(rec.get("edge_type"))
        rows.append(
            {
                "edge_id": str(rec["edge_id"]),
                "source_id": str(rec["source_id"]),
                "target_id": str(rec["target_id"]),
                "edge_type": etype,
                "bank_symbol": str(rec.get("bank_symbol") or ""),
                "relationship_label": str(rec.get("relationship_label") or ""),
                "ownership_pct_latest": _safe_float(rec.get("ownership_pct_latest")),
                "shares_latest": _safe_float(rec.get("shares_latest")),
                "weight": float(rec.get("weight") or 1.0),
                "valid_from_year": _safe_int(rec.get("valid_from_year"), 2025),
                "valid_to_year": _safe_int(rec.get("valid_to_year"), 2025),
            }
        )

    cypher = (
        "UNWIND $rows AS row "
        "MATCH (s:KGEntity {node_id: row.source_id}) "
        "MATCH (t:KGEntity {node_id: row.target_id}) "
        "MERGE (s)-[r:LINK {edge_id: row.edge_id}]->(t) "
        "SET r.edge_type = row.edge_type, "
        "r.bank_symbol = row.bank_symbol, "
        "r.relationship_label = row.relationship_label, "
        "r.ownership_pct_latest = row.ownership_pct_latest, "
        "r.shares_latest = row.shares_latest, "
        "r.weight = row.weight, "
        "r.valid_from_year = row.valid_from_year, "
        "r.valid_to_year = row.valid_to_year"
    )
    total = 0
    for batch in _chunk_list(rows, batch_size):
        session.run(cypher, rows=batch)
        total += len(batch)
    return total


def _run_gds_algorithms(session: Any) -> Dict[str, Any]:
    for gname in ("da2_banking_kg", "da2_banking_directed"):
        session.run("CALL gds.graph.drop($graph_name, false)", graph_name=gname)

    session.run(
        "CALL gds.graph.project('da2_banking_kg', 'KGEntity', "
        "{LINK: {orientation: 'UNDIRECTED', properties: 'weight'}})"
    )
    session.run(
        "CALL gds.graph.project('da2_banking_directed', 'KGEntity', "
        "{LINK: {orientation: 'NATURAL', properties: 'weight'}})"
    )

    pr_rows = list(
        session.run(
            "CALL gds.pageRank.stream('da2_banking_kg', "
            "{maxIterations: 30, dampingFactor: 0.85, relationshipWeightProperty: 'weight'}) "
            "YIELD nodeId, score "
            "RETURN gds.util.asNode(nodeId).node_id AS node_id, score"
        )
    )
    bw_rows = list(
        session.run(
            "CALL gds.betweenness.stream('da2_banking_kg') "
            "YIELD nodeId, score "
            "RETURN gds.util.asNode(nodeId).node_id AS node_id, score"
        )
    )
    leiden_rows = list(
        session.run(
            "CALL gds.leiden.stream('da2_banking_kg', "
            "{relationshipWeightProperty: 'weight', randomSeed: 42}) "
            "YIELD nodeId, communityId "
            "RETURN gds.util.asNode(nodeId).node_id AS node_id, communityId"
        )
    )
    scc_rows = list(
        session.run(
            "CALL gds.scc.stream('da2_banking_directed') "
            "YIELD nodeId, componentId "
            "RETURN gds.util.asNode(nodeId).node_id AS node_id, componentId"
        )
    )
    cycle_rows = list(
        session.run(
            "MATCH p = (a:KGEntity)-[:LINK*2..4]->(a) "
            "WHERE NOT a:Regulator "
            "AND ALL(rel IN relationships(p) WHERE rel.edge_type IN ['OWNS_1PCT', 'HOLDS_SHARES', 'SUBSIDIARY_OF']) "
            "RETURN DISTINCT a.node_id AS anchor_id, [n IN nodes(p) | n.node_id] AS cycle_nodes LIMIT 200"
        )
    )

    for gname in ("da2_banking_kg", "da2_banking_directed"):
        session.run("CALL gds.graph.drop($graph_name, false)", graph_name=gname)

    return {
        "pagerank": {str(r["node_id"]): float(r["score"]) for r in pr_rows if r.get("node_id")},
        "betweenness": {str(r["node_id"]): float(r["score"]) for r in bw_rows if r.get("node_id")},
        "leiden": {str(r["node_id"]): int(r["communityId"]) for r in leiden_rows if r.get("node_id")},
        "scc": {str(r["node_id"]): int(r["componentId"]) for r in scc_rows if r.get("node_id")},
        "cycles": {
            str(r["anchor_id"]): [str(x) for x in (r.get("cycle_nodes") or [])]
            for r in cycle_rows
            if r.get("anchor_id")
        },
    }


def _apply_gds_write_back(
    nodes_df: pd.DataFrame,
    edges_df: pd.DataFrame,
    bank_metrics_df: pd.DataFrame,
    cross_df: pd.DataFrame,
    gds_metrics: Dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    nodes_out = nodes_df.copy()
    bm_out = bank_metrics_df.copy()
    cross_out = cross_df.copy()

    pr = gds_metrics["pagerank"]
    bw = gds_metrics["betweenness"]
    leiden = gds_metrics["leiden"]
    scc = gds_metrics["scc"]
    cycles = gds_metrics["cycles"]

    if not nodes_out.empty:
        nodes_out["pagerank_score"] = nodes_out["node_id"].map(lambda x: round(float(pr.get(x, 0.0)), 8))
        nodes_out["betweenness_score"] = nodes_out["node_id"].map(lambda x: round(float(bw.get(x, 0.0)), 8))
        nodes_out["leiden_community_id"] = nodes_out["node_id"].map(lambda x: int(leiden.get(x, 0)))
        nodes_out["scc_component_id"] = nodes_out["node_id"].map(lambda x: int(scc.get(x, 0)))
        nodes_out["metrics_engine"] = "NEO4J_GDS"

    node_pr = dict(zip(nodes_out["node_id"], nodes_out["pagerank_score"])) if not nodes_out.empty else {}
    node_name = dict(zip(nodes_out["node_id"], nodes_out["display_name"])) if not nodes_out.empty else {}
    node_comm = dict(zip(nodes_out["node_id"], nodes_out["leiden_community_id"])) if not nodes_out.empty else {}

    if not bm_out.empty:
        for idx, row in bm_out.iterrows():
            sym = row["symbol"]
            if not edges_df.empty:
                sub_e = edges_df[edges_df["bank_symbol"] == sym]
                nids = set(sub_e["source_id"]).union(set(sub_e["target_id"]))
                if nids:
                    best_nid = max(nids, key=lambda x: node_pr.get(x, 0.0))
                    bm_out.at[idx, "max_pagerank_node_id"] = best_nid
                    bm_out.at[idx, "max_pagerank_name"] = node_name.get(best_nid, sym)
            bm_out.at[idx, "top_community_id"] = int(node_comm.get(f"BANK:{sym}", 0))
            bm_out.at[idx, "metrics_engine"] = "NEO4J_GDS"

    if not cross_out.empty:
        cross_out["betweenness_score"] = cross_out["entity_node_id"].map(
            lambda x: round(float(bw.get(x, 0.0)), 8)
        )
        cross_out["scc_component_id"] = cross_out["entity_node_id"].map(lambda x: int(scc.get(x, 0)))
        cross_out["is_cycle"] = cross_out["entity_node_id"].map(lambda x: x in cycles)
        cross_out["cycle_path_json"] = cross_out["entity_node_id"].map(
            lambda x: json.dumps(cycles.get(x, []))
        )
        cross_out = cross_out.sort_values(
            ["banks_count", "betweenness_score"], ascending=[False, False]
        ).reset_index(drop=True)

    return nodes_out, bm_out, cross_out


def sync_neo4j_gds_and_write_back(
    config: Optional[Neo4jSyncConfig] = None,
    duckdb_path: Path = DUCKDB_LAKEHOUSE_PATH,
    driver: Any = None,
) -> Dict[str, Any]:
    """Push Gold KG to Neo4j 5, execute 4 GDS algorithms in RAM, and atomically write back."""
    cfg = config or Neo4jSyncConfig.from_env()
    nodes_df = pd.read_parquet(GOLD_KG_NODES_PARQUET)
    edges_df = pd.read_parquet(GOLD_KG_EDGES_PARQUET)
    bm_df = pd.read_parquet(GOLD_KG_BANK_METRICS_PARQUET)
    cross_df = pd.read_parquet(GOLD_KG_CROSS_OWNERSHIP_PARQUET)
    comp_df = pd.read_parquet(GOLD_KG_TCTD_COMPLIANCE_PARQUET)

    owned_driver = False
    active_driver = driver
    if active_driver is None:
        from neo4j import GraphDatabase

        active_driver = GraphDatabase.driver(cfg.uri, auth=(cfg.user, cfg.password))
        owned_driver = True

    try:
        with active_driver.session(database=cfg.database) as session:
            _ensure_schema_and_indexes(session)
            nodes_synced = _sync_nodes(session, nodes_df, cfg.batch_size)
            edges_synced = _sync_edges(session, edges_df, cfg.batch_size)
            gds_metrics = _run_gds_algorithms(session)
    finally:
        if owned_driver and active_driver is not None:
            active_driver.close()

    nodes_out, bm_out, cross_out = _apply_gds_write_back(nodes_df, edges_df, bm_df, cross_df, gds_metrics)

    _write_parquet_atomic(nodes_out, GOLD_KG_NODES_PARQUET)
    _write_parquet_atomic(edges_df, GOLD_KG_EDGES_PARQUET)
    _write_parquet_atomic(bm_out, GOLD_KG_BANK_METRICS_PARQUET)
    _write_parquet_atomic(cross_out, GOLD_KG_CROSS_OWNERSHIP_PARQUET)
    _write_parquet_atomic(comp_df, GOLD_KG_TCTD_COMPLIANCE_PARQUET)
    register_kg_duckdb_views(
        duckdb_path,
        parquet_overrides={
            "kg_nodes": GOLD_KG_NODES_PARQUET,
            "kg_edges": GOLD_KG_EDGES_PARQUET,
            "kg_bank_metrics": GOLD_KG_BANK_METRICS_PARQUET,
            "kg_cross_ownership": GOLD_KG_CROSS_OWNERSHIP_PARQUET,
            "kg_tctd_compliance": GOLD_KG_TCTD_COMPLIANCE_PARQUET,
        },
    )

    return {
        "metrics_engine": "NEO4J_GDS",
        "nodes_synced": nodes_synced,
        "edges_synced": edges_synced,
        "cycles_detected": len(gds_metrics["cycles"]),
    }
