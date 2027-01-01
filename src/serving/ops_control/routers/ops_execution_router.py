"""FastAPI Router for System 2 Hybrid Execution Control Plane (/api/ops/execution/*)."""

from __future__ import annotations

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from src.serving.ops_control.auth.dependencies import require_roles
from src.serving.ops_control.schemas.auth_schemas import UserInfo
from src.serving.ops_control.schemas.execution_schemas import (
    AirflowDagListResponse,
    AirflowDagRunItem,
    AirflowTaskInstanceItem,
    AirflowTaskLogResponse,
    AirflowTriggerRequest,
    ExecutionControlStatusResponse,
    PipelineRunItem,
    PipelineRunListResponse,
    PipelineRunLogResponse,
    TriggerRunRequest,
)
from src.serving.ops_control.services.airflow_bridge_service import (
    get_airflow_health,
    get_airflow_task_instances,
    get_airflow_task_log,
    list_airflow_dag_runs,
    list_airflow_dags,
    trigger_airflow_dag,
)
from src.serving.ops_control.services.pipeline_executor_service import (
    LOCAL_JOB_REGISTRY,
    cancel_pipeline_run,
    enqueue_local_run,
    get_active_run_id,
    get_pipeline_run,
    get_queue_depth,
    is_local_duckdb_writer_active,
    is_worker_running,
    list_local_job_definitions,
    list_pipeline_runs,
    read_run_log_tail,
)

execution_router = APIRouter()

ALL_AUTHENTICATED_ROLES = ["ROLE_ADMIN", "ROLE_DATA_ENGINEER", "ROLE_AUDITOR", "ROLE_VIEWER"]
OPS_LOG_READ_ROLES = ["ROLE_ADMIN", "ROLE_DATA_ENGINEER", "ROLE_AUDITOR"]
OPS_OPERATOR_ROLES = ["ROLE_ADMIN", "ROLE_DATA_ENGINEER"]
ALLOWED_AIRFLOW_DAGS = {
    s.airflow_dag_id for s in LOCAL_JOB_REGISTRY.values() if s.airflow_dag_id
} | {
    "dag_01_market_daily_eod",
    "dag_02_news_hourly_nlp",
    "dag_03_financials_quarterly",
    "dag_04_quant_analytics_and_p2",
}


def _redact_run_for_viewer(item: PipelineRunItem, current_user: UserInfo) -> PipelineRunItem:
    roles = set(current_user.roles or [])
    if roles & {"ROLE_ADMIN", "ROLE_DATA_ENGINEER", "ROLE_AUDITOR"}:
        return item
    return item.model_copy(update={"log_path": None, "parameters_json": None})


def _assert_allowed_dag_id(dag_id: str) -> str:
    from src.serving.ops_control.services.airflow_bridge_service import _validate_dag_id

    clean_dag = _validate_dag_id(dag_id)
    if clean_dag not in ALLOWED_AIRFLOW_DAGS:
        raise HTTPException(
            status_code=400,
            detail=f"Airflow DAG '{clean_dag}' không nằm trong danh sách DAG được ủy quyền vận hành.",
        )
    return clean_dag


@execution_router.get(
    "/status",
    response_model=ExecutionControlStatusResponse,
    tags=["Ops Execution Control Plane"],
    summary="Trạng thái tổng quan Execution Control (Local CLI Queue + Airflow :8080)",
)
def read_execution_status(
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    return ExecutionControlStatusResponse(
        airflow_status=get_airflow_health(),
        local_worker_running=is_worker_running(),
        writer_busy=is_local_duckdb_writer_active(),
        active_run_id=get_active_run_id(),
        queue_depth=get_queue_depth(),
        jobs=list_local_job_definitions(),
    )


@execution_router.get(
    "/runs",
    response_model=PipelineRunListResponse,
    tags=["Ops Execution Control Plane"],
    summary="Lịch sử thực thi Pipeline Runs (LOCAL_CLI & AIRFLOW_DAG)",
)
def read_execution_runs(
    limit: int = Query(30, ge=1, le=200),
    offset: int = Query(0, ge=0),
    status: Optional[str] = Query(None),
    job_id: Optional[str] = Query(None),
    execution_mode: Optional[str] = Query(None),
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    result = list_pipeline_runs(
        limit=limit,
        offset=offset,
        status=status,
        job_id=job_id,
        execution_mode=execution_mode,
    )
    roles = set(current_user.roles or [])
    if not (roles & {"ROLE_ADMIN", "ROLE_DATA_ENGINEER", "ROLE_AUDITOR"}):
        result = result.model_copy(
            update={"items": [_redact_run_for_viewer(item, current_user) for item in result.items]}
        )
    return result


@execution_router.post(
    "/runs",
    response_model=PipelineRunItem,
    tags=["Ops Execution Control Plane"],
    summary="Kích hoạt chạy Pipeline Job thật (LOCAL_CLI hoặc AIRFLOW_DAG)",
)
def create_execution_run(
    request: TriggerRunRequest,
    current_user: UserInfo = Depends(require_roles(OPS_OPERATOR_ROLES)),
):
    role_str = ",".join(current_user.roles or [])
    if request.execution_mode == "LOCAL_CLI":
        return enqueue_local_run(
            job_id=request.job_id,
            triggered_by=current_user.username,
            triggered_role=role_str,
            parameters=request.parameters,
        )

    spec = LOCAL_JOB_REGISTRY.get(request.job_id)
    raw_dag_id = spec.airflow_dag_id if spec and spec.airflow_dag_id else request.job_id
    dag_id = _assert_allowed_dag_id(raw_dag_id)
    return trigger_airflow_dag(
        dag_id=dag_id,
        conf=request.parameters,
        triggered_by=current_user.username,
        triggered_role=role_str,
        job_id=request.job_id,
    )


@execution_router.get(
    "/runs/{run_id}",
    response_model=PipelineRunItem,
    tags=["Ops Execution Control Plane"],
    summary="Chi tiết một Pipeline Run",
)
def read_execution_run_detail(
    run_id: str,
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    return _redact_run_for_viewer(get_pipeline_run(run_id), current_user)


@execution_router.get(
    "/runs/{run_id}/logs",
    response_model=PipelineRunLogResponse,
    tags=["Ops Execution Control Plane"],
    summary="Đọc phần cuối log thực thi thật của một Local CLI Run",
)
def read_execution_run_logs(
    run_id: str,
    tail_lines: int = Query(200, ge=10, le=2000),
    current_user: UserInfo = Depends(require_roles(OPS_LOG_READ_ROLES)),
):
    return read_run_log_tail(run_id=run_id, tail_lines=tail_lines)


@execution_router.post(
    "/runs/{run_id}/cancel",
    response_model=PipelineRunItem,
    tags=["Ops Execution Control Plane"],
    summary="Hủy tác vụ Local CLI đang chờ hoặc đang chạy (Admin/DE)",
)
def cancel_execution_run(
    run_id: str,
    current_user: UserInfo = Depends(require_roles(OPS_OPERATOR_ROLES)),
):
    return cancel_pipeline_run(run_id)


@execution_router.get(
    "/airflow/dags",
    response_model=AirflowDagListResponse,
    tags=["Ops Airflow Control Plane"],
    summary="Danh sách Airflow DAGs từ :8080/api/v1 (tự báo Offline nếu Docker tắt)",
)
def read_airflow_dags(
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    return list_airflow_dags()


@execution_router.post(
    "/airflow/dags/{dag_id}/trigger",
    response_model=PipelineRunItem,
    tags=["Ops Airflow Control Plane"],
    summary="Kích hoạt chạy một Airflow DAG trong Docker (:8080)",
)
def trigger_airflow_dag_run(
    dag_id: str,
    request: Optional[AirflowTriggerRequest] = None,
    current_user: UserInfo = Depends(require_roles(OPS_OPERATOR_ROLES)),
):
    safe_dag_id = _assert_allowed_dag_id(dag_id)
    role_str = ",".join(current_user.roles or [])
    conf = request.conf if request else {}
    return trigger_airflow_dag(
        dag_id=safe_dag_id,
        conf=conf,
        triggered_by=current_user.username,
        triggered_role=role_str,
    )


@execution_router.get(
    "/airflow/dags/{dag_id}/runs",
    response_model=List[AirflowDagRunItem],
    tags=["Ops Airflow Control Plane"],
    summary="Danh sách các lần chạy gần đây của một Airflow DAG",
)
def read_airflow_dag_runs(
    dag_id: str,
    limit: int = Query(15, ge=1, le=50),
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    safe_dag_id = _assert_allowed_dag_id(dag_id)
    return list_airflow_dag_runs(dag_id=safe_dag_id, limit=limit)


@execution_router.get(
    "/airflow/dags/{dag_id}/runs/{dag_run_id}/tasks",
    response_model=List[AirflowTaskInstanceItem],
    tags=["Ops Airflow Control Plane"],
    summary="Danh sách Task Instances trong một Airflow DAG Run",
)
def read_airflow_dag_run_tasks(
    dag_id: str,
    dag_run_id: str,
    current_user: UserInfo = Depends(require_roles(ALL_AUTHENTICATED_ROLES)),
):
    safe_dag_id = _assert_allowed_dag_id(dag_id)
    return get_airflow_task_instances(dag_id=safe_dag_id, dag_run_id=dag_run_id)


@execution_router.get(
    "/airflow/dags/{dag_id}/runs/{dag_run_id}/tasks/{task_id}/logs",
    response_model=AirflowTaskLogResponse,
    tags=["Ops Airflow Control Plane"],
    summary="Đọc log thực tế của một Task Instance từ Airflow REST API",
)
def read_airflow_task_logs(
    dag_id: str,
    dag_run_id: str,
    task_id: str,
    try_number: int = Query(1, ge=1, le=20),
    current_user: UserInfo = Depends(require_roles(OPS_LOG_READ_ROLES)),
):
    safe_dag_id = _assert_allowed_dag_id(dag_id)
    return get_airflow_task_log(
        dag_id=safe_dag_id,
        dag_run_id=dag_run_id,
        task_id=task_id,
        try_number=try_number,
    )
