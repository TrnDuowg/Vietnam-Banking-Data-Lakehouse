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
    assert (
        normalize_news_url("https://s.cafef.vn//cafef.vn/abc-188250925.chn")
        == "https://cafef.vn/abc-188250925.chn"
    )
    assert (
        normalize_news_url("http://s.cafef.vn//cafef.vn/abc-188250925.chn")
        == "http://cafef.vn/abc-188250925.chn"
    )
    assert normalize_title_key("VCB: Tăng mạnh!") == "vcb tăng mạnh"

    detected = detect_bank_tickers_strict("PG Bank muốn dừng sáp nhập vào HDBank", "", {"PGB", "HDB"})
    assert "PGB" in detected
    assert "HDB" in detected
    assert "MBB" in detect_bank_tickers_strict("MB được cấp giấy phép mới", "", {"MBB"})


def test_sanitize_news_image_url_value_drops_synthetic_cafef_placeholders():
    from src.layer2_silver_curation.news_nlp.news_rules import sanitize_news_image_url_value

    assert (
        sanitize_news_image_url_value(
            "https://cafefcdn.com/thumb_w/1200/Cơ quan công an công bố thông tin ban đầu"
        )
        is None
    )
    assert (
        sanitize_news_image_url_value(
            "https://cafefcdn.com/thumb_w/1200/2026/10/01/real-photo.jpg"
        )
        == "https://cafefcdn.com/thumb_w/1200/2026/10/01/real-photo.jpg"
    )
    assert (
        sanitize_news_image_url_value(
            "https://cafefcdn.com/zoom/600_315/2026/10/01/avatar.png?v=1"
        )
        == "https://cafefcdn.com/zoom/600_315/2026/10/01/avatar.png?v=1"
    )
    assert sanitize_news_image_url_value("") is None
    assert sanitize_news_image_url_value(None) is None
    assert sanitize_news_image_url_value("ftp://invalid.example/img.jpg") is None


def test_sql_news_url_and_image_helpers_in_duckdb():
    import duckdb
    import pytest

    from src.layer2_silver_curation.news_nlp.news_rules import (
        normalize_news_url,
        sanitize_news_image_url_value,
        sql_resolved_news_url,
        sql_sanitized_image_url,
    )

    assert normalize_news_url(float("nan")) == ""
    assert normalize_news_url("https://vneconomy.vn.evil.com/x") == "https://vneconomy.vn.evil.com/x"
    assert normalize_news_url("https://vneconomy.vn:443/x") == "https://vneconomy.vn:443/x"
    assert normalize_news_url("http://vneconomy.vnslug.htm") == "http://vneconomy.vn/slug.htm"
    assert sanitize_news_image_url_value("HTTPS://cdn.test/a.webp#top") == "HTTPS://cdn.test/a.webp#top"
    assert sanitize_news_image_url_value("httpd://cdn.test/a.jpg") is None
    with pytest.raises(ValueError):
        sql_resolved_news_url("n; DROP TABLE x; --")

    con = duckdb.connect(":memory:")
    try:
        expr_u = sql_resolved_news_url("t.")
        expr_i = sql_sanitized_image_url("t.img")
        rows = con.execute(
            f"""
            WITH t(id, url, _source_url, source_url, img) AS (
                VALUES
                  (1, NULL, 'https://s.cafef.vn//cafef.vn/abc-188.chn', NULL, 'https://cafefcdn.com/thumb_w/1200/Tiêu đề giả'),
                  (2, '', 'https://vneconomy.vnslug-1.htm', NULL, 'https://cafefcdn.com/thumb_w/1200/2026/a.jpg'),
                  (3, NULL, 'http://s.cafef.vn//cafef.vn/xyz.chn', NULL, 'https://cafefcdn.com/zoom/600_315/a.png?v=1'),
                  (4, 'https://cafef.vn/ok.chn', 'https://cafef.vn/ok.chn', NULL, 'HTTPS://cdn.test/a.webp#top'),
                  (5, NULL, 'http://vneconomy.vnslug-2.htm', NULL, 'httpd://bad/img.jpg'),
                  (6, '   ', '', 'https://vneconomy.vn/from-third.htm', '   '),
                  (7, '/ngan-hang.htm', NULL, NULL, NULL),
                  (8, 'https://vneconomy.vn.evil.com/x', NULL, NULL, 'https://cafefcdn.com/thumb_w/1200/2026/b.jpeg#frag')
            )
            SELECT t.id, {expr_u} AS u, {expr_i} AS i FROM t ORDER BY t.id
            """
        ).fetchall()
    finally:
        con.close()

    assert rows == [
        (1, "https://cafef.vn/abc-188.chn", None),
        (2, "https://vneconomy.vn/slug-1.htm", "https://cafefcdn.com/thumb_w/1200/2026/a.jpg"),
        (3, "http://cafef.vn/xyz.chn", "https://cafefcdn.com/zoom/600_315/a.png?v=1"),
        (4, "https://cafef.vn/ok.chn", "HTTPS://cdn.test/a.webp#top"),
        (5, "http://vneconomy.vn/slug-2.htm", None),
        (6, "https://vneconomy.vn/from-third.htm", None),
        (7, "https://vneconomy.vn/ngan-hang.htm", None),
        (8, "https://vneconomy.vn.evil.com/x", "https://cafefcdn.com/thumb_w/1200/2026/b.jpeg#frag"),
    ]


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
