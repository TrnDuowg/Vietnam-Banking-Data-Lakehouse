"""TDD unit tests for DuckDB out-of-core idempotent Bronze append (`bronze_append.py`)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def test_bronze_append_creates_file_with_audit_envelope_and_no_filtering(tmp_path: Path):
    from src.layer1_bronze_ingestion.bronze_append import append_bronze_parquet_idempotent

    target = tmp_path / "02_bronze_raw" / "news_articles" / "bronze_news_articles.parquet"
    incoming = pd.DataFrame(
        [
            {"article_id": "a1", "title": "Giá vàng SJC hôm nay tăng mạnh", "url": "https://cafef.vn/1"},
            {"article_id": "a2", "title": "NHNN bơm thanh khoản OMO", "url": "https://cafef.vn/2"},
        ]
    )

    res = append_bronze_parquet_idempotent(
        incoming,
        target,
        source_name="cafef_rss",
        source_url_col="url",
        key_cols=("article_id",),
        schema_version="v2.0",
    )

    assert res.existing_rows == 0
    assert res.incoming_rows == 2
    assert res.appended_rows == 2
    assert res.total_rows == 2
    assert target.exists()

    written = pd.read_parquet(target)
    # Zero business filtering in Bronze: spam headline must remain raw & reproducible
    assert len(written) == 2
    assert set(written["article_id"]) == {"a1", "a2"}
    for col in ("_id", "_source", "_ingested_at", "_source_url", "_payload_hash", "_schema_version"):
        assert col in written.columns, f"Missing Audit Envelope column {col}"
    assert (written["_source"] == "cafef_rss").all()
    assert (written["_schema_version"] == "v2.0").all()


def test_bronze_append_is_idempotent_and_preserves_existing_schema(tmp_path: Path):
    from src.layer1_bronze_ingestion.bronze_append import append_bronze_parquet_idempotent

    target = tmp_path / "bronze_market_bars.parquet"
    batch1 = pd.DataFrame(
        [
            {"symbol": "VCB", "timeframe": "1D", "timestamp": "2026-12-28 09:00:00", "close": 90.0},
            {"symbol": "TCB", "timeframe": "1D", "timestamp": "2026-12-28 09:00:00", "close": 24.0},
        ]
    )
    r1 = append_bronze_parquet_idempotent(
        batch1, target, source_name="dnse_entrade", key_cols=("symbol", "timeframe", "timestamp")
    )
    assert r1.appended_rows == 2

    # Re-run exact same batch -> appended_rows == 0
    r2 = append_bronze_parquet_idempotent(
        batch1, target, source_name="dnse_entrade", key_cols=("symbol", "timeframe", "timestamp")
    )
    assert r2.existing_rows == 2
    assert r2.appended_rows == 0
    assert r2.total_rows == 2

    # Append overlapping batch with 1 new row and 1 existing row -> appended_rows == 1
    batch2 = pd.DataFrame(
        [
            {"symbol": "VCB", "timeframe": "1D", "timestamp": "2026-12-28 09:00:00", "close": 90.0},
            {"symbol": "VCB", "timeframe": "1D", "timestamp": "2026-12-29 09:00:00", "close": 91.5},
        ]
    )
    r3 = append_bronze_parquet_idempotent(
        batch2, target, source_name="dnse_entrade", key_cols=("symbol", "timeframe", "timestamp")
    )
    assert r3.existing_rows == 2
    assert r3.appended_rows == 1
    assert r3.total_rows == 3

    final_df = pd.read_parquet(target)
    assert len(final_df) == 3
    assert set(zip(final_df["symbol"], final_df["timestamp"])) == {
        ("VCB", "2026-12-28 09:00:00"),
        ("TCB", "2026-12-28 09:00:00"),
        ("VCB", "2026-12-29 09:00:00"),
    }


def test_bronze_append_handles_existing_file_without_envelope_columns(tmp_path: Path):
    from src.layer1_bronze_ingestion.bronze_append import append_bronze_parquet_idempotent

    target = tmp_path / "legacy_macro.parquet"
    legacy = pd.DataFrame(
        [{"indicator_code": "VNIBOR_ON", "effective_date": "2026-12-28", "value": 4.1}]
    )
    legacy.to_parquet(target, index=False)

    incoming = pd.DataFrame(
        [
            {"indicator_code": "VNIBOR_ON", "effective_date": "2026-12-28", "value": 4.1},
            {"indicator_code": "VNIBOR_ON", "effective_date": "2026-12-29", "value": 4.3},
        ]
    )
    res = append_bronze_parquet_idempotent(
        incoming,
        target,
        source_name="wichart_lslnh",
        key_cols=("indicator_code", "effective_date"),
    )
    assert res.existing_rows == 1
    assert res.appended_rows == 1
    assert res.total_rows == 2
    assert len(pd.read_parquet(target)) == 2


def test_bronze_append_handles_array_and_list_columns(tmp_path: Path):
    import numpy as np
    from src.layer1_bronze_ingestion.bronze_append import append_bronze_parquet_idempotent

    target = tmp_path / "bronze_news_arrays.parquet"
    df = pd.DataFrame(
        [
            {"article_id": "a1", "title": "T1", "tags": np.array([], dtype=object)},
            {"article_id": "a2", "title": "T2", "tags": ["VCB", "TCB"]},
        ]
    )
    r1 = append_bronze_parquet_idempotent(df, target, source_name="test_src", key_cols=("article_id",))
    assert r1.appended_rows == 2
    r2 = append_bronze_parquet_idempotent(df, target, source_name="test_src", key_cols=("article_id",))
    assert r2.appended_rows == 0


def test_bronze_append_fails_closed_when_key_cols_missing_in_existing(tmp_path: Path):
    import pytest
    from src.layer1_bronze_ingestion.bronze_append import append_bronze_parquet_idempotent

    target = tmp_path / "wrong_schema.parquet"
    pd.DataFrame([{"ticker": "VCB", "resolution": "1D"}]).to_parquet(target, index=False)
    incoming = pd.DataFrame([{"symbol": "VCB", "timeframe": "1D"}])
    with pytest.raises(ValueError, match="Bronze schema key mismatch"):
        append_bronze_parquet_idempotent(
            incoming, target, source_name="test_src", key_cols=("symbol", "timeframe")
        )


def test_bronze_append_drains_duckdb_results_for_v2_compatibility():
    """DuckDB 2.0+ raises ResourceInUseException on register() after an unfinished fetchone()."""
    src_path = Path(__file__).resolve().parents[2] / "src" / "layer1_bronze_ingestion" / "bronze_append.py"
    src_text = src_path.read_text(encoding="utf-8")
    assert ".fetchone(" not in src_text
    assert ".fetchall()" in src_text


def test_bronze_append_matches_varchar_list_column_in_news_schema(tmp_path: Path):
    """Ensure incoming rows with `tagged_tickers: []` append cleanly into VARCHAR[] Parquet."""
    from src.layer1_bronze_ingestion.bronze_append import append_bronze_parquet_idempotent

    target = tmp_path / "bronze_news_schema.parquet"
    hist_df = pd.DataFrame([{"source_url": "https://example.com/1", "title": "Old", "tagged_tickers": ["VCB"]}])
    append_bronze_parquet_idempotent(hist_df, target, source_name="hist", key_cols=("source_url",))

    new_df = pd.DataFrame([{"source_url": "https://example.com/2", "title": "New", "tagged_tickers": []}])
    res = append_bronze_parquet_idempotent(new_df, target, source_name="daily", key_cols=("source_url",))
    assert res.appended_rows == 1
    assert res.total_rows == 2


