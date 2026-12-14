import React, { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Check, Copy, RefreshCw, Terminal, X, XCircle } from 'lucide-react'
import { opsApi } from '../../api/opsApi'
import type { PipelineRunItem } from '../../api/types'

interface RunLogDrawerProps {
  runId: string | null
  airflowTaskLog?: {
    dagId: string
    dagRunId: string
    taskId: string
    tryNumber: number
  } | null
  onClose: () => void
  canOperate: boolean
  isCancelling?: boolean
  onCancelRun?: (runId: string) => void
}

export const RunLogDrawer: React.FC<RunLogDrawerProps> = ({
  runId,
  airflowTaskLog,
  onClose,
  canOperate,
  isCancelling = false,
  onCancelRun,
}) => {
  const queryClient = useQueryClient()
  const [copied, setCopied] = useState(false)
  const copyTimerRef = useRef<number | null>(null)
  const prevStatusRef = useRef<string | null>(null)
  const isOpen = Boolean(runId || airflowTaskLog)

  const {
    data: runDetail,
    error: runDetailError,
    refetch: refetchRunDetail,
  } = useQuery<PipelineRunItem>({
    queryKey: ['ops', 'execution', 'run', runId],
    queryFn: () => opsApi.getPipelineRun(runId!),
    enabled: Boolean(runId),
    refetchInterval: (q) => {
      const st = q.state.data?.status
      return st === 'QUEUED' || st === 'RUNNING' ? 2000 : false
    },
  })

  const isLocalActive = runDetail?.status === 'QUEUED' || runDetail?.status === 'RUNNING'

  const {
    data: localLogs,
    isFetching: isFetchingLocalLogs,
    refetch: refetchLocalLogs,
    error: localLogError,
  } = useQuery({
    queryKey: ['ops', 'execution', 'run-logs', runId],
    queryFn: () => opsApi.getPipelineRunLogs(runId!, 300),
    enabled: Boolean(runId && runDetail?.execution_mode === 'LOCAL_CLI'),
    refetchInterval: isLocalActive ? 2000 : false,
  })

  useEffect(() => {
    prevStatusRef.current = null
  }, [runId])

  useEffect(() => {
    const nextStatus = runDetail?.status || null
    const prevStatus = prevStatusRef.current
    prevStatusRef.current = nextStatus
    const wasActive = prevStatus === 'QUEUED' || prevStatus === 'RUNNING'
    const isTerminal = nextStatus === 'SUCCESS' || nextStatus === 'FAILED' || nextStatus === 'CANCELLED'
    if (runId && wasActive && isTerminal) {
      if (runDetail?.execution_mode === 'LOCAL_CLI') {
        void refetchLocalLogs()
      }
      queryClient.invalidateQueries({ queryKey: ['ops', 'execution'] })
      queryClient.invalidateQueries({ queryKey: ['ops', 'pipeline', 'telemetry'] })
      queryClient.invalidateQueries({ queryKey: ['ops', 'monitoring', 'sla-freshness'] })
    }
  }, [runId, runDetail?.status, runDetail?.execution_mode, refetchLocalLogs, queryClient])

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current)
      }
    }
  }, [])

  const {
    data: afLogs,
    isFetching: isFetchingAfLogs,
    refetch: refetchAfLogs,
    error: afLogError,
  } = useQuery({
    queryKey: [
      'ops',
      'execution',
      'airflow-task-log',
      airflowTaskLog?.dagId,
      airflowTaskLog?.dagRunId,
      airflowTaskLog?.taskId,
      airflowTaskLog?.tryNumber,
    ],
    queryFn: () =>
      opsApi.getAirflowTaskLog(
        airflowTaskLog!.dagId,
        airflowTaskLog!.dagRunId,
        airflowTaskLog!.taskId,
        airflowTaskLog!.tryNumber
      ),
    enabled: Boolean(airflowTaskLog),
  })

  useEffect(() => {
    if (!isOpen) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const logContent = airflowTaskLog
    ? afLogs?.content || ''
    : localLogs?.content || ''
  const activeError = airflowTaskLog ? afLogError : runDetailError || localLogError
  const isFetching = airflowTaskLog ? isFetchingAfLogs : isFetchingLocalLogs

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(logContent)
      setCopied(true)
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current)
      }
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1500)
    } catch {
      // Clipboard blocked in non-HTTPS test context
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/55 backdrop-blur-xs font-sans"
      role="dialog"
      aria-modal="true"
      aria-label="Nhật ký thực thi Pipeline"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div className="w-full max-w-2xl bg-[var(--bg-surface)] border-l border-[var(--border-subtle)] h-full flex flex-col shadow-2xl text-[var(--text-primary)]">
        <div className="p-4 bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <Terminal className="w-5 h-5 text-[var(--accent-emerald)] shrink-0" aria-hidden="true" />
            <div className="min-w-0">
              <h3 className="text-sm font-bold font-mono truncate">
                {airflowTaskLog
                  ? `Airflow Log • ${airflowTaskLog.dagId} / ${airflowTaskLog.taskId}`
                  : `Local CLI Log • ${runDetail?.job_id || runId}`}
              </h3>
              <p className="text-[11px] font-mono text-[var(--text-muted)] truncate">
                {airflowTaskLog
                  ? `Run: ${airflowTaskLog.dagRunId} (try #${airflowTaskLog.tryNumber})`
                  : `run_id=${runId} • status=${runDetail?.status || '...'} • exit=${runDetail?.exit_code ?? '—'}`}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {canOperate && runId && isLocalActive && onCancelRun && (
              <button
                type="button"
                disabled={isCancelling}
                onClick={() => onCancelRun(runId)}
                className="ops-btn px-2.5 py-1 bg-rose-500/15 hover:bg-rose-500/25 disabled:opacity-40 disabled:cursor-not-allowed border border-rose-500/35 text-rose-700 dark:text-rose-300 text-xs font-mono cursor-pointer inline-flex items-center gap-1"
              >
                <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
                {isCancelling ? 'Đang hủy...' : 'Hủy Run'}
              </button>
            )}
            <button
              type="button"
              onClick={handleCopy}
              aria-label="Sao chép log"
              className="ops-btn p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              {copied ? <Check className="w-4 h-4 text-[var(--accent-emerald)]" /> : <Copy className="w-4 h-4" />}
            </button>
            <button
              type="button"
              onClick={() => {
                if (airflowTaskLog) {
                  void refetchAfLogs()
                } else {
                  void refetchRunDetail()
                  void refetchLocalLogs()
                }
              }}
              aria-label="Làm mới log"
              className="ops-btn p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <RefreshCw className={`w-4 h-4 ${isFetching ? 'animate-spin' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng bảng log"
              className="ops-btn p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {runDetail?.error_summary && (
          <div className="px-4 py-2.5 bg-rose-500/12 border-b border-rose-500/30 text-rose-700 dark:text-rose-300 text-xs font-mono flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span className="break-all">{runDetail.error_summary}</span>
          </div>
        )}

        <div className="flex-1 overflow-auto p-4 bg-[#0a0d14] text-slate-200 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap break-words">
          {activeError ? (
            <div className="text-rose-400">
              Không đọc được log: {(activeError as any)?.response?.data?.detail || String(activeError)}
            </div>
          ) : logContent ? (
            logContent
          ) : (
            <span className="text-slate-400">Đang chờ nội dung log...</span>
          )}
        </div>
      </div>
    </div>
  )
}
