"""
dags/dag_04_quant_analytics_and_p2.py
=======================================
Apache Airflow DAG: SPEC_19..22 Quantitative Analytics, Macro, News ML & P2 Retail Parity Pipeline.
Schedule: None (On-demand / Triggered manually or via Airflow UI).
Orchestrates: P2 Real-API Sync -> Macro Yield Curve -> Gold Build -> Event Study CMIS
              -> News ML Calibration -> TA Exhaustive Lab -> Walk-Forward Forecast -> Forensic Audit.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

DAG: Any = None
BashOperator: Any = None

try:
    from airflow import DAG as _DAG
    from airflow.operators.bash import BashOperator as _BashOperator

    DAG = _DAG
    BashOperator = _BashOperator
except ImportError:
    pass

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
    "retry_delay": timedelta(minutes=3),
    "execution_timeout": timedelta(minutes=45),
    "pool": "duckdb_writer_pool",
}

if DAG is not None:
    with DAG(
        dag_id="dag_04_quant_analytics_and_p2",
        default_args=DEFAULT_ARGS,
        description="SPEC_19-22 P2 Investor Flow/Indices, Macro Yield Curve, TA Lab, Forecasting & News ML Pipeline",
        schedule_interval=None,
        start_date=datetime(2026, 1, 1),
        catchup=False,
        max_active_runs=1,
        tags=["lakehouse", "quant", "ta-lab", "forecast", "news-ml", "p2"],
    ) as dag:

        sync_p2_flow_ownership_indices = BashOperator(
            task_id="sync_p2_flow_ownership_indices",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_03_ingest_domain_feeds.py --source p2",
        )

        ingest_macro_yield_curve = BashOperator(
            task_id="ingest_macro_yield_curve",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_03_ingest_domain_feeds.py --source macro",
        )

        curate_macro_yield_curve = BashOperator(
            task_id="curate_macro_yield_curve",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_06_curate_domain_signals.py --domain macro",
        )

        sync_gold_features = BashOperator(
            task_id="sync_gold_features",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_09_build_gold_lakehouse.py",
        )

        run_event_study_cmis = BashOperator(
            task_id="run_event_study_cmis",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_10_run_news_nlp_models.py --task event-study",
        )

        calibrate_news_ml = BashOperator(
            task_id="calibrate_news_ml",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_10_run_news_nlp_models.py --task ml-calibration",
        )

        run_ta_exhaustive_lab = BashOperator(
            task_id="run_ta_exhaustive_lab",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_11_run_quant_ta_and_forecast.py --task ta-verify --boot 200",
        )

        run_walkforward_forecast = BashOperator(
            task_id="run_walkforward_forecast",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_11_run_quant_ta_and_forecast.py --task forecast",
        )

        run_forensic_audit = BashOperator(
            task_id="run_forensic_audit",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_13_forensic_lakehouse_audit.py",
        )

        (
            sync_p2_flow_ownership_indices
            >> ingest_macro_yield_curve
            >> curate_macro_yield_curve
            >> sync_gold_features
            >> run_event_study_cmis
            >> calibrate_news_ml
            >> run_ta_exhaustive_lab
            >> run_walkforward_forecast
            >> run_forensic_audit
        )
