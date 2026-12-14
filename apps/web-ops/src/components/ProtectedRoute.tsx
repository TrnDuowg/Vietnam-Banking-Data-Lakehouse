import React from 'react'
import { Lock, ShieldAlert, Terminal } from 'lucide-react'
import { useAuthStore } from '../stores/authStore'
import type { UserRole } from '../api/types'

interface ProtectedRouteProps {
  children: React.ReactNode
  allowedRoles?: UserRole[]
  onNavigateLogin?: () => void
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({
  children,
  allowedRoles,
  onNavigateLogin,
}) => {
  const { isAuthenticated, isLoading, user, hasAnyRole } = useAuthStore()

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[var(--bg-canvas)] flex flex-col items-center justify-center p-6 text-[var(--text-muted)]">
        <div className="w-10 h-10 border-2 border-[var(--border-subtle)] border-t-emerald-500 rounded-full animate-spin mb-4" />
        <div className="font-mono text-xs tracking-widest text-[var(--accent-emerald)] uppercase flex items-center gap-2">
          <Terminal className="w-4 h-4 animate-pulse" />
          <span>ĐANG KHỞI TẠO PHIÊN BẢO MẬT...</span>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return (
      <div className="min-h-screen bg-[var(--bg-canvas)] flex flex-col items-center justify-center p-6">
        <div className="ops-card max-w-md w-full p-6 text-center shadow-2xl">
          <div className="w-12 h-12 rounded-full bg-rose-500/12 border border-rose-500/30 flex items-center justify-center mx-auto mb-4 text-[var(--accent-rose)]">
            <Lock className="w-6 h-6" />
          </div>
          <h2 className="text-lg font-bold text-[var(--text-primary)] font-mono tracking-wide uppercase">
            YÊU CẦU XÁC THỰC
          </h2>
          <p className="text-xs text-[var(--text-muted)] mt-2 mb-6">
            Hệ thống yêu cầu JWT Bearer Token để truy cập Hệ thống 2 (:5174).
          </p>
          <button
            type="button"
            onClick={() => {
              if (onNavigateLogin) {
                onNavigateLogin()
              } else {
                window.location.href = '/login'
              }
            }}
            className="ops-btn w-full py-2.5 px-4 bg-emerald-600 hover:bg-emerald-500 text-white font-mono font-bold text-xs uppercase tracking-wider flex items-center justify-center gap-2 cursor-pointer"
          >
            <Terminal className="w-4 h-4" />
            <span>ĐĂNG NHẬP CONSOLE</span>
          </button>
        </div>
      </div>
    )
  }

  if (allowedRoles && allowedRoles.length > 0 && !hasAnyRole(allowedRoles)) {
    return (
      <div className="p-8 max-w-4xl mx-auto">
        <div className="ops-card border-amber-500/35 p-6">
          <div className="flex items-start gap-4">
            <div className="p-3 bg-amber-500/12 border border-amber-500/30 rounded-xl text-[var(--accent-amber)]">
              <ShieldAlert className="w-7 h-7" />
            </div>
            <div className="flex-1">
              <div className="flex items-center gap-3">
                <span className="px-2 py-0.5 text-[10px] font-mono font-bold bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/30 rounded">
                  403 FORBIDDEN
                </span>
                <h3 className="text-base font-bold text-[var(--text-primary)] font-mono">
                  TRUY CẬP BỊ TỪ CHỐI — GIỚI HẠN VAI TRÒ RBAC
                </h3>
              </div>
              <p className="text-xs text-[var(--text-secondary)] mt-2 leading-relaxed">
                Tài khoản <span className="font-mono text-[var(--accent-emerald)] font-semibold">{user?.username}</span> với vai trò hiện tại{' '}
                <span className="font-mono text-[var(--text-muted)]">[{user?.roles.join(', ') || 'NONE'}]</span> không đủ quyền truy cập phân hệ này.
              </p>
              <div className="mt-4 pt-3 border-t border-[var(--border-hairline)] flex items-center justify-between text-xs text-[var(--text-muted)] font-mono">
                <span>Vai trò yêu cầu: {allowedRoles.join(' | ')}</span>
                <span>Separation of Duties Policy</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    )
  }

  return <>{children}</>
}
