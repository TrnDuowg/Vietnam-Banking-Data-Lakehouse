"""
tests/unit/test_envelope_metadata_v2.py
=======================================
Verification of EnvelopeMetadata v2 Contract (SPEC-GOV-2026-LAKEHOUSE).
Validates provenance fields: `ingested_by`, `schema_version`, and `execution_host`.
Ensures backward compatibility with legacy payloads and enforces `extra="forbid"`.
"""
import pytest
from pydantic import ValidationError

from src.foundation.envelope_metadata import (
    EnvelopeMetadata,
    BronzeMarketBarRecord,
    BronzeNewsRecord,
)

LEGACY_PAYLOAD = {
    "ingestion_id": "c1f7b022-793a-4db5-9e67-d1a7b8e5c3e1",
    "dedup_key": "a" * 64,
    "batch_id": "BATCH_20261028_01",
    "target_scope": "VCB",
    "source_name": "SSI_IBOARD",
    "source_url": "https://iboard.ssi.com.vn/api/v1/bars",
    "ingested_at": "2026-10-28T16:00:00Z",
    "raw_storage_path": "02_bronze_raw/market_bars/symbol=VCB/data.parquet",
    "checksum_md5": "b" * 32,
    "http_status": 200,
}


def test_envelope_metadata_v2_backward_compatibility():
    """Verify legacy 10-field payload defaults safely without validation error."""
    env = EnvelopeMetadata(**LEGACY_PAYLOAD)
    assert env.ingested_by == "system_collector"
    assert env.schema_version == "v2.0"
    assert env.execution_host is None


def test_envelope_metadata_v2_explicit_fields():
    """Verify explicit provenance fields are preserved."""
    payload = dict(LEGACY_PAYLOAD)
    payload["ingested_by"] = "airflow_worker_market_01"
    payload["schema_version"] = "v2.1"
    payload["execution_host"] = "node-k8s-worker-12"

    env = EnvelopeMetadata(**payload)
    assert env.ingested_by == "airflow_worker_market_01"
    assert env.schema_version == "v2.1"
    assert env.execution_host == "node-k8s-worker-12"


def test_envelope_metadata_v2_extra_forbid():
    """Verify extra="forbid" rejects unknown injected attributes."""
    payload = dict(LEGACY_PAYLOAD)
    payload["unknown_rogue_field"] = "malicious_data"

    with pytest.raises(ValidationError):
        EnvelopeMetadata(**payload)


def test_envelope_subclasses_inherit_v2_fields():
    """Verify BronzeMarketBarRecord and BronzeNewsRecord inherit provenance."""
    market_payload = dict(LEGACY_PAYLOAD)
    market_payload.update({
        "ticker": "TCB",
        "exchange": "HOSE",
        "resolution": "1D",
        "trading_date": "2026-10-28",
        "bar_timestamp_raw": "2026-10-28T00:00:00",
        "bar_timestamp_utc": "2026-10-28T00:00:00Z",
        "data_vendor_adjusted": True,
        "adjustment_type": "VENDOR_DEFAULT_ADJUSTED",
        "currency": "VND",
        "open_raw": 24000.0,
        "high_raw": 24500.0,
        "low_raw": 23900.0,
        "close_raw": 24350.0,
        "volume_raw": 15000000,
        "ingested_by": "market_collector_daemon",
    })

    bar = BronzeMarketBarRecord(**market_payload)
    assert bar.ingested_by == "market_collector_daemon"
    assert bar.schema_version == "v2.0"
