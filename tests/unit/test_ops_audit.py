"""
tests/unit/test_ops_audit.py
============================
Anti-Gaming TDD Suite for Task 2.3:
Access Audit Logging Middleware (Async In-Memory Batch Buffer, RAM Guard, Redaction & Recovery).
"""

import asyncio
import json
import pytest
from fastapi.testclient import TestClient

from src.serving.api import app
from src.serving.ops_control.db.connection import get_sqlite_connection
from src.serving.ops_control.middleware.audit_buffer import (
    audit_queue,
    flush_audit_queue_immediate,
    enqueue_audit_log,
    mask_sensitive_payload,
    EXCLUDED_AUDIT_PATHS,
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_audit_state():
    """Ensure audit queue is flushed and database state is consistent before each test."""
    flush_audit_queue_immediate()
    yield
    flush_audit_queue_immediate()


def test_sensitive_payload_masking():
    """Verify that sensitive keys like password, token, secret are masked to '******'."""
    raw_payload = json.dumps({"username": "admin", "password": "SuperSecretPassword123!", "role": "ROLE_ADMIN"})
    masked = mask_sensitive_payload(raw_payload)
    
    assert "SuperSecretPassword123!" not in masked
    assert "******" in masked
    assert "admin" in masked


def test_excluded_paths_constant():
    """Verify that standard probe endpoints are defined in EXCLUDED_AUDIT_PATHS."""
    assert "/health" in EXCLUDED_AUDIT_PATHS
    assert "/docs" in EXCLUDED_AUDIT_PATHS
    assert "/openapi.json" in EXCLUDED_AUDIT_PATHS


def test_audit_middleware_records_request():
    """Verify that a request to an active API endpoint is recorded in sys_access_logs."""
    # 1. Trigger an API request
    resp = client.get("/api/market/sector-pulse")
    assert resp.status_code == 200

    # 2. Flush queue to SQLite
    flush_audit_queue_immediate()

    # 3. Verify in SQLite
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT endpoint, http_method, status_code
            FROM sys_access_logs
            WHERE endpoint = '/api/market/sector-pulse'
            ORDER BY log_id DESC LIMIT 1;
            """
        )
        row = cursor.fetchone()
        assert row is not None, "Request to /api/market/sector-pulse must be logged in sys_access_logs"
        assert row[0] == "/api/market/sector-pulse"
        assert row[1] == "GET"
        assert row[2] == 200
    finally:
        conn.close()


def test_excluded_paths_not_recorded():
    """Verify that health check and docs requests are bypassed and never logged."""
    conn = get_sqlite_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM sys_access_logs WHERE endpoint IN ('/health', '/api/health');")
    count_before = cursor.fetchone()[0]
    conn.close()

    # Call /health multiple times
    client.get("/health")
    client.get("/api/health")

    flush_audit_queue_immediate()

    conn = get_sqlite_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM sys_access_logs WHERE endpoint IN ('/health', '/api/health');")
    count_after = cursor.fetchone()[0]
    conn.close()

    assert count_after == count_before, "Health check calls must be excluded from audit logs"


def test_audit_logs_query_endpoint_rbac():
    """Verify that /api/ops/audit-logs is accessible to ADMIN and AUDITOR, but forbidden to VIEWER."""
    # 1. Login as Auditor
    auditor_login = client.post(
        "/api/ops/auth/login",
        json={"username": "auditor", "password": "SecurityAuditor@2026"},
    )
    auditor_token = auditor_login.json()["access_token"]

    # 2. Login as Viewer
    viewer_login = client.post(
        "/api/ops/auth/login",
        json={"username": "viewer", "password": "GuestViewer@2026"},
    )
    viewer_token = viewer_login.json()["access_token"]

    # Auditor -> 200 OK
    resp_auditor = client.get(
        "/api/ops/audit-logs?limit=10",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp_auditor.status_code == 200
    data = resp_auditor.json()
    assert "items" in data
    assert "total" in data

    # Viewer -> 403 Forbidden
    resp_viewer = client.get(
        "/api/ops/audit-logs",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp_viewer.status_code == 403


def test_audit_stats_endpoint():
    """Verify that /api/ops/audit-logs/stats returns telemetry and queue metrics."""
    admin_login = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    admin_token = admin_login.json()["access_token"]

    resp = client.get(
        "/api/ops/audit-logs/stats",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp.status_code == 200
    stats = resp.json()
    assert "total_requests_recorded" in stats
    assert "current_queue_size" in stats
    assert "dropped_logs_count" in stats
    assert "flusher_backoff_seconds" in stats


def test_drop_oldest_queue_overflow_guard():
    """Verify that when audit_queue hits capacity, oldest log is dropped to protect RAM."""
    from src.serving.ops_control.middleware.audit_buffer import (
        get_dropped_logs_count,
        set_queue_maxsize_for_test,
    )

    # Temporarily set maxsize to 3 for deterministic unit testing
    set_queue_maxsize_for_test(3)
    try:
        enqueue_audit_log({"endpoint": "/api/test/1", "http_method": "GET", "status_code": 200})
        enqueue_audit_log({"endpoint": "/api/test/2", "http_method": "GET", "status_code": 200})
        enqueue_audit_log({"endpoint": "/api/test/3", "http_method": "GET", "status_code": 200})

        dropped_before = get_dropped_logs_count()

        # Enqueue 4th item - queue is full, must drop /api/test/1
        enqueue_audit_log({"endpoint": "/api/test/4", "http_method": "GET", "status_code": 200})

        dropped_after = get_dropped_logs_count()
        assert dropped_after == dropped_before + 1, "Must increment dropped count by 1"

        # Drain queue items and verify /api/test/1 was indeed dropped
        items = []
        while not audit_queue.empty():
            items.append(audit_queue.get_nowait())

        endpoints = [it["endpoint"] for it in items]
        assert "/api/test/1" not in endpoints
        assert "/api/test/4" in endpoints
    finally:
        set_queue_maxsize_for_test(10000)
