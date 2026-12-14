# -*- coding: utf-8 -*-
"""
tests/unit/test_gemini_vision_extractor.py
-------------------------------------------
Unit tests for GeminiVisionExtractor schemas, KeyPool rotation, and anti-hallucination guardrails.
"""
import pytest
from pydantic import ValidationError

from src.layer2_silver_curation.filings_ocr.gemini_vision_extractor import (
    FinancialTargetRow,
    GovernanceResolutionItem,
    ScannedDocumentExtractionSchema,
    GeminiVisionExtractor,
    GeminiKeyPool,
)


def test_financial_target_row_validation():
    """Verify FinancialTargetRow schema correctly models financial targets."""
    row = FinancialTargetRow(
        indicator_name="Lợi nhuận trước thuế",
        target_value="42,000 tỷ VND",
        previous_year_value="38,000 tỷ VND",
        unit="TỶ_VND"
    )
    assert row.indicator_name == "Lợi nhuận trước thuế"
    assert row.target_value == "42,000 tỷ VND"
    assert row.unit == "TỶ_VND"


def test_governance_item_row_validation():
    """Verify GovernanceResolutionItem correctly captures resolutions."""
    item = GovernanceResolutionItem(
        item_number="Điều 1",
        title="Thông qua báo cáo HĐQT",
        approved_content="Thông qua toàn văn báo cáo kết quả hoạt động năm 2025.",
        approval_rate_pct=99.85
    )
    assert item.item_number == "Điều 1"
    assert item.approval_rate_pct == 99.85


def test_scanned_document_schema_audit_flag():
    """Verify ScannedDocumentExtractionSchema enforces valid audit flags."""
    doc = ScannedDocumentExtractionSchema(
        issuing_bank_name="Vietcombank",
        document_title="Nghị quyết HĐQT số 123/NQ-VCB",
        resolution_number="123/NQ-VCB",
        resolution_date="2026-04-15",
        audit_flag="VERIFIED_CLEAR",
        full_cleaned_text="Nội dung nghị quyết sạch...",
        financial_targets=[],
        governance_items=[]
    )
    assert doc.audit_flag == "VERIFIED_CLEAR"
    assert doc.issuing_bank_name == "Vietcombank"

    # Invalid audit flag should raise ValidationError
    with pytest.raises(ValidationError):
        ScannedDocumentExtractionSchema(
            issuing_bank_name="VCB",
            document_title="Test",
            audit_flag="INVALID_STATUS",
            full_cleaned_text="Text"
        )


def test_gemini_vision_extractor_keypool_initialization():
    """Verify GeminiVisionExtractor and GeminiKeyPool correctly handle API key pool."""
    keys = ["AIzaSyKey1", "AIzaSyKey2", "AIzaSyKey3"]
    extractor = GeminiVisionExtractor(api_keys=keys, model_name="gemini-3.8-flash")
    assert len(extractor.key_pool.keys) == 3
    assert extractor.model_name == "gemini-3.8-flash"

    # Test key rotation in KeyPool
    k1 = extractor.key_pool.get_next_key()
    assert k1 == "AIzaSyKey1"
    k2 = extractor.key_pool.get_next_key()
    assert k2 == "AIzaSyKey2"
    k3 = extractor.key_pool.get_next_key()
    assert k3 == "AIzaSyKey3"
    k4 = extractor.key_pool.get_next_key()
    assert k4 == "AIzaSyKey1"


def test_gemini_vision_extractor_cascade_order():
    """Verify GeminiVisionExtractor correctly configures the tiered cascade hierarchy."""
    extractor = GeminiVisionExtractor(api_keys=["k1"], model_name="gemini-3.8-flash")
    assert extractor.model_cascade == [
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
    ]

    extractor_custom = GeminiVisionExtractor(
        api_keys=["k1"],
        model_cascade=["gemini-3.7-flash", "gemini-3.5-flash"]
    )
    assert extractor_custom.model_cascade == ["gemini-3.7-flash", "gemini-3.5-flash"]

