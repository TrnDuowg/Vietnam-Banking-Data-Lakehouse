"""Unit test suite for CAMELS Sparsity Remediation & Multimodal Note Extraction (feat-006).

Validates:
1. Ground-truth schema of `gold.fact_camels_ratios` containing `confidence_score`,
   `confidence_badge`, `is_car_carried_forward`, and `is_npl_carried_forward`.
2. Sanity bounds and target exclusion in `silver_filings_extracted_metrics.parquet`.
3. Serving API `/api/financials/{symbol}/ratios` exposing confidence metrics.
"""

from pathlib import Path
import duckdb
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from config.paths import DUCKDB_LAKEHOUSE_PATH, SILVER_FILINGS_EXTRACTED_DIR
from src.serving.api import app

client = TestClient(app)


def test_camels_gold_has_confidence_fields_and_forward_fill_flags():
    """Verify gold.fact_camels_ratios contains the 4 new sparsity & confidence governance columns."""
    assert DUCKDB_LAKEHOUSE_PATH.exists(), f"Lakehouse DuckDB not found at {DUCKDB_LAKEHOUSE_PATH}"
    con = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=True)
    try:
        cols = {
            r[0]
            for r in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = 'gold' AND table_name = 'fact_camels_ratios'"
            ).fetchall()
        }
        required_new_cols = {
            "confidence_score",
            "confidence_badge",
            "is_car_carried_forward",
            "is_npl_carried_forward",
        }
        missing = required_new_cols - cols
        assert not missing, f"Missing required CAMELS confidence columns: {missing}"

        # Check confidence score bounds [0.0, 1.0]
        stats = con.execute("""
            SELECT 
                COUNT(*) as total,
                MIN(confidence_score) as min_kappa,
                MAX(confidence_score) as max_kappa,
                SUM(CASE WHEN is_car_carried_forward THEN 1 ELSE 0 END) as car_carried,
                SUM(CASE WHEN is_npl_carried_forward THEN 1 ELSE 0 END) as npl_carried,
                COUNT(DISTINCT confidence_badge) as badge_types
            FROM gold.fact_camels_ratios
        """).fetchone()

        assert stats[0] >= 1835, f"Expected at least 1,835 rows, got {stats[0]}"
        assert 0.0 <= stats[1] <= 1.0, f"Invalid min confidence score: {stats[1]}"
        assert 0.0 <= stats[2] <= 1.0, f"Invalid max confidence score: {stats[2]}"
        assert stats[3] > 0, "Expected at least 1 record with carried-forward CAR"
        assert stats[4] > 0, "Expected at least 1 record with carried-forward NPL"

        badges = {
            r[0]
            for r in con.execute("SELECT DISTINCT confidence_badge FROM gold.fact_camels_ratios").fetchall()
        }
        assert badges.issubset({"CONFIDENCE_HIGH", "CONFIDENCE_PARTIAL", "INSUFFICIENT_DISCLOSURE"}), (
            f"Unexpected badge in: {badges}"
        )
    finally:
        con.close()


def test_camels_filing_metrics_extractor_sanity_bounds():
    """Verify extracted metrics in silver_filings_extracted_metrics satisfy realistic banking bounds."""
    extracted_pq = SILVER_FILINGS_EXTRACTED_DIR / "silver_filings_extracted_metrics.parquet"
    assert extracted_pq.exists(), f"Missing extracted metrics parquet at {extracted_pq}"

    con = duckdb.connect()
    try:
        esc = extracted_pq.as_posix()
        df = con.execute(f"""
            SELECT 
                COUNT(*) as total,
                MIN(npl_pct) as min_npl, MAX(npl_pct) as max_npl,
                MIN(car_pct) as min_car, MAX(car_pct) as max_car,
                MIN(casa_pct) as min_casa, MAX(casa_pct) as max_casa
            FROM read_parquet('{esc}')
        """).df()

        assert df["total"].iloc[0] >= 200
        # NPL sanity range: 0.1% to 25.0%
        assert pd.notna(df["min_npl"].iloc[0])
        assert df["min_npl"].iloc[0] >= 0.1
        assert df["max_npl"].iloc[0] <= 25.0
        # CAR sanity range: 6.0% to 25.0%
        assert pd.notna(df["min_car"].iloc[0])
        assert df["min_car"].iloc[0] >= 6.0
        assert df["max_car"].iloc[0] <= 25.0
        # CASA sanity range: 5.0% to 65.0%
        assert pd.notna(df["min_casa"].iloc[0])
        assert df["min_casa"].iloc[0] >= 5.0
        assert df["max_casa"].iloc[0] <= 65.0
    finally:
        con.close()


def test_serving_api_exposes_camels_confidence_and_carried_flags():
    """Verify FastAPI serving layer returns confidence metrics in /api/financials/{symbol}/ratios."""
    res = client.get("/api/financials/VCB/ratios?period_type=QUARTERLY")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["count"] > 0

    first_item = data["ratios"][0]
    assert "confidence_score" in first_item
    assert "confidence_badge" in first_item
    assert "is_car_carried_forward" in first_item
    assert "is_npl_carried_forward" in first_item

    assert first_item["confidence_badge"] in ("CONFIDENCE_HIGH", "CONFIDENCE_PARTIAL", "INSUFFICIENT_DISCLOSURE")
    if first_item["confidence_score"] is not None:
        assert 0.0 <= first_item["confidence_score"] <= 1.0


def test_leaderboard_exposes_provenance_invariants():
    """Verify /api/market/leaderboard satisfies bidirectional provenance invariants across all 27 banks."""
    import re

    res = client.get("/api/market/leaderboard")
    assert res.status_code == 200
    items = res.json()
    assert len(items) == 27

    period_re = re.compile(r"^Q[1-4]/\d{4}$")
    for metric in ("casa", "npl", "car"):
        period_key = f"{metric}_period"
        flag_key = f"is_{metric}_carried_forward"
        for row in items:
            sym = row["symbol"]
            assert period_key in row and flag_key in row, f"Missing {metric} provenance for {sym}"
            if row[metric] is None:
                assert row[period_key] is None, f"Non-null {period_key} with null {metric} for {sym}"
                assert row[flag_key] is None, f"Non-null {flag_key} with null {metric} for {sym}"
            else:
                assert isinstance(row[period_key], str) and period_re.match(row[period_key]), (
                    f"Invalid {period_key}={row[period_key]!r} for {sym}"
                )
                assert isinstance(row[flag_key], bool), f"Non-bool {flag_key} for {sym}"
