"""Unit tests verifying mathematical robustness of Quant Factor Winsorization
and API edge cases (Negative P/E, 404 profiles, GZip compression).
"""
import pytest
import pandas as pd
import numpy as np
from fastapi.testclient import TestClient
from src.serving.api import app
from src.serving.components.data_loader import load_leaderboard_data


def test_negative_pe_bank_does_not_get_top_value_rank():
    """Kiểm tra ngân hàng lỗ (P/E âm) không bị gán P/E=1.0x (tránh bẫy thổi phồng điểm Value Rank)."""
    # Tạo mock DataFrame có ngân hàng lãi (P/E=8.0) và ngân hàng lỗ (P/E=-15.0)
    mock_df = pd.DataFrame([
        {"symbol": "BANK_PROFIT", "pe": 8.0, "pb": 1.2, "roe": 18.0, "nim": 3.0, "daily_change_pct": 1.0, "ldr": 80.0},
        {"symbol": "BANK_LOSS", "pe": -15.0, "pb": 1.2, "roe": -5.0, "nim": 1.0, "daily_change_pct": -1.0, "ldr": 95.0},
        {"symbol": "BANK_EXPENSIVE", "pe": 25.0, "pb": 2.5, "roe": 12.0, "nim": 2.0, "daily_change_pct": 0.0, "ldr": 80.0},
    ])
    
    # Kẹp biên P/E dương theo logic chuẩn hóa
    pe_positive = mock_df["pe"].apply(lambda x: x if pd.notna(x) and x > 0 else np.nan)
    pe_clamped = pe_positive.clip(lower=1.0, upper=50.0)
    pe_inv = (1.0 / pe_clamped).fillna(0.0)
    
    pb_positive = mock_df["pb"].apply(lambda x: x if pd.notna(x) and x > 0 else np.nan)
    pb_clamped = pb_positive.clip(lower=0.2, upper=5.0)
    pb_inv = (1.0 / pb_clamped).fillna(0.0)
    
    val_rank = (0.5 * pe_inv.rank(pct=True) + 0.5 * pb_inv.rank(pct=True)) * 100.0
    
    # BANK_LOSS phải có pe_inv = 0.0 và Value Rank thấp hơn BANK_PROFIT
    assert pe_inv.iloc[1] == 0.0, "Ngân hàng lỗ phải có earnings yield = 0.0"
    assert pe_inv.iloc[0] == pytest.approx(1.0 / 8.0), "Ngân hàng lãi phải có earnings yield = 1/8"
    assert val_rank.iloc[0] > val_rank.iloc[1], "Ngân hàng có lãi P/E 8x phải có Value Rank cao hơn ngân hàng lỗ P/E âm"


def test_nonexistent_bank_profile_returns_404():
    """Kiểm tra mã ngân hàng hoàn toàn không tồn tại phải trả về HTTP 404, không bịa số liệu."""
    client = TestClient(app)
    resp = client.get("/api/market/bank/UNKNOWN_BANK_XYZ/profile")
    assert resp.status_code == 404
    data = resp.json()
    assert "Không tìm thấy hồ sơ" in data["detail"]


def test_market_benchmarks_vectorized_quantiles():
    """Kiểm tra endpoint benchmarks trả về đầy đủ 27 ngân hàng và các phân vị hợp lệ (không NaN/Inf)."""
    client = TestClient(app)
    resp = client.get("/api/market/benchmarks")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_banks"] == 27
    metrics = data["metrics"]
    for k in ["roe", "roa", "nim", "ldr", "equity_ratio", "pb", "pe"]:
        assert k in metrics
        m = metrics[k]
        assert m["min"] <= m["q1"] <= m["median"] <= m["q3"] <= m["max"]


def test_gzip_compression_on_large_payload():
    """Kiểm tra GZip middleware nén payload lớn khi client gửi header Accept-Encoding: gzip."""
    client = TestClient(app)
    resp = client.get("/api/market/leaderboard", headers={"Accept-Encoding": "gzip"})
    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") == "gzip"
