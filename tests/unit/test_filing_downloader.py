"""Kiểm thử đơn vị Module Tải & Kiểm định PDF 7 Trụ Cột Pháp Lý (FilingDownloader).

Tuân thủ TDD & DATA_SOURCES_AND_INGESTION_SPEC.md v6.0 (Mục 3.4.2 & 3.4.3 & Bẫy 4):
1. Phân loại 7 nhóm tài liệu theo Thông tư 96/2020/TT-BTC.
2. Kiểm định 3 lớp: MIME/Kích thước > 10KB, Magic Bytes `%PDF-`, Checksum SHA-256.
3. Chặn đứng file HTML báo lỗi 403/404 bị đổi đuôi thành .pdf.
4. Cơ chế khử trùng lặp 3 lớp (Pre-flight Cache -> Disk Fingerprint -> Binary SHA-256).
5. Tạo tệp Sidecar Metadata JSON chuẩn hóa.
"""

import io
import pytest
from unittest.mock import MagicMock, patch
from src.layer1_bronze_ingestion.filing_downloader import FilingDownloader, FILING_PILLARS_REGISTRY


@pytest.fixture
def downloader():
    return FilingDownloader(timeout=10)


def test_classify_7_pillars(downloader):
    """Kiểm tra phân loại chính xác 7 nhóm hồ sơ pháp lý Thông tư 96/2020."""
    # 1. BCTC
    assert downloader.classify_document_type("Báo cáo tài chính hợp nhất kiểm toán năm 2025") == "financial_reports"
    assert downloader.classify_document_type("BCTC Quý 3 năm 2026 và Giải trình biến động LNST") == "financial_reports"

    # 2. ĐHĐCĐ
    assert downloader.classify_document_type("Nghị quyết Đại hội đồng cổ đông thường niên năm 2026") == "agm_packages"
    assert downloader.classify_document_type("Thông báo mời họp và Tờ trình ĐHĐCĐ 2026") == "agm_packages"

    # 3. Nghị quyết HĐQT
    assert downloader.classify_document_type("Nghị quyết HĐQT về việc chi trả cổ tức tiền mặt đợt 1") == "bod_resolutions"
    assert downloader.classify_document_type("NQ HĐQT phê duyệt phương án phát hành trái phiếu riêng lẻ") == "bod_resolutions"

    # 4. Bản cáo bạch
    assert downloader.classify_document_type("Bản cáo bạch niêm yết cổ phiếu trên sàn HOSE") == "prospectus"
    assert downloader.classify_document_type("Bản cáo bạch chào bán trái phiếu ra công chúng") == "prospectus"

    # 5. Quản trị công ty
    assert downloader.classify_document_type("Báo cáo tình hình quản trị công ty 6 tháng đầu năm 2026") == "corporate_governance"
    assert downloader.classify_document_type("Báo cáo quản trị công ty năm 2025") == "corporate_governance"

    # 6. Giao dịch cổ phiếu
    assert downloader.classify_document_type("Báo cáo kết quả giao dịch cổ phiếu của người nội bộ") == "stock_transactions"
    assert downloader.classify_document_type("Thông báo giao dịch cổ phiếu cổ đông lớn") == "stock_transactions"

    # 7. Báo cáo thường niên
    assert downloader.classify_document_type("Báo cáo thường niên năm 2025 (Annual Report)") == "annual_reports"


def test_classify_document_type_no_silent_financial_reports_fallback(downloader):
    """Không gán mặc định công văn giải trình, hợp đồng kiểm toán, link hay tài liệu lạ về financial_reports."""
    assert downloader.classify_document_type(
        "",
        file_name="VCB_2025_ky-hop-dong-cung-cap-dich-vu-kiem-toan.pdf",
    ) == "other_regulatory"
    assert downloader.classify_document_type(
        "",
        file_name="VCB_2024_cbtt-duong-dan-bctc-quy-2.pdf",
    ) == "other_regulatory"
    assert downloader.classify_document_type(
        "",
        file_name="VCB_2023_giai-trinh-bien-dong-loi-nhuan.pdf",
    ) == "other_regulatory"
    assert downloader.classify_document_type("Tài liệu khác chưa phân loại") == "other_regulatory"


def test_classify_document_type_prefers_pdf_sample_text_over_misleading_filename(downloader):
    """Khi tên tệp là BCTC_ANNUAL_ nhưng nội dung PDF là Báo cáo thường niên, phân loại theo nội dung thực."""
    assert downloader.classify_document_type(
        "",
        file_name="BCTC_ANNUAL_VCB_2023_CONSOLIDATED.pdf",
        sample_text="Tiên phong dẫn lối Kiến tạo tương lai BÁO CÁO THƯỜNG NIÊN 2023",
    ) == "annual_reports"


def test_classify_ir_filing_category_and_derive_title():
    """Phân tách rạch ròi BCTC kiểm toán khỏi giải trình, hợp đồng kiểm toán, link và giữ tiêu đề thật."""
    from src.layer1_bronze_ingestion.filing_downloader import (
        classify_ir_filing_category,
        derive_announcement_title,
    )

    url_d2 = (
        "https://cafef1.mediacdn.vn/download/311024/"
        "vcb-uong-dan-va-giai-trinh-bien-dong-loi-nhuan-va-dieu-chinh-hoi-to-kiem-toan-nha-nuoc-2023-0.pdf"
    )
    assert classify_ir_filing_category(
        file_name="VCB_2023_AUDITED_FINANCIAL_STATEMENTS_d2f54bc4_vcb-uong-dan-va-giai-trinh-bien-don.pdf",
        source_url=url_d2,
        existing_category="AUDITED_FINANCIAL_STATEMENTS",
    ) == "FINANCIAL_EXPLANATION"

    assert classify_ir_filing_category(
        source_url="https://cafef1.mediacdn.vn/download/010125/vcb-cbtt-ky-hop-dong-kiem-toan-2025.pdf",
        existing_category="AUDITED_FINANCIAL_STATEMENTS",
    ) == "AUDIT_CONTRACT_NOTICE"

    assert classify_ir_filing_category(
        source_url="https://cafef1.mediacdn.vn/download/010125/vbb-cbtt-ve-viec-ky-ket-hop-dong-voi-cong-ty-tnhh-kpmg-viet-nam-thuc-hien-soat-xet-va-kiem-toan-cac-bctc-nam-2022.pdf",
        existing_category="AUDITED_FINANCIAL_STATEMENTS",
    ) == "AUDIT_CONTRACT_NOTICE"

    assert classify_ir_filing_category(
        source_url="https://cafef1.mediacdn.vn/download/010125/vcb-cong-bo-duong-dan-bctc-quy-2-2024.pdf",
        existing_category="AUDITED_FINANCIAL_STATEMENTS",
    ) == "IR_LINK_DISCLOSURE"

    assert classify_ir_filing_category(
        source_url="https://cafef1.mediacdn.vn/download/010424/bctc-hop-nhat-kiem-toan-2023.pdf",
        existing_category="AUDITED_FINANCIAL_STATEMENTS",
    ) == "AUDITED_FINANCIAL_STATEMENTS"

    assert classify_ir_filing_category(
        source_url="https://cafef1.mediacdn.vn/download/170424/bao-cao-thuong-nien-2023-link.pdf",
        existing_category="ANNUAL_REPORT",
    ) == "IR_LINK_DISCLOSURE"

    title = derive_announcement_title(
        symbol="VCB",
        source_url=url_d2,
        file_name="VCB_2023_AUDITED_FINANCIAL_STATEMENTS_d2f54bc4_vcb-uong-dan-va-giai-trinh-bien-don.pdf",
    )
    assert "AUDITED FINANCIAL STATEMENTS" not in title.upper()
    assert "giai trinh bien dong loi nhuan" in title.lower()


def test_validate_corrupted_fake_pdf(downloader):
    """Kiểm tra chặn đứng tệp HTML 404 hoặc file rỗng bị lưu nhầm thành đuôi .pdf (Bẫy 4)."""
    # 1. File HTML giả dạng PDF lớn hơn 10KB
    fake_html_bytes = b"<html><head><title>404 Not Found</title></head><body>" + b"Not found error " * 1000 + b"</body></html>"
    val_fake = downloader.validate_pdf_bytes(fake_html_bytes)
    assert val_fake["valid"] is False
    assert "Magic bytes" in val_fake["reason"] or "magic" in val_fake["reason"].lower()

    # 2. File quá nhỏ (< 10 KB)
    tiny_pdf_bytes = b"%PDF-1.4\n" + b"x" * 100
    val_tiny = downloader.validate_pdf_bytes(tiny_pdf_bytes)
    assert val_tiny["valid"] is False
    assert "nhỏ hơn" in val_tiny["reason"].lower() or "kích thước" in val_tiny["reason"].lower()


def test_validate_valid_pdf_structure(downloader):
    """Kiểm tra tệp PDF hợp lệ có header %PDF-, kích thước đạt chuẩn và hash SHA-256."""
    import pypdf
    # Tạo tệp PDF hợp lệ trong bộ nhớ > 10KB bằng pypdf.PdfWriter
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_metadata({"/Title": "A" * 11000})
    buf = io.BytesIO()
    writer.write(buf)
    valid_pdf_bytes = buf.getvalue()

    val_res = downloader.validate_pdf_bytes(valid_pdf_bytes)
    assert val_res["valid"] is True
    assert val_res["file_size"] > 10240
    assert "sha256" in val_res
    assert len(val_res["sha256"]) == 64
    assert val_res["has_magic_bytes"] is True
    assert val_res["total_pages"] == 1


def test_deduplication_3_layers(downloader, tmp_path):
    """Kiểm tra cơ chế khử trùng lặp 3 lớp không tải lại file đã có."""
    url = "https://cafef.vn/filings/vcb_bctc_2025.pdf"
    fake_sha256 = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

    # Lớp 1: Pre-flight Cache URL đã có trong danh mục
    cache_urls = {url}
    assert downloader.is_duplicate_preflight(url, cache_urls) is True
    assert downloader.is_duplicate_preflight("https://cafef.vn/filings/new.pdf", cache_urls) is False

    # Lớp 2: Local Disk Fingerprint file đã tồn tại
    existing_file = tmp_path / "vcb_2025.pdf"
    existing_file.write_bytes(b"%PDF-1.4\n" + b"x" * 12000)
    assert downloader.is_duplicate_disk(str(existing_file)) is True

    non_existing = tmp_path / "non_existing.pdf"
    assert downloader.is_duplicate_disk(str(non_existing)) is False

    # Lớp 3: Binary SHA-256 Hash đã có trong hệ thống
    known_hashes = {fake_sha256}
    assert downloader.is_duplicate_hash(fake_sha256, known_hashes) is True


def test_sidecar_metadata_creation(downloader):
    """Kiểm tra sinh Sidecar Metadata JSON với đầy đủ 7 trường thông tin và phân loại 7 trụ cột."""
    val_result = {
        "valid": True,
        "sha256": "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890",
        "md5": "1234567890abcdef1234567890abcdef",
        "file_size": 250000,
        "is_text_based": True,
        "total_pages": 45,
        "sample_text": "Báo cáo tài chính kiểm toán năm 2025"
    }

    meta = downloader.create_sidecar_metadata(
        symbol="VCB",
        fiscal_year=2025,
        report_period="FY",
        report_type="AUDITED",
        file_name="VCB_2025_BCTC_KiemToan.pdf",
        doc_type="financial_reports",
        val_result=val_result,
        source_portal="s.cafef.vn",
        source_url="https://s.cafef.vn/vcb.pdf"
    )

    assert meta["symbol"] == "VCB"
    assert meta["fiscal_year"] == 2025
    assert meta["doc_type"] == "financial_reports"
    assert meta["file_id"] == "sha256:abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
    assert meta["total_pages"] == 45
    assert meta["source_portal"] == "s.cafef.vn"
    assert meta["checksum_sha256"] == val_result["sha256"]
