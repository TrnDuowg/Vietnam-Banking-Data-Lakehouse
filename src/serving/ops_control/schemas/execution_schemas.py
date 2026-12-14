"""Pydantic V2 Schemas for System 2 Hybrid Execution Control Plane (Local CLI + Airflow :8080)."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


_MAX_PARAM_BYTES = 16 * 1024


def _validate_param_size(value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if value is None:
        return None
    encoded = json.dumps(value, ensure_ascii=False).encode("utf-8")
    if len(encoded) > _MAX_PARAM_BYTES:
        raise ValueError(f"Payload tham số vượt giới hạn {_MAX_PARAM_BYTES} bytes.")
    return value


class AirflowStatusResponse(BaseModel):
    online: bool
    status: Literal["ONLINE", "OFFLINE", "AUTH_REQUIRED", "DEGRADED"]
    base_url: str
    metadatabase_status: Optional[str] = None
    scheduler_status: Optional[str] = None
    detail: Optional[str] = None


class LocalJobDefinition(BaseModel):
    job_id: str
    name: str
    script_rel_path: str
    layer: str
    requires_duckdb_write: bool
    airflow_dag_id: Optional[str] = None
    last_status: Optional[str] = None
    last_run_id: Optional[str] = None
    last_run_at: Optional[str] = None
    last_exit_code: Optional[int] = None


class TriggerRunRequest(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=128)
    execution_mode: Literal["LOCAL_CLI", "AIRFLOW_DAG"] = "LOCAL_CLI"
    parameters: Optional[Dict[str, Any]] = None

    @field_validator("parameters")
    @classmethod
    def _cap_parameters(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return _validate_param_size(v)


class PipelineRunItem(BaseModel):
    run_id: str
    job_id: str
    execution_mode: str
    target_ref: str
    external_run_id: Optional[str] = None
    status: str
    triggered_by: str
    triggered_role: Optional[str] = None
    parameters_json: Optional[str] = None
    queued_at: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    duration_sec: Optional[float] = None
    exit_code: Optional[int] = None
    log_path: Optional[str] = None
    error_summary: Optional[str] = None


class PipelineRunListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[PipelineRunItem]


class PipelineRunLogResponse(BaseModel):
    run_id: str
    status: str
    log_path: Optional[str] = None
    line_count: int
    content: str


class AirflowDagItem(BaseModel):
    dag_id: str
    is_paused: bool
    is_active: bool
    description: Optional[str] = None
    schedule_interval: Optional[str] = None
    tags: List[str] = Field(default_factory=list)


class AirflowDagListResponse(BaseModel):
    airflow_status: AirflowStatusResponse
    dags: List[AirflowDagItem]


class AirflowTriggerRequest(BaseModel):
    conf: Optional[Dict[str, Any]] = None

    @field_validator("conf")
    @classmethod
    def _cap_conf(cls, v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        return _validate_param_size(v)


class AirflowDagRunItem(BaseModel):
    dag_id: str
    dag_run_id: str
    state: str
    execution_date: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class AirflowTaskInstanceItem(BaseModel):
    task_id: str
    dag_id: str
    dag_run_id: str
    state: Optional[str] = None
    try_number: int = 1
    duration: Optional[float] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class AirflowTaskLogResponse(BaseModel):
    dag_id: str
    dag_run_id: str
    task_id: str
    try_number: int
    content: str


class ExecutionControlStatusResponse(BaseModel):
    airflow_status: AirflowStatusResponse
    local_worker_running: bool
    writer_busy: bool
    active_run_id: Optional[str] = None
    queue_depth: int
    jobs: List[LocalJobDefinition]
