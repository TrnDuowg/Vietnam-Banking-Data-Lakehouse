"""TDD unit tests for blocking pre-Gold WAP Data Quality gate (`pre_gold_dq_gate.py`)."""
from __future__ import annotations

from pathlib import Path

import duckdb


def _build_valid_staging_db(db_path: Path, *, bad_geometry: bool = False, dup_1d: bool = False, leak_news: bool = False, synthetic_macro: bool = False) -> None:
    con = duckdb.connect(str(db_path))
    for sch in ("mdm", "bronze", "silver", "quarantine", "gold"):
        con.execute(f"CREATE SCHEMA {sch};")

    con.execute("CREATE TABLE mdm.banks AS SELECT 'VCB' AS ticker UNION ALL SELECT 'SECTOR' AS ticker;")
    con.execute("CREATE TABLE mdm.vn_trading_calendar AS SELECT DATE '2026-12-29' AS date_id, 2026 AS year;")

    con.execute("CREATE TABLE bronze.market_bars AS SELECT 'REAL_API' AS data_tier;")
    con.execute("CREATE TABLE bronze.news_articles AS SELECT 'a1' AS article_id;")
    con.execute("CREATE TABLE bronze.ir_filings_metadata AS SELECT 'f1' AS filing_id;")
    con.execute("CREATE TABLE bronze.financial_statements AS SELECT 'VCB' AS symbol;")
    tier = "synthetic" if synthetic_macro else "REAL_API"
    con.execute(f"CREATE TABLE bronze.macro_indicators AS SELECT '{tier}' AS source_tier;")

    con.execute("CREATE TABLE silver.market_bars_clean AS SELECT 'VCB' AS symbol, '1D' AS timeframe, '2026-12-29 09:00:00' AS timestamp;")
    con.execute("CREATE TABLE quarantine.market_bars AS SELECT 'TCB' AS symbol, '1D' AS timeframe, '2026-12-29 09:00:00' AS timestamp;")
    con.execute("CREATE TABLE silver.news_articles_enriched AS SELECT 'a1' AS article_id;")
    q_news_id = "a1" if leak_news else "q999"
    con.execute(f"CREATE TABLE quarantine.news_articles AS SELECT '{q_news_id}' AS article_id;")
    con.execute("CREATE TABLE silver.financial_statements_std AS SELECT 'VCB' AS symbol, 2026 AS fiscal_year, 'Q3' AS fiscal_period, 'BS_001' AS item_code;")
    con.execute("CREATE TABLE quarantine.financial_items AS SELECT 'TCB' AS ticker, 2026 AS fiscal_year, 'Q3' AS fiscal_period, 'BAD_001' AS raw_item_code;")

    low_val = 100.0 if bad_geometry else 89.0
    high_val = 80.0 if bad_geometry else 92.0
    if dup_1d:
        con.execute(
            f"""
            CREATE TABLE gold.fact_market_bars AS
            SELECT 'VCB' AS symbol, '1D' AS timeframe, DATE '2026-12-29' AS date_id, TIMESTAMP '2026-12-29 09:00:00' AS bar_time, 90.0 AS open, {high_val} AS high, {low_val} AS low, 91.0 AS close
            UNION ALL
            SELECT 'VCB', '1D', DATE '2026-12-29', TIMESTAMP '2026-12-29 09:00:00', 90.0, {high_val}, {low_val}, 91.0;
            """
        )
    else:
        con.execute(
            f"""
            CREATE TABLE gold.fact_market_bars AS
            SELECT 'VCB' AS symbol, '1D' AS timeframe, DATE '2026-12-29' AS date_id, TIMESTAMP '2026-12-29 09:00:00' AS bar_time, 90.0 AS open, {high_val} AS high, {low_val} AS low, 91.0 AS close;
            """
        )

    con.execute("CREATE TABLE gold.fact_news_signals AS SELECT 'a1' AS article_id, 'VCB' AS symbol, DATE '2026-12-29' AS date_id;")
    con.execute("CREATE TABLE gold.fact_market_indices AS SELECT 'VNINDEX' AS symbol, '2026-12-29' AS trading_date;")
    con.execute("CREATE TABLE gold.fact_investor_flow AS SELECT 'VCB' AS symbol, '2026-12-29' AS trading_date;")
    con.execute("CREATE TABLE gold.fact_macro_daily AS SELECT '2026-12-29' AS date, 20261229 AS date_key;")
    con.close()


def test_pre_gold_dq_gate_passes_on_clean_staging_db(tmp_path: Path):
    from src.layer2_silver_curation.pre_gold_dq_gate import evaluate_staging_dq_gate

    db = tmp_path / "clean.duckdb"
    _build_valid_staging_db(db)
    report = evaluate_staging_dq_gate(
        db,
        prev_row_counts={"gold.fact_market_bars": 1},
        require_base_tables=("gold.fact_market_bars", "gold.fact_news_signals"),
    )
    assert report.passed is True
    assert report.failed_blocking() == []


def test_pre_gold_dq_gate_blocks_geometry_dup_leak_synthetic_and_regression(tmp_path: Path):
    from src.layer2_silver_curation.pre_gold_dq_gate import evaluate_staging_dq_gate

    db_geom = tmp_path / "geom.duckdb"
    _build_valid_staging_db(db_geom, bad_geometry=True)
    r_geom = evaluate_staging_dq_gate(db_geom)
    assert r_geom.passed is False
    assert any(c.name == "gold_candle_geometry_errors" for c in r_geom.failed_blocking())

    db_dup = tmp_path / "dup.duckdb"
    _build_valid_staging_db(db_dup, dup_1d=True)
    r_dup = evaluate_staging_dq_gate(db_dup)
    assert r_dup.passed is False
    assert any(c.name == "gold_market_bars_1d_duplicates" for c in r_dup.failed_blocking())

    db_leak = tmp_path / "leak.duckdb"
    _build_valid_staging_db(db_leak, leak_news=True)
    r_leak = evaluate_staging_dq_gate(db_leak)
    assert r_leak.passed is False
    assert any(c.name == "quarantined_news_leaked_in_silver" for c in r_leak.failed_blocking())

    db_syn = tmp_path / "syn.duckdb"
    _build_valid_staging_db(db_syn, synthetic_macro=True)
    r_syn = evaluate_staging_dq_gate(db_syn)
    assert r_syn.passed is False
    assert any(c.name == "sql_zero_synthetic_rows" for c in r_syn.failed_blocking())

    db_clean = tmp_path / "reg.duckdb"
    _build_valid_staging_db(db_clean)
    r_reg = evaluate_staging_dq_gate(db_clean, prev_row_counts={"gold.fact_market_bars": 999})
    assert r_reg.passed is False
    assert any(c.name == "row_regression_gold.fact_market_bars" for c in r_reg.failed_blocking())
