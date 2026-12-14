"""
tests/unit/test_data_profiler.py
================================
Unit tests for Data Profiler, Drift Detector, and PII Scrubbing (SPEC-GOV-2026-LAKEHOUSE).
"""
import pytest
from pathlib import Path

from config.paths import META_DATA_DICTIONARY_PARQUET, MDM_BANKS_PARQUET
from src.layer2_silver_curation.data_profiler import (
    scrub_pii,
    profile_dataset,
    detect_data_drift,
)


def test_scrub_pii_vietnamese_entities():
    """Verify CCCD (12 digits), phone numbers, and emails are properly masked."""
    raw_text = (
        "Ông Nguyễn Văn A, số CCCD: 079196001234, số điện thoại: 0912345678, "
        "email: nguyen.a@vietcombank.com.vn đã nộp báo cáo kiểm toán."
    )
    scrubbed, redacted = scrub_pii(raw_text)

    assert "079196001234" not in scrubbed
    assert "[REDACTED_ID]" in scrubbed
    assert "0912345678" not in scrubbed
    assert "[REDACTED_PHONE]" in scrubbed
    assert "nguyen.a@vietcombank.com.vn" not in scrubbed
    assert "[REDACTED_EMAIL]" in scrubbed
    assert len(redacted) == 3


def test_profile_dataset_statistical_summary():
    """Verify profile_dataset extracts row count, null rates, and metrics."""
    assert MDM_BANKS_PARQUET.exists()
    profile = profile_dataset(MDM_BANKS_PARQUET)

    assert profile["row_count"] >= 27
    assert profile["column_count"] > 0
    assert "ticker" in profile["columns"]
    assert profile["columns"]["ticker"]["null_rate"] == 0.0


def test_detect_data_drift_mean_and_null_rate():
    """Verify drift detection alerts on significant mean and null rate shift."""
    baseline = {
        "columns": {
            "close_price": {"mean": 25000.0, "stddev": 1000.0, "null_rate": 0.01},
        }
    }
    # Current has mean shifted by 4000 (4 standard deviations) and null rate increased by 10%
    current = {
        "columns": {
            "close_price": {"mean": 29500.0, "stddev": 1200.0, "null_rate": 0.12},
        }
    }

    alerts = detect_data_drift(current, baseline, z_threshold=3.0, null_rate_tolerance=0.05)
    assert len(alerts) == 2

    alert_types = {a["alert_type"] for a in alerts}
    assert "NULL_RATE_DRIFT" in alert_types
    assert "DISTRIBUTION_MEAN_DRIFT" in alert_types
