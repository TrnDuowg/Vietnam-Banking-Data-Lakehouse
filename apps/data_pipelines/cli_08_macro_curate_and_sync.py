# -*- coding: utf-8 -*-
"""
apps/data_pipelines/cli_08_macro_curate_and_sync.py
---------------------------------------------------
CLI Stage: Ingest Empirical Bronze Macro Series, Curate Point-in-Time Silver Aligned Macro Series,
and Materialize Gold Fact Macro Daily (`gold.fact_macro_daily`).

Strictly complies with Zero-Synthetic Data Policy:
1. Collects genuine empirical observations via `MacroCollector` into `02_bronze_raw/macro/bronze_macro_indicators.parquet` (`bronze.macro_indicators`).
2. Executes DQ validation and Point-in-Time ASOF alignment (`effective_date <= date_id`) into `03_silver_curated/validated/silver_macro_daily_aligned.parquet` (`silver.macro_daily_aligned`).
3. Materializes `04_gold_analytical/star_schema/facts/gold_fact_macro_daily.parquet` (`gold.fact_macro_daily`).
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

import duckdb
import numpy as np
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
from src.layer1_bronze_ingestion.macro_collector import MacroCollector
from src.layer2_silver_curation.macro_curator import (
    align_macro_daily_series,
    curate_silver_macro_from_bronze,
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


def run_stage_macro_sync() -> Dict[str, int]:
    """Materialize Bronze Macro, Silver Macro Aligned, Quarantine Macro, and Gold Fact Macro Daily."""
    ensure_lakehouse_directories()

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
    dconn.execute("SET max_memory = '1GB';")
    dconn.execute("SET threads = 2;")
    dconn.execute("SET preserve_insertion_order = false;")
    try:
        dconn.execute("CREATE SCHEMA IF NOT EXISTS bronze;")
        dconn.execute("CREATE SCHEMA IF NOT EXISTS silver;")
        dconn.execute("CREATE SCHEMA IF NOT EXISTS quarantine;")
        dconn.execute("CREATE SCHEMA IF NOT EXISTS gold;")

        dates_df = dconn.execute("SELECT date_id FROM mdm.vn_trading_calendar ORDER BY date_id").df()
        dates_series = dates_df["date_id"]

        # 1. Materialize Bronze Macro Indicators from empirical exogenous sources
        collector = MacroCollector()
        bronze_df = collector.materialize_bronze_macro_indicators(dates_series, force_refresh=True)
        esc_bronze = BRONZE_MACRO_PARQUET.as_posix()
        _safe_drop(dconn, "bronze", "macro_indicators")
        dconn.execute(
            f"CREATE OR REPLACE TABLE bronze.macro_indicators AS SELECT * FROM read_parquet('{esc_bronze}');"
        )
        cnt_bronze = dconn.execute("SELECT COUNT(*) FROM bronze.macro_indicators").fetchone()[0]
        print(f"  [BRONZE MACRO] Materialized bronze.macro_indicators: {cnt_bronze:,} rows -> {BRONZE_MACRO_PARQUET.name}")

        # 2. Curate Silver Macro Aligned & Quarantine Macro from Bronze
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
        cnt_silver = dconn.execute("SELECT COUNT(*) FROM silver.macro_daily_aligned").fetchone()[0]
        print(f"  [SILVER MACRO] Materialized silver.macro_daily_aligned: {cnt_silver:,} rows -> {SILVER_MACRO_PARQUET.name}")

        # 3. Materialize Gold Fact Macro Daily Parquet & Table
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

        cnt_gold = dconn.execute("SELECT COUNT(*) FROM gold.fact_macro_daily").fetchone()[0]
        print(f"  [GOLD MACRO] Materialized gold.fact_macro_daily: {cnt_gold:,} rows -> {GOLD_FACT_MACRO_PARQUET.name}")

        # 4. Invalidate Serving Cache on new macro sync
        try:
            from src.serving.components.data_loader import invalidate_macro_cache
            inval_count = invalidate_macro_cache()
            print(f"  [CACHE SYNC] Invalidated {inval_count} macro entries in serving cache.")
        except Exception as e:
            print(f"  [CACHE SYNC WARNING] Could not invalidate serving cache: {e}")

        return {
            "bronze.macro_indicators": cnt_bronze,
            "silver.macro_daily_aligned": cnt_silver,
            "gold.fact_macro_daily": cnt_gold,
        }
    finally:
        dconn.close()


if __name__ == "__main__":
    res = run_stage_macro_sync()
    print("[MACRO SYNC COMPLETE]", res)
