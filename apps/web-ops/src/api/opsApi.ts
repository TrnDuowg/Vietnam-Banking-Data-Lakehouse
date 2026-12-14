import { apiClient } from './client'
import type {
  AirflowDagListResponse,
  AirflowDagRunItem,
  AirflowTaskInstanceItem,
  AirflowTaskLogResponse,
  AuditLogListResponse,
  AuditStatsResponse,
  CatalogDictionaryResponse,
  CatalogLineageResponse,
  CatalogOverviewResponse,
  DocumentListResponse,
  ExecutionControlStatusResponse,
  LoginRequest,
  MdmTableDataResponse,
  MdmTableListResponse,
  PipelineRunItem,
  PipelineRunListResponse,
  PipelineRunLogResponse,
  PipelineTelemetryResponse,
  QuarantineListResponse,
  RetryJobResponse,
  SecurityWatchResponse,
  SlaFreshnessResponse,
  TokenResponse,
  TriggerRunRequest,
  UserCreateRequest,
  UserInfo,
  UserRole,
  VerifySha256Response,
} from './types'

export const opsApi = {
  // 1. Auth & Users
  login: async (req: LoginRequest): Promise<TokenResponse> => {
    const res = await apiClient.post<TokenResponse>('/ops/auth/login', req)
    return res.data
  },

  getMe: async (): Promise<UserInfo> => {
    const res = await apiClient.get<UserInfo>('/ops/auth/me')
    return res.data
  },

  listUsers: async (): Promise<UserInfo[]> => {
    const res = await apiClient.get<UserInfo[]>('/ops/users')
    return res.data
  },

  createUser: async (req: UserCreateRequest): Promise<UserInfo> => {
    const res = await apiClient.post<UserInfo>('/ops/users', req)
    return res.data
  },

  updateUserStatus: async (userId: string, isActive: boolean): Promise<{ message: string; is_active: boolean }> => {
    const res = await apiClient.put(`/ops/users/${userId}/status`, { is_active: isActive })
    return res.data
  },

  updateUserRoles: async (userId: string, roleIds: UserRole[]): Promise<{ message: string; roles: UserRole[] }> => {
    const res = await apiClient.put(`/ops/users/${userId}/roles`, { role_ids: roleIds })
    return res.data
  },

  // 2. Master Data Management (MDM)
  getMdmTables: async (): Promise<MdmTableListResponse> => {
    const res = await apiClient.get<MdmTableListResponse>('/ops/mdm/tables')
    return res.data
  },

  getMdmTableData: async (
    tableName: string,
    params?: { limit?: number; offset?: number; search?: string }
  ): Promise<MdmTableDataResponse> => {
    const res = await apiClient.get<MdmTableDataResponse>(`/ops/mdm/${tableName}`, { params })
    return res.data
  },

  // 3. Living Data Catalog & Lineage
  getCatalogOverview: async (): Promise<CatalogOverviewResponse> => {
    const res = await apiClient.get<CatalogOverviewResponse>('/ops/catalog/overview')
    return res.data
  },

  getCatalogDictionary: async (tableName: string): Promise<CatalogDictionaryResponse> => {
    const res = await apiClient.get<CatalogDictionaryResponse>(`/ops/catalog/dictionary/${tableName}`)
    return res.data
  },

  getCatalogLineage: async (): Promise<CatalogLineageResponse> => {
    const res = await apiClient.get<CatalogLineageResponse>('/ops/catalog/lineage')
    return res.data
  },

  // 4. Document Vault & SHA-256
  getDocuments: async (params?: {
    symbol?: string
    year?: number
    report_type?: string
    limit?: number
    offset?: number
  }): Promise<DocumentListResponse> => {
    const res = await apiClient.get<DocumentListResponse>('/ops/documents', { params })
    return res.data
  },

  verifySha256: async (sampleSize = 5): Promise<VerifySha256Response> => {
    const res = await apiClient.post<VerifySha256Response>('/ops/documents/verify-sha256', { sample_size: sampleSize })
    return res.data
  },

  // 5. Pipeline Telemetry & Quarantine DLQ
  getPipelineTelemetry: async (): Promise<PipelineTelemetryResponse> => {
    const res = await apiClient.get<PipelineTelemetryResponse>('/ops/pipeline/telemetry')
    return res.data
  },

  getQuarantineRecords: async (params?: {
    type?: string
    error_code?: string
    limit?: number
    offset?: number
  }): Promise<QuarantineListResponse> => {
    const res = await apiClient.get<QuarantineListResponse>('/ops/quarantine/records', { params })
    return res.data
  },

  retryJob: async (jobId: string, parameters?: Record<string, any>): Promise<RetryJobResponse> => {
    const res = await apiClient.post<RetryJobResponse>('/ops/pipeline/retry-job', {
      job_id: jobId,
      parameters,
    })
    return res.data
  },

  testAlert: async (data: {
    job_name: string
    severity: string
    error_code: string
    quarantined_count: number
    message: string
  }): Promise<{
    status: string
    latency_ms: number
    recipient_chat_id?: string | null
    delivered_message: string
    is_simulated: boolean
  }> => {
    const res = await apiClient.post('/ops/telemetry/test-alert', data)
    return res.data
  },

  // 6. Access Audit Trail
  getAuditLogs: async (params?: {
    limit?: number
    offset?: number
    status_code?: number
    search?: string
  }): Promise<AuditLogListResponse> => {
    const res = await apiClient.get<AuditLogListResponse>('/ops/audit-logs', { params })
    return res.data
  },

  getAuditStats: async (): Promise<AuditStatsResponse> => {
    const res = await apiClient.get<AuditStatsResponse>('/ops/audit-logs/stats')
    return res.data
  },

  // 7. Production DE SLA Freshness & Security Watchdog
  getSlaFreshness: async (forceRefresh = false): Promise<SlaFreshnessResponse> => {
    const res = await apiClient.get<SlaFreshnessResponse>('/ops/monitoring/sla-freshness', {
      params: forceRefresh ? { force_refresh: true } : undefined,
    })
    return res.data
  },

  getSecurityWatch: async (windowHours = 24): Promise<SecurityWatchResponse> => {
    const res = await apiClient.get<SecurityWatchResponse>('/ops/monitoring/security-watch', {
      params: { window_hours: windowHours },
    })
    return res.data
  },

  // 8. Hybrid Execution Control Plane (Local CLI + Airflow :8080)
  getExecutionStatus: async (): Promise<ExecutionControlStatusResponse> => {
    const res = await apiClient.get<ExecutionControlStatusResponse>('/ops/execution/status')
    return res.data
  },

  listPipelineRuns: async (params?: {
    limit?: number
    offset?: number
    status?: string
    job_id?: string
    execution_mode?: string
  }): Promise<PipelineRunListResponse> => {
    const res = await apiClient.get<PipelineRunListResponse>('/ops/execution/runs', { params })
    return res.data
  },

  triggerPipelineRun: async (req: TriggerRunRequest): Promise<PipelineRunItem> => {
    const res = await apiClient.post<PipelineRunItem>('/ops/execution/runs', req)
    return res.data
  },

  getPipelineRun: async (runId: string): Promise<PipelineRunItem> => {
    const res = await apiClient.get<PipelineRunItem>(`/ops/execution/runs/${encodeURIComponent(runId)}`)
    return res.data
  },

  getPipelineRunLogs: async (runId: string, tailLines = 250): Promise<PipelineRunLogResponse> => {
    const res = await apiClient.get<PipelineRunLogResponse>(
      `/ops/execution/runs/${encodeURIComponent(runId)}/logs`,
      { params: { tail_lines: tailLines } }
    )
    return res.data
  },

  cancelPipelineRun: async (runId: string): Promise<PipelineRunItem> => {
    const res = await apiClient.post<PipelineRunItem>(`/ops/execution/runs/${encodeURIComponent(runId)}/cancel`)
    return res.data
  },

  listAirflowDags: async (): Promise<AirflowDagListResponse> => {
    const res = await apiClient.get<AirflowDagListResponse>('/ops/execution/airflow/dags')
    return res.data
  },

  triggerAirflowDag: async (dagId: string, conf?: Record<string, any>): Promise<PipelineRunItem> => {
    const res = await apiClient.post<PipelineRunItem>(
      `/ops/execution/airflow/dags/${encodeURIComponent(dagId)}/trigger`,
      { conf: conf ?? {} }
    )
    return res.data
  },

  listAirflowDagRuns: async (dagId: string, limit = 15): Promise<AirflowDagRunItem[]> => {
    const res = await apiClient.get<AirflowDagRunItem[]>(
      `/ops/execution/airflow/dags/${encodeURIComponent(dagId)}/runs`,
      { params: { limit } }
    )
    return res.data
  },

  getAirflowTaskInstances: async (dagId: string, dagRunId: string): Promise<AirflowTaskInstanceItem[]> => {
    const res = await apiClient.get<AirflowTaskInstanceItem[]>(
      `/ops/execution/airflow/dags/${encodeURIComponent(dagId)}/runs/${encodeURIComponent(dagRunId)}/tasks`
    )
    return res.data
  },

  getAirflowTaskLog: async (
    dagId: string,
    dagRunId: string,
    taskId: string,
    tryNumber = 1
  ): Promise<AirflowTaskLogResponse> => {
    const res = await apiClient.get<AirflowTaskLogResponse>(
      `/ops/execution/airflow/dags/${encodeURIComponent(dagId)}/runs/${encodeURIComponent(dagRunId)}/tasks/${encodeURIComponent(taskId)}/logs`,
      { params: { try_number: tryNumber } }
    )
    return res.data
  },
}
