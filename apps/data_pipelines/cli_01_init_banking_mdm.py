"""CLI Stage 1: Scaffold 5 Lakehouse Storage Zones & Initialize Banking Master Data (MDM).

Materializes all 9 Reference MDM Parquet tables (ZSTD compressed) in `data/01_reference_mdm/`
and registers them into `SCHEMA mdm` inside `banking_lakehouse.duckdb`.
"""

import datetime
import sys
from pathlib import Path
from typing import Any, Dict, List

import duckdb
import pandas as pd

# Ensure repo root is on sys.path when invoked as a script
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    MDM_BANKS_PARQUET,
    MDM_CAMELS_SPEC_PARQUET,
    MDM_COA_PARQUET,
    MDM_EXCHANGE_HISTORY_PARQUET,
    MDM_FILING_CATEGORIES_PARQUET,
    MDM_ITEM_ALIASES_PARQUET,
    MDM_NEWS_TOPICS_PARQUET,
    MDM_SUBSIDIARIES_PARQUET,
    MDM_TRADING_CALENDAR_PARQUET,
    ensure_lakehouse_directories,
)
from src.domain_banking_mdm.bank_entity_registry import (
    get_mdm_bank_exchange_history_records,
    get_mdm_bank_subsidiaries_records,
    get_mdm_banks_records,
)
from src.domain_banking_mdm.banking_event_taxonomy import (
    get_mdm_banking_news_topics_records,
    get_mdm_ir_filing_categories_records,
)
from src.domain_banking_mdm.camels_kpi_engine import (
    get_mdm_camels_kpis_spec_records,
)
from src.domain_banking_mdm.sbv_chart_of_accounts import (
    build_sbv_coa_and_aliases_from_duckdb,
)
from src.domain_banking_mdm.vn_trading_calendar import (
    build_vn_trading_calendar_records,
)


def _safe_drop(dconn: duckdb.DuckDBPyConnection, schema_name: str, obj_name: str) -> None:
    for stmt in (
        f"DROP VIEW IF EXISTS {schema_name}.{obj_name};",
        f"DROP TABLE IF EXISTS {schema_name}.{obj_name};",
    ):
        try:
            dconn.execute(stmt)
        except Exception:
            pass


def _write_records_to_parquet_zstd(
    dconn: duckdb.DuckDBPyConnection,
    records: List[Dict[str, Any]],
    target_path: Path,
) -> int:
    """Write a list of dictionary records to a ZSTD-compressed Parquet file via DuckDB."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(records)
    dconn.register("_tmp_mdm_df", df)
    escaped_path = str(target_path).replace("\\", "/")
    dconn.execute(
        f"COPY _tmp_mdm_df TO '{escaped_path}' (FORMAT PARQUET, COMPRESSION ZSTD)"
    )
    dconn.unregister("_tmp_mdm_df")
    return len(df)


def run_stage1_mdm_initialization() -> Dict[str, int]:
    """Execute Stage 1: Scaffold 5 Storage Zones, write MDM Parquets, and register DuckDB `mdm` schema."""
    created_dirs = ensure_lakehouse_directories()
    print(f"[STAGE 1] Verified/Scaffolded {len(created_dirs)} Lakehouse directories.")

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
    try:
        # 1. Initialize 5 Lakehouse Schemas in DuckDB
        for schema_name in ("mdm", "bronze", "silver", "quarantine", "gold"):
            dconn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name};")

        # 2. Extract observed 1D trading dates from market_bars to calibrate Tet/holiday calendar
        try:
            obs_rows = dconn.execute(
                "SELECT DISTINCT trading_date FROM bronze.market_bars WHERE resolution = '1D'"
            ).fetchall()
        except Exception:
            obs_rows = []
        observed_dates = set()
        for (d_val,) in obs_rows:
            if isinstance(d_val, datetime.date):
                observed_dates.add(d_val)
            elif d_val and isinstance(d_val, str) and len(d_val) == 10:
                try:
                    observed_dates.add(datetime.date.fromisoformat(d_val))
                except ValueError:
                    pass

        # 3. Build SBV Chart of Accounts & Item Aliases from actual financial_statements
        coa_records, alias_records = build_sbv_coa_and_aliases_from_duckdb(dconn)

        # 4. Materialize all 9 Reference MDM Parquet files with ZSTD compression
        datasets = [
            ("banks", get_mdm_banks_records(), MDM_BANKS_PARQUET),
            ("bank_subsidiaries", get_mdm_bank_subsidiaries_records(), MDM_SUBSIDIARIES_PARQUET),
            ("bank_exchange_history", get_mdm_bank_exchange_history_records(), MDM_EXCHANGE_HISTORY_PARQUET),
            ("sbv_chart_of_accounts", coa_records, MDM_COA_PARQUET),
            ("financial_item_aliases", alias_records, MDM_ITEM_ALIASES_PARQUET),
            ("banking_news_topics", get_mdm_banking_news_topics_records(), MDM_NEWS_TOPICS_PARQUET),
            ("ir_filing_categories", get_mdm_ir_filing_categories_records(), MDM_FILING_CATEGORIES_PARQUET),
            ("camels_kpis_spec", get_mdm_camels_kpis_spec_records(), MDM_CAMELS_SPEC_PARQUET),
            (
                "vn_trading_calendar",
                build_vn_trading_calendar_records(observed_trading_dates=observed_dates),
                MDM_TRADING_CALENDAR_PARQUET,
            ),
        ]

        summary_counts: Dict[str, int] = {}
        for table_name, records, parquet_path in datasets:
            cnt = _write_records_to_parquet_zstd(dconn, records, parquet_path)
            escaped_path = str(parquet_path).replace("\\", "/")
            _safe_drop(dconn, "mdm", table_name)
            dconn.execute(
                f"CREATE OR REPLACE VIEW mdm.{table_name} AS SELECT * FROM read_parquet('{escaped_path}');"
            )
            summary_counts[f"mdm.{table_name}"] = cnt
            print(f"  [MDM] Materialized mdm.{table_name}: {cnt:,} rows -> {parquet_path.name}")

        dconn.execute("CHECKPOINT;")
        return summary_counts
    finally:
        dconn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    counts = run_stage1_mdm_initialization()
    print("[STAGE 1 COMPLETE] Summary:", counts)
