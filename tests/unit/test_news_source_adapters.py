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
