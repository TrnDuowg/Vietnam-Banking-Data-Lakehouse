from __future__ import annotations

from pathlib import Path

import duckdb

from apps.data_pipelines import cli_02_ingest_bronze_core as cli02


def test_build_ir_pdf_path_index_normalizes_data_prefix_for_custom_root(tmp_path: Path, monkeypatch) -> None:
    """Custom LAKEHOUSE_DATA_ROOT not named 'data' must still emit 'data/02_bronze_raw/...' POSIX paths."""
    custom_root = tmp_path / "lakehouse_custom_mount"
    pdf_dir = custom_root / "02_bronze_raw" / "ir_filings_pdf"
    target_pdf = pdf_dir / "symbol=VCB" / "year=2026" / "doc_type=agm_packages" / "VCB_2026_AGM.pdf"
    target_pdf.parent.mkdir(parents=True, exist_ok=True)
    target_pdf.write_bytes(b"%PDF-1.4 dummy")

    monkeypatch.setattr(cli02, "BRONZE_IR_FILINGS_PDF_DIR", pdf_dir)
    monkeypatch.setattr(cli02, "LAKEHOUSE_DATA_ROOT", custom_root, raising=False)

    idx = cli02._build_ir_pdf_path_index()
    assert "VCB_2026_AGM.pdf" not in idx
    assert idx["VCB/VCB_2026_AGM.pdf"] == (
        "data/02_bronze_raw/ir_filings_pdf/symbol=VCB/year=2026/doc_type=agm_packages/VCB_2026_AGM.pdf"
    )


def test_build_ir_pdf_path_index_handles_uppercase_pdf_and_ticker_disambiguation(
    tmp_path: Path, monkeypatch
) -> None:
    """Uppercase .PDF extensions and duplicate basenames across banks must resolve deterministically."""
    custom_root = tmp_path / "data"
    pdf_dir = custom_root / "02_bronze_raw" / "ir_filings_pdf"
    tcb_pdf = pdf_dir / "symbol=TCB" / "year=2026" / "doc_type=financial_reports" / "BCTC_Q4.PDF"
    vcb_pdf = pdf_dir / "symbol=VCB" / "year=2026" / "doc_type=financial_reports" / "BCTC_Q4.PDF"
    for p in (tcb_pdf, vcb_pdf):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"%PDF-1.4 dummy")

    monkeypatch.setattr(cli02, "BRONZE_IR_FILINGS_PDF_DIR", pdf_dir)
    monkeypatch.setattr(cli02, "LAKEHOUSE_DATA_ROOT", custom_root, raising=False)

    con = duckdb.connect(":memory:")
    try:
        sql = """
        SELECT
            'TCB' AS ticker,
            'data/02_bronze_raw/ir_filings_pdf/symbol=TCB/year=2026/BCTC_Q4.PDF' AS raw_storage_path,
            'https://example.test/tcb/BCTC_Q4.PDF' AS source_url,
            'BCTC' AS ir_category_raw,
            2026 AS fiscal_year,
            'Q4' AS report_period
        UNION ALL
        SELECT
            'VCB' AS ticker,
            'data/02_bronze_raw/ir_filings_pdf/symbol=VCB/year=2026/BCTC_Q4.PDF' AS raw_storage_path,
            'https://example.test/vcb/BCTC_Q4.PDF' AS source_url,
            'BCTC' AS ir_category_raw,
            2026 AS fiscal_year,
            'Q4' AS report_period
        UNION ALL
        SELECT
            'MBB' AS ticker,
            'data\\02_bronze_raw\\ir_filings_pdf\\symbol=MBB\\year=2023\\MISSING.pdf' AS raw_storage_path,
            'https://example.test/mbb/MISSING.pdf' AS source_url,
            'BCTC' AS ir_category_raw,
            2023 AS fiscal_year,
            'FY' AS report_period
        """
        df = cli02._stamp_ir_filings_dataframe(con, sql)
    finally:
        con.close()

    paths_by_ticker = dict(zip(df["ticker"], df["raw_storage_path"]))
    assert paths_by_ticker["TCB"] == (
        "data/02_bronze_raw/ir_filings_pdf/symbol=TCB/year=2026/doc_type=financial_reports/BCTC_Q4.PDF"
    )
    assert paths_by_ticker["VCB"] == (
        "data/02_bronze_raw/ir_filings_pdf/symbol=VCB/year=2026/doc_type=financial_reports/BCTC_Q4.PDF"
    )
    assert paths_by_ticker["MBB"] == (
        "data/02_bronze_raw/ir_filings_pdf/symbol=MBB/year=2023/MISSING.pdf"
    )


def test_recover_ir_published_date_recovers_synthetic_jan1_and_preserves_real_dates() -> None:
    """Synthetic YYYY-01-01 dates recover real upload dates from URL/filename; real dates stay untouched."""
    from datetime import date

    assert (
        cli02.recover_ir_published_date(
            "2026-01-01",
            "https://cafef1.mediacdn.vn/download/060226/acb-thong-bao.pdf",
            "acb-thong-bao.pdf",
        )
        == date(2026, 2, 6)
    )
    assert (
        cli02.recover_ir_published_date(
            date(2023, 1, 1),
            "https://static2.vietstock.vn/vietstock/2024/4/22/ctg_2023.pdf",
            "ctg_2023.pdf",
        )
        == date(2024, 4, 22)
    )
    assert (
        cli02.recover_ir_published_date(
            "2025-01-01",
            "https://cafef1.mediacdn.vn/images/uploaded/dulieudownload/nghiquyet/20250708VCBHDQT.pdf",
            "20250708VCBHDQT.pdf",
        )
        == date(2025, 7, 8)
    )
    # Missing/empty date also recovers from URL
    assert (
        cli02.recover_ir_published_date(
            None,
            "https://cafef1.mediacdn.vn/download/130526/stb-nq.pdf",
            "stb-nq.pdf",
        )
        == date(2026, 5, 13)
    )
    # Real non-Jan-1 document signing date is preserved even if CDN upload URL is later
    assert (
        cli02.recover_ir_published_date(
            "2026-08-14",
            "https://cafefnew.mediacdn.vn/download/170826/eib-nq-232.pdf",
            "eib-nq-232.pdf",
        )
        == date(2026, 8, 14)
    )
    # Unrecoverable Jan-1 remains untouched (no fabricated date)
    assert (
        cli02.recover_ir_published_date(
            "2026-01-01",
            "https://cafef1.mediacdn.vn/images/uploaded/dulieudownload/nghiquyet/MSB2026-093034.pdf",
            "MSB2026-093034.pdf",
        )
        == date(2026, 1, 1)
    )
    # Invalid DDMMYY in URL (e.g. 99/99/26) does not crash or fabricate
    assert (
        cli02.recover_ir_published_date(
            "2026-01-01",
            "https://cafef1.mediacdn.vn/download/999926/bad.pdf",
            "bad.pdf",
        )
        == date(2026, 1, 1)
    )


def test_recover_ir_published_date_handles_pd_nat_iso_and_unbounded_ids() -> None:
    """Guard against pd.NaT (datetime subclass), ISO-T timestamps, and 8+ digit non-date IDs."""
    from datetime import date, datetime
    import pandas as pd

    # pd.NaT must recover from URL instead of crashing or returning NaT
    assert (
        cli02.recover_ir_published_date(
            pd.NaT,
            "https://cafef1.mediacdn.vn/download/060226/acb.pdf",
            "acb.pdf",
        )
        == date(2026, 2, 6)
    )
    assert cli02.recover_ir_published_date(pd.NaT, "https://example.test/no-date.pdf", "no-date.pdf") is None
    assert cli02.recover_ir_published_date(float("nan"), "https://example.test/no-date.pdf", "no-date.pdf") is None
    assert (
        cli02.recover_ir_published_date(
            "2026-03-15T10:20:30Z",
            "https://cafef1.mediacdn.vn/download/200326/x.pdf",
            "x.pdf",
        )
        == date(2026, 3, 15)
    )
    assert (
        cli02.recover_ir_published_date(
            datetime(2026, 4, 10, 9, 30),
            "https://cafef1.mediacdn.vn/download/200426/x.pdf",
            "x.pdf",
        )
        == date(2026, 4, 10)
    )
    # 8+ digit ID embedded in longer numeric token must NOT match YYYYMMDD
    assert (
        cli02.recover_ir_published_date(
            "2026-01-01",
            "https://example.test/DOC20250102999.pdf",
            "DOC20250102999.pdf",
        )
        == date(2026, 1, 1)
    )
    # Invalid calendar dates in Vietstock/filename fall through safely
    assert (
        cli02.recover_ir_published_date(
            "2026-01-01",
            "https://static2.vietstock.vn/vietstock/2024/2/30/bad.pdf",
            "20260230_bad.pdf",
        )
        == date(2026, 1, 1)
    )


def test_stamp_ir_filings_dataframe_handles_null_fiscal_year(tmp_path: Path, monkeypatch) -> None:
    from datetime import date

    custom_root = tmp_path / "data"
    pdf_dir = custom_root / "02_bronze_raw" / "ir_filings_pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cli02, "BRONZE_IR_FILINGS_PDF_DIR", pdf_dir)
    monkeypatch.setattr(cli02, "LAKEHOUSE_DATA_ROOT", custom_root, raising=False)

    con = duckdb.connect(":memory:")
    try:
        sql = """
        SELECT
            'ACB' AS ticker,
            'data/02_bronze_raw/ir_filings_pdf/symbol=ACB/year=2026/a.pdf' AS raw_storage_path,
            'https://cafef1.mediacdn.vn/download/060226/a.pdf' AS source_url,
            'OTHER' AS ir_category_raw,
            CAST(NULL AS INTEGER) AS fiscal_year,
            'ANNUAL' AS report_period,
            DATE '2026-01-01' AS published_date,
            'a.pdf' AS original_filename
        """
        df = cli02._stamp_ir_filings_dataframe(con, sql)
    finally:
        con.close()

    got = df.loc[0, "published_date"]
    got_date = got.date() if hasattr(got, "date") else got
    assert got_date == date(2026, 2, 6)


def test_resolve_ir_published_date_with_source_classifies_all_tiers() -> None:
    from datetime import date

    assert cli02.resolve_ir_published_date_with_source(
        "2026-08-14",
        "https://cafefnew.mediacdn.vn/download/170826/eib-nq-232.pdf",
        "eib-nq-232.pdf",
    ) == (date(2026, 8, 14), "SOURCE_DATE")
    assert cli02.resolve_ir_published_date_with_source(
        "2026-01-01",
        "https://cafef1.mediacdn.vn/download/060226/acb.pdf",
        "acb.pdf",
    ) == (date(2026, 2, 6), "CDN_URL_DDMMYY")
    assert cli02.resolve_ir_published_date_with_source(
        "2023-01-01",
        "https://static2.vietstock.vn/vietstock/2024/4/22/ctg.pdf",
        "ctg.pdf",
    ) == (date(2024, 4, 22), "VIETSTOCK_URL")
    assert cli02.resolve_ir_published_date_with_source(
        "2025-01-01",
        "https://cafef1.mediacdn.vn/images/uploaded/dulieudownload/nghiquyet/20250708VCB.pdf",
        "20250708VCB.pdf",
    ) == (date(2025, 7, 8), "FILENAME_YYYYMMDD")
    assert cli02.resolve_ir_published_date_with_source(
        "2026-01-01",
        "https://cafef1.mediacdn.vn/images/uploaded/dulieudownload/nghiquyet/MSB2026-093034.pdf",
        "MSB2026-093034.pdf",
    ) == (date(2026, 1, 1), "FALLBACK_JAN1")
    assert cli02.resolve_ir_published_date_with_source(
        None,
        "https://example.test/no-date.pdf",
        "no-date.pdf",
    ) == (None, "MISSING")


def test_export_news_by_publisher_atomic_removes_stale_partitions(tmp_path: Path) -> None:
    target = tmp_path / "by_publisher"
    stale_file = target / "source_name=STALE" / "data_9.parquet"
    stale_file.parent.mkdir(parents=True, exist_ok=True)
    stale_file.write_bytes(b"stale")

    con = duckdb.connect(":memory:")
    try:
        con.execute("CREATE SCHEMA bronze;")
        con.execute(
            "CREATE TABLE bronze.news_articles AS SELECT 'CAFEF' AS source_name, 'a1' AS ingestion_id"
        )
        cli02._export_news_by_publisher_atomic(con, target)
        assert not stale_file.exists()
        assert not (target / "source_name=STALE").exists()
        cnt = con.execute(
            f"SELECT count(*) FROM read_parquet('{target.as_posix()}/**/*.parquet', hive_partitioning=true)"
        ).fetchone()[0]
        assert cnt == 1
    finally:
        con.close()


def test_stamp_ir_filings_dataframe_recovers_published_date(tmp_path: Path, monkeypatch) -> None:
    from datetime import date

    custom_root = tmp_path / "data"
    pdf_dir = custom_root / "02_bronze_raw" / "ir_filings_pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cli02, "BRONZE_IR_FILINGS_PDF_DIR", pdf_dir)
    monkeypatch.setattr(cli02, "LAKEHOUSE_DATA_ROOT", custom_root, raising=False)

    con = duckdb.connect(":memory:")
    try:
        sql = """
        SELECT
            'ACB' AS ticker,
            'data/02_bronze_raw/ir_filings_pdf/symbol=ACB/year=2026/a.pdf' AS raw_storage_path,
            'https://cafef1.mediacdn.vn/download/060226/a.pdf' AS source_url,
            'OTHER' AS ir_category_raw,
            2026 AS fiscal_year,
            'ANNUAL' AS report_period,
            DATE '2026-01-01' AS published_date,
            'a.pdf' AS original_filename
        """
        df = cli02._stamp_ir_filings_dataframe(con, sql)
    finally:
        con.close()

    got = df.loc[0, "published_date"]
    got_date = got.date() if hasattr(got, "date") else got
    assert got_date == date(2026, 2, 6)
