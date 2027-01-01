"""Apache Airflow REST API (:8080) Control Plane Bridge Service (SPEC_23).

Safely probes Docker Airflow webserver health, lists DAGs, triggers DAG runs,
and fetches task logs with strict anti-SSRF regex validation and graceful Offline handling.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlsplit, urlunsplit

import requests
from fastapi import HTTPException

from config.paths import REPO_ROOT

try:
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env", override=False)
except ImportError:
    pass

from src.serving.ops_control.schemas.execution_schemas import (
    AirflowDagItem,
    AirflowDagListResponse,
    AirflowDagRunItem,
    AirflowStatusResponse,
    AirflowTaskInstanceItem,
    AirflowTaskLogResponse,
    PipelineRunItem,
)
from src.serving.ops_control.services.pipeline_executor_service import record_airflow_run

AIRFLOW_API_BASE_URL: str = os.getenv("AIRFLOW_API_BASE_URL", "http://127.0.0.1:8080/api/v1").rstrip("/")
AIRFLOW_API_USERNAME: str = os.getenv("AIRFLOW_API_USERNAME", "")
AIRFLOW_API_PASSWORD: str = os.getenv("AIRFLOW_API_PASSWORD", "")
AIRFLOW_HTTP_TIMEOUT_SECONDS: float = float(os.getenv("AIRFLOW_HTTP_TIMEOUT_SECONDS", "4.0"))
_MAX_AIRFLOW_LOG_CHARS = 2 * 1024 * 1024

_DAG_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
_RUN_TASK_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.:\-+]{0,199}$")


def _safe_base_url() -> str:
    raw = (AIRFLOW_API_BASE_URL or "http://127.0.0.1:8080/api/v1").strip().rstrip("/")
    parsed = urlsplit(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=500, detail="Cấu hình AIRFLOW_API_BASE_URL không hợp lệ.")
    host_port = parsed.hostname if parsed.port is None else f"{parsed.hostname}:{parsed.port}"
    return urlunsplit((parsed.scheme, host_port, parsed.path.rstrip("/"), "", ""))


def _validate_dag_id(dag_id: str) -> str:
    clean = (dag_id or "").strip()
    if clean in (".", "..") or ".." in clean or not _DAG_ID_RE.match(clean):
        raise HTTPException(status_code=400, detail=f"DAG ID không hợp lệ: '{dag_id}'")
    return clean


def _validate_run_or_task_id(val: str, label: str) -> str:
    clean = (val or "").strip()
    if clean in (".", "..") or ".." in clean or not _RUN_TASK_ID_RE.match(clean):
        raise HTTPException(status_code=400, detail=f"{label} không hợp lệ: '{val}'")
    return clean


def _get_auth() -> Optional[Tuple[str, str]]:
    if AIRFLOW_API_USERNAME and AIRFLOW_API_PASSWORD:
        return (AIRFLOW_API_USERNAME, AIRFLOW_API_PASSWORD)
    return None


def _airflow_request(
    method: str,
    rel_path: str,
    json_body: Optional[Dict[str, Any]] = None,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: Optional[float] = None,
) -> requests.Response:
    url = f"{_safe_base_url()}/{rel_path.lstrip('/')}"
    return requests.request(
        method,
        url,
        json=json_body,
        params=params,
        headers=headers,
        auth=_get_auth(),
        timeout=timeout if timeout is not None else AIRFLOW_HTTP_TIMEOUT_SECONDS,
        allow_redirects=False,
    )


def get_airflow_health() -> AirflowStatusResponse:
    """Probe Airflow /api/v1/health cleanly; never raise when container is stopped."""
    safe_url = _safe_base_url()
    try:
        resp = _airflow_request("GET", "health")
    except requests.RequestException as exc:
        return AirflowStatusResponse(
            online=False,
            status="OFFLINE",
            base_url=safe_url,
            detail=f"Airflow chưa sẵn sàng ({type(exc).__name__}).",
        )

    if resp.status_code in (401, 403):
        return AirflowStatusResponse(
            online=False,
            status="AUTH_REQUIRED",
            base_url=safe_url,
            detail=f"Airflow từ chối xác thực HTTP {resp.status_code}. Cấu hình AIRFLOW_API_USERNAME / AIRFLOW_API_PASSWORD.",
        )

    if resp.status_code >= 500 or 300 <= resp.status_code < 400:
        return AirflowStatusResponse(
            online=False,
            status="DEGRADED",
            base_url=safe_url,
            detail=f"Airflow health trả về HTTP {resp.status_code}.",
        )

    if resp.status_code != 200:
        return AirflowStatusResponse(
            online=False,
            status="OFFLINE",
            base_url=safe_url,
            detail=f"Airflow trả về HTTP {resp.status_code}.",
        )

    try:
        payload = resp.json() if hasattr(resp, "json") else {}
    except ValueError:
        return AirflowStatusResponse(
            online=False,
            status="DEGRADED",
            base_url=safe_url,
            detail="Airflow /health trả về phản hồi không phải JSON hợp lệ.",
        )
    meta_st = (payload.get("metadatabase") or {}).get("status")
    sched_st = (payload.get("scheduler") or {}).get("status")
    healthy = (meta_st == "healthy") and (sched_st == "healthy")
    return AirflowStatusResponse(
        online=True,
        status="ONLINE" if healthy else "DEGRADED",
        base_url=safe_url,
        metadatabase_status=meta_st,
        scheduler_status=sched_st,
        detail="Kết nối Airflow Control Plane thành công." if healthy else "Airflow Webserver bật nhưng Scheduler/DB chưa healthy.",
    )


def list_airflow_dags() -> AirflowDagListResponse:
    safe_url = _safe_base_url()
    status = get_airflow_health()
    if not status.online:
        return AirflowDagListResponse(airflow_status=status, dags=[])

    try:
        resp = _airflow_request("GET", "dags", params={"limit": 50})
        if resp.status_code in (401, 403):
            return AirflowDagListResponse(
                airflow_status=AirflowStatusResponse(
                    online=False,
                    status="AUTH_REQUIRED",
                    base_url=safe_url,
                    detail=f"Airflow /dags yêu cầu xác thực (HTTP {resp.status_code}).",
                ),
                dags=[],
            )
        if resp.status_code != 200:
            return AirflowDagListResponse(
                airflow_status=AirflowStatusResponse(
                    online=False,
                    status="DEGRADED",
                    base_url=safe_url,
                    detail=f"Airflow /dags trả về HTTP {resp.status_code}.",
                ),
                dags=[],
            )
        raw_dags = (resp.json() or {}).get("dags", [])
    except (requests.RequestException, ValueError) as exc:
        return AirflowDagListResponse(
            airflow_status=AirflowStatusResponse(
                online=False,
                status="OFFLINE",
                base_url=safe_url,
                detail=f"Mất kết nối Airflow ({type(exc).__name__}).",
            ),
            dags=[],
        )

    dags: List[AirflowDagItem] = []
    for d in raw_dags:
        tags = [t.get("name", "") for t in (d.get("tags") or []) if isinstance(t, dict) and t.get("name")]
        sched = d.get("timetable_description")
        if not sched and isinstance(d.get("schedule_interval"), dict):
            sched = d["schedule_interval"].get("value")
        elif not sched and d.get("schedule_interval"):
            sched = str(d.get("schedule_interval"))
        dags.append(
            AirflowDagItem(
                dag_id=d["dag_id"],
                is_paused=bool(d.get("is_paused", False)),
                is_active=bool(d.get("is_active", True)),
                description=d.get("description"),
                schedule_interval=sched,
                tags=tags,
            )
        )
    return AirflowDagListResponse(airflow_status=status, dags=dags)


def trigger_airflow_dag(
    dag_id: str,
    conf: Optional[Dict[str, Any]],
    triggered_by: str,
    triggered_role: Optional[str] = None,
    job_id: Optional[str] = None,
) -> PipelineRunItem:
    clean_dag_id = _validate_dag_id(dag_id)
    q_dag_id = quote(clean_dag_id, safe="")
    try:
        resp = _airflow_request("POST", f"dags/{q_dag_id}/dagRuns", json_body={"conf": conf or {}})
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Airflow đang Offline hoặc không thể kết nối ({type(exc).__name__}).",
        ) from exc

    if resp.status_code in (401, 403):
        raise HTTPException(
            status_code=502,
            detail=f"Airflow từ chối xác thực HTTP {resp.status_code}. Kiểm tra AIRFLOW_API_USERNAME/PASSWORD.",
        )
    if resp.status_code == 404:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy DAG '{clean_dag_id}' trên Airflow.")
    if resp.status_code >= 300:
        raise HTTPException(status_code=502, detail=f"Airflow trả về lỗi HTTP {resp.status_code}.")

    try:
        data = resp.json() or {}
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Airflow trả về JSON không hợp lệ.") from exc
    dag_run_id = str(data.get("dag_run_id") or "")
    state = str(data.get("state") or "queued")
    return record_airflow_run(
        dag_id=clean_dag_id,
        dag_run_id=dag_run_id,
        triggered_by=triggered_by,
        triggered_role=triggered_role,
        parameters=conf,
        job_id=job_id,
        state=state,
    )


def list_airflow_dag_runs(dag_id: str, limit: int = 15) -> List[AirflowDagRunItem]:
    clean_dag_id = _validate_dag_id(dag_id)
    q_dag_id = quote(clean_dag_id, safe="")
    try:
        resp = _airflow_request(
            "GET",
            f"dags/{q_dag_id}/dagRuns",
            params={"order_by": "-execution_date", "limit": max(1, min(limit, 50))},
        )
    except requests.RequestException:
        return []
    if resp.status_code != 200:
        return []

    try:
        raw_runs = (resp.json() or {}).get("dag_runs", [])
    except ValueError:
        return []
    return [
        AirflowDagRunItem(
            dag_id=clean_dag_id,
            dag_run_id=r["dag_run_id"],
            state=str(r.get("state") or "unknown"),
            execution_date=r.get("execution_date"),
            start_date=r.get("start_date"),
            end_date=r.get("end_date"),
        )
        for r in raw_runs
    ]


def get_airflow_task_instances(dag_id: str, dag_run_id: str) -> List[AirflowTaskInstanceItem]:
    clean_dag_id = _validate_dag_id(dag_id)
    clean_run_id = _validate_run_or_task_id(dag_run_id, "dag_run_id")
    q_dag_id = quote(clean_dag_id, safe="")
    q_run_id = quote(clean_run_id, safe="")
    try:
        resp = _airflow_request("GET", f"dags/{q_dag_id}/dagRuns/{q_run_id}/taskInstances")
    except requests.RequestException as exc:
        raise HTTPException(status_code=503, detail=f"Airflow không phản hồi: {type(exc).__name__}") from exc

    if resp.status_code >= 300:
        raise HTTPException(status_code=502, detail=f"Không thể lấy taskInstances từ Airflow (HTTP {resp.status_code}).")

    try:
        tasks = (resp.json() or {}).get("task_instances", [])
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Airflow taskInstances JSON không hợp lệ.") from exc
    return [
        AirflowTaskInstanceItem(
            task_id=t["task_id"],
            dag_id=clean_dag_id,
            dag_run_id=clean_run_id,
            state=t.get("state"),
            try_number=int(t.get("try_number") or 1),
            duration=t.get("duration"),
            start_date=t.get("start_date"),
            end_date=t.get("end_date"),
        )
        for t in tasks
    ]


def get_airflow_task_log(
    dag_id: str,
    dag_run_id: str,
    task_id: str,
    try_number: int = 1,
) -> AirflowTaskLogResponse:
    clean_dag_id = _validate_dag_id(dag_id)
    clean_run_id = _validate_run_or_task_id(dag_run_id, "dag_run_id")
    clean_task_id = _validate_run_or_task_id(task_id, "task_id")
    safe_try = max(1, min(int(try_number), 20))
    q_dag_id = quote(clean_dag_id, safe="")
    q_run_id = quote(clean_run_id, safe="")
    q_task_id = quote(clean_task_id, safe="")

    try:
        resp = _airflow_request(
            "GET",
            f"dags/{q_dag_id}/dagRuns/{q_run_id}/taskInstances/{q_task_id}/logs/{safe_try}",
            headers={"Accept": "text/plain"},
            timeout=max(AIRFLOW_HTTP_TIMEOUT_SECONDS, 10.0),
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=503, detail=f"Airflow không phản hồi: {type(exc).__name__}") from exc

    if resp.status_code >= 300:
        raise HTTPException(status_code=502, detail=f"Airflow log API trả về HTTP {resp.status_code}.")

    raw_text = getattr(resp, "text", None)
    if isinstance(raw_text, str) and raw_text:
        content = raw_text
    else:
        try:
            content = str(resp.json() if hasattr(resp, "json") else "")
        except ValueError:
            content = ""
    if len(content) > _MAX_AIRFLOW_LOG_CHARS:
        content = content[:_MAX_AIRFLOW_LOG_CHARS] + "\n...[AIRFLOW LOG TRUNCATED AT 2MB]"
    from src.serving.ops_control.middleware.audit_buffer import mask_sensitive_payload

    return AirflowTaskLogResponse(
        dag_id=clean_dag_id,
        dag_run_id=clean_run_id,
        task_id=clean_task_id,
        try_number=safe_try,
        content=mask_sensitive_payload(content),
    )
