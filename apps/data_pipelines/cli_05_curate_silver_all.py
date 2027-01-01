"""CLI Stage 3A: Materialize Validated Silver & Quarantine Parquet Tables and Register DuckDB Schemas.

Populates:
- `data/03_silver_curated/validated/...` (ZSTD Parquet)
- `data/03_silver_curated/quarantine/...` (ZSTD Parquet)
- `SCHEMA silver` and `SCHEMA quarantine` in `banking_lakehouse.duckdb`
"""

import random
import sys
import time
from pathlib import Path
from typing import Dict

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    SQLITE_OPERATIONAL_PATH,
    QUARANTINE_FILINGS_PARQUET,
    QUARANTINE_FINANCIALS_PARQUET,
    QUARANTINE_MACRO_PARQUET,
    QUARANTINE_MARKET_PARQUET,
    QUARANTINE_NEWS_PARQUET,
    SILVER_FILINGS_EXTRACTED_DIR,
    SILVER_FILINGS_OCR_PAGES_DIR,
    SILVER_FINANCIALS_STD_DIR,
    SILVER_MACRO_PARQUET,
    SILVER_MARKET_CLEAN_DIR,
    SILVER_NEWS_CURATED_DIR,
    ensure_lakehouse_directories,
)
from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
    extract_filings_camels_metrics,
)
from src.layer2_silver_curation.financials_camels_curator import (
    extract_quarterly_financial_ratios,
)
from src.layer2_silver_curation.news_nlp.news_rules import (
    sql_resolved_news_url,
    sql_sanitized_image_url,
)
from apps.data_pipelines.cli_02_ingest_bronze_core import resolve_ir_published_date_with_source


def _safe_drop(dconn: duckdb.DuckDBPyConnection, schema_name: str, obj_name: str) -> None:
    """Safely drop an object in DuckDB whether it is a BASE TABLE or a VIEW."""
    for stmt in (
        f"DROP VIEW IF EXISTS {schema_name}.{obj_name};",
        f"DROP TABLE IF EXISTS {schema_name}.{obj_name};",
    ):
        try:
            dconn.execute(stmt)
        except Exception:
            pass


def _export_and_register(
    dconn: duckdb.DuckDBPyConnection,
    full_table_name: str,
    select_sql: str,
    parquet_path: Path,
    is_read_only: bool = False,
) -> int:
    """Materialize query to a ZSTD Parquet file and register it as a DuckDB table."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    esc = str(parquet_path).replace("\\", "/")
    dconn.execute(
        f"COPY ({select_sql}) TO '{esc}' (FORMAT PARQUET, COMPRESSION ZSTD);"
    )
    if not is_read_only:
        if "." in full_table_name:
            sch, obj = full_table_name.split(".", 1)
            _safe_drop(dconn, sch, obj)
        dconn.execute(
            f"CREATE OR REPLACE VIEW {full_table_name} AS SELECT * FROM read_parquet('{esc}');"
        )
        cnt = dconn.execute(f"SELECT count(*) FROM {full_table_name}").fetchone()[0]
    else:
        cnt = dconn.execute(f"SELECT count(*) FROM read_parquet('{esc}')").fetchone()[0]
    print(f"  [SILVER/QUARANTINE] Materialized {full_table_name}: {cnt:,} rows -> {parquet_path.name}")
    return cnt


def run_stage3a_silver_and_quarantine() -> Dict[str, int]:
    """Execute Stage 3A: Materialize all Silver & Quarantine tables as ZSTD Parquet and register in DuckDB."""
    ensure_lakehouse_directories()
    # Recompute rolling TTM financial ratios into SQLite before DuckDB attaches it
    try:
        import sqlite3
        df_ratios_fresh = extract_quarterly_financial_ratios(str(SQLITE_OPERATIONAL_PATH))
        if not df_ratios_fresh.empty:
            df_sql = df_ratios_fresh.drop(columns=["publish_time"], errors="ignore")
            with sqlite3.connect(str(SQLITE_OPERATIONAL_PATH), timeout=60.0) as conn_sql:
                df_sql.to_sql("silver_financial_ratios_quarterly", conn_sql, if_exists="replace", index=False)
                conn_sql.execute("CREATE INDEX IF NOT EXISTS idx_qr_sym_pub ON silver_financial_ratios_quarterly(symbol, publish_date)")
                conn_sql.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_slv_ratios_sym_yr_qtr ON silver_financial_ratios_quarterly(symbol, year, quarter)")
                conn_sql.commit()
    except Exception as exc:
        print(f"  [SILVER WARNING] Could not refresh silver_financial_ratios_quarterly: {exc}")

    is_read_only = False
    dconn = None
    for attempt in range(1, 6):
        try:
            dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
            break
        except Exception as exc:
            if attempt == 5:
                raise RuntimeError(
                    f"DuckDB database locked after 5 attempts ({exc}). Failing to prevent silent desync."
                ) from exc
            backoff = 1.0 * (2 ** (attempt - 1)) + random.uniform(0.1, 0.5)
            print(f"  [LOCK RESILIENCE] DuckDB file locked (attempt {attempt}/5). Retrying in {backoff:.1f}s...")
            time.sleep(backoff)

    dconn.execute("SET max_memory = '1GB';")
    dconn.execute("SET threads = 2;")
    dconn.execute("SET preserve_insertion_order = false;")

    def _export(tbl: str, sql: str, path: Path) -> int:
        return _export_and_register(dconn, tbl, sql, path, is_read_only=is_read_only)

    counts: Dict[str, int] = {}

    try:
        if not is_read_only:
            dconn.execute("CREATE SCHEMA IF NOT EXISTS silver;")
            dconn.execute("CREATE SCHEMA IF NOT EXISTS quarantine;")

        esc_sqlite = str(SQLITE_OPERATIONAL_PATH).replace("\\", "/")
        dconn.execute("INSTALL sqlite; LOAD sqlite;")
        dconn.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE, READ_ONLY);")

        # ======================================================================
        # 1. QUARANTINE LAYER (03_silver_curated/quarantine/ & SCHEMA quarantine)
        # ======================================================================
        counts["quarantine.market_bars"] = _export(
            "quarantine.market_bars",
            """
            WITH legacy_quarantine AS (
                SELECT
                    symbol,
                    timeframe,
                    timestamp,
                    ANY_VALUE(raw_payload) AS raw_payload,
                    ANY_VALUE(failure_gate) AS failure_gate,
                    ANY_VALUE(failure_reason) AS failure_reason,
                    ANY_VALUE(quarantined_at) AS quarantined_at
                FROM sqlite_db.silver_quarantine_market
                WHERE symbol IS NOT NULL
                GROUP BY 1, 2, 3
            )
            SELECT
                ROW_NUMBER() OVER (ORDER BY b.ticker, b.resolution, b.bar_timestamp_raw) AS id,
                COALESCE(
                    q.raw_payload,
                    json_object(
                        'symbol', b.ticker,
                        'timeframe', b.resolution,
                        'timestamp', b.bar_timestamp_raw,
                        'open', b.open_raw,
                        'high', b.high_raw,
                        'low', b.low_raw,
                        'close', b.close_raw,
                        'volume', b.volume_raw
                    )::VARCHAR
                ) AS raw_payload,
                b.ticker AS symbol,
                b.resolution AS timeframe,
                b.bar_timestamp_raw AS timestamp,
                COALESCE(q.failure_gate, 'GATE_INTRADAY_OR_PRELISTING_FILTER') AS failure_gate,
                COALESCE(q.failure_reason, 'Excluded from Silver Clean (pre-listing / zero-volume / intraday boundary)') AS failure_reason,
                COALESCE(q.quarantined_at, b.ingested_at) AS quarantined_at
            FROM bronze.market_bars b
            LEFT JOIN sqlite_db.silver_market_bars_clean s
              ON b.ticker = s.symbol AND b.resolution = s.timeframe AND b.bar_timestamp_raw = s.timestamp
            LEFT JOIN legacy_quarantine q
              ON b.ticker = q.symbol AND b.resolution = q.timeframe AND b.bar_timestamp_raw = q.timestamp
            WHERE s.symbol IS NULL
              AND (
                q.symbol IS NOT NULL
                OR b.open_raw <= 0 OR b.high_raw <= 0 OR b.low_raw <= 0 OR b.close_raw <= 0
                OR b.high_raw < b.low_raw OR b.high_raw < b.open_raw OR b.high_raw < b.close_raw
                OR b.low_raw > b.open_raw OR b.low_raw > b.close_raw
                OR b.volume_raw <= 0
              )
            """,
            QUARANTINE_MARKET_PARQUET,
        )

        resolved_n_url = sql_resolved_news_url("n.")
        sanitized_n_img = sql_sanitized_image_url("n.image_url")
        sanitized_q_img = sql_sanitized_image_url("image_url")
        sanitized_v2_img = f"COALESCE({sql_sanitized_image_url('v2.image_url')}, ne.image_url)"

        counts["quarantine.news_articles"] = _export(
            "quarantine.news_articles",
            f"""
            WITH base_q AS (
                SELECT
                    CAST(article_id AS VARCHAR) AS article_id,
                    CAST(symbol AS VARCHAR) AS symbol,
                    CAST(published_at AS VARCHAR) AS published_at,
                    CAST(title AS VARCHAR) AS title,
                    CAST(summary AS VARCHAR) AS summary,
                    CAST(source AS VARCHAR) AS source,
                    CAST(url AS VARCHAR) AS url,
                    CAST({sanitized_q_img} AS VARCHAR) AS image_url,
                    CAST(quarantine_reason AS VARCHAR) AS quarantine_reason,
                    CAST(salience_score AS DOUBLE) AS salience_score,
                    CAST(quarantined_at AS VARCHAR) AS quarantined_at
                FROM sqlite_db.silver_quarantine_news
                WHERE article_id IS NOT NULL
                UNION ALL
                SELECT
                    CAST(n._id AS VARCHAR) AS article_id,
                    COALESCE(NULLIF(TRIM(CAST(n.primary_ticker AS VARCHAR)), ''), 'SECTOR') AS symbol,
                    CAST(n.published_at AS VARCHAR) AS published_at,
                    CAST(n.title AS VARCHAR) AS title,
                    CAST(n.summary AS VARCHAR) AS summary,
                    CAST(COALESCE(NULLIF(TRIM(CAST(n.source_domain AS VARCHAR)), ''), NULLIF(TRIM(CAST(n.source AS VARCHAR)), '')) AS VARCHAR) AS source,
                    CAST({resolved_n_url} AS VARCHAR) AS url,
                    CAST({sanitized_n_img} AS VARCHAR) AS image_url,
                    'MISSING_SOURCE_URL' AS quarantine_reason,
                    COALESCE(TRY_CAST(n.salience_score AS DOUBLE), 0.0) AS salience_score,
                    CAST(CURRENT_TIMESTAMP AS VARCHAR) AS quarantined_at
                FROM sqlite_db.news n
                WHERE n._id IS NOT NULL
                  AND (
                    ({resolved_n_url}) IS NULL
                    OR NOT (
                        LOWER(TRIM(CAST(({resolved_n_url}) AS VARCHAR))) LIKE 'http://%'
                        OR LOWER(TRIM(CAST(({resolved_n_url}) AS VARCHAR))) LIKE 'https://%'
                    )
                  )
            )
            SELECT * FROM base_q
            QUALIFY ROW_NUMBER() OVER (PARTITION BY article_id ORDER BY TRY_CAST(quarantined_at AS TIMESTAMP) DESC NULLS LAST) = 1
            """,
            QUARANTINE_NEWS_PARQUET,
        )
        counts["quarantine.ir_filings"] = _export(
            "quarantine.ir_filings",
            "SELECT * FROM sqlite_db.silver_quarantine_filings",
            QUARANTINE_FILINGS_PARQUET,
        )
        counts["quarantine.financial_items"] = _export(
            "quarantine.financial_items",
            """
            SELECT
                fs.id,
                fs.symbol AS ticker,
                fs.year AS fiscal_year,
                CASE
                    WHEN fs.period_type IN ('QUARTER', 'QUARTERLY') THEN 'Q' || CAST(fs.quarter AS VARCHAR)
                    ELSE 'FY'
                END AS fiscal_period,
                fs.item_code AS raw_item_code,
                'LEGACY_ALIAS_SUPERSEDED_BY_CANONICAL_PRIMARY (' || al.canonical_item_code || ')' AS failure_reason,
                fs.ingested_at AS quarantined_at
            FROM sqlite_db.financial_statements fs
            JOIN mdm.financial_item_aliases al
              ON fs.report_type = al.raw_report_type AND fs.item_code = al.raw_item_code
            WHERE al.canonical_item_code <> fs.item_code
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY
                    fs.symbol,
                    CASE WHEN fs.period_type IN ('QUARTER', 'QUARTERLY') THEN 'QUARTER' ELSE 'YEAR' END,
                    fs.year,
                    fs.quarter,
                    al.canonical_item_code
                ORDER BY al.is_legacy_remapped ASC, fs.ingested_at DESC, ABS(COALESCE(fs.item_value, 0)) DESC
            ) > 1
            """,
            QUARANTINE_FINANCIALS_PARQUET,
        )

        # ======================================================================
        # 2. SILVER VALIDATED LAYER (03_silver_curated/validated/ & SCHEMA silver)
        # ======================================================================

        # 2.1. silver.market_bars_clean (Enriched with historical exchange & price limits + new valid Bronze bars)
        counts["silver.market_bars_clean"] = _export(
            "silver.market_bars_clean",
            """
            WITH combined_clean AS (
                SELECT
                    m.symbol,
                    m.timeframe,
                    m.timestamp,
                    m.open,
                    m.high,
                    m.low,
                    m.close,
                    m.volume,
                    m.value,
                    m.is_anomaly,
                    m.data_tier,
                    m._id,
                    m._source,
                    m._source_url,
                    m._pipeline_version,
                    m._payload_hash,
                    m._ingested_at
                FROM sqlite_db.silver_market_bars_clean m
                UNION ALL
                SELECT
                    b.ticker AS symbol,
                    b.resolution AS timeframe,
                    b.bar_timestamp_raw AS timestamp,
                    b.open_raw AS open,
                    b.high_raw AS high,
                    b.low_raw AS low,
                    b.close_raw AS close,
                    b.volume_raw AS volume,
                    b.value_raw AS value,
                    FALSE AS is_anomaly,
                    b.data_tier,
                    b.ingestion_id AS _id,
                    b.source_name AS _source,
                    b.source_url AS _source_url,
                    'v8.0-dq5' AS _pipeline_version,
                    b.dedup_key AS _payload_hash,
                    b.ingested_at AS _ingested_at
                FROM bronze.market_bars b
                LEFT JOIN sqlite_db.silver_market_bars_clean s ON b.ingestion_id = s._id
                LEFT JOIN quarantine.market_bars q
                  ON b.ticker = q.symbol AND b.resolution = q.timeframe AND b.bar_timestamp_raw = q.timestamp
                WHERE s._id IS NULL
                  AND q.symbol IS NULL
                  AND b.open_raw > 0 AND b.high_raw >= b.low_raw
                  AND b.high_raw >= b.open_raw AND b.high_raw >= b.close_raw
                  AND b.low_raw <= b.open_raw AND b.low_raw <= b.close_raw
                  AND b.volume_raw > 0
            )
            SELECT
                m.symbol AS ticker,
                m.symbol,
                COALESCE(eh.exchange, b.current_exchange, 'HOSE') AS exchange,
                CASE WHEN m.timeframe = '1' THEN '1m' ELSE m.timeframe END AS resolution,
                CASE WHEN m.timeframe = '1' THEN '1m' ELSE m.timeframe END AS timeframe,
                m.timestamp,
                CAST(substr(m.timestamp, 1, 10) AS DATE) AS trading_date,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.open / 1000.0 ELSE m.open END, 4) AS open,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.high / 1000.0 ELSE m.high END, 4) AS high,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.low / 1000.0 ELSE m.low END, 4) AS low,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.close / 1000.0 ELSE m.close END, 4) AS close,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.open ELSE m.open * 1000.0 END, 2) AS open_vnd,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.high ELSE m.high * 1000.0 END, 2) AS high_vnd,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.low ELSE m.low * 1000.0 END, 2) AS low_vnd,
                ROUND(CASE WHEN m.close >= 500.0 THEN m.close ELSE m.close * 1000.0 END, 2) AS close_vnd,
                m.volume,
                m.value,
                COALESCE(eh.daily_price_limit_pct, 0.07) AS daily_price_limit_pct,
                m.is_anomaly,
                m.data_tier,
                m._id,
                m._source,
                m._source_url,
                m._pipeline_version,
                m._payload_hash,
                m._ingested_at
            FROM combined_clean m
            LEFT JOIN mdm.banks b ON m.symbol = b.ticker
            LEFT JOIN mdm.bank_exchange_history eh
              ON m.symbol = eh.ticker
             AND substr(m.timestamp, 1, 10) >= eh.effective_from
             AND substr(m.timestamp, 1, 10) <= eh.effective_to
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY m.symbol, m.timeframe,
                CASE WHEN m.timeframe IN ('1D', '1W') THEN substr(m.timestamp, 1, 10) ELSE m.timestamp END
                ORDER BY m._ingested_at DESC
            ) = 1
            """,
            SILVER_MARKET_CLEAN_DIR / "silver_market_bars_clean.parquet",
        )

        # 2.2. silver.news_articles_enriched (With Banking Topic Classification & Quarantine Anti-Join)
        counts["silver.news_articles_enriched"] = _export(
            "silver.news_articles_enriched",
            f"""
            SELECT
                n._id AS article_id,
                n.title,
                n.published_at,
                COALESCE(
                    TRY_CAST(substr(n.published_at, 1, 10) AS DATE),
                    TRY_CAST(substr(n.published_at, 1, 8) || '28' AS DATE)
                ) AS published_date,
                n.summary,
                n.content,
                {resolved_n_url} AS url,
                n.source,
                n.source_domain,
                {sanitized_n_img} AS image_url,
                n.stream_type,
                n.tickers AS inferred_tickers,
                n.primary_ticker,
                CASE
                    WHEN lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%nợ xấu%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%npl%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%trích lập dự phòng%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%tài sản đảm bảo%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%thu giữ nợ%'
                    THEN 'ASSET_QUALITY_NPL'
                    WHEN lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%ngân hàng nhà nước%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%nhnn%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%tín phiếu%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%tỷ giá trung tâm%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%room tín dụng%'
                    THEN 'SBV_MONETARY_POLICY'
                    WHEN lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%đhđcđ%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%đại hội đồng cổ đông%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%hđqt%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%chủ tịch%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%tổng giám đốc%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%bổ nhiệm%'
                    THEN 'GOVERNANCE_EXECUTIVE_LEGAL'
                    WHEN lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%lợi nhuận%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%cổ tức%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%tăng vốn%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%báo cáo tài chính%'
                    THEN 'EARNINGS_CAPITAL_DIVIDEND'
                    WHEN lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%ngân hàng số%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%chuyển đổi số%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%bancassurance%'
                      OR lower(n.title || ' ' || COALESCE(n.summary, '')) LIKE '%bảo hiểm%'
                    THEN 'DIGITAL_RETAIL_ECOSYSTEM'
                    ELSE 'CREDIT_DEPOSIT_RATES'
                END AS banking_topic_code,
                n.salience_score,
                n.is_quant_relevant,
                n.simhash_64,
                n.sentiment_score,
                n.sentiment_label,
                n.sentiment_confidence,
                n._ingested_at
            FROM sqlite_db.news n
            WHERE ({resolved_n_url}) IS NOT NULL
              AND (
                LOWER(TRIM(CAST(({resolved_n_url}) AS VARCHAR))) LIKE 'http://%'
                OR LOWER(TRIM(CAST(({resolved_n_url}) AS VARCHAR))) LIKE 'https://%'
              )
              AND NOT EXISTS (
                SELECT 1 FROM quarantine.news_articles q
                WHERE COALESCE(TRY_CAST(q.article_id AS VARCHAR), '') = CAST(n._id AS VARCHAR)
            )
            """,
            SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet",
        )

        # 2.3. silver.news_ticker_mentions (1-to-N Article-Ticker & Macro Signal Bridge, excluding Quarantined)
        counts["silver.news_ticker_mentions"] = _export(
            "silver.news_ticker_mentions",
            f"""
            WITH combined_mentions AS (
                SELECT
                    v2.article_id,
                    v2.ticker,
                    v2.published_at,
                    COALESCE(
                        TRY_CAST(substr(v2.published_at, 1, 10) AS DATE),
                        TRY_CAST(substr(v2.published_at, 1, 8) || '28' AS DATE)
                    ) AS published_date,
                    v2.title,
                    v2.summary,
                    COALESCE(NULLIF(TRIM(CAST(v2.source AS VARCHAR)), ''), NULLIF(TRIM(CAST(ne.source_domain AS VARCHAR)), ''), NULLIF(TRIM(CAST(ne.source AS VARCHAR)), '')) AS source,
                    COALESCE(ne.url, NULLIF(TRIM(v2.url), '')) AS url,
                    {sanitized_v2_img} AS image_url,
                    v2.signal_tier,
                    v2.signal_weight,
                    v2.text_source,
                    v2.sentiment_score,
                    v2.sentiment_label,
                    v2.sentiment_confidence,
                    v2.activated_keywords,
                    v2.expectation_flag,
                    COALESCE(ne.banking_topic_code, 'CREDIT_DEPOSIT_RATES') AS banking_topic_code,
                    v2._processed_at
                FROM sqlite_db.silver_news_sentiment_v2 v2
                INNER JOIN silver.news_articles_enriched ne
                  ON v2.article_id = ne.article_id
                UNION ALL
                SELECT
                    ne.article_id,
                    b.ticker AS ticker,
                    ne.published_at,
                    ne.published_date,
                    ne.title,
                    ne.summary,
                    COALESCE(ne.source_domain, ne.source) AS source,
                    ne.url,
                    ne.image_url,
                    CASE
                        WHEN UPPER(TRIM(b.ticker)) = UPPER(TRIM(COALESCE(ne.primary_ticker, ''))) THEN 'TIER_1_PRIMARY'
                        ELSE 'TIER_2_MENTION'
                    END AS signal_tier,
                    CAST(COALESCE(ne.salience_score, 0.8) AS DOUBLE) AS signal_weight,
                    'SILVER_ENRICHED_FALLBACK' AS text_source,
                    CAST(COALESCE(ne.sentiment_score, 0.0) AS DOUBLE) AS sentiment_score,
                    COALESCE(ne.sentiment_label, 'NEUTRAL') AS sentiment_label,
                    CAST(COALESCE(ne.sentiment_confidence, 0.7) AS DOUBLE) AS sentiment_confidence,
                    '' AS activated_keywords,
                    '' AS expectation_flag,
                    COALESCE(ne.banking_topic_code, 'CREDIT_DEPOSIT_RATES') AS banking_topic_code,
                    CAST(ne._ingested_at AS VARCHAR) AS _processed_at
                FROM silver.news_articles_enriched ne
                CROSS JOIN UNNEST(
                    string_split(
                        COALESCE(NULLIF(TRIM(ne.inferred_tickers), ''), NULLIF(TRIM(ne.primary_ticker), '')),
                        ','
                    )
                ) AS tok(raw_tok)
                INNER JOIN mdm.banks b
                  ON UPPER(TRIM(tok.raw_tok)) = b.ticker
                WHERE NOT EXISTS (
                    SELECT 1 FROM sqlite_db.silver_news_sentiment_v2 v2
                    WHERE v2.article_id = ne.article_id
                )
            )
            SELECT * FROM combined_mentions
            QUALIFY ROW_NUMBER() OVER (PARTITION BY article_id, ticker ORDER BY signal_weight DESC) = 1
            """,
            SILVER_NEWS_CURATED_DIR / "silver_news_ticker_mentions.parquet",
        )

        # 2.4. silver.filing_ocr_pages & silver.filing_governance_summary
        counts["silver.filing_ocr_pages"] = _export(
            "silver.filing_ocr_pages",
            "SELECT * FROM sqlite_db.silver_filing_extracted_content",
            SILVER_FILINGS_OCR_PAGES_DIR / "silver_filing_ocr_pages.parquet",
        )
        import pandas as pd

        ir_meta_df = dconn.execute(
            """
            SELECT
                file_id,
                filing_date,
                filing_year,
                source_url,
                COALESCE(NULLIF(regexp_extract(source_url, '([^/]+)$', 1), ''), file_name) AS original_filename
            FROM sqlite_db.filings_metadata
            """
        ).df()
        resolved_dates = []
        resolved_sources = []
        for row in ir_meta_df.itertuples(index=False):
            raw_d = row.filing_date
            if raw_d is None or not str(raw_d).strip():
                raw_d = f"{int(row.filing_year)}-01-01" if pd.notna(row.filing_year) else None
            d_val, d_src = resolve_ir_published_date_with_source(
                raw_d, str(row.source_url or ""), str(row.original_filename or "")
            )
            resolved_dates.append(d_val)
            resolved_sources.append(d_src)
        ir_lineage_df = pd.DataFrame(
            {
                "file_id": ir_meta_df["file_id"].astype(str),
                "published_date": resolved_dates,
                "published_date_source": resolved_sources,
            }
        )
        dconn.register("_tmp_ir_date_lineage", ir_lineage_df)
        try:
            counts["silver.filing_governance_summary"] = _export(
                "silver.filing_governance_summary",
                """
                SELECT
                    s.*,
                    CAST(l.published_date AS DATE) AS published_date,
                    l.published_date_source
                FROM sqlite_db.silver_filing_summary s
                LEFT JOIN _tmp_ir_date_lineage l
                  ON s.file_id = l.file_id
                """,
                SILVER_FILINGS_EXTRACTED_DIR / "silver_filing_governance_summary.parquet",
            )
        finally:
            dconn.unregister("_tmp_ir_date_lineage")

        # 2.5. silver.financial_statements_std (Mapped to SBV COA & Normalized to Billion VND)
        counts["silver.financial_statements_std"] = _export(
            "silver.financial_statements_std",
            """
            WITH period_scale AS (
                SELECT
                    symbol,
                    period_type,
                    year,
                    quarter,
                    MAX(CASE WHEN item_code IN ('BS_21c590d125', 'ASSETS_TOTAL') THEN item_value ELSE NULL END) AS total_assets_raw
                FROM sqlite_db.financial_statements
                GROUP BY 1, 2, 3, 4
            )
            SELECT
                fs.id,
                fs.symbol AS ticker,
                fs.symbol,
                al.component_type,
                CASE
                    WHEN fs.period_type IN ('QUARTER', 'QUARTERLY') THEN 'QUARTER'
                    ELSE 'YEAR'
                END AS period_type,
                fs.year AS fiscal_year,
                fs.year,
                fs.quarter AS fiscal_quarter,
                fs.quarter,
                CASE
                    WHEN fs.period_type IN ('QUARTER', 'QUARTERLY') THEN 'Q' || CAST(fs.quarter AS VARCHAR)
                    ELSE 'FY'
                END AS fiscal_period,
                al.canonical_item_code AS item_code,
                coa.standard_name_vi AS item_name,
                coa.hierarchy_level,
                coa.banking_metric_role,
                coa.display_order,
                fs.item_value AS raw_item_value,
                CASE
                    WHEN ps.total_assets_raw IS NOT NULL AND ps.total_assets_raw < 1e9 THEN 'MILLION_VND'
                    WHEN ps.total_assets_raw IS NOT NULL AND ps.total_assets_raw < 1e12 THEN 'THOUSAND_VND'
                    ELSE 'VND'
                END AS detected_unit_raw,
                ROUND(
                    CASE
                        WHEN ps.total_assets_raw IS NOT NULL AND ps.total_assets_raw < 1e9 THEN fs.item_value / 1e3
                        WHEN ps.total_assets_raw IS NOT NULL AND ps.total_assets_raw < 1e12 THEN fs.item_value / 1e6
                        ELSE fs.item_value / 1e9
                    END,
                    4
                ) AS item_value_billion_vnd,
                fs.item_value,
                CAST(q.publish_date AS DATE) AS effective_publish_date,
                (
                    ROW_NUMBER() OVER (
                        PARTITION BY
                            fs.symbol,
                            CASE WHEN fs.period_type IN ('QUARTER', 'QUARTERLY') THEN 'QUARTER' ELSE 'YEAR' END,
                            fs.year,
                            fs.quarter,
                            al.canonical_item_code
                        ORDER BY al.is_legacy_remapped ASC, fs.ingested_at DESC
                    ) = 1
                ) AS is_canonical_primary,
                fs.source,
                fs.ingested_at
            FROM sqlite_db.financial_statements fs
            JOIN mdm.financial_item_aliases al
              ON fs.report_type = al.raw_report_type AND fs.item_code = al.raw_item_code
            JOIN mdm.sbv_chart_of_accounts coa
              ON al.canonical_item_code = coa.canonical_item_code
            LEFT JOIN period_scale ps
              ON fs.symbol = ps.symbol
             AND fs.period_type = ps.period_type
             AND fs.year = ps.year
             AND fs.quarter = ps.quarter
            LEFT JOIN sqlite_db.silver_financial_ratios_quarterly q
              ON fs.symbol = q.symbol
             AND fs.year = q.year
             AND fs.quarter = q.quarter
             AND fs.period_type IN ('QUARTER', 'QUARTERLY')
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY
                    fs.symbol,
                    CASE WHEN fs.period_type IN ('QUARTER', 'QUARTERLY') THEN 'QUARTER' ELSE 'YEAR' END,
                    fs.year,
                    fs.quarter,
                    al.canonical_item_code
                ORDER BY al.is_legacy_remapped ASC, fs.ingested_at DESC, ABS(COALESCE(fs.item_value, 0)) DESC
            ) = 1
            """,
            SILVER_FINANCIALS_STD_DIR / "silver_financial_statements_std.parquet",
        )

        # 2.6. silver.camels_ratios_quarterly (Enriched with CIR, Provision/Loans, CASA, NPL, LLR, CAR, and Valuation Ratios)
        try:
            extract_filings_camels_metrics()
        except Exception as exc:
            print(f"  [SILVER WARNING] OCR CAMELS metrics extraction skipped: {exc}")

        fin_std_parquet = (SILVER_FINANCIALS_STD_DIR / "silver_financial_statements_std.parquet").as_posix()
        market_clean_parquet = (SILVER_MARKET_CLEAN_DIR / "silver_market_bars_clean.parquet").as_posix()
        ir_metrics_parquet = (SILVER_FILINGS_EXTRACTED_DIR / "silver_filings_extracted_metrics.parquet").as_posix()

        counts["silver.camels_ratios_quarterly"] = _export(
            "silver.camels_ratios_quarterly",
            f"""
            WITH is_metrics AS (
                SELECT
                    symbol,
                    year,
                    quarter,
                    MAX(CASE WHEN item_code = 'IS_59778aa7a7' THEN ABS(raw_item_value) ELSE NULL END) AS opex_raw,
                    MAX(CASE WHEN item_code = 'IS_cbfb7fa884' THEN raw_item_value ELSE NULL END) AS ppop_raw,
                    MAX(CASE WHEN item_code = 'IS_4bf8af29ed' THEN ABS(raw_item_value) ELSE NULL END) AS provision_expense_raw
                FROM read_parquet('{fin_std_parquet}')
                WHERE period_type = 'QUARTER'
                GROUP BY 1, 2, 3
            ),
            charter_cap AS (
                SELECT
                    symbol,
                    year,
                    quarter,
                    COALESCE(
                        MAX(CASE WHEN item_code = 'BS_7952e6e5cc' THEN raw_item_value END),
                        MAX(CASE WHEN item_code = 'BS_49d5ce3853' THEN raw_item_value END)
                    ) AS charter_cap_direct
                FROM read_parquet('{fin_std_parquet}')
                WHERE period_type = 'QUARTER'
                GROUP BY 1, 2, 3
            ),
            quarter_dates AS (
                SELECT
                    symbol,
                    year,
                    quarter,
                    CASE
                        WHEN quarter = 1 THEN MAKE_DATE(year, 3, 31)
                        WHEN quarter = 2 THEN MAKE_DATE(year, 6, 30)
                        WHEN quarter = 3 THEN MAKE_DATE(year, 9, 30)
                        WHEN quarter = 4 THEN MAKE_DATE(year, 12, 31)
                    END AS quarter_end_date
                FROM sqlite_db.silver_financial_ratios_quarterly
            ),
            matched_bars AS (
                SELECT
                    qd.symbol,
                    qd.year,
                    qd.quarter,
                    b.close_vnd,
                    ROW_NUMBER() OVER (
                        PARTITION BY qd.symbol, qd.year, qd.quarter
                        ORDER BY b.trading_date DESC
                    ) AS rn
                FROM quarter_dates qd
                JOIN read_parquet('{market_clean_parquet}') b
                  ON qd.symbol = b.ticker
                 AND b.resolution = '1D'
                 AND b.trading_date BETWEEN qd.quarter_end_date - INTERVAL 10 DAY AND qd.quarter_end_date
            ),
            ocr_metrics AS (
                SELECT
                    symbol,
                    fiscal_year,
                    npl_pct,
                    casa_pct,
                    car_pct
                FROM read_parquet('{ir_metrics_parquet}')
            ),
            base_calc AS (
                SELECT
                    q.symbol AS ticker,
                    q.symbol,
                    b.sbv_tier_group,
                    b.sbv_tier_label_vi,
                    q.year,
                    q.quarter,
                    'Q' || CAST(q.quarter AS VARCHAR) AS fiscal_period,
                    q.equity,
                    q.total_assets,
                    q.customer_deposits,
                    q.customer_loans,
                    q.loan_loss_reserve,
                    q.net_profit,
                    q.profit_before_tax,
                    q.net_interest_income,
                    q.roe,
                    q.roa,
                    q.nim,
                    q.ldr,
                    q.equity_ratio,
                    ROUND(
                        CASE
                            WHEN im.opex_raw IS NOT NULL AND im.ppop_raw IS NOT NULL AND (im.opex_raw + im.ppop_raw) > 0
                            THEN (im.opex_raw / (im.opex_raw + im.ppop_raw)) * 100.0
                            ELSE NULL
                        END,
                        2
                    ) AS cir,
                    ROUND(
                        CASE
                            WHEN q.customer_loans IS NOT NULL AND q.customer_loans > 0 AND q.loan_loss_reserve IS NOT NULL
                            THEN (ABS(q.loan_loss_reserve) / q.customer_loans) * 100.0
                            ELSE NULL
                        END,
                        2
                    ) AS provision_to_loans,
                    LAST_VALUE(cc.charter_cap_direct IGNORE NULLS) OVER (
                        PARTITION BY q.symbol ORDER BY q.year, q.quarter
                        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                    ) AS charter_cap_filled,
                    SUM(q.net_profit) OVER (
                        PARTITION BY q.symbol ORDER BY q.year, q.quarter
                        ROWS BETWEEN 3 PRECEDING AND CURRENT ROW
                    ) AS net_profit_ttm,
                    SUM(q.net_interest_income) OVER (
                        PARTITION BY q.symbol ORDER BY q.year, q.quarter
                        ROWS BETWEEN 3 PRECEDING AND CURRENT ROW
                    ) AS net_interest_income_ttm,
                    COUNT(q.net_profit) OVER (
                        PARTITION BY q.symbol ORDER BY q.year, q.quarter
                        ROWS BETWEEN 3 PRECEDING AND CURRENT ROW
                    ) AS q_count,
                    mb.close_vnd AS quarter_end_close,
                    fr.pe AS fr_pe,
                    fr.pb AS fr_pb,
                    fr.eps AS fr_eps,
                    fr.bvps AS fr_bvps,
                    COALESCE(fr.casa, om.casa_pct) AS casa_val,
                    COALESCE(fr.npl, om.npl_pct) AS npl_val,
                    fr.llr AS fr_llr,
                    COALESCE(fr.car, om.car_pct) AS car_val,
                    q.publish_date
                FROM sqlite_db.silver_financial_ratios_quarterly q
                LEFT JOIN mdm.banks b ON q.symbol = b.ticker
                LEFT JOIN is_metrics im
                  ON q.symbol = im.symbol AND q.year = im.year AND q.quarter = im.quarter
                LEFT JOIN charter_cap cc
                  ON q.symbol = cc.symbol AND q.year = cc.year AND q.quarter = cc.quarter
                LEFT JOIN matched_bars mb
                  ON q.symbol = mb.symbol AND q.year = mb.year AND q.quarter = mb.quarter AND mb.rn = 1
                LEFT JOIN ocr_metrics om
                  ON q.symbol = om.symbol AND q.year = om.fiscal_year
                LEFT JOIN sqlite_db.financial_ratios fr
                  ON q.symbol = fr.symbol AND q.year = fr.year AND q.quarter = fr.quarter
            ),
            enriched AS (
                SELECT
                    ticker,
                    symbol,
                    sbv_tier_group,
                    sbv_tier_label_vi,
                    year,
                    quarter,
                    fiscal_period,
                    equity,
                    total_assets,
                    customer_deposits,
                    customer_loans,
                    loan_loss_reserve,
                    net_profit,
                    CASE WHEN q_count = 4 THEN net_profit_ttm ELSE NULL END AS net_profit_ttm,
                    profit_before_tax,
                    net_interest_income,
                    CASE WHEN q_count = 4 THEN net_interest_income_ttm ELSE NULL END AS net_interest_income_ttm,
                    q_count,
                    roe,
                    roa,
                    nim,
                    ldr,
                    equity_ratio,
                    cir,
                    provision_to_loans,
                    ROUND(
                        COALESCE(
                            fr_bvps,
                            CASE 
                                WHEN charter_cap_filled IS NOT NULL AND charter_cap_filled > 0 AND equity IS NOT NULL
                                THEN equity / (charter_cap_filled / 10000.0)
                                ELSE NULL
                            END
                        ),
                        2
                    ) AS bvps,
                    ROUND(
                        COALESCE(
                            fr_eps,
                            CASE 
                                WHEN charter_cap_filled IS NOT NULL AND charter_cap_filled > 0 AND q_count = 4
                                THEN net_profit_ttm / (charter_cap_filled / 10000.0)
                                ELSE NULL
                            END
                        ),
                        2
                    ) AS eps,
                    quarter_end_close,
                    casa_val AS casa,
                    -- Point-in-Time Forward-Fill for NPL (Delta <= 2 quarters)
                    COALESCE(
                        npl_val,
                        LAG(npl_val, 1) OVER (PARTITION BY symbol ORDER BY year, quarter),
                        LAG(npl_val, 2) OVER (PARTITION BY symbol ORDER BY year, quarter)
                    ) AS npl,
                    CASE 
                        WHEN npl_val IS NULL AND (
                            LAG(npl_val, 1) OVER (PARTITION BY symbol ORDER BY year, quarter) IS NOT NULL 
                            OR LAG(npl_val, 2) OVER (PARTITION BY symbol ORDER BY year, quarter) IS NOT NULL
                        ) THEN TRUE ELSE FALSE 
                    END AS is_npl_carried_forward,
                    ROUND(
                        COALESCE(
                            CASE WHEN fr_llr IS NOT NULL THEN LEAST(fr_llr, 500.0) ELSE NULL END,
                            CASE 
                                WHEN npl_val IS NOT NULL AND npl_val > 0 AND provision_to_loans IS NOT NULL
                                THEN LEAST((provision_to_loans / npl_val) * 100.0, 500.0)
                                ELSE NULL
                            END
                        ),
                        2
                    ) AS llr,
                    -- Point-in-Time Forward-Fill for CAR (Delta <= 2 quarters)
                    COALESCE(
                        car_val,
                        LAG(car_val, 1) OVER (PARTITION BY symbol ORDER BY year, quarter),
                        LAG(car_val, 2) OVER (PARTITION BY symbol ORDER BY year, quarter)
                    ) AS car,
                    CASE 
                        WHEN car_val IS NULL AND (
                            LAG(car_val, 1) OVER (PARTITION BY symbol ORDER BY year, quarter) IS NOT NULL 
                            OR LAG(car_val, 2) OVER (PARTITION BY symbol ORDER BY year, quarter) IS NOT NULL
                        ) THEN TRUE ELSE FALSE 
                    END AS is_car_carried_forward,
                    publish_date
                FROM base_calc
            ),
            scored AS (
                SELECT
                    *,
                    ROUND(
                        (CASE WHEN car IS NOT NULL THEN 0.20 ELSE 0.0 END) +
                        (CASE WHEN npl IS NOT NULL THEN 0.25 ELSE 0.0 END) +
                        (CASE WHEN cir IS NOT NULL THEN 0.15 ELSE 0.0 END) +
                        (CASE WHEN roe IS NOT NULL THEN 0.20 ELSE 0.0 END) +
                        (CASE WHEN ldr IS NOT NULL THEN 0.10 ELSE 0.0 END) +
                        0.10,
                        2
                    ) AS confidence_score
                FROM enriched
            )
            SELECT
                ticker,
                symbol,
                sbv_tier_group,
                sbv_tier_label_vi,
                year,
                quarter,
                fiscal_period,
                equity,
                total_assets,
                customer_deposits,
                customer_loans,
                loan_loss_reserve,
                net_profit,
                net_profit_ttm,
                profit_before_tax,
                net_interest_income,
                net_interest_income_ttm,
                q_count,
                roe,
                roa,
                nim,
                ldr,
                equity_ratio,
                cir,
                provision_to_loans,
                ROUND(
                    CASE 
                        WHEN bvps IS NOT NULL AND bvps > 0 AND quarter_end_close IS NOT NULL AND quarter_end_close > 0
                        THEN quarter_end_close / bvps
                        ELSE NULL
                    END,
                    2
                ) AS pb,
                ROUND(
                    CASE 
                        WHEN eps IS NOT NULL AND eps > 0 AND quarter_end_close IS NOT NULL AND quarter_end_close > 0
                        THEN quarter_end_close / eps
                        ELSE NULL
                    END,
                    2
                ) AS pe,
                eps,
                bvps,
                casa,
                npl,
                llr,
                car,
                is_car_carried_forward,
                is_npl_carried_forward,
                confidence_score,
                CASE
                    WHEN confidence_score >= 0.85 THEN 'CONFIDENCE_HIGH'
                    WHEN confidence_score >= 0.55 THEN 'CONFIDENCE_PARTIAL'
                    ELSE 'INSUFFICIENT_DISCLOSURE'
                END AS confidence_badge,
                publish_date
            FROM scored
            """,
            SILVER_FINANCIALS_STD_DIR / "silver_camels_ratios_quarterly.parquet",
        )

        # 2.7. Ensure silver.macro_daily_aligned and quarantine.macro_indicators are registered
        if SILVER_MACRO_PARQUET.exists() and not is_read_only:
            esc_sm = SILVER_MACRO_PARQUET.as_posix()
            _safe_drop(dconn, "silver", "macro_daily_aligned")
            _safe_drop(dconn, "silver", "macro_daily_aligned")
            dconn.execute(
                f"CREATE OR REPLACE VIEW silver.macro_daily_aligned AS SELECT * FROM read_parquet('{esc_sm}');"
            )
            _safe_drop(dconn, "silver", "silver_macro_daily_aligned")
            dconn.execute(
                "CREATE OR REPLACE VIEW silver.silver_macro_daily_aligned AS SELECT * FROM silver.macro_daily_aligned;"
            )
        if QUARANTINE_MACRO_PARQUET.exists() and not is_read_only:
            esc_qm = QUARANTINE_MACRO_PARQUET.as_posix()
            _safe_drop(dconn, "quarantine", "macro_indicators")
            dconn.execute(
                f"CREATE OR REPLACE VIEW quarantine.macro_indicators AS SELECT * FROM read_parquet('{esc_qm}');"
            )

        dconn.execute("DETACH sqlite_db;")
        dconn.execute("CHECKPOINT;")
        dconn.execute("VACUUM;")
        return counts
    finally:
        dconn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = run_stage3a_silver_and_quarantine()
    print("[STAGE 3A COMPLETE] Summary:", res)
