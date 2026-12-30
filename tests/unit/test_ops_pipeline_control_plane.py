"""Anti-Gaming TDD Suite for System 2 Hybrid Execution Control Plane & Pipeline Parity."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from src.serving.api import app
from src.serving.duckdb_client import DuckDBServingClient
from src.serving.ops_control.auth.jwt_handler import create_access_token

client = TestClient(app)


def _auth_header(role: str) -> dict[str, str]:
    uname_map = {
        "ROLE_ADMIN": "admin",
        "ROLE_DATA_ENGINEER": "dataeng",
        "ROLE_AUDITOR": "auditor",
        "ROLE_VIEWER": "viewer",
    }
    uname = uname_map[role]
    token = create_access_token({"sub": uname, "username": uname, "roles": [role]})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    app.state.limiter._storage.reset()
    yield
    app.state.limiter._storage.reset()


@pytest.fixture(autouse=True)
def _isolate_pipeline_runs_sqlite(monkeypatch, tmp_path):
    """Isolate ops_pipeline_runs SQLite writes/reads to tmp_path without altering auth/audit DB."""
    from src.serving.ops_control.db.connection import (
        get_sqlite_connection as orig_get_conn,
        get_sqlite_readonly_connection as orig_get_ro_conn,
    )
    from src.serving.ops_control.services import pipeline_executor_service as exec_svc

    isolated_db = tmp_path / "ops_runs_test.sqlite"
    monkeypatch.setattr(exec_svc, "OPS_PIPELINE_LOGS_DIR", tmp_path / "ops_pipeline_logs")
    monkeypatch.setattr(
        exec_svc,
        "get_sqlite_connection",
        lambda db_path=None: orig_get_conn(db_path or isolated_db),
    )
    monkeypatch.setattr(
        exec_svc,
        "get_sqlite_readonly_connection",
        lambda db_path=None: orig_get_ro_conn(db_path or isolated_db),
    )
    monkeypatch.setattr(exec_svc, "_TABLE_INITIALIZED", False)
    exec_svc.ensure_ops_pipeline_runs_table()
    yield
    # Drain any queued test run IDs so stray items never linger across tests
    while not exec_svc._RUN_QUEUE.empty():
        try:
            exec_svc._RUN_QUEUE.get_nowait()
            exec_svc._RUN_QUEUE.task_done()
        except Exception:
            break


def test_execution_status_and_11_jobs_registry():
    """Verify /api/ops/execution/status returns all 11 canonical SPEC_01-22 jobs & Airflow status."""
    unauth = client.get("/api/ops/execution/status")
    assert unauth.status_code in (401, 403)

    res = client.get("/api/ops/execution/status", headers=_auth_header("ROLE_VIEWER"))
    assert res.status_code == 200
    body = res.json()

    assert "airflow_status" in body
    assert "online" in body["airflow_status"]
    assert body["airflow_status"]["status"] in ("ONLINE", "OFFLINE", "AUTH_REQUIRED", "DEGRADED")
    assert isinstance(body["writer_busy"], bool)
    assert isinstance(body["jobs"], list)
    assert len(body["jobs"]) == 12

    job_ids = {j["job_id"] for j in body["jobs"]}
    expected_ids = {
        "job_market_bars_daily",
        "job_silver_curate",
        "job_gold_build_sync",
        "job_news_crawler",
        "job_macro_ingestion",
        "job_macro_curate",
        "job_pdf_processor",
        "job_financial_extractor",
        "job_ta_verification_lab",
        "job_ts_forecast_walkforward",
        "job_news_ml_calibration",
        "job_forensic_audit",
    }
    assert job_ids == expected_ids


def test_trigger_local_run_rbac_and_allowlist():
    """Verify Viewer/Auditor denied (403), invalid job rejected (400), and Admin/DE queues SQLite run."""
    for denied in ("ROLE_VIEWER", "ROLE_AUDITOR"):
        resp = client.post(
            "/api/ops/execution/runs",
            headers=_auth_header(denied),
            json={"job_id": "job_forensic_audit", "execution_mode": "LOCAL_CLI"},
        )
        assert resp.status_code == 403

    bad = client.post(
        "/api/ops/execution/runs",
        headers=_auth_header("ROLE_ADMIN"),
        json={"job_id": "rm_rf_evil;whoami", "execution_mode": "LOCAL_CLI"},
    )
    assert bad.status_code == 400

    bad_params = client.post(
        "/api/ops/execution/runs",
        headers=_auth_header("ROLE_ADMIN"),
        json={"job_id": "job_forensic_audit", "execution_mode": "LOCAL_CLI", "parameters": {"evil": "--help"}},
    )
    assert bad_params.status_code == 400

    ok = client.post(
        "/api/ops/execution/runs",
        headers=_auth_header("ROLE_DATA_ENGINEER"),
        json={"job_id": "job_forensic_audit", "execution_mode": "LOCAL_CLI", "parameters": {}},
    )
    assert ok.status_code == 200
    run_item = ok.json()
    assert run_item["job_id"] == "job_forensic_audit"
    assert run_item["execution_mode"] == "LOCAL_CLI"
    assert run_item["status"] == "QUEUED"
    run_id = run_item["run_id"]

    # Viewer receives redacted log_path/parameters_json and 403 on raw logs
    viewer_detail = client.get(f"/api/ops/execution/runs/{run_id}", headers=_auth_header("ROLE_VIEWER"))
    assert viewer_detail.status_code == 200
    assert viewer_detail.json()["log_path"] is None
    assert viewer_detail.json()["parameters_json"] is None

    # Verify persisted in /api/ops/execution/runs
    hist = client.get("/api/ops/execution/runs?limit=20", headers=_auth_header("ROLE_AUDITOR"))
    assert hist.status_code == 200
    assert any(r["run_id"] == run_id for r in hist.json()["items"])

    # Clean cancel of queued test run so it never lingers
    cancel = client.post(f"/api/ops/execution/runs/{run_id}/cancel", headers=_auth_header("ROLE_ADMIN"))
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELLED"


def test_execute_single_run_real_subprocess_and_log_tail(monkeypatch, tmp_path):
    """Execute a deterministic python subprocess via execute_single_run and inspect real log tail."""
    from src.serving.ops_control.services import pipeline_executor_service as exec_svc

    fake_script = tmp_path / "echo_ok.py"
    fake_script.write_text("print('DA2_EXEC_OK_MARKER'); print('LINE_TWO')", encoding="utf-8")

    monkeypatch.setattr(exec_svc, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(exec_svc, "OPS_PIPELINE_LOGS_DIR", tmp_path / "logs")
    monkeypatch.setitem(
        exec_svc.LOCAL_JOB_REGISTRY,
        "job_forensic_audit",
        exec_svc.LocalJobSpec(
            job_id="job_forensic_audit",
            name="Test Echo Audit",
            script_rel_path="echo_ok.py",
            layer="GOVERNANCE_AUDIT",
            requires_duckdb_write=False,
            airflow_dag_id="dag_04_quant_analytics_and_p2",
        ),
    )

    run_item = exec_svc.enqueue_local_run(
        job_id="job_forensic_audit",
        triggered_by="admin",
        triggered_role="ROLE_ADMIN",
        parameters=None,
        enqueue_worker=False,
    )
    finished = exec_svc.execute_single_run(run_item.run_id)
    assert finished.status == "SUCCESS"
    assert finished.exit_code == 0
    assert Path(finished.log_path).exists()

    # ROLE_VIEWER is denied raw stdout/stderr logs; ROLE_AUDITOR reads log tail cleanly
    log_denied = client.get(
        f"/api/ops/execution/runs/{run_item.run_id}/logs?tail_lines=50",
        headers=_auth_header("ROLE_VIEWER"),
    )
    assert log_denied.status_code == 403

    log_resp = client.get(
        f"/api/ops/execution/runs/{run_item.run_id}/logs?tail_lines=50",
        headers=_auth_header("ROLE_AUDITOR"),
    )
    assert log_resp.status_code == 200
    log_body = log_resp.json()
    assert "DA2_EXEC_OK_MARKER" in log_body["content"]
    assert "LINE_TWO" in log_body["content"]

    # Path traversal attempt on run_id must be rejected cleanly
    trav = client.get(
        "/api/ops/execution/runs/..%2F..%2Fsecrets/logs",
        headers=_auth_header("ROLE_ADMIN"),
    )
    assert trav.status_code in (400, 404)


def test_duckdb_release_all_connections_reopens_cleanly(tmp_path):
    """DuckDBServingClient.release_all_connections and begin/end_writer_pause protect concurrent access."""
    import duckdb

    db_file = tmp_path / f"release_{uuid.uuid4().hex[:8]}.duckdb"
    con_init = duckdb.connect(str(db_file))
    con_init.execute("CREATE TABLE t_ping (v INTEGER); INSERT INTO t_ping VALUES (42);")
    con_init.close()

    serving = DuckDBServingClient(duckdb_path=str(db_file))
    val1 = serving.conn.execute("SELECT v FROM t_ping").fetchone()[0]
    assert val1 == 42

    closed = serving.begin_writer_pause(wait_timeout=1.0)
    assert closed >= 1

    # Readers must be blocked while Single-Writer pause is active
    with pytest.raises(duckdb.IOException):
        serving.query("SELECT v FROM t_ping")

    # Another writer opens with read_only=False cleanly without Windows file lock
    writer = duckdb.connect(str(db_file), read_only=False)
    writer.execute("INSERT INTO t_ping VALUES (99);")
    writer.close()

    serving.end_writer_pause()

    # Subsequent read auto-reopens cleanly
    df = serving.query("SELECT v FROM t_ping ORDER BY v")
    assert df["v"].tolist() == [42, 99]
    serving.release_all_connections()


def test_airflow_bridge_offline_graceful_and_regex_guard(monkeypatch):
    """Verify Airflow offline gracefully reports status=OFFLINE, dot-segment & RBAC guards work, and mocked API works."""
    from src.serving.ops_control.services import airflow_bridge_service as af_svc
    import requests

    monkeypatch.setattr(af_svc, "AIRFLOW_API_BASE_URL", "http://127.0.0.1:59999/api/v1")
    monkeypatch.setattr(af_svc, "AIRFLOW_HTTP_TIMEOUT_SECONDS", 0.3)

    dags_offline = client.get("/api/ops/execution/airflow/dags", headers=_auth_header("ROLE_VIEWER"))
    assert dags_offline.status_code == 200
    assert dags_offline.json()["airflow_status"]["online"] is False
    assert dags_offline.json()["dags"] == []

    # Trigger when offline must return 503 cleanly
    trig_offline = client.post(
        "/api/ops/execution/airflow/dags/dag_01_market_daily_eod/trigger",
        headers=_auth_header("ROLE_ADMIN"),
        json={"conf": {}},
    )
    assert trig_offline.status_code == 503

    # Regex, dot-segment & DAG allowlist guards
    for bad_path in ("evil$id", "%2E%2E", "unapproved_random_dag"):
        bad_dag = client.post(
            f"/api/ops/execution/airflow/dags/{bad_path}/trigger",
            headers=_auth_header("ROLE_ADMIN"),
            json={"conf": {}},
        )
        assert bad_dag.status_code in (400, 404, 422)

    dot_literal = client.post(
        "/api/ops/execution/airflow/dags/../trigger",
        headers=_auth_header("ROLE_ADMIN"),
        json={"conf": {}},
    )
    assert dot_literal.status_code in (400, 404, 405, 422)

    dot_task = client.get(
        "/api/ops/execution/airflow/dags/dag_01_market_daily_eod/runs/%2E%2E/tasks/sync_task/logs",
        headers=_auth_header("ROLE_AUDITOR"),
    )
    assert dot_task.status_code in (400, 404)

    # Mock healthy Airflow REST API
    def _mock_request(method, url, **_kwargs):
        resp = Mock()
        resp.status_code = 200
        if url.endswith("/health"):
            resp.json.return_value = {
                "metadatabase": {"status": "healthy"},
                "scheduler": {"status": "healthy"},
            }
        elif url.endswith("/dags"):
            resp.json.return_value = {
                "dags": [
                    {
                        "dag_id": "dag_04_quant_analytics_and_p2",
                        "is_paused": False,
                        "is_active": True,
                        "description": "SPEC 19-22 pipeline",
                        "timetable_description": "None",
                        "tags": [{"name": "quant"}],
                    }
                ]
            }
        elif url.endswith("/dagRuns") and method == "POST":
            resp.json.return_value = {
                "dag_run_id": "manual__2026-12-01T16:10:00+00:00",
                "state": "queued",
                "execution_date": "2026-12-01T16:10:00+00:00",
            }
        elif "/logs/" in url:
            assert float(_kwargs.get("timeout", 0.0)) >= 10.0
            resp.text = "[2026-12-01] INFO - Airflow task succeeded"
        else:
            resp.json.return_value = {"dag_runs": [], "task_instances": []}
        return resp

    monkeypatch.setattr(requests, "request", _mock_request)

    dags_online = client.get("/api/ops/execution/airflow/dags", headers=_auth_header("ROLE_VIEWER"))
    assert dags_online.status_code == 200
    assert dags_online.json()["airflow_status"]["online"] is True
    assert dags_online.json()["dags"][0]["dag_id"] == "dag_04_quant_analytics_and_p2"

    trig_ok = client.post(
        "/api/ops/execution/airflow/dags/dag_04_quant_analytics_and_p2/trigger",
        headers=_auth_header("ROLE_DATA_ENGINEER"),
        json={"conf": {"source": "unit_test"}},
    )
    assert trig_ok.status_code == 200
    assert trig_ok.json()["execution_mode"] == "AIRFLOW_DAG"
    assert trig_ok.json()["external_run_id"] == "manual__2026-12-01T16:10:00+00:00"

    task_log_denied = client.get(
        "/api/ops/execution/airflow/dags/dag_04_quant_analytics_and_p2/runs/manual__2026-12-01T16:10:00+00:00/tasks/sync_p2_flow_ownership_indices/logs",
        headers=_auth_header("ROLE_VIEWER"),
    )
    assert task_log_denied.status_code == 403

    task_log = client.get(
        "/api/ops/execution/airflow/dags/dag_04_quant_analytics_and_p2/runs/manual__2026-12-01T16:10:00+00:00/tasks/sync_p2_flow_ownership_indices/logs",
        headers=_auth_header("ROLE_AUDITOR"),
    )
    assert task_log.status_code == 200
    assert "Airflow task succeeded" in task_log.json()["content"]


def test_quarantine_macro_and_sla_11_tables_and_lineage_spec19_22():
    """Verify Quarantine macro partition, 11 SLA Gold tables, Telemetry 11 jobs & Lineage SPEC_19-22 nodes."""
    # 1. Quarantine macro
    q_macro = client.get("/api/ops/quarantine/records?type=macro&limit=10", headers=_auth_header("ROLE_AUDITOR"))
    assert q_macro.status_code == 200
    assert q_macro.json()["quarantine_type"] == "macro"
    assert isinstance(q_macro.json()["total"], int)
    assert q_macro.json()["total"] >= 0

    # 2. Telemetry exposes 12 jobs (macro split into ingest + curate) + quarantine_counts dict
    telem = client.get("/api/ops/pipeline/telemetry", headers=_auth_header("ROLE_VIEWER"))
    assert telem.status_code == 200
    tb = telem.json()
    assert len(tb["jobs"]) == 12
    assert set(tb["quarantine_counts"].keys()) >= {"market", "news", "financial", "filings", "macro"}
    assert isinstance(tb["quarantine_counts"]["macro"], int)
    assert tb["quarantine_counts"]["macro"] >= 0

    # 3. SLA Freshness covers 11 Gold tables (including SPEC_21/22 tables)
    sla = client.get("/api/ops/monitoring/sla-freshness?force_refresh=true", headers=_auth_header("ROLE_DATA_ENGINEER"))
    assert sla.status_code == 200
    sla_tables = {t["table_name"] for t in sla.json()["tables"]}
    assert {
        "gold.fact_investor_flow",
        "gold.fact_market_indices",
        "gold.news_ml_scores",
        "gold.fact_financial_statements",
    }.issubset(sla_tables)

    # 4. Lineage includes SPEC_19-22 nodes
    lin = client.get("/api/ops/catalog/lineage", headers=_auth_header("ROLE_VIEWER"))
    assert lin.status_code == 200
    node_ids = {n["id"] for n in lin.json()["nodes"]}
    assert {
        "gold_ta_scorecard",
        "gold_ta_forecast",
        "gold_news_ml",
        "gold_investor_flow",
        "gold_market_indices",
    }.issubset(node_ids)
