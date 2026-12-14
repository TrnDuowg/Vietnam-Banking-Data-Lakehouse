"""
src/foundation/unstructured_manifest_generator.py
=================================================
Generates Sidecar Metadata Manifests (.meta.json) for Unstructured Banking Filings.
Follows SPEC-GOV-2026-LAKEHOUSE without moving or deleting physical PDF files in 02_bronze_raw.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import duckdb
from config.paths import (
    BRONZE_IR_FILINGS_PDF_DIR,
    UNSTRUCTURED_MANIFESTS_DIR,
)


def generate_unstructured_filing_manifests(limit: Optional[int] = None) -> int:
    """Generate .meta.json sidecar files in storage/unstructured/manifests/filings_pdf/."""
    metadata_parquet = BRONZE_IR_FILINGS_PDF_DIR / "bronze_ir_filings_metadata.parquet"
    if not metadata_parquet.exists():
        print(f"Error: {metadata_parquet} does not exist.")
        return 0

    base_manifest_dir = UNSTRUCTURED_MANIFESTS_DIR / "filings_pdf"
    base_manifest_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()
    try:
        limit_clause = f"LIMIT {int(limit)}" if limit else ""
        query = f"""
            SELECT 
                ingestion_id,
                ticker,
                fiscal_year,
                report_period,
                announcement_title,
                original_filename,
                file_size_bytes,
                page_count,
                sha256_checksum,
                checksum_md5,
                source_name,
                source_url,
                ingested_at,
                raw_storage_path,
                is_text_based
            FROM read_parquet('{metadata_parquet.as_posix()}')
            {limit_clause};
        """
        records = con.execute(query).fetchall()
    finally:
        con.close()

    count = 0
    for r in records:
        ingestion_id = r[0]
        ticker = r[1] or "UNKNOWN"
        fiscal_year = str(r[2] or "UNKNOWN_YEAR")
        report_period = r[3] or "ANNUAL"
        title = r[4] or ""
        original_filename = r[5] or f"{ingestion_id}.pdf"
        file_size = r[6] or 0
        page_count = r[7] or 0
        sha256 = r[8] or ""
        checksum_md5 = r[9] or ""
        source_name = r[10] or "HOSE"
        source_url = r[11] or ""
        ingested_at = r[12] or ""
        raw_storage_path = r[13] or ""
        is_text_based = bool(r[14])

        target_dir = base_manifest_dir / f"symbol={ticker}" / f"year={fiscal_year}"
        target_dir.mkdir(parents=True, exist_ok=True)

        manifest_data = {
            "document_id": ingestion_id,
            "ticker": ticker,
            "fiscal_year": fiscal_year,
            "fiscal_period": report_period,
            "announcement_title": title,
            "original_filename": original_filename,
            "sha256": sha256,
            "checksum_md5": checksum_md5,
            "file_size_bytes": file_size,
            "page_count": page_count,
            "is_text_based": is_text_based,
            "source_name": source_name,
            "source_url": source_url,
            "ingested_at": ingested_at,
            "ingested_by": "filing_manifest_generator_v2",
            "physical_blob_uri": raw_storage_path,
            "storage_class": "STANDARD_BLOB",
            "ocr_status": "READY_FOR_OCR" if not is_text_based else "TEXT_EMBEDDED",
        }

        # Use ingestion_id as filename to strictly avoid Windows MAX_PATH (>260 chars) limit
        sidecar_file = target_dir / f"{ingestion_id}.meta.json"
        
        with open(sidecar_file, "w", encoding="utf-8") as f:
            json.dump(manifest_data, f, ensure_ascii=False, indent=2)
        count += 1

    print(f"Generated {count} unstructured filing manifests in {base_manifest_dir}")
    return count


if __name__ == "__main__":
    generate_unstructured_filing_manifests(limit=500)
