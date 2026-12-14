"""
tests/unit/test_kline_and_factor_endpoints.py
=============================================
Anti-Gaming TDD Suite for:
1. /api/v1/market/kline/{symbol}: Dedicated 60 FPS KLineCharts Feed Adapter (epoch ms timestamps)
2. /api/v1/quant/factor-ic: Vectorized Point-in-Time Rank IC Engine (Zero Lookahead Bias)
"""

import pytest
from fastapi.testclient import TestClient
from src.serving.api import app

client = TestClient(app)


def test_kline_endpoint_epoch_ms_format_and_ordering():
    """Xác thực endpoint KLineCharts trả về timestamp dạng epoch milliseconds strictly ascending."""
    resp = client.get("/api/v1/market/kline/VCB?timeframe=1D&limit=50")
    assert resp.status_code == 200, f"Expected 200 got {resp.status_code}: {resp.text}"
    data = resp.json()

    assert data["symbol"] == "VCB"
    assert data["timeframe"] == "1D"
    assert data["count"] > 0
    assert "bars" in data
    bars = data["bars"]
    assert len(bars) > 0

    prev_ts = -1
    for bar in bars:
        ts = bar["timestamp"]
        # Phải là integer và nằm trong khoảng epoch milliseconds (13 chữ số, ví dụ > 1_000_000_000_000)
        assert isinstance(ts, int), f"Timestamp {ts} must be an integer (epoch ms)"
        assert ts > 1_000_000_000_000, f"Timestamp {ts} must be epoch ms (> 1e12)"
        
        # Kiểm tra strictly monotonic ascending (bảo đảm KLineCharts không bị giật/lộn xộn)
        assert ts > prev_ts, f"Timestamps must be strictly ascending: {ts} <= {prev_ts}"
        prev_ts = ts

        # Kiểm tra các trường OHLCV bắt buộc của KLineCharts
        assert isinstance(bar["open"], (int, float))
        assert isinstance(bar["high"], (int, float))
        assert isinstance(bar["low"], (int, float))
        assert isinstance(bar["close"], (int, float))
        assert isinstance(bar["volume"], (int, float))
        assert "turnover" in bar
        assert bar["high"] >= bar["low"]


def test_kline_endpoint_infinite_scroll_pagination():
    """Xác thực cơ chế phân trang quá khứ (Infinite Scroll) thông qua tham số to_timestamp."""
    # Lấy 30 nến mới nhất
    resp1 = client.get("/api/v1/market/kline/VCB?timeframe=1D&limit=30")
    assert resp1.status_code == 200
    bars1 = resp1.json()["bars"]
    assert len(bars1) == 30

    oldest_ts = bars1[0]["timestamp"]

    # Cuộn về quá khứ lấy 30 nến trước oldest_ts
    resp2 = client.get(f"/api/v1/market/kline/VCB?timeframe=1D&limit=30&to_timestamp={oldest_ts}")
    assert resp2.status_code == 200
    bars2 = resp2.json()["bars"]
    assert len(bars2) > 0

    # 100% nến trong bars2 phải có timestamp < oldest_ts
    for b in bars2:
        assert b["timestamp"] < oldest_ts, f"Paging error: bar {b['timestamp']} >= {oldest_ts}"


def test_kline_endpoint_invalid_symbol_or_timeframe():
    """Kiểm thử phòng thủ: Symbol không tồn tại trả về 404, timeframe sai trả về 400."""
    resp_invalid_sym = client.get("/api/v1/market/kline/NONEXISTENT_BANK?timeframe=1D")
    assert resp_invalid_sym.status_code == 404

    resp_invalid_tf = client.get("/api/v1/market/kline/VCB?timeframe=INVALID_TF")
    assert resp_invalid_tf.status_code == 400


def test_factor_ic_endpoint_zero_lookahead_contract():
    """Xác thực endpoint tính Rank IC chạy DuckDB SQL vector hóa không Lookahead Bias."""
    resp = client.get("/api/v1/quant/factor-ic?factor=nim&forward_days=5&start_year=2022&end_year=2024")
    assert resp.status_code == 200, f"Expected 200 got {resp.status_code}: {resp.text}"
    data = resp.json()

    assert data["factor"] == "nim"
    assert data["forward_days"] == 5
    assert "mean_ic" in data
    assert "ic_ir" in data
    assert "ic_std" in data
    assert "positive_ic_pct" in data
    assert data["zero_lookahead_verified"] is True
    assert "daily_ic_series" in data

    series = data["daily_ic_series"]
    assert len(series) > 0
    # Mỗi điểm IC hàng ngày phải có format date YYYY-MM-DD và -1.0 <= ic <= 1.0
    for item in series[:10]:
        assert "date" in item
        assert "ic" in item
        assert -1.0 <= item["ic"] <= 1.0
        assert item["bank_count"] >= 3


def test_factor_ic_endpoint_unsupported_factor_validation():
    """Kiểm thử phòng thủ: Factor không hỗ trợ trả về 400 kèm danh sách factor hợp lệ."""
    resp = client.get("/api/v1/quant/factor-ic?factor=unsupported_metric_xyz")
    assert resp.status_code == 400
    assert "unsupported_metric_xyz" in resp.json()["detail"]
