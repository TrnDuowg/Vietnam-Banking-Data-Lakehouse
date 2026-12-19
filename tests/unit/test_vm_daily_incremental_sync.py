"""Unit tests for SPEC_26 lightweight incremental sync (`cli_21_vm_daily_incremental_sync`)."""

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from apps.data_pipelines.cli_21_vm_daily_incremental_sync import (
    _build_calendar_rows,
    resample_weekly_from_daily,
    verify_integrity,
)


def test_build_calendar_rows_marks_weekends_and_fixed_holidays():
    df = _build_calendar_rows(date(2027, 1, 1), date(2027, 1, 4), dow_col="day_of_week_iso")
    assert len(df) == 4
    by_dt = df.set_index("date_id")
    # 2027-01-01 is Friday (fixed holiday)
    assert by_dt.loc[date(2027, 1, 1), "is_trading_day"] == 0
    assert by_dt.loc[date(2027, 1, 1), "session_status"] == "HOLIDAY_CLOSED"
    # 2027-01-02 & 03 are Sat/Sun
    assert by_dt.loc[date(2027, 1, 2), "is_weekend"] == 1
    assert by_dt.loc[date(2027, 1, 3), "session_status"] == "WEEKEND_CLOSED"
    # 2027-01-04 is Monday trading day
    assert by_dt.loc[date(2027, 1, 4), "is_trading_day"] == 1
    assert by_dt.loc[date(2027, 1, 4), "day_of_week_iso"] == 1


def test_resample_weekly_from_daily_uses_monday_15h_and_ohlcv_rules():
    df_daily = pd.DataFrame(
        [
            {
                "symbol": "VCB", "ticker": "VCB", "exchange": "HOSE",
                "timestamp": "2026-12-14 09:00:00",
                "open": 48.0, "high": 49.0, "low": 47.5, "close": 48.2,
                "open_vnd": 48000.0, "high_vnd": 49000.0, "low_vnd": 47500.0, "close_vnd": 48200.0,
                "volume": 1000, "daily_price_limit_pct": 0.07, "data_tier": "REAL_API",
            },
            {
                "symbol": "VCB", "ticker": "VCB", "exchange": "HOSE",
                "timestamp": "2026-12-18 09:00:00",
                "open": 47.1, "high": 47.8, "low": 46.5, "close": 46.7,
                "open_vnd": 47100.0, "high_vnd": 47800.0, "low_vnd": 46500.0, "close_vnd": 46700.0,
                "volume": 2500, "daily_price_limit_pct": 0.07, "data_tier": "REAL_API",
            },
        ]
    )
    w = resample_weekly_from_daily(df_daily)
    assert len(w) == 1
    row = w.iloc[0]
    assert row["timeframe"] == "1W"
    assert row["timestamp"] == "2026-12-14 15:00:00"
    assert row["open"] == 48.0
    assert row["high"] == 49.0
    assert row["low"] == 46.5
    assert row["close"] == 46.7
    assert row["volume"] == 3500


def _create_fixture_db(db_path: Path, bank_count: int = 28, bar_count: int = 2, null_sym: bool = False):
    con = duckdb.connect(str(db_path))
    con.execute("CREATE SCHEMA mdm; CREATE SCHEMA gold;")
    con.execute("CREATE TABLE mdm.banks AS SELECT 'B' || i AS ticker FROM range(" + str(bank_count) + ") t(i);")
    if null_sym:
        con.execute("CREATE TABLE gold.fact_market_bars AS SELECT CAST(NULL AS VARCHAR) AS symbol, TIMESTAMP '2026-12-18 09:00:00' AS bar_time;")
    else:
        con.execute(f"CREATE TABLE gold.fact_market_bars AS SELECT 'VCB' AS symbol, TIMESTAMP '2026-12-18 09:00:00' + INTERVAL (i) DAY AS bar_time FROM range({bar_count}) t(i);")
    con.execute("CREATE TABLE gold.fact_market_indices AS SELECT 'VNINDEX' AS symbol, '2026-12-18' AS trading_date;")
    con.execute("CREATE TABLE gold.fact_investor_flow AS SELECT 'VCB' AS symbol, '2026-12-17' AS trading_date;")
    con.execute("CREATE TABLE gold.fact_news_signals AS SELECT 'a1' AS article_id, DATE '2026-12-19' AS date_id;")
    con.execute("CREATE TABLE gold.fact_macro_daily AS SELECT '2026-12-19' AS date, 20261219 AS date_key;")
    con.execute("CREATE TABLE mdm.vn_trading_calendar AS SELECT DATE '2027-05-31' AS date_id, 2027 AS year;")
    con.close()


def test_integrity_gate_passes_and_catches_regressions_and_nulls(tmp_path: Path):
    db_ok = tmp_path / "ok.duckdb"
    _create_fixture_db(db_ok, bank_count=28, bar_count=5)
    res_ok = verify_integrity({"duckdb": db_ok}, {"gold.fact_market_bars": 5}, db_ok.stat().st_size, materialize_duckdb=True)
    assert res_ok["ok"] is True

    # Row regression blocked
    res_reg = verify_integrity({"duckdb": db_ok}, {"gold.fact_market_bars": 10}, 0, materialize_duckdb=True)
    assert res_reg["ok"] is False
    assert any("Row regression" in e for e in res_reg["errors"])

    # Wrong mdm.banks count blocked
    db_bad_banks = tmp_path / "bad_banks.duckdb"
    _create_fixture_db(db_bad_banks, bank_count=27, bar_count=5)
    res_banks = verify_integrity({"duckdb": db_bad_banks}, {}, 0, materialize_duckdb=True)
    assert res_banks["ok"] is False
    assert any("mdm.banks == 28" in e for e in res_banks["errors"])

    # NULL PK blocked
    db_null = tmp_path / "null_pk.duckdb"
    _create_fixture_db(db_null, bank_count=28, null_sym=True)
    res_null = verify_integrity({"duckdb": db_null}, {}, 0, materialize_duckdb=True)
    assert res_null["ok"] is False
    assert any("NULL PKs" in e for e in res_null["errors"])
