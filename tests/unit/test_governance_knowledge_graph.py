"""TDD Unit Tests for SPEC_25 Hybrid Knowledge Graph Builder (kg-builder).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import json
import math
import pandas as pd

from src.layer3_gold_analytics.knowledge_graph.entity_resolver import (
    is_state_or_regulator,
    normalize_enterprise_name,
    normalize_person_name,
    resolve_entities,
)
from src.layer3_gold_analytics.knowledge_graph.graph_builder import (
    GovernanceGraphBuilder,
    compute_fallback_networkx_metrics,
    compute_tctd_2024_compliance,
)


def _sample_tables() -> dict[str, pd.DataFrame]:
    banks = pd.DataFrame([
        {"ticker": "VCB", "brand_name": "Vietcombank"},
        {"ticker": "TCB", "brand_name": "Techcombank"},
        {"ticker": "MSB", "brand_name": "MSB"},
        {"ticker": "EIB", "brand_name": "Eximbank"},
        {"ticker": "VPB", "brand_name": "VPBank"},
        {"ticker": "HDB", "brand_name": "HDBank"},
        {"ticker": "BID", "brand_name": "BIDV"},
    ])
    insiders = pd.DataFrame([
        {
            "symbol": "VCB", "fiscal_year": 2025, "report_period": "FY",
            "person_key": "P_VCB_1", "full_name": "Ông Nguyễn Văn Hùng",
            "birth_year": 1975.0, "id_masked": "", "position": "Thành viên HĐQT",
            "board_group": "HDQT", "shares_end": 100000.0, "ownership_pct_end": 0.02,
        },
        {
            "symbol": "TCB", "fiscal_year": 2025, "report_period": "FY",
            "person_key": "P_TCB_1", "full_name": "Nguyễn Văn Hùng",
            "birth_year": 1982.0, "id_masked": "", "position": "Thành viên BKS",
            "board_group": "BKS", "shares_end": 50000.0, "ownership_pct_end": 0.01,
        },
        {
            "symbol": "EIB", "fiscal_year": 2024, "report_period": "FY",
            "person_key": "P_EIB_1", "full_name": "Trần Minh Quang",
            "birth_year": 1978.0, "id_masked": "", "position": "Thành viên HĐQT",
            "board_group": "HDQT", "shares_end": 10000.0, "ownership_pct_end": 0.01,
        },
        {
            "symbol": "HDB", "fiscal_year": 2025, "report_period": "FY",
            "person_key": "P_HDB_1", "full_name": "Trần Minh Quang",
            "birth_year": 1978.0, "id_masked": "", "position": "Phó Tổng Giám đốc",
            "board_group": "BDH", "shares_end": 20000.0, "ownership_pct_end": 0.02,
        },
    ])
    leadership = pd.DataFrame([
        {
            "symbol": "EIB", "ceo_code": "CAFEF_9991", "full_name": "Trần Minh Quang",
            "position": "Thành viên HĐQT", "board_group": "HDQT", "is_current": True,
        },
        {
            "symbol": "HDB", "ceo_code": "CAFEF_9991", "full_name": "Trần Minh Quang",
            "position": "Phó Tổng Giám đốc", "board_group": "BDH", "is_current": True,
        },
    ])
    related = pd.DataFrame([
        # Zero-share pure family leaf -> is_hairball_leaf=True
        {
            "symbol": "VCB", "fiscal_year": 2025, "insider_name": "Nguyễn Văn Hùng",
            "related_entity_name": "Nguyễn Thị Lan", "entity_type": "PERSON",
            "relationship": "Vợ", "related_position_org": "",
            "shares_end": 0.0, "ownership_pct_end": 0.0, "id_masked": "",
        },
        # Relative holding > 0 shares -> is_hairball_leaf=False
        {
            "symbol": "VCB", "fiscal_year": 2025, "insider_name": "Nguyễn Văn Hùng",
            "related_entity_name": "Nguyễn Minh Quân", "entity_type": "PERSON",
            "relationship": "Con", "related_position_org": "",
            "shares_end": 25000.0, "ownership_pct_end": 0.005, "id_masked": "",
        },
        # Relative holding a position at an ENTERPRISE -> is_hairball_leaf=False
        {
            "symbol": "TCB", "fiscal_year": 2025, "insider_name": "Nguyễn Văn Hùng",
            "related_entity_name": "Lê Thu Hà", "entity_type": "PERSON",
            "relationship": "Vợ", "related_position_org": "Giám đốc tại CTCP Alpha Tech",
            "shares_end": None, "ownership_pct_end": None, "id_masked": "",
        },
        # Enterprise aliases
        {
            "symbol": "MSB", "fiscal_year": 2025, "insider_name": "Trần Anh Tuấn",
            "related_entity_name": "CTCP ROX Key Holdings", "entity_type": "ENTERPRISE",
            "relationship": "Tổ chức liên quan", "related_position_org": "Chủ tịch HĐQT",
            "shares_end": 48600000.0, "ownership_pct_end": 2.43, "id_masked": "",
        },
        {
            "symbol": "VCB", "fiscal_year": 2024, "insider_name": "Nguyễn Văn Hùng",
            "related_entity_name": "Ngân hàng Nhà nước Việt Nam (SBV)", "entity_type": "ENTERPRISE",
            "relationship": "Cơ quan đại diện vốn Nhà nước", "related_position_org": "",
            "shares_end": None, "ownership_pct_end": 74.8, "id_masked": "",
        },
        {
            "symbol": "BID", "fiscal_year": 2025, "insider_name": "Phan Đức Tú",
            "related_entity_name": "Ngân hàng Nhà nước", "entity_type": "ENTERPRISE",
            "relationship": "Đại diện vốn Nhà nước", "related_position_org": "",
            "shares_end": None, "ownership_pct_end": 80.99, "id_masked": "",
        },
        {
            "symbol": "EIB", "fiscal_year": 2024, "insider_name": "Trần Minh Quang",
            "related_entity_name": "Sumitomo Mitsui Banking Corporation", "entity_type": "ENTERPRISE",
            "relationship": "Đối tác chiến lược", "related_position_org": "",
            "shares_end": None, "ownership_pct_end": 15.0, "id_masked": "",
        },
        {
            "symbol": "VPB", "fiscal_year": 2025, "insider_name": "Ngô Chí Dũng",
            "related_entity_name": "Sumitomo Mitsui Banking Corporation (SMBC)", "entity_type": "ENTERPRISE",
            "relationship": "Cổ đông chiến lược", "related_position_org": "",
            "shares_end": None, "ownership_pct_end": 15.0, "id_masked": "",
        },
    ])
    ownership_1pct = pd.DataFrame([
        {
            "symbol": "MSB", "as_of_date": "2024-07-26", "shareholder_key": "SH_ROX",
            "shareholder_code": "", "shareholder_name": "Công ty Cổ phần ROX Key Holdings",
            "entity_type": "ORGANIZATION", "shares_direct": 48600000.0, "pct_direct": 2.43,
            "shares_related": 0.0, "pct_related": 0.0, "shares_total_group": 48600000.0, "pct_total_group": 2.43,
            "source_url": "https://vietnambiz.vn/rox.htm", "source_name": "vietnambiz",
        },
        {
            "symbol": "BID", "as_of_date": "2025-12-31", "shareholder_key": "SH_SBV",
            "shareholder_code": "", "shareholder_name": "Ngân hàng Nhà nước Việt Nam",
            "entity_type": "ORGANIZATION", "shares_direct": 4000000000.0, "pct_direct": 80.99,
            "shares_related": 0.0, "pct_related": 0.0, "shares_total_group": 4000000000.0, "pct_total_group": 80.99,
            "source_url": "https://cafef.vn/bid.chn", "source_name": "CAFEF_COCAU_SOHUU",
        },
        {
            "symbol": "VCB", "as_of_date": "2025-12-31", "shareholder_key": "SH_IND_WARN",
            "shareholder_code": "", "shareholder_name": "Cá nhân A",
            "entity_type": "INDIVIDUAL", "shares_direct": 1000.0, "pct_direct": 4.6,
            "shares_related": 0.0, "pct_related": 0.0, "shares_total_group": 1000.0, "pct_total_group": 4.6,
            "source_url": "https://cafef.vn/vcb_warn.chn", "source_name": "CAFEF",
        },
        {
            "symbol": "TCB", "as_of_date": "2025-12-31", "shareholder_key": "SH_IND_BREACH",
            "shareholder_code": "", "shareholder_name": "Cá nhân B",
            "entity_type": "INDIVIDUAL", "shares_direct": 1000.0, "pct_direct": 5.2,
            "shares_related": 0.0, "pct_related": 0.0, "shares_total_group": 1000.0, "pct_total_group": 5.2,
            "source_url": "https://cafef.vn/tcb_b.chn", "source_name": "CAFEF",
        },
        {
            "symbol": "HDB", "as_of_date": "2025-12-31", "shareholder_key": "SH_ORG_BREACH",
            "shareholder_code": "", "shareholder_name": "Tổ chức C",
            "entity_type": "ORGANIZATION", "shares_direct": 1000.0, "pct_direct": 10.5,
            "shares_related": 0.0, "pct_related": 0.0, "shares_total_group": 1000.0, "pct_total_group": 10.5,
            "source_url": "https://cafef.vn/hdb_c.chn", "source_name": "CAFEF",
        },
        {
            "symbol": "MSB", "as_of_date": "2025-12-31", "shareholder_key": "SH_GRP_BREACH",
            "shareholder_code": "", "shareholder_name": "Tổ chức D",
            "entity_type": "ORGANIZATION", "shares_direct": 1000.0, "pct_direct": 8.0,
            "shares_related": 1000.0, "pct_related": 7.5, "shares_total_group": 2000.0, "pct_total_group": 15.5,
            "source_url": "https://cafef.vn/msb_d.chn", "source_name": "CAFEF",
        },
    ])
    transactions = pd.DataFrame([
        {
            "symbol": "VCB", "fiscal_year": 2025, "trader_name": "Ông Nguyễn Văn Hùng",
            "related_to": "", "relationship": "Người nội bộ",
            "shares_before": 90000.0, "shares_after": 100000.0, "ownership_pct_after": 0.02,
            "transaction_date": "2025-05-10", "reason": "Mua",
        },
        {
            "symbol": "VCB", "fiscal_year": 2025, "trader_name": "Nguyễn Văn Hùng",
            "related_to": "", "relationship": "Người nội bộ",
            "shares_before": 100000.0, "shares_after": 120000.0, "ownership_pct_after": 0.024,
            "transaction_date": "2025-08-15", "reason": "Mua thêm",
        },
    ])
    subsidiaries = pd.DataFrame([
        {"symbol": "VCB", "company_name": "Công ty TNHH Chứng khoán Ngân hàng Ngoại thương Việt Nam", "relation_type": "SUBSIDIARY", "ownership_pct": 100.0},
    ])
    dim_ownership = pd.DataFrame([
        {"symbol": "VCB", "shareholder_code": "CAFEF_SBV", "shareholder_name": "Ngân hàng Nhà nước Việt Nam", "shares_held": 1000.0, "ownership_pct": 74.8, "updated_date": "2025-12-31"},
    ])
    return {
        "banks": banks,
        "insiders": insiders,
        "leadership": leadership,
        "related": related,
        "ownership_1pct": ownership_1pct,
        "transactions": transactions,
        "subsidiaries": subsidiaries,
        "dim_ownership": dim_ownership,
    }


def test_enterprise_alias_normalization_and_sbv_smbc_rox_merge():
    assert normalize_enterprise_name("Công ty Cổ phần ROX Key Holdings") == "ctcp rox key holdings"
    assert normalize_enterprise_name("CTCP ROX Key Holdings") == "ctcp rox key holdings"
    assert normalize_person_name("Ông Nguyễn Văn Hùng") == "nguyễn văn hùng"
    assert is_state_or_regulator("Ngân hàng Nhà nước Việt Nam (SBV)") is True
    assert is_state_or_regulator("SCIC") is True

    tables = _sample_tables()
    res = resolve_entities(tables)

    sbv_ids = {
        res.resolve_org("Ngân hàng Nhà nước"),
        res.resolve_org("Ngân hàng Nhà nước Việt Nam"),
        res.resolve_org("Ngân hàng Nhà nước Việt Nam (SBV)"),
    }
    assert sbv_ids == {"REGULATOR:SBV"}

    smbc_ids = {
        res.resolve_org("Sumitomo Mitsui Banking Corporation"),
        res.resolve_org("Sumitomo Mitsui Banking Corporation (SMBC)"),
    }
    assert smbc_ids == {"ORG:SMBC_GLOBAL"}

    rox_ids = {
        res.resolve_org("CTCP ROX Key Holdings"),
        res.resolve_org("Công ty Cổ phần ROX Key Holdings"),
    }
    assert len(rox_ids) == 1
    assert next(iter(rox_ids)).startswith("ORG:")


def test_anti_false_bridge_blocks_blind_vietnamese_name_merge_but_merges_with_code():
    tables = _sample_tables()
    builder = GovernanceGraphBuilder(**tables)
    nodes_df, edges_df, *_ = builder.build_all()

    hung_nodes = nodes_df[nodes_df["normalized_name"] == "nguyễn văn hùng"]
    assert len(hung_nodes) == 2
    assert set(hung_nodes["primary_symbol"]) == {"VCB", "TCB"}
    assert (hung_nodes["banks_connected_count"] == 1).all()

    quang_nodes = nodes_df[nodes_df["normalized_name"] == "trần minh quang"]
    assert len(quang_nodes) == 1
    assert quang_nodes.iloc[0]["primary_symbol"] == "MULTI"
    assert quang_nodes.iloc[0]["banks_connected_count"] == 2
    assert "EIB" in set(edges_df[edges_df["source_id"] == quang_nodes.iloc[0]["node_id"]]["bank_symbol"])
    assert "HDB" in set(edges_df[edges_df["source_id"] == quang_nodes.iloc[0]["node_id"]]["bank_symbol"])


def test_anti_hairball_leaf_flag_precision():
    tables = _sample_tables()
    builder = GovernanceGraphBuilder(**tables)
    nodes_df, _, *_ = builder.build_all()

    by_name = nodes_df.set_index("normalized_name")
    assert bool(by_name.loc["nguyễn thị lan", "is_hairball_leaf"]) is True
    assert bool(by_name.loc["nguyễn minh quân", "is_hairball_leaf"]) is False
    assert bool(by_name.loc["lê thu hà", "is_hairball_leaf"]) is False


def test_tctd_2024_compliance_thresholds_and_state_exemptions():
    tables = _sample_tables()
    res = resolve_entities(tables)
    comp = compute_tctd_2024_compliance(tables["ownership_1pct"], res)
    by_name = comp.set_index("shareholder_name")

    assert by_name.loc["Công ty Cổ phần ROX Key Holdings", "alert_level"] == "DISCLOSURE_1PCT"
    assert by_name.loc["Cá nhân A", "alert_level"] == "WARNING_NEAR_LIMIT"
    assert by_name.loc["Cá nhân B", "alert_level"] == "BREACH_REVIEW"
    assert by_name.loc["Tổ chức C", "alert_level"] == "BREACH_REVIEW"
    assert by_name.loc["Tổ chức D", "alert_level"] == "BREACH_REVIEW"
    assert by_name.loc["Tổ chức D", "threshold_applied"] == "15%"
    assert by_name.loc["Ngân hàng Nhà nước Việt Nam", "alert_level"] == "BREACH_EXEMPT_STATE"
    assert bool(by_name.loc["Ngân hàng Nhà nước Việt Nam", "is_state_or_strategic_exempt"]) is True


def test_transaction_overlay_and_time_slicing_metadata():
    tables = _sample_tables()
    builder = GovernanceGraphBuilder(**tables)
    nodes_df, edges_df, *_ = builder.build_all()

    vcb_hung = nodes_df[
        (nodes_df["normalized_name"] == "nguyễn văn hùng") & (nodes_df["primary_symbol"] == "VCB")
    ].iloc[0]
    assert int(vcb_hung["tx_count"]) == 2
    assert math.isclose(float(vcb_hung["tx_net_shares"]), 30000.0)
    assert vcb_hung["tx_latest_date"] == "2025-08-15"

    assert {"valid_from_year", "valid_to_year", "years_json"}.issubset(edges_df.columns)
    for yj in edges_df["years_json"]:
        yrs = json.loads(yj)
        assert isinstance(yrs, list) and len(yrs) >= 1


def test_networkx_fallback_metrics_and_cross_bank_bridges():
    tables = _sample_tables()
    builder = GovernanceGraphBuilder(**tables)
    nodes_df, edges_df, bank_metrics_df, cross_df, _ = builder.build_all()
    nodes_df, bank_metrics_df, cross_df = compute_fallback_networkx_metrics(
        nodes_df, edges_df, bank_metrics_df, cross_df
    )

    assert (nodes_df["metrics_engine"] == "PYTHON_NETWORKX").all()
    assert nodes_df["pagerank_score"].notna().all() and (nodes_df["pagerank_score"] > 0).all()
    assert nodes_df["betweenness_score"].notna().all()
    assert nodes_df["leiden_community_id"].notna().all()
    assert "ORG:SMBC_GLOBAL" in set(cross_df["entity_node_id"])
    smbc_row = cross_df[cross_df["entity_node_id"] == "ORG:SMBC_GLOBAL"].iloc[0]
    assert int(smbc_row["banks_count"]) == 2
    assert set(json.loads(smbc_row["banks_json"])) == {"EIB", "VPB"}
