"""TDD unit tests for unified banking news rules (`news_rules.py`)."""
from __future__ import annotations

import pandas as pd


def test_classify_noise_and_relevance_blocks_muc8_spam_and_keeps_sbv_policy():
    from src.layer2_silver_curation.news_nlp.news_rules import (
        classify_noise_reason,
        detect_bank_tickers_strict,
        is_banking_relevant,
    )

    bank_set = {"VCB", "BID", "CTG", "TCB", "MBB", "VPB", "ACB", "STB", "HDB", "SHB", "PGB", "NVB"}

    spam_titles = [
        "Lãi suất ngân hàng 28/12 tại MB, VPBank, Techcombank",
        "TRỰC TIẾPLãi suất ngân hàng hôm nay 14/12 Big4 Vietcombank, BIDV, Agribank và VietinBank giữ mức nào?",
        "Ngày 24/12, gửi dưới 1 tỷ đồng kỳ hạn 12 tháng tại MB, VPBank, Techcombank",
        "Tỷ giá nhân dân tệ ngày 28/2: Tăng tại nhiều ngân hàng",
        "Techcom Life ra mắt chương trình đặc quyền 'sống trọn'",
        "MSB ra mắt thẻ tín dụng dành cho chủ hộ kinh doanh",
        "Khách hàng ACB liên tiếp trúng iPhone 18 Pro Max, hơn nửa tỷ đồng",
        "Vàng trong nước đồng loạt đứng giá sau nhịp tăng mạnh",
        "Thông báo nghỉ lễ Tết Dương lịch và lịch nghỉ tết của chi nhánh",
        "Giá heo hơi hôm nay tăng nhẹ tại miền Bắc",
    ]
    for title in spam_titles:
        tickers = detect_bank_tickers_strict(title, "", bank_set)
        assert not is_banking_relevant(title, "", tickers), f"Expected reject: {title}"
        assert classify_noise_reason(title, "") is not None

    real_titles = [
        "Ngân hàng Nhà nước giảm lãi suất điều hành lần thứ 4, áp dụng từ 19/6",
        "Ngân hàng Nhà nước dự kiến bơm thêm gần 24.500 tỷ đồng cho hệ thống ngân hàng",
        "NHNN thúc các ngân hàng công bố lãi suất cho vay trước 1/4",
        "NHNN cảnh báo rủi ro rửa tiền từ bitcoin và tiền ảo",
        "BIDV giảm giá sốc khoản nợ hơn 500 tỷ đồng để xử lý nợ xấu",
        "Agribank, VietinBank, Vietcombank, BIDV rao bán nhiều nhà đất giá trị lớn để thu hồi nợ",
        "Cổ đông SHB đón song hỷ: trả cổ tức bằng cổ phiếu",
        "Vạn Thịnh Phát và vụ án SCB: xét xử các bị cáo",
    ]
    for title in real_titles:
        tickers = detect_bank_tickers_strict(title, "", bank_set)
        assert is_banking_relevant(title, "", tickers), f"Expected keep: {title}"


def test_infer_topic_code_covers_all_6_mdm_topics():
    from src.layer2_silver_curation.news_nlp.news_rules import infer_topic_code

    assert infer_topic_code("Ngân hàng Nhà nước dự kiến bơm thêm 24.500 tỷ đồng", "OMO") == "SBV_MONETARY_POLICY"
    assert infer_topic_code("Cổ đông SHB đón song hỷ: trả cổ tức bằng cổ phiếu", "") == "EARNINGS_CAPITAL_DIVIDEND"
    assert infer_topic_code("ABBank đặt cọc 1.300 tỷ để thuê trụ sở mới", "Cổ phiếu ABB") == "GOVERNANCE_EXECUTIVE_LEGAL"
    assert infer_topic_code("BIDV mở rộng thanh toán số với Samsung Pay và Garmin Pay", "") == "DIGITAL_RETAIL_ECOSYSTEM"
    assert infer_topic_code("Vietcombank rao bán nhiều nhà đất để thu hồi nợ", "") == "ASSET_QUALITY_NPL"
    assert infer_topic_code("NHNN yêu cầu các ngân hàng giảm lãi suất cho vay", "") == "CREDIT_DEPOSIT_RATES"
    assert infer_topic_code("Tin cập nhật chung", "", symbol="SECTOR") == "SBV_MONETARY_POLICY"


def test_normalize_url_and_ticker_detection_reuse_registry():
    from src.layer2_silver_curation.news_nlp.news_rules import (
        detect_bank_tickers_strict,
        normalize_news_url,
        normalize_title_key,
    )

    assert normalize_news_url("https://vneconomy.vntai-chinh.htm") == "https://vneconomy.vn/tai-chinh.htm"
    assert normalize_news_url("/ngan-hang.htm") == "https://vneconomy.vn/ngan-hang.htm"
    assert normalize_title_key("VCB: Tăng mạnh!") == "vcb tăng mạnh"

    detected = detect_bank_tickers_strict("PG Bank muốn dừng sáp nhập vào HDBank", "", {"PGB", "HDB"})
    assert "PGB" in detected
    assert "HDB" in detected
    assert "MBB" in detect_bank_tickers_strict("MB được cấp giấy phép mới", "", {"MBB"})


def test_classify_news_dataframe_marks_topic_and_noise_consistently():
    from src.layer2_silver_curation.news_nlp.news_rules import classify_news_dataframe

    df = pd.DataFrame(
        [
            {"article_id": "1", "title": "Lãi suất ngân hàng 28/12 tại MB, VPBank", "summary": "", "symbol": "MBB"},
            {"article_id": "2", "title": "NHNN hút ròng qua tín phiếu", "summary": "", "symbol": "SECTOR"},
            {"article_id": "3", "title": "Techcombank báo lãi trước thuế kỷ lục", "summary": "", "symbol": "TCB"},
        ]
    )
    out = classify_news_dataframe(df)
    assert out.loc[0, "noise_reason"] == "DAILY_DEPOSIT_RATE_TABLE_SPAM"
    assert out.loc[1, "noise_reason"] is None
    assert out.loc[1, "topic_code"] == "SBV_MONETARY_POLICY"
    assert out.loc[2, "noise_reason"] is None
    assert out.loc[2, "topic_code"] == "EARNINGS_CAPITAL_DIVIDEND"
