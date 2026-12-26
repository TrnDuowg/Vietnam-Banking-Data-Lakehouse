"""Unit tests enforcing Zero-Fake-Data serving contracts in market.py and data_loader.py.

@spec: dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
"""
from unittest.mock import patch
import pandas as pd
from fastapi.testclient import TestClient

from src.serving.api import app
from src.serving.components.data_loader import load_bank_audit_lineage, invalidate_all_cache

client = TestClient(app)


def test_sector_pulse_returns_null_and_dynamic_period_when_series_empty():
    """Verify get_sector_pulse never returns fake 1.61/125/110.3/10.1 or hardcoded Q2/2026."""
    df_sparse = pd.DataFrame([
        {
            "symbol": "VCB",
            "bank_name": "Vietcombank",
            "exchange": "HOSE",
            "segment": "BIG4",
            "close": 58.0,
            "open": 57.5,
            "high": 58.2,
            "low": 57.4,
            "daily_change_pct": 0.87,
            "volume": 1_500_000.0,
            "pe": None,
            "pb": None,
            "roe": None,
            "roa": None,
            "nim": None,
            "ldr": None,
            "equity_ratio": None,
            "llr": None,
            "loan_loss_reserve": None,
            "customer_loans": None,
            "total_assets": 2_000_000_000_000_000.0,
            "equity": 200_000_000_000_000.0,
            "net_profit": 30_000_000_000_000.0,
            "quant_score": 60.0,
            "quant_rating": "TÍCH CỰC (Outperform)",
            "value_rank": 50.0,
            "quality_rank": 50.0,
            "momentum_rank": 50.0,
            "stability_rank": 50.0,
            "latest_date": "2025-12-31",
            "year": 2025,
            "quarter": 4,
            "casa": None,
            "npl": None,
            "car": None,
            "cir": None,
            "market_cap_est_ty": 480000.0,
            "sparkline_30d": [57.5, 58.0],
        }
    ])

    with patch("src.serving.routers.market.load_leaderboard_data", return_value=df_sparse):
        res = client.get("/api/market/sector-pulse")

    assert res.status_code == 200
    data = res.json()
    assert data["bctc_period"] == "TTM Q4/2025"
    assert data["median_pb"] is None
    assert data["median_pe"] is None
    assert data["median_roe"] is None
    assert data["provision_to_loans"] is None
    assert data["provision_coverage_ratio"] is None
    assert data["avg_ldr"] is None
    assert data["avg_equity_ratio"] is None


def test_audit_lineage_never_fabricates_pwc_big4_when_unknown():
    """Verify load_bank_audit_lineage resolves real auditor from traces or reports unknown honestly."""
    for sym in ["VCB", "TCB", "BID"]:
        lineage = load_bank_audit_lineage(sym)
        assert lineage["latest_auditor"] != "PwC / Big 4"
        assert lineage["latest_auditor"] != "Big 4"
        for trace in lineage["camels_traces"]:
            assert trace["auditor_name"] != "PwC / Big 4"

    # BID only has OTHER in governance traces; must resolve honestly rather than fabricating Big 4
    bid_lineage = load_bank_audit_lineage("BID")
    assert bid_lineage["latest_auditor"] in (None, "Chưa xác định", "Chưa công bố")

    # VCB and TCB have real PwC / KPMG filings in governance summary
    assert load_bank_audit_lineage("VCB")["latest_auditor"] == "PwC"
    assert load_bank_audit_lineage("TCB")["latest_auditor"] == "KPMG"


def test_load_recent_sessions_filters_1d_only_and_deduplicates():
    """Verify load_recent_sessions returns only 1D daily sessions without mixing 5m/1H intraday volatility."""
    from src.serving.components.data_loader import load_recent_sessions

    sessions = load_recent_sessions("TCB", limit=10)
    assert len(sessions) == 10
    dates = [s["date"] for s in sessions]
    assert len(dates) == len(set(dates)), f"Duplicate intraday dates leaked into recent_sessions: {dates}"
    assert all(s["volatility_20"] is None or s["volatility_20"] >= 0.05 for s in sessions), (
        f"Intraday 5m/15m volatility leaked into 1D sessions: {[s['volatility_20'] for s in sessions]}"
    )


def test_load_valuation_band_data_never_fabricates_defaults_when_pb_missing():
    """Verify load_valuation_band_data omits or nulls missing P/B rows instead of imputing synthetic 1.2x."""
    from unittest.mock import MagicMock
    from src.serving.components.data_loader import load_valuation_band_data

    mock_df = pd.DataFrame([
        {"year": 2025, "quarter": 1, "period": "Q1/2025", "pb": None, "equity": 100e12, "roe": 15.0},
    ])
    mock_client = MagicMock()
    mock_client.query.return_value = mock_df

    invalidate_all_cache()
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=mock_client):
        result = load_valuation_band_data("TCB")
    invalidate_all_cache()

    assert result is None


def test_load_bank_filings_never_fabricates_unqualified_or_na():
    """Verify load_bank_filings does not coerce NULL audit_opinion_type to Unqualified or emit literal N/A."""
    from unittest.mock import MagicMock
    from src.serving.components.data_loader import load_bank_filings

    mock_df = pd.DataFrame([
        {
            "file_id": "f1",
            "year": 2025,
            "report_period": "ANNUAL",
            "file_name": None,
            "file_size_bytes": 0,
            "sha256_checksum": None,
            "filing_date": None,
            "source_url": None,
            "auditor_name": "OTHER",
            "audit_opinion_type": None,
            "audit_opinion_snippet": None,
            "ocr_pages_count": None,
        }
    ])
    mock_client = MagicMock()
    mock_client.query.return_value = mock_df

    invalidate_all_cache()
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=mock_client):
        rows = load_bank_filings("TCB", limit=5, offset=0)
    invalidate_all_cache()

    assert len(rows) == 1
    assert rows[0]["opinion"] == "Chưa công bố"
    assert rows[0]["file_size"] == "—"
    assert rows[0]["sha256"] == "—"


def test_load_macro_indicators_sorts_unsorted_records_and_resolves_latest():
    """Verify load_macro_indicators returns chronological records and newest latest even when client is unsorted."""
    from unittest.mock import MagicMock
    from src.serving.components.data_loader import load_macro_indicators

    unsorted_df = pd.DataFrame([
        {"date": "2026-12-31", "date_key": 20261231, "vn10y": 4.58},
        {"date": "2026-12-27", "date_key": 20261227, "vn10y": 4.40},
        {"date": "2026-12-29", "date_key": 20261229, "vn10y": 4.50},
    ])
    mock_client = MagicMock()
    mock_client.query_macro_daily.return_value = unsorted_df

    invalidate_all_cache()
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=mock_client):
        res = load_macro_indicators(limit=5)
    invalidate_all_cache()

    assert [r["date"] for r in res["records"]] == ["2026-12-27", "2026-12-29", "2026-12-31"]
    assert res["latest"]["date"] == "2026-12-31"


def test_invalid_dates_and_rfc7807_error_envelopes():
    """Verify invalid date parameters return 422 ProblemDetails and /api/ready + 401 return RFC 7807 JSON."""
    for url in [
        "/api/market/history?symbols=VCB&start_date=not-a-date",
        "/api/market/drawdown?symbols=VCB&start_date=bad-date",
        "/api/market/correlation-matrix?symbols=VCB,TCB&start_date=2026/01/01",
        "/api/macro/yield-curve?date=invalid-date",
    ]:
        res = client.get(url)
        assert res.status_code == 422, f"{url} returned {res.status_code}: {res.text}"
        body = res.json()
        assert body["status"] == 422
        assert "title" in body and "instance" in body

    with patch("src.foundation.catalog_manager.get_duckdb_connection", side_effect=RuntimeError("locked")):
        res_ready = client.get("/api/ready")
        assert res_ready.status_code == 503
        body_ready = res_ready.json()
        assert body_ready["status"] == 503
        assert "title" in body_ready and "detail" in body_ready and "instance" in body_ready

    with patch("src.serving.api.REQUIRE_API_KEY", True), patch("src.serving.api.VALID_API_KEYS", {"ephemeral-test-key"}):
        res_401 = client.get("/api/market/sector-pulse")
        assert res_401.status_code == 401
        body_401 = res_401.json()
        assert body_401["status"] == 401
        assert "title" in body_401 and "detail" in body_401 and "instance" in body_401


def test_load_bank_filings_joins_silver_and_falls_back_without_bronze():
    """Verify load_bank_filings works when bronze schema is absent and joins on ingestion_id when bronze exists."""
    import duckdb
    from unittest.mock import MagicMock
    from src.serving.components.data_loader import load_bank_filings, _load_related_ir_filings

    # Case 1: Only silver.filing_governance_summary + gold.fact_ir_filings (mirrors Azure VM)
    vm_conn = duckdb.connect(":memory:")
    vm_conn.execute("CREATE SCHEMA silver; CREATE SCHEMA gold;")
    vm_conn.execute("""
        CREATE TABLE silver.filing_governance_summary (
            file_id VARCHAR, symbol VARCHAR, fiscal_year INTEGER, report_period VARCHAR,
            doc_type VARCHAR, file_name VARCHAR, auditor_name VARCHAR, audit_opinion_type VARCHAR,
            audit_opinion_snippet VARCHAR, total_pages INTEGER, updated_at TIMESTAMP
        )
    """)
    vm_conn.execute("""
        INSERT INTO silver.filing_governance_summary VALUES (
            'sha256:abcdef1234567890abcdef1234567890', 'VCB', 2025, 'ANNUAL',
            'AUDITED_FS', 'VCB_2025_BCTC.pdf', 'PwC', 'UNQUALIFIED',
            'BCTC phan anh trung thuc va hop ly', 112, TIMESTAMP '2026-04-15 10:00:00'
        )
    """)
    vm_conn.execute("""
        CREATE TABLE gold.fact_ir_filings (
            file_id VARCHAR, symbol VARCHAR, fiscal_year INTEGER, report_period VARCHAR,
            doc_type VARCHAR, filing_category VARCHAR, file_name VARCHAR
        )
    """)
    vm_conn.execute("""
        INSERT INTO gold.fact_ir_filings VALUES (
            'sha256:abcdef1234567890abcdef1234567890', 'VCB', 2025, 'ANNUAL',
            'AUDITED_FS', 'FINANCIAL_STATEMENTS', 'VCB_2025_BCTC.pdf'
        )
    """)

    class _FakeSession:
        def __init__(self, conn):
            self._conn = conn
        def __enter__(self):
            return self._conn
        def __exit__(self, exc_type, exc, tb):
            return False

    fake_client = MagicMock()
    fake_client.open_readonly_session.side_effect = lambda: _FakeSession(vm_conn)
    fake_client.query.side_effect = lambda sql, params=None: (
        vm_conn.execute(sql, params).df() if params is not None else vm_conn.execute(sql).df()
    )

    invalidate_all_cache()
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=fake_client):
        rows_no_bronze = load_bank_filings("VCB", limit=5, offset=0)
    invalidate_all_cache()

    assert len(rows_no_bronze) == 1
    assert rows_no_bronze[0]["auditor"] == "PwC"
    assert rows_no_bronze[0]["opinion"] == "Chấp nhận toàn phần (Unqualified)"
    assert rows_no_bronze[0]["ocr_pages_count"] == 112
    assert rows_no_bronze[0]["sha256"] != "—"

    related = _load_related_ir_filings(fake_client, "VCB", "2026-04-20")
    assert len(related) == 1
    assert related[0]["filing_id"] == "sha256:abcdef1234567890abcdef1234567890"

    # Case 2: Add bronze.ir_filings_metadata with dedup_key != sha256:file_id and ingestion_id == file_id
    vm_conn.execute("CREATE SCHEMA bronze;")
    vm_conn.execute("""
        CREATE TABLE bronze.ir_filings_metadata (
            ingestion_id VARCHAR, dedup_key VARCHAR, ticker VARCHAR, fiscal_year INTEGER,
            report_period VARCHAR, original_filename VARCHAR, announcement_title VARCHAR,
            file_size_bytes BIGINT, sha256_checksum VARCHAR, published_date DATE, source_url VARCHAR
        )
    """)
    vm_conn.execute("""
        INSERT INTO bronze.ir_filings_metadata VALUES (
            'sha256:abcdef1234567890abcdef1234567890', 'abcdef1234567890abcdef1234567890',
            'VCB', 2025, 'ANNUAL', 'vcb_2025_audited.pdf', 'BCTC hop nhat 2025',
            2097152, 'sha256:abcdef1234567890abcdef1234567890', DATE '2026-04-15',
            'https://example.com/vcb_2025.pdf'
        )
    """)

    invalidate_all_cache()
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=fake_client):
        rows_with_bronze = load_bank_filings("VCB", limit=5, offset=0)
    invalidate_all_cache()

    assert len(rows_with_bronze) == 1
    assert rows_with_bronze[0]["auditor"] == "PwC"
    assert rows_with_bronze[0]["opinion"] == "Chấp nhận toàn phần (Unqualified)"
    assert rows_with_bronze[0]["file_size"] == "2.00 MB"
    assert rows_with_bronze[0]["source_url"] == "https://example.com/vcb_2025.pdf"
    vm_conn.close()


def test_load_bank_filings_masks_unqualified_on_resolutions_and_prioritizes_audited_fs():
    """Verify BOD/AGM resolutions never show 'Unqualified' or 'BCTC Kiểm toán' and audited FS sort first."""
    import duckdb
    from unittest.mock import MagicMock
    from src.serving.components.data_loader import load_bank_filings

    conn = duckdb.connect(":memory:")
    conn.execute("CREATE SCHEMA silver;")
    conn.execute("""
        CREATE TABLE silver.filing_governance_summary (
            file_id VARCHAR, symbol VARCHAR, fiscal_year INTEGER, report_period VARCHAR,
            doc_type VARCHAR, filing_category VARCHAR, file_name VARCHAR, auditor_name VARCHAR,
            audit_opinion_type VARCHAR, audit_opinion_snippet VARCHAR, total_pages INTEGER, updated_at TIMESTAMP
        )
    """)
    conn.execute("""
        INSERT INTO silver.filing_governance_summary VALUES
        ('sha256:aaa111222333444', 'TCB', 2026, 'ANNUAL', 'BOD_RESOLUTION', 'PROCEDURAL',
         'TCB_2026_BOD_RESOLUTION_nq-0530.pdf', 'OTHER', 'UNQUALIFIED', 'Mau CBTT', 4, TIMESTAMP '2026-06-01 10:00:00'),
        ('sha256:bbb111222333444', 'TCB', 2026, 'ANNUAL', 'financial_reports', 'PROCEDURAL',
         'TCB_2026_BCTC_raw.pdf', 'OTHER', 'UNQUALIFIED', 'Mau CBTT', 50, TIMESTAMP '2026-05-01 10:00:00'),
        ('sha256:ccc111222333444', 'TCB', 2023, 'ANNUAL', 'financial_reports', 'OTHER',
         'BCTC_ANNUAL_TCB_2023_CONSOLIDATED.pdf', 'Ernst & Young', 'UNQUALIFIED', 'phan anh trung thuc va hop ly', 120, TIMESTAMP '2024-03-30 10:00:00')
    """)

    class _FakeSession:
        def __enter__(self):
            return conn
        def __exit__(self, exc_type, exc, tb):
            return False

    fake_client = MagicMock()
    fake_client.open_readonly_session.side_effect = lambda: _FakeSession()
    fake_client.query.side_effect = lambda sql, params=None: (
        conn.execute(sql, params).df() if params is not None else conn.execute(sql).df()
    )

    invalidate_all_cache()
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=fake_client):
        rows = load_bank_filings("TCB", limit=10, offset=0)
    invalidate_all_cache()
    conn.close()

    assert len(rows) == 3
    # 1. Audited FS with recognized auditor must sort first despite older year
    assert rows[0]["file_id"] == "sha256:ccc111222333444"
    assert rows[0]["auditor"] == "Ernst & Young"
    assert rows[0]["opinion"] == "Chấp nhận toàn phần (Unqualified)"
    assert rows[0]["period"] == "BCTC Kiểm toán Hợp nhất 2023"

    # 2. Financial report without recognized auditor must NOT claim Unqualified
    assert rows[1]["file_id"] == "sha256:bbb111222333444"
    assert rows[1]["opinion"] == "Chưa xác minh"
    assert rows[1]["period"] == "Báo cáo tài chính năm 2026"

    # 3. BOD resolution must NOT claim Unqualified or BCTC Kiểm toán
    assert rows[2]["file_id"] == "sha256:aaa111222333444"
    assert rows[2]["opinion"] == "Không áp dụng"
    assert rows[2]["period"] == "Nghị quyết HĐQT 2026"

