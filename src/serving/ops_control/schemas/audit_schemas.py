"""
src/serving/ops_control/schemas/audit_schemas.py
================================================
Pydantic V2 Schemas for Ops Control Audit Logs and Security Telemetry.
"""

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class AuditLogItem(BaseModel):
    log_id: int
    user_id: Optional[str] = None
    username: Optional[str] = None
    role_code: Optional[str] = None
    endpoint: str
    http_method: str
    status_code: int
    client_ip: Optional[str] = None
    execution_time_ms: float
    request_payload_snippet: Optional[str] = None
    error_message: Optional[str] = None
    created_at: str


class AuditLogListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[AuditLogItem]


class AuditStatsResponse(BaseModel):
    total_requests_recorded: int
    error_4xx_5xx_count: int
    average_latency_ms: float
    current_queue_size: int
    dropped_logs_count: int
    flusher_backoff_seconds: float
