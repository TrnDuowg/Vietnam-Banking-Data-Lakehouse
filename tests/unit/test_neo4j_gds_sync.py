"""Unit tests for Neo4j 5 + GDS Hybrid Graph Sync & Write-Back (SPEC_25 Slice 2).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

import duckdb
import pandas as pd
import pytest

from src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync import (
    ALLOWED_NODE_LABELS,
    ALLOWED_EDGE_TYPES,
    Neo4jSyncConfig,
    sanitize_neo4j_label,
    sync_neo4j_gds_and_write_back,
)


def _sample_kg_frames() -> Dict[str, pd.DataFrame]:
    nodes = pd.DataFrame(
        [
            {
                "node_id": "BANK:VCB",
                "node_label": "BANK",
                "display_name": "VCB — Vietcombank",
                "normalized_name": "vcb",
                "primary_symbol": "VCB",
                "board_group": "NONE",
                "current_position": "",
                "is_current_leader": False,
                "is_shareholder_1pct": False,
                "is_hairball_leaf": False,
                "banks_connected_count": 1,
                "tx_count": 0,
                "tx_net_shares": 0.0,
                "tx_latest_date": "",
                "pagerank_score": 0.0,
                "betweenness_score": 0.0,
                "leiden_community_id": 0,
                "scc_component_id": 0,
                "first_year": 2010,
                "last_year": 2026,
                "metrics_engine": "PYTHON_NETWORKX",
                "id_masked": "",
                "_built_at": "2026-12-03T00:00:00Z",
            },
            {
                "node_id": "ORG:ALPHA_CROSS",
                "node_label": "ENTERPRISE",
                "display_name": "CTCP Alpha Cross",
                "normalized_name": "ctcp alpha cross",
                "primary_symbol": "MULTI",
                "board_group": "NONE",
                "current_position": "",
                "is_current_leader": False,
                "is_shareholder_1pct": True,
                "is_hairball_leaf": False,
                "banks_connected_count": 2,
                "tx_count": 0,
                "tx_net_shares": 0.0,
                "tx_latest_date": "",
                "pagerank_score": 0.0,
                "betweenness_score": 0.0,
                "leiden_community_id": 0,
                "scc_component_id": 0,
                "first_year": 2022,
                "last_year": 2026,
                "metrics_engine": "PYTHON_NETWORKX",
                "id_masked": "",
                "_built_at": "2026-12-03T00:00:00Z",
            },
        ]
    )
    edges = pd.DataFrame(
        [
            {
                "edge_id": "E:001",
                "source_id": "ORG:ALPHA_CROSS",
                "target_id": "BANK:VCB",
                "edge_type": "OWNS_1PCT",
                "bank_symbol": "VCB",
                "relationship_label": "Cổ đông >= 1%",
                "shares_latest": 1000000.0,
                "ownership_pct_latest": 4.2,
                "weight": 4.2,
                "valid_from_year": 2024,
                "valid_to_year": 2026,
                "years_json": "[2024, 2025, 2026]",
                "source_table": "gold.ownership_1pct_disclosures",
                "source_url": "https://example.com/vcb",
            }
        ]
    )
    bank_metrics = pd.DataFrame(
        [
            {
                "symbol": "VCB",
                "fiscal_year": "ALL",
                "total_nodes": 2,
                "core_nodes": 2,
                "hidden_family_nodes": 0,
                "total_edges": 1,
                "insiders_count": 0,
                "shareholders_1pct_count": 1,
                "subsidiaries_count": 0,
                "cross_bank_bridges_count": 1,
                "top_community_id": 0,
                "max_pagerank_node_id": "BANK:VCB",
                "max_pagerank_name": "VCB",
                "tctd_alert_count": 0,
                "insider_tx_count": 0,
                "metrics_engine": "PYTHON_NETWORKX",
            }
        ]
    )
    cross = pd.DataFrame(
        [
            {
                "entity_node_id": "ORG:ALPHA_CROSS",
                "display_name": "CTCP Alpha Cross",
                "node_label": "ENTERPRISE",
                "bridge_type": "INSTITUTION_MULTI_BANK",
                "banks_count": 2,
                "banks_json": '["VCB", "MBB"]',
                "total_reported_pct_sum": 4.2,
                "scc_component_id": 0,
                "is_cycle": False,
                "cycle_path_json": "[]",
                "betweenness_score": 0.0,
                "confidence_tier": "HIGH_CODE_OR_ORG",
            }
        ]
    )
    return {
        "nodes": nodes,
        "edges": edges,
        "bank_metrics": bank_metrics,
        "cross": cross,
    }


def test_neo4j_config_requires_env_password_without_hardcoded_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.delenv("NEO4J_USER", raising=False)
    with pytest.raises(ValueError, match="NEO4J_PASSWORD"):
        Neo4jSyncConfig.from_env()


def test_neo4j_label_and_edge_type_allowlist_blocks_cypher_injection() -> None:
    assert "BANK" in ALLOWED_NODE_LABELS
    assert "OWNS_1PCT" in ALLOWED_EDGE_TYPES
    assert sanitize_neo4j_label("BANK") == "Bank"
    assert sanitize_neo4j_label("FUND") == "Fund"
    with pytest.raises(ValueError, match="Unsupported Neo4j node_label"):
        sanitize_neo4j_label("Bank) DETACH DELETE n //")


def test_neo4j_gds_sync_parses_streams_uses_parameterized_unwind_and_writes_back_atomically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = _sample_kg_frames()
    nodes_pq = tmp_path / "gold_kg_nodes.parquet"
    edges_pq = tmp_path / "gold_kg_edges.parquet"
    bm_pq = tmp_path / "gold_kg_bank_metrics.parquet"
    cross_pq = tmp_path / "gold_kg_cross_ownership.parquet"
    comp_pq = tmp_path / "gold_kg_tctd_compliance.parquet"
    duck_path = tmp_path / "test_kg.duckdb"

    frames["nodes"].to_parquet(nodes_pq, index=False)
    frames["edges"].to_parquet(edges_pq, index=False)
    frames["bank_metrics"].to_parquet(bm_pq, index=False)
    frames["cross"].to_parquet(cross_pq, index=False)
    pd.DataFrame(
        columns=[
            "symbol", "as_of_date", "shareholder_node_id", "shareholder_name", "entity_type",
            "is_state_or_strategic_exempt", "pct_direct", "pct_related", "pct_total_group",
            "threshold_applied", "alert_level", "source_url", "source_name",
        ]
    ).to_parquet(comp_pq, index=False)

    monkeypatch.setattr("src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync.GOLD_KG_NODES_PARQUET", nodes_pq)
    monkeypatch.setattr("src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync.GOLD_KG_EDGES_PARQUET", edges_pq)
    monkeypatch.setattr("src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync.GOLD_KG_BANK_METRICS_PARQUET", bm_pq)
    monkeypatch.setattr("src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync.GOLD_KG_CROSS_OWNERSHIP_PARQUET", cross_pq)
    monkeypatch.setattr("src.layer3_gold_analytics.knowledge_graph.neo4j_gds_sync.GOLD_KG_TCTD_COMPLIANCE_PARQUET", comp_pq)

    executed_queries: List[tuple[str, Dict[str, Any]]] = []

    class FakeSession:
        def __enter__(self) -> "FakeSession":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def run(self, query: str, parameters: Dict[str, Any] | None = None, **kwargs: Any) -> List[Dict[str, Any]]:
            params = dict(parameters or {})
            params.update(kwargs)
            executed_queries.append((query, params))
            q_low = query.lower()
            if "gds.pagerank.stream" in q_low:
                return [
                    {"node_id": "BANK:VCB", "score": 0.912345},
                    {"node_id": "ORG:ALPHA_CROSS", "score": 0.441122},
                ]
            if "gds.betweenness.stream" in q_low:
                return [
                    {"node_id": "BANK:VCB", "score": 1.25},
                    {"node_id": "ORG:ALPHA_CROSS", "score": 8.75},
                ]
            if "gds.leiden.stream" in q_low:
                return [
                    {"node_id": "BANK:VCB", "communityId": 77},
                    {"node_id": "ORG:ALPHA_CROSS", "communityId": 77},
                ]
            if "gds.scc.stream" in q_low:
                return [
                    {"node_id": "BANK:VCB", "componentId": 12},
                    {"node_id": "ORG:ALPHA_CROSS", "componentId": 12},
                ]
            if "*2..4" in q_low:
                return [
                    {
                        "anchor_id": "ORG:ALPHA_CROSS",
                        "cycle_nodes": ["ORG:ALPHA_CROSS", "BANK:VCB", "ORG:ALPHA_CROSS"],
                    }
                ]
            return []

    mock_driver = MagicMock()
    mock_driver.session.return_value = FakeSession()

    cfg = Neo4jSyncConfig(uri="bolt://localhost:7687", user="neo4j", password="test-only-env-value")
    summary = sync_neo4j_gds_and_write_back(config=cfg, duckdb_path=duck_path, driver=mock_driver)

    assert summary["metrics_engine"] == "NEO4J_GDS"
    assert summary["nodes_synced"] == 2
    assert summary["edges_synced"] == 1
    assert any("UNWIND $rows AS row" in q for q, _ in executed_queries)
    assert all("BANK:VCB" not in q for q, _ in executed_queries), "Entity IDs must travel via $rows params, not string interpolation"

    updated_nodes = pd.read_parquet(nodes_pq)
    assert updated_nodes["metrics_engine"].eq("NEO4J_GDS").all()
    vcb_row = updated_nodes[updated_nodes["node_id"] == "BANK:VCB"].iloc[0]
    assert vcb_row["pagerank_score"] == pytest.approx(0.912345, rel=1e-5)
    assert int(vcb_row["leiden_community_id"]) == 77
    assert int(vcb_row["scc_component_id"]) == 12

    updated_bm = pd.read_parquet(bm_pq)
    assert updated_bm.iloc[0]["metrics_engine"] == "NEO4J_GDS"
    assert int(updated_bm.iloc[0]["top_community_id"]) == 77

    updated_cross = pd.read_parquet(cross_pq)
    assert updated_cross.iloc[0]["betweenness_score"] == pytest.approx(8.75, rel=1e-5)
    assert bool(updated_cross.iloc[0]["is_cycle"]) is True

    con = duckdb.connect(str(duck_path), read_only=True)
    try:
        cnt = con.execute("SELECT COUNT(*) FROM gold.kg_nodes WHERE metrics_engine = 'NEO4J_GDS'").fetchone()[0]
        assert cnt == 2
    finally:
        con.close()
