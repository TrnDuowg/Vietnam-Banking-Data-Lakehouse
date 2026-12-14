# -*- coding: utf-8 -*-
"""
test_stage3b_gemini_vision_curator.py
-------------------------------------
Unit tests for Pipeline Stage 3B: Gemini Vision Curator:
1. Multi-account key pool partitioning (2 Accounts / 2 Workers).
2. JSON Schema structure for Google Interactions API.
3. Thread-safe SQLite execution with Lock.
"""

import threading
import sqlite3
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.layer2_silver_curation.filings_ocr.gemini_vision_extractor import (
    GeminiKeyPool,
    GeminiVisionExtractor,
    ScannedDocumentExtractionSchema,
    ANTI_HALLUCINATION_SYSTEM_INSTRUCTION,
)
from src.layer2_silver_curation.filings_ocr.gemini_deep_curator import GeminiDeepCurator


def test_gemini_key_pool_split_by_account():
    dummy_keys = [f"KEY_{i}" for i in range(1, 11)]
    with patch.object(GeminiKeyPool, "_load_keys_from_env", return_value=dummy_keys):
        pools = GeminiKeyPool.create_split_pools(num_workers=2)
        assert len(pools) == 2
        # Account 1 has keys 1-5
        assert pools[0].keys == [f"KEY_{i}" for i in range(1, 6)]
        # Account 2 has keys 6-10
        assert pools[1].keys == [f"KEY_{i}" for i in range(6, 11)]

        # Verify round-robin within pool
        k1 = pools[0].get_next_key()
        k2 = pools[0].get_next_key()
        assert k1 == "KEY_1"
        assert k2 == "KEY_2"


def test_gemini_vision_extractor_schema_and_anti_recitation_prompt():
    extractor = GeminiVisionExtractor(api_keys=["KEY_TEST"])
    # Schema must be direct json schema without invalid wrapper
    schema = ScannedDocumentExtractionSchema.model_json_schema()
    assert schema["type"] == "object"
    assert "properties" in schema
    assert "document_title" in schema["properties"]
    assert "full_cleaned_text" in schema["properties"]

    # System instruction must include anti-recitation guidance
    assert "recitation" in ANTI_HALLUCINATION_SYSTEM_INSTRUCTION.lower() or "lặp lại văn bản" in ANTI_HALLUCINATION_SYSTEM_INSTRUCTION.lower()


def test_gemini_deep_curator_sqlite_thread_safety(tmp_path):
    test_db = tmp_path / "test_concurrency.sqlite"
    conn = sqlite3.connect(str(test_db))
    conn.execute("PRAGMA journal_mode = wal;")
    conn.execute("""
        CREATE TABLE silver_filing_summary (
            file_id TEXT PRIMARY KEY,
            symbol TEXT,
            fiscal_year INTEGER,
            report_period TEXT,
            doc_type TEXT,
            file_name TEXT,
            file_path TEXT,
            dividend_cash_rate REAL,
            dividend_stock_rate REAL,
            profit_before_tax_target REAL,
            executive_changes TEXT,
            total_pages INTEGER,
            pages_processed INTEGER,
            status TEXT,
            execution_duration_sec REAL,
            updated_at TEXT,
            verification_status TEXT,
            flag_reasons TEXT,
            manual_notes TEXT,
            filing_category TEXT
        );
    """)
    conn.execute("""
        CREATE TABLE silver_filing_extracted_content (
            file_id TEXT,
            page_number INTEGER,
            symbol TEXT,
            fiscal_year INTEGER,
            doc_type TEXT,
            extraction_mode TEXT,
            page_text TEXT,
            char_count INTEGER,
            ocr_confidence_avg REAL,
            processing_time_ms INTEGER,
            extracted_at TEXT
        );
    """)
    conn.commit()
    conn.close()

    curator = GeminiDeepCurator(
        db_path=test_db,
        api_keys=["DUMMY_KEY"],
        num_workers=2,
        enable_telegram=False
    )

    # Concurrently write 20 records across 4 threads
    errors = []

    def concurrent_writer(thread_id: int):
        try:
            for i in range(5):
                candidate = {
                    "file_id": f"id_{thread_id}_{i}",
                    "symbol": "VCB",
                    "fiscal_year": 2024,
                    "report_period": "FY",
                    "doc_type": "AGM_RESOLUTION",
                    "file_name": f"vcb_{thread_id}_{i}.pdf",
                    "file_path": "/fake/path.pdf",
                    "total_pages": 12
                }
                dummy_result = MagicMock()
                dummy_result.document_title = "Title"
                dummy_result.issuing_bank_name = "VCB"
                dummy_result.resolution_number = "01"
                dummy_result.resolution_date = "2024-04-20"
                dummy_result.financial_targets = []
                dummy_result.governance_items = []
                dummy_result.tables_markdown = []
                dummy_result.full_cleaned_text = "Cleaned text"
                dummy_result.audit_flag = "VERIFIED_CLEAR"
                dummy_result.audit_notes = "OK"
                dummy_result.unclear_or_blurred_sections = []

                curator.sync_to_lakehouse(candidate, Path("/fake/path.pdf"), dummy_result, 1.5)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=concurrent_writer, args=(t,)) for t in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(errors) == 0, f"Thread errors encountered: {errors}"

    # Verify counts
    check_conn = sqlite3.connect(str(test_db))
    c = check_conn.cursor()
    c.execute("SELECT COUNT(*) FROM silver_filing_summary")
    assert c.fetchone()[0] == 20
    c.execute("SELECT COUNT(*) FROM silver_filing_extracted_content")
    assert c.fetchone()[0] == 20
    check_conn.close()


def test_gemini_deep_curator_get_candidates_filter(tmp_path):
    """Kiểm tra get_candidates loại trừ chính xác file FAILED trong normal pass và chỉ lấy FAILED khi failed_only=True."""
    test_db = tmp_path / "test_candidates.sqlite"
    conn = sqlite3.connect(str(test_db))
    conn.execute("""
        CREATE TABLE filings_metadata (
            file_id TEXT PRIMARY KEY,
            symbol TEXT,
            fiscal_year INTEGER,
            report_period TEXT,
            report_type TEXT,
            file_name TEXT,
            file_path TEXT,
            total_pages INTEGER,
            is_text_based INTEGER
        )
    """)
    conn.execute("""
        CREATE TABLE silver_filing_summary (
            file_id TEXT PRIMARY KEY,
            symbol TEXT,
            total_pages INTEGER,
            pages_processed INTEGER,
            status TEXT,
            verification_status TEXT
        )
    """)

    # Setup 4 scenarios:
    # 1. Clean pending file (not in silver_filing_summary)
    conn.execute("INSERT INTO filings_metadata VALUES ('f1', 'TCB', 2024, 'FY', 'AGM_RESOLUTION', 'tcb.pdf', 'p1', 15, 0)")

    # 2. Completed file (VERIFIED_CLEAR)
    conn.execute("INSERT INTO filings_metadata VALUES ('f2', 'VCB', 2024, 'FY', 'AGM_RESOLUTION', 'vcb.pdf', 'p2', 12, 0)")
    conn.execute("INSERT INTO silver_filing_summary VALUES ('f2', 'VCB', 12, 12, 'SUCCESS', 'VERIFIED_CLEAR')")

    # 3. Flagged file (FLAGGED_HUMAN_REVIEW)
    conn.execute("INSERT INTO filings_metadata VALUES ('f3', 'MBB', 2024, 'FY', 'AGM_RESOLUTION', 'mbb.pdf', 'p3', 14, 0)")
    conn.execute("INSERT INTO silver_filing_summary VALUES ('f3', 'MBB', 14, 14, 'SUCCESS', 'FLAGGED_HUMAN_REVIEW')")

    # 4. Failed file (status FAILED)
    conn.execute("INSERT INTO filings_metadata VALUES ('f4', 'LPB', 2024, 'FY', 'AGM_RESOLUTION', 'lpb.pdf', 'p4', 11, 0)")
    conn.execute("INSERT INTO silver_filing_summary VALUES ('f4', 'LPB', 11, 11, 'FAILED', 'FAILED')")

    conn.commit()
    conn.close()

    curator = GeminiDeepCurator(db_path=test_db, api_keys=["DUMMY_KEY"], num_workers=1)

    # Normal pass: Should ONLY return f1 (clean pending). f2 & f3 are completed, f4 is failed.
    normal_candidates = curator.get_candidates(min_pages=11, failed_only=False)
    assert len(normal_candidates) == 1
    assert normal_candidates[0]["file_id"] == "f1"

    # Failed pass: Should ONLY return f4
    failed_candidates = curator.get_candidates(min_pages=11, failed_only=True)
    assert len(failed_candidates) == 1
    assert failed_candidates[0]["file_id"] == "f4"

