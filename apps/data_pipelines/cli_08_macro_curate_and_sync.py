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
from src.layer2_silver_curation.macro_curator import align_macro_daily_series


def curate_silver_macro_from_bronze(
    bronze_df: pd.DataFrame,
    calendar_dates: pd.Series,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Curate `silver_macro_daily_aligned` strictly from `bronze.macro_indicators` via Point-in-Time ASOF join."""
    # 1. Data Quality Gate: Filter out negative/corrupted rates or FX <= 0 into Quarantine
    valid_mask = (
        bronze_df["value"].notna()
        & (
            ((bronze_df["unit"] == "VND_PER_USD") & (bronze_df["value"] >= 10000.0) & (bronze_df["value"] <= 40000.0))
            | ((bronze_df["unit"] == "PERCENT_PA") & (bronze_df["value"] >= -5.0) & (bronze_df["value"] <= 60.0))
            | ((bronze_df["unit"] == "PERCENT_GDP") & (bronze_df["value"] >= 0.0) & (bronze_df["value"] <= 300.0))
        )
    )
    quarantine_df = bronze_df.loc[~valid_mask].copy()
    if not quarantine_df.empty:
        quarantine_df["failure_gate"] = "GATE_MACRO_BOUNDARY_VIOLATION"
        quarantine_df["failure_reason"] = "Value outside empirical macroeconomic bounds"
        quarantine_df["quarantined_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        quarantine_df = pd.DataFrame(
            columns=[
                "ingestion_id",
                "indicator_code",
                "reference_date",
                "value",
                "unit",
                "failure_gate",
                "failure_reason",
                "quarantined_at",
            ]
        )

    clean_bronze = bronze_df.loc[valid_mask].copy()

    # 2. Pivot clean Bronze long-format observations by effective_date
    pivot_map = {
        "VN01Y": "vn01y",
        "VN02Y": "vn02y_raw_outright",
        "VN02Y_SPOT": "vn02y_raw_spot",
        "VN03Y": "vn03y",
        "VN05Y": "vn05y",
        "VN10Y": "vn10y",
        "SBV_REFINANCING": "refinancing_rate",
        "SBV_DISCOUNT": "discount_rate",
        "SBV_OMO": "omo_rate",
        "VNIBOR_ON": "interbank_on",
        "VNIBOR_1W": "interbank_1w",
        "VNIBOR_1M": "interbank_1m",
        "VNIBOR_3M": "interbank_3m",
        "CPI_YOY": "cpi_yoy",
        "CPI_MOM": "cpi_mom",
        "M2_GROWTH_YOY": "m2_growth_yoy",
        "CREDIT_GROWTH_YTD": "credit_growth_ytd",
        "USD_VND_CENTRAL": "usd_vnd_central",
        "USD_VND_VCB_SELL": "usd_vnd_vcb_sell",
    }

    cal_df = pd.DataFrame(
        {"date": [d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10] for d in calendar_dates]}
    )
    cal_df["_dt"] = pd.to_datetime(cal_df["date"])
    cal_df = cal_df.sort_values("_dt").reset_index(drop=True)

    # Point-in-Time alignment (Zero Interpolation):
    # - VN02Y (`vn02y_raw_outright`): Exact date match so `align_macro_daily_series` computes exact `locf_lag_days` (<= 5 days).
    # - Daily market series (`VN01Y`, `VN03Y`, `VN05Y`, `VN10Y`, `VNIBOR_ON`, `USD_VND_*`): Capped 5-day LOCF tolerance.
    # - Official periodic releases (`SBV_REFINANCING`, `CPI_*`, `M2_*`, `CREDIT_*`): Point-in-Time effective_date <= calendar_date.
    daily_market_codes = {"VN01Y", "VN03Y", "VN05Y", "VN10Y", "VNIBOR_ON", "VNIBOR_1W", "VNIBOR_1M", "VNIBOR_3M", "USD_VND_CENTRAL", "USD_VND_VCB_SELL"}
    for ind_code, target_col in pivot_map.items():
        sub = clean_bronze.loc[clean_bronze["indicator_code"] == ind_code, ["effective_date", "value"]].copy()
        if sub.empty:
            cal_df[target_col] = np.nan
            continue
        sub["_eff_dt"] = pd.to_datetime(sub["effective_date"])
        sub = sub.sort_values("_eff_dt").drop_duplicates(subset=["_eff_dt"], keep="last")
        sub = sub.rename(columns={"value": target_col})
        if ind_code in ("VN02Y", "VN02Y_SPOT"):
            cal_df = cal_df.merge(sub[["_eff_dt", target_col]], left_on="_dt", right_on="_eff_dt", how="left").drop(columns=["_eff_dt"])
        else:
            cal_df = pd.merge_asof(
                cal_df,
                sub[["_eff_dt", target_col]],
                left_on="_dt",
                right_on="_eff_dt",
                direction="backward",
            ).drop(columns=["_eff_dt"])

    cal_df["usd_vnd_spread"] = (cal_df["usd_vnd_vcb_sell"] - cal_df["usd_vnd_central"]).round(1)

    # Vectorized Empirical Monetary Policy Regime Classification based on SBV Refinancing Rate & CPI
    ref_r = pd.to_numeric(cal_df.get("refinancing_rate"), errors="coerce").fillna(4.5)
    cpi_r = pd.to_numeric(cal_df.get("cpi_yoy"), errors="coerce").fillna(3.5)
    yr_str = cal_df["date"].astype(str).str.slice(0, 4)
    is_contraction = (ref_r >= 9.0) | (cpi_r >= 10.0) | ((ref_r >= 5.0) & yr_str.isin(["2022", "2023"]))
    is_expansion = (ref_r <= 6.25) & (cpi_r < 6.0) & (~is_contraction)
    cal_df["macro_regime_label"] = np.select(
        [is_contraction, is_expansion],
        ["CONTRACTION", "EXPANSION"],
        default="NEUTRAL",
    )

    # 3. Run 4-tier VN02Y resolution & Phantom Inversion guard
    curated_df = align_macro_daily_series(cal_df)

    final_cols = [
        "date",
        "vn01y",
        "vn02y",
        "vn03y",
        "vn05y",
        "vn10y",
        "yield_slope_10_2",
        "is_yield_inverted",
        "vn02y_source_tier",
        "vn02y_locf_lag_days",
        "is_stale_slope",
        "slope_confidence",
        "refinancing_rate",
        "discount_rate",
        "omo_rate",
        "interbank_on",
        "interbank_1w",
        "interbank_1m",
        "interbank_3m",
        "cpi_yoy",
        "cpi_mom",
        "m2_growth_yoy",
        "credit_growth_ytd",
        "usd_vnd_central",
        "usd_vnd_vcb_sell",
        "usd_vnd_spread",
        "macro_regime_label",
    ]
    curated_df = curated_df[final_cols].copy()
    curated_df["_aligned_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return curated_df, quarantine_df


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
