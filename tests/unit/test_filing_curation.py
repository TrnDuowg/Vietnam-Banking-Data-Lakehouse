"""Unit tests for Filing Curation, Auto-Flagging, and Human-in-the-Loop Override (TDD).

Tuân thủ nghiêm ngặt quy trình Test-Driven Development (TDD):
1. Test Schema: Kiểm tra sự tồn tại của 8 cột curation mới trong silver_filing_summary.
2. Test Flagging Rules: Kiểm tra tự động phát hiện nghi vấn (Bounds, Growth Anomaly, Dividend Suspect, Missing AGM).
3. Test Manual Override: Kiểm tra hàm gán tay có khóa PRAGMA busy_timeout=60000, cập nhật đúng metadata và lưu bằng chứng evidence_page_ref.
4. Test Idempotency Protection: Đảm bảo pipeline bóc tách tự động KHÔNG BAO GIỜ ghi đè lên bản ghi có is_manually_overridden = 1.
"""

import os
import sqlite3
import pytest
from datetime import datetime, timezone
from typing import Dict, Any, List

from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import (
    FilingSectionParser,
    FilingSummaryResult,
    AuditOpinionType
)


def _init_mock_db(db_path: str):
    """Khởi tạo database test có đầy đủ bảng silver_filing_summary và financial_statements."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=60000;")
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS silver_filing_summary (
            file_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            fiscal_year INTEGER NOT NULL,
            report_period TEXT NOT NULL,
            doc_type TEXT NOT NULL,
            file_name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            auditor_name TEXT,
            audit_opinion_type TEXT,
            audit_opinion_snippet TEXT,
            dividend_cash_rate REAL,
            dividend_stock_rate REAL,
            profit_before_tax_target REAL,
            profit_after_tax_target REAL,
            executive_changes TEXT,
            has_seal_change INTEGER DEFAULT 0,
            is_handwritten_risk INTEGER DEFAULT 0,
            total_pages INTEGER NOT NULL,
            pages_processed INTEGER NOT NULL,
            status TEXT NOT NULL,
            error_message TEXT,
            execution_duration_sec REAL,
            updated_at TEXT NOT NULL,
            -- Các cột Curation mới:
            verification_status TEXT DEFAULT 'AUTO_VERIFIED',
            flag_reasons TEXT,
            is_manually_overridden INTEGER DEFAULT 0,
            raw_profit_before_tax_target REAL,
            raw_dividend_cash_rate REAL,
            evidence_page_ref TEXT,
            manual_notes TEXT,
            overridden_at TEXT,
            overridden_by TEXT DEFAULT 'analyst',
            filing_category TEXT DEFAULT 'OTHER'
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS financial_statements (
            symbol TEXT NOT NULL,
            report_type TEXT NOT NULL,
            period_type TEXT NOT NULL,
            year INTEGER NOT NULL,
            quarter INTEGER NOT NULL,
            item_code TEXT NOT NULL,
            item_name TEXT NOT NULL,
            value REAL,
            _ingested_at TEXT NOT NULL,
            PRIMARY KEY (symbol, report_type, period_type, year, quarter, item_code)
        )
    """)

    # Nạp mock BCTC năm trước của VCB (2011: LNTT = 5.700 tỷ đồng)
    cur.execute("""
        INSERT OR REPLACE INTO financial_statements 
        VALUES ('VCB', 'KQKD', 'ANNUAL', 2011, 0, 'IS_PBT', 'Lợi nhuận trước thuế', 5700.0, '2026-01-01T00:00:00Z')
    """)

    conn.commit()
    conn.close()


@pytest.fixture
def test_db(tmp_path):
    db_path = str(tmp_path / "test_curation.sqlite")
    _init_mock_db(db_path)
    return db_path


class TestFilingCurationSchema:
    def test_curation_columns_exist(self, test_db):
        """Kiểm tra schema bảng silver_filing_summary có đầy đủ 10 cột quản trị curation."""
        conn = sqlite3.connect(test_db)
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(silver_filing_summary);")
        cols = {row[1] for row in cur.fetchall()}
        conn.close()

        expected_cols = {
            "verification_status",
            "flag_reasons",
            "is_manually_overridden",
            "raw_profit_before_tax_target",
            "raw_dividend_cash_rate",
            "evidence_page_ref",
            "manual_notes",
            "overridden_at",
            "overridden_by",
            "filing_category"
        }
        assert expected_cols.issubset(cols), f"Thiếu các cột curation: {expected_cols - cols}"


class TestAutoFlaggingEngine:
    def test_flag_target_out_of_bounds(self):
        """Kiểm tra cắm cờ TARGET_OUT_OF_BOUNDS khi LNTT mục tiêu bất thường."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags

        # Case 1: LNTT > 70.000 tỷ
        flags = evaluate_curation_flags(
            symbol="VCB",
            fiscal_year=2012,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=99999.0,
            dividend_cash_rate=15.0,
            actual_prev_pbt=5700.0
        )
        assert "TARGET_OUT_OF_BOUNDS" in flags

        # Case 2: LNTT < 20 tỷ
        flags2 = evaluate_curation_flags(
            symbol="VCB",
            fiscal_year=2012,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=5.0,
            dividend_cash_rate=15.0,
            actual_prev_pbt=5700.0
        )
        assert "TARGET_OUT_OF_BOUNDS" in flags2

    def test_flag_unrealistic_growth_ratio(self):
        """Kiểm tra cắm cờ UNREALISTIC_GROWTH khi lệch quá 300% hoặc < 30% so với năm trước."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags

        # Actual 2011 = 5.700 tỷ, Target 2012 = 25.000 tỷ (tăng > 4.3 lần -> bất thường)
        flags = evaluate_curation_flags(
            symbol="VCB",
            fiscal_year=2012,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=25000.0,
            dividend_cash_rate=12.0,
            actual_prev_pbt=5700.0
        )
        assert any("UNREALISTIC_GROWTH" in f for f in flags)

    def test_flag_dividend_suspect(self):
        """Kiểm tra cắm cờ DIVIDEND_SUSPECT khi cổ tức tiền mặt > 50%."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags

        flags = evaluate_curation_flags(
            symbol="ACB",
            fiscal_year=2014,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=2000.0,
            dividend_cash_rate=85.0,  # 85% là bất thường
            actual_prev_pbt=1800.0
        )
        assert "DIVIDEND_SUSPECT" in flags

    def test_flag_missing_target_in_agm_resolution(self):
        """Kiểm tra cắm cờ MISSING_TARGET_AGM khi Nghị quyết ĐHĐCĐ bị trắng số liệu."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags

        flags = evaluate_curation_flags(
            symbol="CTG",
            fiscal_year=2013,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=None,
            dividend_cash_rate=None,
            actual_prev_pbt=6000.0
        )
        assert "MISSING_TARGET_AGM" in flags

    def test_ignore_missing_target_for_procedural_notices(self):
        """Kiểm tra KHÔNG cắm cờ MISSING_TARGET_AGM cho các thông báo thủ tục (link, hoãn họp, ngày chốt quyền)."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags

        # Case 1: Tên tệp là thông báo đường link tài liệu
        flags_link = evaluate_curation_flags(
            symbol="CTG",
            fiscal_year=2015,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=None,
            dividend_cash_rate=None,
            file_name="CTG_2015_AGM_RESOLUTION_ctg-thong-bao-duong-link-tai-lieu-h.pdf",
            total_pages=1
        )
        assert "MISSING_TARGET_AGM" not in flags_link

        # Case 2: Tên tệp là thông báo tạm hoãn tổ chức ĐHĐCĐ
        flags_hoan = evaluate_curation_flags(
            symbol="STB",
            fiscal_year=2015,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=None,
            dividend_cash_rate=None,
            file_name="STB_2015_AGM_RESOLUTION_stb-thong-bao-tam-hoan-to-chuc-dhdc.pdf",
            total_pages=1
        )
        assert "MISSING_TARGET_AGM" not in flags_hoan

        # Case 3: Nghị quyết ĐHĐCĐ thực thụ mà bị thiếu số liệu -> BẮT BUỘC cắm cờ
        flags_real_nq = evaluate_curation_flags(
            symbol="STB",
            fiscal_year=2015,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=None,
            dividend_cash_rate=None,
            file_name="STB_2015_AGM_RESOLUTION_stb-nghi-quyet-dai-hoi-dong-co-dong.pdf",
            total_pages=10
        )
        assert "MISSING_TARGET_AGM" in flags_real_nq

    def test_flag_ambiguous_digit_low_confidence(self):
        """Kiểm tra cắm cờ AMBIGUOUS_DIGIT_CONF khi số mờ chứa 3,8,5,6,9,0 có confidence thấp."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags

        # Số 3.850 tỷ nhưng token confidence chỉ 0.62 (nguy cơ nhầm 3/8/5/6)
        flags = evaluate_curation_flags(
            symbol="ABB",
            fiscal_year=2012,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=3850.0,
            target_token_conf=0.62,
            actual_prev_pbt=3500.0
        )
        assert any("AMBIGUOUS_DIGIT" in f for f in flags)

        # Số 2.100 tỷ có token confidence cao 0.95 -> KHÔNG bị cắm cờ số mờ
        flags_clean = evaluate_curation_flags(
            symbol="ABB",
            fiscal_year=2012,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=2100.0,
            target_token_conf=0.95,
            actual_prev_pbt=2000.0
        )
        assert not any("AMBIGUOUS_DIGIT" in f for f in flags_clean)

    def test_flag_magnitude_1000x_suspect(self):
        """Kiểm tra cắm cờ MAGNITUDE_1000X_SUSPECT khi dấu phân cách nghìn/thập phân gây lệch 1000 lần."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags

        # Case 1: LNTT năm trước = 1.500 tỷ, mục tiêu bóc tách ra 1.5 tỷ (do dấu chấm bị hiểu nhầm thành thập phân)
        flags_under = evaluate_curation_flags(
            symbol="STB",
            fiscal_year=2013,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=1.5,
            actual_prev_pbt=1500.0
        )
        assert any("MAGNITUDE_1000X_UNDER" in f for f in flags_under)

        # Case 2: LNTT năm trước = 2.000 tỷ, mục tiêu bóc tách ra 2.000.000 tỷ (nhân nhầm đơn vị triệu sang tỷ)
        flags_over = evaluate_curation_flags(
            symbol="ACB",
            fiscal_year=2011,
            doc_type="AGM_RESOLUTION",
            profit_before_tax_target=2000000.0,
            actual_prev_pbt=2000.0
        )
        assert any("MAGNITUDE_1000X_OVER" in f for f in flags_over)


class TestSpatialTableExtraction:
    def test_spatial_clustering_on_table_tokens(self):
        """Kiểm tra bóc tách chỉ tiêu kế hoạch kinh doanh từ bảng biểu phi cấu trúc (2D Spatial Clustering)."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import FilingSectionParser

        parser = FilingSectionParser()

        # Giả lập các token OCR trên trang bảng biểu ĐHĐCĐ
        # Hàng tiêu đề ở Y = 100: [Chỉ tiêu (X=50), Năm 2011 (X=200), Kế hoạch 2012 (X=350)]
        # Hàng LNTT ở Y = 200: [Lợi nhuận trước thuế (X=50), 1.800 (X=200), 2.400 (X=350)]
        mock_tokens = [
            # Header
            {"text": "Chỉ tiêu", "score": 0.95, "x_min": 50, "y_min": 95, "x_max": 120, "y_max": 115},
            {"text": "Thực hiện 2011", "score": 0.92, "x_min": 190, "y_min": 95, "x_max": 270, "y_max": 115},
            {"text": "Kế hoạch 2012", "score": 0.94, "x_min": 340, "y_min": 95, "x_max": 420, "y_max": 115},
            # Data row
            {"text": "Lợi nhuận trước thuế", "score": 0.96, "x_min": 50, "y_min": 195, "x_max": 180, "y_max": 215},
            {"text": "1.800", "score": 0.88, "x_min": 200, "y_min": 195, "x_max": 250, "y_max": 215},
            {"text": "2.400", "score": 0.91, "x_min": 350, "y_min": 195, "x_max": 400, "y_max": 215},
            {"text": "tỷ đồng", "score": 0.95, "x_min": 430, "y_min": 195, "x_max": 480, "y_max": 215},
        ]

        # Plain text phẳng bị ngắt dòng đảo lộn
        plain_text = "Chỉ tiêu Thực hiện 2011 Kế hoạch 2012\nLợi nhuận trước thuế 1.800 2.400 tỷ đồng"

        metrics = parser.extract_business_metrics(plain_text, pages_tokens=[mock_tokens])
        # Bắt buộc phải chọn đúng 2.400 tỷ (cột Kế hoạch 2012), không được nhầm sang 1.800 tỷ (cột Thực hiện 2011)
        assert metrics["profit_before_tax_target"] == 2400.0
        assert metrics["target_token_conf"] is not None
        assert metrics["target_token_conf"] >= 0.90

    def test_spatial_clustering_on_tilted_table(self):
        """Kiểm tra bóc tách bảng biểu scan bị nghiêng xiên 10 độ (Angle-Aware Row Clustering)."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import FilingSectionParser

        parser = FilingSectionParser()

        # Giả lập bảng biểu bị nghiêng ~10 độ (slope = tan(10°) ≈ 0.1763)
        # Anchor "Lợi nhuận trước thuế" ở X=50..200, Y=100..126
        # Số 3.500 tỷ ở X=375..425, do nghiêng 10 độ nên Y trôi xuống 160..189 (lệch +51px so với hàng Y phẳng)
        tilted_tokens = [
            # Header nghiêng
            {
                "text": "Kế hoạch 2012", "score": 0.93,
                "box": [[350, 50], [450, 68], [450, 88], [350, 70]],
                "x_min": 350, "y_min": 50, "x_max": 450, "y_max": 88
            },
            # Anchor nghiêng 10 độ: dx = 150, dy = 26 -> slope = 26/150 = 0.1733
            {
                "text": "Lợi nhuận trước thuế", "score": 0.95,
                "box": [[50, 100], [200, 126], [200, 146], [50, 120]],
                "x_min": 50, "y_min": 100, "x_max": 200, "y_max": 146
            },
            # Số nằm ở cột Kế hoạch: X_mid ≈ 400. Y_expected = 123 + 0.1733 * (400 - 125) = 170.6
            {
                "text": "3.500", "score": 0.92,
                "box": [[375, 160], [425, 169], [425, 189], [375, 180]],
                "x_min": 375, "y_min": 160, "x_max": 425, "y_max": 189
            }
        ]

        metrics = parser.extract_business_metrics("Kế hoạch 2012\nLợi nhuận trước thuế 3.500 tỷ", pages_tokens=[tilted_tokens])
        # Thuật toán Angle-Aware phải bắt trúng 3.500 tỷ bất chấp độ dốc 10 độ
        assert metrics["profit_before_tax_target"] == 3500.0
        assert metrics["target_token_conf"] == 0.92


class TestManualOverrideLogic:
    def test_apply_filing_manual_override(self, test_db):
        """Kiểm tra hàm apply_filing_manual_override cập nhật đúng metadata và lưu bằng chứng."""
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import apply_filing_manual_override

        # 1. Chèn một bản ghi bóc tách bị lỗi (LNTT máy đọc là 90.000 tỷ)
        conn = sqlite3.connect(test_db)
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO silver_filing_summary (
                file_id, symbol, fiscal_year, report_period, doc_type, file_name, file_path,
                profit_before_tax_target, dividend_cash_rate, total_pages, pages_processed,
                status, updated_at, verification_status, flag_reasons, is_manually_overridden
            ) VALUES (
                'test_vcb_2012', 'VCB', 2012, 'ANNUAL', 'AGM_RESOLUTION', 'NQ_2012.pdf', '/path/NQ_2012.pdf',
                90000.0, 15.0, 10, 10, 'SUCCESS', '2026-01-01T00:00:00Z', 'NEEDS_REVIEW', '[\"TARGET_OUT_OF_BOUNDS\"]', 0
            )
        """)
        conn.commit()
        conn.close()

        # 2. Người dùng thực hiện gán tay lại: LNTT chuẩn là 6.500 tỷ, bằng chứng Trang 4
        success = apply_filing_manual_override(
            db_path=test_db,
            file_id="test_vcb_2012",
            profit_before_tax_target=6500.0,
            dividend_cash_rate=12.0,
            auditor_name="Ernst & Young",
            audit_opinion_type="UNQUALIFIED",
            evidence_page_ref="Trang 4, Điều 3",
            manual_notes="Đã đối chiếu bản scan mờ, LNTT kế hoạch là 6.500 tỷ",
            overridden_by="reviewer_test"
        )
        assert success is True

        # 3. Kiểm tra dữ liệu sau gán tay
        conn = sqlite3.connect(test_db)
        cur = conn.cursor()
        cur.execute("""
            SELECT profit_before_tax_target, raw_profit_before_tax_target,
                   dividend_cash_rate, raw_dividend_cash_rate,
                   is_manually_overridden, verification_status,
                   evidence_page_ref, manual_notes, overridden_by
            FROM silver_filing_summary WHERE file_id = 'test_vcb_2012'
        """)
        row = cur.fetchone()
        conn.close()

        assert row[0] == 6500.0  # Giá trị mới
        assert row[1] == 90000.0 # Giá trị gốc ban đầu vẫn được bảo lưu
        assert row[2] == 12.0   # Cổ tức mới
        assert row[3] == 15.0   # Cổ tức gốc ban đầu
        assert row[4] == 1      # is_manually_overridden = 1
        assert row[5] == "MANUALLY_OVERRIDDEN"
        assert row[6] == "Trang 4, Điều 3"
        assert "6.500 tỷ" in row[7]
        assert row[8] == "reviewer_test"

    def test_pipeline_never_overwrites_manual_curation(self, test_db):
        """Bảo đảm pipeline bóc tách tự động KHÔNG BAO GIỜ ghi đè lên bản ghi có is_manually_overridden = 1."""
        from src.layer2_silver_curation.filings_ocr.overnight_pdf_orchestrator import _worker_process_filing

        # 1. Chèn bản ghi đã được người dùng gán tay
        conn = sqlite3.connect(test_db)
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO silver_filing_summary (
                file_id, symbol, fiscal_year, report_period, doc_type, file_name, file_path,
                profit_before_tax_target, dividend_cash_rate, total_pages, pages_processed,
                status, updated_at, verification_status, is_manually_overridden
            ) VALUES (
                'protected_file_001', 'ACB', 2013, 'ANNUAL', 'AGM_RESOLUTION', 'NQ_2013.pdf', '/path/NQ_2013.pdf',
                3000.0, 10.0, 5, 5, 'SUCCESS', '2026-01-01T00:00:00Z', 'MANUALLY_OVERRIDDEN', 1
            )
        """)
        conn.commit()
        conn.close()

        # 2. Giả lập worker chạy lại tệp này
        meta = {
            "file_id": "protected_file_001",
            "symbol": "ACB",
            "fiscal_year": 2013,
            "report_period": "ANNUAL",
            "doc_type": "AGM_RESOLUTION",
            "file_name": "NQ_2013.pdf",
            "file_path": "/path/NQ_2013.pdf"
        }
        res = _worker_process_filing((meta, test_db, 10))

        # Phải trả về SKIPPED_MANUAL_OVERRIDE hoặc SKIPPED_IDEMPOTENT
        assert "SKIPPED" in res["status"]

        # Kiểm tra CSDL: Giá trị gán tay 3.000 tỷ vẫn nguyên vẹn
        conn = sqlite3.connect(test_db)
        cur = conn.cursor()
        cur.execute("SELECT profit_before_tax_target, is_manually_overridden FROM silver_filing_summary WHERE file_id = 'protected_file_001'")
        pbt, overridden = cur.fetchone()
        conn.close()

        assert pbt == 3000.0
        assert overridden == 1


class TestBidirectionalOcrSampling:
    """Kiểm tra cơ chế chọn trang OCR 2 đầu (Bi-directional Head-Tail Window) cho tệp scan nhiều trang."""

    def test_bi_directional_sampling_head_and_tail(self, tmp_path):
        import fitz
        from unittest.mock import patch
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import PdfExtractionEngine

        # Tạo tệp PDF 30 trang scan (không có text layer)
        pdf_file = tmp_path / "long_scan_document.pdf"
        doc = fitz.open()
        for i in range(30):
            p = doc.new_page(width=595, height=842)
            # Trang 15 có một chút digital text để kiểm tra Fast-Path miễn phí
            if i == 14:
                p.insert_text((50, 100), "Trang so 15 nay co digital text layer day du de kich hoat Fast-Path vuot qua gioi han OCR", fontsize=12)
            else:
                p.draw_rect(fitz.Rect(50, 50, 400, 600), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))
        doc.save(str(pdf_file))
        doc.close()

        engine = PdfExtractionEngine()

        # Mock _run_ocr_on_page để test chạy nhanh mà không cần load ONNX
        with patch.object(engine, "_run_ocr_on_page", return_value=("OCR_TEXT_PAGE", 0.95, [])) as mock_ocr:
            # Chỉ cho phép OCR tối đa 6 trang scan
            results = engine.extract_document(
                file_path=str(pdf_file),
                file_id="long_doc_001",
                symbol="BID",
                fiscal_year=2026,
                doc_type="AGM_RESOLUTION",
                max_pages_to_ocr=6
            )

            assert len(results) == 30

            # Trang 15 có digital text -> TEXT_FASTPATH
            assert results[14].extraction_mode == "TEXT_FASTPATH"
            assert "Trang so 15 nay co digital text" in results[14].page_text

            # 6 trang scan được chọn: Head 2 trang (trang 1, 2) + Tail 4 trang (trang 27, 28, 29, 30)
            assert results[0].extraction_mode == "RAPID_OCR"
            assert results[1].extraction_mode == "RAPID_OCR"

            # Các trang giữa phải là SKIPPED_MAX_PAGES
            assert results[2].extraction_mode == "SKIPPED_MAX_PAGES"
            assert results[10].extraction_mode == "SKIPPED_MAX_PAGES"
            assert results[25].extraction_mode == "SKIPPED_MAX_PAGES"

            # 4 trang cuối phải được OCR (để bắt Nghị quyết & Bảng chỉ tiêu ở cuối tài liệu)
            assert results[26].extraction_mode == "RAPID_OCR"
            assert results[27].extraction_mode == "RAPID_OCR"
            assert results[28].extraction_mode == "RAPID_OCR"
            assert results[29].extraction_mode == "RAPID_OCR"

            # Tổng số lần gọi OCR đúng bằng 6
            assert mock_ocr.call_count == 6
