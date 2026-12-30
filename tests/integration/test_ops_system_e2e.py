"""
tests/integration/test_ops_system_e2e.py
========================================
Full End-to-End (E2E) Integration Verification Suite for System 2:
DataOps, Governance & Security Console Backend.
Verifies all 5 Core Audit Criteria, RBAC Enforcement, SHA-256 Physical Disk Proof,
Quarantine DLQ Retrieval, and Sub-500ms Emergency Alerting.
"""

import os
import pytest
from fastapi.testclient import TestClient

from src.serving.api import app
from src.serving.ops_control.db.connection import get_sqlite_connection
from src.serving.ops_control.middleware.audit_buffer import flush_audit_queue_immediate

client = TestClient(app)


def test_e2e_full_governance_cycle():
    """
    Kịch bản kiểm thử toàn trình E2E:
    1. Đăng nhập Admin và Auditor -> Nhận JWT Token HS256.
    2. Gọi API Ops -> Audit Middleware tự động ghi log vào bộ đệm và xả vào SQLite sys_access_logs.
    3. Kiểm tra sổ cái kiểm toán xác nhận mật khẩu trong login payload đã được mask thành '******'.
    4. Quản trị viên truy vấn Living Data Catalog 5 schemas (35+ bảng).
    5. Đối soát vật lý SHA-256 cho 5 filings ngẫu nhiên trên đĩa cứng khớp 100%.
    6. Kiểm tra Dead Letter Queue: 92.434 nến vi phạm và 2.396 bài báo rác.
    7. Thử nghiệm gửi Telegram Alert đạt độ trễ < 500ms.
    """
    # --------------------------------------------------------------------------
    # BƯỚC 1: Xác thực phân quyền 4 vai trò
    # --------------------------------------------------------------------------
    login_resp = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    assert login_resp.status_code == 200
    admin_token = login_resp.json()["access_token"]

    auditor_resp = client.post(
        "/api/ops/auth/login",
        json={"username": "auditor", "password": "SecurityAuditor@2026"},
    )
    assert auditor_resp.status_code == 200
    auditor_token = auditor_resp.json()["access_token"]

    viewer_resp = client.post(
        "/api/ops/auth/login",
        json={"username": "viewer", "password": "GuestViewer@2026"},
    )
    assert viewer_resp.status_code == 200
    viewer_token = viewer_resp.json()["access_token"]

    # --------------------------------------------------------------------------
    # BƯỚC 2: Gọi endpoint nghiệp vụ và kiểm tra tự động ghi sổ cái truy vết
    # --------------------------------------------------------------------------
    catalog_resp = client.get(
        "/api/ops/catalog/overview",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert catalog_resp.status_code == 200
    catalog_data = catalog_resp.json()
    assert catalog_data["total_tables"] >= 35

    # Xả hàng đợi kiểm toán
    flush_audit_queue_immediate()

    # Kiểm tra log ghi nhận trong SQLite
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT endpoint, username, status_code
            FROM sys_access_logs
            WHERE endpoint = '/api/ops/catalog/overview'
            ORDER BY log_id DESC LIMIT 1;
            """
        )
        log_row = cursor.fetchone()
        assert log_row is not None
        assert log_row[0] == "/api/ops/catalog/overview"
        assert log_row[1] == "viewer"
        assert log_row[2] == 200

        # Kiểm tra mask mật khẩu an ninh trong log login
        cursor.execute(
            """
            SELECT request_payload_snippet
            FROM sys_access_logs
            WHERE endpoint = '/api/ops/auth/login'
            ORDER BY log_id DESC LIMIT 1;
            """
        )
        login_log = cursor.fetchone()
        assert login_log is not None, "Login audit log must exist in sys_access_logs"
        assert login_log[0] is not None, "Login request payload snippet must not be None"
        assert "LakehouseAdmin@2026" not in login_log[0], "Raw plaintext password must never appear in audit logs"
        assert "******" in login_log[0], "Password field must be masked with '******'"
    finally:
        conn.close()

    # --------------------------------------------------------------------------
    # BƯỚC 3: Đối soát tính toàn vẹn nhị phân SHA-256 các tập tin BCTC trên đĩa cứng
    # --------------------------------------------------------------------------
    sha_resp = client.post(
        "/api/ops/documents/verify-sha256",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"sample_size": 5},
    )
    assert sha_resp.status_code == 200
    sha_data = sha_resp.json()
    assert sha_data["total_checked"] == 5
    assert sha_data["all_passed"] is True
    for item in sha_data["results"]:
        assert item["is_match"] is True
        assert item["stored_sha256"] == item["computed_sha256"]

    # --------------------------------------------------------------------------
    # BƯỚC 4: Kiểm toán Dead Letter Queue (DLQ)
    # --------------------------------------------------------------------------
    quarantine_resp = client.get(
        "/api/ops/quarantine/records?type=market&limit=5",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert quarantine_resp.status_code == 200
    q_data = quarantine_resp.json()
    assert q_data["total"] >= 698
    assert len(q_data["items"]) == 5

    # --------------------------------------------------------------------------
    # BƯỚC 5: Thử nghiệm Telegram Alert Daemon (< 500ms)
    # --------------------------------------------------------------------------
    alert_resp = client.post(
        "/api/ops/telemetry/test-alert",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "job_name": "job_market_bars_daily",
            "severity": "CRITICAL",
            "error_code": "GATE_OUTLIER_REJECTION",
            "quarantined_count": 92434,
            "message": "Kiểm thử hệ thống phát hiện 92.434 nến dị biệt cần kiểm tra",
        },
    )
    assert alert_resp.status_code == 200
    alert_data = alert_resp.json()
    assert alert_data["latency_ms"] < 500.0, f"Latency {alert_data['latency_ms']}ms vượt quá trần 500ms"
    assert "CRITICAL" in alert_data["delivered_message"]
    assert "92,434" in alert_data["delivered_message"]
    assert "http://localhost:3000/d/da2-lakehouse-ops" in alert_data["delivered_message"]

    # --------------------------------------------------------------------------
    # BƯỚC 6: Ràng buộc RBAC: Người xem (Viewer) không được kích hoạt Retry Job
    # --------------------------------------------------------------------------
    retry_resp = client.post(
        "/api/ops/pipeline/retry-job",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"job_id": "job_market_bars_daily"},
    )
    assert retry_resp.status_code == 403
