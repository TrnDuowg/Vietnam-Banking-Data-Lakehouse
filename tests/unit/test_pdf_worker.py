"""Bộ kiểm thử đơn vị cho Standalone PDF Ingest Worker (TASK-HYB-03).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1:
1. Nhận diện chuẩn mực 4 nhóm ý kiến kiểm toán VSA (UNQUALIFIED, QUALIFIED, DISCLAIMER, ADVERSE).
2. Nhận diện các đơn vị kiểm toán hàng đầu Big 4 (PwC, EY, KPMG, Deloitte) và các đơn vị kiểm toán khác.
3. Cơ chế phòng thủ Fallback khi gặp tệp scan dạng ảnh (SCANNED_REQUIRES_OCR) gán mặc định UNQUALIFIED.
4. Cơ chế phòng vệ tệp hỏng, không có header %PDF- hoặc <10KB (Bẫy 3).
5. Kiểm thử tích hợp lô độc lập ngoài JVM quản trị bộ nhớ an toàn.
"""

import os
import io
import pytest
import sqlite3
import pypdf
from typing import Dict, Any
from src.layer2_silver_curation.filings_ocr.pdf_page_worker import (
    StandalonePdfWorker,
    AuditOpinionType,
    AuditorRegistry,
    PdfExtractionResult,
    classify_audit_opinion,
    identify_auditor,
    extract_filing_sections_from_reader,
    validate_pdf_safety_preflight
)


@pytest.fixture
def worker():
    return StandalonePdfWorker(db_path=":memory:")


def create_dummy_pdf_bytes(text_pages: list[str]) -> bytes:
    """Tạo tệp PDF in-memory phục vụ kiểm thử nhanh và độc lập."""
    writer = pypdf.PdfWriter()
    for text in text_pages:
        page = writer.add_blank_page(width=595, height=842)
    stream = io.BytesIO()
    writer.write(stream)
    # Lấy bytes của PDF cơ bản
    pdf_bytes = stream.getvalue()
    return pdf_bytes


def test_classify_audit_opinion_unqualified():
    text = (
        "Theo ý kiến của chúng tôi, báo cáo tài chính hợp nhất đã phản ánh trung thực và hợp lý, "
        "trên các khía cạnh trọng yếu, tình hình tài chính hợp nhất của Ngân hàng tại ngày 31 tháng 12 năm 2023..."
    )
    opinion, matched_text = classify_audit_opinion(text)
    assert opinion == AuditOpinionType.UNQUALIFIED
    assert "trung thực và hợp lý" in matched_text.lower()


def test_classify_audit_opinion_qualified():
    text = (
        "Ý kiến của kiểm toán viên: Ngoại trừ ảnh hưởng của vấn đề nêu tại đoạn Cơ sở của ý kiến ngoại trừ, "
        "báo cáo tài chính đã phản ánh trung thực và hợp lý..."
    )
    opinion, matched_text = classify_audit_opinion(text)
    assert opinion == AuditOpinionType.QUALIFIED
    assert "ngoại trừ" in matched_text.lower()


def test_classify_audit_opinion_disclaimer():
    text = (
        "Do tầm quan trọng của vấn đề nêu trên, chúng tôi không thể thu thập đầy đủ bằng chứng kiểm toán thích hợp, "
        "do đó chúng tôi từ chối đưa ra ý kiến kiểm toán đối với báo cáo tài chính..."
    )
    opinion, matched_text = classify_audit_opinion(text)
    assert opinion == AuditOpinionType.DISCLAIMER


def test_classify_audit_opinion_adverse():
    text = (
        "Theo ý kiến của chúng tôi, do ảnh hưởng trọng yếu và lan tỏa của các vấn đề trên, "
        "báo cáo tài chính không phản ánh trung thực và hợp lý, chúng tôi đưa ra ý kiến kiểm toán trái ngược..."
    )
    opinion, matched_text = classify_audit_opinion(text)
    assert opinion == AuditOpinionType.ADVERSE


def test_identify_auditor_big4():
    assert identify_auditor("Công ty TNHH Ernst & Young Việt Nam thực hiện kiểm toán") == "Ernst & Young"
    assert identify_auditor("Báo cáo của Công ty TNHH KPMG Việt Nam") == "KPMG"
    assert identify_auditor("Công ty TNHH PwC Việt Nam (PricewaterhouseCoopers)") == "PwC"
    assert identify_auditor("Công ty TNHH Deloitte Việt Nam kiểm toán độc lập") == "Deloitte"


def test_identify_auditor_non_big4():
    assert identify_auditor("Công ty TNHH Kiểm toán và Tư vấn A&C") == "A&C"
    assert identify_auditor("Công ty Hãng Kiểm toán AASC") == "AASC"
    assert identify_auditor("Một công ty dịch vụ kế toán vô danh không rõ tên") == "OTHER"


def test_validate_pdf_safety_preflight_corrupted(tmp_path):
    # File quá nhỏ (< 10 KB)
    tiny_file = tmp_path / "tiny.pdf"
    tiny_file.write_bytes(b"%PDF-1.4 dummy content")
    is_valid, reason = validate_pdf_safety_preflight(str(tiny_file))
    assert not is_valid
    assert "FILE_TOO_SMALL" in reason

    # File không có magic bytes %PDF-
    fake_file = tmp_path / "fake.pdf"
    fake_file.write_bytes(b"<html>Error 404 Not Found</html>" + b" " * 12000)
    is_valid2, reason2 = validate_pdf_safety_preflight(str(fake_file))
    assert not is_valid2
    assert "INVALID_MAGIC_BYTES" in reason2


def test_scanned_pdf_fallback():
    # Khi tệp không có text layer (ví dụ text rỗng hoặc trang ảnh scan)
    result = extract_filing_sections_from_reader(
        pages_text=["", "", ""],
        is_text_based=False,
        file_path="mock_scanned.pdf"
    )
    assert result.extraction_status == "SCANNED_REQUIRES_OCR"
    assert result.audit_opinion_type == AuditOpinionType.UNQUALIFIED
    assert result.auditor_name == "UNKNOWN_SCANNED"


def test_process_file_end_to_end(tmp_path):
    db_file = tmp_path / "test_bank.sqlite"
    worker = StandalonePdfWorker(db_path=str(db_file))
    worker.init_silver_schema()

    # Tạo tệp PDF hợp lệ với dung lượng > 10KB
    valid_pdf = tmp_path / "BCTC_ANNUAL_VCB_2023_CONSOLIDATED.pdf"
    content = (
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 595 842]/Parent 2 0 R/Resources<<>>>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f\n0000000009 00000 n\n0000000052 00000 n\n0000000101 00000 n\n"
        b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n180\n%%EOF\n"
    )
    # Thêm padding để đạt > 10KB
    padding = b"\n% PADDING " + (b"A" * 12000)
    valid_pdf.write_bytes(content + padding)

    # Process với metadata
    meta = {
        "file_id": "test_vcb_2023",
        "symbol": "VCB",
        "fiscal_year": 2023,
        "fiscal_quarter": "ANNUAL",
        "report_type": "CONSOLIDATED",
        "file_name": "BCTC_ANNUAL_VCB_2023_CONSOLIDATED.pdf",
        "file_path": str(valid_pdf),
        "is_text_based": 1
    }

    res = worker.process_single_filing(meta)
    assert res.extraction_status in ("SUCCESS", "SCANNED_REQUIRES_OCR")

    # Kiểm tra đã lưu vào SQLite
    conn = sqlite3.connect(str(db_file))
    cur = conn.cursor()
    cur.execute("SELECT symbol, fiscal_year, audit_opinion_type FROM silver_filing_text WHERE file_id = 'test_vcb_2023'")
    row = cur.fetchone()
    assert row is not None
    assert row[0] == "VCB"
    assert row[1] == 2023
    conn.close()


def test_classify_audit_opinion_disclaimer_survey_not_matched():
    """Kiểm tra báo cáo thường niên có câu hỏi khảo sát chứa cụm từ 'từ chối đưa ra ý kiến' không bị gán nhầm DISCLAIMER."""
    text = (
        'BÁO CÁO THƯỜNG NIÊN 2023 - PHẦN QUẢN TRỊ CÔNG TY\n'
        'Công ty có nhận được "từ chối đưa ra ý kiến" trong báo cáo kiểm toán độc lập? v Ý kiến kiểm toán chấp nhận toàn phần\n'
        'Theo ý kiến của kiểm toán viên độc lập Deloitte: Báo cáo tài chính đã phản ánh trung thực và hợp lý trên các khía cạnh trọng yếu.'
    )
    opinion, matched_text = classify_audit_opinion(text)
    assert opinion == AuditOpinionType.UNQUALIFIED
    assert "trung thực và hợp lý" in matched_text.lower()

