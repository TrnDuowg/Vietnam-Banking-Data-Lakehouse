import duckdb
from config.paths import (
    BRONZE_FINANCIAL_STATEMENTS_DIR,
    BRONZE_IR_FILINGS_PDF_DIR,
    BRONZE_MARKET_BARS_DIR,
    BRONZE_NEWS_ARTICLES_DIR,
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_DIMENSIONS_DIR,
    GOLD_FACTS_DIR,
    GOLD_SECTOR_BENCHMARKS_DIR,
    QUARANTINE_MARKET_PARQUET,
    QUARANTINE_NEWS_PARQUET,
    SILVER_FILINGS_EXTRACTED_DIR,
    SILVER_FINANCIALS_STD_DIR,
    SILVER_MARKET_CLEAN_DIR,
    SILVER_NEWS_CURATED_DIR,
)


def test_stage2_bronze_stamped_with_two_tier_metadata():
    """Verify Stage 2 stamps Layer 1 & Layer 2 metadata across all 4 Bronze tables and removes Silver NLP columns."""
    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=True)
    try:
        # 1. bronze.market_bars
        m_cnt = dconn.execute("SELECT count(*) FROM bronze.market_bars").fetchone()[0]
        assert m_cnt >= 370000
        m_cols = {r[0] for r in dconn.execute("DESCRIBE bronze.market_bars").fetchall()}
        for required_col in (
            "ingestion_id",
            "dedup_key",
            "batch_id",
            "target_scope",
            "source_name",
            "source_url",
            "ingested_at",
            "raw_storage_path",
            "checksum_md5",
            "http_status",
            "ticker",
            "exchange",
            "resolution",
            "trading_date",
            "bar_timestamp_raw",
            "bar_timestamp_utc",
            "data_vendor_adjusted",
            "adjustment_type",
            "currency",
            "open_raw",
            "close_raw",
            "volume_raw",
        ):
            assert required_col in m_cols, f"Missing column {required_col} in bronze.market_bars"

        # Verify currency accurately flags VND vs 1000_VND
        currencies = dict(
            dconn.execute(
                "SELECT currency, count(*) FROM bronze.market_bars GROUP BY 1"
            ).fetchall()
        )
        assert "1000_VND" in currencies and "VND" in currencies

        # 2. bronze.news_articles: 87,687 rows, NO Silver NLP columns in Bronze!
        n_cnt = dconn.execute("SELECT count(*) FROM bronze.news_articles").fetchone()[0]
        assert n_cnt >= 87687, f"Expected at least 87,687 bronze news articles, got {n_cnt}"
        n_cols = {r[0] for r in dconn.execute("DESCRIBE bronze.news_articles").fetchall()}
        assert "source_article_id" in n_cols
        assert "tagged_tickers" in n_cols
        assert "sentiment_score" not in n_cols, "Bronze news must not contain Silver NLP sentiment_score!"
        assert "salience_score" not in n_cols, "Bronze news must not contain Silver NLP salience_score!"

        # 3. bronze.ir_filings_metadata: >= 12,176 base filings
        f_cnt = dconn.execute("SELECT count(*) FROM bronze.ir_filings_metadata").fetchone()[0]
        assert f_cnt >= 12176, f"Expected at least 12,176 bronze ir_filings_metadata rows, got {f_cnt}"
        f_cols = {r[0] for r in dconn.execute("DESCRIBE bronze.ir_filings_metadata").fetchall()}
        for required_col in (
            "announcement_title",
            "ir_category_raw",
            "published_date",
            "original_filename",
            "file_size_bytes",
            "mime_type",
            "page_count",
            "sha256_checksum",
        ):
            assert required_col in f_cols

        # 4. bronze.financial_statements: >= 122,611 rows with unit_raw, report_scope, audit_type
        fs_cnt = dconn.execute("SELECT count(*) FROM bronze.financial_statements").fetchone()[0]
        assert fs_cnt >= 122611
        units = dict(
            dconn.execute(
                "SELECT unit_raw, count(*) FROM bronze.financial_statements GROUP BY 1"
            ).fetchall()
        )
        assert "VND" in units and "MILLION_VND" in units and "THOUSAND_VND" in units
    finally:
        dconn.close()


def test_stage3_silver_quarantine_gold_and_5_duckdb_schemas():
    """Verify Stage 3 materializes Silver/Quarantine/Gold Parquet files and populates all 5 DuckDB schemas."""
    assert QUARANTINE_MARKET_PARQUET.exists()
    assert QUARANTINE_NEWS_PARQUET.exists()
    assert (SILVER_FINANCIALS_STD_DIR / "silver_financial_statements_std.parquet").exists()
    assert (SILVER_FINANCIALS_STD_DIR / "silver_camels_ratios_quarterly.parquet").exists()
    assert (GOLD_DIMENSIONS_DIR / "gold_dim_bank.parquet").exists()
    assert (GOLD_DIMENSIONS_DIR / "gold_dim_coa_item.parquet").exists()
    assert (GOLD_FACTS_DIR / "gold_fact_camels_ratios.parquet").exists()
    assert (GOLD_SECTOR_BENCHMARKS_DIR / "gold_banking_group_benchmarks.parquet").exists()

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=True)
    try:
        # Check row counts across Silver, Quarantine, and Gold schemas
        assert dconn.execute("SELECT count(*) FROM silver.market_bars_clean").fetchone()[0] >= 286877
        assert dconn.execute("SELECT count(*) FROM quarantine.market_bars").fetchone()[0] >= 698
        assert dconn.execute("SELECT count(*) FROM silver.news_articles_enriched").fetchone()[0] >= 8000
        assert dconn.execute("SELECT count(*) FROM silver.news_articles_enriched WHERE url IS NULL OR LOWER(TRIM(CAST(url AS VARCHAR))) NOT LIKE 'http%'").fetchone()[0] == 0
        assert dconn.execute("SELECT count(*) FROM silver.news_ticker_mentions").fetchone()[0] >= 8000
        assert dconn.execute("SELECT count(*) FROM silver.camels_ratios_quarterly").fetchone()[0] >= 1835

        # Ensure Windows DuckDB catalog contains zero Linux Docker /opt/airflow view paths
        linux_views = [
            (s, v)
            for s, v, q in dconn.execute(
                "SELECT schema_name, view_name, sql FROM duckdb_views() WHERE internal = false"
            ).fetchall()
            if q and "/opt/airflow" in q
        ]
        assert linux_views == [], f"Cross-OS Linux paths leaked into Windows DuckDB views: {linux_views}"

        # Check Gold Star Schema & Benchmarks
        assert dconn.execute("SELECT count(*) FROM gold.dim_bank").fetchone()[0] in (27, 28)
        assert dconn.execute("SELECT count(*) FROM gold.dim_coa_item").fetchone()[0] >= 150
        assert dconn.execute("SELECT count(*) FROM gold.fact_market_bars").fetchone()[0] >= 286877
        assert dconn.execute("SELECT count(*) FROM gold.fact_bank_features").fetchone()[0] >= 286877
        assert dconn.execute("SELECT count(*) FROM gold.banking_group_benchmarks").fetchone()[0] > 50

        # Check CIR, Provision_to_Loans, NIM, ROE, ROA in silver.camels_ratios_quarterly
        camels_cols = {
            r[0] for r in dconn.execute("DESCRIBE silver.camels_ratios_quarterly").fetchall()
        }
        for col in ("roe", "roa", "nim", "ldr", "cir", "provision_to_loans", "equity_ratio"):
            assert col in camels_cols

        # Check Medallion Silver -> Gold IR filing published_date & published_date_source lineage
        valid_sources = {"SOURCE_DATE", "CDN_URL_DDMMYY", "VIETSTOCK_URL", "FILENAME_YYYYMMDD", "FALLBACK_JAN1"}
        for tbl in ("silver.filing_governance_summary", "gold.fact_ir_filings"):
            cols = {r[0] for r in dconn.execute(f"DESCRIBE {tbl}").fetchall()}
            assert "published_date" in cols, f"Missing published_date in {tbl}"
            assert "published_date_source" in cols, f"Missing published_date_source in {tbl}"
            null_cnt = dconn.execute(
                f"SELECT count(*) FROM {tbl} WHERE published_date IS NULL OR published_date_source IS NULL"
            ).fetchone()[0]
            assert null_cnt == 0, f"Unexpected NULL published_date/source in {tbl}: {null_cnt}"
            srcs = {r[0] for r in dconn.execute(f"SELECT DISTINCT published_date_source FROM {tbl}").fetchall()}
            assert srcs.issubset(valid_sources), f"Invalid published_date_source values in {tbl}: {srcs}"
        gold_ir_cols = {r[0] for r in dconn.execute("DESCRIBE gold.fact_ir_filings").fetchall()}
        assert "date_key" in gold_ir_cols
        assert dconn.execute("SELECT count(*) FROM gold.fact_ir_filings WHERE date_key IS NULL").fetchone()[0] == 0
    finally:
        dconn.close()


def test_bronze_pydantic_roundtrip_and_dedup_key_parity():
    """Verify rows from all 4 DuckDB bronze.* tables validate against Pydantic extra='forbid' models and match Python dedup_key helpers."""
    from src.foundation.envelope_metadata import (
        BronzeFilingMetadataRecord,
        BronzeFinancialItemRecord,
        BronzeMarketBarRecord,
        BronzeNewsRecord,
        compute_filing_dedup_key,
        compute_financial_dedup_key,
        compute_market_dedup_key,
        compute_news_dedup_key,
    )

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=True)
    try:
        # 1. Market Bars Round-Trip & Dedup Key Parity
        rel_m = dconn.sql("SELECT * FROM bronze.market_bars LIMIT 5")
        cols_m = rel_m.columns
        for row_vals in rel_m.fetchall():
            rec = BronzeMarketBarRecord(**dict(zip(cols_m, row_vals)))
            assert rec.dedup_key == compute_market_dedup_key(
                rec.source_name, rec.ticker, rec.resolution, rec.bar_timestamp_utc
            )

        # 2. News Articles Round-Trip & Dedup Key Parity
        rel_n = dconn.sql("SELECT * FROM bronze.news_articles LIMIT 5")
        cols_n = rel_n.columns
        for row_vals in rel_n.fetchall():
            rec = BronzeNewsRecord(**dict(zip(cols_n, row_vals)))
            assert rec.dedup_key == compute_news_dedup_key(rec.source_name, rec.source_article_id)

        # 3. IR Filings Metadata Round-Trip & Dedup Key Parity
        rel_f = dconn.sql("SELECT * FROM bronze.ir_filings_metadata LIMIT 5")
        cols_f = rel_f.columns
        for row_vals in rel_f.fetchall():
            rec = BronzeFilingMetadataRecord(**dict(zip(cols_f, row_vals)))
            assert rec.dedup_key == compute_filing_dedup_key(rec.sha256_checksum)

        # 4. Financial Statements Round-Trip & Dedup Key Parity
        rel_fs = dconn.sql("SELECT * FROM bronze.financial_statements LIMIT 5")
        cols_fs = rel_fs.columns
        for row_vals in rel_fs.fetchall():
            rec = BronzeFinancialItemRecord(**dict(zip(cols_fs, row_vals)))
            assert rec.dedup_key == compute_financial_dedup_key(
                rec.source_name,
                rec.ticker,
                rec.fiscal_year,
                rec.fiscal_period,
                rec.report_scope,
                rec.audit_type,
                rec.component_type,
                rec.raw_item_label,
            )
    finally:
        dconn.close()

