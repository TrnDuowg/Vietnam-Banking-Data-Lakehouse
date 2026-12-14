// ==============================================================================
// AUTH & USER SCHEMAS
// ==============================================================================

export type UserRole = 'ROLE_ADMIN' | 'ROLE_DATA_ENGINEER' | 'ROLE_AUDITOR' | 'ROLE_VIEWER'

export interface UserInfo {
  user_id: string
  username: string
  full_name: string
  email: string | null
  roles: UserRole[]
  is_active: boolean
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in_minutes: number
  user: UserInfo
}

export interface LoginRequest {
  username: string
  password: string
}

export interface UserCreateRequest {
  username: string
  password: string
  full_name: string
  email?: string
  role_ids: UserRole[]
}

// ==============================================================================
// MDM SCHEMAS
// ==============================================================================

export interface MdmTableSummary {
  table_name: string
  schema_name: string
  row_count: number
  description: string
}

export interface MdmTableListResponse {
  total: number
  tables: MdmTableSummary[]
}

export interface MdmTableDataResponse {
  table_name: string
  total: number
  limit: number
  offset: number
  columns: string[]
  rows: Record<string, any>[]
}

// ==============================================================================
// LIVING DATA CATALOG & LINEAGE
// ==============================================================================

export interface CatalogTableItem {
  table_name: string
  schema_name: string
  table_type: string
  row_count: number
  description?: string | null
}

export interface CatalogSchemaGroup {
  schema_name: string
  description: string
  table_count: number
  tables: CatalogTableItem[]
}

export interface CatalogOverviewResponse {
  total_tables: number
  total_schemas: number
  schemas: CatalogSchemaGroup[]
}

export interface CatalogDictionaryColumn {
  column_name: string
  data_type: string
  is_nullable: boolean
  description?: string | null
}

export interface CatalogDictionaryResponse {
  table_name: string
  schema_name: string
  row_count: number
  columns: CatalogDictionaryColumn[]
}

export interface LineageNode {
  id: string
  label: string
  layer: string
  type: string
}

export interface LineageEdge {
  source: string
  target: string
  label?: string | null
}

export interface CatalogLineageResponse {
  nodes: LineageNode[]
  edges: LineageEdge[]
}

// ==============================================================================
// DOCUMENT VAULT & SHA-256 SCHEMAS
// ==============================================================================

export interface DocumentItem {
  file_id: string
  symbol: string
  fiscal_year: number
  report_period?: string | null
  report_type?: string | null
  file_name: string
  file_size_bytes: number
  sha256_checksum: string
  source_portal?: string | null
  ingested_at?: string | null
}

export interface DocumentListResponse {
  total: number
  limit: number
  offset: number
  items: DocumentItem[]
}

export interface VerifySha256ResultItem {
  file_id: string
  file_name: string
  symbol: string
  file_path: string
  stored_sha256: string
  computed_sha256: string
  is_match: boolean
}

export interface VerifySha256Response {
  total_checked: number
  all_passed: boolean
  results: VerifySha256ResultItem[]
}

// ==============================================================================
// PIPELINE TELEMETRY & QUARANTINE DLQ
// ==============================================================================

export interface PipelineJobItem {
  job_id: string
  name: string
  layer: string
  status: 'SUCCESS' | 'RUNNING' | 'QUEUED' | 'FAILED' | 'IDLE' | string
  last_run: string
  records_processed: number
  success_rate_pct: number
  throughput_records_sec?: number
  throughput_mb_sec?: number
  default_airflow_dag_id?: string | null
  last_run_id?: string | null
  last_exit_code?: number | null
  requires_duckdb_write?: boolean
}

export type PipelineNodeType =
  | 'INGRESS_SOURCE'
  | 'BRONZE_TABLE'
  | 'DQ_GATE'
  | 'SILVER_TABLE'
  | 'GOLD_FEATURE'
  | 'QUARANTINE_DLQ'

export interface PipelineNodeColumnSummary {
  name: string
  type: string
  isNullable: boolean
  description?: string
}

export interface PipelineTopologyNodeMetadata {
  nodeId: string
  name: string
  layer: 'SOURCE' | 'BRONZE' | 'GATEWAY' | 'SILVER' | 'GOLD' | 'QUARANTINE'
  type: PipelineNodeType
  targetSchema?: string
  targetTable?: string
  recordCount: number
  fileSizeBytes?: number
  throughputRecordsSec?: number
  status: 'HEALTHY' | 'WARNING' | 'FAILED' | 'IDLE'
  passRatePct?: number
  quarantinedCount?: number
  description: string
  keyColumns?: PipelineNodeColumnSummary[]
  deepLinks: {
    catalogViewHref?: string
    quarantineViewHref?: string
  }
}

export interface DataPipelineNodeDrawerProps {
  isOpen: boolean
  onClose: () => void
  selectedNode: PipelineTopologyNodeMetadata | null
}

export interface DataQualityGateItem {
  gate_id: string
  name: string
  description: string
  passed_count: number
  quarantined_count: number
  pass_rate_pct: number
}

export interface PipelineTelemetryResponse {
  status: string
  jobs: PipelineJobItem[]
  dq_gates: DataQualityGateItem[]
  writer_busy?: boolean
  active_run_id?: string | null
  quarantine_counts?: Record<string, number>
}

export interface QuarantineListResponse {
  quarantine_type: string
  total: number
  limit: number
  offset: number
  items: Record<string, any>[]
}

export interface RetryJobResponse {
  job_id: string
  status: string
  message: string
  triggered_at: string
  run_id?: string | null
  execution_mode?: string
}

// ==============================================================================
// HYBRID EXECUTION CONTROL PLANE SCHEMAS (LOCAL CLI + AIRFLOW :8080)
// ==============================================================================

export interface AirflowStatusResponse {
  online: boolean
  status: 'ONLINE' | 'OFFLINE' | 'AUTH_REQUIRED' | 'DEGRADED'
  base_url: string
  metadatabase_status?: string | null
  scheduler_status?: string | null
  detail?: string | null
}

export interface LocalJobDefinition {
  job_id: string
  name: string
  script_rel_path: string
  layer: string
  requires_duckdb_write: boolean
  airflow_dag_id?: string | null
  last_status?: string | null
  last_run_id?: string | null
  last_run_at?: string | null
  last_exit_code?: number | null
}

export interface TriggerRunRequest {
  job_id: string
  execution_mode: 'LOCAL_CLI' | 'AIRFLOW_DAG'
  parameters?: Record<string, any>
}

export interface PipelineRunItem {
  run_id: string
  job_id: string
  execution_mode: 'LOCAL_CLI' | 'AIRFLOW_DAG' | string
  target_ref: string
  external_run_id?: string | null
  status: 'QUEUED' | 'RUNNING' | 'SUCCESS' | 'FAILED' | 'CANCELLED' | string
  triggered_by: string
  triggered_role?: string | null
  parameters_json?: string | null
  queued_at: string
  started_at?: string | null
  finished_at?: string | null
  duration_sec?: number | null
  exit_code?: number | null
  log_path?: string | null
  error_summary?: string | null
}

export interface PipelineRunListResponse {
  total: number
  limit: number
  offset: number
  items: PipelineRunItem[]
}

export interface PipelineRunLogResponse {
  run_id: string
  status: string
  log_path?: string | null
  line_count: number
  content: string
}

export interface AirflowDagItem {
  dag_id: string
  is_paused: boolean
  is_active: boolean
  description?: string | null
  schedule_interval?: string | null
  tags: string[]
}

export interface AirflowDagListResponse {
  airflow_status: AirflowStatusResponse
  dags: AirflowDagItem[]
}

export interface AirflowDagRunItem {
  dag_id: string
  dag_run_id: string
  state: string
  execution_date?: string | null
  start_date?: string | null
  end_date?: string | null
}

export interface AirflowTaskInstanceItem {
  task_id: string
  dag_id: string
  dag_run_id: string
  state?: string | null
  try_number: number
  duration?: number | null
  start_date?: string | null
  end_date?: string | null
}

export interface AirflowTaskLogResponse {
  dag_id: string
  dag_run_id: string
  task_id: string
  try_number: number
  content: string
}

export interface ExecutionControlStatusResponse {
  airflow_status: AirflowStatusResponse
  local_worker_running: boolean
  writer_busy: boolean
  active_run_id?: string | null
  queue_depth: number
  jobs: LocalJobDefinition[]
}

// ==============================================================================
// AUDIT LOGS SCHEMAS
// ==============================================================================

export interface AuditLogItem {
  log_id: number
  user_id: string | null
  username: string | null
  role_code: string | null
  endpoint: string
  http_method: string
  status_code: number
  client_ip: string | null
  execution_time_ms: number
  request_payload_snippet: string | null
  error_message: string | null
  created_at: string
}

export interface AuditLogListResponse {
  total: number
  limit: number
  offset: number
  items: AuditLogItem[]
}

export interface AuditStatsResponse {
  total_requests_recorded: number
  error_4xx_5xx_count: number
  average_latency_ms: number
  current_queue_size: number
  dropped_logs_count: number
  flusher_backoff_seconds: number
}

// ==============================================================================
// PRODUCTION DE MONITORING & SECURITY WATCHDOG SCHEMAS
// ==============================================================================

export interface TableSlaItem {
  table_name: string
  layer: string
  cadence: string
  latest_date: string | null
  expected_date: string | null
  lag_days: number | null
  row_count: number
  covered_banks: number | null
  expected_banks: number | null
  status: 'PASS' | 'WARN' | 'BREACH' | 'DEGRADED'
  note: string | null
}

export interface StorageHealthSummary {
  storage_root: string
  free_disk_gb: number
  total_disk_gb: number
  gold_parquet_files: number
  gold_parquet_mb: number
  spillover_lines: number
  spillover_file_exists: boolean
}

export interface SlaFreshnessResponse {
  overall_status: 'PASS' | 'WARN' | 'BREACH' | 'DEGRADED'
  checked_at: string
  expected_eod_date: string
  cache_ttl_seconds: number
  error_detail: string | null
  tables: TableSlaItem[]
  storage: StorageHealthSummary
}

export interface OffendingIpItem {
  client_ip: string
  error_count: number
  count_401: number
  count_403: number
  count_429: number
  count_5xx: number
  last_seen: string | null
}

export interface AuditQueueHealth {
  current_queue_size: number
  dropped_logs_count: number
  flusher_backoff_seconds: number
  spillover_lines: number
}

export interface SecurityWatchResponse {
  alert_level: 'NORMAL' | 'ELEVATED' | 'CRITICAL'
  checked_at: string
  window_hours: number
  total_requests_24h: number
  failed_logins_401_24h: number
  rbac_denied_403_24h: number
  rate_limit_429_24h: number
  server_errors_5xx_24h: number
  avg_latency_ms_24h: number
  p95_latency_ms_24h: number
  top_offending_ips: OffendingIpItem[]
  audit_queue: AuditQueueHealth
}
