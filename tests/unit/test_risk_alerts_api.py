"""Unit Test kiểm tra endpoint Cảnh báo rủi ro thị trường và nhịp đập tài chính (FastAPI & DuckDB)."""

import re
from fastapi.testclient import TestClient
from src.serving.api import app

client = TestClient(app)


def test_get_sector_pulse_dual_frequency_metadata():
    """Kiểm tra nhịp đập ngành có đầy đủ metadata kỳ BCTC và ngày giao dịch EOD thật từ DuckDB."""
    resp = client.get("/api/market/sector-pulse")
    assert resp.status_code == 200
    data = resp.json()
    
    # Assert các trường cơ bản
    assert "advancers" in data
    assert "decliners" in data
    assert "median_pb" in data
    assert data["median_pb"] > 0
    
    # Assert các trường kép mới (chuẩn SPEC_16: EOD YYYY-MM-DD thay vì nhãn giả Live Daily)
    assert re.match(r"^TTM Q[1-4]/\d{4}$", data["bctc_period"])
    assert re.match(r"^EOD \d{4}-\d{2}-\d{2}$", data["market_period"])
    assert data["median_roe"] is not None
    assert data["median_roe"] > 0
    assert data["provision_coverage_ratio"] is not None
    assert data["provision_coverage_ratio"] > 0
    assert data["avg_ldr"] is not None
    assert data["avg_ldr"] > 50.0


def test_risk_alerts_endpoint_removed():
    """Kiểm tra endpoint /api/market/risk-alerts đã được dọn sạch hoàn toàn (404 Not Found)."""
    resp = client.get("/api/market/risk-alerts")
    assert resp.status_code == 404
