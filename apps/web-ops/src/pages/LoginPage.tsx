import React, { useState } from 'react'
import { AlertCircle, KeyRound, Lock, ShieldCheck, User, Zap } from 'lucide-react'
import { opsApi } from '../api/opsApi'
import { useAuthStore } from '../stores/authStore'
import { ThemeToggleButton } from '../components/ThemeToggleButton'
import type { UserRole } from '../api/types'

interface LoginPageProps {
  onSuccess?: () => void
}

const DEV_PRESET_ACCOUNTS = import.meta.env.DEV
  ? [
      {
        username: 'admin',
        password: 'LakehouseAdmin@2026',
        role: 'ROLE_ADMIN' as UserRole,
        title: 'Quản Trị Viên (Full Access)',
        badgeColor: 'text-rose-700 dark:text-rose-300 bg-rose-500/12 border-rose-500/30',
      },
      {
        username: 'dataeng',
        password: 'DataEngineer@2026',
        role: 'ROLE_DATA_ENGINEER' as UserRole,
        title: 'Kỹ Sư Dữ Liệu (Pipeline & MDM)',
        badgeColor: 'text-sky-700 dark:text-sky-300 bg-sky-500/12 border-sky-500/30',
      },
      {
        username: 'auditor',
        password: 'SecurityAuditor@2026',
        role: 'ROLE_AUDITOR' as UserRole,
        title: 'Kiểm Toán Viên (Audit & SHA)',
        badgeColor: 'text-amber-800 dark:text-amber-300 bg-amber-500/12 border-amber-500/30',
      },
      {
        username: 'viewer',
        password: 'GuestViewer@2026',
        role: 'ROLE_VIEWER' as UserRole,
        title: 'Người Xem Khách (Read-Only)',
        badgeColor: 'text-emerald-700 dark:text-emerald-300 bg-emerald-500/12 border-emerald-500/30',
      },
    ]
  : []

export const LoginPage: React.FC<LoginPageProps> = ({ onSuccess }) => {
  const { login } = useAuthStore()
  const [username, setUsername] = useState(import.meta.env.DEV ? 'admin' : '')
  const [password, setPassword] = useState(import.meta.env.DEV ? 'LakehouseAdmin@2026' : '')
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!username.trim() || !password) {
      setErrorMsg('Vui lòng nhập đầy đủ Username và Mật khẩu.')
      return
    }

    try {
      setIsSubmitting(true)
      setErrorMsg(null)
      const tokenResp = await opsApi.login({ username: username.trim(), password })
      login(tokenResp.access_token, tokenResp.user)
      if (onSuccess) {
        onSuccess()
      } else {
        window.location.href = '/mdm'
      }
    } catch (err: any) {
      const detail = err.response?.data?.detail || err.message || 'Xác thực không thành công.'
      setErrorMsg(detail)
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col justify-center items-center p-4 relative overflow-hidden font-sans">
      <div className="ops-card relative w-full max-w-md overflow-hidden z-10 shadow-2xl">
        <div className="bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] px-4 py-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-rose-500/80" />
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500/80" />
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500/80" />
            <span className="text-xs font-mono text-[var(--text-muted)] font-semibold ml-1">
              banking-ops-portal
            </span>
          </div>
          <ThemeToggleButton />
        </div>

        <div className="p-6">
          <div className="text-center mb-6">
            <div className="w-12 h-12 rounded-xl bg-emerald-500/12 border border-emerald-500/25 flex items-center justify-center text-[var(--accent-emerald)] mx-auto mb-3">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <h2 className="text-base font-bold tracking-tight text-[var(--text-primary)] uppercase font-mono">
              DATAOPS &amp; CONTROL PLANE
            </h2>
            <p className="text-xs text-[var(--text-muted)] mt-1">
              Hệ Thống 2: Quản Trị, Thực Thi Pipeline &amp; Giám Sát An Ninh
            </p>
          </div>

          {errorMsg && (
            <div className="mb-4 p-3 bg-rose-500/12 border border-rose-500/30 rounded-lg flex items-start gap-2.5 text-xs text-rose-800 dark:text-rose-300">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="leading-relaxed">{errorMsg}</div>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="text-xs font-medium text-[var(--text-secondary)] mb-1.5 flex items-center gap-1.5">
                <User className="w-3.5 h-3.5 text-[var(--text-muted)]" />
                <span>Tên đăng nhập (Username)</span>
              </label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full px-3 py-2 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-emerald-500 rounded-lg text-sm text-[var(--text-primary)] font-mono outline-hidden"
                placeholder="admin, dataeng, auditor, viewer"
                autoComplete="username"
                required
              />
            </div>

            <div>
              <label className="text-xs font-medium text-[var(--text-secondary)] mb-1.5 flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5 text-[var(--text-muted)]" />
                <span>Mật khẩu bảo mật</span>
              </label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3 py-2 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-emerald-500 rounded-lg text-sm text-[var(--text-primary)] font-mono outline-hidden"
                placeholder="••••••••••••"
                autoComplete="current-password"
                required
              />
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="ops-btn w-full py-2.5 px-4 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs flex items-center justify-center gap-2 shadow-sm disabled:opacity-50 cursor-pointer"
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>{isSubmitting ? 'ĐANG XÁC THỰC...' : 'ĐĂNG NHẬP CONSOLE'}</span>
            </button>
          </form>

          {import.meta.env.DEV && DEV_PRESET_ACCOUNTS.length > 0 && (
            <div className="mt-6 pt-5 border-t border-[var(--border-hairline)]">
              <div className="flex items-center gap-1 text-[11px] text-[var(--text-muted)] mb-2.5 font-medium">
                <Zap className="w-3 h-3 text-[var(--accent-amber)]" />
                <span>Tài khoản kiểm thử nhanh (Dev Only):</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                {DEV_PRESET_ACCOUNTS.map((acc) => (
                  <button
                    key={acc.username}
                    type="button"
                    onClick={() => {
                      setUsername(acc.username)
                      setPassword(acc.password)
                      setErrorMsg(null)
                    }}
                    className={`ops-btn p-2 border text-left cursor-pointer ${
                      username === acc.username
                        ? `${acc.badgeColor} ring-1 ring-emerald-500/30`
                        : 'border-[var(--border-hairline)] bg-[var(--bg-elevated)] hover:bg-[var(--bg-subtle)] text-[var(--text-secondary)]'
                    }`}
                  >
                    <div className="font-mono text-xs font-bold text-[var(--text-primary)]">{acc.username}</div>
                    <div className="text-[10px] text-[var(--text-muted)] truncate mt-0.5">{acc.title}</div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="bg-[var(--bg-elevated)] border-t border-[var(--border-hairline)] px-4 py-2.5 text-center text-[11px] text-[var(--text-muted)] font-mono">
          Single Source of Truth: SQLite WAL Auth DB • Token TTL 60m
        </div>
      </div>
    </div>
  )
}
