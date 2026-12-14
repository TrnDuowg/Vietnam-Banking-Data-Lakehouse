"""Pydantic contracts for Portal 2 Production DE & Security Monitoring."""

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel


class TableSlaItem(BaseModel):
    table_name: str
    layer: str
    cadence: str
    latest_date: Optional[str] = None
    expected_date: Optional[str] = None
    lag_days: Optional[int] = None
    row_count: int = 0
    covered_banks: Optional[int] = None
    expected_banks: Optional[int] = None
    status: str  # PASS, WARN, BREACH, DEGRADED
    note: Optional[str] = None


class StorageHealthSummary(BaseModel):
    storage_root: str
    free_disk_gb: float
    total_disk_gb: float
    gold_parquet_files: int
    gold_parquet_mb: float
    spillover_lines: int
    spillover_file_exists: bool


class SlaFreshnessResponse(BaseModel):
    overall_status: str  # PASS, WARN, BREACH, DEGRADED
    checked_at: str
    expected_eod_date: str
    cache_ttl_seconds: int
    error_detail: Optional[str] = None
    tables: List[TableSlaItem]
    storage: StorageHealthSummary


class OffendingIpItem(BaseModel):
    client_ip: str
    error_count: int
    count_401: int
    count_403: int
    count_429: int
    count_5xx: int
    last_seen: Optional[str] = None


class AuditQueueHealth(BaseModel):
    current_queue_size: int
    dropped_logs_count: int
    flusher_backoff_seconds: float
    spillover_lines: int


class SecurityWatchResponse(BaseModel):
    alert_level: str  # NORMAL, ELEVATED, CRITICAL
    checked_at: str
    window_hours: int
    total_requests_24h: int
    failed_logins_401_24h: int
    rbac_denied_403_24h: int
    rate_limit_429_24h: int
    server_errors_5xx_24h: int
    avg_latency_ms_24h: float
    p95_latency_ms_24h: float
    top_offending_ips: List[OffendingIpItem]
    audit_queue: AuditQueueHealth
