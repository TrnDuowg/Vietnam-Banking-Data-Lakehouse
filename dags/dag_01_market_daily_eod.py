"""
dags/dag_01_market_daily_eod.py
===============================
Apache Airflow DAG: Daily End-of-Day (EOD) Banking Market Data Pipeline.
Schedule: 15:30 (Asia/Ho_Chi_Minh) Monday through Friday.
Orchestrates: Bronze Ingest -> Silver Curation (5 DQ Gates) -> Gold Fact & Indicators.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

DAG: Any = None
BashOperator: Any = None
ShortCircuitOperator: Any = None

try:
    from airflow import DAG as _DAG
    from airflow.operators.bash import BashOperator as _BashOperator
    from airflow.operators.python import ShortCircuitOperator as _ShortCircuitOperator

    DAG = _DAG
    BashOperator = _BashOperator
    ShortCircuitOperator = _ShortCircuitOperator
except ImportError:
    pass

logger = logging.getLogger("airflow.task")

PROJECT_DIR = (
    Path("/opt/airflow/da2-banking-lakehouse")
    if Path("/opt/airflow/da2-banking-lakehouse").exists()
    else Path(__file__).resolve().parent.parent
)

DEFAULT_ARGS = {
    "owner": "lakehouse_dataops",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
    "execution_timeout": timedelta(minutes=15),
    "pool": "duckdb_writer_pool",
}


def _verify_trading_day(**context) -> bool:
    """Pre-flight check: Verify if today/logical_date is an official VN trading day.
    
    1. Trích xuất ngày đánh giá từ Airflow context (logical_date hoặc date.today()).
    2. Kiểm tra ngày cuối tuần (Thứ 7 & Chủ Nhật).
    3. Tra cứu trực tiếp bảng danh mục MDM Trading Calendar chuẩn (`mdm_vn_trading_calendar.parquet`).
    4. Fallback: Kiểm tra ngày nghỉ lễ cố định UBCKNN Việt Nam (01/01, 30/04, 01/05, 02/09, 03/09).
    5. Kết hợp ShortCircuitOperator: Khi trả về False, Airflow tự động skip toàn bộ pipeline.
    """
    from datetime import date
    eval_date = date.today()
    if context and "logical_date" in context and context["logical_date"]:
        eval_date = context["logical_date"].date()

    if eval_date.weekday() >= 5:
        logger.info(f"Skipping pipeline: {eval_date} is weekend (Saturday/Sunday).")
        return False

    # Tra cứu bảng MDM Trading Calendar nếu có sẵn
    try:
        from config.paths import MDM_TRADING_CALENDAR_PARQUET
        import duckdb
        if MDM_TRADING_CALENDAR_PARQUET.exists():
            con = duckdb.connect(":memory:")
            esc_cal = str(MDM_TRADING_CALENDAR_PARQUET).replace("\\", "/")
            dt_str = eval_date.strftime("%Y-%m-%d")
            res = con.execute(
                f"SELECT is_trading_day, session_status FROM read_parquet('{esc_cal}') WHERE CAST(date_id AS VARCHAR) = '{dt_str}'"
            ).fetchone()
            con.close()
            if res is not None:
                is_trade, status = res
                if not is_trade:
                    logger.info(f"Skipping pipeline: {eval_date} is marked as non-trading in MDM calendar (status={status}).")
                    return False
                logger.info(f"Confirmed trading day via MDM Calendar: {eval_date} (status={status}).")
                return True
    except Exception as exc:
        logger.warning(f"Không thể tra cứu MDM calendar ({exc}). Sử dụng fallback danh mục ngày lễ cố định.")

    today_mmdd = eval_date.strftime("%m-%d")
    vn_fixed_holidays = {"01-01", "04-30", "05-01", "09-02", "09-03"}
    if today_mmdd in vn_fixed_holidays:
        logger.info(f"Skipping pipeline: {eval_date} is an official Vietnam public holiday ({today_mmdd}).")
        return False

    logger.info(f"Confirmed trading day: {eval_date}. Proceeding with Medallion ingestion.")
    return True


if DAG is not None:
    with DAG(
        dag_id="dag_01_market_daily_eod",
        default_args=DEFAULT_ARGS,
        description="Daily 15:30 EOD Banking Stock Ingestion & Medallion Pipeline (Bronze Auto-Backfill -> Silver -> Gold)",
        schedule_interval="30 15 * * 1-5",  # 15:30 Mon-Fri
        start_date=datetime(2026, 1, 1),
        catchup=False,  # CRITICAL: Prevent historical catchup storm on restart
        max_active_runs=1,
        tags=["lakehouse", "market", "medallion", "daily", "auto-backfill"],
    ) as dag:

        check_trading_calendar = ShortCircuitOperator(
            task_id="check_trading_calendar",
            python_callable=_verify_trading_day,
        )

        bronze_ingest = BashOperator(
            task_id="bronze_ingest_market_bars",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_02_ingest_bronze_core.py --auto-fetch --target-date {{{{ ds }}}}",
        )

        macro_ingest = BashOperator(
            task_id="bronze_ingest_macro_feeds",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_03_ingest_domain_feeds.py --source macro",
        )

        silver_curate = BashOperator(
            task_id="silver_clean_and_curate",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_05_curate_silver_all.py",
        )

        macro_curate = BashOperator(
            task_id="macro_curate_signals",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_06_curate_domain_signals.py --domain macro",
        )

        pre_gold_dq_gate = BashOperator(
            task_id="pre_gold_wap_dq_gate",
            bash_command=(
                f"python {PROJECT_DIR}/apps/data_pipelines/cli_13_forensic_lakehouse_audit.py --skip-ast"
            ),
        )

        gold_build = BashOperator(
            task_id="gold_build_and_sync",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_09_build_gold_lakehouse.py",
        )

        forensic_audit = BashOperator(
            task_id="forensic_lakehouse_audit",
            bash_command=f"python {PROJECT_DIR}/apps/data_pipelines/cli_13_forensic_lakehouse_audit.py",
        )

        check_trading_calendar >> bronze_ingest >> macro_ingest >> silver_curate >> macro_curate >> pre_gold_dq_gate >> gold_build >> forensic_audit
