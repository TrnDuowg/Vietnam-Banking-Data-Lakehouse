"""Unit tests for Phase 1-3 upgrades: split jump detection, news cleaning, Excel export & P2 endpoints."""

import io
import pandas as pd
import openpyxl
from fastapi.testclient import TestClient

from src.layer1_bronze_ingestion.market_gap_resolver import MarketGapResolver
from src.layer2_silver_curation.news_nlp.entity_salience_filter import (
    clean_news_headline,
    is_sector_wide_headline,
)
from src.serving.api import app

client = TestClient(app)


def test_clean_news_headline_and_sector_wide_detection():
    assert clean_news_headline("TRỰC TIẾPLãi suất huy động tăng mạnh") == "Lãi suất huy động tăng mạnh"
    assert clean_news_headline("VIDEO Vietcombank báo lãi kỷ lục") == "Vietcombank báo lãi kỷ lục"
    assert clean_news_headline("ẢNHACB khai trương trụ sở mới") == "ACB khai trương trụ sở mới"

    assert is_sector_wide_headline("Top 10 ngân hàng có lãi suất cao nhất", ["VCB"]) is True
    assert is_sector_wide_headline("Biến động cổ phiếu ngân hàng", ["VCB", "TCB", "MBB"]) is True
    assert is_sector_wide_headline("VCB công bố KQKD quý 3", ["VCB"]) is False


def test_market_gap_resolver_price_jump_threshold():
    resolver = MarketGapResolver(sqlite_path=":memory:", duckdb_path=":memory:")
    assert resolver._get_price_jump_threshold("VCB") == 0.09
    assert resolver._get_price_jump_threshold("BAB") == 0.12
    assert resolver._get_price_jump_threshold("ABB") == 0.17


def test_financials_export_xlsx_returns_4_sheets():
    resp = client.get("/api/financials/VCB/export.xlsx?period_type=QUARTERLY&limit_periods=4")
    assert resp.status_code == 200
    assert "spreadsheetml.sheet" in resp.headers.get("content-type", "")
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    assert set(wb.sheetnames) >= {
        "Ty_So_CAMELS",
        "Can_Doi_Ke_Toan",
        "Ket_Qua_Kinh_Doanh",
        "Luu_Chuyen_Tien_Te",
    }


def test_phase3_market_p2_endpoints():
    r1 = client.get("/api/v1/market/bank/VCB/investor-flow?limit=10")
    assert r1.status_code == 200
    assert r1.json()["symbol"] == "VCB"

    r2 = client.get("/api/v1/market/bank/VCB/ownership")
    assert r2.status_code == 200
    assert "major_shareholders" in r2.json()
    assert "insider_trades" in r2.json()
    assert "subsidiaries" in r2.json()

    r3 = client.get("/api/v1/market/indices?symbols=VNINDEX,VN30,VNFINLEAD&start_date=2025-01-01")
    assert r3.status_code == 200
    assert "indices" in r3.json()
    assert "VNFINLEAD" in r3.json()["indices"]
    assert len(r3.json()["indices"]["VNFINLEAD"]) > 0

    r4 = client.get("/api/v1/market/bank/VCB/beta")
    assert r4.status_code == 200
    assert r4.json()["benchmark"] == "VNINDEX"


def test_market_collector_index_fallback_for_vnfinlead(monkeypatch):
    """Verify MarketCollector.fetch_index_bars falls back to VNDirect dchart when Entrade returns HTTP 400."""
    from src.layer1_bronze_ingestion.market_collector import MarketCollector

    collector = MarketCollector(max_retries=2)

    class FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)
        def json(self):
            return self._payload

    def fake_get(url, timeout=15):
        if "entrade.com.vn" in url:
            return FakeResp(400, {"status": 400, "message": "invalid symbol"})
        if "dchart-api.vndirect.com.vn" in url:
            return FakeResp(200, {
                "t": [1795910400, 1795996800],
                "o": [2100.0, 2110.0],
                "h": [2120.0, 2135.0],
                "l": [2090.0, 2105.0],
                "c": [2115.0, 2130.0],
                "v": [1000000, 1200000],
            })
        return FakeResp(404, {})

    monkeypatch.setattr(collector.session, "get", fake_get)
    df = collector.fetch_index_bars("VNFINLEAD", start_date="2026-11-28", end_date="2026-12-01")
    assert df is not None and len(df) == 2
    assert df["symbol"].iloc[0] == "VNFINLEAD"
    assert df["close"].tolist() == [2115.0, 2130.0]
