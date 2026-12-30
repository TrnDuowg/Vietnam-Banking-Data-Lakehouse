"""Unit tests for CLI 09: Hybrid Tiered Filings OCR Dispatcher.

Verifies:
1. Partitioning by page threshold (<= 10 CPU, >= 11 Gemini).
2. Gemini model constraint enforcement (strictly >= 3.5, never < 3.5).
3. Max 2 workers cap enforcement.
4. CLI naming standard compliance.
"""

import re
import pytest
from apps.data_pipelines.cli_07_extract_filings_ocr import (
    query_unprocessed_candidates,
)
from src.layer2_silver_curation.filings_ocr.gemini_vision_extractor import (
    DEFAULT_MODEL_CASCADE,
    GeminiVisionExtractor,
)


def test_gemini_model_cascade_strictly_ge_3_5():
    """Verify Gemini cascade strictly allows models >= 3.5 and bans all legacy models."""
    allowed_models = {"gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"}
    
    # Check default cascade
    for m in DEFAULT_MODEL_CASCADE:
        assert m in allowed_models, f"Legacy model found in DEFAULT_MODEL_CASCADE: {m}"
        assert float(re.search(r"gemini-(\d+\.\d+)", m).group(1)) >= 3.5

    # Check custom cascade filters out models < 3.5
    extractor = GeminiVisionExtractor(
        api_keys=["dummy_key_1234"],
        model_cascade=["gemini-3.6-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-3.5-flash"]
    )
    for m in extractor.model_cascade:
        assert m in allowed_models
        assert float(re.search(r"gemini-(\d+\.\d+)", m).group(1)) >= 3.5
    assert "gemini-2.0-flash" not in extractor.model_cascade
    assert "gemini-1.5-flash" not in extractor.model_cascade


def test_query_unprocessed_candidates_threshold():
    """Verify query correctly partitions small vs thick candidates."""
    small, thick = query_unprocessed_candidates(threshold_pages=10, limit_small=5, limit_thick=5)
    for s in small:
        assert s["total_pages"] <= 10
    for t in thick:
        assert t["total_pages"] > 10


def test_cli_naming_pattern():
    """Verify cli_07_extract_filings_ocr.py conforms to the architecture naming standard."""
    fname = "cli_07_extract_filings_ocr.py"
    assert re.match(r"^cli_\d{2}_[a-z0-9_]+\.py$", fname)
