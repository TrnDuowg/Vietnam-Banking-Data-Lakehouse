"""
src/serving/ops_control/schemas/governance_schemas.py
=====================================================
Pydantic V2 Schemas for Enterprise DataOps, Living Data Catalog,
Master Data Management (MDM), Document Vault, and Quarantine Dead Letter Queue.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# ==============================================================================
# 1. MDM SCHEMAS
# ==============================================================================

class MdmTableSummary(BaseModel):
    table_name: str
    schema_name: str = "mdm"
    row_count: int
    description: str


class MdmTableListResponse(BaseModel):
    total: int
    tables: List[MdmTableSummary]


class MdmTableDataResponse(BaseModel):
    table_name: str
    total: int
    limit: int
    offset: int
    columns: List[str]
    rows: List[Dict[str, Any]]


# ==============================================================================
# 2. LIVING DATA CATALOG & LINEAGE SCHEMAS
# ==============================================================================

class CatalogTableItem(BaseModel):
    table_name: str
    schema_name: str
    table_type: str
    row_count: int
    description: Optional[str] = None


class CatalogSchemaGroup(BaseModel):
    schema_name: str
    description: str
    table_count: int
    tables: List[CatalogTableItem]


class CatalogOverviewResponse(BaseModel):
    total_tables: int
    total_schemas: int
    schemas: List[CatalogSchemaGroup]


class CatalogDictionaryColumn(BaseModel):
    column_name: str
    data_type: str
    is_nullable: bool = True
    description: Optional[str] = None


class CatalogDictionaryResponse(BaseModel):
    table_name: str
    schema_name: str
    row_count: int
    columns: List[CatalogDictionaryColumn]


class LineageNode(BaseModel):
    id: str
    label: str
    layer: str
    type: str


class LineageEdge(BaseModel):
    source: str
    target: str
    label: Optional[str] = None


class CatalogLineageResponse(BaseModel):
    nodes: List[LineageNode]
    edges: List[LineageEdge]


# ==============================================================================
# 3. DOCUMENT VAULT & SHA-256 SCHEMAS
# ==============================================================================

class DocumentItem(BaseModel):
    file_id: str
    symbol: str
    fiscal_year: int
    report_period: Optional[str] = None
    report_type: Optional[str] = None
    file_name: str
    file_size_bytes: int
    sha256_checksum: str
    source_portal: Optional[str] = None
    ingested_at: Optional[str] = None


class DocumentListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[DocumentItem]


class VerifySha256Request(BaseModel):
    sample_size: int = Field(5, ge=1, le=20, description="Số lượng file lấy mẫu ngẫu nhiên để băm lại")


class VerifySha256ResultItem(BaseModel):
    file_id: str
    file_name: str
    symbol: str
    file_path: str
    stored_sha256: str
    computed_sha256: str
    is_match: bool


class VerifySha256Response(BaseModel):
    total_checked: int
    all_passed: bool
    results: List[VerifySha256ResultItem]


# ==============================================================================
# 4. PIPELINE TELEMETRY & QUARANTINE DLQ SCHEMAS
# ==============================================================================

class PipelineJobItem(BaseModel):
    job_id: str
    name: str
    layer: str
    status: str
    last_run: str
    records_processed: int
    success_rate_pct: float
    throughput_records_sec: float = Field(default=0.0, description="Thông lượng xử lý tức thời (bản ghi/giây) điều khiển tốc độ animation dòng chảy")
    throughput_mb_sec: float = Field(default=0.0, description="Lưu lượng truyền dẫn tức thời (MB/s)")
    default_airflow_dag_id: Optional[str] = None
    last_run_id: Optional[str] = None
    last_exit_code: Optional[int] = None
    requires_duckdb_write: bool = True


class DataQualityGateItem(BaseModel):
    gate_id: str
    name: str
    description: str
    passed_count: int
    quarantined_count: int
    pass_rate_pct: float


class PipelineTelemetryResponse(BaseModel):
    status: str
    jobs: List[PipelineJobItem]
    dq_gates: List[DataQualityGateItem]
    writer_busy: bool = False
    active_run_id: Optional[str] = None
    quarantine_counts: Dict[str, int] = Field(default_factory=dict)


class QuarantineListResponse(BaseModel):
    quarantine_type: str
    total: int
    limit: int
    offset: int
    items: List[Dict[str, Any]]


class RetryJobRequest(BaseModel):
    job_id: str
    parameters: Optional[Dict[str, Any]] = None


class RetryJobResponse(BaseModel):
    job_id: str
    status: str
    message: str
    triggered_at: str
    run_id: Optional[str] = None
    execution_mode: str = "LOCAL_CLI"
