"""CLI 04: Thu thập đầy đủ Dữ liệu Ban Lãnh Đạo (27 NH), Cổ đông (kèm Code), Bù PDF BCQT 2024–2026 & CBTT >= 1%.

100% Real Exogenous APIs & Filings (Zero-Synthetic Policy).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    BRONZE_IR_FILINGS_PDF_DIR,
    BRONZE_OWNERSHIP_GOV_DIR,
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_DIMENSIONS_DIR,
    GOLD_FACTS_DIR,
    ensure_lakehouse_directories,
)
from src.layer1_bronze_ingestion.governance_filing_collector import GovernanceFilingCollector
from src.layer1_bronze_ingestion.market_collector import ALL_BANKING_SYMBOLS
from src.layer1_bronze_ingestion.ownership_collector import OwnershipCollector


def _collect_unregistered_sidecars(bronze_pdf_dir: Path, known_sha: set[str]) -> List[Dict[str, Any]]:
    new_recs: List[Dict[str, Any]] = []
    for sub_dir in ("corporate_governance", "shareholders_1pct"):
        for sc in bronze_pdf_dir.glob(f"symbol=*/year=*/doc_type={sub_dir}/*.pdf.metadata.json"):
            try:
                data = json.loads(sc.read_text(encoding="utf-8"))
                sha = str(data.get("sha256_checksum") or "").strip()
                if sha and sha not in known_sha:
                    new_recs.append(data)
            except Exception:
                continue
    return new_recs


def run_ingest(sync_sidecars_only: bool = False) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    ensure_lakehouse_directories()
    BRONZE_OWNERSHIP_GOV_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 72)
    print("STAGE 17: 27-BANK LEADERSHIP, OWNERSHIP(CODE), BCQT 2024-2026 & 1% INGEST")
    print("=" * 72)

    lead_pq = GOLD_DIMENSIONS_DIR / "gold_leadership_directory.parquet"
    if not sync_sidecars_only:
        # 1. Ownership (with shareholder_code) + Leadership (ListCeo) + Insider Trades + Subsidiaries
        own_col = OwnershipCollector(timeout=15, delay=0.12)
        c_sh, c_ins, c_sub = own_col.collect_and_materialize(
            gold_facts_dir=GOLD_FACTS_DIR,
            symbols=ALL_BANKING_SYMBOLS,
            gold_dimensions_dir=GOLD_DIMENSIONS_DIR,
            bronze_dir=BRONZE_OWNERSHIP_GOV_DIR,
        )
        c_lead = len(pd.read_parquet(lead_pq)) if lead_pq.exists() else 0
        print(f"  [1/3] API Sync: {c_sh} ownership rows, {c_lead} leadership rows, {c_ins} insider trades, {c_sub} subsidiaries")
    else:
        print("  [1/3] Skipped API sync (--sync-sidecars-only)")

    # 2. Read known sha256 & source_urls from existing bronze_ir_filings_metadata.parquet (zero DuckDB lock)
    bronze_meta_pq = BRONZE_IR_FILINGS_PDF_DIR / "bronze_ir_filings_metadata.parquet"
    gold_filings_pq = GOLD_FACTS_DIR / "gold_fact_ir_filings.parquet"
    known_sha = set()
    known_urls = set()
    if bronze_meta_pq.exists():
        df_bm = pd.read_parquet(bronze_meta_pq)
        known_sha = {str(x).replace("sha256:", "").strip() for x in df_bm["dedup_key"].dropna()}
        known_urls = {str(u).split("?")[0].strip() for u in df_bm["source_url"].dropna()}
    print(f"  [2/3] Loaded {len(known_sha):,} known PDF SHA-256 hashes for deduplication.")

    if sync_sidecars_only:
        new_recs = _collect_unregistered_sidecars(BRONZE_IR_FILINGS_PDF_DIR, known_sha)
        print(f"  [3/3] Found {len(new_recs)} unregistered downloaded sidecars on disk.")
    else:
        gfc = GovernanceFilingCollector(timeout=20, delay=0.2)
        new_recs = gfc.download_missing_filings(
            symbols=ALL_BANKING_SYMBOLS,
            bronze_pdf_dir=BRONZE_IR_FILINGS_PDF_DIR,
            known_sha256=known_sha,
            known_source_urls=known_urls,
            max_pages=10,
            min_year=2024,
        )
        print(f"  [3/3] Downloaded {len(new_recs)} new BCQT / 1% PDF filings from CafeF Events (2024-2026).")

    if new_recs and bronze_meta_pq.exists():
        df_bm = pd.read_parquet(bronze_meta_pq)
        bronze_cols = list(df_bm.columns)
        new_bm_rows = [{col: r.get(col) for col in bronze_cols} for r in new_recs]
        df_bm_merged = pd.concat([df_bm, pd.DataFrame(new_bm_rows)], ignore_index=True).drop_duplicates(
            subset=["dedup_key"], keep="first"
        )
        df_bm_merged["published_date"] = pd.to_datetime(df_bm_merged["published_date"], errors="coerce").dt.date
        df_bm_merged["http_status"] = pd.to_numeric(df_bm_merged["http_status"], errors="coerce").fillna(200).astype("int32")
        for col_i64 in ("file_size_bytes", "page_count", "fiscal_year", "filing_year", "is_text_based"):
            df_bm_merged[col_i64] = pd.to_numeric(df_bm_merged[col_i64], errors="coerce").fillna(0).astype("int64")
        tmp_bm = bronze_meta_pq.with_suffix(".tmp.parquet")
        df_bm_merged.to_parquet(tmp_bm, index=False, compression="zstd")
        tmp_bm.replace(bronze_meta_pq)
        print(f"       Updated bronze_ir_filings_metadata.parquet -> {len(df_bm_merged):,} rows.")

    if new_recs and gold_filings_pq.exists():
        df_gf = pd.read_parquet(gold_filings_pq)
        gold_cols = list(df_gf.columns)
        from apps.data_pipelines.cli_02_ingest_bronze_core import (
            resolve_ir_published_date_with_source,
        )

        new_gf_rows = []
        for r in new_recs:
            row = {col: r.get(col) for col in gold_cols}
            row["file_id"] = r["ingestion_id"]
            row["symbol"] = r["ticker"]
            row["doc_type"] = "corporate_governance" if r.get("event_kind") == "CORPORATE_GOVERNANCE" else "shareholders_1pct"
            row["filing_category"] = r.get("event_kind") or "CORPORATE_GOVERNANCE"
            row["pages_processed"] = 0
            row["status"] = "DOWNLOADED"
            row["verification_status"] = "PENDING_EXTRACTION"
            row["updated_at"] = r["ingested_at"]
            pub_d, pub_src = resolve_ir_published_date_with_source(
                r.get("published_date"),
                str(r.get("source_url") or ""),
                str(r.get("original_filename") or r.get("file_name") or ""),
            )
            if "published_date" in gold_cols:
                row["published_date"] = pub_d
            if "published_date_source" in gold_cols:
                row["published_date_source"] = pub_src
            if "date_key" in gold_cols:
                row["date_key"] = int(pub_d.strftime("%Y%m%d")) if pub_d is not None else None
            new_gf_rows.append(row)
        df_gf_merged = pd.concat([df_gf, pd.DataFrame(new_gf_rows)], ignore_index=True).drop_duplicates(
            subset=["file_id"], keep="first"
        )
        if "published_date" in df_gf_merged.columns:
            df_gf_merged["published_date"] = pd.to_datetime(df_gf_merged["published_date"], errors="coerce").dt.date
        if "date_key" in df_gf_merged.columns:
            df_gf_merged["date_key"] = pd.to_numeric(df_gf_merged["date_key"], errors="coerce").astype("Int64")
        for col_i64 in ("fiscal_year", "total_pages", "pages_processed"):
            df_gf_merged[col_i64] = pd.to_numeric(df_gf_merged[col_i64], errors="coerce").fillna(0).astype("int64")
        tmp_gf = gold_filings_pq.with_suffix(".tmp.parquet")
        df_gf_merged.to_parquet(tmp_gf, index=False, compression="zstd")
        tmp_gf.replace(gold_filings_pq)
        print(f"       Updated gold_fact_ir_filings.parquet -> {len(df_gf_merged):,} rows.")

    # Refresh DuckDB tables/views safely matching existing object type
    con = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=False)
    try:
        for schema in ("bronze", "gold"):
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")
        existing_tables = {
            (r[0], r[1])
            for r in con.execute(
                "SELECT table_schema, table_name FROM information_schema.tables WHERE table_type = 'BASE TABLE'"
            ).fetchall()
        }
        targets = [
            ("gold", "leadership_directory", lead_pq),
            ("gold", "dim_ownership", GOLD_FACTS_DIR / "gold_dim_ownership.parquet"),
            ("gold", "fact_insider_trades", GOLD_FACTS_DIR / "gold_fact_insider_trades.parquet"),
            ("gold", "dim_subsidiaries", GOLD_FACTS_DIR / "gold_dim_subsidiaries.parquet"),
            ("bronze", "ir_filings_metadata", bronze_meta_pq),
            ("gold", "fact_ir_filings", gold_filings_pq),
        ]
        for sch, tbl, pq_path in targets:
            if not pq_path.exists():
                continue
            p_str = str(pq_path).replace("\\", "/")
            if (sch, tbl) in existing_tables:
                con.execute(f"CREATE OR REPLACE TABLE {sch}.{tbl} AS SELECT * FROM read_parquet('{p_str}');")
            else:
                con.execute(f"CREATE OR REPLACE VIEW {sch}.{tbl} AS SELECT * FROM read_parquet('{p_str}');")
    finally:
        con.close()
    print("[OK] Stage 17 ingestion & DuckDB view/table sync completed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sync-sidecars-only", action="store_true")
    args = parser.parse_args()
    run_ingest(sync_sidecars_only=args.sync_sidecars_only)
