"""
dags/dag_03_financials_quarterly.py
===================================
Apache Airflow DAG: Quarterly Financial Filings, OCR Extraction & CAMELS Analytics.
Schedule: None (Manual / Triggered on-demand when quarterly bank financial statements are published).
Orchestrates: Download IR PDFs -> OCR & Table Parsing -> Calculate 6-Pillar CAMELS Ratios -> Gold Benchmarks.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path

try:
    from airflow import DAG
    from airflow.operators.bash import BashOperator
except ImportError:
    DAG = None  # type: ignore
    BashOperator = None  # type: ignore

logger = logging.getLogger("airflow.task")

PROJECT_DIR = (
    Path("/opt/airflow/da2-banking-lakehouse")
    if Path("/opt/airflow/da2-banking-lakehouse").exists()
    else Path(__file__).resolve().parent.parent
)

DEFAULT_ARGS = {
    "owner": "lakehouse_quant",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(minutes=60),
    "pool": "duckdb_writer_pool",
}

if DAG is not None:
    with DAG(
        dag_id="dag_03_financials_quarterly",
        default_args=DEFAULT_ARGS,
        description="Quarterly Bank Financial Filings PDF Download, OCR Extraction & CAMELS Ratios Calculation",
        schedule_interval=None,  # Triggered manually or by Event on IR disclosure
        start_date=datetime(2026, 1, 1),
        catchup=False,
        max_active_runs=1,
        tags=["lakehouse", "financials", "camels", "quarterly", "on-demand"],
    ) as dag:

        download_ir_filings = BashOperator(
            task_id="download_ir_filings_pdf",
            bash_command=f"python -m src.layer1_bronze_ingestion.filing_downloader",
            cwd=str(PROJECT_DIR),
        )

        ocr_and_extract_tables = BashOperator(
            task_id="extract_ocr_financial_tables",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_07_extract_filings_ocr.py --tier gemini",
        )

        curate_camels_ratios = BashOperator(
            task_id="curate_silver_camels_ratios",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_05_curate_silver_all.py",
        )

        sync_gold_benchmarks = BashOperator(
            task_id="sync_gold_feature_store",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_09_build_gold_lakehouse.py",
        )

        download_ir_filings >> ocr_and_extract_tables >> curate_camels_ratios >> sync_gold_benchmarks
