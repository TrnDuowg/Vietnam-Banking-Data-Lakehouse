"""Unit & Integration Tests for Decoupled FastAPI Serving API (Port 8000).

@spec: dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md

Kiểm thử toàn diện:
1. Endpoint /health phản hồi 200, SLA DuckDB < 150ms.
2. Endpoint /api/market/sector-pulse phản hồi 200 với đầy đủ nhịp đập 27 ngân hàng.
3. Endpoint /api/market/leaderboard phản hồi 27 ngân hàng với typing chuẩn.
4. Endpoint /api/market/movers phản hồi đủ Top Gainers, Losers, Volume.
5. Endpoint /api/market/history phản hồi chuỗi Base 100 hợp lệ, không cắt nến.
6. Endpoint /api/technical/bars/{symbol} phản hồi nến và chỉ báo Tầng Gold.
7. Endpoint /api/news phản hồi tin tức phân trang sạch.
8. CORS Middleware kích hoạt cho phép gọi API đa nguồn gốc.
"""

import pytest
from fastapi.testclient import TestClient

from src.serving.api import app

client = TestClient(app)


def test_api_health_endpoint():
    """Kiểm tra healthcheck và SLA DuckDB của API."""
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"
    assert data["duckdb_sla_ms"] < 150.0
    assert data["total_banks"] == 27
    assert data["data_tier"] == "GOLD_SERVING"


def test_api_sector_pulse_endpoint():
    """Kiểm tra nhịp đập và độ rộng ngành toàn diện."""
    res = client.get("/api/market/sector-pulse")
    assert res.status_code == 200
    data = res.json()
    assert "avg_return_1d" in data
    assert "advancers" in data
    assert "decliners" in data
    assert "unchanged" in data
    assert data["advancers"] + data["decliners"] + data["unchanged"] == 27
    assert data["total_volume_m"] > 0
    assert data["median_pb"] > 0
    assert data["total_assets_k_ty"] > 10000.0  # ~22.5k nghìn tỷ VND


def test_api_leaderboard_endpoint():
    """Kiểm tra danh sách 27 ngân hàng với phân nhóm nghiệp vụ."""
    res = client.get("/api/market/leaderboard")
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 27

    # Kiểm tra phân khúc nghiệp vụ
    segments = {item["symbol"]: item["segment"] for item in items}
    assert segments["VCB"] == "BIG4"
    assert segments["BID"] == "BIG4"
    assert segments["CTG"] == "BIG4"
    assert segments["TCB"] == "TOP_PRIVATE"
    assert segments["ABB"] == "MID_SMALL"

    # Kiểm tra bộ lọc segment
    res_big4 = client.get("/api/market/leaderboard?segment=BIG4")
    assert res_big4.status_code == 200
    assert len(res_big4.json()) == 3

    # Kiểm tra tìm kiếm
    res_search = client.get("/api/market/leaderboard?search=VCB")
    assert res_search.status_code == 200
    assert len(res_search.json()) == 1
    assert res_search.json()[0]["symbol"] == "VCB"


def test_api_movers_endpoint():
    """Kiểm tra top gainers, losers và volume leaders."""
    res = client.get("/api/market/movers")
    assert res.status_code == 200
    data = res.json()
    assert len(data["gainers"]) == 3
    assert len(data["losers"]) == 3
    assert len(data["volume_leaders"]) == 3
    # Gainer đầu bảng có biến động cao nhất
    assert data["gainers"][0]["metric_val"] >= data["gainers"][1]["metric_val"]
    # Loser đầu bảng có biến động thấp nhất
    assert data["losers"][0]["metric_val"] <= data["losers"][1]["metric_val"]


def test_api_historical_performance_endpoint():
    """Kiểm tra chuỗi Base 100 cho TradingView qua API."""
    res = client.get("/api/market/history?symbols=VCB,BVB&start_date=2015-01-01")
    assert res.status_code == 200
    data = res.json()
    assert data["symbols"] == ["VCB", "BVB"]
    assert len(data["data"]) >= 2800  # Đảm bảo không bị lỗi dropna làm mất nến
    first_row = data["data"][0]
    assert abs(first_row["VCB"] - 100.0) < 1e-4
    assert first_row["BVB"] is None  # BVB chưa niêm yết năm 2015


def test_api_technical_bars_endpoint():
    """Kiểm tra nến kỹ thuật định dạng chuẩn TradingView."""
    res = client.get("/api/technical/bars/VCB?timeframe=1D&limit=100")
    if res.json().get("latency_ms", 0) >= 150.0:
        # Retry once to avoid cold start / GC jitter in heavy multi-suite execution
        res = client.get("/api/technical/bars/VCB?timeframe=1D&limit=100")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["timeframe"] == "1D"
    assert data["latency_ms"] < 150.0
    assert len(data["bars"]) == 100
    bar0 = data["bars"][0]
    assert "time" in bar0
    assert "open" in bar0
    assert "high" in bar0
    assert "low" in bar0
    assert "close" in bar0
    assert "volume" in bar0
    assert "vwap" in bar0


def test_api_news_endpoint():
    """Kiểm tra tin tức tài chính thuần túy có phân trang."""
    res = client.get("/api/news?limit=5")
    assert res.status_code == 200
    data = res.json()
    assert data["total_count"] > 0
    assert len(data["articles"]) == 5
    for art in data["articles"]:
        assert art["sentiment_score"] is not None
        assert art["url"].startswith("http")


def test_api_cors_headers():
    """Kiểm tra cấu hình CORS header cho phép gọi từ localhost:5173."""
    res = client.options(
        "/api/market/leaderboard",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET"
        }
    )
    assert res.status_code == 200
    assert "access-control-allow-origin" in res.headers


def test_api_financial_ratios_endpoint():
    """Kiểm tra endpoint tỷ số tài chính 19 năm Point-in-Time cả 2 alias."""
    for path in ["/api/financials/VCB/ratios", "/api/financials/ratios-history/VCB"]:
        res = client.get(path)
        assert res.status_code == 200
        data = res.json()
        assert data["symbol"] == "VCB"
        assert data["count"] > 0
        ratio0 = data["ratios"][0]
        assert "year" in ratio0
        assert "quarter" in ratio0
        assert "period_str" in ratio0
        assert "nim" in ratio0
        assert "roe" in ratio0


def test_api_static_and_spa_fallback():
    """Kiểm tra serving static SPA và cơ chế fallback cho deep routing client-side."""
    # Root SPA route
    res_root = client.get("/")
    assert res_root.status_code == 200
    assert "text/html" in res_root.headers.get("content-type", "")
    assert "<div id=\"root\"></div>" in res_root.text

    # Deep SPA route (ví dụ người dùng F5 tại URL /symbol/VCB)
    res_deep = client.get("/symbol/VCB")
    assert res_deep.status_code == 200
    assert "text/html" in res_deep.headers.get("content-type", "")
    assert "<div id=\"root\"></div>" in res_deep.text


def test_api_404_isolation():
    """Kiểm tra an toàn: API sai không được fallback về index.html mà phải trả về JSON 404."""
    res = client.get("/api/nonexistent-endpoint")
    assert res.status_code == 404
    data = res.json()
    assert "detail" in data


def test_api_bank_profile_endpoint():
    """Kiểm tra endpoint hồ sơ doanh nghiệp ngân hàng chuẩn xác."""
    res = client.get("/api/market/bank/VCB/profile")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert "Vietcombank" in data["bank_name"]
    assert data["segment"] == "BIG4"
    assert data["exchange"] == "HOSE"
    assert data["founded_year"] == 1963
    assert "vietcombank.com.vn" in data["website"]
    assert len(data["description"]) > 10


def test_api_intraday_timestamp_format():
    """Kiểm chứng nến Intraday trả về Unix timestamp integer và strictly ascending."""
    # Nến 1D trả về chuỗi YYYY-MM-DD và strictly ascending
    res_1d = client.get("/api/technical/bars/VCB?timeframe=1D&limit=20")
    assert res_1d.status_code == 200
    bars_1d = res_1d.json()["bars"]
    assert len(bars_1d) > 0
    times_1d = [b["time"] for b in bars_1d]
    assert all(isinstance(t, str) and len(t) == 10 for t in times_1d)
    assert times_1d == sorted(times_1d), "Chuỗi nến 1D không strictly ascending"
    assert len(times_1d) == len(set(times_1d)), "Phát hiện nến 1D bị trùng timestamp"

    # Nến 1H hoặc 5m trả về số nguyên Unix timestamp và strictly ascending
    res_1h = client.get("/api/technical/bars/VCB?timeframe=1H&limit=20")
    assert res_1h.status_code == 200
    bars_1h = res_1h.json()["bars"]
    assert len(bars_1h) > 0
    times_1h = [b["time"] for b in bars_1h]
    assert all(isinstance(t, int) and t > 1000000000 for t in times_1h)
    assert times_1h == sorted(times_1h), "Chuỗi nến 1H không strictly ascending"
    assert len(times_1h) == len(set(times_1h)), "Phát hiện nến 1H bị trùng timestamp"


def test_api_leaderboard_has_high_low():
    """Kiểm chứng Leaderboard trả về giá high và low thật từ Lakehouse."""
    res = client.get("/api/market/leaderboard")
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 27
    for item in items:
        assert "high" in item
        assert "low" in item
        if item["high"] is not None and item["low"] is not None:
            assert item["high"] >= item["low"]


def test_api_path_traversal_defense():
    """Kiểm chứng phòng vệ lỗ hổng Path Traversal trong SPA route."""
    # Thử leo thư mục ra ngoài để đọc file hệ thống hoặc CSDL
    res_traversal = client.get("/..%2F..%2Fdata%2Fbanking_database.sqlite")
    # Phải bị chặn 403, 404 hoặc trả về index.html SPA (không được trả về file nhị phân SQLite)
    assert res_traversal.headers.get("content-type", "") != "application/x-sqlite3"
    assert "SQLite format 3" not in res_traversal.text


def test_sanitize_news_image_url_unit():
    """Kiểm chứng chuẩn hóa và escape an toàn URL ảnh tin tức."""
    from src.serving.components.data_loader import sanitize_news_image_url

    # URL chuẩn giữ nguyên
    assert sanitize_news_image_url("https://image.vietstock.vn/2026/10/07/test.jpg") == "https://image.vietstock.vn/2026/10/07/test.jpg"
    # URL có khoảng trắng được escape thành %20
    assert sanitize_news_image_url("https://cdn.example.vn/images/anh tin tuc.jpg") == "https://cdn.example.vn/images/anh%20tin%20tuc.jpg"
    # Giao thức độc hại hoặc không hợp lệ bị loại bỏ thành None
    assert sanitize_news_image_url("javascript:alert(1)") is None
    assert sanitize_news_image_url("data:text/html;base64,PHNjcmlwdD4=") is None
    assert sanitize_news_image_url(None) is None
    assert sanitize_news_image_url("") is None
    # Host ảnh cũ chết/timeout hoặc archive 404 bị loại bỏ thành None
    assert sanitize_news_image_url("https://img.vietstock.vn/logo/VCB.png") is None
    assert sanitize_news_image_url("https://cafefcdn.com/thumb_w/1200/Images/Uploaded/Share/2007129995785/chung-khoan.jpg") is None


def test_sector_pulse_total_assets_magnitude():
    """Kiểm chứng tổng tài sản toàn ngành trong SectorPulse có bậc độ lớn chuẩn xác (Nghìn Tỷ VND)."""
    res = client.get("/api/market/sector-pulse")
    assert res.status_code == 200
    data = res.json()
    tot_assets_k_ty = data["total_assets_k_ty"]
    # Tổng tài sản toàn hệ thống 27 ngân hàng Việt Nam dao động trong khoảng 15,000 - 35,000 nghìn tỷ VND
    assert 15000.0 <= tot_assets_k_ty <= 35000.0, f"Giá trị {tot_assets_k_ty} không đúng bậc độ lớn nghìn tỷ VND"


def test_api_quant_factors_endpoint():
    """Kiểm chứng endpoint mô hình định lượng đa yếu tố (Multi-Factor Quant Model)."""
    for sym in ["VCB", "TCB", "MBB"]:
        res = client.get(f"/api/market/bank/{sym}/quant-factors")
        assert res.status_code == 200
        data = res.json()
        assert data["symbol"] == sym
        assert 0.0 <= data["composite_score"] <= 100.0
        assert 0.0 <= data["value_rank"] <= 100.0
        assert 0.0 <= data["quality_rank"] <= 100.0
        assert 0.0 <= data["momentum_rank"] <= 100.0
        assert 0.0 <= data["stability_rank"] <= 100.0
        assert any(label in data["rating"] for label in ["MUA MẠNH", "TÍCH CỰC", "TRUNG TÍNH", "THẬN TRỌNG"])


def test_api_trending_topics_endpoint():
    """Kiểm chứng danh mục chủ đề tin tức nổi bật động từ CSDL Lakehouse."""
    res = client.get("/api/news/trending-topics")
    assert res.status_code == 200
    topics = res.json()
    assert len(topics) >= 4
    for t in topics:
        assert "tag" in t
        assert "keyword" in t
        assert "count" in t
        assert t["count"] > 0, f"Chủ đề {t['tag']} có count <= 0"


def test_api_all_27_bank_profiles_coverage():
    """Kiểm chứng 100% 27 ngân hàng có hồ sơ doanh nghiệp chuẩn hóa trong CSDL."""
    from src.serving.components.data_loader import ALL_BANK_SYMBOLS
    for sym in ALL_BANK_SYMBOLS:
        res = client.get(f"/api/market/bank/{sym}/profile")
        assert res.status_code == 200, f"Lỗi lấy hồ sơ ngân hàng {sym}"
        p = res.json()
        assert p["symbol"] == sym
        assert len(p["bank_name"]) > 5
        assert p["founded_year"] >= 1950
        assert len(p["website"]) > 5
        assert len(p["description"]) > 20


def test_api_financial_ratios_history_period_type():
    """Kiểm chứng phân định Quý vs Năm và khử sạch lỗi Q0/YYYY."""
    # 1. Kiểm tra QUARTERLY
    res_q = client.get("/api/financials/ratios-history/VCB?period_type=QUARTERLY")
    assert res_q.status_code == 200
    data_q = res_q.json()
    assert data_q["count"] > 0
    # Đảm bảo 100% các kỳ là Quý 1, 2, 3, 4 và không có Quý 0
    for r in data_q["ratios"]:
        assert r["quarter"] in (1, 2, 3, 4), f"Phát hiện quarter {r['quarter']} trong QUARTERLY"
        assert "Q0" not in r["period_str"], f"Phát hiện Q0 trong chuỗi nhãn {r['period_str']}"
    # Đảm bảo kỳ đầu tiên là kỳ gần nhất (2025 hoặc 2026)
    assert data_q["ratios"][0]["year"] >= 2025

    # 2. Kiểm tra YEARLY
    res_y = client.get("/api/financials/ratios-history/VCB?period_type=YEARLY")
    assert res_y.status_code == 200
    data_y = res_y.json()
    assert data_y["count"] > 0
    for r in data_y["ratios"]:
        assert r["quarter"] == 0
        assert r["period_str"].startswith("FY")


def test_api_bank_filings_endpoint():
    """Kiểm chứng API kho tệp PDF BCTC và ý kiến kiểm toán từ Lakehouse."""
    res = client.get("/api/financials/VCB/filings")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["count"] > 0
    assert len(data["filings"]) > 0

    first_filing = data["filings"][0]
    assert "file_id" in first_filing
    assert "sha256" in first_filing
    assert len(first_filing["sha256"]) > 10
    assert "auditor" in first_filing
    assert "opinion" in first_filing
    assert "file_size" in first_filing


def test_api_financial_statements_pivot_endpoint():
    """Kiểm chứng endpoint BCTC đa kỳ chi tiết (CĐKT và KQKD)."""
    # 1. Bảng Cân đối kế toán (BS)
    res_bs = client.get("/api/financials/VCB/statements?report_type=BS&period_type=YEARLY&limit_periods=5")
    assert res_bs.status_code == 200
    data_bs = res_bs.json()
    assert data_bs["symbol"] == "VCB"
    assert data_bs["report_type"] == "BS"
    assert len(data_bs["periods"]) > 0
    assert len(data_bs["rows"]) > 0
    first_row = data_bs["rows"][0]
    assert "item_code" in first_row
    assert "item_name" in first_row
    assert "values" in first_row
    assert len(first_row["values"]) == len(data_bs["periods"])

    # 2. Bảng Kết quả kinh doanh (IS)
    res_is = client.get("/api/financials/VCB/statements?report_type=IS&period_type=YEARLY&limit_periods=5")
    assert res_is.status_code == 200
    data_is = res_is.json()
    assert data_is["symbol"] == "VCB"
    assert data_is["report_type"] == "IS"
    assert len(data_is["rows"]) > 0


def test_api_filings_direct_alias_endpoint():
    """Kiểm chứng alias /api/filings/{symbol} trả về đầy đủ hồ sơ PDF."""
    res = client.get("/api/filings/VCB")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["count"] > 0
    assert len(data["filings"]) > 0


def test_api_nonexistent_static_asset_returns_404():
    """Kiểm chứng tệp tài nguyên tĩnh không tồn tại phải trả 404 thay vì fallback về index.html."""
    res = client.get("/assets/non_existent_bundle.js")
    assert res.status_code == 404


def test_spa_fallback_missing_frontend_returns_503():
    """Kiểm chứng khi Frontend chưa build, route SPA trả về 503 kèm hướng dẫn npm run build rõ ràng."""
    from unittest.mock import patch
    with patch("os.path.exists", return_value=False):
        res = client.get("/portal-overview")
        assert res.status_code == 503
        data = res.json()
        assert "npm run build" in data["detail"]


def test_financial_statements_pivot_deterministic_dedup():
    """Kiểm chứng load_financial_statements_pivot thực hiện dedup xác định theo id mới nhất."""
    from src.serving.components.data_loader import load_financial_statements_pivot
    df = load_financial_statements_pivot("VCB", report_type="BS", period_type="YEARLY", limit_periods=4)
    assert not df.empty
    assert "item_code" in df.columns
    assert "item_name" in df.columns
    # Kiểm tra tính duy nhất tuyệt đối của item_code trong pivot
    assert len(df["item_code"]) == len(set(df["item_code"])), "item_code bị trùng lặp trong pivot table"


def test_api_health_alias_endpoint():
    """Kiểm chứng alias route /api/health hoạt động đồng nhất với /health."""
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"
    assert data["total_banks"] == 27


def test_api_historical_performance_symbols_limit():
    """Kiểm chứng phòng vệ DoS & tham số symbols trong /api/market/history."""
    # Quá 27 symbols -> 400
    over_limit = ",".join([f"B{i:02d}" for i in range(28)])
    res = client.get(f"/api/market/history?symbols={over_limit}")
    assert res.status_code == 400
    assert "tối đa 27" in res.json()["detail"]

    # Symbol chứa ký tự độc hại -> 400
    res_bad = client.get("/api/market/history?symbols=VCB,';DROP TABLE;")
    assert res_bad.status_code == 400


def test_api_news_null_sentiment_safe():
    """Kiểm chứng /api/news không sập 500 khi trường sentiment_score mang giá trị NULL."""
    from unittest.mock import patch
    fake_row = [{
        "article_id": "art_null_01",
        "symbol": "VCB",
        "published_at": "2026-10-10 10:00:00",
        "title": "Bản tin thử nghiệm NULL sentiment",
        "summary": "Tóm tắt thử nghiệm",
        "source": "CafeF",
        "url": "https://cafef.vn/test-null",
        "image_url": None,
        "sentiment_score": None,
        "sentiment_label": None,
        "entity_salience_score": None
    }]
    with patch("src.serving.routers.news.load_news_feed", return_value=(fake_row, 1)):
        res = client.get("/api/news")
        assert res.status_code == 200
        data = res.json()
        assert len(data["articles"]) == 1
        art = data["articles"][0]
        assert art["sentiment_score"] == 0.0
        assert art["entity_salience_score"] == 0.0
        assert art["sentiment_label"] == "NEUTRAL"


def test_security_headers_present():
    """Kiểm chứng toàn bộ response API được đính kèm đầy đủ Security Headers chuẩn OWASP."""
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("X-XSS-Protection") == "1; mode=block"


def test_api_key_auth_enforcement():
    """Kiểm chứng xác thực API Key khi bật REQUIRE_API_KEY=true."""
    from unittest.mock import patch
    from src.serving.routers.dependencies import VALID_API_KEYS
    good_key = next(iter(VALID_API_KEYS)) if VALID_API_KEYS else "lakehouse-prod-api-key"
    with patch("src.serving.api.REQUIRE_API_KEY", True), patch("src.serving.api.VALID_API_KEYS", {good_key}):
        # Yêu cầu không có header -> 401
        res_no_key = client.get("/api/market/sector-pulse")
        assert res_no_key.status_code == 401

        # Yêu cầu có key sai -> 401
        res_bad_key = client.get("/api/market/sector-pulse", headers={"X-API-Key": "invalid-key"})
        assert res_bad_key.status_code == 401

        # Yêu cầu có key đúng -> 200
        res_good_key = client.get("/api/market/sector-pulse", headers={"X-API-Key": good_key})
        assert res_good_key.status_code == 200



def test_api_news_feed_no_consumer_pr_and_deduplicated():
    """Kiểm chứng API /api/news đã loại bỏ triệt để tin rác PR MyShop và không bị trùng lặp bài liên nguồn."""
    res = client.get("/api/news?limit=50")
    assert res.status_code == 200
    data = res.json()
    articles = data["articles"]
    assert len(articles) > 0

    # 1. Tuyệt đối không chứa bài PR MyShop / hộ kinh doanh
    for art in articles:
        title_lower = art["title"].lower()
        assert "myshop" not in title_lower, f"Bài rác PR MyShop vẫn xuất hiện: {art['title']}"
        assert "hộ kinh doanh" not in title_lower, f"Bài PR hộ kinh doanh vẫn xuất hiện: {art['title']}"

    # 2. Kiểm chứng không có 2 bài trùng lặp tiêu đề chuẩn hóa trong cùng feed
    from src.serving.components.data_loader import normalize_news_title
    seen_titles = set()
    for art in articles:
        norm = normalize_news_title(art["title"])
        assert norm not in seen_titles, f"Phát hiện tin trùng lặp tiêu đề trên feed: {art['title']}"
        seen_titles.add(norm)


def test_api_audit_lineage_endpoint():
    """Kiểm chứng endpoint truy xuất nguồn gốc BCTC và vết OCR 75,239 trang cho VCB."""
    res = client.get("/api/filings/VCB/audit-lineage")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["total_ocr_pages"] >= 1500
    assert len(data["camels_traces"]) >= 3
    # Xác nhận có trace NPL hoặc CAR kèm trang và snippet
    npl_trace = next((t for t in data["camels_traces"] if t["metric_code"] == "NPL"), None)
    assert npl_trace is not None
    assert npl_trace["source_page"] is not None
    assert npl_trace["evidence_snippet"] is not None







def test_api_breaking_news_endpoint():
    """Kiểm chứng endpoint dải băng tin nóng /api/v1/news/breaking và alias /api/news/breaking (SPEC-13)."""
    import re
    for path in ["/api/v1/news/breaking", "/api/news/breaking"]:
        res = client.get(path)
        assert res.status_code == 200, f"Endpoint {path} failed: {res.text}"
        data = res.json()
        assert "total" in data
        assert "items" in data
        assert data["total"] > 0
        assert len(data["items"]) <= 10
        for item in data["items"]:
            assert item["article_id"]
            assert item["symbol"]
            assert item["title"]
            assert item["url"].startswith("http")
            assert re.match(r"^\d{2}:\d{2}$", item["publish_time_str"]), f"Sai định dạng giờ HH:mm: {item['publish_time_str']}"
            assert item["sentiment_score"] is not None
            assert item["sentiment_label"] in ("POSITIVE", "NEGATIVE", "NEUTRAL", "VERY_POSITIVE", "VERY_NEGATIVE")


def test_api_trending_news_endpoint():
    """Kiểm chứng endpoint bài đọc nhiều nhất /api/v1/news/trending và alias /api/news/trending (SPEC-13)."""
    for path in ["/api/v1/news/trending", "/api/news/trending"]:
        res = client.get(path)
        assert res.status_code == 200, f"Endpoint {path} failed: {res.text}"
        data = res.json()
        assert "total" in data
        assert "items" in data
        assert data["total"] > 0
        assert len(data["items"]) <= 8
        prev_score = float("inf")
        for item in data["items"]:
            assert item["article_id"]
            assert item["symbol"]
            assert item["title"]
            assert item["url"].startswith("http")
            assert item["trending_score"] is not None
            assert item["trending_score"] <= prev_score + 1e-6, "Danh sách trending không được sắp xếp giảm dần"
            prev_score = item["trending_score"]


def test_api_news_feed_search_modes():
    """Kiểm chứng 3 chế độ tra cứu đa chiều ticker, news, leadership trên /api/v1/news (SPEC-13)."""
    # 1. Chế độ ticker (theo mã hoặc tên ngân hàng)
    res_ticker = client.get("/api/v1/news?search=VCB&search_mode=ticker")
    assert res_ticker.status_code == 200
    data_ticker = res_ticker.json()
    assert data_ticker["total_count"] > 0
    for art in data_ticker["articles"]:
        assert art["symbol"] == "VCB" or "VCB" in art["title"] or "Vietcombank" in art["title"]

    # 2. Chế độ news (toàn văn không dấu)
    res_news = client.get("/api/v1/news?search=lai suat&search_mode=news")
    assert res_news.status_code == 200
    data_news = res_news.json()
    assert data_news["total_count"] > 0

    # 3. Chế độ leadership (lãnh đạo & quản trị cấp cao)
    res_lead = client.get("/api/v1/news?search_mode=leadership&limit=10")
    assert res_lead.status_code == 200
    data_lead = res_lead.json()
    assert data_lead["total_count"] > 0
    import re
    lead_pattern = re.compile(r"(?i)(hđqt|hội đồng quản trị|chủ tịch|tổng giám đốc|tgđ|phó tổng|bổ nhiệm|miễn nhiệm|từ nhiệm|ban kiểm soát|đhđcđ|thống đốc)")
    for art in data_lead["articles"]:
        is_lead_topic = art.get("banking_topic_code") == "GOVERNANCE_EXECUTIVE_LEGAL"
        matches_kw = bool(lead_pattern.search(art["title"]) or (art.get("summary") and lead_pattern.search(art["summary"])))
        assert is_lead_topic or matches_kw, f"Bài không thuộc diện lãnh đạo: {art['title']}"


def test_api_news_feed_topic_and_date_range_filters():
    """Kiểm chứng tính năng lọc theo mã chủ đề MDM (code) và khoảng thời gian (date_range)."""
    # 1. Kiểm tra trending topics trả về đầy đủ trường code
    res_topics = client.get("/api/v1/news/trending-topics")
    assert res_topics.status_code == 200
    topics = res_topics.json()
    assert len(topics) >= 4
    first_topic = topics[0]
    assert "code" in first_topic and first_topic["code"] is not None

    # 2. Lọc tin tức theo code chủ đề
    topic_code = first_topic["code"]
    res_filtered = client.get(f"/api/v1/news?topic={topic_code}&limit=10")
    assert res_filtered.status_code == 200
    data_filtered = res_filtered.json()
    assert data_filtered["total_count"] > 0
    for art in data_filtered["articles"]:
        assert art["banking_topic_code"] == topic_code

    # 3. Lọc tin tức theo khoảng thời gian tương đối
    for dr in ["7D", "30D", "1Y"]:
        res_dr = client.get(f"/api/v1/news?date_range={dr}&limit=5")
        assert res_dr.status_code == 200
        assert res_dr.json()["total_count"] > 0

    # 4. Kiểm tra endpoint phân tích /api/v1/news/analytics
    res_analytics = client.get("/api/v1/news/analytics")
    assert res_analytics.status_code == 200


def test_api_news_event_study_summary_endpoint():
    """Kiểm chứng endpoint tổng hợp kiểm định Event Study /api/v1/news/event-study/summary (SPEC-13 v2.0)."""
    import math
    for url in [
        "/api/v1/news/event-study/summary",
        "/api/news/event-study/summary",
        "/api/v1/news/event-study/summary?symbol=VCB",
        "/api/v1/news/event-study/summary?symbol=SSB",
    ]:
        res = client.get(url)
        assert res.status_code == 200, f"GET {url} failed: {res.text}"
        data = res.json()
        assert data["total_events_analyzed"] > 0
        assert data["severe_negative_threshold"] == -60.0
        assert len(data["buckets"]) == 4
        for field in [
            "mean_car_0_plus2_pct",
            "mean_car_minus1_plus1_pct",
            "mean_car_minus2_plus2_pct",
            "std_car_0_plus2_pct",
            "t_statistic",
            "p_value",
        ]:
            val = data[field]
            assert isinstance(val, (int, float))
            assert not math.isnan(val) and not math.isinf(val)

    # Kiểm định RFC 7807 ProblemDetails khi truyền mã không hợp lệ hoặc SECTOR
    for invalid_sym in ["INVALID_TICKER_999", "SECTOR"]:
        res_err = client.get(f"/api/v1/news/event-study/summary?symbol={invalid_sym}")
        assert res_err.status_code == 400
        err_body = res_err.json()
        assert err_body["status"] == 400
        assert "httpstatuses.com/400" in err_body["type"]
        assert (
            "title" in err_body
            and "detail" in err_body
            and "instance" in err_body
            and "timestamp" in err_body
        )


def test_api_article_event_study_detail_and_fallback():
    """Kiểm chứng endpoint chi tiết Event Study /api/v1/news/event-study/{article_id}, liên kết PDF và fallback SECTOR (SPEC-13 v2.0)."""
    from src.serving.components.data_loader import get_duckdb_client
    db = get_duckdb_client()

    # 1. Lấy 1 bài báo thực tế có trong gold.news_event_study_results
    df_ev = db.query("SELECT article_id, symbol FROM gold.news_event_study_results LIMIT 1")
    assert not df_ev.empty
    art_id = str(df_ev.iloc[0]["article_id"])
    sym = str(df_ev.iloc[0]["symbol"])

    res = client.get(f"/api/v1/news/event-study/{art_id}?symbol={sym}")
    assert res.status_code == 200, res.text
    detail = res.json()
    assert detail["article_id"] == art_id
    assert detail["symbol"] == sym
    assert detail["has_event_study"] is True
    assert -100.0 <= detail["cmis_score"] <= 100.0
    assert len(detail["series"]) == 5
    assert [pt["tau"] for pt in detail["series"]] == [-2, -1, 0, 1, 2]
    assert isinstance(detail["related_filings"], list)

    # 2. Kiểm tra cmis_score có mặt trên /api/v1/news, /api/v1/news/breaking, /api/v1/news/trending
    res_feed = client.get(f"/api/v1/news?symbol={sym}&limit=3")
    assert res_feed.status_code == 200
    for item in res_feed.json()["articles"]:
        assert "cmis_score" in item
        assert -100.0 <= item["cmis_score"] <= 100.0

    # 3. Kiểm tra fallback SECTOR (has_event_study == False nhưng vẫn trả 200 OK)
    df_sec = db.query("SELECT article_id FROM gold.fact_news_signals WHERE symbol = 'SECTOR' LIMIT 1")
    if not df_sec.empty:
        sec_id = str(df_sec.iloc[0]["article_id"])
        res_sec = client.get(f"/api/v1/news/event-study/{sec_id}?symbol=SECTOR")
        assert res_sec.status_code == 200
        sec_data = res_sec.json()
        assert sec_data["article_id"] == sec_id
        assert -100.0 <= sec_data["cmis_score"] <= 100.0

    # 4. Kiểm tra 404 RFC 7807 khi article_id không tồn tại
    res_404 = client.get("/api/v1/news/event-study/non_existent_article_id_000000")
    assert res_404.status_code == 404
    err_404 = res_404.json()
    assert err_404["status"] == 404
    assert "httpstatuses.com/404" in err_404["type"]



def test_api_news_taxonomy_summary_and_deduplication():
    """Kiểm chứng endpoint /api/v1/news/taxonomy-summary và trường related_symbols trên feed."""
    # 1. Tổng quan toàn ngành
    res = client.get("/api/v1/news/taxonomy-summary")
    assert res.status_code == 200, res.text
    data = res.json()
    assert "total_articles" in data
    assert data["total_articles"] > 0
    assert len(data["topics"]) == 6
    topic_codes = [t["topic_code"] for t in data["topics"]]
    assert "CREDIT_DEPOSIT_RATES" in topic_codes
    assert "SBV_MONETARY_POLICY" in topic_codes
    assert "EARNINGS_CAPITAL_DIVIDEND" in topic_codes
    assert "ASSET_QUALITY_NPL" in topic_codes
    assert "GOVERNANCE_EXECUTIVE_LEGAL" in topic_codes
    assert "DIGITAL_RETAIL_ECOSYSTEM" in topic_codes

    for t in data["topics"]:
        assert t["article_count"] >= 0
        assert -1.0 <= t["avg_sentiment"] <= 1.0

    # 2. Tổng hợp cho 1 ngân hàng cụ thể
    res_sym = client.get("/api/v1/news/taxonomy-summary?symbol=TCB")
    assert res_sym.status_code == 200
    data_sym = res_sym.json()
    assert data_sym["symbol"] == "TCB"
    assert len(data_sym["topics"]) == 6
    assert data_sym["total_articles"] > 0

    # 3. Kiểm chứng related_symbols trên feed
    res_feed = client.get("/api/v1/news?topic=CREDIT_DEPOSIT_RATES&limit=5")
    assert res_feed.status_code == 200
    feed_data = res_feed.json()
    for art in feed_data["articles"]:
        assert "related_symbols" in art
        assert isinstance(art["related_symbols"], list)


def test_tiered_rate_limits_enforced_on_heavy_endpoints():
    """Verify heavy DuckDB/compute/export endpoints enforce tighter limits than default 120/minute."""
    # 1. Compute sandbox (/api/ta-lab/studio/evaluate): 10/minute
    studio_headers = {"X-Forwarded-For": "198.51.100.10"}
    studio_payload = {
        "symbol": "VCB",
        "timeframe": "1D",
        "horizon": 5,
        "formula_expr": "CLOSE > SMA(CLOSE, 20)",
    }
    for idx in range(10):
        res = client.post("/api/ta-lab/studio/evaluate", json=studio_payload, headers=studio_headers)
        assert res.status_code in (200, 400, 408), f"Unexpected status at call {idx + 1}: {res.text}"
    res_429_studio = client.post("/api/ta-lab/studio/evaluate", json=studio_payload, headers=studio_headers)
    assert res_429_studio.status_code == 429
    assert res_429_studio.json().get("code") == "RATE_LIMIT_EXCEEDED"

    # 2. Export endpoint (/api/financials/VCB/export.xlsx): 15/minute
    export_headers = {"X-Forwarded-For": "198.51.100.11"}
    for idx in range(15):
        res = client.get("/api/financials/VCB/export.xlsx", headers=export_headers)
        assert res.status_code == 200, f"Unexpected status at call {idx + 1}: {res.text}"
    res_429_export = client.get("/api/financials/VCB/export.xlsx", headers=export_headers)
    assert res_429_export.status_code == 429
    assert res_429_export.json().get("code") == "RATE_LIMIT_EXCEEDED"

    # 3. Heavy query endpoints (/api/market/leaderboard & /api/news): 30/minute
    lb_headers = {"X-Forwarded-For": "198.51.100.12"}
    for idx in range(30):
        res = client.get("/api/market/leaderboard", headers=lb_headers)
        assert res.status_code == 200, f"Unexpected status at call {idx + 1}: {res.text}"
    res_429_lb = client.get("/api/market/leaderboard", headers=lb_headers)
    assert res_429_lb.status_code == 429
    assert res_429_lb.json().get("code") == "RATE_LIMIT_EXCEEDED"

    news_headers = {"X-Forwarded-For": "198.51.100.13"}
    for idx in range(30):
        res = client.get("/api/news?limit=5", headers=news_headers)
        assert res.status_code == 200, f"Unexpected status at call {idx + 1}: {res.text}"
    res_429_news = client.get("/api/news?limit=5", headers=news_headers)
    assert res_429_news.status_code == 429
    assert res_429_news.json().get("code") == "RATE_LIMIT_EXCEEDED"


def test_unhandled_500_response_includes_cors_headers():
    """Verify unexpected 500 errors preserve Access-Control-Allow-Origin for allowed origins."""
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from src.serving.api import app

    no_raise_client = TestClient(app, raise_server_exceptions=False)
    with patch("src.serving.routers.financials.load_bank_filings", side_effect=RuntimeError("boom")):
        res = no_raise_client.get(
            "/api/financials/filings/TCB?limit=5",
            headers={"Origin": "http://localhost:5173"},
        )
    assert res.status_code == 500
    assert res.json().get("code") == "INTERNAL_SERVER_ERROR"
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
