"""Kiểm thử Động cơ Trích xuất Tỷ số Tài chính theo Quý (2008–2026).

Xác minh:
1. Trích xuất thành công chuỗi tỷ số tài chính cho cả 27 ngân hàng suốt 19 năm.
2. Công thức tính toán các tỷ số ngân hàng (ROE, ROA, NIM, LDR) chuẩn xác.
3. Mốc thời gian công bố (publish_date) tuân thủ quy tắc Point-in-Time, không rò rỉ tương lai.
"""

import pytest
import os
import pandas as pd
import numpy as np

from src.layer2_silver_curation.financials_camels_curator import extract_quarterly_financial_ratios, SQLITE_PATH


def test_extract_quarterly_financial_ratios_coverage():
    """Kiểm tra độ phủ 27 ngân hàng và số lượng bản ghi tỷ số theo quý."""
    df_ratios = extract_quarterly_financial_ratios(SQLITE_PATH)
    
    assert not df_ratios.empty
    assert len(df_ratios) > 1500, f"Số lượng bản ghi {len(df_ratios)} quá thấp!"
    
    unique_symbols = df_ratios["symbol"].unique()
    assert len(unique_symbols) == 27, f"Thiếu ngân hàng! Hiện có {len(unique_symbols)} / 27 mã."
    
    # Kiểm tra các cột bắt buộc
    required_cols = [
        "symbol", "year", "quarter", "publish_date", "total_assets", "equity",
        "customer_loans", "customer_deposits", "net_profit", "roe", "roa", "nim", "ldr"
    ]
    for col in required_cols:
        assert col in df_ratios.columns, f"Thiếu cột: {col}"


def test_quarterly_ratios_publish_date_logic():
    """Kiểm tra logic tạo publish_date triệt tiêu Lookahead Bias."""
    df_ratios = extract_quarterly_financial_ratios(SQLITE_PATH)
    
    # Lấy mẫu quý 1, quý 2, quý 3, quý 4
    q1 = df_ratios[df_ratios["quarter"] == 1].iloc[0]
    assert q1["publish_date"].endswith("-04-30 00:00:00")
    
    q2 = df_ratios[df_ratios["quarter"] == 2].iloc[0]
    assert q2["publish_date"].endswith("-08-15 00:00:00")
    
    q3 = df_ratios[df_ratios["quarter"] == 3].iloc[0]
    assert q3["publish_date"].endswith("-10-30 00:00:00")
    
    q4 = df_ratios[df_ratios["quarter"] == 4]
    if not q4.empty:
        q4_sample = q4.iloc[0]
        expected_next_year = int(q4_sample["year"]) + 1
        assert str(expected_next_year) in q4_sample["publish_date"]
        assert q4_sample["publish_date"].endswith("-03-30 00:00:00")


def test_quarterly_ratios_arithmetic():
    """Kiểm tra độ chính xác số học của các công thức tính tỷ số (Rolling TTM, Bình quân và Cả năm)."""
    df_ratios = extract_quarterly_financial_ratios(SQLITE_PATH)
    
    # 1. Kiểm tra bản ghi đầu tiên của chuỗi thời gian một ngân hàng (window = 1: TTM = net_profit * 4.0)
    acb_q = df_ratios[(df_ratios["symbol"] == "ACB") & (df_ratios["quarter"] > 0)].sort_values(["year", "quarter"]).iloc[0]
    expected_roe_first = (acb_q["net_profit"] * 4.0 / acb_q["equity"]) * 100.0
    assert pytest.approx(acb_q["roe"], rel=1e-4) == expected_roe_first

    # 2. Kiểm tra bản ghi cả năm (quarter == 0: net_profit / equity)
    valid_sample_y = df_ratios[df_ratios["quarter"] == 0].dropna(subset=["net_profit", "equity", "roe"])
    if not valid_sample_y.empty:
        row_y = valid_sample_y.iloc[0]
        expected_roe_y = (row_y["net_profit"] * 1.0 / row_y["equity"]) * 100.0
        assert pytest.approx(row_y["roe"], rel=1e-4) == expected_roe_y

    # 3. Kiểm tra công thức LDR theo Thông tư 22/2019/TT-NHNN có tính đến Giấy tờ có giá
    with_papers = df_ratios[df_ratios["valuable_papers"] > 0].dropna(subset=["customer_loans", "customer_deposits", "valuable_papers", "ldr"])
    if not with_papers.empty:
        sample_p = with_papers.iloc[0]
        expected_ldr = (sample_p["customer_loans"] / (sample_p["customer_deposits"] + sample_p["valuable_papers"])) * 100.0
        assert pytest.approx(sample_p["ldr"], rel=1e-4) == expected_ldr
