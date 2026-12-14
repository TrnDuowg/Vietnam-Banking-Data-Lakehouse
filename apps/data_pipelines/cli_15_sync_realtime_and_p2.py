"""CLI Stage 15: Sync Full Structured Financials (BS/IS/CF 2024-2026), Investor Flow, Ownership & Market Indices.

100% Real Exogenous APIs (Vietcap IQ, SSI iBoard, CafeF, Simplize, Entrade).
Zero synthetic/mock data (CONSTRAINTS.md C3.1).
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    GOLD_FACTS_DIR,
    SQLITE_OPERATIONAL_PATH,
    ensure_lakehouse_directories,
)
from src.layer1_bronze_ingestion.financial_collector import FinancialCollector
from src.layer1_bronze_ingestion.investor_flow_collector import InvestorFlowCollector
from src.layer1_bronze_ingestion.market_collector import (
    ALL_BANKING_SYMBOLS,
    MARKET_INDICES,
    MarketCollector,
)
from src.layer1_bronze_ingestion.ownership_collector import OwnershipCollector


def run_sync_all() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ensure_lakehouse_directories()
    today_str = date.today().strftime("%Y-%m-%d")

    print("=" * 72)
    print("STAGE 15: REAL-API SYNC (BCTC 2024-2026, FLOW, OWNERSHIP, INDICES)")
    print("=" * 72)

    # 1. Full Structured Financials (BS/IS/CF) + SSI Ratios
    fin = FinancialCollector(timeout=15, delay_between_requests=0.2)
    fin_res = fin.sync_full_statements_to_sqlite(
        symbols=ALL_BANKING_SYMBOLS,
        sqlite_path=str(SQLITE_OPERATIONAL_PATH),
        years=[2024, 2025, 2026],
    )
    print(f"  [1/4] Financials synced: {fin_res}")

    # 2. Investor Flow (Foreign & Proprietary)
    flow_col = InvestorFlowCollector(timeout=15, delay=0.12)
    flow_cnt = flow_col.materialize_gold_parquet(
        output_path=GOLD_FACTS_DIR / "gold_fact_investor_flow.parquet",
        symbols=ALL_BANKING_SYMBOLS,
        page_size=30,
    )
    print(f"  [2/4] Investor flow rows: {flow_cnt:,}")

    # 3. Ownership (Major Shareholders, Insider Trades, Subsidiaries)
    own_col = OwnershipCollector(timeout=15, delay=0.12)
    c_sh, c_ins, c_sub = own_col.collect_and_materialize(
        gold_facts_dir=GOLD_FACTS_DIR,
        symbols=ALL_BANKING_SYMBOLS,
    )
    print(f"  [3/4] Ownership: {c_sh} shareholders, {c_ins} insider trades, {c_sub} subsidiaries")

    # 4. Market Benchmark Indices (VNINDEX, VN30, VNFINLEAD)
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


if __name__ == "__main__":
    run_sync_all()
