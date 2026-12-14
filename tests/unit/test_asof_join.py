"""Kiểm thử Thuật toán Point-in-Time As-Of Join (TASK-HYB-05).

Bao gồm:
1. Tính đúng đắn của phép ghép As-Of Join trong cửa sổ 7 ngày (168 giờ).
2. Điểm cảm xúc có trọng số theo Entity Salience Score.
3. Bẫy kiểm toán phản biện (Audit 1 - Zero Lookahead Bias Trap):
   - Tiêm tin tức lúc 15:00:01 ngày T -> Khẳng định loại bỏ hoàn toàn khỏi nến ngày T.
4. Phân biệt rành mạch mốc chốt phiên giữa nến 1D (15:00:00) và nến Intraday (1H, 5m).
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from src.layer3_gold_analytics.point_in_time_asof_join import (
    point_in_time_asof_join,
    sanitize_datetime_series,
    point_in_time_financial_ratios_asof_join,
    point_in_time_audit_asof_join
)


def test_asof_join_basic_7d_window():
    """Kiểm tra tin tức trong cửa sổ 7 ngày được ghép đúng và tin ngoài 7 ngày bị bỏ qua."""
    bars = pd.DataFrame([
        {"symbol": "VCB", "timeframe": "1D", "timestamp": "2024-01-10 15:00:00", "close": 90.0},
    ])
    
    news = pd.DataFrame([
        # Tin hợp lệ: 3 ngày trước mốc 2024-01-10 15:00:00
        {"symbol": "VCB", "published_at": "2024-01-07 10:00:00", "sentiment_score": 0.6, "sentiment_confidence": 0.9, "entity_salience_score": 0.8, "is_quant_relevant": 1},
        # Tin hợp lệ: 1 ngày trước
        {"symbol": "VCB", "published_at": "2024-01-09 14:00:00", "sentiment_score": 0.4, "sentiment_confidence": 0.8, "entity_salience_score": 0.8, "is_quant_relevant": 1},
        # Tin quá hạn (> 7 ngày trước): 2024-01-01
        {"symbol": "VCB", "published_at": "2024-01-01 10:00:00", "sentiment_score": -0.8, "sentiment_confidence": 0.9, "entity_salience_score": 1.0, "is_quant_relevant": 1},
    ])
    
    result = point_in_time_asof_join(bars, news, lookback_days=7)
    
    assert len(result) == 1
    assert result.iloc[0]["news_count_7d"] == 2
    # Trọng số bằng nhau (0.8 vs 0.8) -> trung bình = (0.6 + 0.4) / 2 = 0.5
    assert pytest.approx(result.iloc[0]["sentiment_score_weighted"], rel=1e-4) == 0.5
    assert result.iloc[0]["_max_news_time"] == pd.Timestamp("2024-01-09 14:00:00")


def test_asof_join_salience_weighting():
    """Kiểm tra công thức trọng số Entity Salience: sum(sent * sal) / sum(sal)."""
    bars = pd.DataFrame([
        {"symbol": "BID", "timeframe": "1D", "timestamp": "2024-02-15 15:00:00", "close": 50.0},
    ])
    
    news = pd.DataFrame([
        # Tin 1: sent = 0.8, sal = 0.9
        {"symbol": "BID", "published_at": "2024-02-14 09:00:00", "sentiment_score": 0.8, "sentiment_confidence": 0.9, "entity_salience_score": 0.9, "is_quant_relevant": 1},
        # Tin 2: sent = -0.2, sal = 0.1
        {"symbol": "BID", "published_at": "2024-02-15 10:00:00", "sentiment_score": -0.2, "sentiment_confidence": 0.7, "entity_salience_score": 0.1, "is_quant_relevant": 1},
    ])
    
    result = point_in_time_asof_join(bars, news, lookback_days=7)
    
    expected_weighted = (0.8 * 0.9 + (-0.2) * 0.1) / (0.9 + 0.1)  # (0.72 - 0.02) / 1.0 = 0.70
    assert pytest.approx(result.iloc[0]["sentiment_score_weighted"], rel=1e-4) == expected_weighted


def test_asof_join_zero_news_returns_nan():
    """Nếu không có tin trong 7 ngày, trả về count = 0 và điểm NaN."""
    bars = pd.DataFrame([
        {"symbol": "TCB", "timeframe": "1D", "timestamp": "2024-03-01 15:00:00", "close": 35.0},
    ])
    news = pd.DataFrame(columns=["symbol", "published_at", "sentiment_score", "sentiment_confidence", "entity_salience_score", "is_quant_relevant"])
    
    result = point_in_time_asof_join(bars, news, lookback_days=7)
    assert result.iloc[0]["news_count_7d"] == 0
    assert np.isnan(result.iloc[0]["sentiment_score_weighted"])
    assert pd.isna(result.iloc[0]["_max_news_time"])


def test_asof_join_lookahead_bias_trap_audit():
    """Bẫy kiểm toán 1: Tin tức ra lúc 15:00:01 ngày T KHÔNG ĐƯỢC PHÉP ghép vào nến ngày T."""
    bars = pd.DataFrame([
        {"symbol": "MBB", "timeframe": "1D", "timestamp": "2024-04-10 15:00:00", "close": 24.0},
        {"symbol": "MBB", "timeframe": "1D", "timestamp": "2024-04-11 15:00:00", "close": 24.5},
    ])
    
    # Cố tình tiêm tin vào lúc 15:00:01 ngày 10/04/2024 (sau giờ đóng cửa thị trường)
    news = pd.DataFrame([
        {
            "symbol": "MBB",
            "published_at": "2024-04-10 15:00:01",
            "sentiment_score": 0.9,
            "sentiment_confidence": 0.95,
            "entity_salience_score": 1.0,
            "is_quant_relevant": 1
        }
    ])
    
    result = point_in_time_asof_join(bars, news, lookback_days=7)
    
    bar_t0 = result[result["timestamp"] == "2024-04-10 15:00:00"].iloc[0]
    bar_t1 = result[result["timestamp"] == "2024-04-11 15:00:00"].iloc[0]
    
    # Ngày T (10/04): Không được nhận tin này
    assert bar_t0["news_count_7d"] == 0
    assert np.isnan(bar_t0["sentiment_score_weighted"])
    
    # Ngày T+1 (11/04): Nhận tin này bình thường
    assert bar_t1["news_count_7d"] == 1
    assert pytest.approx(bar_t1["sentiment_score_weighted"], rel=1e-4) == 0.9
    assert bar_t1["_max_news_time"] == pd.Timestamp("2024-04-10 15:00:01")


def test_asof_join_intraday_timeframe_awareness():
    """Nến Intraday 1H: mốc chốt phiên là chính timestamp của nến, không phải 15:00:00."""
    bars = pd.DataFrame([
        {"symbol": "ACB", "timeframe": "1H", "timestamp": "2024-05-02 10:00:00", "close": 28.0},
        {"symbol": "ACB", "timeframe": "1H", "timestamp": "2024-05-02 11:00:00", "close": 28.2},
    ])
    
    # Tin ra lúc 10:15:00 (sau nến 10:00 nhưng trước nến 11:00)
    news = pd.DataFrame([
        {
            "symbol": "ACB",
            "published_at": "2024-05-02 10:15:00",
            "sentiment_score": -0.5,
            "sentiment_confidence": 0.85,
            "entity_salience_score": 0.9,
            "is_quant_relevant": 1
        }
    ])
    
    result = point_in_time_asof_join(bars, news, lookback_days=7)
    
    bar_10h = result[result["timestamp"] == "2024-05-02 10:00:00"].iloc[0]
    bar_11h = result[result["timestamp"] == "2024-05-02 11:00:00"].iloc[0]
    
    assert bar_10h["news_count_7d"] == 0
    assert np.isnan(bar_10h["sentiment_score_weighted"])
    
    assert bar_11h["news_count_7d"] == 1
    assert pytest.approx(bar_11h["sentiment_score_weighted"], rel=1e-4) == -0.5


def test_sanitize_datetime_series_fixes_invalid_dates():
    """Kiểm tra vá lỗi ngày tháng phi lý (ví dụ: 2011-11-31 -> 2011-11-30)."""
    raw_dates = pd.Series([
        "2011-11-31 08:00:00",  # Tháng 11 không có ngày 31
        "2020-04-31 10:00:00",  # Tháng 4 không có ngày 31
        "2023-05-15 14:00:00",  # Ngày hợp lệ
    ])
    
    clean_dates = sanitize_datetime_series(raw_dates)
    
    # Không có giá trị nào bị ép thành NaT
    assert clean_dates.isna().sum() == 0
    assert clean_dates.iloc[0] == pd.Timestamp("2011-11-30 08:00:00")
    assert clean_dates.iloc[1] == pd.Timestamp("2020-04-30 10:00:00")
    assert clean_dates.iloc[2] == pd.Timestamp("2023-05-15 14:00:00")


def test_financial_ratios_point_in_time_asof_join_no_lookahead():
    """Kiểm tra Point-in-Time As-Of Join BCTC: Nến 2015 chỉ nhận BCTC 2015, KHÔNG nhận 2026."""
    bars = pd.DataFrame([
        {"symbol": "VCB", "timestamp": "2015-06-15 15:00:00", "close": 35.0},
        {"symbol": "VCB", "timestamp": "2020-09-15 15:00:00", "close": 70.0},
    ])
    
    # 2 bản ghi BCTC với mốc công bố khác nhau
    ratios = pd.DataFrame([
        {
            "symbol": "VCB",
            "year": 2015,
            "quarter": 1,
            "publish_date": "2015-04-30 00:00:00",
            "roe": 12.5,
            "nim": 2.8
        },
        {
            "symbol": "VCB",
            "year": 2020,
            "quarter": 2,
            "publish_date": "2020-07-30 00:00:00",
            "roe": 22.0,
            "nim": 3.5
        },
        {
            "symbol": "VCB",
            "year": 2026,
            "quarter": 2,
            "publish_date": "2026-07-30 00:00:00",
            "roe": 57.48,
            "nim": 2.77
        }
    ])
    
    result = point_in_time_financial_ratios_asof_join(bars, ratios)
    
    bar_2015 = result[result["timestamp"] == "2015-06-15 15:00:00"].iloc[0]
    bar_2020 = result[result["timestamp"] == "2020-09-15 15:00:00"].iloc[0]
    
    # Nến 2015 phải nhận BCTC Q1/2015 (ROE = 12.5), tuyệt đối KHÔNG nhận ROE = 57.48 của năm 2026
    assert pytest.approx(bar_2015["roe"], rel=1e-4) == 12.5
    assert bar_2015["year"] == 2015
    
    # Nến 2020 phải nhận BCTC Q2/2020 (ROE = 22.0)
    assert pytest.approx(bar_2020["roe"], rel=1e-4) == 22.0
    assert bar_2020["year"] == 2020


def test_audit_opinions_point_in_time_asof_join_no_lookahead():
    """Kiểm tra Point-in-Time As-Of Join cho ý kiến kiểm toán BCTC: Nến quá khứ không nhận kiểm toán tương lai."""
    bars = pd.DataFrame([
        {"symbol": "VCB", "timestamp": "2015-05-10 15:00:00", "close": 35.0},
        {"symbol": "VCB", "timestamp": "2024-05-10 15:00:00", "close": 90.0},
    ])

    audit = pd.DataFrame([
        {
            "symbol": "VCB",
            "publish_date": "2015-03-31 00:00:00",  # BCTC kiểm toán 2014 công bố 31/03/2015
            "auditor_name": "Ernst & Young",
            "audit_opinion_type": "UNQUALIFIED",
            "is_big4_audited": 1
        },
        {
            "symbol": "VCB",
            "publish_date": "2024-03-31 00:00:00",  # BCTC kiểm toán 2023 công bố 31/03/2024
            "auditor_name": "PwC",
            "audit_opinion_type": "UNQUALIFIED",
            "is_big4_audited": 1
        },
        {
            "symbol": "VCB",
            "publish_date": "2025-03-31 00:00:00",  # BCTC kiểm toán 2024 công bố 31/03/2025
            "auditor_name": "KPMG",
            "audit_opinion_type": "QUALIFIED",
            "is_big4_audited": 1
        }
    ])

    result = point_in_time_audit_asof_join(bars, audit)

    bar_2015 = result[result["timestamp"] == "2015-05-10 15:00:00"].iloc[0]
    bar_2024 = result[result["timestamp"] == "2024-05-10 15:00:00"].iloc[0]

    # Nến tháng 5/2015 chỉ được nhận kiểm toán 2014 (EY), tuyệt đối KHÔNG nhận PwC (2024) hay KPMG (2025)
    assert bar_2015["auditor_name"] == "Ernst & Young"

    # Nến tháng 5/2024 chỉ được nhận kiểm toán 2023 (PwC), tuyệt đối KHÔNG nhận ý kiến ngoại trừ của năm 2025 (KPMG)
    assert bar_2024["auditor_name"] == "PwC"
    assert bar_2024["audit_opinion_type"] == "UNQUALIFIED"


def test_asof_join_timezone_awareness_and_lookahead():
    """Kiểm toán Lookahead Bias múi giờ: Tin 18:00:00+07:00 (11:00 UTC) KHÔNG ĐƯỢC lọt vào nến 15:00:00 cùng ngày."""
    bars = pd.DataFrame([
        {"symbol": "BID", "timeframe": "1D", "timestamp": "2024-04-10 15:00:00", "close": 52.0},
        {"symbol": "BID", "timeframe": "1D", "timestamp": "2024-04-11 15:00:00", "close": 52.5},
    ])

    news = pd.DataFrame([
        # Tin tức ra lúc 18:00:00 giờ Việt Nam (+07:00), tương đương 11:00 UTC
        {
            "symbol": "BID",
            "published_at": "2024-04-10 18:00:00+07:00",
            "sentiment_score": 0.85,
            "sentiment_confidence": 0.9,
            "entity_salience_score": 1.0,
            "is_quant_relevant": 1
        }
    ])

    result = point_in_time_asof_join(bars, news, lookback_days=7)

    bar_t0 = result[result["timestamp"] == "2024-04-10 15:00:00"].iloc[0]
    bar_t1 = result[result["timestamp"] == "2024-04-11 15:00:00"].iloc[0]

    # Phiên 15:00 ngày 10/04 tuyệt đối không nhận tin 18:00:00 cùng ngày (bảo vệ Lookahead Invariant)
    assert bar_t0["news_count_7d"] == 0
    assert np.isnan(bar_t0["sentiment_score_weighted"])

    # Phiên 15:00 ngày 11/04 nhận tin 18:00 ngày 10/04 hợp lệ
    assert bar_t1["news_count_7d"] == 1
    assert pytest.approx(bar_t1["sentiment_score_weighted"], rel=1e-4) == 0.85
