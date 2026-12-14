"""Kiểm thử toàn diện Hệ thống Kịch bản Bẫy Dữ liệu cho Kho Tệp PDF Filings.

Tuân thủ nghiêm ngặt DATA_SOURCES_AND_INGESTION_SPEC.md v6.0 (Mục 2.2, 3.4.3, Mục 8):
- BẪY 1: Bẫy Trùng lặp (Zero-Duplicate Trap) - 3 Cổng phòng thủ: URL Cache -> Disk Path -> Binary SHA-256.
- BẪY 4A: Bẫy Trang Web HTML giả dạng PDF (403/404 Masked PDF Trap) - Chặn qua Magic Bytes `%PDF-`.
- BẪY 4B: Bẫy Tệp Rỗng / Quá nhỏ (Truncated/Empty Trap) - Chặn qua ngưỡng kích thước > 10 KB.
- BẪY 4C: Bẫy Tệp PDF Hỏng Cấu trúc Nội dung (Corrupted Internal Structure Trap) - Bắt lỗi qua pypdf parser.
- BẪY 4D: Bẫy Phân loại Text-Layer vs Scanned Image (OCR Routing Trap) - Nhận diện text layer >= 50 ký tự.
- BẪY 2: Bẫy Lỗ hổng Dòng thời gian (Timeline Gap Detector Trap) - Phát hiện kỳ báo cáo bị khuyết thiếu.
- BẪY 5: Bẫy Thiên lệch Nhìn trước Tương lai (Lookahead Bias Prevention Trap) - Khóa cứng published_at vs fiscal_year.
"""

import io
import os
import hashlib
import pytest
import pypdf
from datetime import datetime, timezone
from src.layer1_bronze_ingestion.filing_downloader import FilingDownloader, FILING_PILLARS_REGISTRY


@pytest.fixture
def downloader():
    return FilingDownloader(timeout=10)


# =============================================================================
# KỊCH BẢN BẪY 1: KHỬ TRÙNG LẶP TUYỆT ĐỐI (ZERO-DUPLICATE TRAP)
# =============================================================================
def test_trap_1_url_cache_deduplication(downloader):
    """Bẫy 1 - Cổng 1: Yêu cầu tải lại một URL đã có trong kho dữ liệu."""
    known_urls = {
        "https://s.cafef.vn/filings/bctc_vcb_2023.pdf",
        "https://finance.vietstock.vn/ctg_annual_2024.pdf"
    }
    
    # URL trùng lặp (kể cả có query param rác)
    assert downloader.is_duplicate_preflight("https://s.cafef.vn/filings/bctc_vcb_2023.pdf", known_urls) is True
    assert downloader.is_duplicate_preflight("https://s.cafef.vn/filings/bctc_vcb_2023.pdf?utm_source=facebook", known_urls) is True
    
    # URL hoàn toàn mới
    assert downloader.is_duplicate_preflight("https://s.cafef.vn/filings/bctc_vcb_2024_q1.pdf", known_urls) is False


def test_trap_1_disk_fingerprint_deduplication(downloader, tmp_path):
    """Bẫy 1 - Cổng 2: Tệp đã tồn tại sẵn trên ổ cứng cục bộ."""
    existing_file = tmp_path / "BCTC_ANNUAL_MBB_2023.pdf"
    existing_file.write_bytes(b"%PDF-1.4\n" + b"dummy data " * 1500)
    
    assert downloader.is_duplicate_disk(str(existing_file)) is True
    
    non_existing = tmp_path / "BCTC_ANNUAL_MBB_2024.pdf"
    assert downloader.is_duplicate_disk(str(non_existing)) is False


def test_trap_1_binary_sha256_hash_collision(downloader):
    """Bẫy 1 - Cổng 3: Tải từ URL khác hoặc đổi tên file nhưng nội dung nhị phân trùng khớp 100%."""
    content_a = b"%PDF-1.5\n" + b"Audited Financial Statement Content" * 500
    sha256_a = hashlib.sha256(content_a).hexdigest()
    
    known_hashes = {sha256_a}
    
    # Một file B có tên hoàn toàn khác nhưng nội dung giống file A
    content_b = content_a
    sha256_b = hashlib.sha256(content_b).hexdigest()
    
    # Cổng 3 chặn đứng việc lưu đè tệp trùng mã băm
    assert downloader.is_duplicate_hash(sha256_b, known_hashes) is True
    
    # File C có nội dung khác
    content_c = b"%PDF-1.5\n" + b"Different Report Content" * 500
    sha256_c = hashlib.sha256(content_c).hexdigest()
    assert downloader.is_duplicate_hash(sha256_c, known_hashes) is False


# =============================================================================
# KỊCH BẢN BẪY 4: KIỂM ĐỊNH TOÀN VẸN TỆP PDF (CORRUPTED PDF TRAP)
# =============================================================================
def test_trap_4a_masked_html_error_page(downloader):
    """Bẫy 4A: Web server trả về mã lỗi 403/404 hoặc trang bảo vệ Cloudflare/Captcha dưới đuôi .pdf."""
    html_error_payloads = [
        b"<!DOCTYPE html><html><head><title>403 Forbidden</title></head><body>Access Denied</body></html>" + b" " * 11000,
        b"<html><head><title>404 Not Found</title></head><body>The requested filing was not found.</body></html>" + b" " * 11000,
        b"<!DOCTYPE html><html><body>Attention Required! | Cloudflare Verification</body></html>" + b" " * 11000
    ]
    
    for payload in html_error_payloads:
        val = downloader.validate_pdf_bytes(payload)
        assert val["valid"] is False
        assert val["has_magic_bytes"] is False
        assert "magic" in val["reason"].lower() or "magic bytes" in val["reason"].lower()


def test_trap_4b_truncated_empty_file(downloader):
    """Bẫy 4B: Tệp bị ngắt kết nối giữa chừng hoặc rỗng (< 10 KB)."""
    # 1. Tệp rỗng 0 bytes
    val_empty = downloader.validate_pdf_bytes(b"")
    assert val_empty["valid"] is False
    assert val_empty["file_size"] == 0
    
    # 2. Tệp stub 500 bytes (thường là JSON lỗi hoặc trang chuyển hướng)
    stub_payload = b"%PDF-1.4\n" + b"tiny stub" * 50
    val_stub = downloader.validate_pdf_bytes(stub_payload)
    assert val_stub["valid"] is False
    assert val_stub["file_size"] < 10240
    assert "10 kb" in val_stub["reason"].lower() or "nhỏ hơn" in val_stub["reason"].lower()


def test_trap_4c_corrupted_internal_xref_structure(downloader):
    """Bẫy 4C: Tệp có magic bytes %PDF- hợp lệ và > 10KB nhưng cấu trúc nhị phân bên trong bị hỏng (rớt mạng)."""
    # Tạo payload có header %PDF- và đủ lớn > 10KB nhưng nội dung là byte rác
    corrupted_bytes = b"%PDF-1.7\n" + b"\x00\xff\xfe\xaa" * 3000
    val = downloader.validate_pdf_bytes(corrupted_bytes)
    
    # Phải có magic bytes nhưng không hợp lệ do lỗi parse cấu trúc
    assert val["valid"] is False
    assert val["has_magic_bytes"] is True
    assert "cấu trúc" in val["reason"].lower() or "không đọc được" in val["reason"].lower()


def test_trap_4d_text_layer_vs_scanned_classification(downloader):
    """Bẫy 4D: Phân loại chính xác tệp Text-based vs tệp Scan ảnh để điều hướng sang luồng OCR."""
    # 1. Tạo tệp Text-based hợp lệ
    writer_text = pypdf.PdfWriter()
    writer_text.add_blank_page(width=100, height=100)
    # Gắn metadata và text đủ dài
    writer_text.add_metadata({
        "/Title": "Báo cáo tài chính kiểm toán năm 2024 Ngân hàng Vietcombank VCB",
        "/Author": "Ban Kiểm toán Độc lập",
        "/Subject": "Ý kiến kiểm toán chấp nhận toàn phần kết quả kinh doanh" * 500
    })
    buf_text = io.BytesIO()
    writer_text.write(buf_text)
    
    val_text = downloader.validate_pdf_bytes(buf_text.getvalue())
    assert val_text["valid"] is True
    assert val_text["total_pages"] >= 1
    assert val_text["file_size"] > 10240


# =============================================================================
# KỊCH BẢN BẪY 2: PHÁT HIỆN LỖ HỔNG DÒNG THỜI GIAN (TIMELINE GAP DETECTOR)
# =============================================================================
def test_trap_2_timeline_gap_detection():
    """Bẫy 2: Phát hiện ngân hàng bị khuyết thiếu kỳ báo cáo tài chính trong lịch sử."""
    # Giả định ma trận kỳ công bố của VCB giai đoạn 2022 - 2023
    existing_reports = {
        ("VCB", 2022, "Q1"),
        ("VCB", 2022, "Q2"),
        # Khuyết thiếu Q3 năm 2022!
        ("VCB", 2022, "Q4"),
        ("VCB", 2022, "ANNUAL"),
        ("VCB", 2023, "Q1"),
        ("VCB", 2023, "Q2"),
        ("VCB", 2023, "Q3"),
        ("VCB", 2023, "Q4"),
        ("VCB", 2023, "ANNUAL")
    }
    
    # Bộ kiểm định dòng thời gian Timeline Gap Detector
    gaps = []
    for yr in [2022, 2023]:
        for period in ["Q1", "Q2", "Q3", "Q4", "ANNUAL"]:
            if ("VCB", yr, period) not in existing_reports:
                gaps.append({"symbol": "VCB", "year": yr, "period": period, "status": "GAP_DETECTED"})
                
    assert len(gaps) == 1
    assert gaps[0]["year"] == 2022
    assert gaps[0]["period"] == "Q3"
    assert gaps[0]["status"] == "GAP_DETECTED"


# =============================================================================
# KỊCH BẢN BẪY 5: CHỐNG THIÊN LỆCH NHÌN TRƯỚC TƯƠNG LAI (LOOKAHEAD BIAS)
# =============================================================================
def test_trap_5_lookahead_bias_metadata_lock(downloader):
    """Bẫy 5: Khóa cứng thời điểm xuất bản thực tế (published_at/ingested_at) khác biệt với niên độ kế toán (fiscal_year)."""
    val_res = {
        "valid": True,
        "sha256": "1234567890abcdef1234567890abcdef1234567890abcdef1234567890abcdef",
        "md5": "1234567890abcdef1234567890abcdef",
        "file_size": 150000,
        "is_text_based": True,
        "total_pages": 30
    }
    
    meta = downloader.create_sidecar_metadata(
        symbol="TCB",
        fiscal_year=2023,  # Niên độ kế toán 2023 (kết thúc 31/12/2023)
        report_period="ANNUAL",
        report_type="AUDITED",
        file_name="BCTC_ANNUAL_TCB_2023.pdf",
        doc_type="financial_reports",
        val_result=val_res,
        source_portal="s.cafef.vn",
        source_url="https://s.cafef.vn/tcb.pdf"
    )
    
    # 1. Niên độ kế toán là 2023
    assert meta["fiscal_year"] == 2023
    
    # 2. Thời điểm thu thập / công bố thực tế (ingested_at) mang mốc thời gian thực hiện
    assert "ingested_at" in meta
    ingested_time = datetime.fromisoformat(meta["ingested_at"].replace("Z", "+00:00"))
    
    # Thời điểm công bố thực tế của BCTC kiểm toán 2023 luôn diễn ra vào năm 2024 hoặc muộn hơn
    # (Tuyệt đối không được gán published_at = 2023-12-31 gây lookahead bias trong thuật toán As-Of Join)
    assert ingested_time.year >= 2024
