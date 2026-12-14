"""
src/serving/ops_control/routers/ops_governance_router.py
========================================================
FastAPI Endpoints for MDM, Living Data Catalog, Document Vault & Quarantine DLQ.
Adheres strictly to Level 4 Enterprise RBAC and Vectorized Query Delivery.
"""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, Query, HTTPException

from src.serving.ops_control.auth.dependencies import require_roles
from src.serving.ops_control.schemas.auth_schemas import UserInfo
from src.serving.ops_control.schemas.alert_schemas import AlertTestRequest, AlertTestResponse
from src.serving.ops_control.services.alerting_service import dispatch_test_alert
from src.serving.ops_control.schemas.governance_schemas import (
    CatalogDictionaryResponse,
    CatalogOverviewResponse,
    CatalogLineageResponse,
    DocumentListResponse,
    MdmTableDataResponse,
    MdmTableListResponse,
    PipelineTelemetryResponse,
    QuarantineListResponse,
    RetryJobRequest,
    RetryJobResponse,
    VerifySha256Request,
    VerifySha256Response,
)
from src.serving.ops_control.services.governance_service import (
    get_catalog_dictionary,
    get_catalog_lineage,
    get_catalog_overview,
    get_mdm_table_data,
    get_pipeline_telemetry,
    get_quarantine_records,
    list_documents,
    list_mdm_tables,
    trigger_retry_job,
    verify_random_documents_sha256,
)

governance_router = APIRouter()

ALL_AUTHENTICATED_ROLES = ["ROLE_ADMIN", "ROLE_DATA_ENGINEER", "ROLE_AUDITOR", "ROLE_VIEWER"]
OPS_OPERATOR_ROLES = ["ROLE_ADMIN", "ROLE_DATA_ENGINEER"]
AUDIT_VERIFY_ROLES = ["ROLE_ADMIN", "ROLE_DATA_ENGINEER", "ROLE_AUDITOR"]


# ==============================================================================
# 1. PHÂN HỆ MASTER DATA MANAGEMENT (MDM)
# ==============================================================================

@governance_router.get(
    "/mdm/tables",
    response_model=MdmTableListResponse,
    tags=["Ops Master Data Management"],
    summary="Danh sách 9 bảng danh mục chuẩn hóa MDM",
)
def get_mdm_tables_list(
    current_user: UserInfo = Depends(require_roles(AUDIT_VERIFY_ROLES)),
):
    """Truy vấn danh mục 9 bảng MDM chuẩn hóa cùng tổng số lượng bản ghi."""
    return list_mdm_tables()


@governance_router.get(
    "/mdm/{table_name}",
    response_model=MdmTableDataResponse,
    tags=["Ops Master Data Management"],
    summary="Truy vấn dữ liệu chi tiết bảng MDM (Phân trang & Tìm kiếm)",
)
def get_mdm_table_records(
    table_name: str,
    limit: int = Query(50, ge=1, le=200, description="Số lượng bản ghi tối đa"),
    offset: int = Query(0, ge=0, description="Vị trí bắt đầu"),
    search: Optional[str] = Query(None, description="Từ khóa tìm kiếm"),
    current_user: UserInfo = Depends(require_roles(AUDIT_VERIFY_ROLES)),
):
    """Truy vấn dữ liệu chi tiết của một bảng MDM cụ thể."""
    return get_mdm_table_data(table_name=table_name, limit=limit, offset=offset, search=search)


# ==============================================================================
# 2. PHÂN HỆ LIVING DATA CATALOG & LINEAGE
# ==============================================================================

@governance_router.get(
    "/catalog/overview",
    response_model=CatalogOverviewResponse,
    tags=["Ops Living Data Catalog"],
    summary="Toàn cảnh Living Data Catalog 5 Schemas",
)
def get_catalog_summary(
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    """Truy vấn toàn cảnh Data Catalog phân nhóm theo 5 schemas Medallion."""
    return get_catalog_overview()


@governance_router.get(
    "/catalog/dictionary/{table_name}",
    response_model=CatalogDictionaryResponse,
    tags=["Ops Living Data Catalog"],
    summary="Từ điển dữ liệu chi tiết (Cột, kiểu dữ liệu, ràng buộc)",
)
def get_table_dictionary(
    table_name: str,
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    """Truy vấn từ điển dữ liệu cột, kiểu dữ liệu và thuộc tính null của bảng."""
    return get_catalog_dictionary(table_name=table_name)


@governance_router.get(
    "/catalog/lineage",
    response_model=CatalogLineageResponse,
    tags=["Ops Living Data Catalog"],
    summary="Đồ thị luồng dữ liệu 4 tầng tương tác (Data Lineage DAG)",
)
def get_pipeline_lineage(
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    """Truy vấn cấu trúc đồ thị DAG thể hiện luồng chuyển hóa từ Source -> Gold."""
    return get_catalog_lineage()


# ==============================================================================
# 3. PHÂN HỆ DOCUMENT VAULT & SHA-256 VERIFICATION
# ==============================================================================

@governance_router.get(
    "/documents",
    response_model=DocumentListResponse,
    tags=["Ops Document Vault"],
    summary="Danh mục 12.176 filings BCTC & Báo cáo thường niên",
)
def get_documents_list(
    symbol: Optional[str] = Query(None, description="Lọc theo mã ngân hàng"),
    year: Optional[int] = Query(None, description="Lọc theo năm tài chính"),
    report_type: Optional[str] = Query(None, description="Lọc theo loại báo cáo"),
    limit: int = Query(50, ge=1, le=200, description="Số lượng bản ghi tối đa"),
    offset: int = Query(0, ge=0, description="Vị trí bắt đầu"),
    current_user: UserInfo = Depends(require_roles(AUDIT_VERIFY_ROLES)),
):
    """Truy vấn danh mục tài liệu BCTC kiểm toán và công bố thông tin."""
    return list_documents(symbol=symbol, year=year, report_type=report_type, limit=limit, offset=offset)


@governance_router.post(
    "/documents/verify-sha256",
    response_model=VerifySha256Response,
    tags=["Ops Document Vault"],
    summary="Đối soát mã băm SHA-256 nhị phân của tập tin trên đĩa cứng",
)
def verify_documents_sha256(
    request: VerifySha256Request,
    current_user: UserInfo = Depends(require_roles(AUDIT_VERIFY_ROLES)),
):
    """Lấy mẫu ngẫu nhiên các file PDF trên đĩa, tính toán lại mã hash và đối chiếu cơ sở dữ liệu."""
    return verify_random_documents_sha256(sample_size=request.sample_size)


# ==============================================================================
# 4. PHÂN HỆ PIPELINE TELEMETRY & QUARANTINE DLQ
# ==============================================================================

@governance_router.get(
    "/pipeline/telemetry",
    response_model=PipelineTelemetryResponse,
    tags=["Ops Pipeline & Telemetry"],
    summary="Trạng thái 5 Core Jobs và 5 Cổng PySpark Data Quality Gates",
)
def get_pipeline_telemetry_status(
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    """Truy vấn sức khỏe thời gian thực của các tác vụ đường ống và cổng kiểm định."""
    return get_pipeline_telemetry()


@governance_router.get(
    "/quarantine/records",
    response_model=QuarantineListResponse,
    tags=["Ops Quarantine DLQ"],
    summary="Truy vấn kho bản ghi vi phạm trong Dead Letter Queue",
)
def get_quarantine_items(
    type: str = Query("market", description="Phân loại: 'market', 'news', 'financial'"),
    error_code: Optional[str] = Query(None, description="Lọc theo mã lỗi vi phạm"),
    limit: int = Query(50, ge=1, le=200, description="Số lượng bản ghi tối đa"),
    offset: int = Query(0, ge=0, description="Vị trí bắt đầu"),
    current_user: UserInfo = Depends(require_roles(AUDIT_VERIFY_ROLES)),
):
    """Truy vấn danh sách bản ghi vi phạm cách ly (92.4k nến vi phạm, tin tức rác)."""
    return get_quarantine_records(quarantine_type=type, error_code=error_code, limit=limit, offset=offset)


@governance_router.post(
    "/pipeline/retry-job",
    response_model=RetryJobResponse,
    tags=["Ops Pipeline & Telemetry"],
    summary="Kích hoạt chạy lại tác vụ Pipeline bị lỗi",
)
def retry_pipeline_job(
    request: RetryJobRequest,
    current_user: UserInfo = Depends(require_roles(OPS_OPERATOR_ROLES)),
):
    """Kích hoạt chạy lại Pipeline Job qua hàng đợi Single-Writer (Admin/DE)."""
    role_str = ",".join(current_user.roles or [])
    return trigger_retry_job(
        job_id=request.job_id,
        parameters=request.parameters,
        triggered_by=current_user.username,
        triggered_role=role_str,
    )


@governance_router.post(
    "/telemetry/test-alert",
    response_model=AlertTestResponse,
    tags=["Ops Pipeline & Telemetry"],
    summary="Thử nghiệm gửi tin nhắn cảnh báo khẩn cấp tới Telegram Webhook (< 500ms)",
)
def test_send_alert(
    request: AlertTestRequest,
    current_user: UserInfo = Depends(require_roles(OPS_OPERATOR_ROLES)),
):
    """Gửi cảnh báo khẩn cấp kiểm thử tới Telegram. Yêu cầu quyền ROLE_ADMIN hoặc ROLE_DATA_ENGINEER."""
    return dispatch_test_alert(req=request)
