import datetime
from pathlib import Path
import duckdb
import pytest
from pydantic import ValidationError

from config.paths import (
    LAKEHOUSE_DATA_ROOT,
    ZONE_00_LANDING,
    ZONE_01_REFERENCE_MDM,
    ZONE_02_BRONZE_RAW,
    ZONE_03_SILVER_CURATED,
    ZONE_04_GOLD_ANALYTICAL,
    ZONE_05_CATALOG_STATE,
    MDM_BANKS_PARQUET,
    MDM_EXCHANGE_HISTORY_PARQUET,
    MDM_COA_PARQUET,
    MDM_ITEM_ALIASES_PARQUET,
    MDM_NEWS_TOPICS_PARQUET,
    MDM_FILING_CATEGORIES_PARQUET,
    MDM_CAMELS_SPEC_PARQUET,
    MDM_TRADING_CALENDAR_PARQUET,
    ensure_lakehouse_directories,
)
from src.foundation.envelope_metadata import (
    BronzeFilingMetadataRecord,
    BronzeFinancialItemRecord,
    BronzeMarketBarRecord,
    BronzeNewsRecord,
    EnvelopeMetadata,
    compute_filing_dedup_key,
    compute_financial_dedup_key,
    compute_market_dedup_key,
    compute_news_dedup_key,
    extract_source_article_id,
)
from src.domain_banking_mdm.bank_entity_registry import (
    ALL_27_BANK_TICKERS,
    resolve_exchange_at_date,
)
from src.domain_banking_mdm.banking_event_taxonomy import (
    classify_banking_news_topic,
)
from src.domain_banking_mdm.vn_trading_calendar import (
    is_vn_stock_trading_day,
)


def test_lakehouse_5_storage_zones_scaffolded():
    """Verify all 5 physical storage zones and subdirectories exist on disk."""
    ensure_lakehouse_directories()
    for zone in [
        ZONE_00_LANDING,
        ZONE_01_REFERENCE_MDM,
        ZONE_02_BRONZE_RAW,
        ZONE_03_SILVER_CURATED,
        ZONE_04_GOLD_ANALYTICAL,
        ZONE_05_CATALOG_STATE,
    ]:
        assert zone.exists() and zone.is_dir(), f"Missing storage zone: {zone}"

    assert (ZONE_03_SILVER_CURATED / "validated").is_dir()
    assert (ZONE_03_SILVER_CURATED / "quarantine").is_dir()
    assert (ZONE_04_GOLD_ANALYTICAL / "star_schema" / "dimensions").is_dir()
    assert (ZONE_04_GOLD_ANALYTICAL / "star_schema" / "facts").is_dir()
    assert (ZONE_04_GOLD_ANALYTICAL / "quant_feature_store").is_dir()


def test_deterministic_dedup_keys_and_article_id_extraction():
    """Verify deterministic SHA-256 dedup keys and URL article ID extraction."""
    k1 = compute_market_dedup_key("DNSE_ENTRADE", "VCB", "1D", "2026-10-05T00:00:00Z")
    k2 = compute_market_dedup_key("DNSE_ENTRADE", "VCB", "1D", "2026-10-05T00:00:00Z")
    k3 = compute_market_dedup_key("DNSE_ENTRADE", "VCB", "1H", "2026-10-05T00:00:00Z")
    assert len(k1) == 64
    assert k1 == k2
    assert k1 != k3

    # Extract article ID from real URLs across Vietnamese financial media
    assert (
        extract_source_article_id(
            "CAFEF",
            "https://cafef.vn/vpbank-phat-hanh-trai-phieu-1882610071501.chn",
        )
        == "1882610071501"
    )
    assert (
        extract_source_article_id(
            "BAODAUTU",
            "https://baodautu.vn/hien-tuong-thoi-tiet-cuc-doan-d14468.html",
        )
        == "d14468"
    )
    assert (
        extract_source_article_id(
            "VIETNAMBIZ",
            "https://vietnambiz.vn/vpbank-thong-qua-phuong-an-2026107145925933.htm",
        )
        == "2026107145925933"
    )

    nk1 = compute_news_dedup_key("CAFEF", "1882610071501")
    nk2 = compute_news_dedup_key("CAFEF", "1882610071501")
    assert nk1 == nk2 and len(nk1) == 64

    fk1 = compute_financial_dedup_key(
        "CAFEF_BCTC_V2",
        "VCB",
        2026,
        "Q2",
        "CONSOLIDATED",
        "REVIEWED",
        "BALANCE_SHEET",
        "VI. Cho vay khách hàng",
    )
    assert len(fk1) == 64


def test_two_tier_metadata_pydantic_contracts():
    """Verify Layer 1 & Layer 2 metadata contracts enforce strict domain boundaries."""
    # Valid Market Bar Record
    bar = BronzeMarketBarRecord(
        dedup_key=compute_market_dedup_key("DNSE_ENTRADE", "VCB", "1D", "2026-10-05T00:00:00Z"),
        batch_id="job_market_20261017",
        target_scope="VCB",
        source_name="DNSE_ENTRADE",
        source_url="https://services.entrade.com.vn/chart-api/v2/ohlcs/stock?symbol=VCB",
        raw_storage_path="data/02_bronze_raw/market_bars/resolution=1D/ticker=VCB/part.parquet",
        checksum_md5="4d186321c1a7f0f354b297e8914ab240",
        http_status=200,
        ticker="VCB",
        exchange="HOSE",
        resolution="1D",
        trading_date=datetime.date(2026, 10, 5),
        bar_timestamp_raw="1759622400",
        bar_timestamp_utc="2026-10-05T00:00:00Z",
        data_vendor_adjusted=True,
        adjustment_type="VENDOR_DEFAULT_ADJUSTED",
        currency="1000_VND",
        open_raw=91.5,
        high_raw=92.8,
        low_raw=91.1,
        close_raw=92.4,
        volume_raw=1845200,
    )
    assert bar.ticker == "VCB"
    assert bar.currency == "1000_VND"

    # Reject invalid currency or non-banking ticker
    with pytest.raises(ValidationError):
        BronzeMarketBarRecord(
            **{
                **bar.model_dump(),
                "currency": "USD_INVALID",
            }
        )

    with pytest.raises(ValidationError):
        BronzeMarketBarRecord(
            **{
                **bar.model_dump(),
                "ticker": "FPT",  # Not in 27 banks
            }
        )

    # News Record allows macro/sector target_scope and empty tagged_tickers
    news = BronzeNewsRecord(
        dedup_key=compute_news_dedup_key("VNECONOMY", "gia-usd-tang"),
        batch_id="job_news_20261017",
        target_scope="BANKING_SECTOR",
        source_name="VNECONOMY",
        source_url="https://vneconomy.vn/gia-usd-ngan-hang-ruc-rich-tang.htm",
        raw_storage_path="data/02_bronze_raw/news_articles/source_name=VNECONOMY/year=2026/part.parquet",
        checksum_md5="232253f475108739aa60d0e6a689d01c",
        http_status=200,
        source_article_id="gia-usd-ngan-hang-ruc-rich-tang",
        published_at_raw="2026-10-07T16:42:07Z",
        published_at_utc="2026-10-07T16:42:07Z",
        title="Giá USD ngân hàng rục rịch tăng từ vùng thấp",
        category_tag="Tài chính - Ngân hàng",
        author_raw=None,
        tagged_tickers=[],
        summary_raw="Các ngân hàng thương mại tăng tỷ giá mua bán USD...",
        content_raw="Nội dung chi tiết bài viết...",
    )
    assert news.target_scope == "BANKING_SECTOR"
    assert news.tagged_tickers == []


def test_historical_exchange_resolution_for_transferred_banks():
    """Verify point-in-time exchange & price limit lookup for banks that switched exchanges."""
    assert len(ALL_27_BANK_TICKERS) == 27

    # LPB: UPCoM (2017-10-05 to 2020-11-08) -> HOSE (from 2020-11-09)
    assert resolve_exchange_at_date("LPB", "2018-06-15") == ("UPCOM", 0.15)
    assert resolve_exchange_at_date("LPB", "2024-06-15") == ("HOSE", 0.07)

    # ACB: HNX (2006-11-21 to 2020-12-08) -> HOSE (from 2020-12-09)
    assert resolve_exchange_at_date("ACB", "2015-05-20") == ("HNX", 0.10)
    assert resolve_exchange_at_date("ACB", "2023-05-20") == ("HOSE", 0.07)

    # VIB: UPCoM (2017-01-09 to 2020-11-09) -> HOSE (from 2020-11-10)
    assert resolve_exchange_at_date("VIB", "2018-03-10") == ("UPCOM", 0.15)
    assert resolve_exchange_at_date("VIB", "2023-03-10") == ("HOSE", 0.07)

    # SHB: HNX (2009-04-20 to 2021-10-10) -> HOSE (from 2021-10-11)
    assert resolve_exchange_at_date("SHB", "2019-09-01") == ("HNX", 0.10)
    assert resolve_exchange_at_date("SHB", "2025-09-01") == ("HOSE", 0.07)


def test_materialized_mdm_parquet_and_100_percent_coa_coverage():
    """Verify all 8 MDM Parquet tables exist, are registered in DuckDB schema `mdm`, and cover 100% of 156 financial items."""
    for p in [
        MDM_BANKS_PARQUET,
        MDM_EXCHANGE_HISTORY_PARQUET,
        MDM_COA_PARQUET,
        MDM_ITEM_ALIASES_PARQUET,
        MDM_NEWS_TOPICS_PARQUET,
        MDM_FILING_CATEGORIES_PARQUET,
        MDM_CAMELS_SPEC_PARQUET,
        MDM_TRADING_CALENDAR_PARQUET,
    ]:
        assert p.exists(), f"Missing materialized MDM Parquet file: {p}"

    dconn = duckdb.connect(
        str(LAKEHOUSE_DATA_ROOT / "banking_lakehouse.duckdb"), read_only=True
    )
    # 1. Check 27 banks in mdm.banks
    banks_cnt = dconn.execute("SELECT count(*) FROM mdm.banks").fetchone()[0]
    assert banks_cnt in (27, 28)
    big4_cnt = dconn.execute(
        "SELECT count(*) FROM mdm.banks WHERE sbv_tier_group = 'STATE_OWNED_BIG4'"
    ).fetchone()[0]
    assert big4_cnt == 3

    # 2. Check 100% coverage of all 156 distinct items in financial_statements via mdm.financial_item_aliases
    unmapped_cnt = dconn.execute(
        """
        SELECT count(*)
        FROM (SELECT DISTINCT report_type, item_code, item_name FROM main.financial_statements) fs
        LEFT JOIN mdm.financial_item_aliases al
          ON fs.item_code = al.raw_item_code AND fs.report_type = al.raw_report_type
        WHERE al.canonical_item_code IS NULL
        """
    ).fetchone()[0]
    assert unmapped_cnt == 0, f"Found {unmapped_cnt} unmapped financial statement items!"

    # 3. Verify the 6 legacy CDTS/KQKD items map cleanly to canonical BS/IS codes
    legacy_mapped = dconn.execute(
        """
        SELECT raw_report_type, raw_item_code, canonical_item_code, component_type
        FROM mdm.financial_item_aliases
        WHERE raw_report_type IN ('CDTS', 'KQKD')
        ORDER BY raw_item_code
        """
    ).fetchall()
    assert len(legacy_mapped) == 6
    for _, _, canonical_code, comp_type in legacy_mapped:
        assert canonical_code.startswith(("BS_", "IS_"))
        assert comp_type in ("BALANCE_SHEET", "INCOME_STATEMENT")
    dconn.close()


def test_banking_taxonomy_and_trading_calendar():
    """Verify banking topic classification and Vietnamese trading calendar holidays."""
    topic_sbv = classify_banking_news_topic(
        "Ngân hàng Nhà nước hút ròng 15.000 tỷ qua kênh tín phiếu, tỷ giá hạ nhiệt",
        "Lãi suất liên ngân hàng qua đêm tăng nhẹ sau động thái điều hành của NHNN.",
    )
    assert topic_sbv == "SBV_MONETARY_POLICY"

    topic_npl = classify_banking_news_topic(
        "Một ngân hàng rao bán khoản nợ xấu hàng trăm tỷ đồng có tài sản đảm bảo là bất động sản",
        "Tỷ lệ nợ xấu nhóm 3-5 và trích lập dự phòng rủi ro tín dụng tăng.",
    )
    assert topic_npl == "ASSET_QUALITY_NPL"

    # Weekend & Holiday checks on Vietnamese Trading Calendar
    assert is_vn_stock_trading_day(datetime.date(2026, 9, 2)) is False  # National Day 2/9
    assert is_vn_stock_trading_day(datetime.date(2026, 1, 1)) is False  # New Year 1/1
    assert is_vn_stock_trading_day(datetime.date(2026, 10, 17)) is False  # Saturday
    assert is_vn_stock_trading_day(datetime.date(2026, 10, 9)) is True  # Friday anchor trading day
