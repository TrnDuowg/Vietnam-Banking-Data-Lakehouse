"""
tests/unit/test_news_search_unaccented.py
=========================================
Anti-Gaming TDD Suite for:
1. Unaccented Vietnamese Full-Text Search in News Feed (gõ không dấu ra có dấu)
2. Case-Insensitive Search across Title and Summary
3. Date Range Filter (7D, 30D, 90D, 1Y)
"""

import pytest
import re
from fastapi.testclient import TestClient
from src.serving.api import app

client = TestClient(app)


def test_news_search_unaccented_vietnamese_query():
    """Xác thực người dùng gõ tiếng Việt không dấu 'lai suat' tìm được bài có dấu 'lãi suất'."""
    resp = client.get("/api/v1/news?search=lai suat&limit=10")
    assert resp.status_code == 200, f"Expected 200 got {resp.status_code}: {resp.text}"
    data = resp.json()

    assert data["total_count"] > 0, "Phải tìm thấy ít nhất 1 bài viết khi gõ 'lai suat'"
    articles = data["articles"]
    assert len(articles) > 0

    # Kiểm tra ít nhất 1 bài viết trong top kết quả có chứa chữ lãi suất (có dấu)
    pattern = re.compile(r"(?i)l[aàáảãạăằắẳẵặâầấẩẫậ][iìíỉĩị]\s+s[uùúủũụưừứửữự][aàáảãạăằắẳẵặâầấẩẫậ]t")
    matches = [
        a for a in articles 
        if pattern.search(a["title"] or "") or pattern.search(a["summary"] or "")
    ]
    assert len(matches) > 0, "Kết quả tìm kiếm phải chứa nội dung khớp với 'lãi suất'"


def test_news_search_case_insensitivity():
    """Xác thực tìm kiếm không phân biệt chữ hoa, chữ thường."""
    resp_lower = client.get("/api/v1/news?search=vietcombank&limit=5")
    resp_upper = client.get("/api/v1/news?search=VIETCOMBANK&limit=5")

    assert resp_lower.status_code == 200
    assert resp_upper.status_code == 200
    assert resp_lower.json()["total_count"] > 0
    assert resp_upper.json()["total_count"] > 0


def test_news_search_date_range_filter():
    """Xác thực bộ lọc thời gian date_range=30D chỉ trả về các bài báo trong vòng 30 ngày gần nhất."""
    resp = client.get("/api/v1/news?date_range=30D&limit=20")
    assert resp.status_code == 200
    articles = resp.json()["articles"]
    assert len(articles) > 0

    # Toàn bộ bài báo trong 30D phải có published_at >= 2026-09-01
    for a in articles:
        pub = a["published_at"]
        assert pub >= "2026-09-01", f"Bài báo {a['article_id']} có ngày {pub} cũ hơn mốc 30 ngày (2026-09-01)"


def test_news_search_empty_query_fallback():
    """Kiểm thử phòng thủ: Khi search rỗng hoặc toàn khoảng trắng, trả về tin tức thông thường mà không lỗi."""
    resp = client.get("/api/v1/news?search=   &limit=5")
    assert resp.status_code == 200
    assert len(resp.json()["articles"]) == 5
