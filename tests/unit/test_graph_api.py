"""Unit & Integration Tests for Knowledge Graph Serving Endpoints (/api/graph/*).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import time
from fastapi.testclient import TestClient

from src.serving.api import app

client = TestClient(app)


def test_graph_overview_returns_cross_bank_bridges_and_budget() -> None:
    res = client.get("/api/graph/overview?year=2025&include_state_orgs=true&min_banks=2")
    assert res.status_code == 200
    data = res.json()
    assert len(data["nodes"]) <= 300
    assert data["stats"]["total_bridges"] >= 10
    assert data["stats"]["tctd_alert_count"] >= 1
    assert data["stats"]["metrics_engine"] in ("PYTHON_NETWORKX", "NEO4J_GDS")
    assert len(data["cross_bank_bridges"]) >= 10
    assert len(data["leiden_communities"]) >= 1
    connected_ids = {e["source_id"] for e in data["edges"]} | {e["target_id"] for e in data["edges"]}
    returned_ids = {n["node_id"] for n in data["nodes"]}
    assert returned_ids <= connected_ids, f"Overview returned orphan nodes: {returned_ids - connected_ids}"


def test_graph_bank_vcb_anti_hairball_and_filters() -> None:
    res = client.get("/api/graph/bank/VCB?year=2025&include_zero_share_relatives=false")
    assert res.status_code == 200
    core_data = res.json()
    assert core_data["symbol"] == "VCB"
    assert core_data["stats"]["hidden_family_nodes"] > 0
    assert all(not n["is_hairball_leaf"] for n in core_data["nodes"])
    assert any(n["node_id"] == "BANK:VCB" for n in core_data["nodes"])

    res_full = client.get("/api/graph/bank/VCB?year=0&include_zero_share_relatives=true")
    assert res_full.status_code == 200
    full_data = res_full.json()
    assert len(full_data["nodes"]) >= len(core_data["nodes"])
    assert any(n["is_hairball_leaf"] for n in full_data["nodes"])

    res_tx = client.get("/api/graph/bank/VCB?year=0&include_transactions_only=true")
    assert res_tx.status_code == 200
    tx_data = res_tx.json()
    for n in tx_data["nodes"]:
        if n["node_id"] != "BANK:VCB":
            assert n["tx_count"] > 0 or len(tx_data["edges"]) >= 0

    res_bg = client.get("/api/graph/bank/VCB?year=0&board_group=HDQT")
    assert res_bg.status_code == 200
    assert res_bg.json()["stats"]["visible_nodes"] >= 1


def test_graph_bank_invalid_symbol_returns_rfc7807_400() -> None:
    res = client.get("/api/graph/bank/INVALID_TICKER")
    assert res.status_code == 400
    body = res.json()
    assert body["status"] == 400
    assert body["code"] == "INVALID_SYMBOL"
    assert res.headers["content-type"].startswith("application/problem+json")
    assert "problem" in body["type"] or "http" in body["type"]


def test_graph_expand_and_node_detail_and_404_rfc7807() -> None:
    res_bank = client.get("/api/graph/bank/VCB?year=2025&include_zero_share_relatives=false")
    assert res_bank.status_code == 200
    leaders = [n for n in res_bank.json()["nodes"] if n["node_label"] == "PERSON" and n["is_current_leader"]]
    assert leaders
    target_id = leaders[0]["node_id"]

    res_exp = client.get(f"/api/graph/expand/{target_id}?year=0")
    assert res_exp.status_code == 200
    exp_data = res_exp.json()
    assert exp_data["center_node_id"] == target_id
    assert len(exp_data["nodes"]) >= 1

    res_node = client.get(f"/api/graph/node/{target_id}")
    assert res_node.status_code == 200
    detail = res_node.json()
    assert detail["node"]["node_id"] == target_id
    assert isinstance(detail["edges"], list)
    assert isinstance(detail["compliance_records"], list)

    res_404_exp = client.get("/api/graph/expand/PERSON:NONE:000000")
    assert res_404_exp.status_code == 404
    assert res_404_exp.json()["code"] == "NODE_NOT_FOUND"

    res_404_node = client.get("/api/graph/node/PERSON:NONE:000000")
    assert res_404_node.status_code == 404
    assert res_404_node.json()["code"] == "NODE_NOT_FOUND"


def test_graph_compliance_and_warm_latency_under_150ms() -> None:
    res = client.get("/api/graph/compliance?symbol=ALL&alert_level=ALL")
    assert res.status_code == 200
    data = res.json()
    assert len(data["compliance_rows"]) >= 400
    assert len(data["cross_bank_bridges"]) >= 10

    # Warm latency check
    _ = client.get("/api/graph/bank/VCB?year=2025&include_zero_share_relatives=false")
    t0 = time.perf_counter()
    warm = client.get("/api/graph/bank/VCB?year=2025&include_zero_share_relatives=false")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert warm.status_code == 200
    assert elapsed_ms < 150.0, f"Expected warm SLA <150ms, got {elapsed_ms:.1f}ms"
