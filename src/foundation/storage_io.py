"""
src/foundation/storage_io.py
============================
Centralized Storage I/O Utilities for the 5-Zone Banking Data Lakehouse:
- ZSTD Parquet export/read helpers
- State, Backup, CSV Export & Seed Filing consolidation into canonical Lakehouse zones
- Zero-Space NTFS Hardlinking of 21.39 GB IR PDF filings & JSON sidecars into `data/02_bronze_raw/ir_filings_pdf/`
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import duckdb
import pandas as pd

from config.paths import (
    BRONZE_IR_FILINGS_PDF_DIR,
    CATALOG_AUDIT_REPORTS_DIR,
    CATALOG_BACKUPS_DIR,
    CATALOG_CHECKPOINTS_DIR,
    CATALOG_CSV_EXPORTS_DIR,
    CATALOG_OPERATIONAL_DB_DIR,
    GOLD_FEATURE_STORE_DIR,
    LAKEHOUSE_DATA_ROOT,
    LANDING_INCOMING_FILINGS,
    LEGACY_BRONZE_DIR,
    LEGACY_GOLD_SERVING_DIR,
    SQLITE_OPERATIONAL_PATH,
    ensure_lakehouse_directories,
)


def sync_catalog_and_state_artifacts() -> Dict[str, str]:
    """Consolidate operational state JSONs, audit reports, backups, CSV exports, and seed filings into canonical zones."""
    ensure_lakehouse_directories()
    synced: Dict[str, str] = {}

    checkpoint_files = (
        "ingestion_progress.json",
        "ingestion_state.json",
        "ingestion_state_news.json",
        "scale_crawler_state.json",
    )
    for fname in checkpoint_files:
        src = LAKEHOUSE_DATA_ROOT / fname
        dst = CATALOG_CHECKPOINTS_DIR / fname
        if src.exists():
            shutil.copy2(src, dst)
            synced[fname] = str(dst)

    audit_file = "filings_storage_audit_report.json"
    src_audit = LAKEHOUSE_DATA_ROOT / audit_file
    dst_audit = CATALOG_AUDIT_REPORTS_DIR / audit_file
    if src_audit.exists():
        shutil.copy2(src_audit, dst_audit)
        synced[audit_file] = str(dst_audit)

    # Consolidate legacy data/backups/* -> data/_catalog_and_state/backups/
    legacy_backups = LAKEHOUSE_DATA_ROOT / "backups"
    if legacy_backups.exists():
        for f in legacy_backups.iterdir():
            if f.is_file():
                dst = CATALOG_BACKUPS_DIR / f.name
                if not dst.exists():
                    try:
                        os.link(f, dst)
                    except OSError:
                        shutil.copy2(f, dst)
                synced[f.name] = str(dst)

    # Consolidate legacy data/csv_samples/* -> data/_catalog_and_state/csv_exports/
    legacy_csv = LAKEHOUSE_DATA_ROOT / "csv_samples"
    if legacy_csv.exists():
        for f in legacy_csv.iterdir():
            if f.is_file():
                dst = CATALOG_CSV_EXPORTS_DIR / f.name
                if not dst.exists():
                    shutil.copy2(f, dst)
                synced[f.name] = str(dst)

    # Consolidate legacy data/real_seed_filings/* -> data/00_landing_zone/incoming_filings/
    legacy_seeds = LAKEHOUSE_DATA_ROOT / "real_seed_filings"
    if legacy_seeds.exists():
        for f in legacy_seeds.iterdir():
            if f.is_file() and " - Copy" not in f.name:
                dst = LANDING_INCOMING_FILINGS / f.name
                if not dst.exists():
                    try:
                        os.link(f, dst)
                    except OSError:
                        shutil.copy2(f, dst)
                synced[f.name] = str(dst)

    # Consolidate legacy data/gold_serving/timeframe=* -> data/04_gold_analytical/quant_feature_store/timeframe=*
    if LEGACY_GOLD_SERVING_DIR.exists():
        for tf_dir in LEGACY_GOLD_SERVING_DIR.iterdir():
            if tf_dir.is_dir() and tf_dir.name.startswith("timeframe="):
                for root, _, files in os.walk(tf_dir):
                    rel = Path(root).relative_to(LEGACY_GOLD_SERVING_DIR)
                    target_dir = GOLD_FEATURE_STORE_DIR / rel
                    target_dir.mkdir(parents=True, exist_ok=True)
                    for fname in files:
                        src_f = Path(root) / fname
                        dst_f = target_dir / fname
                        if not dst_f.exists():
                            try:
                                os.link(src_f, dst_f)
                            except OSError:
                                shutil.copy2(src_f, dst_f)

    # Consolidate filings_metadata.db into _catalog_and_state/operational_db/
    filings_db = LEGACY_BRONZE_DIR / "filings" / "filings_metadata.db"
    if filings_db.exists():
        dst_fdb = CATALOG_OPERATIONAL_DB_DIR / "filings_metadata.db"
        if not dst_fdb.exists():
            shutil.copy2(filings_db, dst_fdb)
        synced["filings_metadata.db"] = str(dst_fdb)

    return synced


def _win_long_path(path: Path) -> str:
    """Return Windows extended-length path (`\\\\?\\`) to prevent MAX_PATH (260-char) WinError 3."""
    s = os.path.abspath(str(path))
    if os.name == "nt" and not s.startswith("\\\\?\\"):
        return "\\\\?\\" + s
    return s


def hardlink_bronze_ir_filings(max_files: Optional[int] = None) -> Dict[str, int]:
    """Create NTFS hardlinks for all 12,176 PDF filings (21.39 GB) and 12,171 JSON sidecars
    from `data/bronze/filings/` to `data/02_bronze_raw/ir_filings_pdf/`."""
    ensure_lakehouse_directories()
    src_root = LEGACY_BRONZE_DIR / "filings"
    if not src_root.exists():
        return {"pdf_linked": 0, "json_linked": 0, "total_linked": 0}

    pdf_linked = 0
    json_linked = 0
    total_linked = 0

    for root, _, files in os.walk(_win_long_path(src_root)):
        clean_root = Path(root[4:] if root.startswith("\\\\?\\") else root)
        rel_dir = clean_root.relative_to(src_root.resolve())
        target_dir = BRONZE_IR_FILINGS_PDF_DIR / rel_dir
        os.makedirs(_win_long_path(target_dir), exist_ok=True)
        for fname in files:
            is_pdf = fname.lower().endswith(".pdf")
            is_json = fname.lower().endswith(".json")
            if not (is_pdf or is_json):
                continue
            src_lp = _win_long_path(clean_root / fname)
            dst_lp = _win_long_path(target_dir / fname)
            if not os.path.exists(dst_lp):
                try:
                    os.link(src_lp, dst_lp)
                except OSError:
                    shutil.copy2(src_lp, dst_lp)
            if is_pdf:
                pdf_linked += 1
            elif is_json:
                json_linked += 1
            total_linked += 1
            if max_files is not None and total_linked >= max_files:
                return {"pdf_linked": pdf_linked, "json_linked": json_linked, "total_linked": total_linked}

    return {"pdf_linked": pdf_linked, "json_linked": json_linked, "total_linked": total_linked}


def _sql_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _sql_path(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "''")


def coerce_temporal_cols(
    df: pd.DataFrame,
    date_cols: Sequence[str] = (),
    ts_cols: Sequence[str] = (),
) -> pd.DataFrame:
    """Normalize mixed date/timestamp columns to Python `date` (nullable) and naive `datetime64`."""
    for col in date_cols:
        if col in df.columns:
            parsed = pd.to_datetime(df[col], errors="coerce")
            df[col] = parsed.dt.date.where(parsed.notna(), None)
    for col in ts_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


def upsert_parquet_out_of_core(
    path: Path,
    new_rows: Sequence[Dict[str, Any]],
    pk_cols: Sequence[str],
    *,
    date_cols: Sequence[str] = (),
    ts_cols: Sequence[str] = (),
    memory_limit: str = "768MB",
) -> int:
    """Out-of-core DuckDB Parquet upsert preserving target column order and date/timestamp types.

    Avoids loading large historical Parquet files into Pandas memory; deduplicates on `pk_cols`
    keeping incoming rows on collision, and replaces the target file atomically with ZSTD.
    """
    target = Path(path)
    if not new_rows:
        return 0

    con = duckdb.connect(":memory:")
    try:
        duck_tmp = Path(tempfile.gettempdir()) / "duckdb_tmp"
        duck_tmp.mkdir(parents=True, exist_ok=True)
        con.execute(f"SET temp_directory = '{_sql_path(duck_tmp)}';")
        con.execute(f"SET memory_limit = '{memory_limit}';")
        con.execute("SET threads = 1;")
        con.execute("SET preserve_insertion_order = false;")

        esc = _sql_path(target)
        existing_cols: List[str] = [
            str(r[0]) for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{esc}')").fetchall()
        ]
        existing_rows = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{esc}')").fetchall()[0][0])

        new_df = pd.DataFrame(list(new_rows))
        for col in existing_cols:
            if col not in new_df.columns:
                new_df[col] = None
        new_df = coerce_temporal_cols(new_df[existing_cols].copy(), date_cols=date_cols, ts_cols=ts_cols)
        date_set, ts_set = set(date_cols), set(ts_cols)
        valid_pks = [c for c in pk_cols if c in new_df.columns]
        if valid_pks:
            new_df = new_df.drop_duplicates(subset=valid_pks, keep="last").reset_index(drop=True)

        con.register("_new_batch", new_df)

        def _proj(col: str) -> str:
            ident = _sql_ident(col)
            if col in date_set:
                return f"TRY_CAST({ident} AS DATE) AS {ident}"
            if col in ts_set:
                return f"TRY_CAST({ident} AS TIMESTAMP) AS {ident}"
            return ident

        proj_sql = ", ".join(_proj(c) for c in existing_cols)
        tmp = target.with_suffix(".tmp.parquet")
        tmp_esc = _sql_path(tmp)

        if existing_rows == 0 or not valid_pks:
            query = f"SELECT {proj_sql} FROM _new_batch"
        else:
            anti_pred = " AND ".join(
                f"CAST(e.{_sql_ident(k)} AS VARCHAR) IS NOT DISTINCT FROM CAST(n.{_sql_ident(k)} AS VARCHAR)"
                for k in valid_pks
            )
            e_proj_sql = ", ".join(
                f"TRY_CAST(e.{_sql_ident(c)} AS DATE) AS {_sql_ident(c)}" if c in date_set
                else (f"TRY_CAST(e.{_sql_ident(c)} AS TIMESTAMP) AS {_sql_ident(c)}" if c in ts_set else f"e.{_sql_ident(c)}")
                for c in existing_cols
            )
            query = (
                f"SELECT {e_proj_sql} FROM read_parquet('{esc}') e "
                f"WHERE NOT EXISTS (SELECT 1 FROM _new_batch n WHERE {anti_pred}) "
                f"UNION ALL "
                f"SELECT {proj_sql} FROM _new_batch"
            )

        con.execute(f"COPY ({query}) TO '{tmp_esc}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 5000)")
        tmp.replace(target)
        return int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{_sql_path(target)}')").fetchall()[0][0])
    finally:
        con.close()


def load_news_dedup_state(
    silver_pq: Path,
    gold_pq: Path,
    quar_pq: Path,
    normalize_title_fn: Callable[[str], str],
    *,
    memory_limit: str = "512MB",
) -> Tuple[Set[str], Set[str], int, int]:
    """Read only lightweight ID/title/count metadata from news Parquet files via DuckDB out-of-core."""
    con = duckdb.connect(":memory:")
    try:
        duck_tmp = Path(tempfile.gettempdir()) / "duckdb_tmp"
        duck_tmp.mkdir(parents=True, exist_ok=True)
        con.execute(
            f"SET temp_directory = '{_sql_path(duck_tmp)}'; "
            f"SET memory_limit = '{memory_limit}'; SET threads = 2; SET preserve_insertion_order = false;"
        )
        s_pq, g_pq, q_pq = _sql_path(silver_pq), _sql_path(gold_pq), _sql_path(quar_pq)
        seen_ids = {
            str(r[0])
            for r in con.execute(
                f"SELECT DISTINCT CAST(article_id AS VARCHAR) FROM read_parquet('{s_pq}') "
                f"UNION SELECT DISTINCT CAST(article_id AS VARCHAR) FROM read_parquet('{q_pq}')"
            ).fetchall()
            if r[0] is not None
        }
        seen_titles = {
            tk
            for (t,) in con.execute(f"SELECT DISTINCT CAST(title AS VARCHAR) FROM read_parquet('{s_pq}')").fetchall()
            if t is not None and (tk := normalize_title_fn(str(t)))
        }
        old_gold_len = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{g_pq}')").fetchall()[0][0])
        old_quar_len = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{q_pq}')").fetchall()[0][0])
        return seen_ids, seen_titles, old_gold_len, old_quar_len
    finally:
        con.close()

