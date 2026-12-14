"""FastAPI Serving Router for Hybrid Banking Knowledge Graph & TCTD 2024 Compliance (SPEC_25).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import math
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from config.paths import GOLD_KG_EDGES_PARQUET, GOLD_KG_NODES_PARQUET, GOLD_KG_TCTD_COMPLIANCE_PARQUET
from src.serving.components.data_loader import get_duckdb_client
from src.serving.schemas import (
    KgBankGraphResponse,
    KgComplianceResponse,
    KgCrossBridgeItem,
    KgEdgeItem,
    KgExpandResponse,
    KgGraphStats,
    KgInsiderTransactionItem,
    KgLeidenCommunitySummary,
    KgNodeDetailResponse,
    KgNodeItem,
    KgOverviewResponse,
    KgTctdComplianceItem,
    ProblemDetails,
)

router = APIRouter(prefix="/api/graph", tags=["Knowledge Graph"])

ALLOWED_BOARD_GROUPS = frozenset({"ALL", "HDQT", "BKS", "BDH", "CBTT"})

_KG_CACHE_LOCK = threading.Lock()
_KG_BANK_CACHE: Dict[str, Any] = {"sig": None, "nodes_by_id": {}, "edges_by_bank": {}, "tctd_alerts_by_bank": {}}


def _kg_parquet_signature() -> tuple[int, int, int]:
    def _mtime(p: Any) -> int:
        try:
            return int(p.stat().st_mtime_ns)
        except OSError:
            return 0
    return (_mtime(GOLD_KG_NODES_PARQUET), _mtime(GOLD_KG_EDGES_PARQUET), _mtime(GOLD_KG_TCTD_COMPLIANCE_PARQUET))


def _ensure_kg_memory_index(db: Any) -> Dict[str, Any]:
    sig = (_kg_parquet_signature(), str(db.duckdb_path))
    with _KG_CACHE_LOCK:
        if _KG_BANK_CACHE["sig"] == sig and _KG_BANK_CACHE["nodes_by_id"]:
            return _KG_BANK_CACHE

    with db.open_readonly_session() as con:
        all_nodes = _fetch_dicts(con, "SELECT * FROM gold.kg_nodes", [])
        all_edges = _fetch_dicts(con, "SELECT * FROM gold.kg_edges ORDER BY weight DESC", [])
        alert_rows = _fetch_dicts(
            con,
            """
            SELECT symbol, COUNT(*) AS cnt
            FROM gold.kg_tctd_compliance
            WHERE alert_level IN ('WARNING_NEAR_LIMIT', 'BREACH_REVIEW')
            GROUP BY symbol
            """,
            [],
        )

    nodes_by_id = {str(r["node_id"]): r for r in all_nodes}
    edges_by_bank: Dict[str, List[Dict[str, Any]]] = {}
    for er in all_edges:
        edges_by_bank.setdefault(str(er.get("bank_symbol") or ""), []).append(er)
    tctd_alerts_by_bank = {str(r["symbol"]): _safe_int(r["cnt"], 0) for r in alert_rows}

    with _KG_CACHE_LOCK:
        _KG_BANK_CACHE["sig"] = sig
        _KG_BANK_CACHE["nodes_by_id"] = nodes_by_id
        _KG_BANK_CACHE["edges_by_bank"] = edges_by_bank
        _KG_BANK_CACHE["tctd_alerts_by_bank"] = tctd_alerts_by_bank
        return _KG_BANK_CACHE


def _safe_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None:
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f):
        return default
    return f


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None:
        return default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _problem_error(
    request: Request,
    status_code: int,
    title: str,
    detail: str,
    code: str,
) -> JSONResponse:
    problem = ProblemDetails(
        type=f"https://httpstatuses.com/{status_code}",
        title=title,
        status=status_code,
        detail=detail,
        instance=request.url.path,
        code=code,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    return JSONResponse(
        status_code=status_code,
        content=problem.model_dump(exclude_none=True),
        media_type="application/problem+json",
    )


def _row_to_node(row: Dict[str, Any]) -> KgNodeItem:
    return KgNodeItem(
        node_id=str(row["node_id"]),
        node_label=str(row["node_label"]),
        display_name=str(row.get("display_name") or ""),
        normalized_name=str(row.get("normalized_name") or ""),
        primary_symbol=str(row.get("primary_symbol") or ""),
        board_group=str(row.get("board_group") or "NONE"),
        current_position=str(row.get("current_position") or ""),
        is_current_leader=bool(row.get("is_current_leader", False)),
        is_shareholder_1pct=bool(row.get("is_shareholder_1pct", False)),
        is_hairball_leaf=bool(row.get("is_hairball_leaf", False)),
        banks_connected_count=_safe_int(row.get("banks_connected_count"), 1),
        tx_count=_safe_int(row.get("tx_count"), 0),
        tx_net_shares=float(_safe_float(row.get("tx_net_shares"), 0.0) or 0.0),
        tx_latest_date=str(row.get("tx_latest_date") or ""),
        pagerank_score=float(_safe_float(row.get("pagerank_score"), 0.0) or 0.0),
        betweenness_score=float(_safe_float(row.get("betweenness_score"), 0.0) or 0.0),
        leiden_community_id=_safe_int(row.get("leiden_community_id"), 0),
        scc_component_id=_safe_int(row.get("scc_component_id"), 0),
        first_year=_safe_int(row.get("first_year"), 2025),
        last_year=_safe_int(row.get("last_year"), 2025),
        metrics_engine=str(row.get("metrics_engine") or "PYTHON_NETWORKX"),
    )


def _row_to_edge(row: Dict[str, Any]) -> KgEdgeItem:
    return KgEdgeItem(
        edge_id=str(row["edge_id"]),
        source_id=str(row["source_id"]),
        target_id=str(row["target_id"]),
        edge_type=str(row["edge_type"]),
        bank_symbol=str(row.get("bank_symbol") or ""),
        relationship_label=str(row.get("relationship_label") or ""),
        shares_latest=_safe_float(row.get("shares_latest")),
        ownership_pct_latest=_safe_float(row.get("ownership_pct_latest")),
        weight=float(_safe_float(row.get("weight"), 1.0) or 1.0),
        valid_from_year=_safe_int(row.get("valid_from_year"), 2025),
        valid_to_year=_safe_int(row.get("valid_to_year"), 2025),
        years_json=str(row.get("years_json") or "[]"),
        source_table=str(row.get("source_table") or ""),
        source_url=str(row.get("source_url") or ""),
    )


def _row_to_bridge(row: Dict[str, Any]) -> KgCrossBridgeItem:
    return KgCrossBridgeItem(
        entity_node_id=str(row["entity_node_id"]),
        display_name=str(row.get("display_name") or ""),
        node_label=str(row.get("node_label") or ""),
        bridge_type=str(row.get("bridge_type") or ""),
        banks_count=_safe_int(row.get("banks_count"), 0),
        banks_json=str(row.get("banks_json") or "[]"),
        total_reported_pct_sum=float(_safe_float(row.get("total_reported_pct_sum"), 0.0) or 0.0),
        scc_component_id=_safe_int(row.get("scc_component_id"), 0),
        is_cycle=bool(row.get("is_cycle", False)),
        cycle_path_json=str(row.get("cycle_path_json") or "[]"),
        betweenness_score=float(_safe_float(row.get("betweenness_score"), 0.0) or 0.0),
        confidence_tier=str(row.get("confidence_tier") or "HIGH_CODE_OR_ORG"),
    )


def _row_to_compliance(row: Dict[str, Any]) -> KgTctdComplianceItem:
    return KgTctdComplianceItem(
        symbol=str(row["symbol"]),
        as_of_date=str(row.get("as_of_date") or ""),
        shareholder_node_id=str(row.get("shareholder_node_id") or ""),
        shareholder_name=str(row.get("shareholder_name") or ""),
        entity_type=str(row.get("entity_type") or "ORGANIZATION"),
        is_state_or_strategic_exempt=bool(row.get("is_state_or_strategic_exempt", False)),
        pct_direct=_safe_float(row.get("pct_direct")),
        pct_related=_safe_float(row.get("pct_related")),
        pct_total_group=_safe_float(row.get("pct_total_group")),
        threshold_applied=str(row.get("threshold_applied") or "1%"),
        alert_level=str(row.get("alert_level") or "OK"),
        source_url=str(row.get("source_url") or ""),
        source_name=str(row.get("source_name") or ""),
    )


def _fetch_dicts(con: Any, sql: str, params: List[Any]) -> List[Dict[str, Any]]:
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


@router.get("/overview", response_model=KgOverviewResponse)
def get_graph_overview(
    year: int = Query(2025, ge=0, le=2030),
    include_state_orgs: bool = Query(True),
    min_banks: int = Query(2, ge=2, le=27),
) -> KgOverviewResponse:
    """Toàn cảnh liên thông 27 ngân hàng, cầu nối đa ngân hàng và cộng đồng Leiden."""
    db = get_duckdb_client()
    with db.open_readonly_session() as con:
        bridges_raw = _fetch_dicts(
            con,
            """
            SELECT *
            FROM gold.kg_cross_ownership
            WHERE banks_count >= ?
            ORDER BY banks_count DESC, betweenness_score DESC
            LIMIT 250
            """,
            [min_banks],
        )
        bridge_ids = [r["entity_node_id"] for r in bridges_raw]

        node_rows = _fetch_dicts(
            con,
            """
            WITH selected AS (
                SELECT *
                FROM gold.kg_nodes
                WHERE (
                    node_label = 'BANK'
                    OR (banks_connected_count >= ? AND (? = 0 OR (first_year <= ? AND last_year >= ?)))
                )
                AND (? OR node_label != 'REGULATOR')
                ORDER BY
                    CASE WHEN node_label = 'BANK' THEN 0 ELSE 1 END,
                    banks_connected_count DESC,
                    pagerank_score DESC
                LIMIT 300
            )
            SELECT * FROM selected
            """,
            [min_banks, year, year, year, include_state_orgs],
        )
        node_ids = {r["node_id"] for r in node_rows}

        if node_ids:
            id_list = sorted(node_ids)
            placeholders = ", ".join(["?"] * len(id_list))
            edge_rows = _fetch_dicts(
                con,
                f"""
                SELECT *
                FROM gold.kg_edges
                WHERE source_id IN ({placeholders})
                  AND target_id IN ({placeholders})
                  AND (? = 0 OR (valid_from_year <= ? AND valid_to_year >= ?))
                ORDER BY weight DESC
                LIMIT 1500
                """,
                id_list + id_list + [year, year, year],
            )
        else:
            edge_rows = []

        meta_agg = _fetch_dicts(
            con,
            """
            SELECT
                COUNT(*) AS total_historical,
                MAX(metrics_engine) AS engine
            FROM gold.kg_nodes
            """,
            [],
        )
        tctd_cnt_row = _fetch_dicts(
            con,
            """
            SELECT COUNT(*) AS cnt
            FROM gold.kg_tctd_compliance
            WHERE alert_level IN ('WARNING_NEAR_LIMIT', 'BREACH_REVIEW')
            """,
            [],
        )
        comm_rows = _fetch_dicts(
            con,
            """
            SELECT
                leiden_community_id AS community_id,
                COUNT(*) AS node_count,
                LIST(DISTINCT primary_symbol) FILTER (WHERE node_label = 'BANK') AS bank_symbols,
                ARG_MAX(display_name, pagerank_score) AS top_entity_name
            FROM gold.kg_nodes
            WHERE NOT is_hairball_leaf
              AND leiden_community_id > 0
            GROUP BY leiden_community_id
            ORDER BY node_count DESC
            LIMIT 12
            """,
            [],
        )

    total_hist = _safe_int(meta_agg[0]["total_historical"], 0) if meta_agg else 0
    engine = str(meta_agg[0]["engine"] or "PYTHON_NETWORKX") if meta_agg else "PYTHON_NETWORKX"
    tctd_alerts = _safe_int(tctd_cnt_row[0]["cnt"], 0) if tctd_cnt_row else 0

    communities = [
        KgLeidenCommunitySummary(
            community_id=_safe_int(r["community_id"]),
            node_count=_safe_int(r["node_count"]),
            bank_symbols=sorted([str(b) for b in (r.get("bank_symbols") or []) if b]),
            top_entity_name=str(r.get("top_entity_name") or ""),
        )
        for r in comm_rows
    ]

    connected_ids = {str(r["source_id"]) for r in edge_rows} | {str(r["target_id"]) for r in edge_rows}
    nodes_out = [_row_to_node(r) for r in node_rows if str(r["node_id"]) in connected_ids]
    edges_out = [_row_to_edge(r) for r in edge_rows]
    bridges_out = [_row_to_bridge(r) for r in bridges_raw if include_state_orgs or r["node_label"] != "REGULATOR"]

    return KgOverviewResponse(
        year=year,
        min_banks=min_banks,
        include_state_orgs=include_state_orgs,
        nodes=nodes_out,
        edges=edges_out,
        cross_bank_bridges=bridges_out if bridge_ids else [],
        leiden_communities=communities,
        stats=KgGraphStats(
            visible_nodes=len(nodes_out),
            visible_edges=len(edges_out),
            hidden_family_nodes=0,
            total_historical_nodes=total_hist,
            total_bridges=len(bridges_out),
            tctd_alert_count=tctd_alerts,
            metrics_engine=engine,
        ),
    )


@router.get("/bank/{symbol}", response_model=KgBankGraphResponse)
def get_bank_graph(
    request: Request,
    symbol: str,
    year: int = Query(2025, ge=0, le=2030),
    include_zero_share_relatives: bool = Query(False),
    include_transactions_only: bool = Query(False),
    board_group: str = Query("ALL"),
) -> Any:
    """Subgraph quản trị, cổ đông >=1%, công ty con & giao dịch nội bộ của 1 ngân hàng."""
    db = get_duckdb_client()
    try:
        clean_sym = db._validate_symbol(symbol)
    except ValueError as exc:
        return _problem_error(
            request,
            400,
            "Invalid Bank Symbol",
            str(exc),
            code="INVALID_SYMBOL",
        )

    bg = str(board_group or "ALL").strip().upper()
    if bg not in ALLOWED_BOARD_GROUPS:
        return _problem_error(
            request,
            400,
            "Invalid Board Group",
            f"board_group '{board_group}' không hợp lệ. Chỉ chấp nhận: {sorted(ALLOWED_BOARD_GROUPS)}",
            code="INVALID_BOARD_GROUP",
        )

    idx = _ensure_kg_memory_index(db)
    nodes_by_id = idx["nodes_by_id"]
    raw_edges = idx["edges_by_bank"].get(clean_sym, [])
    bank_edge_rows = [
        er
        for er in raw_edges
        if year == 0 or (_safe_int(er.get("valid_from_year"), 2025) <= year <= _safe_int(er.get("valid_to_year"), 2025))
    ]

    endpoint_ids = {f"BANK:{clean_sym}"}
    for er in bank_edge_rows:
        endpoint_ids.add(str(er["source_id"]))
        endpoint_ids.add(str(er["target_id"]))

    all_bank_nodes = [nodes_by_id[nid] for nid in endpoint_ids if nid in nodes_by_id]
    total_hist = len(all_bank_nodes)
    hidden_cnt = sum(1 for r in all_bank_nodes if bool(r.get("is_hairball_leaf", False)))
    bank_nid = f"BANK:{clean_sym}"

    filtered_nodes = [
        r
        for r in all_bank_nodes
        if (include_zero_share_relatives or not bool(r.get("is_hairball_leaf", False)) or r["node_id"] == bank_nid)
        and (not include_transactions_only or _safe_int(r.get("tx_count"), 0) > 0 or r["node_id"] == bank_nid)
        and (bg == "ALL" or str(r.get("board_group") or "") == bg or str(r.get("node_label") or "") != "PERSON")
    ]
    filtered_nodes.sort(
        key=lambda r: (
            0 if r["node_id"] == bank_nid else 1,
            0 if bool(r.get("is_shareholder_1pct", False)) else 1,
            0 if bool(r.get("is_current_leader", False)) else 1,
            -_safe_int(r.get("tx_count"), 0),
            -float(_safe_float(r.get("pagerank_score"), 0.0) or 0.0),
        )
    )
    node_rows = filtered_nodes[:1200]
    visible_set = {str(r["node_id"]) for r in node_rows}
    edge_rows = [
        er
        for er in bank_edge_rows
        if str(er["source_id"]) in visible_set and str(er["target_id"]) in visible_set
    ][:2500]
    tctd_alerts = idx["tctd_alerts_by_bank"].get(clean_sym, 0)
    engine = str(node_rows[0]["metrics_engine"]) if node_rows else "PYTHON_NETWORKX"

    nodes_out = [_row_to_node(r) for r in node_rows]
    edges_out = [_row_to_edge(r) for r in edge_rows]
    bridges_cnt = sum(1 for n in nodes_out if n.node_label != "BANK" and n.banks_connected_count >= 2)

    return KgBankGraphResponse(
        symbol=clean_sym,
        year=year,
        include_zero_share_relatives=include_zero_share_relatives,
        include_transactions_only=include_transactions_only,
        board_group=bg,
        nodes=nodes_out,
        edges=edges_out,
        stats=KgGraphStats(
            visible_nodes=len(nodes_out),
            visible_edges=len(edges_out),
            hidden_family_nodes=hidden_cnt,
            total_historical_nodes=total_hist,
            total_bridges=bridges_cnt,
            tctd_alert_count=tctd_alerts,
            metrics_engine=engine,
        ),
    )


@router.get("/expand/{node_id}", response_model=KgExpandResponse)
def expand_graph_node(
    request: Request,
    node_id: str,
    year: int = Query(2025, ge=0, le=2030),
) -> Any:
    """Bung toàn bộ láng giềng 1-hop quanh một đỉnh (kể cả người thân 0 cổ phần đang ẩn)."""
    db = get_duckdb_client()
    with db.open_readonly_session() as con:
        exists_row = _fetch_dicts(
            con,
            "SELECT node_id FROM gold.kg_nodes WHERE node_id = ?",
            [node_id],
        )
        if not exists_row:
            return _problem_error(
                request,
                404,
                "Node Not Found",
                f"Không tìm thấy thực thể '{node_id}' trong đồ thị tri thức.",
                code="NODE_NOT_FOUND",
            )

        edge_rows = _fetch_dicts(
            con,
            """
            SELECT *
            FROM gold.kg_edges
            WHERE (source_id = ? OR target_id = ?)
              AND (? = 0 OR (valid_from_year <= ? AND valid_to_year >= ?))
            ORDER BY weight DESC
            LIMIT 300
            """,
            [node_id, node_id, year, year, year],
        )
        neighbor_ids = {node_id}
        for e in edge_rows:
            neighbor_ids.add(str(e["source_id"]))
            neighbor_ids.add(str(e["target_id"]))

        id_list = sorted(neighbor_ids)
        placeholders = ", ".join(["?"] * len(id_list))
        node_rows = _fetch_dicts(
            con,
            f"SELECT * FROM gold.kg_nodes WHERE node_id IN ({placeholders})",
            id_list,
        )

    return KgExpandResponse(
        center_node_id=node_id,
        year=year,
        nodes=[_row_to_node(r) for r in node_rows],
        edges=[_row_to_edge(r) for r in edge_rows],
    )


@router.get("/compliance", response_model=KgComplianceResponse)
def get_tctd_compliance(
    request: Request,
    symbol: str = Query("ALL"),
    alert_level: str = Query("ALL"),
) -> Any:
    """Bảng kiểm tra trần 1%/5%/10%/15% Luật TCTD 2024 và xếp hạng cầu nối đa ngân hàng."""
    db = get_duckdb_client()
    clean_sym = str(symbol or "ALL").strip().upper()
    if clean_sym != "ALL":
        try:
            clean_sym = db._validate_symbol(clean_sym)
        except ValueError as exc:
            return _problem_error(
                request,
                400,
                "Invalid Bank Symbol",
                str(exc),
                code="INVALID_SYMBOL",
            )

    clean_level = str(alert_level or "ALL").strip().upper()

    with db.open_readonly_session() as con:
        comp_rows = _fetch_dicts(
            con,
            """
            SELECT *
            FROM gold.kg_tctd_compliance
            WHERE (? = 'ALL' OR symbol = ?)
              AND (? = 'ALL' OR alert_level = ?)
            ORDER BY
                CASE alert_level
                    WHEN 'BREACH_REVIEW' THEN 0
                    WHEN 'WARNING_NEAR_LIMIT' THEN 1
                    WHEN 'BREACH_EXEMPT_STATE' THEN 2
                    ELSE 3
                END,
                COALESCE(pct_total_group, pct_direct, 0.0) DESC
            LIMIT 600
            """,
            [clean_sym, clean_sym, clean_level, clean_level],
        )

        if clean_sym == "ALL":
            bridge_rows = _fetch_dicts(
                con,
                """
                SELECT *
                FROM gold.kg_cross_ownership
                ORDER BY banks_count DESC, betweenness_score DESC
                LIMIT 200
                """,
                [],
            )
        else:
            bridge_rows = _fetch_dicts(
                con,
                """
                SELECT *
                FROM gold.kg_cross_ownership
                WHERE CONTAINS(banks_json, ?)
                ORDER BY banks_count DESC, betweenness_score DESC
                LIMIT 200
                """,
                [f'"{clean_sym}"'],
            )

    return KgComplianceResponse(
        symbol=clean_sym,
        alert_level=clean_level,
        compliance_rows=[_row_to_compliance(r) for r in comp_rows],
        cross_bank_bridges=[_row_to_bridge(r) for r in bridge_rows],
    )


@router.get("/node/{node_id}", response_model=KgNodeDetailResponse)
def get_graph_node_detail(request: Request, node_id: str) -> Any:
    """Hồ sơ đầy đủ của một đỉnh (chức vụ, tỷ lệ sở hữu, giao dịch nội bộ, URL nguồn)."""
    db = get_duckdb_client()
    with db.open_readonly_session() as con:
        node_rows = _fetch_dicts(
            con,
            "SELECT * FROM gold.kg_nodes WHERE node_id = ?",
            [node_id],
        )
        if not node_rows:
            return _problem_error(
                request,
                404,
                "Node Not Found",
                f"Không tìm thấy thực thể '{node_id}' trong đồ thị tri thức.",
                code="NODE_NOT_FOUND",
            )
        node_raw = node_rows[0]
        edge_rows = _fetch_dicts(
            con,
            """
            SELECT *
            FROM gold.kg_edges
            WHERE source_id = ? OR target_id = ?
            ORDER BY weight DESC
            LIMIT 250
            """,
            [node_id, node_id],
        )
        comp_rows = _fetch_dicts(
            con,
            """
            SELECT *
            FROM gold.kg_tctd_compliance
            WHERE shareholder_node_id = ?
            ORDER BY COALESCE(pct_total_group, pct_direct, 0.0) DESC
            """,
            [node_id],
        )

        tx_rows: List[Dict[str, Any]] = []
        norm_name = str(node_raw.get("normalized_name") or "").strip().lower()
        prim_sym = str(node_raw.get("primary_symbol") or "").strip().upper()
        if node_raw.get("node_label") == "PERSON" and norm_name:
            if prim_sym and prim_sym != "MULTI":
                tx_rows = _fetch_dicts(
                    con,
                    """
                    SELECT symbol, trader_name, relationship, shares_before, shares_after,
                           ownership_pct_after, transaction_date, reason
                    FROM silver.governance_transactions
                    WHERE symbol = ?
                      AND CONTAINS(LOWER(COALESCE(trader_name, '')), ?)
                    ORDER BY COALESCE(transaction_date, '') DESC
                    LIMIT 50
                    """,
                    [prim_sym, norm_name],
                )
            else:
                tx_rows = _fetch_dicts(
                    con,
                    """
                    SELECT symbol, trader_name, relationship, shares_before, shares_after,
                           ownership_pct_after, transaction_date, reason
                    FROM silver.governance_transactions
                    WHERE CONTAINS(LOWER(COALESCE(trader_name, '')), ?)
                    ORDER BY COALESCE(transaction_date, '') DESC
                    LIMIT 50
                    """,
                    [norm_name],
                )
        elif node_raw.get("node_label") == "BANK" and prim_sym:
            tx_rows = _fetch_dicts(
                con,
                """
                SELECT symbol, trader_name, relationship, shares_before, shares_after,
                       ownership_pct_after, transaction_date, reason
                FROM silver.governance_transactions
                WHERE symbol = ?
                ORDER BY COALESCE(transaction_date, '') DESC
                LIMIT 30
                """,
                [prim_sym],
            )

    return KgNodeDetailResponse(
        node=_row_to_node(node_raw),
        edges=[_row_to_edge(r) for r in edge_rows],
        compliance_records=[_row_to_compliance(r) for r in comp_rows],
        recent_transactions=[
            KgInsiderTransactionItem(
                symbol=str(r["symbol"]),
                trader_name=str(r.get("trader_name") or ""),
                relationship=str(r.get("relationship") or ""),
                shares_before=_safe_float(r.get("shares_before")),
                shares_after=_safe_float(r.get("shares_after")),
                ownership_pct_after=_safe_float(r.get("ownership_pct_after")),
                transaction_date=str(r.get("transaction_date") or ""),
                reason=str(r.get("reason") or ""),
            )
            for r in tx_rows
        ],
    )
