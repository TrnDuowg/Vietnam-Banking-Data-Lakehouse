import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  CheckCircle,
  ChevronLeft,
  ChevronRight,
  FileText,
  Fingerprint,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Terminal,
  XCircle,
} from 'lucide-react'
import { opsApi } from '../api/opsApi'
import { useAuthStore } from '../stores/authStore'
import { Sha256AuditModal } from '../components/Sha256AuditModal'
import { DataPipelineFlow } from '../components/DataPipelineFlow'
import { ExecutionControlPanel } from '../components/pipeline-control/ExecutionControlPanel'
import { RunLogDrawer } from '../components/pipeline-control/RunLogDrawer'

type QuarantinePartition = 'market' | 'news' | 'financial' | 'filings' | 'macro'

const QUARANTINE_PARTITIONS: { key: QuarantinePartition; label: string }[] = [
  { key: 'market', label: 'Thị trường (Market)' },
  { key: 'news', label: 'Tin tức (News)' },
  { key: 'financial', label: 'BCTC (Financial)' },
  { key: 'filings', label: 'Hồ sơ PDF (Filings)' },
  { key: 'macro', label: 'Vĩ mô (Macro)' },
]

export const PipelineOpsPage: React.FC = () => {
  const queryClient = useQueryClient()
  const { hasAnyRole } = useAuthStore()
  const canOperatePipeline = hasAnyRole(['ROLE_ADMIN', 'ROLE_DATA_ENGINEER'])
  const canViewLogsAndVerify = hasAnyRole(['ROLE_ADMIN', 'ROLE_DATA_ENGINEER', 'ROLE_AUDITOR'])

  const [activeSubTab, setActiveSubTab] = useState<'telemetry' | 'control' | 'quarantine' | 'vault'>('telemetry')
  const [isShaModalOpen, setIsShaModalOpen] = useState(false)
  const [rcaRecord, setRcaRecord] = useState<Record<string, any> | null>(null)
  const [drawerRunId, setDrawerRunId] = useState<string | null>(null)

  // Document Vault State
  const [vaultSymbol, setVaultSymbol] = useState('')
  const [vaultPage, setVaultPage] = useState(0)
  const vaultPageSize = 50

  // Quarantine State
  const [quarantineType, setQuarantineType] = useState<QuarantinePartition>('market')
  const [quarantineErrorFilter, setQuarantineErrorFilter] = useState('')
  const [quarantinePage, setQuarantinePage] = useState(0)
  const quarantinePageSize = 50

  // Notifications with cleanup timer
  const [actionSuccess, setActionSuccess] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const feedbackTimerRef = useRef<number | null>(null)

  const showNotice = useCallback((kind: 'success' | 'error', message: string) => {
    if (feedbackTimerRef.current !== null) {
      window.clearTimeout(feedbackTimerRef.current)
    }
    if (kind === 'success') {
      setActionError(null)
      setActionSuccess(message)
    } else {
      setActionSuccess(null)
      setActionError(message)
    }
    feedbackTimerRef.current = window.setTimeout(() => {
      setActionSuccess(null)
      setActionError(null)
    }, 6000)
  }, [])

  useEffect(() => {
    return () => {
      if (feedbackTimerRef.current !== null) {
        window.clearTimeout(feedbackTimerRef.current)
      }
    }
  }, [])

  const {
    data: documentsData,
    isLoading: isLoadingDocs,
    isFetching: isFetchingDocs,
    isError: isErrorDocs,
    error: docsError,
    refetch: refetchDocs,
  } = useQuery({
    queryKey: ['ops', 'documents', vaultPage, vaultSymbol],
    queryFn: () =>
      opsApi.getDocuments({
        symbol: vaultSymbol.trim() || undefined,
        limit: vaultPageSize,
        offset: vaultPage * vaultPageSize,
      }),
    enabled: canViewLogsAndVerify && activeSubTab === 'vault',
  })

  const {
    data: telemetry,
    isFetching: isFetchingTelemetry,
    isError: isErrorTelemetry,
    error: telemetryError,
    refetch: refetchTelemetry,
  } = useQuery({
    queryKey: ['ops', 'pipeline', 'telemetry'],
    queryFn: opsApi.getPipelineTelemetry,
    refetchInterval: () =>
      typeof document !== 'undefined' && document.visibilityState === 'hidden' ? false : 15000,
    enabled: activeSubTab === 'telemetry' || activeSubTab === 'quarantine',
  })

  const {
    data: slaData,
    isLoading: isLoadingSla,
    isError: isErrorSla,
    error: slaError,
    refetch: refetchSla,
  } = useQuery({
    queryKey: ['ops', 'monitoring', 'sla-freshness'],
    queryFn: () => opsApi.getSlaFreshness(false),
    refetchInterval: () =>
      typeof document !== 'undefined' && document.visibilityState === 'hidden' ? false : 30000,
    enabled: activeSubTab === 'telemetry',
  })

  const {
    data: quarantineData,
    isLoading: isLoadingQuarantine,
    isFetching: isFetchingQuarantine,
    isError: isErrorQuarantine,
    error: quarantineError,
    refetch: refetchQuarantine,
  } = useQuery({
    queryKey: ['ops', 'quarantine', quarantineType, quarantineErrorFilter, quarantinePage],
    queryFn: () =>
      opsApi.getQuarantineRecords({
        type: quarantineType,
        error_code: quarantineErrorFilter.trim() || undefined,
        limit: quarantinePageSize,
        offset: quarantinePage * quarantinePageSize,
      }),
    enabled: canViewLogsAndVerify && activeSubTab === 'quarantine',
  })

  const cancelRunMutation = useMutation({
    mutationFn: (runId: string) => opsApi.cancelPipelineRun(runId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['ops', 'execution'] })
      queryClient.invalidateQueries({ queryKey: ['ops', 'pipeline', 'telemetry'] })
    },
    onError: (err: any) => {
      showNotice('error', err?.response?.data?.detail || err?.message || 'Không thể hủy tác vụ đang chạy.')
    },
  })

  const alertMutation = useMutation({
    mutationFn: () =>
      opsApi.testAlert({
        job_name: 'job_market_bars_daily',
        severity: 'CRITICAL',
        error_code: 'CONSOLE_MANUAL_PROBE',
        quarantined_count: 1,
        message: 'Kiểm thử kênh cảnh báo sự cố từ Trạm Điều Hành (:5174)',
      }),
    onSuccess: (res) => {
      if (res.status === 'SUCCESS' && !res.is_simulated) {
        showNotice('success', `Đã gửi cảnh báo Telegram thật thành công (${Math.round(res.latency_ms)}ms).`)
      } else if (res.is_simulated || String(res.status).startsWith('SIMULATED')) {
        showNotice(
          'success',
          `Cảnh báo chạy ở chế độ mô phỏng (${res.status}) — chưa cấu hình Telegram Bot (${Math.round(res.latency_ms)}ms).`
        )
      } else {
        showNotice('error', `Kiểm thử cảnh báo trả về trạng thái ${res.status} (${Math.round(res.latency_ms)}ms).`)
      }
    },
    onError: (err: any) => {
      showNotice('error', err?.response?.data?.detail || err?.message || 'Lỗi phát cảnh báo Telegram.')
    },
  })

  const documents = documentsData?.items || []
  const totalDocs = documentsData?.total || 0
  const totalVaultPages = Math.ceil(totalDocs / vaultPageSize) || 1

  const quarantineItems = quarantineData?.items || []
  const totalQuarantine = quarantineData?.total || 0
  const totalQuarantinePages = Math.ceil(totalQuarantine / quarantinePageSize) || 1

  return (
    <div className="space-y-4">
      {/* SECTION HEADER */}
      <div className="ops-card flex flex-col xl:flex-row xl:items-center justify-between gap-3 p-5">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-sky-500/12 border border-sky-500/25 text-sky-600 dark:text-sky-400">
            <Activity className="w-5 h-5" aria-hidden="true" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-[var(--text-primary)] tracking-tight font-mono">
                VẬN HÀNH PIPELINE, ĐIỀU KHIỂN THỰC THI & QUẢN LÝ LỖI
              </h2>
              <span className="px-2 py-0.5 text-[10px] font-mono font-semibold bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border border-emerald-500/25 rounded-full">
                HYBRID CONTROL PLANE
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)] mt-1">
              Giám sát luồng dữ liệu 5 tầng, độ tươi SLA Gold, thực thi Local CLI / Airflow :8080, Quarantine 5 vùng và kho PDF.
            </p>
          </div>
        </div>

        {/* SUB-TABS */}
        <div className="flex flex-wrap items-center gap-1 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] p-1 rounded-xl text-xs font-mono">
          {[
            { id: 'telemetry' as const, label: 'Tổng quan & Lưu lượng', icon: Activity },
            { id: 'control' as const, label: 'Điều khiển Thực thi', icon: Terminal },
            ...(canViewLogsAndVerify
              ? [
                  { id: 'quarantine' as const, label: 'Vùng Cách ly DLQ', icon: AlertOctagon },
                  { id: 'vault' as const, label: 'Kho Hồ sơ PDF', icon: FileText },
                ]
              : []),
          ].map((tab) => {
            const Icon = tab.icon
            const active = activeSubTab === tab.id
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveSubTab(tab.id)}
                className={`ops-btn flex items-center gap-1.5 px-3 py-1.5 cursor-pointer ${
                  active
                    ? 'bg-emerald-500/15 text-[var(--accent-emerald)] font-bold border border-emerald-500/35'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] border border-transparent'
                }`}
              >
                <Icon className="w-3.5 h-3.5" aria-hidden="true" />
                <span>{tab.label}</span>
              </button>
            )
          })}
        </div>
      </div>

      {/* FEEDBACK BANNERS */}
      {actionSuccess && (
        <div className="p-3.5 bg-emerald-500/12 border border-emerald-500/30 rounded-xl flex items-center gap-2.5 text-xs text-emerald-800 dark:text-emerald-300 font-mono">
          <CheckCircle className="w-4 h-4 shrink-0" />
          <span>{actionSuccess}</span>
        </div>
      )}

      {actionError && (
        <div className="p-3.5 bg-rose-500/12 border border-rose-500/30 rounded-xl flex items-center gap-2.5 text-xs text-rose-800 dark:text-rose-300 font-mono">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{actionError}</span>
        </div>
      )}

      {/* TAB 1: TELEMETRY, FLOW, SLA FRESHNESS & 11 CANONICAL JOBS */}
      {activeSubTab === 'telemetry' && (
        <div className="space-y-4">
          {isErrorTelemetry && (
            <div className="p-3 bg-rose-500/12 border border-rose-500/30 rounded-xl flex items-center gap-2.5 text-xs text-rose-800 dark:text-rose-300 font-mono">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Không tải được Telemetry: {(telemetryError as any)?.response?.data?.detail || (telemetryError as Error)?.message || 'Lỗi kết nối API'}</span>
            </div>
          )}

          {isErrorSla && (
            <div className="p-3 bg-rose-500/12 border border-rose-500/30 rounded-xl flex items-center gap-2.5 text-xs text-rose-800 dark:text-rose-300 font-mono">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>Không tải được SLA Freshness: {(slaError as any)?.response?.data?.detail || (slaError as Error)?.message || 'Lỗi kết nối API'}</span>
            </div>
          )}

          <div className="ops-card p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse" />
              <span className="font-bold text-[var(--text-primary)] text-xs font-mono">
                TRẠNG THÁI PIPELINE:
              </span>
              <span className="px-2.5 py-0.5 bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30 rounded-full font-bold text-xs font-mono">
                {telemetry?.status || '—'}
              </span>
              {telemetry?.writer_busy && telemetry.active_run_id && (
                <button
                  type="button"
                  onClick={() => setDrawerRunId(telemetry.active_run_id!)}
                  className="text-xs font-mono text-amber-700 dark:text-amber-300 underline cursor-pointer"
                >
                  Đang chạy: {telemetry.active_run_id}
                </button>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setActiveSubTab('control')}
                className="ops-btn flex items-center gap-1.5 px-3 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-mono font-semibold cursor-pointer"
              >
                <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
                Mở Trạm Điều Khiển & Airflow
              </button>
              <button
                type="button"
                disabled={!canOperatePipeline || alertMutation.isPending}
                onClick={() => alertMutation.mutate()}
                className="ops-btn flex items-center gap-1.5 px-3 py-1.5 bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 text-rose-700 dark:text-rose-300 text-xs font-mono disabled:opacity-40 cursor-pointer"
                title="Gửi tin nhắn kiểm thử tới Telegram Webhook"
              >
                <Send className="w-3.5 h-3.5" aria-hidden="true" />
                Test Telegram Alert
              </button>
              <button
                type="button"
                aria-label="Làm mới telemetry"
                onClick={() => {
                  refetchTelemetry()
                  refetchSla()
                }}
                className="ops-btn p-1.5 bg-[var(--bg-elevated)] hover:bg-[var(--bg-subtle)] border border-[var(--border-subtle)] text-[var(--text-secondary)] cursor-pointer"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isFetchingTelemetry ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          <DataPipelineFlow telemetry={telemetry} />

          {/* SLA FRESHNESS TABLE */}
          <div className="ops-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-[var(--accent-emerald)]" aria-hidden="true" />
                <h3 className="font-bold text-[var(--text-primary)] uppercase text-xs font-mono tracking-wide">
                  SLA ĐỘ TƯƠI DỮ LIỆU & LƯU TRỮ GOLD ({slaData?.tables?.length ?? '—'} BẢNG)
                </h3>
                {slaData && (
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                      slaData.overall_status === 'PASS'
                        ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                        : slaData.overall_status === 'WARN'
                          ? 'bg-amber-500/12 text-amber-800 dark:text-amber-300 border-amber-500/30'
                          : 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/30'
                    }`}
                  >
                    {slaData.overall_status}
                  </span>
                )}
              </div>
              {slaData && (
                <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-[var(--text-muted)]">
                  <span>Phiên kỳ vọng: <strong className="text-[var(--text-primary)]">{slaData.expected_eod_date}</strong></span>
                  <span>|</span>
                  <span>Đĩa trống: <strong className="text-[var(--accent-emerald)]">{slaData.storage.free_disk_gb} GB</strong> / {slaData.storage.total_disk_gb} GB</span>
                  <span>|</span>
                  <span>Gold Parquet: <strong className="text-[var(--accent-cyan)]">{slaData.storage.gold_parquet_files} tệp ({slaData.storage.gold_parquet_mb} MB)</strong></span>
                </div>
              )}
            </div>

            {slaData?.error_detail && (
              <div className="p-3 rounded-lg bg-rose-500/12 border border-rose-500/30 text-xs text-rose-700 dark:text-rose-300 font-mono">
                {slaData.error_detail}
              </div>
            )}

            <div className="border border-[var(--border-hairline)] rounded-xl overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[var(--bg-elevated)] text-[var(--text-muted)] font-mono text-[10px] uppercase border-b border-[var(--border-hairline)]">
                  <tr>
                    <th className="p-3">BẢNG DỮ LIỆU</th>
                    <th className="p-3">CHU KỲ</th>
                    <th className="p-3">MỐC MỚI NHẤT</th>
                    <th className="p-3 text-right">ĐỘ TRỄ</th>
                    <th className="p-3 text-right">ĐỘ PHỦ NH</th>
                    <th className="p-3 text-right">SỐ DÒNG</th>
                    <th className="p-3 text-center">TRẠNG THÁI</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-hairline)]">
                  {isLoadingSla ? (
                    <tr>
                      <td colSpan={7} className="p-4 text-center text-[var(--text-muted)] font-mono">
                        Đang kiểm tra watermark thực tế từ DuckDB...
                      </td>
                    </tr>
                  ) : (
                    (slaData?.tables || []).map((tbl) => (
                      <tr key={tbl.table_name} className="ops-table-row">
                        <td className="p-3 font-mono font-semibold text-[var(--accent-cyan)]">
                          <div>{tbl.table_name}</div>
                          {tbl.note && <div className="text-[10px] text-[var(--text-muted)] font-sans font-normal">{tbl.note}</div>}
                        </td>
                        <td className="p-3 font-mono text-[var(--text-secondary)]">{tbl.cadence}</td>
                        <td className="p-3 font-mono text-[var(--text-primary)] font-semibold">{tbl.latest_date || '—'}</td>
                        <td className="p-3 text-right font-mono tabular-nums text-[var(--text-secondary)]">
                          {tbl.lag_days != null ? `${tbl.lag_days} ngày` : '—'}
                        </td>
                        <td className="p-3 text-right font-mono tabular-nums text-[var(--text-secondary)]">
                          {tbl.covered_banks != null && tbl.expected_banks != null
                            ? `${tbl.covered_banks}/${tbl.expected_banks}`
                            : 'Toàn thị trường'}
                        </td>
                        <td className="p-3 text-right font-mono tabular-nums text-[var(--text-primary)]">
                          {tbl.row_count.toLocaleString()}
                        </td>
                        <td className="p-3 text-center">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                              tbl.status === 'PASS'
                                ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                                : tbl.status === 'WARN'
                                  ? 'bg-amber-500/12 text-amber-800 dark:text-amber-300 border-amber-500/30'
                                  : 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/30'
                            }`}
                          >
                            {tbl.status}
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* 11 CANONICAL JOBS TELEMETRY */}
          <div className="ops-card p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
              <div className="flex items-center gap-2">
                <Activity className="w-4 h-4 text-[var(--accent-emerald)]" aria-hidden="true" />
                <h3 className="font-bold text-[var(--text-primary)] uppercase text-xs font-mono tracking-wide">
                  {telemetry?.jobs?.length ?? 11} PIPELINE JOBS CHUẨN HÓA
                </h3>
              </div>
              <span className="text-[var(--text-muted)] text-xs font-mono">Tự động làm mới: 10s</span>
            </div>

            <div className="border border-[var(--border-hairline)] rounded-xl overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-[var(--bg-elevated)] text-[var(--text-muted)] border-b border-[var(--border-hairline)] font-mono text-[11px]">
                    <th className="p-3">JOB ID</th>
                    <th className="p-3">TÊN TIẾN TRÌNH</th>
                    <th className="p-3">LAYER</th>
                    <th className="p-3 text-center">TRẠNG THÁI</th>
                    <th className="p-3 text-right">BẢN GHI</th>
                    <th className="p-3 text-right">PASS RATE</th>
                    <th className="p-3">CHẠY GẦN NHẤT</th>
                    <th className="p-3 text-right">THỰC THI THẬT</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-hairline)]">
                  {(telemetry?.jobs || []).map((job) => (
                    <tr key={job.job_id} className="ops-table-row">
                      <td className="p-3 font-mono font-bold text-[var(--accent-emerald)]">{job.job_id}</td>
                      <td className="p-3 text-[var(--text-primary)] font-medium">{job.name}</td>
                      <td className="p-3">
                        <span className="px-2 py-0.5 rounded-md text-[10px] font-mono bg-[var(--bg-elevated)] text-[var(--text-secondary)] border border-[var(--border-hairline)]">
                          {job.layer}
                        </span>
                      </td>
                      <td className="p-3 text-center">
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                            job.status === 'SUCCESS'
                              ? 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                              : job.status === 'RUNNING' || job.status === 'QUEUED'
                                ? 'bg-amber-500/12 text-amber-800 dark:text-amber-300 border-amber-500/30'
                                : job.status === 'FAILED'
                                  ? 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/30'
                                  : 'bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/25'
                          }`}
                        >
                          {job.status}
                        </span>
                      </td>
                      <td className="p-3 text-right font-mono tabular-nums text-[var(--text-primary)] font-bold">
                        {job.records_processed.toLocaleString()}
                      </td>
                      <td className="p-3 text-right font-mono tabular-nums text-[var(--accent-emerald)] font-bold">
                        {job.success_rate_pct.toFixed(2)}%
                      </td>
                      <td className="p-3 text-[var(--text-muted)] font-mono text-[11px] whitespace-nowrap">
                        {job.last_run}
                      </td>
                      <td className="p-3 text-right space-x-1.5 whitespace-nowrap">
                        {job.last_run_id && canViewLogsAndVerify && (
                          <button
                            type="button"
                            onClick={() => setDrawerRunId(job.last_run_id!)}
                            className="ops-btn px-2 py-1 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] text-[11px] font-mono cursor-pointer"
                          >
                            Log
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => setActiveSubTab('control')}
                          className="ops-btn inline-flex items-center gap-1 px-2.5 py-1 bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-mono font-semibold cursor-pointer"
                        >
                          <SlidersHorizontal className="w-3 h-3" aria-hidden="true" />
                          Điều khiển
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* 5 PYSPARK DATA QUALITY GATES */}
          <div className="ops-card p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-[var(--accent-emerald)]" aria-hidden="true" />
                <h3 className="font-bold text-[var(--text-primary)] uppercase text-xs font-mono tracking-wide">
                  5 CỔNG DATA QUALITY GATES SCORECARD
                </h3>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
              {(telemetry?.dq_gates || []).map((gate) => (
                <div key={gate.gate_id} className="ops-elevated p-4 rounded-xl space-y-2.5">
                  <div className="flex items-center justify-between text-[var(--text-muted)]">
                    <span className="text-[10px] font-mono font-bold text-[var(--accent-emerald)]">{gate.gate_id}</span>
                    <span className="text-xs font-mono text-[var(--text-primary)] font-bold tabular-nums">
                      {gate.pass_rate_pct.toFixed(2)}%
                    </span>
                  </div>
                  <h4 className="text-xs font-bold text-[var(--text-primary)]">{gate.name}</h4>
                  <p className="text-[11px] text-[var(--text-muted)] line-clamp-2 leading-relaxed">{gate.description}</p>
                  <div className="pt-2 border-t border-[var(--border-hairline)] flex items-center justify-between text-[11px] font-mono">
                    <span className="text-[var(--accent-emerald)] tabular-nums">Pass: {gate.passed_count.toLocaleString()}</span>
                    <span className="text-[var(--accent-rose)] tabular-nums">DLQ: {gate.quarantined_count.toLocaleString()}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: HYBRID EXECUTION CONTROL PLANE */}
      {activeSubTab === 'control' && (
        <ExecutionControlPanel canOperate={canOperatePipeline} canViewLogs={canViewLogsAndVerify} />
      )}

      {/* TAB 3: QUARANTINE DLQ EXPLORER (5 PARTITIONS) */}
      {activeSubTab === 'quarantine' && (
        <div className="space-y-4">
          <div className="ops-card p-3 flex flex-col lg:flex-row lg:items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] p-1 rounded-xl text-xs font-mono">
              {QUARANTINE_PARTITIONS.map((part) => {
                const countVal =
                  telemetry?.quarantine_counts?.[part.key] ??
                  (quarantineType === part.key && quarantineData ? quarantineData.total : undefined)
                const active = quarantineType === part.key
                return (
                  <button
                    key={part.key}
                    type="button"
                    onClick={() => {
                      setQuarantineType(part.key)
                      setQuarantinePage(0)
                    }}
                    className={`ops-btn px-2.5 py-1.5 cursor-pointer flex items-center gap-1.5 ${
                      active
                        ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/35 font-bold'
                        : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] border border-transparent'
                    }`}
                  >
                    <span>{part.label}</span>
                    <span className="px-1.5 py-0.2 rounded bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[10px] tabular-nums">
                      {countVal !== undefined ? countVal.toLocaleString() : '—'}
                    </span>
                  </button>
                )
              })}
            </div>

            <div className="flex flex-wrap items-center gap-3 text-xs font-mono text-[var(--text-muted)]">
              <div className="relative w-52">
                <Search className="w-3.5 h-3.5 absolute left-2.5 top-2 text-[var(--text-muted)]" />
                <input
                  type="text"
                  value={quarantineErrorFilter}
                  onChange={(e) => {
                    setQuarantineErrorFilter(e.target.value)
                    setQuarantinePage(0)
                  }}
                  placeholder="Lọc theo mã/lý do lỗi..."
                  aria-label="Lọc bản ghi Quarantine theo mã lỗi"
                  className="w-full pl-8 pr-2.5 py-1 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] rounded-lg text-xs text-[var(--text-primary)] outline-hidden"
                />
              </div>

              <span>
                Trang <strong className="text-[var(--text-primary)] tabular-nums">{quarantinePage + 1}</strong> / {totalQuarantinePages} ({totalQuarantine.toLocaleString()} dòng)
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={quarantinePage <= 0 || isFetchingQuarantine}
                  onClick={() => setQuarantinePage((p) => Math.max(0, p - 1))}
                  className="ops-btn p-1.5 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] disabled:opacity-30 text-[var(--text-secondary)] cursor-pointer"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  disabled={quarantinePage >= totalQuarantinePages - 1 || isFetchingQuarantine}
                  onClick={() => setQuarantinePage((p) => p + 1)}
                  className="ops-btn p-1.5 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] disabled:opacity-30 text-[var(--text-secondary)] cursor-pointer"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => refetchQuarantine()}
                  className="ops-btn p-1.5 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] text-[var(--text-secondary)] cursor-pointer"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isFetchingQuarantine ? 'animate-spin' : ''}`} />
                </button>
              </div>
            </div>
          </div>

          <div className="ops-card overflow-hidden">
            {isErrorQuarantine ? (
              <div className="p-6 text-xs text-rose-700 dark:text-rose-300 font-mono flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>Không tải được dữ liệu Quarantine: {(quarantineError as any)?.response?.data?.detail || (quarantineError as Error)?.message || 'Lỗi API'}</span>
              </div>
            ) : isLoadingQuarantine ? (
              <div className="p-12 text-center text-xs font-mono text-[var(--text-muted)]">
                ĐANG ĐỌC DEAD LETTER QUEUE TỪ DUCKDB...
              </div>
            ) : quarantineItems.length === 0 ? (
              <div className="p-12 text-center text-xs text-[var(--text-muted)]">
                Không có bản ghi vi phạm nào trong phân vùng {quarantineType}.
              </div>
            ) : (
              <div className="overflow-x-auto max-h-[600px] overflow-y-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="sticky top-0 bg-[var(--bg-elevated)] z-10 font-mono text-[11px] text-[var(--text-muted)] border-b border-[var(--border-hairline)]">
                    <tr>
                      <th className="p-3 w-14 text-center">#</th>
                      <th className="p-3">MÃ LỖI / CỔNG</th>
                      <th className="p-3">ĐỐI TƯỢNG / MÃ</th>
                      <th className="p-3">CHI TIẾT VI PHẠM / TIÊU ĐỀ</th>
                      <th className="p-3">THỜI ĐIỂM</th>
                      <th className="p-3 text-right w-24">THẨM TRA</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-hairline)]">
                    {quarantineItems.map((item, idx) => {
                      const rowNumber = quarantinePage * quarantinePageSize + idx + 1
                      const errorCode =
                        item.failure_gate || item.error_code || item.quarantine_reason || item.failure_reason || 'DLQ_VIOLATION'
                      const entityKey =
                        item.symbol || item.ticker || item.indicator_code || item.bank_symbol || 'N/A'
                      const detailText =
                        item.failure_reason || item.error_message || item.title || JSON.stringify(item).slice(0, 90)
                      const timestampText =
                        item.quarantined_at || item.created_at || item.published_at || item.reference_date || '—'

                      return (
                        <tr key={idx} className="ops-table-row">
                          <td className="p-3 text-center text-[var(--text-muted)] font-mono tabular-nums">
                            {rowNumber}
                          </td>
                          <td className="p-3">
                            <span className="px-2 py-0.5 rounded-md text-[10px] font-mono font-bold bg-rose-500/12 text-rose-700 dark:text-rose-300 border border-rose-500/25">
                              {String(errorCode)}
                            </span>
                          </td>
                          <td className="p-3 font-bold font-mono text-[var(--text-primary)]">{String(entityKey)}</td>
                          <td className="p-3 text-[var(--text-secondary)] truncate max-w-md" title={String(detailText)}>
                            {String(detailText)}
                          </td>
                          <td className="p-3 text-[var(--text-muted)] font-mono text-[11px] whitespace-nowrap">
                            {String(timestampText)}
                          </td>
                          <td className="p-3 text-right">
                            <button
                              type="button"
                              onClick={() => setRcaRecord(item)}
                              className="ops-btn px-2.5 py-1 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] text-[var(--text-primary)] text-[11px] font-mono cursor-pointer"
                            >
                              XEM RCA
                            </button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 4: DOCUMENT VAULT */}
      {activeSubTab === 'vault' && (
        <div className="space-y-4">
          <div className="ops-card p-3 flex flex-col sm:flex-row items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 w-full sm:w-auto">
              <div className="relative w-full sm:w-72">
                <Search className="w-4 h-4 text-[var(--text-muted)] absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={vaultSymbol}
                  onChange={(e) => {
                    setVaultSymbol(e.target.value.toUpperCase())
                    setVaultPage(0)
                  }}
                  placeholder="Lọc theo mã ngân hàng (vd: VCB, TCB)..."
                  className="w-full pl-9 pr-3 py-1.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] rounded-lg text-xs font-mono text-[var(--text-primary)] outline-hidden"
                />
              </div>

              <button
                type="button"
                disabled={!canViewLogsAndVerify}
                title={
                  canViewLogsAndVerify
                    ? 'Đối soát mã băm SHA-256 tệp PDF ngẫu nhiên trên đĩa cứng'
                    : 'Chỉ Admin / Data Engineer / Auditor mới được phép chạy đối soát SHA-256'
                }
                onClick={() => setIsShaModalOpen(true)}
                className="ops-btn flex items-center gap-2 px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 disabled:cursor-not-allowed text-white font-medium text-xs whitespace-nowrap cursor-pointer"
              >
                <Fingerprint className="w-3.5 h-3.5" />
                <span>ĐỐI SOÁT 5 TỆP SHA-256</span>
              </button>
            </div>

            <div className="flex items-center gap-3 text-xs font-mono text-[var(--text-muted)]">
              <span>
                Trang <strong className="text-[var(--text-primary)] tabular-nums">{vaultPage + 1}</strong> / {totalVaultPages} ({totalDocs.toLocaleString()} filings)
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={vaultPage <= 0 || isFetchingDocs}
                  onClick={() => setVaultPage((p) => Math.max(0, p - 1))}
                  className="ops-btn p-1.5 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] disabled:opacity-30 cursor-pointer"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  disabled={vaultPage >= totalVaultPages - 1 || isFetchingDocs}
                  onClick={() => setVaultPage((p) => p + 1)}
                  className="ops-btn p-1.5 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] disabled:opacity-30 cursor-pointer"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => refetchDocs()}
                  className="ops-btn p-1.5 bg-[var(--bg-elevated)] border border-[var(--border-subtle)] cursor-pointer"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isFetchingDocs ? 'animate-spin' : ''}`} />
                </button>
              </div>
            </div>
          </div>

          <div className="ops-card overflow-hidden">
            {isErrorDocs ? (
              <div className="p-6 text-xs text-rose-700 dark:text-rose-300 font-mono flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>Không tải được kho hồ sơ PDF: {(docsError as any)?.response?.data?.detail || (docsError as Error)?.message || 'Lỗi API'}</span>
              </div>
            ) : isLoadingDocs ? (
              <div className="p-12 text-center text-xs font-mono text-[var(--text-muted)]">
                ĐANG TRUY VẤN KHO FILINGS TỪ CSDL...
              </div>
            ) : documents.length === 0 ? (
              <div className="p-12 text-center text-xs text-[var(--text-muted)]">
                Không tìm thấy tài liệu filings nào khớp với điều kiện.
              </div>
            ) : (
              <div className="overflow-x-auto max-h-[600px] overflow-y-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="sticky top-0 bg-[var(--bg-elevated)] z-10 font-mono text-[11px] text-[var(--text-muted)] border-b border-[var(--border-hairline)]">
                    <tr>
                      <th className="p-3 w-16">MÃ CK</th>
                      <th className="p-3 w-16 text-center">NĂM</th>
                      <th className="p-3 w-28 text-center">KỲ BÁO CÁO</th>
                      <th className="p-3">TÊN TỆP TIN PDF</th>
                      <th className="p-3">MÃ BĂM SHA-256</th>
                      <th className="p-3 text-right w-24">DUNG LƯỢNG</th>
                      <th className="p-3 text-right w-32">NGÀY THU THẬP</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-hairline)]">
                    {documents.map((doc) => (
                      <tr key={doc.file_id} className="ops-table-row">
                        <td className="p-3 font-bold font-mono text-[var(--accent-emerald)]">{doc.symbol}</td>
                        <td className="p-3 text-center text-[var(--text-secondary)] font-mono tabular-nums">
                          {doc.fiscal_year}
                        </td>
                        <td className="p-3 text-center">
                          <span className="px-2 py-0.5 rounded-md text-[10px] font-mono bg-[var(--bg-elevated)] text-[var(--text-secondary)] border border-[var(--border-hairline)]">
                            {doc.report_period || 'N/A'}
                          </span>
                        </td>
                        <td className="p-3 text-[var(--text-primary)]">
                          <span className="truncate max-w-xs block font-mono text-xs" title={doc.file_name}>
                            {doc.file_name}
                          </span>
                        </td>
                        <td className="p-3 text-[11px] text-[var(--text-muted)] font-mono truncate max-w-xs" title={doc.sha256_checksum}>
                          {doc.sha256_checksum}
                        </td>
                        <td className="p-3 text-right font-mono tabular-nums text-[var(--text-secondary)]">
                          {(doc.file_size_bytes / 1024).toFixed(0)} KB
                        </td>
                        <td className="p-3 text-right text-[var(--text-muted)] text-[11px] font-mono whitespace-nowrap">
                          {doc.ingested_at || '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      <Sha256AuditModal isOpen={isShaModalOpen} onClose={() => setIsShaModalOpen(false)} />

      {rcaRecord && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs">
          <div className="ops-card w-full max-w-3xl max-h-[90vh] flex flex-col overflow-hidden shadow-2xl">
            <div className="p-4 bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <AlertOctagon className="w-5 h-5 text-[var(--accent-rose)]" />
                <h3 className="font-bold text-[var(--text-primary)] uppercase text-xs font-mono">
                  ROOT CAUSE ANALYSIS (RCA) — BẢN GHI CÁCH LY
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setRcaRecord(null)}
                className="p-1 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <XCircle className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 space-y-4 overflow-y-auto flex-1 text-xs">
              <div className="p-4 bg-rose-500/10 border border-rose-500/30 rounded-xl">
                <span className="text-[var(--accent-rose)] font-mono font-bold block mb-1 text-xs">NGUYÊN NHÂN VI PHẠM:</span>
                <p className="text-[var(--text-primary)] leading-relaxed">
                  {rcaRecord.failure_reason || rcaRecord.error_message || rcaRecord.quarantine_reason || 'Vi phạm kiểm định DQ Gate'}
                </p>
              </div>
              <pre className="p-4 bg-[#0a0d14] text-slate-200 border border-[var(--border-hairline)] rounded-xl text-[11px] font-mono overflow-x-auto max-h-80 leading-relaxed">
                {JSON.stringify(rcaRecord, null, 2)}
              </pre>
            </div>

            <div className="p-4 bg-[var(--bg-elevated)] border-t border-[var(--border-hairline)] flex justify-end">
              <button
                type="button"
                onClick={() => setRcaRecord(null)}
                className="ops-btn px-4 py-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[var(--text-primary)] text-xs font-mono cursor-pointer"
              >
                Đóng Phân Tích
              </button>
            </div>
          </div>
        </div>
      )}

      <RunLogDrawer
        runId={drawerRunId}
        onClose={() => setDrawerRunId(null)}
        canOperate={canOperatePipeline}
        isCancelling={cancelRunMutation.isPending}
        onCancelRun={(id) => cancelRunMutation.mutate(id)}
      />
    </div>
  )
}
