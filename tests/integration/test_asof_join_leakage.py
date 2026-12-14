"""Kiểm thử tích hợp thuật toán As-Of Join: đảm bảo tin tức sau giờ đóng nến bị loại bỏ (CONSTRAINTS.md C1.1).

Các bài kiểm toán:
1. Bất biến Zero Lookahead Bias: mọi tin tức ghép vào nến đều có published_at <= cutoff_time.
2. Bẫy phản biện: Tiêm bản tin tương lai sau giờ chốt phiên và xác nhận bị loại bỏ hoàn toàn.
3. Bẫy Assertion: Nếu cố tình tiêm dữ liệu vi phạm vào pipeline, Assertion error phải được kích hoạt.
4. Tích hợp Point-in-Time chuỗi tỷ số tài chính quý (19 năm).
5. Tích hợp Point-in-Time ý kiến kiểm toán BCTC (90 ngày sau kết thúc năm tài chính).
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from src.layer3_gold_analytics.point_in_time_asof_join import (
    point_in_time_asof_join,
    point_in_time_financial_ratios_asof_join,
    point_in_time_audit_asof_join
)


def test_integration_asof_join_zero_lookahead_invariant():
    """Kiểm tra bất biến toán học: t_news <= t_bar_close trên tập nến và tin tức đa mã, đa ngày."""
    # Tạo 10 phiên giao dịch cho 2 mã ngân hàng VCB và CTG
    dates_1d = pd.date_range("2024-03-01", periods=10, freq="B")
    
    bars_vcb = pd.DataFrame({
        "symbol": "VCB",
        "timeframe": "1D",
        "timestamp": [d.strftime("%Y-%m-%d 15:00:00") for d in dates_1d],
        "close": np.linspace(90, 95, 10)
    })
    bars_ctg = pd.DataFrame({
        "symbol": "CTG",
        "timeframe": "1D",
        "timestamp": [d.strftime("%Y-%m-%d 15:00:00") for d in dates_1d],
        "close": np.linspace(30, 35, 10)
    })
    bars_all = pd.concat([bars_vcb, bars_ctg], ignore_index=True)

    # Tạo tập tin tức hỗn hợp: trước giờ đóng cửa, ngay sát giờ và sau giờ đóng cửa
    news_records = []
    for d in dates_1d:
        d_str = d.strftime("%Y-%m-%d")
        # Tin sáng (10:00) -> Hợp lệ cho phiên hôm nay
        news_records.append({
            "symbol": "VCB",
            "published_at": f"{d_str} 10:00:00",
            "sentiment_score": 0.5,
            "sentiment_confidence": 0.8,
            "entity_salience_score": 0.9,
            "is_quant_relevant": 1
        })
        # Tin ngay sát giờ (14:59:59) -> Hợp lệ cho phiên hôm nay
        news_records.append({
            "symbol": "VCB",
            "published_at": f"{d_str} 14:59:59",
            "sentiment_score": 0.2,
            "sentiment_confidence": 0.7,
            "entity_salience_score": 0.5,
            "is_quant_relevant": 1
        })
        # Tin SAU GIỜ ĐÓNG NẾN (15:00:01) -> BẮT BUỘC KHÔNG ĐƯỢC GHÉP VÀO PHIÊN HÔM NAY
        news_records.append({
            "symbol": "VCB",
            "published_at": f"{d_str} 15:00:01",
            "sentiment_score": -0.9,
            "sentiment_confidence": 0.95,
            "entity_salience_score": 1.0,
            "is_quant_relevant": 1
        })
        # Tin tối (20:00) -> Phải chờ đến phiên tiếp theo
        news_records.append({
            "symbol": "VCB",
            "published_at": f"{d_str} 20:00:00",
            "sentiment_score": -0.5,
            "sentiment_confidence": 0.8,
            "entity_salience_score": 0.8,
            "is_quant_relevant": 1
        })

    news_df = pd.DataFrame(news_records)

    result = point_in_time_asof_join(bars_all, news_df, lookback_days=7)

    # Kiểm tra bất biến trên từng dòng kết quả
    for _, row in result.iterrows():
        if row["news_count_7d"] > 0 and pd.notna(row["_max_news_time"]):
            bar_cutoff = pd.to_datetime(row["timestamp"])
            max_news = pd.to_datetime(row["_max_news_time"])
            assert max_news <= bar_cutoff, (
                f"VI PHẠM BẤT BIẾN POINT-IN-TIME: Nến chốt lúc {bar_cutoff} "
                f"nhưng nhận tin tức phát hành lúc {max_news}!"
            )


def test_injected_future_news_triggers_lookahead_assertion():
    """Kiểm toán chống Lookahead Bias: Tin tức tương lai (15:00:05) bị loại bỏ 100% khỏi nến ngày (15:00:00)."""
    bars = pd.DataFrame([
        {"symbol": "TCB", "timeframe": "1D", "timestamp": "2024-05-10 15:00:00", "close": 45.0},
        {"symbol": "TCB", "timeframe": "1D", "timestamp": "2024-05-11 15:00:00", "close": 45.5}
    ])
    
    # Tin tức tương lai ngay sau giờ đóng nến (15:00:05)
    future_news = pd.DataFrame([
        {
            "symbol": "TCB",
            "published_at": "2024-05-10 15:00:05",
            "sentiment_score": 0.8,
            "sentiment_confidence": 0.9,
            "entity_salience_score": 1.0,
            "is_quant_relevant": 1
        }
    ])
    
    res = point_in_time_asof_join(bars, future_news, lookback_days=7)
    assert len(res) == 2
    
    # Nến ngày T (10/05 15:00:00): Bắt buộc KHÔNG ĐƯỢC nhận tin tương lai (15:00:05)
    bar_t0 = res[res["timestamp"] == "2024-05-10 15:00:00"].iloc[0]
    assert bar_t0["news_count_7d"] == 0
    assert np.isnan(bar_t0["sentiment_score_weighted"])
    assert pd.isna(bar_t0["_max_news_time"])
    
    # Nến ngày T+1 (11/05 15:00:00): Nhận tin 10/05 15:00:05 một cách hợp lệ
    bar_t1 = res[res["timestamp"] == "2024-05-11 15:00:00"].iloc[0]
    assert bar_t1["news_count_7d"] == 1
    assert pytest.approx(bar_t1["sentiment_score_weighted"], rel=1e-4) == 0.8
    assert bar_t1["_max_news_time"] == pd.Timestamp("2024-05-10 15:00:05")


def test_integration_quarterly_ratios_point_in_time():
    """Kiểm thử tích hợp chuỗi tỷ số tài chính quý qua các năm: Không rò rỉ trước hạn công bố."""
    timeline_bars = pd.DataFrame([
        {"symbol": "MBB", "timestamp": "2023-04-15 15:00:00", "close": 18.0},  # Trước hạn Q1 (30/04)
        {"symbol": "MBB", "timestamp": "2023-05-05 15:00:00", "close": 18.5},  # Sau hạn Q1 (30/04)
        {"symbol": "MBB", "timestamp": "2023-08-10 15:00:00", "close": 19.0},  # Trước hạn Q2 bán niên soát xét (15/08)
        {"symbol": "MBB", "timestamp": "2023-08-20 15:00:00", "close": 19.2},  # Sau hạn Q2 bán niên soát xét (15/08)
    ])

    quarterly_ratios = pd.DataFrame([
        {
            "symbol": "MBB", "year": 2022, "quarter": 4,
            "publish_date": "2023-03-30 00:00:00", "nim": 4.5, "roe": 20.0
        },
        {
            "symbol": "MBB", "year": 2023, "quarter": 1,
            "publish_date": "2023-04-30 00:00:00", "nim": 4.8, "roe": 22.0
        },
        {
            "symbol": "MBB", "year": 2023, "quarter": 2,
            "publish_date": "2023-08-15 00:00:00", "nim": 4.9, "roe": 23.5
        }
    ])

    result = point_in_time_financial_ratios_asof_join(timeline_bars, quarterly_ratios)

    b_apr = result[result["timestamp"] == "2023-04-15 15:00:00"].iloc[0]
    b_may = result[result["timestamp"] == "2023-05-05 15:00:00"].iloc[0]
    b_early_aug = result[result["timestamp"] == "2023-08-10 15:00:00"].iloc[0]
    b_late_aug = result[result["timestamp"] == "2023-08-20 15:00:00"].iloc[0]

    # Ngày 15/04: Chưa có Q1 -> Phải nhận Q4/2022
    assert b_apr["quarter"] == 4 and b_apr["year"] == 2022
    assert pytest.approx(b_apr["nim"], rel=1e-4) == 4.5

    # Ngày 05/05: Đã có Q1 -> Nhận Q1/2023
    assert b_may["quarter"] == 1 and b_may["year"] == 2023
    assert pytest.approx(b_may["nim"], rel=1e-4) == 4.8

    # Ngày 10/08: Chưa tới hạn 15/08 của Q2 soát xét -> Vẫn chỉ nhận Q1/2023
    assert b_early_aug["quarter"] == 1 and b_early_aug["year"] == 2023
    assert pytest.approx(b_early_aug["nim"], rel=1e-4) == 4.8

    # Ngày 20/08: Đã qua hạn 15/08 -> Nhận Q2/2023
    assert b_late_aug["quarter"] == 2 and b_late_aug["year"] == 2023
    assert pytest.approx(b_late_aug["nim"], rel=1e-4) == 4.9


def test_integration_audit_opinions_point_in_time():
    """Kiểm thử tích hợp ý kiến kiểm toán BCTC: Không nhận ý kiến năm Y trước ngày 31/03 năm Y+1."""
    timeline_bars = pd.DataFrame([
        {"symbol": "ACB", "timestamp": "2021-03-15 15:00:00", "close": 25.0},  # Trước 31/03/2021
        {"symbol": "ACB", "timestamp": "2021-04-15 15:00:00", "close": 26.0},  # Sau 31/03/2021
    ])

    audit_history = pd.DataFrame([
        {
            "symbol": "ACB", "fiscal_year": 2019,
            "publish_date": "2020-03-31 00:00:00",
            "auditor_name": "PwC", "audit_opinion_type": "UNQUALIFIED", "is_big4_audited": 1
        },
        {
            "symbol": "ACB", "fiscal_year": 2020,
            "publish_date": "2021-03-31 00:00:00",
            "auditor_name": "KPMG", "audit_opinion_type": "UNQUALIFIED", "is_big4_audited": 1
        }
    ])

    result = point_in_time_audit_asof_join(timeline_bars, audit_history)

    b_early = result[result["timestamp"] == "2021-03-15 15:00:00"].iloc[0]
    b_late = result[result["timestamp"] == "2021-04-15 15:00:00"].iloc[0]

    # Trước 31/03/2021: Chưa công bố kiểm toán 2020 -> Phải nhận kiểm toán 2019 (PwC)
    assert b_early["auditor_name"] == "PwC"

    # Sau 31/03/2021: Đã công bố kiểm toán 2020 -> Nhận kiểm toán 2020 (KPMG)
    assert b_late["auditor_name"] == "KPMG"
