"""CLI 03: Domain Raw Data Ingestion (P2 Financial/Flow/Ownership/Indices & Macro Feeds).

Strictly ingestion-only (writes raw Bronze Parquet / operational staging from external APIs).
Silver/Gold transformation lives separately in `cli_06_curate_domain_signals.py`.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    BRONZE_MACRO_PARQUET,
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACTS_DIR,
    SQLITE_OPERATIONAL_PATH,
    ensure_lakehouse_directories,
)
from src.layer1_bronze_ingestion.financial_collector import FinancialCollector
from src.layer1_bronze_ingestion.investor_flow_collector import InvestorFlowCollector
from src.layer1_bronze_ingestion.macro_collector import MacroCollector
from src.layer1_bronze_ingestion.market_collector import (
    ALL_BANKING_SYMBOLS,
    MARKET_INDICES,
    MarketCollector,
)
from src.layer1_bronze_ingestion.ownership_collector import OwnershipCollector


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


def run_p2_ingest() -> None:
    """Ingest full structured financials, investor flow, ownership, and benchmark indices."""
    ensure_lakehouse_directories()
    today_str = date.today().strftime("%Y-%m-%d")

    print("=" * 72)
    print("CLI 03 [SOURCE=P2]: REAL-API INGEST (BCTC 2024-2026, FLOW, OWNERSHIP, INDICES)")
    print("=" * 72)

    fin = FinancialCollector(timeout=15, delay_between_requests=0.2)
    fin_res = fin.sync_full_statements_to_sqlite(
        symbols=ALL_BANKING_SYMBOLS,
        sqlite_path=str(SQLITE_OPERATIONAL_PATH),
        years=[2024, 2025, 2026],
    )
    print(f"  [1/4] Financials synced: {fin_res}")

    flow_col = InvestorFlowCollector(timeout=15, delay=0.12)
    flow_cnt = flow_col.materialize_gold_parquet(
        output_path=GOLD_FACTS_DIR / "gold_fact_investor_flow.parquet",
        symbols=ALL_BANKING_SYMBOLS,
        page_size=30,
    )
    print(f"  [2/4] Investor flow rows: {flow_cnt:,}")

    own_col = OwnershipCollector(timeout=15, delay=0.12)
    c_sh, c_ins, c_sub = own_col.collect_and_materialize(
        gold_facts_dir=GOLD_FACTS_DIR,
        symbols=ALL_BANKING_SYMBOLS,
    )
    print(f"  [3/4] Ownership: {c_sh} shareholders, {c_ins} insider trades, {c_sub} subsidiaries")

    mkt_col = MarketCollector(timeout=15)
    idx_frames = []
    for idx_code in MARKET_INDICES:
        df_idx = mkt_col.fetch_index_bars(idx_code, start_date="2021-01-01", end_date=today_str, timeframe="1D")
        if df_idx is not None and not df_idx.empty:
            df_idx["trading_date"] = df_idx["timestamp"].str.slice(0, 10)
            df_idx["data_tier"] = "REAL_API"
            idx_frames.append(df_idx)
    if idx_frames:
        df_all_idx = pd.concat(idx_frames, ignore_index=True)
        out_idx = GOLD_FACTS_DIR / "gold_fact_market_indices.parquet"
        tmp_idx = out_idx.with_suffix(".tmp.parquet")
        df_all_idx.to_parquet(tmp_idx, index=False, compression="zstd")
        tmp_idx.replace(out_idx)
        print(f"  [4/4] Market indices rows: {len(df_all_idx):,} -> {out_idx.name}")
    else:
        print("  [4/4] Market indices: 0 rows fetched")


def run_macro_bronze_ingest() -> dict[str, int]:
    """Ingest empirical macro series into Bronze Parquet and register `bronze.macro_indicators`."""
    ensure_lakehouse_directories()

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
    dconn.execute("SET max_memory = '1GB';")
    dconn.execute("SET threads = 2;")
    dconn.execute("SET preserve_insertion_order = false;")
    try:
        dconn.execute("CREATE SCHEMA IF NOT EXISTS bronze;")
        dates_df = dconn.execute("SELECT date_id FROM mdm.vn_trading_calendar ORDER BY date_id").df()
        dates_series = dates_df["date_id"]

        collector = MacroCollector()
        collector.materialize_bronze_macro_indicators(dates_series, force_refresh=True)
        esc_bronze = BRONZE_MACRO_PARQUET.as_posix()
        _safe_drop(dconn, "bronze", "macro_indicators")
        dconn.execute(
            f"CREATE OR REPLACE TABLE bronze.macro_indicators AS SELECT * FROM read_parquet('{esc_bronze}');"
        )
        cnt_bronze = int(dconn.execute("SELECT COUNT(*) FROM bronze.macro_indicators").fetchone()[0])
        print(f"  [BRONZE MACRO] Materialized bronze.macro_indicators: {cnt_bronze:,} rows -> {BRONZE_MACRO_PARQUET.name}")
        return {"bronze.macro_indicators": cnt_bronze}
    finally:
        dconn.close()


def run_sync_all() -> None:
    """Backward-compatible helper running P2 ingestion."""
    run_p2_ingest()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="CLI 03: Domain Raw Data Ingestion (P2 & Macro Bronze)")
    parser.add_argument(
        "--source",
        choices=["p2", "macro", "all"],
        default="all",
        help="Domain source to ingest: p2, macro, or all.",
    )
    args = parser.parse_args()

    if args.source in ("p2", "all"):
        run_p2_ingest()
    if args.source in ("macro", "all"):
        run_macro_bronze_ingest()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
