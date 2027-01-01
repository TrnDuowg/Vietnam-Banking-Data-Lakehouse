"""Unit tests for Multi-Source News Ingestion (CafeF, VnEconomy, VnExpress).

Tuân thủ TDD & SPEC-INGEST-003 v5.0:
1. Đảm bảo cấu trúc 5 trường hiển thị Web Portal: title, summary, content, source, image_url.
2. Kiểm tra phân loại 3 luồng tin nghiệp vụ.
3. Kiểm tra khả năng xử lý bài viết đa nguồn.
"""

import pytest
from unittest.mock import MagicMock, patch
from src.layer1_bronze_ingestion.news_collector import NewsCrawler, CAFEF_RSS_ENDPOINTS


def test_news_crawler_multi_source_endpoints():
    """Kiểm tra danh sách endpoint RSS có đủ các nguồn uy tín."""
    endpoints_tags = [item[0] for item in CAFEF_RSS_ENDPOINTS]
    assert "cafef_banking" in endpoints_tags
    assert "vnexpress_business" in endpoints_tags


def test_classify_stream_logic():
    """Kiểm tra logic phân loại 3 luồng tin nghiệp vụ."""
    crawler = NewsCrawler()

    # Luồng 1: Sự kiện chứng khoán
    event_stream = crawler.classify_stream("VCB thông báo ngày GDKHQ trả cổ tức 38.8%", "Đại hội cổ đông thông qua")
    assert event_stream == "equity_event"

    # Luồng 2: Ngành ngân hàng & chính sách
    sector_stream = crawler.classify_stream("Ngân hàng Nhà nước hạ lãi suất điều hành", "Thống đốc ký ban hành thông tư mới")
    assert sector_stream == "banking_sector"

    # Luồng 3: Tin chung
    general_stream = crawler.classify_stream("Vietcombank khai trương chi nhánh mới tại Đà Nẵng", "Buổi lễ diễn ra trang trọng")
    assert general_stream == "general"


def test_scrape_article_contract():
    """Kiểm tra hợp đồng dữ liệu bóc tách bài báo luôn trả về content và image_url."""
    crawler = NewsCrawler()
    
    # Mock một response HTML cơ bản
    mock_html = """
    <html>
        <head>
            <meta property="og:image" content="https://cafefcdn.com/test_thumb.jpg" />
        </head>
        <body>
            <div id="mainContent">
                <p>Nội dung bài viết ngân hàng thương mại cổ phần có đầy đủ thông tin chi tiết dài hơn 40 ký tự.</p>
            </div>
        </body>
    </html>
    """
    from src.layer1_bronze_ingestion import filing_downloader

    with (
        patch.object(filing_downloader, "validate_public_http_url", return_value=None),
        patch.object(crawler.session, "get") as mock_get,
    ):
        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False
        mock_resp.status_code = 200
        mock_resp.is_redirect = False
        mock_resp.is_permanent_redirect = False
        mock_resp.headers = {"Content-Type": "text/html"}
        mock_resp.iter_content.return_value = [mock_html.encode("utf-8")]
        mock_get.return_value = mock_resp

        result = crawler.scrape_article_content_and_image("https://cafef.vn/bai-viet-test.chn")
        assert "image_url" in result
        assert result["image_url"] == "https://cafefcdn.com/test_thumb.jpg"
        assert "Nội dung bài viết ngân hàng" in result["content"]


def test_attach_audit_envelope_with_salience_and_simhash():
    """Kiểm tra gắn Audit Envelope chuẩn v6.0 có trường Salience Score, cờ is_quant_relevant và SimHash 64-bit."""
    crawler = NewsCrawler()
    articles = [{
        "title": "Vietcombank (VCB) dẫn đầu lợi nhuận toàn ngành ngân hàng",
        "url": "https://cafef.vn/vcb-loi-nhuan-ky-luc.chn",
        "summary": "Vietcombank đạt lợi nhuận trước thuế cao nhất quý 3.",
        "content": "Ngân hàng TMCP Ngoại thương Việt Nam (VCB) công bố kết quả kinh doanh tăng trưởng tín dụng tốt, nợ xấu thấp.",
        "published_at": "2026-10-04 10:00:00",
        "source": "cafef",
        "source_domain": "cafef.vn",
        "image_url": "https://cafefcdn.com/thumb.jpg"
    }]

    enveloped = crawler.attach_audit_envelope(articles, source_name="cafef.test")
    assert len(enveloped) == 1
    rec = enveloped[0]

    assert rec["_schema_version"] == "6.0.0"
    assert "_checksum_md5" in rec
    assert rec["primary_ticker"] == "VCB"
    assert "salience_score" in rec
    assert rec["salience_score"] >= 0.45
    assert rec["is_quant_relevant"] is True
    assert "simhash_64" in rec
    assert rec["simhash_64"].startswith("0x")


def test_deduplicate_near_duplicates_in_crawler():
    """Kiểm tra hàm deduplicate_near_duplicates loại bỏ bài báo sao chép thông cáo."""
    crawler = NewsCrawler()
    articles = [
        {
            "title": "Vietcombank chốt quyền chi trả cổ tức tiền mặt 18.1%",
            "url": "https://cafef.vn/vcb-co-tuc-1.chn",
            "summary": "Chi trả cổ tức",
            "content": "Vietcombank vừa công bố nghị quyết Hội đồng quản trị về việc chi trả cổ tức bằng tiền mặt tỷ lệ 18.1% cho cổ đông.",
            "published_at": "2026-10-04 09:00:00"
        },
        {
            "title": "(Vietstock) - Vietcombank chốt quyền chi trả cổ tức tiền mặt 18.1%",
            "url": "https://vietstock.vn/vcb-co-tuc-2.htm",
            "summary": "Chi trả cổ tức",
            "content": "Vietcombank vừa công bố nghị quyết Hội đồng quản trị về việc chi trả cổ tức bằng tiền mặt tỷ lệ 18.1% cho cổ đông hiện hữu.",
            "published_at": "2026-10-04 09:15:00"
        },
        {
            "title": "Thị trường bất động sản quý 4 ấm dần lên",
            "url": "https://cafef.vn/bds-q4.chn",
            "summary": "Thị trường địa ốc",
            "content": "Giao dịch căn hộ chung cư tại Hà Nội và TP.HCM ghi nhận dấu hiệu khởi sắc nhẹ dịp cuối năm.",
            "published_at": "2026-10-04 09:30:00"
        }
    ]

    enveloped = crawler.attach_audit_envelope(articles, source_name="multi_test")
    unique_articles, dup_count = crawler.deduplicate_near_duplicates(enveloped, threshold=0.80)
    assert dup_count == 1
    assert len(unique_articles) == 2


def test_sync_to_lakehouse_quarantine_routing(tmp_path):
    """Kiểm tra hàm sync_to_lakehouse tự động phân luồng bài báo cách ly vào silver_quarantine_news."""
    import sqlite3
    db_file = str(tmp_path / "test_banking.sqlite")

    crawler = NewsCrawler()
    articles = [
        {
            "title": "Vietcombank (VCB) bứt phá lợi nhuận quý 3",
            "url": "https://cafef.vn/vcb-loi-nhuan.chn",
            "summary": "Tăng trưởng lợi nhuận",
            "content": "Ngân hàng TMCP Ngoại thương Việt Nam công bố lợi nhuận quý 3 tăng trưởng mạnh, nợ xấu thấp.",
            "published_at": "2026-10-04 10:00:00"
        },
        {
            "title": "Công an cảnh báo thủ đoạn lừa đảo qua tài khoản MBBank",
            "url": "https://cafef.vn/lua-dao-atm.chn",
            "summary": "Cảnh báo lừa đảo",
            "content": "Công an quận 1 đang điều tra đối tượng lừa đảo chuyển tiền chiếm đoạt tiền qua cây ATM.",
            "published_at": "2026-10-04 10:30:00"
        }
    ]

    enveloped = crawler.attach_audit_envelope(articles, source_name="test.sync")
    stats = crawler.sync_to_lakehouse(enveloped, sqlite_path=db_file)

    assert stats["total"] == 2
    assert stats["quarantined"] == 1
    assert stats["quant_clean"] == 1

    # Kiểm tra CSDL SQLite đã tạo bảng và có bài cách ly kèm PRAGMA WAL
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode;")
    j_mode = cur.fetchone()[0]
    assert j_mode.lower() == "wal"

    cur.execute("SELECT article_id, symbol, quarantine_reason FROM silver_quarantine_news")
    quarantine_rows = cur.fetchall()
    assert len(quarantine_rows) == 1
    assert quarantine_rows[0][1] == "MBB"
    assert quarantine_rows[0][2] == "CRIME_BLOTTER_NO_FINANCIAL_CONTEXT"

    cur.execute("SELECT _id, primary_ticker, title FROM news")
    news_rows = cur.fetchall()
    assert len(news_rows) == 1
    assert news_rows[0][1] == "VCB"

    cur.execute("SELECT article_id, symbol, sentiment_label FROM silver_news_sentiment")
    sentiment_rows = cur.fetchall()
    assert len(sentiment_rows) == 1
    assert sentiment_rows[0][1] == "VCB"

    conn.close()


def test_extract_date_from_url_and_resolve_published_at():
    """Kiểm tra regex trích xuất mốc thời gian xuất bản từ URL và thứ tự ưu tiên."""
    crawler = NewsCrawler()

    # 1. Vietstock URL format YYYY/MM
    vietstock_url = "https://vietstock.vn/2026/10/sp-global-market-intelligence-hdbank-757-1499670.htm"
    assert crawler.extract_date_from_url(vietstock_url) == "2026-10-01 08:00:00"

    # 2. CafeF URL format YYYYMMDD
    cafef_url = "https://cafef.vn/lo-dien-ngan-hang-dau-tien-2026100715301234.chn"
    assert crawler.extract_date_from_url(cafef_url) == "2026-10-07 08:00:00"

    # 3. YYYY/MM/DD URL format
    standard_url = "https://baodautu.vn/2026/10/09/vietcombank-tang-von.html"
    assert crawler.extract_date_from_url(standard_url) == "2026-10-09 08:00:00"

    # 4. Fallback priority: detail_pub > item_pub > URL regex > now
    # Trường hợp có detail_pub thật
    assert crawler.resolve_published_at("2026-10-07 15:05:26", "2026-10-07 14:00:00", cafef_url) == "2026-10-07 15:05:26"
    # Trường hợp thiếu detail_pub nhưng có item_pub
    assert crawler.resolve_published_at("", "2026-10-07 14:00:00", cafef_url) == "2026-10-07 14:00:00"
    # Trường hợp cả hai rỗng -> dùng URL regex
    assert crawler.resolve_published_at("", "", cafef_url) == "2026-10-07 08:00:00"
    # Trường hợp URL không có ngày -> fallback về now
    now_pub = crawler.resolve_published_at("", "", "https://example.com/no-date-article.html")
    assert len(now_pub) == 19
    assert now_pub.startswith("202")

