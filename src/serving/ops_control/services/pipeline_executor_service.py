"""Single-Writer Local CLI Pipeline Executor & SQLite Run History Service (SPEC_23).

Guarantees strictly sequential execution (max 1 active write CLI job at a time),
safely releases DuckDBServingClient read-only handles before DuckDB write jobs on Windows,
enforces a strict script allowlist with shell=False, and stores logs under Zone 3.
"""

from __future__ import annotations

from collections import deque
import json
import logging
import os
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from config.paths import REPO_ROOT, ZONE_05_CATALOG_STATE
from src.serving.ops_control.db.connection import (
    get_sqlite_connection,
    get_sqlite_readonly_connection,
)
from src.serving.ops_control.middleware.audit_buffer import mask_sensitive_payload
from src.serving.ops_control.schemas.execution_schemas import (
    LocalJobDefinition,
    PipelineRunItem,
    PipelineRunListResponse,
    PipelineRunLogResponse,
)

logger = logging.getLogger(__name__)
OPS_PIPELINE_LOGS_DIR: Path = ZONE_05_CATALOG_STATE / "ops_pipeline_logs"
MIGRATION_002_PATH: Path = (
    Path(__file__).resolve().parent.parent / "db" / "migrations" / "002_create_pipeline_runs_table.sql"
)
_RUN_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,80}$")
_DEFAULT_EXEC_TIMEOUT_SEC = int(os.getenv("OPS_CLI_TIMEOUT_SECONDS", "1800"))
_STRIPPED_CHILD_ENV_VARS = frozenset({
    "OPS_JWT_SECRET_KEY",
    "ADMIN_API_KEY",
    "API_KEYS",
    "API_KEY",
    "AIRFLOW_API_PASSWORD",
    "AIRFLOW_API_USERNAME",
    "AIRFLOW__WEBSERVER__SECRET_KEY",
    "AIRFLOW_POSTGRES_PASSWORD",
    "TELEGRAM_BOT_TOKEN",
    "SMTP_PASSWORD",
    "NEO4J_PASSWORD",
    "MINIO_ROOT_PASSWORD",
    "ICEBERG_S3_SECRET_KEY",
    "GRAFANA_ADMIN_PASSWORD",
})
_STRIPPED_CHILD_ENV_PREFIXES = ("GEMINI_API_KEY", "OPS_SEED_")


@dataclass(frozen=True)
class LocalJobSpec:
    job_id: str
    name: str
    script_rel_path: str
    layer: str
    requires_duckdb_write: bool = True
    airflow_dag_id: Optional[str] = None
    fixed_args: tuple[str, ...] = field(default_factory=tuple)
    timeout_sec: int = _DEFAULT_EXEC_TIMEOUT_SEC


LOCAL_JOB_REGISTRY: Dict[str, LocalJobSpec] = {
    "job_market_bars_daily": LocalJobSpec(
        job_id="job_market_bars_daily",
        name="Market Bar Ingestion & Multi-Timeframe Builder (CLI-02)",
        script_rel_path="apps/data_pipelines/cli_02_ingest_bronze_core.py",
        layer="INGESTION_BRONZE",
        requires_duckdb_write=True,
        airflow_dag_id="dag_01_market_daily_eod",
    ),
    "job_silver_curate": LocalJobSpec(
        job_id="job_silver_curate",
        name="Silver Curation, DQ Firewall & CAMELS TTM Ratios (CLI-05)",
        script_rel_path="apps/data_pipelines/cli_05_curate_silver_all.py",
        layer="BRONZE_TO_SILVER",
        requires_duckdb_write=True,
        airflow_dag_id="dag_01_market_daily_eod",
    ),
    "job_gold_build_sync": LocalJobSpec(
        job_id="job_gold_build_sync",
        name="Gold Feature Store, Star Schema & Hive Partition Sync (CLI-09)",
        script_rel_path="apps/data_pipelines/cli_09_build_gold_lakehouse.py",
        layer="SILVER_TO_GOLD",
        requires_duckdb_write=True,
        airflow_dag_id="dag_01_market_daily_eod",
    ),
    "job_news_crawler": LocalJobSpec(
        job_id="job_news_crawler",
        name="Banking News Salience Filter & Gold Signals Curation (CLI-06)",
        script_rel_path="apps/data_pipelines/cli_06_curate_domain_signals.py",
        layer="BRONZE_TO_GOLD_NLP",
        requires_duckdb_write=True,
        airflow_dag_id="dag_02_news_hourly_nlp",
        fixed_args=("--domain", "news"),
    ),
    "job_macro_ingestion": LocalJobSpec(
        job_id="job_macro_ingestion",
        name="Macro Yield Curve & WiChart VNIBOR Ingest (CLI-03)",
        script_rel_path="apps/data_pipelines/cli_03_ingest_domain_feeds.py",
        layer="INGESTION_BRONZE_MACRO",
        requires_duckdb_write=True,
        airflow_dag_id="dag_04_quant_analytics_and_p2",
        fixed_args=("--source", "macro"),
    ),
    "job_macro_curate": LocalJobSpec(
        job_id="job_macro_curate",
        name="Macro Yield Curve & Point-in-Time Alignment (CLI-06)",
        script_rel_path="apps/data_pipelines/cli_06_curate_domain_signals.py",
        layer="SILVER_TO_GOLD_MACRO",
        requires_duckdb_write=True,
        airflow_dag_id="dag_04_quant_analytics_and_p2",
        fixed_args=("--domain", "macro"),
    ),
    "job_pdf_processor": LocalJobSpec(
        job_id="job_pdf_processor",
        name="Hybrid IR Filings PDF & RapidOCR Extraction (CLI-07)",
        script_rel_path="apps/data_pipelines/cli_07_extract_filings_ocr.py",
        layer="BRONZE_TO_SILVER_OCR",
        requires_duckdb_write=True,
        airflow_dag_id="dag_03_financials_quarterly",
        fixed_args=("--tier", "auto"),
    ),
    "job_financial_extractor": LocalJobSpec(
        job_id="job_financial_extractor",
        name="P2 Structured Financials, Flow, Ownership & Indices Ingest (CLI-03 P2)",
        script_rel_path="apps/data_pipelines/cli_03_ingest_domain_feeds.py",
        layer="INGESTION_BRONZE_P2",
        requires_duckdb_write=True,
        airflow_dag_id="dag_04_quant_analytics_and_p2",
        fixed_args=("--source", "p2"),
    ),
    "job_ta_verification_lab": LocalJobSpec(
        job_id="job_ta_verification_lab",
        name="Exhaustive 65-Model TA Verification & Anti-Snooping Lab (CLI-11)",
        script_rel_path="apps/data_pipelines/cli_11_run_quant_ta_and_forecast.py",
        layer="GOLD_QUANT_TA",
        requires_duckdb_write=True,
        airflow_dag_id="dag_04_quant_analytics_and_p2",
        fixed_args=("--task", "ta-verify", "--boot", "200"),
    ),
    "job_ts_forecast_walkforward": LocalJobSpec(
        job_id="job_ts_forecast_walkforward",
        name="Walk-Forward Time-Series Forecast & ACI Fan Chart (CLI-11)",
        script_rel_path="apps/data_pipelines/cli_11_run_quant_ta_and_forecast.py",
        layer="GOLD_QUANT_FORECAST",
        requires_duckdb_write=True,
        airflow_dag_id="dag_04_quant_analytics_and_p2",
        fixed_args=("--task", "forecast"),
    ),
    "job_news_ml_calibration": LocalJobSpec(
        job_id="job_news_ml_calibration",
        name="News ML Multi-Head Calibration & Topic Scorer (CLI-10)",
        script_rel_path="apps/data_pipelines/cli_10_run_news_nlp_models.py",
        layer="GOLD_NEWS_ML",
        requires_duckdb_write=True,
        airflow_dag_id="dag_04_quant_analytics_and_p2",
        fixed_args=("--task", "ml-calibration"),
    ),
    "job_forensic_audit": LocalJobSpec(
        job_id="job_forensic_audit",
        name="12-Criteria Forensic Lakehouse Audit Guard (CLI-13)",
        script_rel_path="apps/data_pipelines/cli_13_forensic_lakehouse_audit.py",
        layer="GOVERNANCE_AUDIT",
        requires_duckdb_write=False,
        airflow_dag_id="dag_04_quant_analytics_and_p2",
    ),
}

_RUN_QUEUE: queue.Queue[str] = queue.Queue()
_WORKER_STOP_EVENT = threading.Event()
_WRITER_ACTIVE_EVENT = threading.Event()
_STATE_LOCK = threading.Lock()
_WORKER_THREAD: Optional[threading.Thread] = None
_ACTIVE_RUN_ID: Optional[str] = None
_ACTIVE_PROC: Optional[subprocess.Popen[str]] = None
_CANCELLED_RUN_IDS: set[str] = set()
_TABLE_INITIALIZED = False


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_ops_pipeline_runs_table() -> None:
    """Create ops_pipeline_runs table & indexes idempotently in operational SQLite."""
    global _TABLE_INITIALIZED
    with _STATE_LOCK:
        conn = get_sqlite_connection()
        try:
            if MIGRATION_002_PATH.exists():
                sql_script = MIGRATION_002_PATH.read_text(encoding="utf-8")
                conn.executescript(sql_script)
            else:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS ops_pipeline_runs (
                        run_id TEXT PRIMARY KEY,
                        job_id TEXT NOT NULL,
                        execution_mode TEXT NOT NULL,
                        target_ref TEXT NOT NULL,
                        external_run_id TEXT,
                        status TEXT NOT NULL,
                        triggered_by TEXT NOT NULL,
                        triggered_role TEXT,
                        parameters_json TEXT,
                        queued_at TEXT NOT NULL,
                        started_at TEXT,
                        finished_at TEXT,
                        duration_sec REAL,
                        exit_code INTEGER,
                        log_path TEXT,
                        error_summary TEXT
                    );
                    """
                )
            conn.commit()
            _TABLE_INITIALIZED = True
        finally:
            conn.close()


def _ensure_table_ready() -> None:
    if not _TABLE_INITIALIZED:
        ensure_ops_pipeline_runs_table()


def recover_interrupted_runs() -> int:
    """Mark stale QUEUED/RUNNING local CLI runs from a previous server lifetime as FAILED."""
    ensure_ops_pipeline_runs_table()
    now_str = _utc_now_iso()
    conn = get_sqlite_connection()
    try:
        cur = conn.execute(
            """
            UPDATE ops_pipeline_runs
            SET status = 'FAILED',
                finished_at = ?,
                error_summary = 'Interrupted by server restart'
            WHERE execution_mode = 'LOCAL_CLI'
              AND status IN ('QUEUED', 'RUNNING');
            """,
            (now_str,),
        )
        conn.commit()
        return cur.rowcount or 0
    finally:
        conn.close()


def is_local_duckdb_writer_active() -> bool:
    return _WRITER_ACTIVE_EVENT.is_set()


def get_active_run_id() -> Optional[str]:
    with _STATE_LOCK:
        return _ACTIVE_RUN_ID


def get_queue_depth() -> int:
    return _RUN_QUEUE.qsize()


def is_worker_running() -> bool:
    with _STATE_LOCK:
        return _WORKER_THREAD is not None and _WORKER_THREAD.is_alive()


def _validate_run_id(run_id: str) -> str:
    clean = (run_id or "").strip()
    if not _RUN_ID_RE.match(clean):
        raise HTTPException(status_code=400, detail=f"run_id không hợp lệ: '{run_id}'")
    return clean


def _build_cli_args(spec: LocalJobSpec, parameters: Optional[Dict[str, Any]]) -> List[str]:
    if not parameters:
        return list(spec.fixed_args)

    if not isinstance(parameters, dict):
        raise HTTPException(status_code=400, detail="Tham số job phải là đối tượng JSON hợp lệ.")

    args: List[str] = []
    if spec.job_id == "job_market_bars_daily":
        allowed = {"skip_fetch", "timeframe"}
        unexpected = set(parameters.keys()) - allowed
        if unexpected:
            raise HTTPException(status_code=400, detail=f"Tham số không được phép cho {spec.job_id}: {sorted(unexpected)}")
        if "timeframe" in parameters and parameters["timeframe"] not in (None, "1D", "1H", "1W", "15m", "30m", "5m", "1m"):
            raise HTTPException(status_code=400, detail="Tham số 'timeframe' không hợp lệ.")
        if "skip_fetch" in parameters:
            args.append("--skip-fetch" if bool(parameters["skip_fetch"]) else "--auto-fetch")
    elif spec.job_id == "job_ta_verification_lab":
        allowed = {"boot"}
        unexpected = set(parameters.keys()) - allowed
        if unexpected:
            raise HTTPException(status_code=400, detail=f"Tham số không được phép cho {spec.job_id}: {sorted(unexpected)}")
        boot_raw = parameters.get("boot", 200)
        try:
            boot_val = max(50, min(500, int(boot_raw)))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Tham số 'boot' phải là số nguyên (50..500).") from exc
        args.extend(["--boot", str(boot_val)])
    elif spec.job_id == "job_news_ml_calibration":
        allowed = {"eval_only"}
        unexpected = set(parameters.keys()) - allowed
        if unexpected:
            raise HTTPException(status_code=400, detail=f"Tham số không được phép cho {spec.job_id}: {sorted(unexpected)}")
        if bool(parameters.get("eval_only")):
            args.append("--eval-only")
    else:
        if parameters:
            raise HTTPException(
                status_code=400,
                detail=f"Job '{spec.job_id}' không chấp nhận tham số tùy biến: {sorted(parameters.keys())}",
            )
        args.extend(spec.fixed_args)
    return args


def _row_to_run_item(row: sqlite3.Row | tuple[Any, ...]) -> PipelineRunItem:
    return PipelineRunItem(
        run_id=row[0],
        job_id=row[1],
        execution_mode=row[2],
        target_ref=row[3],
        external_run_id=row[4],
        status=row[5],
        triggered_by=row[6],
        triggered_role=row[7],
        parameters_json=row[8],
        queued_at=row[9],
        started_at=row[10],
        finished_at=row[11],
        duration_sec=row[12],
        exit_code=row[13],
        log_path=row[14],
        error_summary=row[15],
    )


_SELECT_RUN_COLS = """
    run_id, job_id, execution_mode, target_ref, external_run_id, status,
    triggered_by, triggered_role, parameters_json, queued_at, started_at,
    finished_at, duration_sec, exit_code, log_path, error_summary
"""


def get_pipeline_run(run_id: str) -> PipelineRunItem:
    clean_id = _validate_run_id(run_id)
    _ensure_table_ready()
    conn = get_sqlite_readonly_connection()
    try:
        row = conn.execute(
            f"SELECT {_SELECT_RUN_COLS} FROM ops_pipeline_runs WHERE run_id = ?",
            (clean_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy lần chạy '{clean_id}'.")
        return _row_to_run_item(row)
    finally:
        conn.close()


def list_pipeline_runs(
    limit: int = 30,
    offset: int = 0,
    status: Optional[str] = None,
    job_id: Optional[str] = None,
    execution_mode: Optional[str] = None,
) -> PipelineRunListResponse:
    _ensure_table_ready()
    where_clauses: List[str] = []
    params: List[Any] = []
    if status and status.strip():
        where_clauses.append("status = ?")
        params.append(status.strip().upper())
    if job_id and job_id.strip():
        where_clauses.append("job_id = ?")
        params.append(job_id.strip())
    if execution_mode and execution_mode.strip():
        where_clauses.append("execution_mode = ?")
        params.append(execution_mode.strip().upper())

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    conn = get_sqlite_readonly_connection()
    try:
        total = int(conn.execute(f"SELECT COUNT(*) FROM ops_pipeline_runs {where_sql}", params).fetchone()[0])
        rows = conn.execute(
            f"SELECT {_SELECT_RUN_COLS} FROM ops_pipeline_runs {where_sql} ORDER BY queued_at DESC LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()
        return PipelineRunListResponse(
            total=total,
            limit=limit,
            offset=offset,
            items=[_row_to_run_item(r) for r in rows],
        )
    finally:
        conn.close()


def get_latest_runs_by_job() -> Dict[str, PipelineRunItem]:
    """Return the most recent run per job_id from ops_pipeline_runs."""
    _ensure_table_ready()
    conn = get_sqlite_readonly_connection()
    try:
        rows = conn.execute(
            f"SELECT {_SELECT_RUN_COLS} FROM ops_pipeline_runs ORDER BY queued_at DESC LIMIT 500"
        ).fetchall()
    finally:
        conn.close()

    latest: Dict[str, PipelineRunItem] = {}
    for r in rows:
        item = _row_to_run_item(r)
        if item.job_id not in latest:
            latest[item.job_id] = item
    return latest


def list_local_job_definitions() -> List[LocalJobDefinition]:
    latest_map = get_latest_runs_by_job()
    items: List[LocalJobDefinition] = []
    for job_id, spec in LOCAL_JOB_REGISTRY.items():
        latest = latest_map.get(job_id)
        items.append(
            LocalJobDefinition(
                job_id=spec.job_id,
                name=spec.name,
                script_rel_path=spec.script_rel_path,
                layer=spec.layer,
                requires_duckdb_write=spec.requires_duckdb_write,
                airflow_dag_id=spec.airflow_dag_id,
                last_status=latest.status if latest else None,
                last_run_id=latest.run_id if latest else None,
                last_run_at=(latest.finished_at or latest.started_at or latest.queued_at) if latest else None,
                last_exit_code=latest.exit_code if latest else None,
            )
        )
    return items


def _terminate_process_tree(proc: subprocess.Popen[str], grace_sec: float = 2.0) -> None:
    """Terminate child process and its process group/subtree safely across Windows & POSIX."""
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        return
    try:
        proc.wait(timeout=grace_sec)
        return
    except subprocess.TimeoutExpired:
        pass
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                shell=False,
            )
        except Exception:
            pass
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass


def record_airflow_run(
    dag_id: str,
    dag_run_id: str,
    triggered_by: str,
    triggered_role: Optional[str] = None,
    parameters: Optional[Dict[str, Any]] = None,
    job_id: Optional[str] = None,
    state: str = "QUEUED",
) -> PipelineRunItem:
    """Persist an Airflow DAG trigger into ops_pipeline_runs ledger."""
    _ensure_table_ready()
    run_id = f"af_{uuid.uuid4().hex[:12]}"
    now_str = _utc_now_iso()
    raw_params_json = json.dumps(parameters or {}, ensure_ascii=False)
    params_json = mask_sensitive_payload(raw_params_json) or "{}"
    mapped_job = job_id or f"airflow:{dag_id}"
    norm_status = "QUEUED" if state.upper() in ("QUEUED", "NONE") else state.upper()

    conn = get_sqlite_connection()
    try:
        conn.execute(
            """
            INSERT INTO ops_pipeline_runs (
                run_id, job_id, execution_mode, target_ref, external_run_id, status,
                triggered_by, triggered_role, parameters_json, queued_at
            )
            VALUES (?, ?, 'AIRFLOW_DAG', ?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, mapped_job, dag_id, dag_run_id, norm_status, triggered_by, triggered_role, params_json, now_str),
        )
        conn.commit()
    finally:
        conn.close()
    return get_pipeline_run(run_id)


def enqueue_local_run(
    job_id: str,
    triggered_by: str,
    triggered_role: Optional[str] = None,
    parameters: Optional[Dict[str, Any]] = None,
    enqueue_worker: bool = True,
) -> PipelineRunItem:
    """Validate against LOCAL_JOB_REGISTRY, persist QUEUED row, and enqueue Single-Writer execution."""
    if job_id not in LOCAL_JOB_REGISTRY:
        valid_str = ", ".join(sorted(LOCAL_JOB_REGISTRY.keys()))
        raise HTTPException(
            status_code=400,
            detail=f"Job ID '{job_id}' không hợp lệ. Các job hợp lệ: [{valid_str}]",
        )

    spec = LOCAL_JOB_REGISTRY[job_id]
    _build_cli_args(spec, parameters)  # Eager parameter validation before queuing
    _ensure_table_ready()

    run_id = f"cli_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    now_str = _utc_now_iso()
    OPS_PIPELINE_LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_file = OPS_PIPELINE_LOGS_DIR / f"{run_id}.log"
    raw_params_json = json.dumps(parameters or {}, ensure_ascii=False)
    params_json = mask_sensitive_payload(raw_params_json) or "{}"

    conn = get_sqlite_connection()
    try:
        conn.execute(
            """
            INSERT INTO ops_pipeline_runs (
                run_id, job_id, execution_mode, target_ref, status,
                triggered_by, triggered_role, parameters_json, queued_at, log_path
            )
            VALUES (?, ?, 'LOCAL_CLI', ?, 'QUEUED', ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                spec.job_id,
                spec.script_rel_path,
                triggered_by,
                triggered_role,
                params_json,
                now_str,
                str(log_file),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    if enqueue_worker:
        _RUN_QUEUE.put(run_id)

    return get_pipeline_run(run_id)


def _invalidate_caches_after_write() -> None:
    try:
        from src.serving.components.data_loader import invalidate_all_cache, invalidate_macro_cache
        invalidate_all_cache()
        invalidate_macro_cache()
    except Exception:
        pass
    try:
        from src.serving.ops_control.services.monitoring_service import invalidate_sla_cache
        invalidate_sla_cache()
    except Exception:
        pass
    try:
        from src.serving.ops_control.services.governance_service import invalidate_telemetry_cache
        invalidate_telemetry_cache()
    except Exception:
        pass


def execute_single_run(run_id: str) -> PipelineRunItem:
    """Execute one persisted LOCAL_CLI run deterministically with Single-Writer DuckDB protection."""
    global _ACTIVE_RUN_ID, _ACTIVE_PROC
    run = get_pipeline_run(run_id)
    if run.status != "QUEUED":
        return run

    spec = LOCAL_JOB_REGISTRY.get(run.job_id)
    if not spec:
        raise HTTPException(status_code=400, detail=f"Job ID '{run.job_id}' không hợp lệ.")

    try:
        params = json.loads(run.parameters_json) if run.parameters_json else {}
    except json.JSONDecodeError:
        params = {}
    cli_args = _build_cli_args(spec, params)

    script_candidate = Path(spec.script_rel_path)
    script_abs_path = (
        script_candidate.resolve()
        if script_candidate.is_absolute()
        else (REPO_ROOT / script_candidate).resolve()
    )
    if not script_abs_path.is_relative_to(REPO_ROOT.resolve()) or not script_abs_path.is_file():
        raise HTTPException(status_code=400, detail="Đường dẫn script ngoài phạm vi repository hoặc không tồn tại.")

    safe_logs_dir = OPS_PIPELINE_LOGS_DIR.resolve()
    safe_logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = (Path(run.log_path).resolve() if run.log_path else (safe_logs_dir / f"{run.run_id}.log").resolve())
    if not log_file.is_relative_to(safe_logs_dir):
        raise HTTPException(status_code=400, detail="Đường dẫn log nằm ngoài vùng lưu trữ cho phép.")

    started_dt = datetime.now(timezone.utc)
    started_str = started_dt.isoformat()
    exit_code: Optional[int] = None
    error_summary: Optional[str] = None
    final_status = "FAILED"
    writer_paused = False
    transitioned_to_running = False

    try:
        if spec.requires_duckdb_write:
            _WRITER_ACTIVE_EVENT.set()
            writer_paused = True
            try:
                from src.serving.components.data_loader import get_duckdb_client

                get_duckdb_client().begin_writer_pause(wait_timeout=5.0)
            except Exception as pause_exc:
                logger.warning("Could not pause DuckDB read pool cleanly before %s: %s", run.job_id, pause_exc)

        conn = get_sqlite_connection()
        try:
            cur = conn.execute(
                "UPDATE ops_pipeline_runs SET status = 'RUNNING', started_at = ? WHERE run_id = ? AND status = 'QUEUED'",
                (started_str, run.run_id),
            )
            conn.commit()
            transitioned_to_running = (cur.rowcount or 0) > 0
        finally:
            conn.close()

        if not transitioned_to_running:
            return get_pipeline_run(run.run_id)

        with _STATE_LOCK:
            _ACTIVE_RUN_ID = run.run_id

        log_file.parent.mkdir(parents=True, exist_ok=True)
        child_env = {
            k: v
            for k, v in os.environ.items()
            if k not in _STRIPPED_CHILD_ENV_VARS
            and not any(k.startswith(pfx) for pfx in _STRIPPED_CHILD_ENV_PREFIXES)
        }
        child_env["PYTHONIOENCODING"] = "utf-8"
        child_env["PYTHONUNBUFFERED"] = "1"

        popen_kwargs: Dict[str, Any] = {
            "cwd": str(REPO_ROOT),
            "stdout": None,
            "stderr": subprocess.STDOUT,
            "shell": False,
            "close_fds": True,
            "text": True,
            "env": child_env,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True

        with log_file.open("w", encoding="utf-8", errors="replace") as log_f:
            log_f.write(
                f"[{started_str}] DA2 Ops Executor starting {spec.job_id} ({script_abs_path.name} {' '.join(cli_args)})\n"
            )
            log_f.flush()

            popen_kwargs["stdout"] = log_f
            proc = subprocess.Popen(
                [sys.executable, str(script_abs_path), *cli_args],
                **popen_kwargs,
            )
            with _STATE_LOCK:
                _ACTIVE_PROC = proc

            try:
                exit_code = proc.wait(timeout=spec.timeout_sec)
            except subprocess.TimeoutExpired:
                _terminate_process_tree(proc)
                exit_code = -1
                error_summary = f"Execution timed out after {spec.timeout_sec}s"
            log_f.write(f"\n[{_utc_now_iso()}] Process exited with code {exit_code}\n")

        with _STATE_LOCK:
            was_cancelled = run.run_id in _CANCELLED_RUN_IDS
            _CANCELLED_RUN_IDS.discard(run.run_id)

        if was_cancelled:
            final_status = "CANCELLED"
            error_summary = "Cancelled by operator"
        elif exit_code == 0:
            final_status = "SUCCESS"
        else:
            final_status = "FAILED"
            if not error_summary:
                raw_err = _extract_last_error_line(log_file) or f"Process exited with status {exit_code}"
                error_summary = mask_sensitive_payload(raw_err)
    except Exception as exc:
        final_status = "FAILED"
        error_summary = mask_sensitive_payload(str(exc)[:400])
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            with log_file.open("a", encoding="utf-8", errors="replace") as log_f:
                log_f.write(f"\n[EXECUTOR ERROR] {mask_sensitive_payload(str(exc))}\n")
        except OSError:
            pass
    finally:
        with _STATE_LOCK:
            _ACTIVE_PROC = None
            _ACTIVE_RUN_ID = None

        if transitioned_to_running:
            finished_dt = datetime.now(timezone.utc)
            duration_sec = round((finished_dt - started_dt).total_seconds(), 2)
            conn = get_sqlite_connection()
            try:
                conn.execute(
                    """
                    UPDATE ops_pipeline_runs
                    SET status = ?, finished_at = ?, duration_sec = ?, exit_code = ?, error_summary = ?
                    WHERE run_id = ?
                    """,
                    (final_status, finished_dt.isoformat(), duration_sec, exit_code, error_summary, run.run_id),
                )
                conn.commit()
            finally:
                conn.close()

        if writer_paused:
            _WRITER_ACTIVE_EVENT.clear()
            try:
                from src.serving.components.data_loader import get_duckdb_client

                get_duckdb_client().end_writer_pause()
            except Exception:
                pass
            _invalidate_caches_after_write()

    return get_pipeline_run(run.run_id)


def _extract_last_error_line(log_file: Path) -> Optional[str]:
    if not log_file.exists():
        return None
    try:
        recent_lines: deque[str] = deque(maxlen=250)
        with log_file.open("r", encoding="utf-8", errors="replace") as f:
            for raw in f:
                stripped = raw.strip()
                if stripped:
                    recent_lines.append(stripped)
        if not recent_lines:
            return None
        for ln in reversed(recent_lines):
            if "error" in ln.lower() or "exception" in ln.lower() or "failed" in ln.lower():
                return ln[:300]
        return recent_lines[-1][:300]
    except OSError:
        return None


def cancel_pipeline_run(run_id: str) -> PipelineRunItem:
    run = get_pipeline_run(run_id)
    if run.status in ("SUCCESS", "FAILED", "CANCELLED"):
        return run
    if run.execution_mode != "LOCAL_CLI":
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ hủy tác vụ LOCAL_CLI từ Worker Queue.")

    if run.status == "QUEUED":
        conn = get_sqlite_connection()
        try:
            conn.execute(
                """
                UPDATE ops_pipeline_runs
                SET status = 'CANCELLED', finished_at = ?, error_summary = 'Cancelled while queued'
                WHERE run_id = ? AND status = 'QUEUED'
                """,
                (_utc_now_iso(), run.run_id),
            )
            conn.commit()
        finally:
            conn.close()
        return get_pipeline_run(run.run_id)

    proc_to_stop: Optional[subprocess.Popen[str]] = None
    with _STATE_LOCK:
        proc = _ACTIVE_PROC if _ACTIVE_RUN_ID == run.run_id else None
        if proc is not None and proc.poll() is None:
            _CANCELLED_RUN_IDS.add(run.run_id)
            proc_to_stop = proc
    if proc_to_stop is not None:
        _terminate_process_tree(proc_to_stop)
    return get_pipeline_run(run.run_id)


def read_run_log_tail(run_id: str, tail_lines: int = 200) -> PipelineRunLogResponse:
    run = get_pipeline_run(run_id)
    clamped_tail = max(10, min(int(tail_lines), 2000))
    safe_dir = OPS_PIPELINE_LOGS_DIR.resolve()
    candidate = Path(run.log_path).resolve() if run.log_path else (safe_dir / f"{run.run_id}.log").resolve()

    if not candidate.is_relative_to(safe_dir):
        raise HTTPException(status_code=400, detail="Đường dẫn log nằm ngoài vùng lưu trữ cho phép.")

    if not candidate.exists():
        return PipelineRunLogResponse(
            run_id=run.run_id,
            status=run.status,
            log_path=candidate.name,
            line_count=0,
            content="(Log file chưa được tạo hoặc run đang chờ trong hàng đợi...)",
        )

    tail_buf: deque[str] = deque(maxlen=clamped_tail)
    with candidate.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            tail_buf.append(line.rstrip("\r\n"))
    tail = list(tail_buf)
    return PipelineRunLogResponse(
        run_id=run.run_id,
        status=run.status,
        log_path=candidate.name,
        line_count=len(tail),
        content=mask_sensitive_payload("\n".join(tail)),
    )


def _worker_loop() -> None:
    while not _WORKER_STOP_EVENT.is_set():
        try:
            run_id = _RUN_QUEUE.get(timeout=0.5)
        except queue.Empty:
            continue
        try:
            execute_single_run(run_id)
        except Exception:
            logger.exception("Unexpected error in Single-Writer executor worker for run_id=%s", run_id)
        finally:
            _RUN_QUEUE.task_done()


def start_pipeline_worker() -> None:
    """Start Single-Writer daemon worker inside FastAPI lifespan (never on module import)."""
    global _WORKER_THREAD
    with _STATE_LOCK:
        if _WORKER_THREAD is not None and _WORKER_THREAD.is_alive():
            return
        _WORKER_STOP_EVENT.clear()
        t = threading.Thread(target=_worker_loop, name="ops-single-writer-executor", daemon=True)
        t.start()
        _WORKER_THREAD = t


def stop_pipeline_worker(timeout: float = 3.0) -> None:
    global _WORKER_THREAD
    _WORKER_STOP_EVENT.set()
    with _STATE_LOCK:
        t = _WORKER_THREAD
        _WORKER_THREAD = None
        active_proc = _ACTIVE_PROC
        active_run_id = _ACTIVE_RUN_ID
        if active_proc is not None and active_proc.poll() is None and active_run_id:
            _CANCELLED_RUN_IDS.add(active_run_id)
    if active_proc is not None:
        _terminate_process_tree(active_proc, grace_sec=min(2.0, timeout))
    if t is not None and t.is_alive():
        t.join(timeout=timeout)
