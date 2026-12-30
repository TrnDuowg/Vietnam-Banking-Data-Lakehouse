"""Unit tests for SPEC_24: Data Collection & BCQT Appendix Extraction Coverage."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest


def test_ownership_collector_captures_shareholder_code_and_leadership():
    """OwnershipCollector must preserve CafeF shareholder Code and fetch 4-group leadership."""
    from src.layer1_bronze_ingestion.ownership_collector import OwnershipCollector

    col = OwnershipCollector(timeout=5, delay=0.0)
    mock_session = MagicMock()

    def _fake_get(url: str, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if "CoCauSoHuu.ashx" in url:
            resp.json.return_value = {
                "Data": {
                    "CoDongSoHuu": [
                        {
                            "Code": "CEO_50216",
                            "Name": "Phạm Thu Hương",
                            "AssetVolume": "148.313.788",
                            "AssetRate": "4,96",
                            "UpdatedDate": "/Date(1784764800000)/",
                        },
                        {
                            "Code": "VNPOST",
                            "Name": "Tổng Công ty Bưu điện Việt Nam",
                            "AssetVolume": "195.400.000",
                            "AssetRate": "6,54",
                            "UpdatedDate": "14/05/2026",
                        },
                    ]
                }
            }
        elif "ListCeo.ashx" in url:
            resp.json.return_value = {
                "Data": [
                    {
                        "Type": 1,
                        "GroupName": "Hội đồng quản trị",
                        "values": [
                            {
                                "CeoCode": "CEO_85638",
                                "Name": "Ông Nguyễn Thanh Tùng",
                                "Position": "Chủ tịch HĐQT",
                                "PositionOrder": 1,
                                "GroupID": 1,
                                "LinkCeoDetail": "/du-lieu/ceo/ceo_85638/nguyen-thanh-tung.chn?cs=vcb",
                                "old": 51,
                            }
                        ],
                    },
                    {
                        "Type": 3,
                        "GroupName": "Ban kiểm toán",
                        "values": [
                            {
                                "CeoCode": "CEO_51685",
                                "Name": "Bà Đinh Thị Thái",
                                "Position": "Trưởng BKS",
                                "PositionOrder": 1,
                                "GroupID": 3,
                                "LinkCeoDetail": "/du-lieu/ceo/ceo_51685/dinh-thi-thai.chn?cs=vcb",
                                "old": 50,
                            }
                        ],
                    },
                ]
            }
        else:
            resp.json.return_value = {"Data": {}}
        return resp

    mock_session.get.side_effect = _fake_get
    col.session = mock_session

    sh = col.fetch_shareholders("LPB")
    assert len(sh) == 2
    assert sh[0]["shareholder_code"] == "CEO_50216"
    assert sh[0]["ownership_pct"] == pytest.approx(4.96)
    assert sh[1]["shareholder_code"] == "VNPOST"

    leaders = col.fetch_leadership("VCB")
    assert len(leaders) == 2
    assert leaders[0]["ceo_code"] == "CEO_85638"
    assert leaders[0]["full_name"] == "Nguyễn Thanh Tùng"
    assert leaders[0]["board_group"] == "Hội đồng quản trị"
    assert leaders[1]["ceo_code"] == "CEO_51685"


def test_governance_filing_collector_filters_regulations_and_detects_1pct():
    """GovernanceFilingCollector distinguishes BCQT reports vs regulations and detects 1% disclosures."""
    from src.layer1_bronze_ingestion.governance_filing_collector import GovernanceFilingCollector

    gfc = GovernanceFilingCollector(timeout=5, delay=0.0)
    assert gfc.classify_event_title("VCB: Báo cáo tình hình quản trị 6 tháng đầu năm 2026") == "CORPORATE_GOVERNANCE"
    assert gfc.classify_event_title("CTG: Quy chế nội bộ về quản trị công ty sửa đổi") == "INTERNAL_REGULATION"
    assert gfc.classify_event_title("TCB: Công bố danh sách cổ đông sở hữu từ 1% vốn điều lệ trở lên") == "SHAREHOLDER_1PCT"
    assert gfc.classify_event_title("ABB: Nghị quyết HĐQT về chi trả cổ tức") == "OTHER"

    html = """
    <div id="divEvents">
      <ul class="News_Title_Link">
        <li><span class="time">30/07/2026</span>
          <a href="/du-lieu/VCB-2941603/vcb-bao-cao-tinh-hinh-quan-tri-6-thang-dau-nam-2026.chn">VCB: Báo cáo tình hình quản trị 6 tháng đầu năm 2026</a>
        </li>
      </ul>
    </div>
    """
    events = gfc.parse_cafef_event_list(html, symbol="VCB")
    assert len(events) == 1
    assert events[0]["event_kind"] == "CORPORATE_GOVERNANCE"
    assert events[0]["published_date"] == "2026-07-30"


def test_bcqt_extractor_issuer_gate_and_pii_masking():
    """Extractor must quarantine mismatched issuers (TBC in TCB, STG in CTG) and mask PII."""
    from src.layer2_silver_curation.governance_appendix_extractor import (
        hash_and_mask_id,
        verify_issuer_authenticity,
    )

    ok_stg, reason_stg = verify_issuer_authenticity(
        expected_symbol="CTG",
        extracted_bank_name="Công ty Cổ phần Kho vận Miền Nam",
        file_name="CTG_2026_CORPORATE_GOVERNANCE_ctg-quy-che-noi-bo-ve-quan-tri-cong-ty-0.pdf",
        page1_text="CÔNG TY CP KHO VẬN MIỀN NAM (STG) CÔNG BỐ THÔNG TIN BẤT THƯỜNG",
    )
    assert ok_stg is False
    assert reason_stg in ("INTERNAL_REGULATION", "ISSUER_MISMATCH")

    ok_tbc, reason_tbc = verify_issuer_authenticity(
        expected_symbol="TCB",
        extracted_bank_name="Công ty cổ phần Thủy điện Thác Bà",
        file_name="TCB_2021_CORPORATE_GOVERNANCE_tbc.pdf",
        page1_text="Báo cáo tổng kết tình hình quản trị năm 2021 của Công ty cổ phần Thủy điện Thác Bà (TBC)",
    )
    assert ok_tbc is False
    assert reason_tbc == "ISSUER_MISMATCH"

    ok_vcb, reason_vcb = verify_issuer_authenticity(
        expected_symbol="VCB",
        extracted_bank_name="Ngân hàng TMCP Ngoại thương Việt Nam",
        file_name="VCB_2025_CORPORATE_GOVERNANCE_bcqt.pdf",
        page1_text="NGÂN HÀNG TMCP NGOẠI THƯƠNG VIỆT NAM - Báo cáo tình hình quản trị công ty",
    )
    assert ok_vcb is True
    assert reason_vcb == "OK"

    p_hash, p_masked = hash_and_mask_id("001085012345")
    assert len(p_hash) == 64
    assert "085012" not in p_hash
    assert "085012" not in p_masked
    assert p_masked == "001******45"


def test_unicode_text_layer_quality_detector():
    """Corrupted hidden OCR text ('cQxc noa xA') must be rejected in favor of Vision/OCR."""
    from src.layer2_silver_curation.governance_appendix_extractor import is_clean_vietnamese_text

    assert is_clean_vietnamese_text(
        "NGÂN HÀNG TMCP NGOẠI THƯƠNG VIỆT NAM BÁO CÁO TÌNH HÌNH QUẢN TRỊ CÔNG TY NĂM 2025 "
        "Phụ lục I: Danh sách người nội bộ Hội đồng quản trị Ban Kiểm soát Tổng Giám đốc cổ phần"
    ) is True
    assert is_clean_vietnamese_text(
        "NGAN HANG TMCP A CHAU si;: J 5A 3 3 t cv-v PHDQT. 2 s cQxc noa xA npr cuil xcuiA"
    ) is False
    assert is_clean_vietnamese_text("") is False


def test_shareholder_1pct_extractor_normalizes_and_deduplicates():
    """Shareholder1PctExtractor filters >= 1% rows, infers PERSON vs ORGANIZATION, and deduplicates."""
    import pandas as pd
    from src.layer2_silver_curation.shareholder_1pct_extractor import (
        Shareholder1PctExtractor,
        infer_entity_type,
    )

    assert infer_entity_type("Ngân hàng Mizuho", "") == "ORGANIZATION"
    assert infer_entity_type("Phạm Thu Hương", "CEO_50216") == "PERSON"

    df_own = pd.DataFrame(
        [
            {"symbol": "LPB", "shareholder_code": "CEO_50216", "shareholder_name": "Phạm Thu Hương", "shares_held": 148000000.0, "ownership_pct": 4.96, "updated_date": "2026-07-23"},
            {"symbol": "LPB", "shareholder_code": "CEO_999", "shareholder_name": "Cá nhân nhỏ", "shares_held": 10000.0, "ownership_pct": 0.01, "updated_date": "2026-07-23"},
        ]
    )
    ext = Shareholder1PctExtractor()
    rows = ext.from_ownership_dataframe(df_own)
    assert len(rows) == 1
    assert rows[0]["shareholder_code"] == "CEO_50216"
    assert rows[0]["entity_type"] == "PERSON"
    merged = ext.build_merged_table(rows + rows)
    assert len(merged) == 1


def test_mixed_cover_letter_pdf_rejects_text_fastpath(tmp_path: Path):
    """PDF with clean Vietnamese text ONLY on page 1 and scanned images on pages 2..10 must use Vision, not Text Fast-Path."""
    import pymupdf
    from unittest.mock import MagicMock
    from src.layer2_silver_curation.governance_appendix_extractor import (
        GovernanceAppendixExtractor,
        GovernanceReportExtractionSchema,
    )

    pdf_path = tmp_path / "VCB_2026_CORPORATE_GOVERNANCE_mixed.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (50, 50),
        "NGAN HANG TMCP NGOAI THUONG VIET NAM BAO CAO TINH HINH QUAN TRI CONG TY NAM 2026 "
        "Hoi dong quan tri Ban Kiem soat Tong Giam doc Phu luc co dong nguoi noi bo",
    )
    for _ in range(9):
        doc.new_page()  # blank/scanned pages with 0 text
    doc.save(pdf_path)
    doc.close()

    mock_pool = MagicMock()
    ext = GovernanceAppendixExtractor(key_pool=mock_pool, min_call_delay_sec=0.0)
    ext._call_gemini_on_text_slice = MagicMock(side_effect=AssertionError("Must NOT use text fast-path on mixed PDF"))
    ext._call_gemini_on_pdf_slice = MagicMock(
        return_value=GovernanceReportExtractionSchema(
            issuing_bank_name="Ngân hàng TMCP Ngoại thương Việt Nam",
            is_valid_governance_report=True,
            report_period="6M",
            fiscal_year=2026,
            audit_flag="VERIFIED_CLEAR",
        )
    )
    res = ext.extract_single_pdf("f_mix", "VCB", 2026, str(pdf_path), pdf_path.name)
    assert res["status"] == "SUCCESS"
    ext._call_gemini_on_pdf_slice.assert_called_once()


def test_bilingual_tabular_pdf_uses_text_fastpath_and_blocks_digit_ocr(tmp_path: Path):
    """Clean bilingual/tabular PDFs (English + VN pages) use Text Fast-Path while 'ng6n' OCR gibberish is blocked."""
    import pymupdf
    from unittest.mock import MagicMock
    from src.layer2_silver_curation.governance_appendix_extractor import (
        GovernanceAppendixExtractor,
        GovernanceReportExtractionSchema,
        is_clean_page_text,
    )

    assert is_clean_page_text("NGAN HANG ng6n h6ng ViQt Nam Qu6c gia c6ng ty 2025 h6i d6ng qu4n tri") is False

    pdf_path = tmp_path / "EIB_2025_CORPORATE_GOVERNANCE_bilingual.pdf"
    doc = pymupdf.open()
    rect = pymupdf.Rect(20, 20, 560, 800)
    for i in range(12):
        pg = doc.new_page()
        if i % 2 == 0:
            pg.insert_htmlbox(
                rect,
                "NGÂN HÀNG TMCP XUẤT NHẬP KHẨU VIỆT NAM BÁO CÁO TÌNH HÌNH QUẢN TRỊ CÔNG TY NĂM 2025 "
                "Danh sách người nội bộ Hội đồng quản trị Ban Kiểm soát Tổng Giám đốc cổ phần biểu quyết",
            )
        else:
            pg.insert_htmlbox(
                rect,
                "No. Name of Individual / Organization Securities trading account Position / Relations "
                "ID Number Issue Date Place of issue Shares held Ownership percentage Appendix",
            )
    doc.save(pdf_path)
    doc.close()

    mock_pool = MagicMock()
    ext = GovernanceAppendixExtractor(key_pool=mock_pool, min_call_delay_sec=0.0)
    ext._call_gemini_on_pdf_slice = MagicMock(side_effect=AssertionError("Must use Text Fast-Path on clean bilingual PDF"))
    ext._call_gemini_on_text_slice = MagicMock(
        return_value=GovernanceReportExtractionSchema(
            issuing_bank_name="Ngân hàng TMCP Xuất Nhập Khẩu Việt Nam",
            is_valid_governance_report=True,
            report_period="FY",
            fiscal_year=2025,
            audit_flag="VERIFIED_CLEAR",
        )
    )
    res = ext.extract_single_pdf("f_bi", "EIB", 2025, str(pdf_path), pdf_path.name)
    assert res["status"] == "SUCCESS"
    ext._call_gemini_on_text_slice.assert_called_once()


def test_retry_delay_and_per_pair_cooldown_rotation():
    """PerDay 429 must yield long cooldown (6h) and rotate only the exhausted (key, model) pair."""
    from unittest.mock import MagicMock
    from src.layer2_silver_curation.governance_appendix_extractor import GovernanceAppendixExtractor

    mock_pool = MagicMock()
    mock_pool.keys = ["KEY_A", "KEY_B"]
    ext = GovernanceAppendixExtractor(
        key_pool=mock_pool,
        model_cascade=["gemini-3-flash-preview", "gemini-3.5-flash-lite"],
        min_call_delay_sec=0.0,
    )
    per_day_msg = "Please retry in 20h26m20s. quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier retryDelay: '73580s'"
    assert ext._extract_retry_delay(per_day_msg) >= 21600
    assert ext._extract_retry_delay("retryDelay: '18s'") == 21

    ext._mark_pair_cooldown("KEY_A", "gemini-3-flash-preview", 21600)
    k1, m1, w1, cd1 = ext._acquire_key_model_pair()
    assert (k1, m1, w1, cd1) == ("KEY_B", "gemini-3-flash-preview", 0.0, False)

    ext._mark_pair_cooldown("KEY_B", "gemini-3-flash-preview", 21600)
    k2, m2, w2, cd2 = ext._acquire_key_model_pair()
    assert m2 == "gemini-3.5-flash-lite" and w2 == 0.0 and cd2 is False

    # Verify global spacing returns is_cooldown=False even when slot wait > min_call_delay_sec
    ext2 = GovernanceAppendixExtractor(
        key_pool=mock_pool,
        model_cascade=["gemini-3.5-flash-lite"],
        min_call_delay_sec=5.0,
    )
    _, _, w_a, cd_a = ext2._acquire_key_model_pair()
    _, _, w_b, cd_b = ext2._acquire_key_model_pair()
    _, _, w_c, cd_c = ext2._acquire_key_model_pair()
    assert cd_a is False and cd_b is False and cd_c is False
    assert w_c >= w_b >= w_a


def test_slice_cache_resumes_partial_multi_slice_pdf(tmp_path: Path):
    """Completed slices persisted in slice_cache_path must be reused on resume without re-calling Gemini."""
    import pymupdf
    from unittest.mock import MagicMock
    from src.layer2_silver_curation.governance_appendix_extractor import (
        GovernanceAppendixExtractor,
        GovernanceInsiderRow,
        GovernanceReportExtractionSchema,
    )

    pdf_path = tmp_path / "LPB_2026_CORPORATE_GOVERNANCE_multi.pdf"
    doc = pymupdf.open()
    for _ in range(16):
        doc.new_page()
    doc.save(pdf_path)
    doc.close()

    cache_file = tmp_path / "slices.jsonl"
    shared_cache: dict = {}
    ext1 = GovernanceAppendixExtractor(
        key_pool=MagicMock(),
        chunk_pages=10,
        min_call_delay_sec=0.0,
        slice_cache_path=cache_file,
        slice_cache_map=shared_cache,
    )
    calls = {"n": 0}

    def _flaky_pdf(sl_path, sym, yr, lbl):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("Simulated 429 on slice 2")
        return GovernanceReportExtractionSchema(
            issuing_bank_name="Ngân hàng TMCP Lộc Phát Việt Nam",
            is_valid_governance_report=True,
            report_period="6M",
            fiscal_year=2026,
            insiders=[GovernanceInsiderRow(full_name="Nguyễn Văn A", position="Chủ tịch HĐQT", board_group="HDQT")],
            audit_flag="VERIFIED_CLEAR",
        )

    ext1._call_gemini_on_pdf_slice = _flaky_pdf
    with pytest.raises(RuntimeError, match="Simulated 429"):
        ext1.extract_single_pdf("f_lpb", "LPB", 2026, str(pdf_path), pdf_path.name)
    assert cache_file.exists() and len(shared_cache) == 1

    # Resume with second extractor reading same cache file -> slice 1 is skipped, only slice 2 runs!
    from src.layer2_silver_curation.filings_ocr.bcqt_slice_cache import _load_slice_cache

    loaded = _load_slice_cache(cache_file, set())
    ext2 = GovernanceAppendixExtractor(
        key_pool=MagicMock(),
        chunk_pages=10,
        min_call_delay_sec=0.0,
        slice_cache_path=cache_file,
        slice_cache_map=loaded,
    )
    resumed_calls = {"n": 0}

    def _ok_pdf(sl_path, sym, yr, lbl):
        resumed_calls["n"] += 1
        return GovernanceReportExtractionSchema(
            issuing_bank_name="Ngân hàng TMCP Lộc Phát Việt Nam",
            is_valid_governance_report=True,
            report_period="6M",
            fiscal_year=2026,
            audit_flag="VERIFIED_CLEAR",
        )

    ext2._call_gemini_on_pdf_slice = _ok_pdf
    res = ext2.extract_single_pdf("f_lpb", "LPB", 2026, str(pdf_path), pdf_path.name)
    assert res["status"] == "SUCCESS"
    assert resumed_calls["n"] == 1
    assert len(res["insiders"]) == 1
