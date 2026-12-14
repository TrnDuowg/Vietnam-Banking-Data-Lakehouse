import React from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  BookOpen,
  Database,
  ExternalLink,
  LogOut,
  Server,
  Shield,
  ShieldAlert,
  Terminal,
  User as UserIcon,
  Users,
} from 'lucide-react'
import { useAuthStore } from '../stores/authStore'
import { opsApi } from '../api/opsApi'
import { ThemeToggleButton } from './ThemeToggleButton'

export type NavTabId = 'users' | 'mdm' | 'audit' | 'catalog' | 'pipeline'

interface LayoutProps {
  activeTab: NavTabId
  onTabChange: (tab: NavTabId) => void
  children: React.ReactNode
}

export const Layout: React.FC<LayoutProps> = ({ activeTab, onTabChange, children }) => {
  const { user, logout, isAdmin, hasAnyRole } = useAuthStore()
  const canViewSecurityWatch = hasAnyRole(['ROLE_ADMIN', 'ROLE_AUDITOR'])

  const visiblePoll = (ms: number) => () =>
    typeof document !== 'undefined' && document.visibilityState === 'hidden' ? false : ms

  const { data: stats } = useQuery({
    queryKey: ['ops', 'audit', 'stats'],
    queryFn: opsApi.getAuditStats,
    enabled: canViewSecurityWatch,
    refetchInterval: visiblePoll(30000),
  })

  const { data: slaData } = useQuery({
    queryKey: ['ops', 'monitoring', 'sla-freshness'],
    queryFn: () => opsApi.getSlaFreshness(false),
    enabled: Boolean(user),
    refetchInterval: visiblePoll(30000),
  })

  const { data: secData } = useQuery({
    queryKey: ['ops', 'monitoring', 'security-watch'],
    queryFn: () => opsApi.getSecurityWatch(24),
    enabled: canViewSecurityWatch,
    refetchInterval: visiblePoll(30000),
  })

  const { data: execStatus } = useQuery({
    queryKey: ['ops', 'execution', 'status'],
    queryFn: opsApi.getExecutionStatus,
    enabled: Boolean(user),
    refetchInterval: visiblePoll(30000),
  })

  const terminalUrl = (import.meta.env.VITE_TERMINAL_URL || '/').trim()

  const navItems: { id: NavTabId; label: string; icon: React.ComponentType<{ className?: string }>; adminOnly?: boolean }[] = [
    { id: 'users', label: '1. Phân quyền RBAC', icon: Users, adminOnly: true },
    { id: 'mdm', label: '2. Dữ liệu chủ MDM', icon: Database },
    { id: 'audit', label: '3. Nhật ký Audit', icon: Shield },
    { id: 'catalog', label: '4. Danh mục & Phả hệ', icon: BookOpen },
    { id: 'pipeline', label: '5. Vận hành & Thực thi', icon: Activity },
  ]

  const getRoleBadgeColor = (role: string) => {
    switch (role) {
      case 'ROLE_ADMIN':
        return 'bg-rose-500/12 text-rose-700 dark:text-rose-300 border-rose-500/25'
      case 'ROLE_DATA_ENGINEER':
        return 'bg-sky-500/12 text-sky-700 dark:text-sky-300 border-sky-500/25'
      case 'ROLE_AUDITOR':
        return 'bg-amber-500/12 text-amber-800 dark:text-amber-300 border-amber-500/25'
      default:
        return 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/25'
    }
  }

  const afOnline = Boolean(execStatus?.airflow_status?.online)

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col font-sans selection:bg-emerald-500/20">
      {/* TOP STATUS RIBBON */}
      <div className="bg-[var(--bg-ribbon)] border-b border-[var(--border-hairline)] px-4 md:px-8 py-1.5 flex items-center justify-between text-[11px] text-[var(--text-muted)] font-sans">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span className="text-[var(--accent-emerald)] font-semibold tracking-wide">SYSTEM 2 CONTROL PLANE</span>
          </div>
          <span className="opacity-30">|</span>
          <span>
            PLANE: <strong className="text-[var(--text-primary)] font-mono">DATAOPS</strong>
          </span>
          <span className="opacity-30 hidden sm:inline">|</span>
          <span className="hidden sm:inline-flex items-center gap-1 font-mono">
            <Server className="w-3 h-3" aria-hidden="true" />
            Airflow:
            <strong className={afOnline ? 'text-[var(--accent-emerald)]' : 'text-[var(--accent-amber)]'}>
              {execStatus?.airflow_status?.status || '...'}
            </strong>
          </span>
        </div>

        <div className="flex items-center gap-3">
          <a
            href={terminalUrl}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-1 text-[var(--text-secondary)] hover:text-[var(--accent-emerald)] transition-colors"
            title="Mở Cổng Phân Tích Nghiệp Vụ System 1"
          >
            <span>Mở Quant BI Terminal</span>
            <ExternalLink className="w-3 h-3" />
          </a>
          <span className="opacity-30">|</span>
          <span className="font-mono text-[var(--text-muted)]">SPEC_23 • v2.0</span>
        </div>
      </div>

      {/* MAIN COCKPIT HEADER */}
      <header className="bg-[var(--bg-header)] backdrop-blur-md border-b border-[var(--border-hairline)] sticky top-0 z-30 shadow-xs">
        <div className="max-w-[1600px] mx-auto px-4 md:px-8 py-2.5 flex items-center justify-between gap-4">
          {/* LOGO & TITLE */}
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/12 border border-emerald-500/25 flex items-center justify-center text-[var(--accent-emerald)]">
              <Terminal className="w-4 h-4" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-sm font-bold tracking-tight text-[var(--text-primary)]">
                  BANKING DATA LAKEHOUSE
                </h1>
                <span className="px-1.5 py-0.5 bg-[var(--bg-elevated)] text-[var(--text-secondary)] text-[10px] font-mono font-medium rounded border border-[var(--border-subtle)]">
                  DATAOPS CONSOLE
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">
                Quản Trị Dữ Liệu, Điều Khiển Thực Thi Hybrid &amp; Giám Sát An Ninh
              </p>
            </div>
          </div>

          {/* THEME TOGGLE + USER PROFILE */}
          <div className="flex items-center gap-2.5">
            <ThemeToggleButton />
            {user && (
              <div className="flex items-center gap-3 pl-2.5 border-l border-[var(--border-hairline)]">
                <div className="text-right">
                  <div className="flex items-center justify-end gap-1.5">
                    <UserIcon className="w-3.5 h-3.5 text-[var(--text-muted)]" />
                    <span className="text-xs font-semibold text-[var(--text-primary)]">
                      {user.username}
                    </span>
                  </div>
                  <div className="flex items-center justify-end gap-1 mt-0.5">
                    {user.roles.map((r) => (
                      <span
                        key={r}
                        className={`text-[9px] font-mono px-1.5 py-0.2 rounded border ${getRoleBadgeColor(r)}`}
                      >
                        {r.replace('ROLE_', '')}
                      </span>
                    ))}
                  </div>
                </div>

                <button
                  type="button"
                  onClick={logout}
                  aria-label="Đăng xuất khỏi Ops Console"
                  className="ops-btn p-1.5 bg-[var(--bg-elevated)] hover:bg-rose-500/12 border border-[var(--border-subtle)] hover:border-rose-500/35 text-[var(--text-muted)] hover:text-[var(--accent-rose)] cursor-pointer"
                  title="Đăng xuất"
                >
                  <LogOut className="w-4 h-4" />
                </button>
              </div>
            )}
          </div>
        </div>

        {/* NAVIGATION TABS BAR */}
        <div className="border-t border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]/70">
          <div className="max-w-[1600px] mx-auto px-4 md:px-8 flex items-center gap-1 overflow-x-auto py-1">
            {navItems.map((item) => {
              const Icon = item.icon
              const isActive = activeTab === item.id
              const isRestricted = item.adminOnly && !isAdmin()

              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onTabChange(item.id)}
                  className={`ops-btn flex items-center gap-2 px-3 py-1.5 text-xs font-medium whitespace-nowrap cursor-pointer ${
                    isActive
                      ? 'bg-emerald-500/12 text-[var(--accent-emerald)] border border-emerald-500/30 font-semibold shadow-xs'
                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-elevated)] border border-transparent'
                  }`}
                >
                  <Icon className={`w-3.5 h-3.5 ${isActive ? 'text-[var(--accent-emerald)]' : 'text-[var(--text-muted)]'}`} />
                  <span>{item.label}</span>
                  {item.adminOnly && (
                    <span className="text-[9px] px-1 py-0.2 bg-rose-500/12 text-rose-700 dark:text-rose-300 border border-rose-500/25 rounded font-mono font-medium">
                      ADMIN
                    </span>
                  )}
                  {isRestricted && (
                    <span title="Chỉ Quản trị viên toàn quyền">
                      <ShieldAlert className="w-3 h-3 text-[var(--accent-amber)]" />
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        </div>
      </header>

      {/* GLOBAL HEALTH & SECURITY ALERT BANNER */}
      {(() => {
        const slaBad = slaData && slaData.overall_status !== 'PASS'
        const secBad = secData && secData.alert_level !== 'NORMAL'
        if (!slaBad && !secBad) return null
        const isCritical =
          slaData?.overall_status === 'BREACH' ||
          slaData?.overall_status === 'DEGRADED' ||
          secData?.alert_level === 'CRITICAL'
        const breachTables = (slaData?.tables || [])
          .filter((t) => t.status !== 'PASS')
          .map((t) => `${t.table_name} (${t.status})`)
        return (
          <div
            role="alert"
            className={`border-b px-4 md:px-8 py-2 text-xs flex flex-wrap items-center justify-between gap-2 ${
              isCritical
                ? 'bg-rose-500/15 border-rose-500/35 text-rose-900 dark:text-rose-200'
                : 'bg-amber-500/15 border-amber-500/35 text-amber-900 dark:text-amber-200'
            }`}
          >
            <div className="flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 shrink-0" />
              <span className="font-mono font-bold uppercase">
                {isCritical ? 'CẢNH BÁO NGHIÊM TRỌNG' : 'CẢNH BÁO GIÁM SÁT'}:
              </span>
              {slaBad && (
                <span>
                  SLA Data Lakehouse: <strong>{slaData.overall_status}</strong>
                  {slaData.error_detail
                    ? ` (${slaData.error_detail})`
                    : breachTables.length > 0
                      ? ` — ${breachTables.join(', ')}`
                      : ''}
                </span>
              )}
              {slaBad && secBad && <span className="opacity-50">|</span>}
              {secBad && secData && (
                <span>
                  An ninh 24h: <strong>{secData.alert_level}</strong> (401: {secData.failed_logins_401_24h}, 403:{' '}
                  {secData.rbac_denied_403_24h}, 429: {secData.rate_limit_429_24h}, 5xx: {secData.server_errors_5xx_24h})
                </span>
              )}
            </div>
            <div className="flex items-center gap-2 font-mono text-[11px]">
              {slaBad && (
                <button
                  type="button"
                  onClick={() => onTabChange('pipeline')}
                  className="ops-btn px-2 py-0.5 bg-[var(--bg-surface)]/70 border border-[var(--border-subtle)] cursor-pointer"
                >
                  Kiểm tra SLA
                </button>
              )}
              {secBad && (
                <button
                  type="button"
                  onClick={() => onTabChange('audit')}
                  className="ops-btn px-2 py-0.5 bg-[var(--bg-surface)]/70 border border-[var(--border-subtle)] cursor-pointer"
                >
                  Soi Audit Watchdog
                </button>
              )}
            </div>
          </div>
        )
      })()}

      {/* MAIN VIEWPORT CONTAINER */}
      <main className="max-w-[1600px] mx-auto w-full flex-1 p-4 md:p-6 overflow-x-hidden">
        {children}
      </main>

      {/* TERMINAL STATUS FOOTER */}
      <footer className="bg-[var(--bg-ribbon)] border-t border-[var(--border-hairline)] px-4 md:px-8 py-2.5 flex flex-wrap items-center justify-between text-[11px] text-[var(--text-muted)]">
        <div className="flex items-center gap-4">
          <span>HOST: <span className="text-[var(--text-secondary)] font-mono">{typeof window !== 'undefined' ? window.location.host : 'ops-console'}</span></span>
          <span className="opacity-30">|</span>
          <span>AUTH: <span className="text-[var(--text-secondary)] font-mono">JWT HS256</span></span>
          <span className="opacity-30 hidden sm:inline">|</span>
          <span className="hidden sm:inline">STORAGE: <span className="text-[var(--text-secondary)] font-mono">SQLite WAL + DuckDB ZSTD</span></span>
        </div>
        <div className="flex items-center gap-4">
          <span>ZERO-PLAINTEXT SECRETS: <span className="text-[var(--accent-emerald)] font-semibold">VERIFIED</span></span>
          <span className="opacity-30">|</span>
          <span>
            API LATENCY:{' '}
            <span className="text-[var(--accent-emerald)] font-mono font-semibold tabular-nums">
              {stats ? `${stats.average_latency_ms.toFixed(1)}ms` : 'Read-Only OK'}
            </span>
          </span>
          <span className="opacity-30">|</span>
          <span className="font-mono text-[var(--text-muted)]">SPEC_23 • DUAL PLANE v2.0</span>
        </div>
      </footer>
    </div>
  )
}
