"""Unit tests for News Source Adapter Pattern and Fault Isolation.

Tuân thủ TDD & Code Simplification:
1. Kiểm tra Interface Contract của BaseNewsSourceAdapter.
2. Kiểm tra Cô lập lỗi cấp độ Nguồn (Source-level Error Boundary): Khi 1 nguồn bị lỗi DOM hoặc HTTP 500,
   các nguồn còn lại vẫn phải thu thập bài viết 100% bình thường.
3. Kiểm tra Cô lập lỗi cấp độ Từng bài (Item-level Error Boundary): 1 bài lỗi HTML không làm ngắt trang.
"""

import pytest
from unittest.mock import MagicMock, patch
from typing import List, Dict, Any

from src.layer1_bronze_ingestion.news_adapters.base_adapter import BaseNewsSourceAdapter
from src.layer1_bronze_ingestion.news_adapters.cafef_adapter import CafeFAdapter
from src.layer1_bronze_ingestion.news_adapters.vietstock_adapter import VietstockAdapter
from src.layer1_bronze_ingestion.news_adapters.vneconomy_adapter import VnEconomyAdapter
from src.layer1_bronze_ingestion.news_adapters.vietnambiz_adapter import VietnamBizAdapter
from src.layer1_bronze_ingestion.news_collector import NewsCrawler


class FaultyMockAdapter(BaseNewsSourceAdapter):
    """Adapter giả lập lỗi thay đổi cấu trúc DOM HTML hoặc sập server."""

    def __init__(self, should_fail_feed: bool = False, should_fail_item: bool = False):
        super().__init__(name="faulty_site", source_domain="faulty.vn")
        self.should_fail_feed = should_fail_feed
        self.should_fail_item = should_fail_item

    def fetch_feed(self, limit: int = 10) -> List[Dict[str, Any]]:
        if self.should_fail_feed:
            raise RuntimeError("DOM_STRUCTURE_CHANGED: Thẻ div.feed-item không còn tồn tại!")
        return [
            {"title": "Tin tức 1 từ Faulty Site", "url": "https://faulty.vn/tin-1.html", "summary": "Tóm tắt 1"},
            {"title": "Tin tức 2 từ Faulty Site", "url": "https://faulty.vn/tin-2.html", "summary": "Tóm tắt 2"}
        ]

    def scrape_detail(self, url: str) -> Dict[str, Any]:
        if self.should_fail_item and "tin-1" in url:
            raise ValueError("ITEM_PARSER_ERROR: Không bóc tách được nội dung bài tin 1!")
        return {
            "content": f"Toàn văn nội dung bài viết từ {url}",
            "image_url": "https://faulty.vn/thumb.jpg",
            "published_at": "2026-10-10 10:00:00"
        }


def test_base_adapter_contract():
    """Kiểm tra thuộc tính và phương thức bắt buộc của BaseNewsSourceAdapter."""
    adapter = CafeFAdapter()
    assert adapter.name == "cafef"
    assert adapter.source_domain == "cafef.vn"
    assert hasattr(adapter, "fetch_feed")
    assert hasattr(adapter, "scrape_detail")


def test_source_level_fault_isolation():
    """Kiểm tra cô lập lỗi cấp nguồn: 1 adapter sập DOM không làm dừng các adapter khác."""
    crawler = NewsCrawler()

    good_adapter_1 = CafeFAdapter()
    broken_adapter = FaultyMockAdapter(should_fail_feed=True)
    good_adapter_2 = VnEconomyAdapter()

    # Mock fetch_feed của good adapters để trả dữ liệu mẫu
    good_adapter_1.fetch_feed = MagicMock(return_value=[
        {"title": "VCB tăng trưởng tín dụng tốt", "url": "https://cafef.vn/vcb-credit.chn", "summary": "VCB tín dụng"}
    ])
    good_adapter_1.scrape_detail = MagicMock(return_value={
        "content": "Nội dung bài viết VCB từ CafeF với lợi nhuận cao.",
        "image_url": "https://cafef.vn/vcb.jpg",
        "published_at": "2026-10-10 09:00:00"
    })

    good_adapter_2.fetch_feed = MagicMock(return_value=[
        {"title": "MB Bank đẩy mạnh số hóa", "url": "https://vneconomy.vn/mb-digital.htm", "summary": "MB số hóa"}
    ])
    good_adapter_2.scrape_detail = MagicMock(return_value={
        "content": "Nội dung bài viết MB Bank số hóa từ VnEconomy.",
        "image_url": "https://vneconomy.vn/mb.jpg",
        "published_at": "2026-10-10 09:30:00"
    })

    # Cấu hình crawler chạy qua danh sách 3 adapter
    crawler.adapters = [good_adapter_1, broken_adapter, good_adapter_2]

    # Thực hiện thu thập
    collected = crawler.crawl_from_adapters(limit_per_source=2)

    # Broken adapter bị bắt lỗi tại chỗ, 2 adapter còn lại vẫn thu thập thành công 2 bài
    assert len(collected) == 2
    sources = [art["source_domain"] for art in collected]
    assert "cafef.vn" in sources
    assert "vneconomy.vn" in sources
    assert "faulty.vn" not in sources


def test_item_level_fault_isolation():
    """Kiểm tra cô lập lỗi cấp bài viết: 1 bài trong danh sách bị lỗi parser không làm bỏ dở các bài còn lại."""
    crawler = NewsCrawler()
    mixed_adapter = FaultyMockAdapter(should_fail_feed=False, should_fail_item=True)

    crawler.adapters = [mixed_adapter]
    collected = crawler.crawl_from_adapters(limit_per_source=5)

    # Tin-1 bị lỗi parser nhưng Tin-2 vẫn được bóc tách và nạp thành công
    assert len(collected) == 1
    assert collected[0]["url"] == "https://faulty.vn/tin-2.html"


def test_news_crawler_safe_fetch_retries_transient_timeout_and_does_not_retry_ssrf():
    """_safe_fetch_bytes retries transient TLS/ReadTimeout with fast connect tuple and Connection: close, but fails fast on ValueError."""
    import requests
    from src.layer1_bronze_ingestion import filing_downloader

    crawler = NewsCrawler(timeout=15, max_retries=3)
    calls = []

    def fake_get(session, url, timeout=15, max_bytes=0, headers=None):
        calls.append({"url": url, "timeout": timeout, "headers": headers})
        if len(calls) == 1:
            raise requests.exceptions.ReadTimeout("HTTPSConnectionPool: Read timed out")
        return 200, b"<rss><channel></channel></rss>", "application/rss+xml"

    with (
        patch.object(filing_downloader, "safe_http_get_bytes", side_effect=fake_get),
        patch("src.layer1_bronze_ingestion.news_collector.time.sleep", return_value=None),
    ):
        status, payload, _ = crawler._safe_fetch_bytes("https://vneconomy.vn/tai-chinh.rss")

    assert status == 200
    assert b"<rss>" in payload
    assert len(calls) == 2
    assert calls[0]["timeout"] == (5.0, 15.0)
    assert calls[0]["headers"] is None
    assert calls[1]["headers"] == {"Connection": "close"}

    # SSRF ValueError must NOT be retried
    ssrf_calls = []

    def fake_ssrf_block(*args, **kwargs):
        ssrf_calls.append(1)
        raise ValueError("Blocked non-public IP literal")

    with patch.object(filing_downloader, "safe_http_get_bytes", side_effect=fake_ssrf_block):
        with pytest.raises(ValueError, match="Blocked"):
            crawler._safe_fetch_bytes("http://127.0.0.1/secret")
    assert len(ssrf_calls) == 1


def test_crawl_vneconomy_banking_uses_rss_primary_and_falls_back_to_html_on_rss_empty():
    """crawl_vneconomy_banking prefers official VnEconomy RSS feeds, dedups URLs, and falls back to HTML if RSS fails."""
    crawler = NewsCrawler(timeout=15, max_retries=2)

    rss_sample = {
        "https://vneconomy.vn/tai-chinh.rss": [
            {
                "title": "Vietcombank dẫn đầu tăng trưởng tín dụng ngành ngân hàng",
                "url": "https://vneconomy.vn/vcb-tin-dung.htm?utm=1",
                "summary": "VCB báo lãi tích cực",
                "published_at": "2027-01-02 09:00:00",
                "image_url": "https://premedia.vneconomy.vn/vcb.jpg",
            },
            {
                "title": "Bài đã có sẵn trong kho dữ liệu trước đó",
                "url": "https://vneconomy.vn/already-seen.htm",
                "summary": "Old",
                "published_at": "2027-01-01 09:00:00",
                "image_url": "",
            },
        ],
        "https://vneconomy.vn/chung-khoan.rss": [
            {
                "title": "Vietcombank dẫn đầu tăng trưởng tín dụng ngành ngân hàng",
                "url": "https://vneconomy.vn/vcb-tin-dung.htm",
                "summary": "Duplicate across RSS feeds",
                "published_at": "2027-01-02 09:00:00",
                "image_url": "",
            },
            {
                "title": "Cổ phiếu ngân hàng bứt phá thanh khoản phiên đầu năm 2027",
                "url": "https://vneconomy.vn/cp-ngan-hang.htm",
                "summary": "Thanh khoản nhóm ngân hàng tăng mạnh",
                "published_at": "2027-01-02 10:00:00",
                "image_url": "",
            },
        ],
    }

    with (
        patch.object(crawler, "fetch_rss_feed", side_effect=lambda url, source_tag="": rss_sample.get(url, [])),
        patch.object(crawler, "_safe_fetch_bytes", side_effect=AssertionError("Should not hit HTML when RSS succeeds on max_pages=1")),
    ):
        items = crawler.crawl_vneconomy_banking(
            max_pages=1,
            existing_urls={"https://vneconomy.vn/already-seen.htm"},
        )

    assert len(items) == 2
    assert [it["url"] for it in items] == [
        "https://vneconomy.vn/vcb-tin-dung.htm",
        "https://vneconomy.vn/cp-ngan-hang.htm",
    ]
    assert all(it["source"] == "vneconomy.banking" and it["source_domain"] == "vneconomy.vn" for it in items)

    # Edge case: RSS succeeds but every URL is already seen -> return [] without redundant HTML fallback
    with (
        patch.object(crawler, "fetch_rss_feed", side_effect=lambda url, source_tag="": rss_sample.get(url, [])),
        patch.object(crawler, "_safe_fetch_bytes", side_effect=AssertionError("Should not fall back to HTML when RSS succeeded with 0 new URLs")),
    ):
        all_seen = crawler.crawl_vneconomy_banking(
            max_pages=1,
            existing_urls={
                "https://vneconomy.vn/vcb-tin-dung.htm",
                "https://vneconomy.vn/already-seen.htm",
                "https://vneconomy.vn/cp-ngan-hang.htm",
            },
        )
    assert all_seen == []

    # Fallback path: when RSS returns empty, fall back to HTML page via _safe_fetch_bytes
    sample_html = (
        b"<html><body>"
        b'<a href="/ngan-hang-nha-nuoc-dieu-hanh-lai-suat-2027.htm">'
        b"Ng\xc3\xa2n h\xc3\xa0ng Nh\xc3\xa0 n\xc6\xb0\xe1\xbb\x9bc \xc4\x91i\xe1\xbb\x81u h\xc3\xa0nh l\xc3\xa3i su\xe1\xba\xa5t n\xc4\x83m 2027"
        b"</a></body></html>"
    )
    with (
        patch.object(crawler, "fetch_rss_feed", return_value=[]),
        patch.object(crawler, "_safe_fetch_bytes", return_value=(200, sample_html, "text/html")),
        patch.object(
            crawler,
            "scrape_article_content_and_image",
            return_value={"content": "Nội dung chính sách tiền tệ NHNN", "image_url": "", "published_at": "2027-01-02 08:00:00"},
        ),
        patch("src.layer1_bronze_ingestion.news_collector.time.sleep", return_value=None),
    ):
        fallback_items = crawler.crawl_vneconomy_banking(max_pages=1)

    assert len(fallback_items) == 1
    assert fallback_items[0]["url"] == "https://vneconomy.vn/ngan-hang-nha-nuoc-dieu-hanh-lai-suat-2027.htm"


def test_vneconomy_adapter_retries_transient_read_timeout():
    """VnEconomyAdapter retries transient TLS/ReadTimeout via safe_http_get_bytes and returns parsed articles."""
    import requests
    from src.layer1_bronze_ingestion import filing_downloader

    adapter = VnEconomyAdapter(timeout=15, max_retries=3)
    attempts = []
    html = (
        b'<html><body><article>'
        b'<a href="/vcb-bao-lai-ky-luc-nam-2026.htm">Vietcombank b\xc3\xa1o l\xc3\xa3i k\xe1\xbb\xb7 l\xe1\xbb\xa5c n\xc4\x83m 2026</a>'
        b'<p>L\xe1\xbb\xa3i nhu\xe1\xba\xadn tr\xc6\xb0\xe1\xbb\x9bc thu\xe1\xba\xbf t\xc4\x83ng m\xe1\xba\xa1nh.</p>'
        b'</article></body></html>'
    )

    def flaky_fetch(session, url, timeout=15, max_bytes=0, headers=None):
        attempts.append({"timeout": timeout, "headers": headers})
        if len(attempts) == 1:
            raise requests.exceptions.ReadTimeout("TLS handshake timed out")
        return 200, html, "text/html"

    with (
        patch.object(filing_downloader, "safe_http_get_bytes", side_effect=flaky_fetch),
        patch("src.layer1_bronze_ingestion.news_adapters.vneconomy_adapter.time.sleep", return_value=None),
    ):
        items = adapter.fetch_feed(limit=5)

    assert len(attempts) == 2
    assert attempts[0]["timeout"] == (5.0, 15.0)
    assert attempts[1]["headers"] == {"Connection": "close"}
    assert len(items) == 1
    assert items[0]["url"] == "https://vneconomy.vn/vcb-bao-lai-ky-luc-nam-2026.htm"


def test_scrape_article_content_uses_safe_fetch_retry_and_fails_fast_on_ssrf():
    """scrape_article_content_and_image retries transient TLS timeouts with (5.0, timeout) and never retries SSRF ValueError."""
    import requests
    from src.layer1_bronze_ingestion import filing_downloader

    crawler = NewsCrawler(timeout=15, max_retries=5)
    vne_adapters = [a for a in crawler.adapters if isinstance(a, VnEconomyAdapter)]
    assert len(vne_adapters) == 1 and vne_adapters[0].max_retries == 5

    calls = []
    article_html = (
        b'<html><head><meta property="og:image" content="https://premedia.vneconomy.vn/img.jpg"/></head>'
        b'<body><div class="detail__content"><p>L\xe1\xbb\xa3i nhu\xe1\xba\xadn Vietcombank t\xc4\x83ng tr\xc6\xb0\xe1\xbb\x9fng m\xe1\xba\xa1nh trong qu\xc3\xbd 4 n\xc4\x83m 2026.</p></div></body></html>'
    )

    def flaky_article(session, url, timeout=15, max_bytes=0, headers=None):
        calls.append({"timeout": timeout, "headers": headers})
        if len(calls) == 1:
            raise requests.exceptions.ReadTimeout("TLS handshake timed out")
        return 200, article_html, "text/html"

    with (
        patch.object(filing_downloader, "safe_http_get_bytes", side_effect=flaky_article),
        patch("src.layer1_bronze_ingestion.news_collector.time.sleep", return_value=None),
    ):
        res = crawler.scrape_article_content_and_image("https://vneconomy.vn/vcb-q4.htm")

    assert len(calls) == 2
    assert calls[0]["timeout"] == (5.0, 15.0)
    assert calls[1]["headers"] == {"Connection": "close"}
    assert "Vietcombank" in res["content"]
    assert res["image_url"] == "https://premedia.vneconomy.vn/img.jpg"

    # SSRF ValueError must fail fast in 1 attempt with 0 sleep calls
    ssrf_calls = []
    sleep_mock = MagicMock()

    def block_ssrf(*args, **kwargs):
        ssrf_calls.append(1)
        raise ValueError("Blocked non-public IP literal")

    with (
        patch.object(filing_downloader, "safe_http_get_bytes", side_effect=block_ssrf),
        patch("src.layer1_bronze_ingestion.news_collector.time.sleep", sleep_mock),
    ):
        blocked = crawler.scrape_article_content_and_image("http://127.0.0.1/internal")

    assert blocked == {"content": "", "image_url": ""}
    assert len(ssrf_calls) == 1
    sleep_mock.assert_not_called()
