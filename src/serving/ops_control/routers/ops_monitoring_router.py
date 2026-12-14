"""FastAPI router for Portal 2 Production DE SLA Freshness & Security Watchdog."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.serving.ops_control.auth.dependencies import require_roles

ALL_AUTHENTICATED_ROLES = ["ROLE_ADMIN", "ROLE_DATA_ENGINEER", "ROLE_AUDITOR", "ROLE_VIEWER"]
from src.serving.ops_control.schemas.auth_schemas import UserInfo
from src.serving.ops_control.schemas.monitoring_schemas import (
    SecurityWatchResponse,
    SlaFreshnessResponse,
)
from src.serving.ops_control.services.monitoring_service import (
    get_security_watch,
    get_sla_freshness,
)

monitoring_router = APIRouter()


@monitoring_router.get(
    "/sla-freshness",
    response_model=SlaFreshnessResponse,
    tags=["Ops Monitoring & SLA"],
    summary="Kiểm tra độ tươi dữ liệu (SLA Freshness), độ phủ 27 ngân hàng và sức khỏe lưu trữ",
)
def read_sla_freshness(
    force_refresh: bool = Query(False, description="Bỏ qua cache 30s để truy vấn trực tiếp"),
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    return get_sla_freshness(force_refresh=force_refresh)


@monitoring_router.get(
    "/security-watch",
    response_model=SecurityWatchResponse,
    tags=["Ops Monitoring & Security"],
    summary="Giám sát bất thường an ninh (401/403/429/5xx), P95 latency và Audit Queue (Admin/Auditor)",
)
def read_security_watch(
    window_hours: int = Query(24, ge=1, le=168, description="Cửa sổ quan sát theo giờ (1–168h)"),
    current_user: UserInfo = Depends(require_roles(["ROLE_ADMIN", "ROLE_AUDITOR"])),
):
    return get_security_watch(window_hours=window_hours)
