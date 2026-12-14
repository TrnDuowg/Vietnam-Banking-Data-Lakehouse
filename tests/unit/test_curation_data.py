"""Unit tests for Human-in-the-Loop Curation Data Service."""

import os
import sqlite3
import pytest
from src.serving.components.curation_data import (
    load_curation_queue_stats,
    load_curation_queue,
    load_filing_pages_text
)


@pytest.fixture
def test_curation_db(tmp_path):
    """Tạo database SQLite tạm với schema silver_filing_summary & silver_filing_extracted_content."""
    db_path = str(tmp_path / "test_curation.sqlite")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE silver_filing_summary (
            file_id TEXT PRIMARY KEY,
            symbol TEXT,
            fiscal_year INTEGER,
            report_period TEXT,
            doc_type TEXT,
            file_name TEXT,
            file_path TEXT,
            auditor_name TEXT,
            audit_opinion_type TEXT,
            audit_opinion_snippet TEXT,
            dividend_cash_rate REAL,
            dividend_stock_rate REAL,
            profit_before_tax_target REAL,
            profit_after_tax_target REAL,
            executive_changes TEXT,
            has_seal_change INTEGER,
            is_handwritten_risk INTEGER,
            total_pages INTEGER,
            pages_processed INTEGER,
            status TEXT,
            error_message TEXT,
            execution_duration_sec REAL,
            updated_at TEXT,
            verification_status TEXT DEFAULT 'AUTO_VERIFIED',
            flag_reasons TEXT,
            is_manually_overridden INTEGER DEFAULT 0,
            raw_profit_before_tax_target REAL,
            raw_dividend_cash_rate REAL,
            evidence_page_ref TEXT,
            manual_notes TEXT,
            overridden_at TEXT,
            overridden_by TEXT,
            filing_category TEXT DEFAULT 'OTHER'
        )
    """)

    cur.execute("""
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
            processing_time_ms REAL,
            extracted_at TEXT,
            PRIMARY KEY (file_id, page_number)
        )
    """)

    # Thêm dữ liệu mẫu
    cur.execute("""
        INSERT INTO silver_filing_summary (
            file_id, symbol, fiscal_year, doc_type, file_name, file_path,
            profit_before_tax_target, dividend_cash_rate, verification_status,
            flag_reasons, is_manually_overridden, raw_profit_before_tax_target, raw_dividend_cash_rate,
            filing_category
        ) VALUES
        ('file_001', 'VCB', 2023, 'AGM_RESOLUTION', 'vcb_nq_2023.pdf', 'F:/DA2/vcb.pdf', 43000.0, 18.5, 'AUTO_VERIFIED', NULL, 0, 43000.0, 18.5, 'RESOLUTION'),
        ('file_002', 'BID', 2022, 'AGM_RESOLUTION', 'bid_nq_2022.pdf', 'F:/DA2/bid.pdf', 300000.0, 15.0, 'NEEDS_REVIEW', '["TARGET_OUT_OF_BOUNDS"]', 0, 300000.0, 15.0, 'RESOLUTION'),
        ('file_003', 'CTG', 2021, 'AGM_RESOLUTION', 'ctg_nq_2021.pdf', 'F:/DA2/ctg.pdf', 25000.0, 10.0, 'MANUALLY_OVERRIDDEN', '["TARGET_OUT_OF_BOUNDS"]', 1, 350000.0, 10.0, 'RESOLUTION')
    """)

    cur.execute("""
        INSERT INTO silver_filing_extracted_content (
            file_id, page_number, symbol, fiscal_year, doc_type, extraction_mode, page_text, char_count, ocr_confidence_avg, processing_time_ms, extracted_at
        ) VALUES
        ('file_002', 1, 'BID', 2022, 'AGM_RESOLUTION', 'RAPID_OCR', 'NGHI QUYET DHDCD NAMT 2022...', 120, 0.88, 450.0, '2026-10-15T00:00:00Z'),
        ('file_002', 2, 'BID', 2022, 'AGM_RESOLUTION', 'RAPID_OCR', 'Ke hoach loi nhuan truoc thue: 300.000 ty', 150, 0.75, 480.0, '2026-10-15T00:00:00Z')
    """)

    conn.commit()
    conn.close()
    return db_path


def test_load_curation_queue_stats(test_curation_db):
    """Kiểm tra thống kê các trạng thái hồ sơ trong hàng đợi."""
    stats = load_curation_queue_stats(test_curation_db)
    assert stats["total"] == 3
    assert stats["AUTO_VERIFIED"] == 1
    assert stats["NEEDS_REVIEW"] == 1
    assert stats["MANUALLY_OVERRIDDEN"] == 1
    assert stats["REJECTED"] == 0


def test_load_curation_queue_filtering(test_curation_db):
    """Kiểm tra truy vấn lọc theo trạng thái và mã ngân hàng."""
    # Lọc NEEDS_REVIEW
    df_review = load_curation_queue(test_curation_db, status="NEEDS_REVIEW")
    assert len(df_review) == 1
    assert df_review.iloc[0]["file_id"] == "file_002"
    assert "TARGET_OUT_OF_BOUNDS" in df_review.iloc[0]["flag_reasons"]

    # Lọc theo mã symbol
    df_vcb = load_curation_queue(test_curation_db, symbol="VCB")
    assert len(df_vcb) == 1
    assert df_vcb.iloc[0]["file_id"] == "file_001"


def test_load_filing_pages_text(test_curation_db):
    """Kiểm tra nạp nội dung từng trang OCR của hồ sơ."""
    pages = load_filing_pages_text(test_curation_db, "file_002")
    assert len(pages) == 2
    assert pages[0]["page_number"] == 1
    assert "NGHI QUYET" in pages[0]["page_text"]
    assert pages[1]["page_number"] == 2
    assert "Ke hoach loi nhuan" in pages[1]["page_text"]


def test_classify_filing_category():
    """Kiểm tra phân loại tệp thành 3 nhóm phục vụ lọc trên UI."""
    from src.serving.components.curation_data import classify_filing_category

    # 1. Nghị quyết ĐHĐCĐ thực thụ
    assert classify_filing_category("ABB_2025_AGM_RESOLUTION_abb-nghi-quyet-ai-hoi-dong-co-dong-.pdf") == "RESOLUTION"
    assert classify_filing_category("VCB_2020_AGM_RESOLUTION_VCB_NQDHDCD_2020.pdf") == "RESOLUTION"

    # 2. Thông báo thủ tục hành chính
    assert classify_filing_category("CTG_2015_AGM_RESOLUTION_ctg-thong-bao-duong-link-tai-lieu-h.pdf") == "PROCEDURAL"
    assert classify_filing_category("STB_2015_AGM_RESOLUTION_stb-thong-bao-tam-hoan-to-chuc-dhdc.pdf") == "PROCEDURAL"
    assert classify_filing_category("ABB_2024_AGM_RESOLUTION_abb-thong-bao-ngay-dang-ky-cuoi-cun.pdf") == "PROCEDURAL"

    # 3. Tài liệu họp phụ trợ
    assert classify_filing_category("ABB_2024_AGM_RESOLUTION_abb-tai-lieu-hop-ai-hoi-dong-co-don.pdf") == "MATERIALS"
    assert classify_filing_category("MBB_2023_AGM_RESOLUTION_mbb-to-trinh-dhdcd-2023.pdf") == "MATERIALS"

    # 4. Deep text inspection (Cấp 1: Phát hiện Nghị quyết dù tên tệp là tai-lieu-hop hoặc scan cũ)
    sample_text_res = "CONG HOA XA HOI CHU NGHIA VIET NAM\nNGHI QUYET DAI HOI DONG CO DONG THUONG NIEN 2024\nDieu 1..."
    assert classify_filing_category("ACB_2011_scan_01.pdf", sample_text=sample_text_res) == "RESOLUTION"

    sample_en_res = "ABBANK\nRESOLUTION OF THE GENERAL MEETING OF SHAREHOLDERS\nArticle 1: Approve 2024 targets..."
    assert classify_filing_category("abb-tai-lieu-hop-01.pdf", sample_text=sample_en_res) == "RESOLUTION"

    sample_proc = "THONG BAO\nVe viec to chuc Dai hoi dong co dong thuong nien nam 2023..."
    assert classify_filing_category("generic_file.pdf", sample_text=sample_proc) == "PROCEDURAL"


def test_batch_approve_procedural_notices(test_curation_db):
    """Kiểm tra duyệt hàng loạt thông báo thủ tục chuyển sang AUTO_VERIFIED."""
    from src.serving.components.curation_data import batch_approve_procedural_notices, load_curation_queue_stats

    # Thêm 2 hồ sơ thông báo thủ tục bị cắm cờ
    conn = sqlite3.connect(test_curation_db)
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO silver_filing_summary (
            file_id, symbol, fiscal_year, doc_type, file_name, file_path,
            verification_status, flag_reasons, is_manually_overridden, filing_category
        ) VALUES 
        ('file_proc_1', 'VCB', 2015, 'AGM_RESOLUTION', 'vcb-thong-bao-duong-link.pdf', 'path1', 'NEEDS_REVIEW', '["MISSING_TARGET_AGM"]', 0, 'PROCEDURAL'),
        ('file_proc_2', 'STB', 2015, 'AGM_RESOLUTION', 'stb-thong-bao-tam-hoan.pdf', 'path2', 'NEEDS_REVIEW', '["MISSING_TARGET_AGM"]', 0, 'PROCEDURAL')
    """)
    conn.commit()
    conn.close()

    # Thực hiện duyệt hàng loạt
    approved_count = batch_approve_procedural_notices(test_curation_db, operator_name="admin_test")
    assert approved_count == 2

    # Kiểm tra lại stats: 2 hồ sơ thủ tục phải chuyển thành AUTO_VERIFIED
    stats = load_curation_queue_stats(test_curation_db)
    assert stats["AUTO_VERIFIED"] == 3  # 1 ban đầu + 2 thông báo
    assert stats["NEEDS_REVIEW"] == 1   # file_002 (BID out of bounds) vẫn còn nguyên


def test_count_curation_queue_and_pagination(test_curation_db):
    """Kiểm tra đếm tổng số bản ghi và phân trang limit / offset."""
    from src.serving.components.curation_data import count_curation_queue, load_curation_queue

    # 1. Đếm tất cả
    total_all = count_curation_queue(test_curation_db, status="TẤT CẢ")
    assert total_all == 3

    # 2. Đếm theo status
    cnt_review = count_curation_queue(test_curation_db, status="NEEDS_REVIEW")
    assert cnt_review == 1

    # 3. Đếm theo symbol
    cnt_vcb = count_curation_queue(test_curation_db, symbol="VCB")
    assert cnt_vcb == 1

    # 4. Phân trang limit=1, offset=0
    df_page1 = load_curation_queue(test_curation_db, status="TẤT CẢ", limit=1, offset=0)
    assert len(df_page1) == 1

    # Phân trang limit=1, offset=1
    df_page2 = load_curation_queue(test_curation_db, status="TẤT CẢ", limit=1, offset=1)
    assert len(df_page2) == 1
    assert df_page1.iloc[0]["file_id"] != df_page2.iloc[0]["file_id"]

