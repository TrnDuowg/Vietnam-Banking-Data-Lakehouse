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
