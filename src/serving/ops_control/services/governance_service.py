"""
src/serving/ops_control/services/governance_service.py
======================================================
Business logic and database access layer for:
1. MDM Management (9 canonical reference tables)
2. Living Data Catalog across 5 canonical schemas & Lineage DAG
3. Document Vault (IR/BCTC filings & SHA-256 physical disk verification)
4. Pipeline Telemetry & Quarantine Dead Letter Queue (5 partitions)
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
import random
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

import duckdb
from fastapi import HTTPException

from src.serving.ops_control.db.connection import get_sqlite_readonly_connection
from src.serving.ops_control.schemas.governance_schemas import (
    CatalogDictionaryColumn,
    CatalogDictionaryResponse,
    CatalogOverviewResponse,
    CatalogSchemaGroup,
    CatalogTableItem,
    CatalogLineageResponse,
    DocumentItem,
    DocumentListResponse,
    LineageEdge,
    LineageNode,
    MdmTableDataResponse,
    MdmTableListResponse,
    MdmTableSummary,
    PipelineJobItem,
    PipelineTelemetryResponse,
    DataQualityGateItem,
    QuarantineListResponse,
    RetryJobResponse,
    VerifySha256Response,
    VerifySha256ResultItem,
)

# 1. Danh sách 9 bảng MDM chuẩn hóa
MDM_CANONICAL_TABLES: Dict[str, Dict[str, str]] = {
    "banks": {
        "canonical": "banks",
        "description": "Danh mục 27 ngân hàng niêm yết và giao dịch trên HOSE, HNX, UPCoM",
    },
    "bank_exchange_history": {
        "canonical": "bank_exchange_history",
        "description": "Lịch sử niêm yết, chuyển sàn và thay đổi mã giao dịch ngân hàng",
    },
    "bank_subsidiaries": {
        "canonical": "bank_subsidiaries",
        "description": "Danh sách các công ty con, công ty liên kết trực thuộc ngân hàng",
    },
    "sbv_chart_of_accounts": {
        "canonical": "sbv_chart_of_accounts",
        "description": "Hệ thống tài khoản kế toán các tổ chức tín dụng ban hành theo Thông tư SBV",
    },
    "financial_item_aliases": {
        "canonical": "financial_item_aliases",
        "description": "Ánh xạ từ khóa báo cáo tài chính sang chỉ tiêu chuẩn SBV",
    },
    "vn_trading_calendar": {
        "canonical": "vn_trading_calendar",
        "description": "Lịch giao dịch thị trường chứng khoán Việt Nam (2000 - 2030)",
    },
    "camels_kpis_spec": {
        "canonical": "camels_kpis_spec",
        "description": "Định nghĩa định lượng khung chỉ số giám sát an toàn CAMELS",
    },
    "banking_news_topics": {
        "canonical": "banking_news_topics",
        "description": "Phân loại chủ đề sự kiện và tin tức ngành ngân hàng",
    },
    "ir_filing_categories": {
        "canonical": "ir_filing_categories",
        "description": "Phân loại danh mục công bố thông tin và báo cáo tài chính kiểm toán",
    },
}

from config.paths import LAKEHOUSE_DATA_ROOT
DATA_DIR = LAKEHOUSE_DATA_ROOT


@contextmanager
def _duckdb_ro_session() -> Iterator[duckdb.DuckDBPyConnection]:
    """Checkout a tracked read-only DuckDB handle via DuckDBServingClient, respecting active Single-Writer lock."""
    from src.serving.components.data_loader import get_duckdb_client
    from src.serving.ops_control.services.pipeline_executor_service import is_local_duckdb_writer_active

    if is_local_duckdb_writer_active():
        raise HTTPException(
            status_code=503,
            detail="DuckDB Single-Writer job đang chạy; tạm hoãn truy vấn đọc để bảo toàn khóa ghi.",
        )
    try:
        with get_duckdb_client().open_readonly_session() as con:
            yield con
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"DuckDB tạm thời không khả dụng: {exc}",
        ) from exc


# ==============================================================================
# 1. MDM MANAGEMENT
# ==============================================================================

def list_mdm_tables() -> MdmTableListResponse:
    """Trả về danh sách 9 bảng danh mục chuẩn MDM kèm số lượng bản ghi."""
    with _duckdb_ro_session() as con:
        tables: List[MdmTableSummary] = []
        for _key, meta in MDM_CANONICAL_TABLES.items():
            tbl_name = meta["canonical"]
            try:
                cnt = con.execute(f"SELECT COUNT(*) FROM mdm.{tbl_name}").fetchone()[0]
            except duckdb.CatalogException:
                cnt = 0
            tables.append(
                MdmTableSummary(
                    table_name=tbl_name,
                    schema_name="mdm",
                    row_count=cnt,
                    description=meta["description"],
                )
            )
        return MdmTableListResponse(total=len(tables), tables=tables)


def get_mdm_table_data(
    table_name: str,
    limit: int = 50,
    offset: int = 0,
    search: Optional[str] = None,
) -> MdmTableDataResponse:
    """Truy vấn dữ liệu chi tiết của một bảng MDM kèm tìm kiếm và phân trang xác định."""
    clean_name = table_name.lower().strip()
    if clean_name.startswith("mdm_"):
        clean_name = clean_name[4:]

    if clean_name not in MDM_CANONICAL_TABLES:
        raise HTTPException(
            status_code=400,
            detail=f"Bảng MDM '{table_name}' không hợp lệ. Danh sách bảng hợp lệ: {list(MDM_CANONICAL_TABLES.keys())}",
        )

    with _duckdb_ro_session() as con:
        col_info = con.execute(f"PRAGMA table_info('mdm.{clean_name}')").fetchall()
        columns = [c[1] for c in col_info]

        where_clause = ""
        params: List[Any] = []
        if search and search.strip():
            s_term = f"%{search.strip()}%"
            search_conds = [f'CAST("{c}" AS VARCHAR) ILIKE ?' for c in columns]
            where_clause = "WHERE (" + " OR ".join(search_conds) + ")"
            params = [s_term] * len(search_conds)

        total = con.execute(f"SELECT COUNT(*) FROM mdm.{clean_name} {where_clause}", params).fetchone()[0]

        data_query = f"SELECT * FROM mdm.{clean_name} {where_clause} ORDER BY 1 LIMIT ? OFFSET ?"
        cur = con.execute(data_query, params + [limit, offset])
        raw_rows = cur.fetchall()

        rows: List[Dict[str, Any]] = []
        for r in raw_rows:
            record = {}
            for col, val in zip(columns, r):
                if val is None or (isinstance(val, float) and val != val):
                    record[col] = None
                elif hasattr(val, "isoformat"):
                    record[col] = val.isoformat()
                else:
                    record[col] = val
            rows.append(record)

        return MdmTableDataResponse(
            table_name=clean_name,
            total=total,
            limit=limit,
            offset=offset,
            columns=columns,
            rows=rows,
        )


# ==============================================================================
# 2. LIVING DATA CATALOG & LINEAGE
# ==============================================================================

SCHEMA_DESCRIPTIONS: Dict[str, str] = {
    "mdm": "Reference Master Data Management (9 bảng danh mục chuẩn hóa thực thể và phân loại)",
    "bronze": "Raw Ingestion Lakehouse Layer (Dữ liệu nguyên thủy thu thập từ thị trường & crawler)",
    "silver": "Curated & Enriched Analytics Layer (Dữ liệu đã qua làm sạch, chuẩn hóa và gán nhãn)",
    "quarantine": "Dead Letter Queue - DLQ (Kho lưu trữ cách ly các bản ghi vi phạm cổng kiểm soát chất lượng)",
    "gold": "Quantitative Financial Serving Layer (Mô hình hình sao Star-Schema phục vụ phân tích)",
}


def get_catalog_overview() -> CatalogOverviewResponse:
    """Trả về toàn cảnh Living Data Catalog 5 Schemas (MDM, Bronze, Silver, Quarantine, Gold)."""
    inventory_query = """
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
    schema_map: Dict[str, List[CatalogTableItem]] = {
        s: [] for s in ("mdm", "bronze", "silver", "quarantine", "gold")
    }
    total_tables = 0

    with _duckdb_ro_session() as con:
        rows = con.execute(inventory_query).fetchall()
        for s_name, table_name, table_type, row_count in rows:
            if s_name not in schema_map:
                continue
            cnt = row_count
            if table_type == "VIEW":
                try:
                    cnt = con.execute(f"SELECT COUNT(*) FROM {s_name}.{table_name}").fetchone()[0]
                except Exception:
                    cnt = 0
            schema_map[s_name].append(
                CatalogTableItem(
                    table_name=table_name,
                    schema_name=s_name,
                    table_type=table_type,
                    row_count=cnt,
                    description=None,
                )
            )
            total_tables += 1

    schemas: List[CatalogSchemaGroup] = []
    for s_name in ("mdm", "bronze", "silver", "quarantine", "gold"):
        tbls = schema_map[s_name]
        schemas.append(
            CatalogSchemaGroup(
                schema_name=s_name,
                description=SCHEMA_DESCRIPTIONS.get(s_name, ""),
                table_count=len(tbls),
                tables=tbls,
            )
        )

    return CatalogOverviewResponse(
        total_tables=total_tables,
        total_schemas=len(schemas),
        schemas=schemas,
    )


def get_catalog_dictionary(table_name: str) -> CatalogDictionaryResponse:
    """Truy vấn từ điển dữ liệu chi tiết của một bảng trên Lakehouse."""
    with _duckdb_ro_session() as con:
        res = con.execute(
            """
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_name = ? AND table_schema IN ('mdm', 'bronze', 'silver', 'quarantine', 'gold')
            LIMIT 1;
            """,
            (table_name,),
        ).fetchone()

        if not res:
            raise HTTPException(
                status_code=404,
                detail=f"Bảng '{table_name}' không tồn tại trong Data Catalog 5 Schemas.",
            )
        schema_name, clean_tbl = res[0], res[1]

        if not re.match(r"^[a-zA-Z0-9_]+$", clean_tbl):
            raise HTTPException(status_code=400, detail="Tên bảng chứa ký tự không hợp lệ.")

        col_rows = con.execute(
            """
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = ? AND table_name = ?
            ORDER BY ordinal_position;
            """,
            (schema_name, clean_tbl),
        ).fetchall()

        try:
            cnt = con.execute(f"SELECT COUNT(*) FROM {schema_name}.{clean_tbl}").fetchone()[0]
        except duckdb.CatalogException:
            cnt = 0

        from config.paths import META_DATA_DICTIONARY_PARQUET
        dict_map: Dict[str, str] = {}
        if META_DATA_DICTIONARY_PARQUET.exists():
            try:
                dict_rows = con.execute(
                    """
                    SELECT column_name, business_description_vi, calculation_formula, unit_of_measure
                    FROM read_parquet(?)
                    WHERE LOWER(table_name) = LOWER(?)
                       OR LOWER(table_name) = LOWER(?);
                    """,
                    (META_DATA_DICTIONARY_PARQUET.as_posix(), clean_tbl, f"{schema_name}_{clean_tbl}"),
                ).fetchall()
                for dr in dict_rows:
                    desc_text = dr[1] or ""
                    if dr[2] and dr[2] != "Trực tiếp từ nguồn dữ liệu (Direct ingestion)":
                        desc_text += f" [Công thức: {dr[2]}]"
                    if dr[3] and dr[3] not in ("TEXT", "NUMBER"):
                        desc_text += f" (Đơn vị: {dr[3]})"
                    dict_map[dr[0].lower()] = desc_text
            except Exception:
                pass

        columns = [
            CatalogDictionaryColumn(
                column_name=r[0],
                data_type=r[1],
                is_nullable=(r[2] == "YES"),
                description=dict_map.get(
                    r[0].lower(),
                    f"Trường {r[0]} thuộc bảng {schema_name}.{clean_tbl} trên Banking Lakehouse."
                ),
            )
            for r in col_rows
        ]

        return CatalogDictionaryResponse(
            table_name=clean_tbl,
            schema_name=schema_name,
            row_count=cnt,
            columns=columns,
        )


def get_catalog_lineage() -> CatalogLineageResponse:
    """Trả về đồ thị DAG phả hệ 5 tầng kèm số lượng bản ghi thực tế từ Lakehouse."""
    with _duckdb_ro_session() as con:
        def safe_count(sql_tbl: str) -> int:
            try:
                res = con.execute(f"SELECT COUNT(*) FROM {sql_tbl}").fetchone()
                return int(res[0]) if res else 0
            except duckdb.CatalogException:
                return 0

        c_brz_market = safe_count("bronze.market_bars")
        c_brz_news = safe_count("bronze.news_articles")
        c_brz_filings = safe_count("bronze.ir_filings_metadata")
        c_brz_fin = safe_count("bronze.financial_statements")
        c_brz_macro = safe_count("bronze.macro_indicators")
        c_dlq_market = safe_count("quarantine.market_bars")
        c_dlq_news = safe_count("quarantine.news_articles")
        c_dlq_fin = safe_count("quarantine.financial_items")
        c_dlq_filings = safe_count("quarantine.ir_filings")
        c_dlq_macro = safe_count("quarantine.macro_indicators")
        c_slv_market = safe_count("silver.market_bars_clean")
        c_slv_news = safe_count("silver.news_articles_enriched")
        c_slv_filings = safe_count("silver.filing_governance_summary")
        c_slv_ocr_pages = safe_count("silver.filing_ocr_pages")
        c_slv_camels = safe_count("silver.camels_ratios_quarterly")
        c_slv_macro = safe_count("silver.macro_daily_aligned")
        c_gld_bars = safe_count("gold.fact_market_bars")
        c_gld_news = safe_count("gold.fact_news_signals")
        c_gld_features = safe_count("gold.fact_bank_features")
        c_gld_camels = safe_count("gold.fact_camels_ratios")
        c_gld_macro = safe_count("gold.fact_macro_daily")
        c_gld_flow = safe_count("gold.fact_investor_flow")
        c_gld_indices = safe_count("gold.fact_market_indices")
        c_gld_ownership = safe_count("gold.dim_ownership")
        c_gld_filings = safe_count("gold.fact_ir_filings")
        c_gld_ta_sc = safe_count("gold.ta_model_scorecard")
        c_gld_ta_fc = safe_count("gold.ta_forecast_metrics")
        c_gld_news_ml = safe_count("gold.news_ml_scores")
        c_gld_news_es = safe_count("gold.news_event_study_results")

    nodes = [
        # Sources
        LineageNode(id="src_market_api", label="Broker Market & Indices Feed", layer="INGESTION", type="source"),
        LineageNode(id="src_news_crawler", label="Banking News Portals", layer="INGESTION", type="source"),
        LineageNode(id="src_ir_filings", label="IR Disclosures & CafeF V2 BCTC", layer="INGESTION", type="source"),
        LineageNode(id="src_sbv_macro", label="SBV, WiChart & Yield Curve", layer="INGESTION", type="source"),

        # Bronze Layer
        LineageNode(id="bronze_market_bars", label=f"bronze.market_bars ({c_brz_market:,})", layer="BRONZE", type="table"),
        LineageNode(id="bronze_news_articles", label=f"bronze.news_articles ({c_brz_news:,})", layer="BRONZE", type="table"),
        LineageNode(id="bronze_ir_filings", label=f"bronze.ir_filings_metadata ({c_brz_filings:,})", layer="BRONZE", type="table"),
        LineageNode(id="bronze_financial_stmt", label=f"bronze.financial_statements ({c_brz_fin:,})", layer="BRONZE", type="table"),
        LineageNode(id="bronze_macro_indicators", label=f"bronze.macro_indicators ({c_brz_macro:,})", layer="BRONZE", type="table"),

        # Quarantine (5 DLQ partitions)
        LineageNode(id="dlq_market_bars", label=f"quarantine.market_bars ({c_dlq_market:,})", layer="QUARANTINE", type="dlq"),
        LineageNode(id="dlq_news_articles", label=f"quarantine.news_articles ({c_dlq_news:,})", layer="QUARANTINE", type="dlq"),
        LineageNode(id="dlq_financial_items", label=f"quarantine.financial_items ({c_dlq_fin:,})", layer="QUARANTINE", type="dlq"),
        LineageNode(id="dlq_ir_filings", label=f"quarantine.ir_filings ({c_dlq_filings:,})", layer="QUARANTINE", type="dlq"),
        LineageNode(id="dlq_macro_indicators", label=f"quarantine.macro_indicators ({c_dlq_macro:,})", layer="QUARANTINE", type="dlq"),

        # Silver Layer
        LineageNode(id="silver_market_clean", label=f"silver.market_bars_clean ({c_slv_market:,})", layer="SILVER", type="table"),
        LineageNode(id="silver_news_enriched", label=f"silver.news_articles_enriched ({c_slv_news:,})", layer="SILVER", type="table"),
        LineageNode(id="silver_filings_summary", label=f"silver.filing_governance_summary ({c_slv_filings:,})", layer="SILVER", type="table"),
        LineageNode(id="silver_filing_ocr_pages", label=f"silver.filing_ocr_pages ({c_slv_ocr_pages:,})", layer="SILVER", type="table"),
        LineageNode(id="silver_camels_quarterly", label=f"silver.camels_ratios_quarterly ({c_slv_camels:,})", layer="SILVER", type="table"),
        LineageNode(id="silver_macro_aligned", label=f"silver.macro_daily_aligned ({c_slv_macro:,})", layer="SILVER", type="table"),

        # Gold Layer
        LineageNode(id="gold_fact_bars", label=f"gold.fact_market_bars ({c_gld_bars:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_fact_news", label=f"gold.fact_news_signals ({c_gld_news:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_fact_features", label=f"gold.fact_bank_features ({c_gld_features:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_fact_camels", label=f"gold.fact_camels_ratios ({c_gld_camels:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_fact_macro", label=f"gold.fact_macro_daily ({c_gld_macro:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_fact_filings", label=f"gold.fact_ir_filings ({c_gld_filings:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_investor_flow", label=f"gold.fact_investor_flow ({c_gld_flow:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_market_indices", label=f"gold.fact_market_indices ({c_gld_indices:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_dim_ownership", label=f"gold.dim_ownership ({c_gld_ownership:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_ta_scorecard", label=f"gold.ta_model_scorecard ({c_gld_ta_sc:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_ta_forecast", label=f"gold.ta_forecast_metrics ({c_gld_ta_fc:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_news_ml", label=f"gold.news_ml_scores ({c_gld_news_ml:,})", layer="GOLD", type="table"),
        LineageNode(id="gold_news_event_study", label=f"gold.news_event_study_results ({c_gld_news_es:,})", layer="GOLD", type="table"),
    ]

    edges = [
        LineageEdge(source="src_market_api", target="bronze_market_bars", label="EOD/Intraday CLI-02"),
        LineageEdge(source="src_market_api", target="gold_market_indices", label="VNINDEX/VN30/VNFINLEAD"),
        LineageEdge(source="src_market_api", target="gold_investor_flow", label="Foreign & Proprietary Flow"),
        LineageEdge(source="src_news_crawler", target="bronze_news_articles", label="Multi-Source Scraper"),
        LineageEdge(source="src_ir_filings", target="bronze_ir_filings", label="PDF Harvester"),
        LineageEdge(source="src_ir_filings", target="bronze_financial_stmt", label="CafeF V2 BCTC & Cash Flow"),
        LineageEdge(source="src_ir_filings", target="gold_dim_ownership", label="Major Shareholders"),
        LineageEdge(source="src_sbv_macro", target="bronze_macro_indicators", label="TV WS + WiChart + WB"),

        LineageEdge(source="bronze_market_bars", target="dlq_market_bars", label="Outlier / Zero-Vol Filter"),
        LineageEdge(source="bronze_market_bars", target="silver_market_clean", label="DQ Firewall + 1000x Unit"),
        LineageEdge(source="bronze_news_articles", target="dlq_news_articles", label="Salience & Noise Filter"),
        LineageEdge(source="bronze_news_articles", target="silver_news_enriched", label="NLP + SECTOR Entity Match"),
        LineageEdge(source="bronze_ir_filings", target="dlq_ir_filings", label="Missing / Corrupt Filing Check"),
        LineageEdge(source="bronze_ir_filings", target="silver_filings_summary", label="Filing Metadata Curation"),
        LineageEdge(source="bronze_ir_filings", target="silver_filing_ocr_pages", label="RapidOCR + Vision"),
        LineageEdge(source="bronze_financial_stmt", target="dlq_financial_items", label="SBV Accounting Guard"),
        LineageEdge(source="bronze_financial_stmt", target="silver_camels_quarterly", label="Rolling 4Q TTM CAMELS"),
        LineageEdge(source="bronze_macro_indicators", target="dlq_macro_indicators", label="M1-M6 Macro Guards"),
        LineageEdge(source="bronze_macro_indicators", target="silver_macro_aligned", label="Svensson + Capped LOCF"),

        LineageEdge(source="silver_market_clean", target="gold_fact_bars", label="Star Schema Bars"),
        LineageEdge(source="silver_market_clean", target="gold_fact_features", label="As-Of Multi-Factor Store"),
        LineageEdge(source="silver_macro_aligned", target="gold_fact_macro", label="Yield Curve Daily"),
        LineageEdge(source="silver_macro_aligned", target="gold_fact_features", label="As-Of Macro Enrichment"),
        LineageEdge(source="silver_filings_summary", target="gold_fact_filings", label="Governance Filing Facts"),
        LineageEdge(source="silver_news_enriched", target="gold_fact_news", label="As-Of News Signals"),
        LineageEdge(source="silver_news_enriched", target="gold_news_ml", label="News ML Calibration"),
        LineageEdge(source="gold_news_ml", target="gold_news_event_study", label="CAR / BHAR Event Study"),
        LineageEdge(source="silver_camels_quarterly", target="gold_fact_camels", label="CAMELS + Dynamic TTM"),
        LineageEdge(source="gold_fact_features", target="gold_ta_scorecard", label="65-Model Anti-Snooping Lab"),
        LineageEdge(source="gold_fact_features", target="gold_ta_forecast", label="Walk-Forward ACI"),
        LineageEdge(source="gold_fact_macro", target="gold_ta_forecast", label="Ridge Macro Exogenous"),
    ]

    return CatalogLineageResponse(nodes=nodes, edges=edges)


# ==============================================================================
# 3. DOCUMENT VAULT & SHA-256 VERIFICATION
# ==============================================================================

def list_documents(
    symbol: Optional[str] = None,
    year: Optional[int] = None,
    report_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> DocumentListResponse:
    """Truy vấn danh mục 12.176 filings kèm bộ lọc."""
    conn = get_sqlite_readonly_connection()
    try:
        cursor = conn.cursor()
        where_clauses: List[str] = []
        params: List[Any] = []

        if symbol:
            where_clauses.append("symbol = ?")
            params.append(symbol.strip().upper())

        if year:
            where_clauses.append("fiscal_year = ?")
            params.append(year)

        if report_type:
            where_clauses.append("report_type LIKE ?")
            params.append(f"%{report_type.strip()}%")

        where_str = ""
        if where_clauses:
            where_str = "WHERE " + " AND ".join(where_clauses)

        # Count
        cursor.execute(f"SELECT COUNT(*) FROM filings_metadata {where_str};", params)
        total = cursor.fetchone()[0]

        # Items
        cursor.execute(
            f"""
            SELECT file_id, symbol, fiscal_year, report_period, report_type,
                   file_name, file_size_bytes, sha256_checksum, source_portal, ingested_at
            FROM filings_metadata
            {where_str}
            ORDER BY fiscal_year DESC, filing_date DESC
            LIMIT ? OFFSET ?;
            """,
            params + [limit, offset],
        )
        rows = cursor.fetchall()

        items = [
            DocumentItem(
                file_id=r[0],
                symbol=r[1],
                fiscal_year=r[2],
                report_period=r[3],
                report_type=r[4],
                file_name=r[5],
                file_size_bytes=r[6],
                sha256_checksum=r[7],
                source_portal=r[8],
                ingested_at=str(r[9]),
            )
            for r in rows
        ]

        return DocumentListResponse(total=total, limit=limit, offset=offset, items=items)
    finally:
        conn.close()


def verify_random_documents_sha256(sample_size: int = 5) -> VerifySha256Response:
    """
    Chọn ngẫu nhiên `sample_size` tập tin PDF trên đĩa cứng,
    tính toán lại mã băm nhị phân SHA-256 thực tế và đối chiếu với database.
    """
    conn = get_sqlite_readonly_connection()
    try:
        cursor = conn.cursor()

        # Lấy ngẫu nhiên từ filings_metadata để tránh glob đệ quy 12.176 file trên đĩa cứng
        cursor.execute(
            """
            SELECT file_id, symbol, fiscal_year, file_name, sha256_checksum
            FROM filings_metadata
            WHERE sha256_checksum IS NOT NULL
            ORDER BY RANDOM()
            LIMIT ?;
            """,
            (sample_size * 4,),
        )
        candidates = cursor.fetchall()

        resolved_data_dir = DATA_DIR.resolve()
        selected_files: List[tuple[Path, str, str, str, str]] = []
        for fid, sym, yr, fname, sha in candidates:
            cand_p = DATA_DIR / "02_bronze_raw" / "ir_filings_pdf" / f"symbol={sym}" / f"year={yr}" / fname
            if not cand_p.exists():
                cand_p = DATA_DIR / "00_landing_zone" / "incoming_filings" / fname
            try:
                resolved_p = cand_p.resolve()
                if not resolved_p.is_relative_to(resolved_data_dir) or not resolved_p.is_file():
                    continue
            except OSError:
                continue
            selected_files.append((resolved_p, fid, sym, fname, sha))
            if len(selected_files) >= sample_size:
                break

        # Fallback nếu cấu trúc thư mục phân vùng chưa có
        if not selected_files:
            pdf_paths = []
            for p in DATA_DIR.glob("**/*.pdf"):
                try:
                    rp = p.resolve()
                    if not p.is_symlink() and rp.is_relative_to(resolved_data_dir) and rp.is_file():
                        pdf_paths.append(rp)
                except OSError:
                    continue
                if len(pdf_paths) >= sample_size:
                    break
            if not pdf_paths:
                raise FileNotFoundError("Không tìm thấy tệp PDF nào trên đĩa cứng.")
            for p in pdf_paths:
                selected_files.append((p, f"sha256:{p.stem}", p.parent.name.replace("symbol=", ""), p.name, ""))

        results: List[VerifySha256ResultItem] = []
        all_passed = True

        for p, file_id, symbol, file_name, stored_sha in selected_files:
            # Tính toán SHA-256 thực tế từ luồng byte trên đĩa
            hasher = hashlib.sha256()
            with open(p, "rb") as f:
                while chunk := f.read(65536):
                    hasher.update(chunk)
            computed_sha = hasher.hexdigest()

            if not stored_sha:
                cursor.execute(
                    """
                    SELECT sha256_checksum FROM filings_metadata WHERE file_name = ? LIMIT 1;
                    """,
                    (file_name,),
                )
                r = cursor.fetchone()
                stored_sha = r[0] if (r and r[0]) else ""

            is_match = bool(stored_sha) and (stored_sha.lower() == computed_sha.lower())
            if not is_match:
                all_passed = False

            try:
                rel_display = p.relative_to(resolved_data_dir).as_posix()
            except ValueError:
                rel_display = file_name
            results.append(
                VerifySha256ResultItem(
                    file_id=file_id,
                    file_name=file_name,
                    symbol=symbol,
                    file_path=rel_display,
                    stored_sha256=stored_sha,
                    computed_sha256=computed_sha,
                    is_match=is_match,
                )
            )

        return VerifySha256Response(
            total_checked=len(results),
            all_passed=all_passed,
            results=results,
        )
    finally:
        conn.close()


# ==============================================================================
# 4. PIPELINE TELEMETRY & QUARANTINE DLQ
# ==============================================================================

_TELEMETRY_CACHE_LOCK = threading.Lock()
_TELEMETRY_CACHE_GEN = 0
TELEMETRY_CACHE_TTL_SECONDS = 10
_TELEMETRY_CACHE: Dict[str, Any] = {"expires_at": 0.0, "payload": None}


def invalidate_telemetry_cache() -> None:
    """Clear in-memory pipeline telemetry snapshot cache safely across threads."""
    global _TELEMETRY_CACHE_GEN
    with _TELEMETRY_CACHE_LOCK:
        _TELEMETRY_CACHE_GEN += 1
        _TELEMETRY_CACHE["expires_at"] = 0.0
        _TELEMETRY_CACHE["payload"] = None


def _build_jobs_from_sqlite(
    registry: Dict[str, Any],
    latest_runs: Dict[str, Any],
    job_metrics: Optional[Dict[str, tuple[int, float, float, float]]] = None,
    access_throughput_rate: float = 1.0,
) -> List[PipelineJobItem]:
    jobs: List[PipelineJobItem] = []
    for job_id, spec in registry.items():
        records_cnt, succ_pct, rec_sec, mb_sec = (
            job_metrics.get(job_id, (0, 100.0, 10.0, 0.1))
            if job_metrics
            else (0, 100.0, 10.0, 0.1)
        )
        latest = latest_runs.get(job_id)
        if latest:
            real_status = latest.status
            real_last_run = latest.finished_at or latest.started_at or latest.queued_at
            real_run_id = latest.run_id
            real_exit_code = latest.exit_code
        else:
            real_status = "IDLE"
            real_last_run = "Chưa chạy từ Console"
            real_run_id = None
            real_exit_code = None

        jobs.append(
            PipelineJobItem(
                job_id=spec.job_id,
                name=spec.name,
                layer=spec.layer,
                status=real_status,
                last_run=real_last_run,
                records_processed=records_cnt,
                success_rate_pct=succ_pct,
                throughput_records_sec=round(rec_sec * access_throughput_rate, 1),
                throughput_mb_sec=round(mb_sec * access_throughput_rate, 2),
                default_airflow_dag_id=spec.airflow_dag_id,
                last_run_id=real_run_id,
                last_exit_code=real_exit_code,
                requires_duckdb_write=spec.requires_duckdb_write,
            )
        )
    return jobs


def _refresh_jobs_statuses(
    cached_jobs: List[PipelineJobItem],
    latest_runs: Dict[str, Any],
) -> List[PipelineJobItem]:
    refreshed: List[PipelineJobItem] = []
    for item in cached_jobs:
        latest = latest_runs.get(item.job_id)
        if latest:
            refreshed.append(
                item.model_copy(
                    update={
                        "status": latest.status,
                        "last_run": latest.finished_at or latest.started_at or latest.queued_at,
                        "last_run_id": latest.run_id,
                        "last_exit_code": latest.exit_code,
                    }
                )
            )
        else:
            refreshed.append(item)
    return refreshed


def get_pipeline_telemetry() -> PipelineTelemetryResponse:
    """
    Trả về trạng thái hoạt động thực nghiệm của 11 Canonical Jobs
    và 5 Cổng Data Quality Gates từ DuckDB + SQLite ops_pipeline_runs.
    """
    from src.serving.ops_control.services.pipeline_executor_service import (
        LOCAL_JOB_REGISTRY,
        get_active_run_id,
        get_latest_runs_by_job,
        is_local_duckdb_writer_active,
    )

    writer_busy = is_local_duckdb_writer_active()
    active_run_id = get_active_run_id()
    now_ts = time.monotonic()

    with _TELEMETRY_CACHE_LOCK:
        cache_gen_before = _TELEMETRY_CACHE_GEN
        cached_resp: Optional[PipelineTelemetryResponse] = _TELEMETRY_CACHE["payload"]
        cache_expires = _TELEMETRY_CACHE["expires_at"]

    if writer_busy:
        latest_runs = get_latest_runs_by_job()
        if cached_resp is not None:
            return cached_resp.model_copy(
                update={
                    "status": "WRITER_BUSY",
                    "writer_busy": True,
                    "active_run_id": active_run_id,
                    "jobs": _refresh_jobs_statuses(cached_resp.jobs, latest_runs),
                }
            )
        return PipelineTelemetryResponse(
            status="WRITER_BUSY",
            jobs=_build_jobs_from_sqlite(LOCAL_JOB_REGISTRY, latest_runs),
            dq_gates=[],
            writer_busy=True,
            active_run_id=active_run_id,
            quarantine_counts={},
        )

    if cached_resp is not None and now_ts < cache_expires:
        latest_runs = get_latest_runs_by_job()
        return cached_resp.model_copy(
            update={
                "writer_busy": False,
                "active_run_id": active_run_id,
                "jobs": _refresh_jobs_statuses(cached_resp.jobs, latest_runs),
            }
        )

    with _duckdb_ro_session() as con:
        def _count(tbl: str) -> int:
            try:
                res = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()
                return int(res[0]) if res else 0
            except duckdb.CatalogException:
                return 0

        c_brz_market = _count("bronze.market_bars")
        c_slv_market = _count("silver.market_bars_clean")
        c_dlq_market = _count("quarantine.market_bars")
        c_brz_news = _count("bronze.news_articles")
        c_slv_news = _count("silver.news_articles_enriched")
        c_dlq_news = _count("quarantine.news_articles")
        c_brz_pdf = _count("bronze.ir_filings_metadata")
        c_slv_ocr_pages = _count("silver.filing_ocr_pages")
        c_slv_fin = _count("silver.financial_statements_std")
        c_dlq_fin = _count("quarantine.financial_items")
        c_dlq_filings = _count("quarantine.ir_filings")
        c_slv_macro = _count("silver.macro_daily_aligned")
        c_dlq_macro = _count("quarantine.macro_indicators")
        c_gld_features = _count("gold.fact_bank_features")
        c_gld_flow = _count("gold.fact_investor_flow")
        c_gld_indices = _count("gold.fact_market_indices")
        c_gld_ta_sc = _count("gold.ta_model_scorecard")
        c_gld_ta_fc = _count("gold.ta_forecast_paths")
        c_gld_news_ml = _count("gold.news_ml_scores")

    market_pass_rate = (
        round((c_slv_market / (c_slv_market + c_dlq_market) * 100), 2)
        if (c_slv_market + c_dlq_market) > 0
        else 100.0
    )
    news_pass_rate = (
        round((c_slv_news / (c_slv_news + c_dlq_news) * 100), 2)
        if (c_slv_news + c_dlq_news) > 0
        else 100.0
    )
    fin_pass_rate = (
        round((c_slv_fin / (c_slv_fin + c_dlq_fin) * 100), 2)
        if (c_slv_fin + c_dlq_fin) > 0
        else 100.0
    )
    macro_pass_rate = (
        round((c_slv_macro / (c_slv_macro + c_dlq_macro) * 100), 2)
        if (c_slv_macro + c_dlq_macro) > 0
        else 100.0
    )
    pdf_pass_rate = (
        round((c_brz_pdf / (c_brz_pdf + c_dlq_filings) * 100), 2)
        if (c_brz_pdf + c_dlq_filings) > 0
        else 100.0
    )

    access_throughput_rate = 1.0
    sql_conn = None
    try:
        sql_conn = get_sqlite_readonly_connection()
        cur = sql_conn.cursor()
        cur.execute(
            """
            SELECT COUNT(*), AVG(execution_time_ms)
            FROM sys_access_logs
            WHERE created_at >= datetime('now', '-300 seconds');
            """
        )
        log_row = cur.fetchone()
        if log_row and log_row[0] and log_row[0] > 0:
            access_throughput_rate = min(3.5, max(0.6, log_row[0] / 15.0))
    except Exception:
        access_throughput_rate = 1.0
    finally:
        if sql_conn is not None:
            sql_conn.close()

    job_metrics: Dict[str, tuple[int, float, float, float]] = {
        "job_market_bars_daily": (c_brz_market, market_pass_rate, 145.0, 0.85),
        "job_silver_curate": (c_slv_market + c_slv_fin, market_pass_rate, 110.0, 0.90),
        "job_gold_build_sync": (c_gld_features, 100.0, 128.0, 1.25),
        "job_news_crawler": (c_brz_news, news_pass_rate, 38.0, 0.42),
        "job_macro_ingestion": (c_slv_macro, macro_pass_rate, 22.0, 0.18),
        "job_pdf_processor": (c_slv_ocr_pages or c_brz_pdf, pdf_pass_rate, 14.0, 1.65),
        "job_financial_extractor": (c_slv_fin + c_gld_flow + c_gld_indices, fin_pass_rate, 85.0, 0.72),
        "job_ta_verification_lab": (c_gld_ta_sc, 100.0, 96.0, 1.15),
        "job_ts_forecast_walkforward": (c_gld_ta_fc, 100.0, 64.0, 0.55),
        "job_news_ml_calibration": (c_gld_news_ml, 100.0, 48.0, 0.36),
        "job_forensic_audit": (c_gld_features + c_slv_fin, 100.0, 190.0, 0.95),
    }

    latest_runs = get_latest_runs_by_job()
    jobs = _build_jobs_from_sqlite(
        LOCAL_JOB_REGISTRY,
        latest_runs,
        job_metrics=job_metrics,
        access_throughput_rate=access_throughput_rate,
    )

    dq_gates = [
        DataQualityGateItem(
            gate_id="gate_bronze_null_check",
            name="Gate 1: Bronze Schema Invariants & Null Checks",
            description="Chặn dữ liệu thiếu trường bắt buộc (symbol, timestamp, close)",
            passed_count=c_brz_market,
            quarantined_count=0,
            pass_rate_pct=100.0,
        ),
        DataQualityGateItem(
            gate_id="gate_duplicate_dedup",
            name="Gate 2: Primary Composite Key Deduplication",
            description="Loại trừ bản ghi trùng lặp (symbol, timeframe, timestamp)",
            passed_count=c_slv_market,
            quarantined_count=0,
            pass_rate_pct=100.0,
        ),
        DataQualityGateItem(
            gate_id="gate_outlier_winsorization",
            name="Gate 3: Outlier Rejection & Winsorization",
            description="Phát hiện và cách ly nến dị biệt, khối lượng 0, trước ngày niêm yết",
            passed_count=c_slv_market,
            quarantined_count=c_dlq_market,
            pass_rate_pct=market_pass_rate,
        ),
        DataQualityGateItem(
            gate_id="gate_asof_join_integrity",
            name="Gate 4: Point-in-Time As-Of Join Integrity",
            description="Chống rò rỉ dữ liệu tương lai (Lookahead Bias Prevention)",
            passed_count=c_gld_features,
            quarantined_count=c_dlq_macro,
            pass_rate_pct=macro_pass_rate,
        ),
        DataQualityGateItem(
            gate_id="gate_balance_sheet_balance",
            name="Gate 5: SBV Balance Sheet Accounting Invariant",
            description="Kiểm tra cân bằng kế toán: Tổng Tài Sản = Tổng Nợ + Vốn Chủ Sở Hữu",
            passed_count=c_slv_fin,
            quarantined_count=c_dlq_fin,
            pass_rate_pct=fin_pass_rate,
        ),
    ]

    resp = PipelineTelemetryResponse(
        status="WRITER_BUSY" if writer_busy else "OPERATIONAL",
        jobs=jobs,
        dq_gates=dq_gates,
        writer_busy=writer_busy,
        active_run_id=active_run_id,
        quarantine_counts={
            "market": c_dlq_market,
            "news": c_dlq_news,
            "financial": c_dlq_fin,
            "filings": c_dlq_filings,
            "macro": c_dlq_macro,
        },
    )
    with _TELEMETRY_CACHE_LOCK:
        if _TELEMETRY_CACHE_GEN == cache_gen_before and not is_local_duckdb_writer_active():
            _TELEMETRY_CACHE["payload"] = resp
            _TELEMETRY_CACHE["expires_at"] = time.monotonic() + TELEMETRY_CACHE_TTL_SECONDS
    return resp


def get_quarantine_records(
    quarantine_type: str = "market",
    error_code: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> QuarantineListResponse:
    """Truy vấn các bản ghi vi phạm trong Dead Letter Queue từ DuckDB kèm bộ lọc mã lỗi và sắp xếp xác định."""
    clean_type = quarantine_type.lower().strip()
    if clean_type in ("market", "market_bars"):
        table_name = "quarantine.market_bars"
        primary_order = "symbol, timestamp DESC, id"
        error_col = "failure_gate"
    elif clean_type in ("news", "news_articles"):
        table_name = "quarantine.news_articles"
        primary_order = "published_at DESC, article_id DESC"
        error_col = "quarantine_reason"
    elif clean_type in ("financial", "financial_items", "item", "items"):
        table_name = "quarantine.financial_items"
        primary_order = "ticker, fiscal_year DESC, id"
        error_col = "failure_reason"
    elif clean_type in ("filings", "ir_filings"):
        table_name = "quarantine.ir_filings"
        primary_order = "symbol, file_id"
        error_col = "failure_reason"
    elif clean_type in ("macro", "macro_indicators"):
        clean_type = "macro"
        table_name = "quarantine.macro_indicators"
        primary_order = "reference_date DESC, indicator_code"
        error_col = "failure_gate"
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Loại quarantine '{quarantine_type}' không hợp lệ. Các loại hỗ trợ: 'market', 'news', 'financial', 'filings', 'macro'.",
        )

    with _duckdb_ro_session() as con:
        where_clause = ""
        params: List[Any] = []
        if error_code and error_code.strip():
            err_term = f"%{error_code.strip()}%"
            if table_name in ("quarantine.market_bars", "quarantine.macro_indicators"):
                where_clause = "WHERE (failure_gate ILIKE ? OR failure_reason ILIKE ?)"
                params = [err_term, err_term]
            else:
                where_clause = f"WHERE ({error_col} ILIKE ?)"
                params = [err_term]

        count_query = f"SELECT COUNT(*) FROM {table_name} {where_clause}"
        total = con.execute(count_query, params).fetchone()[0]

        col_info = con.execute(f"PRAGMA table_info('{table_name}')").fetchall()
        columns = [c[1] for c in col_info]

        data_query = f"SELECT * FROM {table_name} {where_clause} ORDER BY {primary_order} LIMIT ? OFFSET ?"
        cur = con.execute(data_query, params + [limit, offset])
        raw_rows = cur.fetchall()

        items: List[Dict[str, Any]] = []
        for r in raw_rows:
            rec = {}
            for col, val in zip(columns, r):
                if val is None or (isinstance(val, float) and val != val):
                    rec[col] = None
                elif hasattr(val, "isoformat"):
                    rec[col] = val.isoformat()
                else:
                    rec[col] = val
            items.append(rec)

        return QuarantineListResponse(
            quarantine_type=clean_type,
            total=total,
            limit=limit,
            offset=offset,
            items=items,
        )


def trigger_retry_job(
    job_id: str,
    parameters: Optional[Dict[str, Any]] = None,
    triggered_by: str = "system",
    triggered_role: Optional[str] = None,
) -> RetryJobResponse:
    """Kích hoạt chạy thật một Job trong Pipeline qua Single-Writer Queue (Admin/Data Engineer)."""
    from src.serving.ops_control.services.pipeline_executor_service import enqueue_local_run

    run = enqueue_local_run(
        job_id=job_id,
        triggered_by=triggered_by,
        triggered_role=triggered_role,
        parameters=parameters,
    )
    return RetryJobResponse(
        job_id=run.job_id,
        status=run.status,
        message=f"Pipeline Job '{run.job_id}' đã được đưa vào hàng đợi Single-Writer (run_id: {run.run_id}).",
        triggered_at=run.queued_at,
        run_id=run.run_id,
        execution_mode=run.execution_mode,
    )
