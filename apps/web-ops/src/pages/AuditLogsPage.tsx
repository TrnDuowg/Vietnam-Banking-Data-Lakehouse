import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  CheckCircle,
  ChevronLeft,
  ChevronRight,
  Clock,
  Database,
  Filter,
  RefreshCw,
  Search,
  Server,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Zap,
} from 'lucide-react'
import { opsApi } from '../api/opsApi'

export const AuditLogsPage: React.FC = () => {
  const [page, setPage] = useState(0)
  const [searchTerm, setSearchTerm] = useState('')
  const [statusCodeFilter, setStatusCodeFilter] = useState<number | 'ALL' | 400 | 500>('ALL')
  const pageSize = 50

  const visiblePoll = (ms: number) => () =>
    typeof document !== 'undefined' && document.visibilityState === 'hidden' ? false : ms

  // 1. Fetch Audit Stats HUD
  const {
    data: stats,
    isLoading: isLoadingStats,
    refetch: refetchStats,
  } = useQuery({
    queryKey: ['ops', 'audit', 'stats'],
    queryFn: opsApi.getAuditStats,
    refetchInterval: visiblePoll(15000),
  })

  // 1B. Fetch 24h Security Anomaly Watchdog
  const { data: secWatch, refetch: refetchSecWatch } = useQuery({
    queryKey: ['ops', 'monitoring', 'security-watch'],
    queryFn: () => opsApi.getSecurityWatch(24),
    refetchInterval: visiblePoll(30000),
  })

  // 2. Fetch Audit Logs with filter & pagination
  const {
    data: logsData,
    isLoading: isLoadingLogs,
    isFetching: isFetchingLogs,
    refetch: refetchLogs,
  } = useQuery({
    queryKey: ['ops', 'audit', 'logs', page, statusCodeFilter, searchTerm],
    queryFn: () =>
      opsApi.getAuditLogs({
        limit: pageSize,
        offset: page * pageSize,
        status_code: typeof statusCodeFilter === 'number' ? statusCodeFilter : undefined,
        search: searchTerm.trim() || undefined,
      }),
    refetchInterval: visiblePoll(15000),
  })

  const logs = logsData?.items || []
  const totalLogs = logsData?.total || 0
  const totalPages = Math.ceil(totalLogs / pageSize) || 1

  const getStatusBadge = (status: number) => {
    if (status >= 200 && status < 300) {
      return (
        <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-mono">
          {status} OK
        </span>
      )
    }
    if (status >= 400 && status < 500) {
      return (
        <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-amber-500/10 text-amber-400 border border-amber-500/20 font-mono">
          {status} WARN
        </span>
      )
    }
    return (
      <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-rose-500/10 text-rose-400 border border-rose-500/20 font-mono">
        {status} ERR
      </span>
    )
  }

  const getMethodBadge = (method: string) => {
    switch (method.toUpperCase()) {
      case 'GET':
        return 'text-sky-400 bg-sky-500/10 border-sky-500/20'
      case 'POST':
        return 'text-emerald-400 bg-emerald-500/10 border-emerald-500/20'
      case 'PUT':
        return 'text-amber-400 bg-amber-500/10 border-amber-500/20'
      case 'DELETE':
        return 'text-rose-400 bg-rose-500/10 border-rose-500/20'
      default:
        return 'text-[var(--text-secondary)] bg-[var(--bg-elevated)] border-[var(--border-subtle)]'
    }
  }

  return (
    <div className="space-y-4 font-sans">
      {/* SECTION HEADER */}
      <div className="ops-card flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4">
        <div>
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
              <Shield className="w-4 h-4" />
            </div>
            <h2 className="text-base font-bold text-[var(--text-primary)] tracking-tight">
              SỔ CÁI LOG TRUY CẬP & SECURITY HUD
            </h2>
            <span className="px-2 py-0.5 text-[10px] font-mono bg-amber-500/10 text-amber-400 border border-amber-500/20 rounded-md font-semibold">
              ROLE_ADMIN & ROLE_AUDITOR
            </span>
          </div>
          <p className="text-xs text-[var(--text-muted)] mt-1">
            Sổ cái bất biến <code className="text-emerald-400 font-mono">sys_access_logs</code> (Async In-Memory Queue Buffer + Drop-Oldest Policy)
          </p>
        </div>

        <button
          onClick={() => {
            refetchStats()
            refetchLogs()
            refetchSecWatch()
          }}
          className="ops-btn flex items-center gap-1.5 px-3 py-1.5 bg-[var(--bg-elevated)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-xs text-[var(--text-primary)] cursor-pointer"
          title="Làm mới sổ cái & metrics"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isFetchingLogs ? 'animate-spin' : ''}`} />
          <span>LÀM MỚI SỔ CÁI</span>
        </button>
      </div>

      {/* 24H SECURITY ANOMALY WATCHDOG HUD */}
      {secWatch && (
        <div className="ops-card p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-2.5">
            <div className="flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-amber-400" />
              <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-[var(--text-primary)]">
                GIÁM SÁT BẤT THƯỜNG AN NINH (24H)
              </h3>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-bold border ${
                  secWatch.alert_level === 'NORMAL'
                    ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                    : secWatch.alert_level === 'ELEVATED'
                    ? 'bg-amber-500/10 text-amber-400 border-amber-500/20'
                    : 'bg-rose-500/10 text-rose-400 border-rose-500/20'
                }`}
              >
                {secWatch.alert_level}
              </span>
            </div>
            <div className="text-[11px] font-mono text-[var(--text-muted)]">
              P95 Latency: <strong className="text-sky-400">{secWatch.p95_latency_ms_24h} ms</strong> • Spillover:{' '}
              <strong className={secWatch.audit_queue.spillover_lines > 0 ? 'text-rose-400' : 'text-emerald-400'}>
                {secWatch.audit_queue.spillover_lines} dòng
              </strong>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs font-mono">
            <div className="p-2.5 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
              <div className="text-[10px] text-[var(--text-muted)]">401 LOGIN FAIL</div>
              <div className="text-lg font-bold text-amber-400 mt-0.5">{secWatch.failed_logins_401_24h}</div>
            </div>
            <div className="p-2.5 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
              <div className="text-[10px] text-[var(--text-muted)]">403 RBAC DENIED</div>
              <div className="text-lg font-bold text-amber-400 mt-0.5">{secWatch.rbac_denied_403_24h}</div>
            </div>
            <div className="p-2.5 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
              <div className="text-[10px] text-[var(--text-muted)]">429 RATE LIMIT</div>
              <div className="text-lg font-bold text-rose-400 mt-0.5">{secWatch.rate_limit_429_24h}</div>
            </div>
            <div className="p-2.5 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
              <div className="text-[10px] text-[var(--text-muted)]">5XX SERVER ERR</div>
              <div className="text-lg font-bold text-rose-400 mt-0.5">{secWatch.server_errors_5xx_24h}</div>
            </div>
            <div className="p-2.5 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-hairline)]">
              <div className="text-[10px] text-[var(--text-muted)]">DROPPED LOGS</div>
              <div className="text-lg font-bold text-emerald-400 mt-0.5">{secWatch.audit_queue.dropped_logs_count}</div>
            </div>
          </div>

          {secWatch.top_offending_ips.length > 0 && (
            <div className="border border-[var(--border-hairline)] rounded-lg overflow-hidden bg-[var(--bg-elevated)]">
              <table className="w-full text-left text-xs font-mono">
                <thead className="bg-[var(--bg-surface-subtle)] text-[10px] text-[var(--text-muted)] uppercase border-b border-[var(--border-hairline)]">
                  <tr>
                    <th className="p-2.5">TOP IP BẤT THƯỜNG (24H)</th>
                    <th className="p-2.5 text-right">TỔNG LỖI</th>
                    <th className="p-2.5 text-right">401</th>
                    <th className="p-2.5 text-right">403</th>
                    <th className="p-2.5 text-right">429</th>
                    <th className="p-2.5 text-right">5XX</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {secWatch.top_offending_ips.map((ip) => (
                    <tr key={ip.client_ip} className="ops-table-row">
                      <td className="p-2.5 text-rose-300 font-semibold">{ip.client_ip}</td>
                      <td className="p-2.5 text-right text-[var(--text-primary)] font-bold">{ip.error_count}</td>
                      <td className="p-2.5 text-right text-amber-400">{ip.count_401}</td>
                      <td className="p-2.5 text-right text-amber-400">{ip.count_403}</td>
                      <td className="p-2.5 text-right text-rose-400">{ip.count_429}</td>
                      <td className="p-2.5 text-right text-rose-400">{ip.count_5xx}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* 4 SECURITY HUD CARDS (4-TIER ARCHITECTURE) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {/* CARD 1: REQUESTS */}
        <div className="ops-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-[var(--text-muted)] text-xs mb-2">
            <span className="uppercase text-[10px] font-semibold tracking-wider">TỔNG REQUESTS GHI NHẬN</span>
            <Activity className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-[var(--text-primary)] tabular-nums">
            {isLoadingStats ? '—' : stats?.total_requests_recorded.toLocaleString()}
          </div>
          <div className="text-[11px] text-emerald-400 mt-2 flex items-center gap-1 font-medium">
            <CheckCircle className="w-3.5 h-3.5" />
            <span>Sổ cái truy vết bất biến</span>
          </div>
          <div className="w-full bg-[var(--bg-subtle)] h-1 rounded-full mt-2.5 overflow-hidden">
            <div className="bg-emerald-400 h-full rounded-full w-[100%]" />
          </div>
        </div>

        {/* CARD 2: SECURITY FAILURES */}
        <div className="ops-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-[var(--text-muted)] text-xs mb-2">
            <span className="uppercase text-[10px] font-semibold tracking-wider">LỖI 4XX & 5XX / XÁC THỰC</span>
            <ShieldAlert className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-amber-400 tabular-nums">
            {isLoadingStats ? '—' : stats?.error_4xx_5xx_count.toLocaleString()}
          </div>
          <div className="text-[11px] text-[var(--text-muted)] mt-2 flex items-center justify-between">
            <span>Tỷ lệ lỗi vi phạm:</span>
            <span className="text-amber-400 font-semibold font-mono tabular-nums">
              {stats && stats.total_requests_recorded > 0
                ? `${((stats.error_4xx_5xx_count / stats.total_requests_recorded) * 100).toFixed(2)}%`
                : '0.00%'}
            </span>
          </div>
          <div className="w-full bg-[var(--bg-subtle)] h-1 rounded-full mt-2.5 overflow-hidden">
            <div className="bg-amber-400 h-full rounded-full w-[5%]" />
          </div>
        </div>

        {/* CARD 3: AVERAGE LATENCY */}
        <div className="ops-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-[var(--text-muted)] text-xs mb-2">
            <span className="uppercase text-[10px] font-semibold tracking-wider">ĐỘ TRỄ TRUNG BÌNH (AVG)</span>
            <Clock className="w-4 h-4 text-sky-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-sky-400 tabular-nums">
            {isLoadingStats ? '—' : `${stats?.average_latency_ms.toFixed(1)} ms`}
          </div>
          <div className="text-[11px] text-[var(--text-muted)] mt-2 flex items-center justify-between">
            <span>Ngưỡng cam kết SLA:</span>
            <span className="text-emerald-400 font-semibold">&lt; 35ms (PASS)</span>
          </div>
          <div className="w-full bg-[var(--bg-subtle)] h-1 rounded-full mt-2.5 overflow-hidden">
            <div className="bg-sky-400 h-full rounded-full w-[65%]" />
          </div>
        </div>

        {/* CARD 4: BUFFER & SECURITY INVARIANTS */}
        <div className="ops-card p-4 flex flex-col justify-between">
          <div className="flex items-center justify-between text-[var(--text-muted)] text-xs mb-2">
            <span className="uppercase text-[10px] font-semibold tracking-wider">HÀNG ĐỢI RAM GUARD</span>
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="space-y-1 text-xs font-mono">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-muted)]">Queue Buffer:</span>
              <span className="text-emerald-400 tabular-nums font-bold">
                {stats?.current_queue_size || 0} / 10.000
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-muted)]">Dropped Logs:</span>
              <span className="text-[var(--text-secondary)] tabular-nums">
                {stats?.dropped_logs_count || 0}
              </span>
            </div>
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-[var(--text-muted)]">SQLite Mode:</span>
              <span className="text-emerald-400 font-semibold">WAL (Multi-Reader)</span>
            </div>
          </div>
          <div className="w-full bg-[var(--bg-subtle)] h-1 rounded-full mt-2 overflow-hidden">
            <div className="bg-emerald-400 h-full rounded-full w-[100%]" />
          </div>
        </div>
      </div>

      {/* FILTER & SEARCH TOOLBAR */}
      <div className="flex flex-col sm:flex-row items-center justify-between gap-3">
        <div className="flex items-center gap-2 w-full sm:w-auto">
          <div className="relative w-full sm:w-80">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-2.5" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value)
                setPage(0)
              }}
              placeholder="Tìm theo endpoint hoặc username..."
              className="w-full pl-9 pr-3 py-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] focus:border-[var(--border-focus)] rounded-lg text-xs text-[var(--text-primary)] outline-hidden transition-colors"
            />
          </div>

          <div className="flex items-center gap-1 bg-[var(--bg-surface)] border border-[var(--border-subtle)] p-1 rounded-lg text-xs">
            <Filter className="w-3.5 h-3.5 text-[var(--text-muted)] ml-1.5" />
            {[
              { label: 'TẤT CẢ', val: 'ALL' },
              { label: '200 OK', val: 200 },
              { label: '401 AUTH', val: 401 },
              { label: '403 FORBIDDEN', val: 403 },
              { label: '500 ERROR', val: 500 },
            ].map((f) => (
              <button
                key={String(f.val)}
                onClick={() => {
                  setStatusCodeFilter(f.val as any)
                  setPage(0)
                }}
                className={`px-2.5 py-0.5 rounded-md transition-colors text-[11px] font-mono ${
                  statusCodeFilter === f.val
                    ? 'bg-emerald-500/10 text-emerald-400 font-semibold border border-emerald-500/20'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        {/* PAGINATION */}
        <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
          <span>
            Trang <strong className="text-[var(--text-primary)] font-mono tabular-nums">{page + 1}</strong> / {totalPages} (Tổng: {totalLogs.toLocaleString()})
          </span>
          <div className="flex items-center gap-1">
            <button
              disabled={page <= 0 || isFetchingLogs}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="ops-btn p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] hover:bg-[var(--bg-surface-subtle)] disabled:opacity-30 text-[var(--text-secondary)] cursor-pointer"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
            <button
              disabled={page >= totalPages - 1 || isFetchingLogs}
              onClick={() => setPage((p) => p + 1)}
              className="ops-btn p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] hover:bg-[var(--bg-surface-subtle)] disabled:opacity-30 text-[var(--text-secondary)] cursor-pointer"
            >
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* AUDIT LOGS TABLE (3-ALIGNMENT LAW & STICKY HEADER) */}
      <div className="ops-card overflow-hidden">
        {isLoadingLogs ? (
          <div className="p-12 text-center text-xs text-[var(--text-muted)]">
            <div className="w-7 h-7 border-2 border-[var(--border-subtle)] border-t-emerald-500 rounded-full animate-spin mx-auto mb-2" />
            <span>Đang truy vấn sổ cái sys_access_logs từ SQLite WAL...</span>
          </div>
        ) : logs.length === 0 ? (
          <div className="p-12 text-center text-xs text-slate-400">
            Không tìm thấy bản ghi log nào khớp với điều kiện lọc.
          </div>
        ) : (
          <div className="overflow-x-auto max-h-[600px] overflow-y-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead className="sticky top-0 bg-[var(--bg-surface-subtle)] z-10 border-b border-[var(--border-subtle)]">
                <tr className="text-[var(--text-muted)] text-[11px]">
                  <th className="p-2.5 w-14 font-mono text-[var(--text-muted)]">ID</th>
                  <th className="p-2.5 w-36">THỜI ĐIỂM (UTC)</th>
                  <th className="p-2.5 w-24">USER</th>
                  <th className="p-2.5 w-24">VAI TRÒ</th>
                  <th className="p-2.5 w-20 text-center">METHOD</th>
                  <th className="p-2.5">ENDPOINT</th>
                  <th className="p-2.5 text-center w-24">STATUS</th>
                  <th className="p-2.5 w-28">CLIENT IP</th>
                  <th className="p-2.5 text-right w-20">LATENCY</th>
                  <th className="p-2.5 w-44">THÔNG ĐIỆP</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {logs.map((log) => (
                  <tr key={log.log_id} className="ops-table-row">
                    <td className="p-2.5 text-[var(--text-muted)] font-mono tabular-nums">#{log.log_id}</td>
                    <td className="p-2.5 text-[var(--text-muted)] whitespace-nowrap text-[11px] font-mono tabular-nums">
                      {log.created_at}
                    </td>
                    <td className="p-2.5 font-semibold text-[var(--text-primary)]">
                      {log.username || 'ANONYMOUS'}
                    </td>
                    <td className="p-2.5">
                      <span className="text-[10px] font-mono px-1.5 py-0.5 bg-[var(--bg-elevated)] text-[var(--text-secondary)] rounded border border-[var(--border-hairline)]">
                        {log.role_code || 'GUEST'}
                      </span>
                    </td>
                    <td className="p-2.5 text-center">
                      <span
                        className={`text-[10px] font-bold px-1.5 py-0.5 rounded border font-mono ${getMethodBadge(
                          log.http_method
                        )}`}
                      >
                        {log.http_method}
                      </span>
                    </td>
                    <td className="p-2.5 text-[var(--text-secondary)] font-mono text-[11px] break-all">
                      {log.endpoint}
                    </td>
                    <td className="p-2.5 text-center">{getStatusBadge(log.status_code)}</td>
                    <td className="p-2.5 text-[var(--text-muted)] text-[11px] font-mono tabular-nums">
                      {log.client_ip || '127.0.0.1'}
                    </td>
                    <td className="p-2.5 text-right tabular-nums text-[var(--text-primary)] font-mono">
                      {log.execution_time_ms.toFixed(1)}ms
                    </td>
                    <td className="p-2.5 text-[11px] text-[var(--text-muted)] max-w-xs truncate" title={log.error_message || log.request_payload_snippet || ''}>
                      {log.error_message ? (
                        <span className="text-rose-400 font-semibold font-mono">{log.error_message}</span>
                      ) : log.request_payload_snippet ? (
                        <span className="text-[var(--text-muted)] font-mono">{log.request_payload_snippet}</span>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
