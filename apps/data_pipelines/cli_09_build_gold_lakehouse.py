"""CLI Stage 3B: Materialize Gold Star Schema, Feature Store & Banking Group Benchmarks.

Populates:
- `data/04_gold_analytical/star_schema/dimensions/*.parquet`
- `data/04_gold_analytical/star_schema/facts/*.parquet`
- `data/04_gold_analytical/quant_feature_store/*.parquet`
- `data/04_gold_analytical/sector_benchmarks/*.parquet`
- `SCHEMA gold` in `banking_lakehouse.duckdb`
- Backward-compatible views in `main` schema for zero-downtime Portal serving.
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
    GOLD_DIMENSIONS_DIR,
    GOLD_FACT_MACRO_PARQUET,
    GOLD_FACTS_DIR,
    GOLD_FEATURE_STORE_DIR,
    GOLD_SECTOR_BENCHMARKS_DIR,
    SILVER_FINANCIALS_STD_DIR,
    SQLITE_OPERATIONAL_PATH,
    ensure_lakehouse_directories,
)
from src.layer3_gold_analytics.iceberg_time_travel import LakehouseTimeTravelManager
from src.layer2_silver_curation.news_nlp.news_gold_curator import (
    GOLD_NEWS_PQ,
    QUARANTINE_NEWS_PQ,
    SILVER_ENRICHED_PQ,
    SILVER_MENTIONS_PQ,
    run_news_curation,
)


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


def _export_gold(
    dconn: duckdb.DuckDBPyConnection,
    gold_table: str,
    select_sql: str,
    parquet_path: Path,
    is_read_only: bool = False,
) -> int:
    """Materialize query to a ZSTD Parquet file and register it in `gold.<gold_table>`."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    esc = str(parquet_path).replace("\\", "/")
    dconn.execute(
        f"COPY ({select_sql}) TO '{esc}' (FORMAT PARQUET, COMPRESSION ZSTD);"
    )
    if not is_read_only:
        _safe_drop(dconn, "gold", gold_table)
        dconn.execute(
            f"CREATE OR REPLACE VIEW gold.{gold_table} AS SELECT * FROM read_parquet('{esc}');"
        )
        cnt = dconn.execute(f"SELECT count(*) FROM gold.{gold_table}").fetchone()[0]
    else:
        cnt = dconn.execute(f"SELECT count(*) FROM read_parquet('{esc}')").fetchone()[0]
    print(f"  [GOLD] Materialized gold.{gold_table}: {cnt:,} rows -> {parquet_path.name}")
    return cnt


def run_stage3b_gold_build_and_sync() -> Dict[str, int]:
    """Execute Stage 3B: Materialize Gold Star Schema, Feature Store & Sector Benchmarks."""
    ensure_lakehouse_directories()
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
        return _export_gold(dconn, tbl, sql, path, is_read_only=is_read_only)

    counts: Dict[str, int] = {}

    try:
        if not is_read_only:
            dconn.execute("CREATE SCHEMA IF NOT EXISTS gold;")

        esc_sqlite = str(SQLITE_OPERATIONAL_PATH).replace("\\", "/")
        dconn.execute("INSTALL sqlite; LOAD sqlite;")
        dconn.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE, READ_ONLY);")

        # ======================================================================
        # 1. GOLD DIMENSIONS (`data/04_gold_analytical/star_schema/dimensions/`)
        # ======================================================================
        counts["gold.dim_bank"] = _export(
            "dim_bank",
            """
            SELECT
                ticker AS symbol,
                ticker,
                brand_name,
                legal_name_vi AS bank_name,
                current_exchange AS exchange,
                first_listing_date,
                sbv_tier_group,
                sbv_tier_label_vi AS bank_group,
                CASE
                    WHEN ownership_type = 'STATE_CONTROLLED' THEN 'Nhà nước chi phối'
                    ELSE 'Tư nhân'
                END AS ownership_type,
                basel_standard,
                fol_limit_pct,
                charter_capital_billion_vnd AS charter_capital_ty,
                founded_year,
                headquarters,
                website
            FROM mdm.banks
            ORDER BY ticker
            """,
            GOLD_DIMENSIONS_DIR / "gold_dim_bank.parquet",
        )

        counts["gold.dim_coa_item"] = _export(
            "dim_coa_item",
            """
            SELECT
                canonical_item_code AS item_code,
                component_type,
                CASE
                    WHEN component_type = 'BALANCE_SHEET' THEN 'BS'
                    WHEN component_type = 'INCOME_STATEMENT' THEN 'IS'
                    WHEN component_type = 'CASH_FLOW' THEN 'CF'
                    ELSE 'OTHER'
                END AS report_type,
                standard_name_vi AS item_name,
                statement_group_vi AS statement_group,
                hierarchy_level,
                banking_metric_role,
                display_order,
                standard_unit
            FROM mdm.sbv_chart_of_accounts
            ORDER BY display_order
            """,
            GOLD_DIMENSIONS_DIR / "gold_dim_coa_item.parquet",
        )

        counts["gold.dim_date"] = _export(
            "dim_date",
            """
            SELECT
                date_id,
                year,
                quarter,
                month,
                week_of_year,
                day_of_month,
                day_of_week_iso AS day_of_week,
                quarter_label,
                month_label,
                is_trading_day,
                is_weekend,
                session_status
            FROM mdm.vn_trading_calendar
            ORDER BY date_id
            """,
            GOLD_DIMENSIONS_DIR / "gold_dim_date.parquet",
        )

        counts["gold.dim_timeframe"] = _export(
            "dim_timeframe",
            """
            SELECT * FROM (
                VALUES
                    ('1D', 'Daily Bar', 'Nến ngày', 1440, 1),
                    ('1H', 'Hourly Bar', 'Nến giờ', 60, 2),
                    ('30m', '30-Minute Bar', 'Nến 30 phút', 30, 3),
                    ('15m', '15-Minute Bar', 'Nến 15 phút', 15, 4),
                    ('5m', '5-Minute Bar', 'Nến 5 phút', 5, 5),
                    ('1W', 'Weekly Bar', 'Nến tuần', 10080, 6),
                    ('1m', '1-Minute Bar', 'Nến 1 phút', 1, 7)
            ) AS t(timeframe, timeframe_name_en, timeframe_name_vi, duration_minutes, sort_order)
            """,
            GOLD_DIMENSIONS_DIR / "gold_dim_timeframe.parquet",
        )

        counts["gold.dim_banking_topic"] = _export(
            "dim_banking_topic",
            "SELECT * FROM mdm.banking_news_topics ORDER BY impact_weight DESC, topic_code",
            GOLD_DIMENSIONS_DIR / "gold_dim_banking_topic.parquet",
        )

        # ======================================================================
        # 2. GOLD FACTS (`data/04_gold_analytical/star_schema/facts/`)
        # ======================================================================
        counts["gold.fact_market_bars"] = _export(
            "fact_market_bars",
            """
            SELECT
                symbol,
                ticker,
                exchange,
                timeframe,
                CAST(timestamp AS TIMESTAMP) AS bar_time,
                trading_date AS date_id,
                open,
                high,
                low,
                close,
                open_vnd,
                high_vnd,
                low_vnd,
                close_vnd,
                volume,
                value,
                daily_price_limit_pct,
                is_anomaly,
                data_tier,
                _ingested_at
            FROM silver.market_bars_clean
            """,
            GOLD_FACTS_DIR / "gold_fact_market_bars.parquet",
        )

        counts["gold.fact_financial_statements"] = _export(
            "fact_financial_statements",
            """
            SELECT
                id,
                symbol,
                ticker,
                CASE
                    WHEN component_type = 'BALANCE_SHEET' THEN 'BS'
                    WHEN component_type = 'INCOME_STATEMENT' THEN 'IS'
                    WHEN component_type = 'CASH_FLOW' THEN 'CF'
                    ELSE 'OTHER'
                END AS report_type,
                component_type,
                period_type,
                year,
                quarter,
                fiscal_period,
                item_code,
                item_name,
                banking_metric_role,
                item_value,
                item_value_billion_vnd,
                detected_unit_raw,
                effective_publish_date,
                is_canonical_primary,
                ingested_at
            FROM silver.financial_statements_std
            """,
            GOLD_FACTS_DIR / "gold_fact_financial_statements.parquet",
        )

        camels_pq = (SILVER_FINANCIALS_STD_DIR / "silver_camels_ratios_quarterly.parquet").as_posix()
        counts["gold.fact_camels_ratios"] = _export(
            "fact_camels_ratios",
            f"SELECT * FROM read_parquet('{camels_pq}')",
            GOLD_FACTS_DIR / "gold_fact_camels_ratios.parquet",
        )

        # Delegate Gold News Signals curation to CLI 07 (Single Source of Truth with noise_filter_sql)
        news_curation_counts = run_news_curation(sync_duckdb=False)
        if not is_read_only:
            for schema_name, obj_name, pq_path in (
                ("quarantine", "news_articles", QUARANTINE_NEWS_PQ),
                ("silver", "news_articles_enriched", SILVER_ENRICHED_PQ),
                ("silver", "news_ticker_mentions", SILVER_MENTIONS_PQ),
                ("gold", "fact_news_signals", GOLD_NEWS_PQ),
            ):
                _safe_drop(dconn, schema_name, obj_name)
                dconn.execute(
                    f"CREATE OR REPLACE VIEW {schema_name}.{obj_name} AS SELECT * FROM read_parquet('{pq_path.as_posix()}');"
                )
        counts["gold.fact_news_signals"] = news_curation_counts["gold.fact_news_signals"]
        print(
            f"  [GOLD] Materialized gold.fact_news_signals: {counts['gold.fact_news_signals']:,} rows -> {GOLD_NEWS_PQ.name}"
        )

        counts["gold.fact_ir_filings"] = _export(
            "fact_ir_filings",
            """
            SELECT
                file_id,
                symbol,
                fiscal_year,
                report_period,
                doc_type,
                filing_category,
                file_name,
                file_path,
                auditor_name,
                audit_opinion_type,
                dividend_cash_rate,
                dividend_stock_rate,
                profit_before_tax_target,
                profit_after_tax_target,
                total_pages,
                pages_processed,
                status,
                verification_status,
                CAST(published_date AS DATE) AS published_date,
                published_date_source,
                CAST(strftime(CAST(published_date AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
                updated_at
            FROM silver.filing_governance_summary
            """,
            GOLD_FACTS_DIR / "gold_fact_ir_filings.parquet",
        )

        # ======================================================================
        # 3. GOLD FEATURE STORE & SECTOR BENCHMARKS (With 7 Point-in-Time Macro Columns)
        # ======================================================================
        news_pq = GOLD_NEWS_PQ.as_posix()
        counts["gold.fact_bank_features"] = _export(
            "fact_bank_features",
            f"""
            WITH bars_norm AS (
                SELECT
                    s.symbol,
                    s.timeframe,
                    TRY_CAST(s.timestamp AS TIMESTAMP) AS feature_time,
                    TRY_CAST(s.timestamp AS TIMESTAMP) AS timestamp,
                    CAST(s.trading_date AS DATE) AS date_id,
                    ROUND(CASE WHEN s.close >= 500.0 THEN s.open / 1000.0 ELSE s.open END, 4) AS open,
                    ROUND(CASE WHEN s.close >= 500.0 THEN s.high / 1000.0 ELSE s.high END, 4) AS high,
                    ROUND(CASE WHEN s.close >= 500.0 THEN s.low / 1000.0 ELSE s.low END, 4) AS low,
                    ROUND(CASE WHEN s.close >= 500.0 THEN s.close / 1000.0 ELSE s.close END, 4) AS close,
                    s.volume,
                    s.value,
                    s.data_tier
                FROM silver.market_bars_clean s
            ),
            bars_lag AS (
                SELECT
                    *,
                    LAG(close) OVER (PARTITION BY symbol, timeframe ORDER BY feature_time) AS prev_close,
                    (high + low + close) / 3.0 AS typical_price
                FROM bars_norm
            ),
            bars_tech AS (
                SELECT
                    symbol,
                    timeframe,
                    feature_time,
                    timestamp,
                    date_id,
                    open,
                    high,
                    low,
                    close,
                    volume,
                    value,
                    data_tier,
                    CASE
                        WHEN prev_close IS NOT NULL AND prev_close > 0 AND close > 0
                        THEN LN(close / prev_close)
                        ELSE NULL
                    END AS log_return,
                    STDDEV_SAMP(
                        CASE WHEN prev_close IS NOT NULL AND prev_close > 0 AND close > 0 THEN LN(close / prev_close) ELSE NULL END
                    ) OVER (PARTITION BY symbol, timeframe ORDER BY feature_time ROWS BETWEEN 19 PRECEDING AND CURRENT ROW)
                    * CASE
                        WHEN timeframe = '1D' THEN SQRT(252.0)
                        WHEN timeframe = '1H' THEN SQRT(252.0 * 5.0)
                        WHEN timeframe = '1W' THEN SQRT(52.0)
                        ELSE 1.0
                      END AS volatility_20,
                    CASE
                        WHEN SUM(volume) OVER (PARTITION BY symbol, timeframe ORDER BY feature_time ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) > 0
                        THEN SUM(typical_price * volume) OVER (PARTITION BY symbol, timeframe ORDER BY feature_time ROWS BETWEEN 19 PRECEDING AND CURRENT ROW)
                             / SUM(volume) OVER (PARTITION BY symbol, timeframe ORDER BY feature_time ROWS BETWEEN 19 PRECEDING AND CURRENT ROW)
                        ELSE typical_price
                    END AS vwap,
                    AVG(close) OVER (PARTITION BY symbol, timeframe ORDER BY feature_time ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS bb_middle,
                    STDDEV_SAMP(close) OVER (PARTITION BY symbol, timeframe ORDER BY feature_time ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS bb_std
                FROM bars_lag
            ),
            bars_bb AS (
                SELECT
                    symbol,
                    timeframe,
                    feature_time,
                    timestamp,
                    date_id,
                    open,
                    high,
                    low,
                    close,
                    volume,
                    value,
                    data_tier,
                    log_return,
                    volatility_20,
                    vwap,
                    bb_middle,
                    bb_middle + 2.0 * COALESCE(bb_std, 0.0) AS bb_upper,
                    bb_middle - 2.0 * COALESCE(bb_std, 0.0) AS bb_lower,
                    CASE
                        WHEN bb_middle IS NOT NULL AND bb_middle > 0
                        THEN (4.0 * COALESCE(bb_std, 0.0)) / bb_middle
                        ELSE NULL
                    END AS bb_bandwidth
                FROM bars_tech
            ),
            camels_ref AS (
                SELECT
                    symbol,
                    TRY_CAST(publish_date AS TIMESTAMP) AS publish_time,
                    year,
                    quarter,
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
                    roe,
                    roa,
                    nim,
                    ldr,
                    equity_ratio
                FROM read_parquet('{camels_pq}')
                WHERE publish_date IS NOT NULL
            ),
            audit_ref AS (
                SELECT
                    symbol,
                    TRY_CAST(updated_at AS TIMESTAMP) AS audit_time,
                    auditor_name,
                    audit_opinion_type,
                    CASE
                        WHEN lower(COALESCE(auditor_name, '')) SIMILAR TO '%(pwc|kpmg|deloitte|ey|ernst)%'
                        THEN 1 ELSE 0
                    END AS is_big4_audited
                FROM silver.filing_governance_summary
                WHERE updated_at IS NOT NULL
            ),
            news_daily AS (
                SELECT
                    symbol,
                    CAST(published_time AS DATE) AS news_date,
                    COUNT(DISTINCT article_id) AS day_news_cnt,
                    AVG(sentiment_score) AS day_sent_avg,
                    AVG(sentiment_confidence) AS day_conf_avg
                FROM read_parquet('{news_pq}')
                WHERE symbol IS NOT NULL AND symbol <> 'SECTOR' AND published_time IS NOT NULL
                GROUP BY 1, 2
            ),
            bars_joined AS (
                SELECT
                    b.*,
                    COALESCE(
                        (SELECT SUM(nd.day_news_cnt) FROM news_daily nd
                         WHERE nd.symbol = b.symbol AND nd.news_date BETWEEN b.date_id - INTERVAL 7 DAY AND b.date_id),
                        0
                    ) AS news_count_7d,
                    (SELECT AVG(nd.day_sent_avg) FROM news_daily nd
                     WHERE nd.symbol = b.symbol AND nd.news_date BETWEEN b.date_id - INTERVAL 7 DAY AND b.date_id) AS sentiment_score_weighted,
                    (SELECT AVG(nd.day_conf_avg) FROM news_daily nd
                     WHERE nd.symbol = b.symbol AND nd.news_date BETWEEN b.date_id - INTERVAL 7 DAY AND b.date_id) AS sentiment_confidence_avg,
                    cr.year,
                    cr.quarter,
                    cr.equity,
                    cr.total_assets,
                    cr.customer_deposits,
                    cr.customer_loans,
                    cr.loan_loss_reserve,
                    cr.net_profit,
                    cr.net_profit_ttm,
                    cr.profit_before_tax,
                    cr.net_interest_income,
                    cr.net_interest_income_ttm,
                    cr.roe,
                    cr.roa,
                    cr.nim,
                    cr.ldr,
                    cr.equity_ratio,
                    cr.publish_time,
                    ar.auditor_name,
                    ar.audit_opinion_type,
                    COALESCE(ar.is_big4_audited, 0) AS is_big4_audited,
                    CURRENT_TIMESTAMP AS _calculated_at
                FROM bars_bb b
                ASOF LEFT JOIN camels_ref cr
                  ON b.symbol = cr.symbol AND b.feature_time >= cr.publish_time
                ASOF LEFT JOIN audit_ref ar
                  ON b.symbol = ar.symbol AND b.feature_time >= ar.audit_time
            ),
            macro_ref AS (
                SELECT
                    CAST(date AS DATE) AS macro_date,
                    vn10y AS vn10y_yield,
                    yield_slope_10_2,
                    is_yield_inverted,
                    slope_confidence,
                    refinancing_rate,
                    interbank_on,
                    usd_vnd_central
                FROM silver.macro_daily_aligned
            )
            SELECT
                bj.*,
                mr.vn10y_yield,
                mr.yield_slope_10_2,
                mr.is_yield_inverted,
                mr.slope_confidence,
                mr.refinancing_rate,
                mr.interbank_on,
                mr.usd_vnd_central
            FROM bars_joined bj
            ASOF LEFT JOIN macro_ref mr
              ON bj.date_id >= mr.macro_date
            """,
            GOLD_FEATURE_STORE_DIR / "gold_fact_bank_features.parquet",
        )

        # Sync Hive-partitioned Feature Store shards (timeframe=*/features.parquet & symbol=*/data.parquet)
        # so DuckDBServingClient never serves stale shard files.
        try:
            import pandas as pd
            from src.layer3_gold_analytics.feature_store_builder import GoldFeatureStore
            gold_feat_pq = GOLD_FEATURE_STORE_DIR / "gold_fact_bank_features.parquet"
            df_feat_sync = pd.read_parquet(gold_feat_pq)
            for tf_val, grp_tf in df_feat_sync.groupby("timeframe"):
                tf_dir = GOLD_FEATURE_STORE_DIR / f"timeframe={tf_val}"
                tf_dir.mkdir(parents=True, exist_ok=True)
                GoldFeatureStore._atomic_to_parquet(grp_tf, str(tf_dir / "features.parquet"), compression="zstd")
                for sym_val, grp_sym in grp_tf.groupby("symbol"):
                    sym_dir = tf_dir / f"symbol={sym_val}"
                    sym_dir.mkdir(parents=True, exist_ok=True)
                    GoldFeatureStore._atomic_to_parquet(grp_sym, str(sym_dir / "data.parquet"), compression="zstd")
            print(f"  [GOLD] Synced Hive-partitioned Feature Store shards from {gold_feat_pq.name}")
        except Exception as exc:
            print(f"  [GOLD WARNING] Could not sync Hive shards: {exc}")

        counts["gold.banking_group_benchmarks"] = _export(
            "banking_group_benchmarks",
            f"""
            SELECT
                sbv_tier_group,
                sbv_tier_label_vi AS bank_group,
                year,
                quarter,
                count(DISTINCT symbol) AS bank_count,
                ROUND(AVG(roe), 2) AS avg_roe,
                ROUND(MEDIAN(roe), 2) AS median_roe,
                ROUND(AVG(roa), 2) AS avg_roa,
                ROUND(AVG(nim), 2) AS avg_nim,
                ROUND(AVG(ldr), 2) AS avg_ldr,
                ROUND(AVG(cir), 2) AS avg_cir,
                ROUND(AVG(provision_to_loans), 2) AS avg_provision_to_loans,
                ROUND(AVG(equity_ratio), 2) AS avg_equity_ratio
            FROM read_parquet('{camels_pq}')
            GROUP BY 1, 2, 3, 4
            ORDER BY year DESC, quarter DESC, sbv_tier_group
            """,
            GOLD_SECTOR_BENCHMARKS_DIR / "gold_banking_group_benchmarks.parquet",
        )

        # Ensure gold.fact_macro_daily is registered
        if GOLD_FACT_MACRO_PARQUET.exists() and not is_read_only:
            esc_gmacro = GOLD_FACT_MACRO_PARQUET.as_posix()
            rows = dconn.execute(
                """
                SELECT table_type FROM information_schema.tables
                WHERE table_schema = 'gold' AND table_name = 'fact_macro_daily'
                """
            ).fetchall()
            for (ttype,) in rows:
                if "VIEW" in ttype.upper():
                    dconn.execute("DROP VIEW IF EXISTS gold.fact_macro_daily;")
                else:
                    dconn.execute("DROP TABLE IF EXISTS gold.fact_macro_daily;")
            dconn.execute(
                f"CREATE OR REPLACE TABLE gold.fact_macro_daily AS SELECT * FROM read_parquet('{esc_gmacro}');"
            )
            counts["gold.fact_macro_daily"] = dconn.execute(
                "SELECT count(*) FROM gold.fact_macro_daily"
            ).fetchone()[0]

        # Register P2 Gold tables if materialized (investor flow, ownership, market indices)
        if not is_read_only:
            p2_tables = {
                "fact_investor_flow": GOLD_FACTS_DIR / "gold_fact_investor_flow.parquet",
                "dim_ownership": GOLD_FACTS_DIR / "gold_dim_ownership.parquet",
                "fact_insider_trades": GOLD_FACTS_DIR / "gold_fact_insider_trades.parquet",
                "dim_subsidiaries": GOLD_FACTS_DIR / "gold_dim_subsidiaries.parquet",
                "fact_market_indices": GOLD_FACTS_DIR / "gold_fact_market_indices.parquet",
            }
            for tbl_name, pq_path in p2_tables.items():
                if pq_path.exists():
                    esc_p2 = pq_path.as_posix()
                    _safe_drop(dconn, "gold", tbl_name)
                    dconn.execute(
                        f"CREATE OR REPLACE VIEW gold.{tbl_name} AS SELECT * FROM read_parquet('{esc_p2}');"
                    )
                    counts[f"gold.{tbl_name}"] = dconn.execute(
                        f"SELECT count(*) FROM gold.{tbl_name}"
                    ).fetchone()[0]

        # Commit ACID Iceberg Snapshots to Warehouse
        tt_mgr = LakehouseTimeTravelManager()
        for tbl_name, pq_file in [
            ("gold.fact_market_bars", GOLD_FACTS_DIR / "gold_fact_market_bars.parquet"),
            ("gold.fact_camels_ratios", GOLD_FACTS_DIR / "gold_fact_camels_ratios.parquet"),
            ("gold.fact_bank_features", GOLD_FEATURE_STORE_DIR / "gold_fact_bank_features.parquet"),
            ("gold.fact_macro_daily", GOLD_FACT_MACRO_PARQUET),
        ]:
            if pq_file.exists():
                tt_mgr.commit_snapshot(table_name=tbl_name, source_parquet=pq_file, operation="OVERWRITE")

        # ======================================================================
        # 4. BACKWARD-COMPATIBLE VIEWS IN `main` SCHEMA FOR PORTAL CONTINUITY
        # ======================================================================
        if not is_read_only:
            # Custom aliased views for backward compatibility
            custom_views = {
                "silver_bank_profiles": """
                    SELECT
                        ticker AS symbol,
                        ticker,
                        legal_name_vi || ' (' || brand_name || ')' AS bank_name,
                        brand_name,
                        legal_name_vi,
                        'Ngân hàng ' || legal_name_vi || ' niêm yết sàn ' || current_exchange || ', thành lập năm ' || CAST(founded_year AS VARCHAR) AS description,
                        current_exchange AS exchange,
                        current_exchange,
                        first_listing_date,
                        CASE
                            WHEN sbv_tier_group = 'STATE_OWNED_BIG4' THEN 'BIG4'
                            WHEN sbv_tier_group = 'PRIVATE_TIER1' THEN 'TOP_PRIVATE'
                            ELSE 'MID_SMALL'
                        END AS segment,
                        sbv_tier_group,
                        sbv_tier_label_vi,
                        ownership_type,
                        basel_standard,
                        fol_limit_pct,
                        charter_capital_billion_vnd AS charter_capital_ty,
                        charter_capital_billion_vnd,
                        founded_year,
                        headquarters,
                        website,
                        'N/A' AS employees
                    FROM mdm.banks
                """,
                "filings_metadata": """
                    SELECT
                        dedup_key AS file_id,
                        ticker AS symbol,
                        ticker,
                        fiscal_year,
                        report_period,
                        original_filename AS file_name,
                        file_size_bytes,
                        sha256_checksum,
                        published_date AS filing_date,
                        published_date,
                        source_url,
                        source_name,
                        page_count AS total_pages,
                        is_text_based
                    FROM bronze.ir_filings_metadata
                """,
                "silver_filing_text": """
                    SELECT
                        p.*,
                        g.auditor_name,
                        g.audit_opinion_type
                    FROM silver.filing_ocr_pages p
                    LEFT JOIN silver.filing_governance_summary g ON p.file_id = g.file_id
                """,
                "financial_statements": """
                    SELECT
                        id,
                        symbol,
                        ticker,
                        report_type,
                        component_type,
                        period_type,
                        year,
                        quarter,
                        fiscal_period,
                        item_code,
                        item_name,
                        banking_metric_role,
                        item_value,
                        item_value_billion_vnd,
                        detected_unit_raw,
                        effective_publish_date,
                        is_canonical_primary,
                        ingested_at
                    FROM gold.fact_financial_statements
                """,
            }

            main_views = {
                "dim_bank": "gold.dim_bank",
                "dim_item": "gold.dim_coa_item",
                "dim_date": "gold.dim_date",
                "dim_timeframe": "gold.dim_timeframe",
                "fact_bars": "gold.fact_market_bars",
                "fact_financial_statements": "gold.fact_financial_statements",
                "fact_news": "gold.fact_news_signals",
                "fact_filings": "gold.fact_ir_filings",
                "fact_bank_features": "gold.fact_bank_features",
                "fact_macro_daily": "gold.fact_macro_daily",
                "gold_bank_features": "gold.fact_bank_features",
                "financial_ratios": "silver.camels_ratios_quarterly",
                "market_bars": "bronze.market_bars",
                "news": "bronze.news_articles",
                "silver_filing_extracted_content": "silver.filing_governance_summary",
                "silver_filing_summary": "silver.filing_governance_summary",
                "silver_financial_ratios_quarterly": "silver.camels_ratios_quarterly",
                "silver_market_bars_clean": "silver.market_bars_clean",
                "silver_news_sentiment": "silver.news_articles_enriched",
                "silver_news_sentiment_v2": "silver.news_articles_enriched",
                "silver_quarantine_filings": "quarantine.ir_filings",
                "silver_quarantine_market": "quarantine.market_bars",
                "silver_quarantine_news": "quarantine.news_articles",
                "silver_macro_daily_aligned": "silver.macro_daily_aligned",
            }

            for view_name, query_sql in custom_views.items():
                _safe_drop(dconn, "main", view_name)
                dconn.execute(f"CREATE OR REPLACE VIEW main.{view_name} AS {query_sql};")

            for view_name, target_tbl in main_views.items():
                _safe_drop(dconn, "main", view_name)
                dconn.execute(
                    f"CREATE OR REPLACE VIEW main.{view_name} AS SELECT * FROM {target_tbl};"
                )

        dconn.execute("DETACH sqlite_db;")
        dconn.execute("CHECKPOINT;")
        dconn.execute("VACUUM;")
        return counts
    finally:
        dconn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    res = run_stage3b_gold_build_and_sync()
    print("[STAGE 3B COMPLETE] Summary:", res)
