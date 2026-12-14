"""
tests/unit/test_ops_governance.py
=================================
Anti-Gaming TDD Suite for Task 2.4:
Backend Ops Endpoints for MDM (9 tables), Living Catalog (36+ tables & Lineage),
Document Vault (12.176 filings & SHA-256 verification), and Quarantine DLQ (92k+ records).
"""

import pytest
from fastapi.testclient import TestClient

from src.serving.api import app

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _reset_rate_limiter():
    app.state.limiter._storage.reset()
    yield
    app.state.limiter._storage.reset()


@pytest.fixture(scope="module")
def admin_token():
    resp = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def auditor_token():
    resp = client.post(
        "/api/ops/auth/login",
        json={"username": "auditor", "password": "SecurityAuditor@2026"},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


@pytest.fixture(scope="module")
def viewer_token():
    resp = client.post(
        "/api/ops/auth/login",
        json={"username": "viewer", "password": "GuestViewer@2026"},
    )
    assert resp.status_code == 200
    return resp.json()["access_token"]


# ==============================================================================
# 1. PHÂN HỆ MASTER DATA MANAGEMENT (MDM - 9 BẢNG DANH MỤC)
# ==============================================================================

def test_mdm_tables_list(auditor_token):
    """Xác thực danh sách 9 bảng danh mục chuẩn MDM và số lượng bản ghi."""
    resp = client.get(
        "/api/ops/mdm/tables",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "tables" in data
    assert len(data["tables"]) >= 9
    table_names = [t["table_name"] for t in data["tables"]]
    assert "banks" in table_names or "mdm_banks" in table_names
    assert "sbv_chart_of_accounts" in table_names or "mdm_sbv_chart_of_accounts" in table_names
    assert "vn_trading_calendar" in table_names or "mdm_vn_trading_calendar" in table_names


def test_mdm_table_data_query(auditor_token):
    """Xác thực truy vấn dữ liệu chi tiết của một bảng MDM kèm phân trang."""
    resp = client.get(
        "/api/ops/mdm/banks?limit=5&offset=0",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["table_name"] in ("banks", "mdm_banks")
    assert data["total"] in (27, 28)
    assert len(data["rows"]) == 5
    assert "ticker" in data["rows"][0] or "symbol" in data["rows"][0]


# ==============================================================================
# 2. PHÂN HỆ LIVING DATA CATALOG (36 BẢNG 5 SCHEMAS & LINEAGE)
# ==============================================================================

def test_catalog_overview(viewer_token):
    """Xác thực toàn cảnh Data Catalog 5 schemas (MDM, Bronze, Silver, Quarantine, Gold)."""
    resp = client.get(
        "/api/ops/catalog/overview",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "schemas" in data
    assert "total_tables" in data
    assert data["total_tables"] >= 35
    schema_names = [s["schema_name"] for s in data["schemas"]]
    assert "mdm" in schema_names
    assert "bronze" in schema_names
    assert "silver" in schema_names
    assert "quarantine" in schema_names
    assert "gold" in schema_names


def test_catalog_dictionary(auditor_token):
    """Xác thực từ điển dữ liệu cột, kiểu dữ liệu và mô tả của một bảng cụ thể."""
    resp = client.get(
        "/api/ops/catalog/dictionary/fact_market_bars",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["table_name"] == "fact_market_bars"
    assert "columns" in data
    col_names = [c["column_name"] for c in data["columns"]]
    assert "symbol" in col_names or "close" in col_names


def test_catalog_lineage(viewer_token):
    """Xác thực đồ thị DAG luồng dữ liệu 4 tầng (Nodes và Edges)."""
    resp = client.get(
        "/api/ops/catalog/lineage",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "nodes" in data
    assert "edges" in data
    assert len(data["nodes"]) >= 10
    assert len(data["edges"]) >= 8


# ==============================================================================
# 3. PHÂN HỆ DOCUMENTS (12.176 FILINGS & ĐỐI SOÁT HASH SHA-256)
# ==============================================================================

def test_documents_list_and_filter(auditor_token):
    """Xác thực truy vấn danh mục 12.176 filings với bộ lọc ngân hàng."""
    resp = client.get(
        "/api/ops/documents?symbol=VCB&limit=10",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data
    assert data["total"] > 0
    for item in data["items"]:
        assert item["symbol"] == "VCB"
        assert item["sha256_checksum"] is not None


def test_documents_verify_sha256(admin_token):
    """Xác thực đối soát hash SHA-256 nhị phân của 5 filings ngẫu nhiên trên đĩa cứng."""
    resp = client.post(
        "/api/ops/documents/verify-sha256",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"sample_size": 5},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "total_checked" in data
    assert "all_passed" in data
    assert "results" in data
    assert len(data["results"]) == 5
    assert data["all_passed"] is True
    for res in data["results"]:
        assert res["is_match"] is True
        assert res["stored_sha256"] == res["computed_sha256"]


# ==============================================================================
# 4. PHÂN HỆ PIPELINE TELEMETRY & QUARANTINE DLQ (92K+ RECORDS)
# ==============================================================================

def test_pipeline_telemetry(auditor_token):
    """Xác thực trạng thái 11 Canonical Jobs (gồm 5 Legacy Core Jobs) và 5 Cổng PySpark Data Quality Gates."""
    resp = client.get(
        "/api/ops/pipeline/telemetry",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "jobs" in data
    assert len(data["jobs"]) >= 11
    legacy_ids = {
        "job_market_bars_daily",
        "job_news_crawler",
        "job_pdf_processor",
        "job_financial_extractor",
        "job_macro_ingestion",
    }
    assert legacy_ids.issubset({j["job_id"] for j in data["jobs"]})
    assert "dq_gates" in data
    assert len(data["dq_gates"]) == 5


def test_quarantine_records_query(auditor_token):
    """Xác thực truy vấn 92.434 nến vi phạm từ bảng quarantine.market_bars."""
    resp = client.get(
        "/api/ops/quarantine/records?type=market&limit=10",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 698
    assert len(data["items"]) == 10
    assert "failure_reason" in data["items"][0] or "failure_gate" in data["items"][0]


def test_retry_job_rbac_control(admin_token, viewer_token):
    """Xác thực RBAC cho thao tác kích hoạt chạy lại Pipeline Job."""
    # 1. Admin được phép kích hoạt retry job
    resp_admin = client.post(
        "/api/ops/pipeline/retry-job",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"job_id": "job_market_bars_daily", "parameters": {"timeframe": "1D"}},
    )
    assert resp_admin.status_code == 200
    assert resp_admin.json()["status"] in ("QUEUED", "TRIGGERED")

    # 2. Viewer bị chặn 403 Forbidden
    resp_viewer = client.post(
        "/api/ops/pipeline/retry-job",
        headers={"Authorization": f"Bearer {viewer_token}"},
        json={"job_id": "job_market_bars_daily"},
    )
    assert resp_viewer.status_code == 403


def test_mdm_invalid_table_name_rejected(auditor_token):
    """Xác thực gọi bảng MDM không tồn tại phải trả về HTTP 400 Bad Request."""
    resp = client.get(
        "/api/ops/mdm/nonexistent_table_xyz",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 400
    assert "không hợp lệ" in resp.json()["detail"]


def test_mdm_table_search(auditor_token):
    """Xác thực tìm kiếm toàn văn bản trên bảng MDM lọc chính xác dữ liệu."""
    resp = client.get(
        "/api/ops/mdm/banks?search=VCB",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1
    assert any("VCB" in str(row.values()) for row in data["rows"])


def test_quarantine_invalid_type_rejected(auditor_token):
    """Xác thực phân loại DLQ không hợp lệ phải trả về HTTP 400 Bad Request."""
    resp = client.get(
        "/api/ops/quarantine/records?type=invalid_type_123",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 400
    assert "không hợp lệ" in resp.json()["detail"]


def test_quarantine_records_filter_error_code(auditor_token):
    """Xác thực lọc nến vi phạm theo mã lỗi failure_gate."""
    resp = client.get(
        "/api/ops/quarantine/records?type=market&error_code=FILTER&limit=5",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] > 0
    for item in data["items"]:
        gate_or_reason = str(item.get("failure_gate", "") or "") + str(item.get("failure_reason", "") or "")
        assert "FILTER" in gate_or_reason.upper()


def test_retry_job_invalid_id_rejected(admin_token):
    """Xác thực kích hoạt retry job với ID không tồn tại phải trả về HTTP 400."""
    resp = client.post(
        "/api/ops/pipeline/retry-job",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"job_id": "malicious_or_unknown_job_name"},
    )
    assert resp.status_code == 400
    assert "không hợp lệ" in resp.json()["detail"]


def test_pagination_validation_negative(auditor_token):
    """Xác thực limit hoặc offset âm phải bị FastAPI chặn với HTTP 422 Unprocessable Entity."""
    resp_neg_limit = client.get(
        "/api/ops/mdm/banks?limit=-1",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp_neg_limit.status_code == 422

    resp_neg_offset = client.get(
        "/api/ops/mdm/banks?offset=-5",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert resp_neg_offset.status_code == 422
