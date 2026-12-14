"""Bộ kiểm thử TDD cho Overnight PDF & OCR Extraction Pipeline.

Tuân thủ nghiêm ngặt OVERNIGHT_PDF_OCR_PIPELINE_SPEC.md:
1. Fast-path text extraction (PyMuPDF) bỏ qua OCR khi tệp có text layer hợp lệ.
2. Targeted OCR Fallback (RapidOCR) kích hoạt khi trang scan dạng ảnh.
3. Bóc tách chỉ số nghiệp vụ: Ý kiến kiểm toán VSA, Big 4, Cổ tức, Kế hoạch Lợi nhuận.
4. Nhận diện thay đổi mẫu dấu và gắn cờ rủi ro chữ viết tay.
5. Bẫy phòng vệ tệp hỏng, tệp < 10KB, tệp mã hóa mật khẩu.
6. Checkpointing & Idempotency: Bỏ qua tệp đã có trạng thái SUCCESS trong SQLite.
"""

import os
import io
import fitz  # PyMuPDF
import pytest
import sqlite3
from typing import Dict, Any, List
from unittest.mock import MagicMock, patch

from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import (
    PdfExtractionEngine,
    FilingSectionParser,
    AuditOpinionType,
    PageExtractionResult,
    FilingSummaryResult,
    validate_pdf_preflight_gates
)
from src.layer2_silver_curation.filings_ocr.overnight_pdf_orchestrator import OvernightPdfOrchestrator


@pytest.fixture
def temp_db(tmp_path):
    db_file = tmp_path / "test_overnight_lakehouse.sqlite"
    return str(db_file)


@pytest.fixture
def sample_text_pdf(tmp_path):
    """Tạo một tệp PDF text-based thật bằng PyMuPDF có dung lượng > 10KB."""
    pdf_path = tmp_path / "BCTC_ANNUAL_VCB_2023.pdf"
    doc = fitz.open()
    
    # Trang 1: Bìa
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((50, 100), "NGAN HANG TMCP NGOAI THUONG VIET NAM (VIETCOMBANK)", fontsize=14)
    p1.insert_text((50, 130), "BAO CAO TAI CHINH HOP NHAT NAM 2023", fontsize=12)
    
    # Trang 2: Báo cáo kiểm toán độc lập của PwC
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((50, 100), "BÁO CÁO CỦA CÔNG TY KIỂM TOÁN ĐỘC LẬP", fontsize=14)
    p2.insert_text((50, 130), "Kính gửi: Các Cổ đông và Hội đồng Quản trị Ngân hàng TMCP Ngoại thương Việt Nam", fontsize=10)
    p2.insert_text((50, 160), "Công ty TNHH PwC (Việt Nam) đã tiến hành kiểm toán Báo cáo tài chính hợp nhất đính kèm...", fontsize=10)
    p2.insert_text((50, 200), "Ý kiến của kiểm toán viên:", fontsize=11)
    p2.insert_text((50, 230), "Theo ý kiến của chúng tôi, báo cáo tài chính hợp nhất đã phản ánh trung thực và hợp lý,", fontsize=10)
    p2.insert_text((50, 250), "trên các khía cạnh trọng yếu, tình hình tài chính hợp nhất của Ngân hàng tại ngày 31/12/2023.", fontsize=10)
    
    # Thêm padding để tệp vượt ngưỡng an toàn > 10KB
    doc.save(str(pdf_path))
    doc.close()
    with open(pdf_path, "ab") as f:
        f.write(b"\n% PADDING " + (b"A" * 15000))
    return str(pdf_path)


# =============================================================================
# TDD TEST 1: FAST-PATH TEXT EXTRACTION (Bypass OCR)
# =============================================================================
def test_fastpath_text_extraction_bypasses_ocr(sample_text_pdf):
    """Chứng minh tệp text-based được bóc tách tức thì bằng PyMuPDF mà không gọi RapidOCR."""
    engine = PdfExtractionEngine()
    
    # Giả lập mock OCR để xác minh OCR không bao giờ bị gọi
    with patch.object(engine, "_run_ocr_on_page", return_value=("", 0.0)) as mock_ocr:
        results = engine.extract_document(
            file_path=sample_text_pdf,
            file_id="vcb_2023_test",
            symbol="VCB",
            fiscal_year=2023,
            doc_type="financial_reports"
        )
        
        # Toàn bộ các trang đều có text layer >= 100 ký tự -> Không kích hoạt OCR
        mock_ocr.assert_not_called()
        assert len(results) > 0
        assert results[0].extraction_mode == "TEXT_FASTPATH"
        assert "NGOAI THUONG VIET NAM" in results[0].page_text
        assert "PwC" in results[1].page_text


# =============================================================================
# TDD TEST 2: SCANNED DOCUMENT OCR FALLBACK
# =============================================================================
def test_scanned_pdf_invokes_rapid_ocr_fallback(tmp_path):
    """Chứng minh trang scan (không có text) tự động kích hoạt RapidOCR fallback."""
    # Tạo 1 tệp PDF rỗng text (chỉ có hình ảnh hoặc trang trắng không có ký tự)
    scanned_path = tmp_path / "scanned_resolution.pdf"
    doc = fitz.open()
    p = doc.new_page(width=595, height=842)
    # Thêm hình vẽ/ảnh để file > 10KB nhưng không có font text
    p.draw_rect(fitz.Rect(50, 50, 500, 750), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))
    # Padding bytes
    for _ in range(6):
        p_extra = doc.new_page(width=595, height=842)
        p_extra.draw_rect(fitz.Rect(50, 50, 500, 750), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
    doc.save(str(scanned_path))
    doc.close()

    engine = PdfExtractionEngine()
    
    # Mock OCR trả về kết quả giả lập văn bản tiếng Việt
    mocked_ocr_text = "NGHỊ QUYẾT ĐẠI HỘI ĐỒNG CỔ ĐÔNG THƯỜNG NIÊN 2024: Thông qua chia cổ tức 15%"
    with patch.object(engine, "_run_ocr_on_page", return_value=(mocked_ocr_text, 0.95)) as mock_ocr:
        results = engine.extract_document(
            file_path=str(scanned_path),
            file_id="scanned_res_01",
            symbol="MBB",
            fiscal_year=2024,
            doc_type="agm_materials",
            max_pages_to_ocr=2
        )
        
        # OCR phải được gọi cho trang không có text
        assert mock_ocr.called
        assert results[0].extraction_mode == "RAPID_OCR"
        assert "NGHỊ QUYẾT" in results[0].page_text
        assert results[0].ocr_confidence_avg == 0.95


# =============================================================================
# TDD TEST 3: BUSINESS INFORMATION EXTRACTION (Regex & VSA Classifications)
# =============================================================================
def test_extract_audit_opinions_and_big4():
    """Kiểm thử nhận diện 4 chuẩn mực ý kiến kiểm toán VSA và đơn vị kiểm toán Big 4."""
    parser = FilingSectionParser()
    
    # 1. Unqualified + Big 4 (PwC)
    text_unqualified = (
        "CÔNG TY TNHH PWC (VIỆT NAM)\n"
        "Theo ý kiến của chúng tôi, Báo cáo tài chính đã phản ánh trung thực và hợp lý, "
        "trên các khía cạnh trọng yếu..."
    )
    opinion, snippet, auditor = parser.parse_audit_opinion_and_auditor(text_unqualified)
    assert opinion == AuditOpinionType.UNQUALIFIED
    assert auditor == "PwC"
    assert "trung thực và hợp lý" in snippet.lower()
    
    # 2. Qualified + Big 4 (EY)
    text_qualified = (
        "CÔNG TY TNHH ERNST & YOUNG VIỆT NAM\n"
        "Ý kiến kiểm toán ngoại trừ: Ngoại trừ ảnh hưởng của vấn đề phân loại nợ xấu tại Thuyết minh 12..."
    )
    opinion_q, _, auditor_ey = parser.parse_audit_opinion_and_auditor(text_qualified)
    assert opinion_q == AuditOpinionType.QUALIFIED
    assert auditor_ey == "Ernst & Young"

    # 3. Disclaimer + KPMG
    text_disclaimer = (
        "KPMG VIỆT NAM\n"
        "Do không thể thu thập đầy đủ bằng chứng kiểm toán thích hợp, chúng tôi từ chối đưa ra ý kiến..."
    )
    opinion_d, _, auditor_kpmg = parser.parse_audit_opinion_and_auditor(text_disclaimer)
    assert opinion_d == AuditOpinionType.DISCLAIMER
    assert auditor_kpmg == "KPMG"

    # 4. Adverse + Deloitte
    text_adverse = (
        "CÔNG TY TNHH DELOITTE VIỆT NAM\n"
        "Báo cáo tài chính không phản ánh trung thực và hợp lý, chúng tôi đưa ra ý kiến kiểm toán trái ngược..."
    )
    opinion_a, _, auditor_deloitte = parser.parse_audit_opinion_and_auditor(text_adverse)
    assert opinion_a == AuditOpinionType.ADVERSE
    assert auditor_deloitte == "Deloitte"


def test_extract_dividends_and_financial_targets():
    """Kiểm thử trích xuất tỷ lệ cổ tức tiền mặt, cổ phiếu và kế hoạch lợi nhuận."""
    parser = FilingSectionParser()
    
    text_agm = (
        "NGHỊ QUYẾT ĐHĐCĐ NĂM 2024:\n"
        "Điều 1: Kế hoạch kinh doanh năm 2024:\n"
        "- Lợi nhuận trước thuế: 42,000 tỷ đồng\n"
        "- Lợi nhuận sau thuế: 33,600 tỷ đồng\n"
        "Điều 2: Phương án phân phối lợi nhuận:\n"
        "- Chi trả cổ tức bằng tiền mặt với tỷ lệ 12.5%\n"
        "- Chi trả cổ tức bằng cổ phiếu với tỷ lệ 18.0% để tăng vốn điều lệ\n"
    )
    
    targets = parser.extract_business_metrics(text_agm)
    assert targets["dividend_cash_rate"] == 12.5
    assert targets["dividend_stock_rate"] == 18.0
    assert targets["profit_before_tax_target"] == 42000.0
    assert targets["profit_after_tax_target"] == 33600.0


def test_handwritten_form_and_seal_change_detection():
    """Kiểm thử phát hiện văn bản thay đổi mẫu con dấu và cảnh báo chữ viết tay."""
    parser = FilingSectionParser()
    
    # 1. Văn bản thông báo thay đổi mẫu dấu
    seal_doc_text = "CÔNG BỐ THÔNG TIN: Về việc thay đổi mẫu con dấu của Ngân hàng TMCP Quân đội kể từ ngày 01/06/2023."
    assert parser.detect_seal_change(seal_doc_text) is True
    
    # 2. Đơn từ nhiệm cá nhân có dấu hiệu chữ viết tay
    handwritten_snippet = "Đơn xin từ nhiệm thành viên Ban Kiểm soát: Tôi tên là Nguyễn Văn A, sinh ngày 12/03/1975..."
    is_hw = parser.detect_handwritten_risk(handwritten_snippet, avg_confidence=0.42)
    assert is_hw is True


# =============================================================================
# TDD TEST 4: PREFLIGHT SAFETY GATES & QUARANTINE
# =============================================================================
def test_preflight_safety_gates(tmp_path):
    """Kiểm thử các bẫy phòng vệ: tệp không tồn tại, tệp < 10KB, sai magic bytes, tệp khóa mật khẩu."""
    # 1. Tệp không tồn tại
    ok, reason = validate_pdf_preflight_gates("non_existent_file.pdf")
    assert ok is False
    assert reason == "FILE_NOT_FOUND"

    # 2. Tệp quá nhỏ (< 10 KB)
    tiny = tmp_path / "tiny.pdf"
    tiny.write_bytes(b"%PDF-1.4 sample content")
    ok, reason = validate_pdf_preflight_gates(str(tiny))
    assert ok is False
    assert "FILE_TOO_SMALL" in reason

    # 3. Tệp HTML giả dạng PDF
    fake = tmp_path / "error_403.pdf"
    fake.write_bytes(b"<html><body>403 Forbidden Access Denied</body></html>" + b" " * 12000)
    ok, reason = validate_pdf_preflight_gates(str(fake))
    assert ok is False
    assert "INVALID_MAGIC_BYTES" in reason


def test_encrypted_password_protected_pdf(tmp_path):
    """Kiểm thử tệp PDF bị khóa mật khẩu bảo vệ được nhận diện đúng."""
    locked_pdf = tmp_path / "locked.pdf"
    doc = fitz.open()
    p = doc.new_page(width=595, height=842)
    p.insert_text((50, 100), "Tài liệu bảo mật ngân hàng", fontsize=12)
    for _ in range(5):
        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((50, 100), "Dữ liệu đính kèm bí mật " * 40, fontsize=10)
    
    # Lưu với mã hóa mật khẩu
    perm = fitz.PDF_PERM_ACCESSIBILITY
    doc.save(str(locked_pdf), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret123", owner_pw="admin123", permissions=perm)
    doc.close()
    with open(locked_pdf, "ab") as f:
        f.write(b"\n% PADDING " + (b"A" * 15000))

    engine = PdfExtractionEngine()
    summary = engine.process_single_filing_safely(
        file_path=str(locked_pdf),
        meta={"file_id": "locked_01", "symbol": "TCB", "fiscal_year": 2023, "report_period": "ANNUAL", "doc_type": "financial_reports", "file_name": "locked.pdf"}
    )
    assert summary.status == "LOCKED_PASSWORD"


# =============================================================================
# TDD TEST 5: CHECKPOINTING & IDEMPOTENCY
# =============================================================================
def test_idempotent_checkpoint_skips_processed_files(temp_db, sample_text_pdf):
    """Kiểm thử cơ chế Checkpoint trong SQLite: Bỏ qua tệp đã có trạng thái SUCCESS."""
    orchestrator = OvernightPdfOrchestrator(db_path=temp_db)
    orchestrator.init_database_schema()

    meta = {
        "file_id": "vcb_2023_chk",
        "symbol": "VCB",
        "fiscal_year": 2023,
        "report_period": "ANNUAL",
        "doc_type": "financial_reports",
        "file_name": "BCTC_ANNUAL_VCB_2023.pdf",
        "file_path": sample_text_pdf,
        "is_text_based": 1
    }

    # Lần 1: Xử lý tệp
    res1 = orchestrator.process_filing(meta)
    assert res1.status == "SUCCESS"

    # Lần 2: Chạy lại cùng tệp -> Checkpoint phát hiện đã hoàn thành -> Bỏ qua
    res2 = orchestrator.process_filing(meta)
    assert res2.status == "SKIPPED_IDEMPOTENT"

    # Kiểm tra dữ liệu trong SQLite chỉ có duy nhất 1 bản ghi
    conn = sqlite3.connect(temp_db)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM silver_filing_summary WHERE file_id = 'vcb_2023_chk'")
    assert cur.fetchone()[0] == 1
    conn.close()


# =============================================================================
# TDD TEST 6: GPU EXECUTION PROVIDER CONFIGURATION
# =============================================================================
def test_configure_gpu_execution_provider():
    """Kiểm thử hàm cấu hình Execution Provider khóa cứng CPUExecutionProvider thành công."""
    from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import configure_gpu_execution_provider
    provider = configure_gpu_execution_provider()
    assert provider == "CPUExecutionProvider"


# =============================================================================
# TDD TEST 7: ORCHESTRATOR ALL SESSIONS (SESSION 0)
# =============================================================================
def test_orchestrator_all_sessions_option(temp_db):
    """Kiểm thử chức năng lấy danh sách toàn bộ kho tài liệu (session=0)."""
    conn = sqlite3.connect(temp_db)
    conn.execute("""
        CREATE TABLE filings_metadata (
            file_id TEXT PRIMARY KEY,
            symbol TEXT,
            fiscal_year INTEGER,
            report_period TEXT,
            report_type TEXT,
            file_name TEXT,
            file_size_bytes INTEGER,
            total_pages INTEGER,
            is_text_based INTEGER,
            filing_year INTEGER
        )
    """)
    for i in range(10):
        conn.execute("""
            INSERT INTO filings_metadata VALUES (?, 'ACB', 2023, 'ANNUAL', 'AUDITED', ?, 100000, 10, ?, 2023)
        """, (f"file_{i}", f"acb_{i}.pdf", 1 if i % 2 == 0 else 0))
    conn.commit()
    conn.close()

    orchestrator = OvernightPdfOrchestrator(db_path=temp_db)
    all_filings = orchestrator.get_session_filings(session=0, limit=5)
    assert len(all_filings) == 5
    assert all_filings[0]["file_id"] == "file_0"
