"""
src/serving/ops_control/routers/ops_audit_router.py
===================================================
FastAPI Endpoints for Access Audit Trail Ledger & Real-time Telemetry.
Accessible exclusively to ROLE_ADMIN and ROLE_AUDITOR.
"""

from __future__ import annotations

import sqlite3
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, HTTPException

from src.serving.ops_control.auth.dependencies import require_roles
from src.serving.ops_control.schemas.auth_schemas import UserInfo
from src.serving.ops_control.db.connection import get_sqlite_connection
from src.serving.ops_control.middleware.audit_buffer import (
    audit_queue,
    get_dropped_logs_count,
    get_flusher_backoff_seconds,
)
from src.serving.ops_control.schemas.audit_schemas import (
    AuditLogItem,
    AuditLogListResponse,
    AuditStatsResponse,
)

audit_router = APIRouter(tags=["Ops Security & Audit Logs"])


@audit_router.get(
    "",
    response_model=AuditLogListResponse,
    summary="Truy vấn danh sách sổ cái log kiểm toán (Phân trang, bộ lọc mã lỗi & tìm kiếm)",
)
def get_audit_logs(
    limit: int = Query(50, ge=1, le=200, description="Số lượng bản ghi tối đa"),
    offset: int = Query(0, ge=0, description="Vị trí bắt đầu phân trang"),
    status_code: Optional[int] = Query(None, description="Lọc theo mã phản hồi HTTP (200, 401, 403, 500)"),
    search: Optional[str] = Query(None, description="Tìm kiếm theo endpoint hoặc username"),
    current_user: UserInfo = Depends(require_roles(["ROLE_ADMIN", "ROLE_AUDITOR"])),
):
    """
    Truy vấn sổ cái sys_access_logs với hỗ trợ phân trang và tìm kiếm.
    Yêu cầu vai trò: ROLE_ADMIN hoặc ROLE_AUDITOR.
    """
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()

        where_clauses: List[str] = []
        params: List[object] = []

        if status_code is not None:
            where_clauses.append("status_code = ?")
            params.append(status_code)

        if search:
            search_pattern = f"%{search.strip()}%"
            where_clauses.append("(endpoint LIKE ? OR username LIKE ?)")
            params.extend([search_pattern, search_pattern])

        where_str = ""
        if where_clauses:
            where_str = "WHERE " + " AND ".join(where_clauses)

        # 1. Đếm tổng số bản ghi khớp điều kiện
        count_query = f"SELECT COUNT(*) FROM sys_access_logs {where_str};"
        cursor.execute(count_query, params)
        total = cursor.fetchone()[0]

        # 2. Truy vấn chi tiết danh sách theo thứ tự thời gian giảm dần
        data_query = f"""
            SELECT log_id, user_id, username, role_code, endpoint, http_method,
                   status_code, client_ip, execution_time_ms, request_payload_snippet,
                   error_message, created_at
            FROM sys_access_logs
            {where_str}
            ORDER BY log_id DESC
            LIMIT ? OFFSET ?;
        """
        cursor.execute(data_query, params + [limit, offset])
        rows = cursor.fetchall()

        items = [
            AuditLogItem(
                log_id=row[0],
                user_id=row[1],
                username=row[2],
                role_code=row[3],
                endpoint=row[4],
                http_method=row[5],
                status_code=row[6],
                client_ip=row[7],
                execution_time_ms=row[8] if row[8] is not None else 0.0,
                request_payload_snippet=row[9],
                error_message=row[10],
                created_at=str(row[11]),
            )
            for row in rows
        ]

        return AuditLogListResponse(
            total=total,
            limit=limit,
            offset=offset,
            items=items,
        )
    except sqlite3.OperationalError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Lỗi truy vấn cơ sở dữ liệu kiểm toán SQLite: {e}",
        )
    finally:
        conn.close()


@audit_router.get(
    "/stats",
    response_model=AuditStatsResponse,
    summary="Thống kê lưu lượng và chỉ số đo lường kiểm toán thời gian thực",
)
def get_audit_stats(
    current_user: UserInfo = Depends(require_roles(["ROLE_ADMIN", "ROLE_AUDITOR"])),
):
    """
    Trả về các chỉ số đo lường an ninh hệ thống và trạng thái hàng đợi:
    - Tổng số request đã ghi nhận
    - Số lỗi 4xx/5xx
    - Thời gian phản hồi trung bình (ms)
    - Kích thước hàng đợi in-memory hiện tại
    - Số log bị drop do hàng đợi đầy
    - Thời gian backoff của flusher khi SQLite bị lock
    """
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()

        # 1. Tổng request
        cursor.execute("SELECT COUNT(*) FROM sys_access_logs;")
        total_requests = cursor.fetchone()[0]

        # 2. Số request lỗi (4xx và 5xx)
        cursor.execute("SELECT COUNT(*) FROM sys_access_logs WHERE status_code >= 400;")
        error_count = cursor.fetchone()[0]

        # 3. Latency trung bình
        cursor.execute("SELECT AVG(execution_time_ms) FROM sys_access_logs;")
        avg_latency_raw = cursor.fetchone()[0]
        avg_latency = round(float(avg_latency_raw), 2) if avg_latency_raw is not None else 0.0

        return AuditStatsResponse(
            total_requests_recorded=total_requests,
            error_4xx_5xx_count=error_count,
            average_latency_ms=avg_latency,
            current_queue_size=audit_queue.qsize(),
            dropped_logs_count=get_dropped_logs_count(),
            flusher_backoff_seconds=get_flusher_backoff_seconds(),
        )
    except sqlite3.OperationalError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Lỗi truy vấn chỉ số kiểm toán SQLite: {e}",
        )
    finally:
        conn.close()
