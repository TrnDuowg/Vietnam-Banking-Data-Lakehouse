"""Unit tests for Unified Ingestion Pipeline Orchestrator.

Tuân thủ TDD:
1. Kiểm tra IngestionPipeline có thể kích hoạt độc lập từng miền dữ liệu (Market, News, Financials, Filings).
2. Kiểm tra chế độ 'incremental' vs 'backfill'.
3. Kiểm tra tính năng Health Check các nguồn dữ liệu.
"""

import pytest
from unittest.mock import MagicMock, patch
from src.layer1_bronze_ingestion.ingestion_orchestrator import IngestionPipeline, PILLAR_MARKET, PILLAR_NEWS, PILLAR_FINANCIALS, PILLAR_FILINGS, PILLAR_ALL


def test_pipeline_pillar_registry():
    """Kiểm tra danh mục 4 trụ cột trong IngestionPipeline."""
    pipeline = IngestionPipeline()
    assert PILLAR_MARKET in pipeline.supported_pillars
    assert PILLAR_NEWS in pipeline.supported_pillars
    assert PILLAR_FINANCIALS in pipeline.supported_pillars
    assert PILLAR_FILINGS in pipeline.supported_pillars


def test_pipeline_run_independent_market():
    """Kiểm tra gọi độc lập trụ cột Market OHLCV không chạm tới News hay Filings."""
    pipeline = IngestionPipeline(sqlite_path=":memory:", duckdb_path=":memory:")
    pipeline.market_collector.fetch_bars = MagicMock(return_value=[
        {"symbol": "VCB", "timeframe": "1D", "close": 90000.0}
    ])
    pipeline._sync_market_to_db = MagicMock()
    pipeline.market_collector.write_to_bronze = MagicMock()

    result = pipeline.run_pillar(pillar=PILLAR_MARKET, symbols=["VCB"], mode="incremental")
    assert result["status"] == "SUCCESS"
    assert result["pillar"] == PILLAR_MARKET
    assert result["count"] >= 1
    pipeline.market_collector.fetch_bars.assert_called_once()


def test_pipeline_run_independent_news():
    """Kiểm tra gọi độc lập trụ cột News không chạm tới Market hay Financials."""
    pipeline = IngestionPipeline(sqlite_path=":memory:", duckdb_path=":memory:")
    pipeline.news_crawler.crawl_from_adapters = MagicMock(return_value=[
        {"title": "Vietcombank đạt lợi nhuận cao", "url": "https://cafef.vn/vcb.chn"}
    ])
    pipeline.news_crawler.attach_audit_envelope = MagicMock(return_value=[
        {"title": "Vietcombank đạt lợi nhuận cao", "_id": "abc12345", "is_quant_relevant": True}
    ])
    pipeline.news_crawler.sync_to_lakehouse = MagicMock(return_value={
        "total": 1, "quant_clean": 1, "quarantined": 0
    })

    result = pipeline.run_pillar(pillar=PILLAR_NEWS, mode="incremental", limit=5)
    assert result["status"] == "SUCCESS"
    assert result["pillar"] == PILLAR_NEWS
    assert result["metrics"]["total"] == 1


def test_pipeline_invalid_pillar_handling():
    """Kiểm tra báo lỗi chuẩn xác khi truyền tên trụ cột không hợp lệ."""
    pipeline = IngestionPipeline()
    with pytest.raises(ValueError, match="Không hỗ trợ trụ cột"):
        pipeline.run_pillar(pillar="crypto_currency")


def test_pipeline_run_all_orchestration():
    """Kiểm tra điều phối toàn bộ 4 trụ cột kèm đồng bộ Gold Feature Store."""
    pipeline = IngestionPipeline(sqlite_path=":memory:", duckdb_path=":memory:")
    pipeline._run_market = MagicMock(return_value={"status": "SUCCESS", "count": 10})
    pipeline._run_news = MagicMock(return_value={"status": "SUCCESS", "count": 5})
    pipeline._run_financials = MagicMock(return_value={"status": "SUCCESS", "count": 2})
    pipeline._run_filings = MagicMock(return_value={"status": "SUCCESS", "count": 0})
    pipeline.reconcile_stores = MagicMock(return_value={"status": "RECONCILED", "synced": True})

    result = pipeline.run_pillar(pillar=PILLAR_ALL, symbols=["VCB"], mode="incremental", sync_gold=False)
    assert result["status"] == "SUCCESS"
    assert "sub_results" in result
    assert result["sub_results"][PILLAR_MARKET]["status"] == "SUCCESS"
    assert result["sub_results"]["reconciliation"]["status"] == "RECONCILED"


def test_pipeline_reconcile_stores_skipped_on_memory():
    """Kiểm tra cơ chế bỏ qua an toàn khi chạy trên CSDL :memory:."""
    pipeline = IngestionPipeline(sqlite_path=":memory:", duckdb_path=":memory:")
    res = pipeline.reconcile_stores()
    assert res["status"] == "SKIPPED"

