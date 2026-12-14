-- ==============================================================================
-- Migration: 002_create_pipeline_runs_table.sql
-- Target: storage/data/_catalog_and_state/operational_db/banking_database.sqlite
-- Purpose: Execution ledger for Hybrid Local CLI & Airflow DAG pipeline runs.
-- ==============================================================================

CREATE TABLE IF NOT EXISTS ops_pipeline_runs (
    run_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    execution_mode TEXT NOT NULL,       -- 'LOCAL_CLI' | 'AIRFLOW_DAG'
    target_ref TEXT NOT NULL,           -- Allowlisted CLI script path or Airflow dag_id
    external_run_id TEXT,               -- Airflow dag_run_id when execution_mode='AIRFLOW_DAG'
    status TEXT NOT NULL,               -- 'QUEUED' | 'RUNNING' | 'SUCCESS' | 'FAILED' | 'CANCELLED'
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

CREATE INDEX IF NOT EXISTS idx_ops_pipeline_runs_queued_at
    ON ops_pipeline_runs(queued_at DESC);

CREATE INDEX IF NOT EXISTS idx_ops_pipeline_runs_job_id
    ON ops_pipeline_runs(job_id, queued_at DESC);
