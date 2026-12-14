"""Kiểm thử đo lường thời gian phản hồi truy vấn OLAP DuckDB (< 150ms SLA) và cấu trúc Zero-Duplicate Base Table."""
from __future__ import annotations

import statistics
import time

from src.foundation.catalog_manager import get_duckdb_connection


def test_duckdb_olap_serving_latency_under_150ms():
    """Verify P50/median execution time across Gold Star Schema OLAP queries is strictly < 150ms."""
    con = get_duckdb_connection(read_only=True)
    try:
        queries = [
            # 1. OHLCV + Valuation query for a flagship bank
            """
            SELECT symbol, date_id, open_vnd, high_vnd, low_vnd, close_vnd, volume
            FROM gold.fact_market_bars
            WHERE symbol = 'VCB' AND timeframe = '1D'
            ORDER BY date_id DESC
            LIMIT 250
            """,
            # 2. CAMELS multi-quarter screening query
            """
            SELECT symbol, year, quarter, roe, roa, nim, cir, npl, casa, car, pb, pe
            FROM gold.fact_camels_ratios
            WHERE year >= 2022
            ORDER BY year DESC, quarter DESC, symbol
            """,
            # 3. Point-in-Time Feature Store + Macro overlay query
            """
            SELECT symbol, date_id, close, volatility_20, roe, nim, vn10y_yield, yield_slope_10_2
            FROM gold.fact_bank_features
            WHERE symbol IN ('VCB', 'ACB', 'TCB', 'MBB', 'BID', 'CTG')
              AND timeframe = '1D'
            ORDER BY date_id DESC
            LIMIT 300
            """,
            # 4. Macro Daily Yield Curve & Monetary Regime query
            """
            SELECT date, vn02y, vn10y, yield_slope_10_2, is_yield_inverted, refinancing_rate, usd_vnd_central
            FROM gold.fact_macro_daily
            WHERE date >= '2020-01-01'
            ORDER BY date DESC
            """,
        ]

        # Warm-up pass
        for sql in queries:
            con.execute(sql).fetchall()

        latencies_ms = []
        for sql in queries:
            t0 = time.perf_counter()
            rows = con.execute(sql).fetchall()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            assert len(rows) > 0, f"Query returned 0 rows: {sql}"
            latencies_ms.append(elapsed_ms)

        median_ms = statistics.median(latencies_ms)
        max_ms = max(latencies_ms)
        assert median_ms < 150.0, f"Median OLAP query latency {median_ms:.2f}ms exceeded 150ms SLA (latencies={latencies_ms})"
        assert max_ms < 300.0, f"Max OLAP query latency {max_ms:.2f}ms exceeded 300ms ceiling"
    finally:
        con.close()


def test_duckdb_zero_duplicate_base_tables_in_main_schema():
    """Verify `main` schema contains ONLY backward-compatible VIEWs and zero bloated duplicate BASE TABLEs."""
    con = get_duckdb_connection(read_only=True)
    try:
        base_tables_in_main = [
            r[0]
            for r in con.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'main' AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """
            ).fetchall()
        ]
        assert base_tables_in_main == [], (
            f"Found duplicate physical BASE TABLEs in 'main' schema causing DB bloat: {base_tables_in_main}"
        )
    finally:
        con.close()

