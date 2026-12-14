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
from pathlib import Path
from typing import Dict, Optional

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

