"""Kiểm thử DuckDB Serving Client (TASK-HYB-06 & ADR-002).

Xác minh:
1. Truy vấn Parquet vector hóa trả về đầy đủ các cột đặc trưng Tầng Gold.
2. Độ trễ truy vấn đáp ứng SLA < 150ms trên 1.000 nến.
3. Giới hạn bộ nhớ C++ RAM được khống chế theo thiết kế (256MB).
"""

import pytest
import os
import pandas as pd
from src.serving.duckdb_client import DuckDBServingClient


def test_duckdb_client_query_columns_and_data():
    """Kiểm tra client truy vấn ra dữ liệu hợp lệ và đầy đủ cột."""
    client = DuckDBServingClient()
    df = client.query_bars_with_features(symbol="VCB", timeframe="1D", limit=10)
    
    assert not df.empty
    assert len(df) <= 10
    
    # Kiểm tra các cột đặc trưng cốt lõi
    expected_cols = [
        "symbol", "timeframe", "timestamp", "open", "high", "low", "close", "volume",
        "log_return", "volatility_20", "vwap", "bb_middle", "bb_upper", "bb_lower",
        "news_count_7d", "sentiment_score_weighted", "roe", "roa", "nim", "ldr", "equity_ratio", "audit_opinion_type"
    ]
    for col in expected_cols:
        assert col in df.columns, f"Thiếu cột đặc trưng: {col}"


def test_duckdb_client_sla_latency():
    """Kiểm tra độ trễ truy vấn 1.000 nến đạt chuẩn SLA < 150ms."""
    client = DuckDBServingClient()
    bench = client.benchmark_query_latency(symbol="VCB", timeframe="1D", limit=1000)
    
    assert bench["rows_returned"] > 0
    assert bench["latency_ms"] < 150.0, f"Độ trễ {bench['latency_ms']}ms vượt quá SLA 150ms!"
    assert bench["sla_passed"] is True


def test_duckdb_client_memory_limit_applied():
    """Kiểm tra cấu hình max_memory trong connection DuckDB."""
    client = DuckDBServingClient(max_memory="256MB")
    res = client.conn.execute("SELECT current_setting('max_memory')").fetchone()[0]
    # DuckDB quy đổi 256MB sang binary mebibytes: 244.1 MiB
    assert "244" in res or "256" in res


def test_duckdb_client_sql_injection_and_path_traversal_defense():
    """Kiểm tra client chặn đứng SQL Injection và Path Traversal bằng validation."""
    client = DuckDBServingClient()

    # Thử tiêm mã SQL Injection vào symbol
    with pytest.raises(ValueError, match="Mã symbol không hợp lệ"):
        client.query_bars_with_features(symbol="VCB' OR 1=1 --")

    # Thử Path Traversal qua symbol
    with pytest.raises(ValueError, match="Mã symbol không hợp lệ"):
        client.query_bars_with_features(symbol="../../etc/passwd")

    # Thử timeframe trái phép
    with pytest.raises(ValueError, match="Khung thời gian không hợp lệ"):
        client.query_bars_with_features(symbol="VCB", timeframe="99D; DROP TABLE test;")

    # Thử inject SQL vào start_date
    with pytest.raises(ValueError, match="Định dạng ngày không hợp lệ"):
        client.query_bars_with_features(symbol="VCB", start_date="2024-01-01' OR '1'='1")


def test_duckdb_client_query_macro_daily():
    """Kiểm tra truy vấn View 10 fact_macro_daily qua DuckDBServingClient."""
    client = DuckDBServingClient()
    df = client.query_macro_daily(start_date="2024-01-01", end_date="2024-12-31", limit=100)
    assert not df.empty
    assert len(df) <= 100

    # Kiểm tra các cột vĩ mô bắt buộc
    expected_cols = [
        "date_key", "date", "vn01y", "vn02y", "vn05y", "vn10y",
        "yield_slope_10_2", "is_yield_inverted", "slope_confidence",
        "refinancing_rate", "interbank_3m", "usd_vnd_central", "usd_vnd_vcb_sell"
    ]
    for col in expected_cols:
        assert col in df.columns, f"Thiếu cột vĩ mô trong fact_macro_daily: {col}"


def test_duckdb_client_macro_latency_benchmark():
    """Kiểm tra benchmark độ trễ fact_macro_daily đạt SLA."""
    client = DuckDBServingClient()
    bench = client.benchmark_macro_latency(limit=1000)
    assert bench["rows_returned"] > 0
    assert bench["latency_ms"] < 150.0
    assert bench["sla_passed"] is True

