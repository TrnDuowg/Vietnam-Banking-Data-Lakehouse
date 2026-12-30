"""CLI 06: Domain Signal Curation (News Signals & Point-in-Time Macro Silver/Gold).

Strictly local transformation (reads existing Bronze/Silver Parquet files only; zero external API calls).
Raw ingestion lives separately in `cli_02_ingest_bronze_core.py` and `cli_03_ingest_domain_feeds.py`.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    BRONZE_MACRO_PARQUET,
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACT_MACRO_PARQUET,
    QUARANTINE_MACRO_PARQUET,
    SILVER_MACRO_PARQUET,
    ensure_lakehouse_directories,
)
from src.layer2_silver_curation.macro_curator import curate_silver_macro_from_bronze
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


def run_macro_curation() -> Dict[str, int]:
    """Curate Silver Macro Aligned, Quarantine Macro, and Gold Fact Macro strictly from local Bronze Parquet."""
    ensure_lakehouse_directories()
    if not BRONZE_MACRO_PARQUET.exists():
        raise FileNotFoundError(
            f"Missing Bronze macro input: {BRONZE_MACRO_PARQUET}. "
            "Run `python apps/data_pipelines/cli_03_ingest_domain_feeds.py --source macro` first."
        )

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
    dconn.execute("SET max_memory = '1GB';")
    dconn.execute("SET threads = 2;")
    dconn.execute("SET preserve_insertion_order = false;")
    try:
        dconn.execute("CREATE SCHEMA IF NOT EXISTS silver;")
        dconn.execute("CREATE SCHEMA IF NOT EXISTS quarantine;")
        dconn.execute("CREATE SCHEMA IF NOT EXISTS gold;")

        dates_df = dconn.execute("SELECT date_id FROM mdm.vn_trading_calendar ORDER BY date_id").df()
        dates_series = dates_df["date_id"]
        bronze_df = pd.read_parquet(BRONZE_MACRO_PARQUET)

        silver_df, quarantine_df = curate_silver_macro_from_bronze(bronze_df, dates_series)

        QUARANTINE_MACRO_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        quarantine_df.to_parquet(QUARANTINE_MACRO_PARQUET, index=False, compression="zstd")
        esc_q = QUARANTINE_MACRO_PARQUET.as_posix()
        _safe_drop(dconn, "quarantine", "macro_indicators")
        dconn.execute(
            f"CREATE OR REPLACE TABLE quarantine.macro_indicators AS SELECT * FROM read_parquet('{esc_q}');"
        )

        SILVER_MACRO_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        silver_df.to_parquet(SILVER_MACRO_PARQUET, index=False, compression="zstd")
        esc_silver = SILVER_MACRO_PARQUET.as_posix()
        _safe_drop(dconn, "silver", "macro_daily_aligned")
        dconn.execute(
            f"CREATE OR REPLACE TABLE silver.macro_daily_aligned AS SELECT * FROM read_parquet('{esc_silver}');"
        )
        _safe_drop(dconn, "silver", "silver_macro_daily_aligned")
        dconn.execute(
            "CREATE OR REPLACE VIEW silver.silver_macro_daily_aligned AS SELECT * FROM silver.macro_daily_aligned;"
        )
        _safe_drop(dconn, "main", "silver_macro_daily_aligned")
        dconn.execute(
            "CREATE OR REPLACE VIEW main.silver_macro_daily_aligned AS SELECT * FROM silver.macro_daily_aligned;"
        )
        cnt_silver = int(dconn.execute("SELECT COUNT(*) FROM silver.macro_daily_aligned").fetchone()[0])
        print(f"  [SILVER MACRO] Materialized silver.macro_daily_aligned: {cnt_silver:,} rows -> {SILVER_MACRO_PARQUET.name}")

        GOLD_FACT_MACRO_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        esc_gold = GOLD_FACT_MACRO_PARQUET.as_posix()
        gold_sql = """
        SELECT
            CAST(strftime(CAST(m.date AS DATE), '%Y%m%d') AS INTEGER) AS date_key,
            m.date,
            m.vn01y,
            m.vn02y,
            m.vn03y,
            m.vn05y,
            m.vn10y,
            m.yield_slope_10_2,
            m.is_yield_inverted,
            m.vn02y_source_tier,
            m.vn02y_locf_lag_days,
            m.is_stale_slope,
            m.slope_confidence,
            m.refinancing_rate,
            m.discount_rate,
            m.omo_rate,
            m.interbank_on,
            m.interbank_1w,
            m.interbank_1m,
            m.interbank_3m,
            m.cpi_yoy,
            m.cpi_mom,
            m.m2_growth_yoy,
            m.credit_growth_ytd,
            m.usd_vnd_central,
            m.usd_vnd_vcb_sell,
            m.usd_vnd_spread,
            m.macro_regime_label,
            d.year,
            d.quarter,
            d.month,
            d.is_trading_day
        FROM silver.macro_daily_aligned m
        JOIN mdm.vn_trading_calendar d ON CAST(m.date AS DATE) = d.date_id
        ORDER BY m.date
        """
        dconn.execute(f"COPY ({gold_sql}) TO '{esc_gold}' (FORMAT PARQUET, COMPRESSION ZSTD);")
        _safe_drop(dconn, "gold", "fact_macro_daily")
        dconn.execute(
            f"CREATE OR REPLACE TABLE gold.fact_macro_daily AS SELECT * FROM read_parquet('{esc_gold}');"
        )
        _safe_drop(dconn, "main", "fact_macro_daily")
        dconn.execute("CREATE OR REPLACE VIEW main.fact_macro_daily AS SELECT * FROM gold.fact_macro_daily;")
        cnt_gold = int(dconn.execute("SELECT COUNT(*) FROM gold.fact_macro_daily").fetchone()[0])
        print(f"  [GOLD MACRO] Materialized gold.fact_macro_daily: {cnt_gold:,} rows -> {GOLD_FACT_MACRO_PARQUET.name}")

        try:
            from src.serving.components.data_loader import invalidate_macro_cache
            inval_count = invalidate_macro_cache()
            print(f"  [CACHE SYNC] Invalidated {inval_count} macro entries in serving cache.")
        except Exception as exc:
            print(f"  [CACHE SYNC WARNING] Could not invalidate serving cache: {exc}")

        return {
            "silver.macro_daily_aligned": cnt_silver,
            "gold.fact_macro_daily": cnt_gold,
        }
    finally:
        dconn.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="CLI 06: Domain Signal Curation (News & Macro Silver/Gold)")
    parser.add_argument(
        "--domain",
        choices=["news", "macro", "all"],
        default="all",
        help="Domain to curate from local Bronze/Silver Parquet: news, macro, or all.",
    )
    args = parser.parse_args()

    if args.domain in ("news", "all"):
        run_news_curation(sync_duckdb=True)
    if args.domain in ("macro", "all"):
        res = run_macro_curation()
        print("[MACRO CURATION COMPLETE]", res)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
