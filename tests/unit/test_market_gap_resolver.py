"""Unit tests for MarketGapResolver (SPEC-ORCH-002).

Tuân thủ nghiêm ngặt Anti-Gaming TDD:
1. Kiểm tra phát hiện khoảng trống theo từng mã riêng biệt (Per-Symbol Gap Detection - chống lỗ hổng che giấu nến rỗng).
2. Kiểm tra xử lý ngày nghỉ lễ/cuối tuần (Non-trading days / empty return) là hợp lệ, không gây crash hoặc báo lỗi mạng giả mạo.
3. Kiểm tra gắn 6 trường Audit Envelope chuẩn hóa và data_tier='REAL_API'.
4. Kiểm tra tính lũy đẳng (Idempotency) khi nạp trùng lặp.
5. Kiểm tra khả năng xử lý khi toàn bộ kết nối mạng thất bại (kích hoạt ngoại lệ cho Airflow retry).
"""

import os
import sqlite3
import pytest
import pandas as pd
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from src.layer1_bronze_ingestion.market_gap_resolver import (
    MarketGapResolver,
    GapAnalysisResult,
    SymbolGapDetail,
)


@pytest.fixture
def mock_dbs(tmp_path):
    """Tạo CSDL SQLite và DuckDB tạm thời phục vụ unit test."""
    sqlite_file = tmp_path / "test_banking.sqlite"
    duckdb_file = tmp_path / "test_lakehouse.duckdb"

    # Khởi tạo SQLite schema
    conn = sqlite3.connect(str(sqlite_file))
    conn.execute("""
        CREATE TABLE market_bars (
            timestamp TEXT,
            symbol TEXT,
            timeframe TEXT,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume INTEGER,
            _id TEXT,
            _source TEXT,
            _ingested_at TEXT,
            _source_url TEXT,
            _checksum_md5 TEXT,
            _schema_version TEXT,
            data_tier TEXT
        )
    """)
    conn.execute("CREATE UNIQUE INDEX uq_market_bars ON market_bars (symbol, timeframe, timestamp)")
    conn.commit()
    conn.close()

    # Khởi tạo DuckDB schema
    import duckdb
    dconn = duckdb.connect(str(duckdb_file))
    dconn.execute("""
        CREATE TABLE market_bars (
            timestamp VARCHAR,
            symbol VARCHAR,
            timeframe VARCHAR,
            open DOUBLE,
            high DOUBLE,
            low DOUBLE,
            close DOUBLE,
            volume BIGINT,
            _id VARCHAR,
            _source VARCHAR,
            _ingested_at VARCHAR,
            _source_url VARCHAR,
            _checksum_md5 VARCHAR,
            _schema_version VARCHAR,
            data_tier VARCHAR
        )
    """)
    dconn.close()

    return str(sqlite_file), str(duckdb_file)


def test_analyze_gap_up_to_date(mock_dbs):
    """Case 1: Khi toàn bộ mã đã có nến hôm nay -> has_gap = False, lagging_symbols = []."""
    sqlite_path, duckdb_path = mock_dbs
    conn = sqlite3.connect(sqlite_path)
    conn.execute("""
        INSERT INTO market_bars (timestamp, symbol, timeframe, _checksum_md5)
        VALUES 
            ('2026-10-29 15:00:00', 'VCB', '1D', 'chk1'),
            ('2026-10-29 15:00:00', 'BID', '1D', 'chk2')
    """)
    conn.commit()
    conn.close()

    resolver = MarketGapResolver(sqlite_path, duckdb_path)
    res = resolver.analyze_gap(symbols=["VCB", "BID"], target_date="2026-10-29")

    assert isinstance(res, GapAnalysisResult)
    assert res.has_gap is False
    assert len(res.lagging_symbols) == 0
    assert res.target_date == "2026-10-29"


def test_analyze_gap_per_symbol_anti_masking(mock_dbs):
    """Case 2: VCB đã có nến 2026-10-29 nhưng BID và CTG chỉ có nến 2026-10-25.
    
    Phải phát hiện chính xác BID và CTG bị thiếu, không bị VCB che giấu (Anti-Masking).
    """
    sqlite_path, duckdb_path = mock_dbs
    conn = sqlite3.connect(sqlite_path)
    conn.execute("""
        INSERT INTO market_bars (timestamp, symbol, timeframe, _checksum_md5)
        VALUES 
            ('2026-10-29 15:00:00', 'VCB', '1D', 'chk_vcb'),
            ('2026-10-25 15:00:00', 'BID', '1D', 'chk_bid'),
            ('2026-10-25 15:00:00', 'CTG', '1D', 'chk_ctg')
    """)
    conn.commit()
    conn.close()

    resolver = MarketGapResolver(sqlite_path, duckdb_path)
    res = resolver.analyze_gap(symbols=["VCB", "BID", "CTG"], target_date="2026-10-29")

    assert res.has_gap is True
    assert set(res.lagging_symbols) == {"BID", "CTG"}
    assert "VCB" not in res.lagging_symbols
    assert res.details["BID"].fetch_start_date == "2026-10-26"
    assert res.details["BID"].fetch_end_date == "2026-10-29"
    assert res.details["BID"].gap_days == 4


def test_resolve_gap_handles_holiday_non_trading_day(mock_dbs):
    """Case 3: Vào ngày nghỉ lễ UBCKNN hoặc cuối tuần, API trả về mảng nến rỗng (HTTP 200 []).
    
    Resolver phải xử lý an toàn, ghi nhận NON_TRADING_DAY, không coi là lỗi mạng hay văng exception.
    """
    sqlite_path, duckdb_path = mock_dbs
    resolver = MarketGapResolver(sqlite_path, duckdb_path)

    # Giả lập Entrade trả về DataFrame rỗng (ngày nghỉ lễ 2/9 hoặc Tết)
    with patch.object(resolver.market_collector, "fetch_bars", return_value=pd.DataFrame()):
        result = resolver.resolve_gap(
            symbols=["VCB"],
            target_date="2026-09-02",
            force_fetch=True,
            inter_request_sleep_sec=0.0
        )

        assert result["status"] == "SUCCESS"
        assert result["total_fetched"] == 0
        assert result["non_trading_symbols"] == ["VCB"]
        assert len(result["failed_symbols"]) == 0


def test_resolve_gap_audit_envelope_and_persistence(mock_dbs):
    """Case 4: Cào bù nến thành công -> Gắn đủ 6 trường Envelope, lưu đúng SQLite & DuckDB."""
    sqlite_path, duckdb_path = mock_dbs
    resolver = MarketGapResolver(sqlite_path, duckdb_path)

    fake_bars = pd.DataFrame([
        {
            "timestamp": "2026-10-29 15:00:00",
            "symbol": "VCB",
            "timeframe": "1D",
            "open": 91000.0,
            "high": 92500.0,
            "low": 90500.0,
            "close": 92000.0,
            "volume": 2500000,
        }
    ])

    with patch.object(resolver.market_collector, "fetch_bars", return_value=fake_bars):
        result = resolver.resolve_gap(
            symbols=["VCB"],
            target_date="2026-10-29",
            force_fetch=True,
            inter_request_sleep_sec=0.0
        )

        assert result["status"] == "SUCCESS"
        assert result["total_fetched"] == 1
        assert result["sqlite_inserted"] == 1
        assert result["duckdb_inserted"] == 1

        # Kiểm tra SQLite đã có đầy đủ 6 trường Audit Envelope + data_tier
        conn = sqlite3.connect(sqlite_path)
        row = conn.execute("""
            SELECT symbol, _id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version, data_tier 
            FROM market_bars WHERE symbol='VCB'
        """).fetchone()
        conn.close()
        assert row is not None
        assert row[0] == "VCB"
        assert len(row[1]) >= 32  # _id UUID
        assert "dnse" in row[2].lower() or "entrade" in row[2].lower()  # _source
        assert len(row[3]) >= 19 and (" " in row[3] or "T" in row[3])  # _ingested_at
        assert "http" in row[4]  # _source_url
        assert len(row[5]) == 32  # _checksum_md5
        assert row[6] == "1.0.0"  # _schema_version
        assert row[7] == "REAL_API"

        # Kiểm tra DuckDB
        import duckdb
        dconn = duckdb.connect(duckdb_path)
        cnt = dconn.execute("SELECT count(*) FROM market_bars WHERE symbol='VCB'").fetchone()[0]
        dconn.close()
        assert cnt == 1


def test_resolve_gap_idempotency(mock_dbs):
    """Case 5: Chạy resolve_gap 2 lần liên tiếp với cùng dữ liệu -> Không nhân đôi bản ghi."""
    sqlite_path, duckdb_path = mock_dbs
    resolver = MarketGapResolver(sqlite_path, duckdb_path)

    fake_bars = pd.DataFrame([
        {
            "timestamp": "2026-10-29 15:00:00",
            "symbol": "TCB",
            "timeframe": "1D",
            "open": 24000.0,
            "high": 24500.0,
            "low": 23800.0,
            "close": 24200.0,
            "volume": 15000000,
        }
    ])

    with patch.object(resolver.market_collector, "fetch_bars", return_value=fake_bars):
        # Lần 1
        res1 = resolver.resolve_gap(symbols=["TCB"], target_date="2026-10-29", force_fetch=True, inter_request_sleep_sec=0.0)
        assert res1["sqlite_inserted"] == 1

        # Lần 2 (cùng nến)
        res2 = resolver.resolve_gap(symbols=["TCB"], target_date="2026-10-29", force_fetch=True, inter_request_sleep_sec=0.0)
        assert res2["sqlite_inserted"] == 0  # INSERT OR IGNORE ngăn chặn trùng lặp
        assert res2["duckdb_inserted"] == 0

        # Kiểm tra tổng số bản ghi trong SQLite vẫn duy nhất là 1
        conn = sqlite3.connect(sqlite_path)
        cnt = conn.execute("SELECT count(*) FROM market_bars WHERE symbol='TCB'").fetchone()[0]
        conn.close()
        assert cnt == 1


def test_resolve_gap_network_outage_raises_runtime_error(mock_dbs):
    """Case 6: Toàn bộ mạng bị đứt (fetch_bars trả về None hoặc exception) -> Ném RuntimeError để Airflow retry."""
    sqlite_path, duckdb_path = mock_dbs
    resolver = MarketGapResolver(sqlite_path, duckdb_path)

    # 6a. Kiểm thử hợp đồng thực tế: MarketCollector cạn retries và trả về None
    with patch.object(resolver.market_collector, "fetch_bars", return_value=None):
        with pytest.raises(RuntimeError, match="Toàn bộ mã cổ phiếu đều thất bại"):
            resolver.resolve_gap(
                symbols=["VCB", "BID"],
                target_date="2026-10-29",
                force_fetch=True,
                inter_request_sleep_sec=0.0
            )

    # 6b. Kiểm thử ngoại lệ mạng bất ngờ văng ra ngoài
    with patch.object(resolver.market_collector, "fetch_bars", side_effect=Exception("Connection reset by peer")):
        with pytest.raises(RuntimeError, match="Toàn bộ mã cổ phiếu đều thất bại"):
            resolver.resolve_gap(
                symbols=["VCB", "BID"],
                target_date="2026-10-29",
                force_fetch=True,
                inter_request_sleep_sec=0.0
            )


def test_duckdb_deduplication_safe_with_null_checksum(mock_dbs):
    """Case 7: Kiểm tra mệnh đề NOT EXISTS bảo vệ việc chèn nến kể cả khi bảng có bản ghi mang _checksum_md5 = NULL."""
    sqlite_path, duckdb_path = mock_dbs
    import duckdb

    # Tạo trước bản ghi có _checksum_md5 mang giá trị NULL trong DuckDB
    dconn = duckdb.connect(duckdb_path)
    dconn.execute("INSERT INTO market_bars (symbol, timeframe, timestamp, _checksum_md5) VALUES ('TEST', '1D', '2026-01-01', NULL)")
    dconn.close()

    resolver = MarketGapResolver(sqlite_path, duckdb_path)
    fake_bars = pd.DataFrame([{
        "timestamp": "2026-10-29 15:00:00",
        "symbol": "VCB",
        "timeframe": "1D",
        "open": 91000.0,
        "high": 92500.0,
        "low": 90500.0,
        "close": 92000.0,
        "volume": 2500000,
    }])

    with patch.object(resolver.market_collector, "fetch_bars", return_value=fake_bars):
        res = resolver.resolve_gap(symbols=["VCB"], target_date="2026-10-29", force_fetch=True, inter_request_sleep_sec=0.0)
        # Nếu dùng NOT IN thì res["duckdb_inserted"] sẽ bằng 0 vì dính NULL!
        # Dùng NOT EXISTS sẽ chèn thành công 1 nến VCB
        assert res["duckdb_inserted"] == 1


def test_cli_07_quarantine_sql_matches_sqlite_silver_quarantine_news_schema():
    """Case 8 (feat-004): Verify cli_07_curate_gold_news_signals.py does not reference non-existent `source_domain` on `sqlite_db.silver_quarantine_news`."""
    from pathlib import Path
    import duckdb
    from config.paths import PROJECT_ROOT, SQLITE_OPERATIONAL_PATH

    cli_07_source = (PROJECT_ROOT / "apps" / "data_pipelines" / "cli_07_curate_gold_news_signals.py").read_text(
        encoding="utf-8"
    )
    # Extract the SQLite branch of quarantine_export_sql and verify it executes against actual SQLite schema
    assert "FROM sqlite_db.silver_quarantine_news" in cli_07_source
    sqlite_branch = cli_07_source.split("UNION ALL")[-1].split("FROM sqlite_db.silver_quarantine_news")[0]
    assert "source_domain" not in sqlite_branch, (
        "sqlite_db.silver_quarantine_news only has column `source`, not `source_domain`"
    )

    con = duckdb.connect()
    try:
        esc_sqlite = str(SQLITE_OPERATIONAL_PATH).replace("\\", "/")
        con.execute("INSTALL sqlite; LOAD sqlite;")
        con.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE, READ_ONLY);")
        rows = con.execute(
            f"{sqlite_branch} FROM sqlite_db.silver_quarantine_news LIMIT 5"
        ).fetchall()
        assert isinstance(rows, list)
    finally:
        con.close()


def test_cli_02_connect_bronze_engine_fallback_on_duckdb_lock():
    """Case 9 (feat-005): Verify cli_02 falls back to in-memory DuckDB with `mdm.*` views when banking_lakehouse.duckdb is locked."""
    import duckdb
    from apps.data_pipelines import cli_02_bronze_ingest_and_stamp as cli_02

    assert hasattr(cli_02, "_connect_bronze_engine"), (
        "cli_02_bronze_ingest_and_stamp must define _connect_bronze_engine() for lock resilience"
    )

    real_connect = duckdb.connect

    def locked_connect(database=":memory:", *args, **kwargs):
        if database != ":memory:":
            raise duckdb.IOException("IO Error: Cannot open file banking_lakehouse.duckdb: Permission denied")
        return real_connect(":memory:", *args, **kwargs)

    with patch("apps.data_pipelines.cli_02_bronze_ingest_and_stamp.duckdb.connect", side_effect=locked_connect):
        dconn, is_in_memory_fallback = cli_02._connect_bronze_engine()
        try:
            assert is_in_memory_fallback is True
            bank_cnt = dconn.execute("SELECT COUNT(*) FROM mdm.banks").fetchone()[0]
            assert bank_cnt >= 27
        finally:
            dconn.close()

