import React, { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileTerminal,
  Lock,
  Play,
  RefreshCw,
  Server,
  Terminal,
  XCircle,
} from 'lucide-react'
import { opsApi } from '../../api/opsApi'
import { RunLogDrawer } from './RunLogDrawer'
import type { AirflowDagRunItem, AirflowTaskInstanceItem } from '../../api/types'

interface ExecutionControlPanelProps {
  canOperate: boolean
  canViewLogs?: boolean
  initialRunId?: string | null
}

function StatusBadge({ status }: { status?: string | null }) {
  const norm = (status || 'IDLE').toUpperCase()
  const cls =
    norm === 'SUCCESS'
      ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
      : norm === 'RUNNING' || norm === 'QUEUED'
        ? 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/30'
        : norm === 'FAILED'
          ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30'
          : norm === 'CANCELLED'
            ? 'bg-slate-500/15 text-slate-600 dark:text-slate-400 border-slate-500/30'
            : 'bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/25'

  return (
    <span className={`px-2 py-0.5 rounded-md text-[10px] font-mono font-bold border ${cls}`}>
      {norm}
    </span>
  )
}

export const ExecutionControlPanel: React.FC<ExecutionControlPanelProps> = ({
  canOperate,
  canViewLogs = true,
  initialRunId = null,
}) => {
  const queryClient = useQueryClient()
  const [selectedRunId, setSelectedRunId] = useState<string | null>(initialRunId)
  const wasBusyRef = useRef(false)

  useEffect(() => {
    if (initialRunId) {
      setAirflowLogTarget(null)
      setSelectedRunId(initialRunId)
    }
  }, [initialRunId])
  const [selectedDagId, setSelectedDagId] = useState<string | null>(null)
  const [selectedDagRunId, setSelectedDagRunId] = useState<string | null>(null)
  const [airflowLogTarget, setAirflowLogTarget] = useState<{
    dagId: string
    dagRunId: string
    taskId: string
    tryNumber: number
  } | null>(null)
  const [modeFilter, setModeFilter] = useState<string>('')
  const [feedbackError, setFeedbackError] = useState<string | null>(null)

  const {
    data: execStatus,
    isLoading: isLoadingStatus,
    isError: isStatusError,
    error: statusError,
    refetch: refetchStatus,
  } = useQuery({
    queryKey: ['ops', 'execution', 'status'],
    queryFn: opsApi.getExecutionStatus,
    refetchInterval: (q) => (q.state.data?.writer_busy || (q.state.data?.queue_depth ?? 0) > 0 ? 3000 : 12000),
  })

  useEffect(() => {
    const busy = Boolean(execStatus?.writer_busy)
    if (wasBusyRef.current && !busy) {
      queryClient.invalidateQueries({ queryKey: ['ops', 'pipeline', 'telemetry'] })
      queryClient.invalidateQueries({ queryKey: ['ops', 'monitoring', 'sla-freshness'] })
      queryClient.invalidateQueries({ queryKey: ['ops', 'catalog', 'overview'] })
    }
    wasBusyRef.current = busy
  }, [execStatus?.writer_busy, queryClient])

  const {
    data: runsData,
    isLoading: isLoadingRuns,
    isError: isRunsError,
    error: runsError,
    refetch: refetchRuns,
  } = useQuery({
    queryKey: ['ops', 'execution', 'runs', modeFilter],
    queryFn: () =>
      opsApi.listPipelineRuns({
        limit: 25,
        offset: 0,
        execution_mode: modeFilter || undefined,
      }),
    refetchInterval: (q) => {
      const hasActive = q.state.data?.items?.some((r) => r.status === 'RUNNING' || r.status === 'QUEUED')
      return hasActive ? 3000 : 15000
    },
  })

  const {
    data: airflowData,
    isFetching: isFetchingAirflow,
    isError: isAirflowError,
    error: airflowError,
    refetch: refetchAirflow,
  } = useQuery({
    queryKey: ['ops', 'execution', 'airflow-dags'],
    queryFn: opsApi.listAirflowDags,
    refetchInterval: 20000,
  })

  const { data: dagRuns } = useQuery<AirflowDagRunItem[]>({
    queryKey: ['ops', 'execution', 'airflow-runs', selectedDagId],
    queryFn: () => opsApi.listAirflowDagRuns(selectedDagId!, 10),
    enabled: Boolean(selectedDagId && airflowData?.airflow_status?.online),
    refetchInterval: (q) => {
      const active = q.state.data?.some((r) => ['queued', 'running', 'scheduled'].includes(String(r.state || '').toLowerCase()))
      return active ? 4000 : false
    },
  })

  const { data: dagTasks } = useQuery<AirflowTaskInstanceItem[]>({
    queryKey: ['ops', 'execution', 'airflow-tasks', selectedDagId, selectedDagRunId],
    queryFn: () => opsApi.getAirflowTaskInstances(selectedDagId!, selectedDagRunId!),
    enabled: Boolean(selectedDagId && selectedDagRunId && airflowData?.airflow_status?.online),
    refetchInterval: (q) => {
      const active = q.state.data?.some((t) => ['queued', 'running', 'scheduled'].includes(String(t.state || '').toLowerCase()))
      return active ? 4000 : false
    },
  })

  const triggerLocalMutation = useMutation({
    mutationFn: (jobId: string) =>
      opsApi.triggerPipelineRun({ job_id: jobId, execution_mode: 'LOCAL_CLI' }),
    onSuccess: (run) => {
      setFeedbackError(null)
      setAirflowLogTarget(null)
      setSelectedRunId(run.run_id)
      queryClient.invalidateQueries({ queryKey: ['ops', 'execution'] })
      queryClient.invalidateQueries({ queryKey: ['ops', 'pipeline', 'telemetry'] })
    },
    onError: (err: any) => {
      setFeedbackError(err?.response?.data?.detail || 'Không thể xếp hàng tác vụ Local CLI.')
    },
  })

  const triggerAirflowMutation = useMutation({
    mutationFn: (dagId: string) => opsApi.triggerAirflowDag(dagId, { source: 'web-ops' }),
    onSuccess: (run) => {
      setFeedbackError(null)
      setSelectedDagId(run.target_ref)
      if (run.external_run_id) setSelectedDagRunId(run.external_run_id)
      queryClient.invalidateQueries({ queryKey: ['ops', 'execution'] })
    },
    onError: (err: any) => {
      setFeedbackError(err?.response?.data?.detail || 'Không thể kích hoạt Airflow DAG.')
    },
  })

  const cancelMutation = useMutation({
    mutationFn: (runId: string) => opsApi.cancelPipelineRun(runId),
    onSuccess: () => {
      setFeedbackError(null)
      queryClient.invalidateQueries({ queryKey: ['ops', 'execution'] })
      queryClient.invalidateQueries({ queryKey: ['ops', 'pipeline', 'telemetry'] })
    },
    onError: (err: any) => {
      setFeedbackError(err?.response?.data?.detail || 'Không thể hủy tác vụ đang chạy.')
    },
  })

  const afStatus = airflowData?.airflow_status || execStatus?.airflow_status
  const afOnline = Boolean(afStatus?.online)

  return (
    <div className="space-y-4">
      {/* DUAL-MODE CONTROL PLANE STATUS BANNER */}
      <div className="ops-card p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--bg-elevated)] border border-[var(--border-hairline)] text-xs font-mono">
            <Terminal className="w-4 h-4 text-[var(--accent-emerald)]" aria-hidden="true" />
            <span>Local Worker:</span>
            <strong className="text-[var(--text-primary)]">
              {execStatus?.writer_busy
                ? `Đang ghi (${execStatus.active_run_id})`
                : `Sẵn sàng • Hàng đợi: ${execStatus?.queue_depth ?? 0}`}
            </strong>
          </div>

          <div
            className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-mono ${
              afOnline
                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300'
                : 'bg-amber-500/12 border-amber-500/30 text-amber-800 dark:text-amber-300'
            }`}
          >
            <Server className="w-4 h-4" aria-hidden="true" />
            <span>Airflow :8080:</span>
            <strong>{afStatus?.status || 'OFFLINE'}</strong>
            {!afOnline && <span className="hidden sm:inline">(Local CLI vẫn hoạt động bình thường)</span>}
          </div>

          {!canOperate && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-rose-500/10 border border-rose-500/25 text-rose-700 dark:text-rose-300 text-xs font-mono">
              <Lock className="w-3.5 h-3.5" aria-hidden="true" />
              Chỉ xem (Cần Admin / Data Engineer)
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => {
            refetchStatus()
            refetchRuns()
            refetchAirflow()
          }}
          className="ops-btn px-3 py-1.5 bg-[var(--bg-elevated)] hover:bg-[var(--bg-subtle)] border border-[var(--border-subtle)] text-xs font-mono inline-flex items-center gap-1.5 cursor-pointer self-start lg:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isFetchingAirflow ? 'animate-spin' : ''}`} />
          Đồng bộ trạng thái
        </button>
      </div>

      {(feedbackError || isStatusError || isRunsError || isAirflowError) && (
        <div className="p-3 rounded-xl bg-rose-500/12 border border-rose-500/30 text-rose-700 dark:text-rose-300 text-xs font-mono flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>
            {feedbackError ||
              (statusError as any)?.response?.data?.detail ||
              (runsError as any)?.response?.data?.detail ||
              (airflowError as any)?.response?.data?.detail ||
              'Lỗi đồng bộ dữ liệu Execution Control Plane từ API.'}
          </span>
        </div>
      )}

      {/* SECTION A: LOCAL CLI SINGLE-WRITER RUNNER */}
      <div className="ops-card overflow-hidden">
        <div className="p-4 border-b border-[var(--border-hairline)] flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold text-[var(--text-primary)]">
              A. Thực Thi Local CLI Trực Tiếp (Single-Writer Queue — 11 Jobs)
            </h3>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              Chạy tuần tự 1 job tại một thời điểm trên Windows host; tự giải phóng kết nối DuckDB đọc trước khi ghi.
            </p>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="bg-[var(--bg-elevated)] text-[11px] font-mono text-[var(--text-muted)] border-b border-[var(--border-hairline)]">
              <tr>
                <th className="p-3">JOB ID & MÔ TẢ</th>
                <th className="p-3">TẦNG / KHÓA</th>
                <th className="p-3">AIRFLOW DAG LIÊN KẾT</th>
                <th className="p-3">LẦN CHẠY GẦN NHẤT</th>
                <th className="p-3 text-right">THAO TÁC</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-hairline)]">
              {isLoadingStatus ? (
                <tr>
                  <td colSpan={5} className="p-6 text-center text-xs font-mono text-[var(--text-muted)]">
                    Đang tải danh sách job thực thi...
                  </td>
                </tr>
              ) : (
                (execStatus?.jobs || []).map((job) => (
                  <tr key={job.job_id} className="ops-table-row">
                    <td className="p-3">
                      <div className="font-semibold text-[var(--text-primary)]">{job.name}</div>
                      <div className="text-[11px] font-mono text-[var(--text-muted)]">
                        {job.job_id} • {job.script_rel_path}
                      </div>
                    </td>
                    <td className="p-3 font-mono text-[11px]">
                      <div className="text-[var(--text-secondary)]">{job.layer}</div>
                      <span
                        className={`inline-block mt-0.5 px-1.5 py-0.2 rounded text-[10px] border ${
                          job.requires_duckdb_write
                            ? 'bg-amber-500/10 text-amber-800 dark:text-amber-300 border-amber-500/25'
                            : 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25'
                        }`}
                      >
                        {job.requires_duckdb_write ? 'Ghi DuckDB (Single-Writer)' : 'Chỉ đọc'}
                      </span>
                    </td>
                    <td className="p-3 font-mono text-[11px] text-[var(--text-secondary)]">
                      {job.airflow_dag_id || '—'}
                    </td>
                    <td className="p-3 font-mono text-[11px]">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge status={job.last_status} />
                        {job.last_run_id && (
                          canViewLogs ? (
                            <button
                              type="button"
                              onClick={() => {
                                setAirflowLogTarget(null)
                                setSelectedRunId(job.last_run_id!)
                              }}
                              className="text-[var(--accent-cyan)] hover:underline cursor-pointer"
                            >
                              {job.last_run_id}
                            </button>
                          ) : (
                            <span className="text-[var(--text-muted)]">{job.last_run_id}</span>
                          )
                        )}
                      </div>
                      <div className="text-[10px] text-[var(--text-muted)] mt-0.5">
                        {job.last_run_at || 'Chưa chạy từ Console'}
                      </div>
                    </td>
                    <td className="p-3 text-right">
                      <button
                        type="button"
                        disabled={!canOperate || triggerLocalMutation.isPending}
                        onClick={() => triggerLocalMutation.mutate(job.job_id)}
                        className="ops-btn inline-flex items-center gap-1.5 px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 disabled:cursor-not-allowed text-white text-[11px] font-mono font-semibold cursor-pointer"
                      >
                        <Play className="w-3 h-3" aria-hidden="true" />
                        Chạy Local CLI
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* SECTION B: APACHE AIRFLOW :8080 CONTROL PLANE */}
      <div className="ops-card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold text-[var(--text-primary)]">
              B. Điều Khiển Apache Airflow DAGs (Docker REST API :8080)
            </h3>
            <p className="text-xs text-[var(--text-muted)] mt-0.5">
              {afStatus?.detail || 'Kết nối tới Airflow Webserver /api/v1 để kích hoạt DAG & đọc task log.'}
            </p>
          </div>
        </div>

        {!afOnline ? (
          <div className="p-4 rounded-xl bg-[var(--bg-elevated)] border border-amber-500/30 text-xs space-y-1.5">
            <div className="font-mono font-bold text-amber-800 dark:text-amber-300">
              Airflow Docker đang Offline — Mục A (Local CLI) vẫn chạy bình thường.
            </div>
            <p className="text-[var(--text-secondary)]">
              Muốn bật cụm Airflow trong Docker để điều khiển DAG `dag_01`–`dag_04`, chạy trong `docker/`:
            </p>
            <code className="block p-2 rounded-lg bg-[#0a0d14] text-emerald-400 font-mono text-[11px]">
              docker compose --profile orchestration up -d
            </code>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {(airflowData?.dags || []).map((dag) => (
                <div
                  key={dag.dag_id}
                  className="p-3 rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-hairline)] flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedDagId(dag.dag_id)
                          setSelectedDagRunId(null)
                        }}
                        className="font-mono text-xs font-bold text-[var(--accent-cyan)] hover:underline truncate cursor-pointer"
                      >
                        {dag.dag_id}
                      </button>
                      <StatusBadge status={dag.is_paused ? 'PAUSED' : 'ACTIVE'} />
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)] truncate mt-0.5">
                      {dag.description || 'Airflow DAG'}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={!canOperate || triggerAirflowMutation.isPending}
                    onClick={() => triggerAirflowMutation.mutate(dag.dag_id)}
                    className="ops-btn px-2.5 py-1.5 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed text-white text-[11px] font-mono font-semibold shrink-0 cursor-pointer"
                  >
                    Trigger DAG
                  </button>
                </div>
              ))}
            </div>

            {selectedDagId && dagRuns && (
              <div className="p-3 rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-hairline)] space-y-2">
                <div className="text-xs font-mono font-bold">
                  Lần chạy DAG gần đây: <span className="text-[var(--accent-cyan)]">{selectedDagId}</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {dagRuns.map((dr) => (
                    <button
                      key={dr.dag_run_id}
                      type="button"
                      onClick={() => setSelectedDagRunId(dr.dag_run_id)}
                      className={`ops-btn px-2.5 py-1 text-[11px] font-mono border cursor-pointer ${
                        selectedDagRunId === dr.dag_run_id
                          ? 'border-emerald-500 bg-emerald-500/15'
                          : 'border-[var(--border-hairline)] bg-[var(--bg-surface)]'
                      }`}
                    >
                      {dr.dag_run_id} ({dr.state})
                    </button>
                  ))}
                </div>

                {selectedDagRunId && dagTasks && (
                  <div className="pt-2 border-t border-[var(--border-hairline)] flex flex-wrap gap-2">
                    {dagTasks.map((tk) => (
                      <button
                        key={tk.task_id}
                        type="button"
                        disabled={!canViewLogs}
                        onClick={() => {
                          if (!canViewLogs) return
                          setSelectedRunId(null)
                          setAirflowLogTarget({
                            dagId: tk.dag_id,
                            dagRunId: tk.dag_run_id,
                            taskId: tk.task_id,
                            tryNumber: Math.max(1, tk.try_number || 1),
                          })
                        }}
                        className="ops-btn px-2.5 py-1 bg-[var(--bg-surface)] border border-[var(--border-subtle)] disabled:opacity-60 disabled:cursor-not-allowed text-[11px] font-mono inline-flex items-center gap-1.5 cursor-pointer"
                      >
                        <FileTerminal className="w-3 h-3 text-[var(--accent-emerald)]" />
                        <span>{tk.task_id}</span>
                        <StatusBadge status={tk.state} />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* SECTION C: PIPELINE RUN LEDGER (SQLite ops_pipeline_runs) */}
      <div className="ops-card overflow-hidden">
        <div className="p-4 border-b border-[var(--border-hairline)] flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-[var(--accent-emerald)]" aria-hidden="true" />
            <h3 className="text-sm font-bold text-[var(--text-primary)]">
              C. Sổ Cái Lịch Sử Thực Thi (ops_pipeline_runs)
            </h3>
          </div>
          <div className="flex items-center gap-1.5 text-[11px] font-mono">
            {[
              { id: '', label: 'Tất cả' },
              { id: 'LOCAL_CLI', label: 'Local CLI' },
              { id: 'AIRFLOW_DAG', label: 'Airflow DAG' },
            ].map((f) => (
              <button
                key={f.id || 'ALL'}
                type="button"
                onClick={() => setModeFilter(f.id)}
                className={`ops-btn px-2.5 py-1 border cursor-pointer ${
                  modeFilter === f.id
                    ? 'bg-emerald-500/15 text-[var(--accent-emerald)] border-emerald-500/35 font-bold'
                    : 'bg-[var(--bg-elevated)] text-[var(--text-secondary)] border-[var(--border-hairline)]'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="bg-[var(--bg-elevated)] text-[11px] font-mono text-[var(--text-muted)] border-b border-[var(--border-hairline)]">
              <tr>
                <th className="p-3">RUN ID</th>
                <th className="p-3">JOB / MODE</th>
                <th className="p-3">NGƯỜI CHẠY</th>
                <th className="p-3">TRẠNG THÁI</th>
                <th className="p-3 text-right">THỜI LƯỢNG</th>
                <th className="p-3 text-right">LOG / HỦY</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-hairline)]">
              {isLoadingRuns ? (
                <tr>
                  <td colSpan={6} className="p-6 text-center text-xs font-mono text-[var(--text-muted)]">
                    Đang tải lịch sử chạy pipeline...
                  </td>
                </tr>
              ) : (runsData?.items || []).length === 0 ? (
                <tr>
                  <td colSpan={6} className="p-6 text-center text-xs text-[var(--text-muted)]">
                    Chưa có lần chạy nào được ghi nhận từ Execution Control Plane.
                  </td>
                </tr>
              ) : (
                (runsData?.items || []).map((run) => (
                  <tr key={run.run_id} className="ops-table-row">
                    <td className="p-3 font-mono text-[11px] text-[var(--text-primary)]">{run.run_id}</td>
                    <td className="p-3">
                      <div className="font-mono font-semibold text-[var(--text-primary)]">{run.job_id}</div>
                      <div className="text-[10px] font-mono text-[var(--text-muted)]">
                        {run.execution_mode} • {run.external_run_id || run.target_ref}
                      </div>
                    </td>
                    <td className="p-3 font-mono text-[11px] text-[var(--text-secondary)]">
                      {run.triggered_by}
                    </td>
                    <td className="p-3">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge status={run.status} />
                        {run.status === 'SUCCESS' && <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />}
                        {run.status === 'FAILED' && <XCircle className="w-3.5 h-3.5 text-rose-500" />}
                      </div>
                      {run.error_summary && (
                        <div className="text-[10px] font-mono text-rose-600 dark:text-rose-400 truncate max-w-xs" title={run.error_summary}>
                          {run.error_summary}
                        </div>
                      )}
                    </td>
                    <td className="p-3 text-right font-mono tabular-nums text-[var(--text-secondary)]">
                      {run.duration_sec != null ? `${run.duration_sec.toFixed(1)}s` : '—'}
                    </td>
                    <td className="p-3 text-right space-x-1.5">
                      {run.execution_mode === 'LOCAL_CLI' && canViewLogs && (
                        <button
                          type="button"
                          onClick={() => {
                            setAirflowLogTarget(null)
                            setSelectedRunId(run.run_id)
                          }}
                          className="ops-btn px-2.5 py-1 bg-[var(--bg-elevated)] hover:bg-[var(--bg-subtle)] border border-[var(--border-subtle)] text-[11px] font-mono cursor-pointer"
                        >
                          Xem Log
                        </button>
                      )}
                      {canOperate &&
                        run.execution_mode === 'LOCAL_CLI' &&
                        (run.status === 'QUEUED' || run.status === 'RUNNING') && (
                          <button
                            type="button"
                            disabled={cancelMutation.isPending}
                            onClick={() => cancelMutation.mutate(run.run_id)}
                            className="ops-btn px-2 py-1 bg-rose-500/15 border border-rose-500/35 disabled:opacity-40 disabled:cursor-not-allowed text-rose-700 dark:text-rose-300 text-[11px] font-mono cursor-pointer"
                          >
                            Hủy
                          </button>
                        )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <RunLogDrawer
        runId={selectedRunId}
        airflowTaskLog={airflowLogTarget}
        onClose={() => {
          setSelectedRunId(null)
          setAirflowLogTarget(null)
        }}
        canOperate={canOperate}
        isCancelling={cancelMutation.isPending}
        onCancelRun={(id) => cancelMutation.mutate(id)}
      />
    </div>
  )
}
