"""
dags/dag_02_news_hourly_nlp.py
==============================
Apache Airflow DAG: Multi-Source Banking News Ingestion & Sentiment NLP Pipeline.
Schedule: Every 2 hours (0 */2 * * *).
Orchestrates: Ingest 4 financial publishers -> SimHash Deduplication -> Ticker NER -> Gold Sentiment Facts.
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
    "owner": "lakehouse_nlp",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=3),
    "execution_timeout": timedelta(minutes=10),
    "pool": "duckdb_writer_pool",
}

if DAG is not None:
    with DAG(
        dag_id="dag_02_news_hourly_nlp",
        default_args=DEFAULT_ARGS,
        description="Hourly Banking News Ingestion, SimHash Dedup & Sentiment Scoring",
        schedule_interval="0 */2 * * *",  # Every 2 hours
        start_date=datetime(2026, 1, 1),
        catchup=False,
        max_active_runs=1,
        tags=["lakehouse", "news", "nlp", "hourly"],
    ) as dag:

        crawl_financial_news = BashOperator(
            task_id="crawl_multi_source_news",
            bash_command=f"python -m src.layer1_bronze_ingestion.news_collector",
            cwd=str(PROJECT_DIR),
        )

        curate_news_signals = BashOperator(
            task_id="curate_gold_news_signals",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_06_curate_domain_signals.py --domain news",
        )

        news_dq_gate = BashOperator(
            task_id="news_wap_dq_gate",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_13_forensic_lakehouse_audit.py --skip-ast",
        )

        crawl_financial_news >> curate_news_signals >> news_dq_gate
