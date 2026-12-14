import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle,
  HelpCircle,
  Key,
  Lock,
  Plus,
  RefreshCw,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Unlock,
  User,
  UserCheck,
  UserPlus,
  Users,
  XCircle,
} from 'lucide-react'
import { opsApi } from '../api/opsApi'
import { useAuthStore } from '../stores/authStore'
import { RbacMatrixModal } from '../components/RbacMatrixModal'
import type { UserInfo, UserRole } from '../api/types'

const AVAILABLE_ROLES: { id: UserRole; name: string; badge: string }[] = [
  { id: 'ROLE_ADMIN', name: 'Quản trị viên (ADMIN)', badge: 'text-rose-700 dark:text-rose-400 bg-rose-500/10 border-rose-500/25' },
  { id: 'ROLE_DATA_ENGINEER', name: 'Kỹ sư Dữ liệu (DE)', badge: 'text-sky-700 dark:text-sky-400 bg-sky-500/10 border-sky-500/25' },
  { id: 'ROLE_AUDITOR', name: 'Kiểm toán viên (AUDITOR)', badge: 'text-amber-700 dark:text-amber-400 bg-amber-500/10 border-amber-500/25' },
  { id: 'ROLE_VIEWER', name: 'Người xem (VIEWER)', badge: 'text-emerald-700 dark:text-emerald-400 bg-emerald-500/10 border-emerald-500/25' },
]

export const UsersPage: React.FC = () => {
  const queryClient = useQueryClient()
  const { user: currentUser } = useAuthStore()

  const [searchTerm, setSearchTerm] = useState('')
  const [roleFilter, setRoleFilter] = useState<'ALL' | UserRole>('ALL')
  const [isMatrixOpen, setIsMatrixOpen] = useState(false)
  const [isCreateOpen, setIsCreateOpen] = useState(false)
  const [editRoleUser, setEditRoleUser] = useState<UserInfo | null>(null)
  const [selectedRoles, setSelectedRoles] = useState<UserRole[]>([])
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionSuccess, setActionSuccess] = useState<string | null>(null)

  // Form State for New User
  const [newUsername, setNewUsername] = useState('')
  const [newFullName, setNewFullName] = useState('')
  const [newEmail, setNewEmail] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newRoles, setNewRoles] = useState<UserRole[]>(['ROLE_VIEWER'])

  // Fetch Users
  const { data: users = [], isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['ops', 'users'],
    queryFn: opsApi.listUsers,
  })

  // Mutation: Update Status
  const statusMutation = useMutation({
    mutationFn: ({ userId, isActive }: { userId: string; isActive: boolean }) =>
      opsApi.updateUserStatus(userId, isActive),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['ops', 'users'] })
      setActionSuccess(`Cập nhật trạng thái người dùng thành công (is_active = ${data.is_active}).`)
      setTimeout(() => setActionSuccess(null), 4000)
    },
    onError: (err: any) => {
      setActionError(err.response?.data?.detail || err.message || 'Lỗi cập nhật trạng thái.')
      setTimeout(() => setActionError(null), 5000)
    },
  })

  // Mutation: Update Roles
  const rolesMutation = useMutation({
    mutationFn: ({ userId, roles }: { userId: string; roles: UserRole[] }) =>
      opsApi.updateUserRoles(userId, roles),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['ops', 'users'] })
      setEditRoleUser(null)
      setActionSuccess('Cập nhật phân quyền vai trò người dùng thành công (TTL Cache Evicted)!')
      setTimeout(() => setActionSuccess(null), 4000)
    },
    onError: (err: any) => {
      setActionError(err.response?.data?.detail || err.message || 'Lỗi cập nhật vai trò.')
      setTimeout(() => setActionError(null), 5000)
    },
  })

  // Mutation: Create User
  const createMutation = useMutation({
    mutationFn: opsApi.createUser,
    onSuccess: (newUser) => {
      queryClient.invalidateQueries({ queryKey: ['ops', 'users'] })
      setIsCreateOpen(false)
      setNewUsername('')
      setNewFullName('')
      setNewEmail('')
      setNewPassword('')
      setNewRoles(['ROLE_VIEWER'])
      setActionSuccess(`Đã tạo thành công tài khoản '${newUser.username}'.`)
      setTimeout(() => setActionSuccess(null), 4000)
    },
    onError: (err: any) => {
      setActionError(err.response?.data?.detail || err.message || 'Lỗi tạo tài khoản mới.')
      setTimeout(() => setActionError(null), 5000)
    },
  })

  // Filtered Users
  const filteredUsers = users.filter((u) => {
    const q = searchTerm.toLowerCase()
    const matchesSearch =
      u.username.toLowerCase().includes(q) ||
      u.full_name.toLowerCase().includes(q) ||
      (u.email && u.email.toLowerCase().includes(q))

    const matchesRole = roleFilter === 'ALL' || u.roles.includes(roleFilter)

    return matchesSearch && matchesRole
  })

  const handleOpenEditRoles = (u: UserInfo) => {
    setEditRoleUser(u)
    setSelectedRoles([...u.roles])
  }

  const handleToggleRoleSelection = (role: UserRole) => {
    if (selectedRoles.includes(role)) {
      if (selectedRoles.length === 1) {
        setActionError('Người dùng bắt buộc phải sở hữu ít nhất 01 vai trò.')
        setTimeout(() => setActionError(null), 3000)
        return
      }
      setSelectedRoles(selectedRoles.filter((r) => r !== role))
    } else {
      setSelectedRoles([...selectedRoles, role])
    }
  }

  const handleToggleNewRole = (role: UserRole) => {
    if (newRoles.includes(role)) {
      if (newRoles.length > 1) {
        setNewRoles(newRoles.filter((r) => r !== role))
      }
    } else {
      setNewRoles([...newRoles, role])
    }
  }

  const handleCreateSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!newUsername.trim() || !newPassword || !newFullName.trim()) {
      setActionError('Vui lòng điền đầy đủ các thông tin bắt buộc.')
      setTimeout(() => setActionError(null), 3000)
      return
    }
    createMutation.mutate({
      username: newUsername.trim(),
      full_name: newFullName.trim(),
      email: newEmail.trim() || undefined,
      password: newPassword,
      role_ids: newRoles,
    })
  }

  const activeCount = users.filter((u) => u.is_active).length
  const lockedCount = users.filter((u) => !u.is_active).length
  const adminCount = users.filter((u) => u.roles.includes('ROLE_ADMIN')).length

  return (
    <div className="space-y-4">
      {/* SECTION HEADER */}
      <div className="ops-card flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-5">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-400">
              <Users className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold text-[var(--text-primary)] uppercase tracking-wide font-mono">
                  PHÂN HỆ 1: QUẢN TRỊ NGƯỜI DÙNG & PHÂN QUYỀN VẬT LÝ RBAC
                </h2>
                <span className="px-2 py-0.5 text-[10px] font-mono font-semibold bg-rose-500/10 text-rose-400 border border-rose-500/20 rounded-full">
                  ROLE_ADMIN ONLY
                </span>
              </div>
              <p className="text-xs text-[var(--text-muted)] mt-1">
                Quản trị bảng vật lý <code className="text-[var(--text-primary)]">sys_users</code> &amp; <code className="text-[var(--text-primary)]">sys_user_roles</code> (Thu hồi quyền tức thì qua TTL Cache Eviction)
              </p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setIsMatrixOpen(true)}
            className="ops-btn flex items-center gap-1.5 px-3 py-1.5 bg-[var(--bg-elevated)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-xs font-medium text-[var(--text-secondary)] cursor-pointer"
          >
            <HelpCircle className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span>Xem Ma Trận RBAC</span>
          </button>
          <button
            onClick={() => setIsCreateOpen(true)}
            className="flex items-center gap-1.5 px-3.5 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-medium text-xs rounded-lg transition-colors shadow-xs"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Thêm Người Dùng</span>
          </button>
        </div>
      </div>

      {/* FEEDBACK BANNERS */}
      {actionSuccess && (
        <div className="p-3.5 bg-emerald-500/10 border border-emerald-500/30 rounded-lg flex items-center gap-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          <CheckCircle className="w-4 h-4 text-emerald-400 shrink-0" />
          <span>{actionSuccess}</span>
        </div>
      )}

      {actionError && (
        <div className="p-3.5 bg-rose-500/10 border border-rose-500/30 rounded-lg flex items-center gap-2.5 text-xs text-rose-700 dark:text-rose-300">
          <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{actionError}</span>
        </div>
      )}

      {/* 4-TIER KPI CARDS */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="ops-card p-4">
          <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">TỔNG TÀI KHOẢN</div>
          <div className="text-2xl font-bold font-mono text-[var(--text-primary)] tabular-nums mt-1">{users.length}</div>
          <div className="text-[11px] text-[var(--text-muted)] mt-0.5">Bảng vật lý sys_users</div>
        </div>
        <div className="ops-card p-4">
          <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">ĐANG HOẠT ĐỘNG</div>
          <div className="text-2xl font-bold font-mono text-emerald-400 tabular-nums mt-1">{activeCount}</div>
          <div className="text-[11px] text-[var(--text-muted)] mt-0.5">is_active = true</div>
        </div>
        <div className="ops-card p-4">
          <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">ĐÃ KHÓA / TƯỚC QUYỀN</div>
          <div className="text-2xl font-bold font-mono text-rose-400 tabular-nums mt-1">{lockedCount}</div>
          <div className="text-[11px] text-[var(--text-muted)] mt-0.5">Quyền truy cập bị vô hiệu</div>
        </div>
        <div className="ops-card p-4">
          <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">QUẢN TRỊ VIÊN (ADMIN)</div>
          <div className="text-2xl font-bold font-mono text-amber-400 tabular-nums mt-1">{adminCount}</div>
          <div className="text-[11px] text-[var(--text-muted)] mt-0.5">Sở hữu ROLE_ADMIN</div>
        </div>
      </div>

      {/* TOOLBAR & ROLE FILTER PILLS */}
      <div className="ops-card p-3 flex flex-col sm:flex-row items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 w-full sm:w-auto">
          <span className="text-xs text-[var(--text-muted)] mr-1 hidden sm:inline">Lọc vai trò:</span>
          {(['ALL', 'ROLE_ADMIN', 'ROLE_DATA_ENGINEER', 'ROLE_AUDITOR', 'ROLE_VIEWER'] as const).map((r) => {
            const label = r === 'ALL' ? 'TẤT CẢ' : r.replace('ROLE_', '')
            const isSelected = roleFilter === r
            return (
              <button
                key={r}
                onClick={() => setRoleFilter(r)}
                className={`px-3 py-1 rounded-lg text-xs font-mono transition-colors ${
                  isSelected
                    ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold'
                    : 'bg-[var(--bg-elevated)] text-[var(--text-muted)] hover:text-[var(--text-primary)] border border-transparent'
                }`}
              >
                {label}
              </button>
            )
          })}
        </div>

        <div className="flex items-center gap-2 w-full sm:w-auto">
          <div className="relative w-full sm:w-64">
            <Search className="w-4 h-4 text-[var(--text-muted)] absolute left-3 top-2.5" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Tìm theo username, họ tên..."
              className="w-full pl-9 pr-3 py-1.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-[var(--border-focus)] rounded-lg text-xs text-[var(--text-primary)] outline-hidden transition-colors"
            />
          </div>

          <button
            onClick={() => refetch()}
            className="ops-btn p-2 bg-[var(--bg-elevated)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
            title="Làm mới danh sách"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isFetching ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* USERS TABLE */}
      <div className="ops-card overflow-hidden">
        {isLoading ? (
          <div className="p-12 text-center text-xs font-mono text-[var(--text-muted)]">
            <div className="w-8 h-8 border-2 border-[var(--border-subtle)] border-t-emerald-500 rounded-full animate-spin mx-auto mb-2" />
            <span>ĐANG TẢI DANH MỤC NGƯỜI DÙNG TỪ SQLITE...</span>
          </div>
        ) : isError ? (
          <div className="p-8 text-center text-xs font-mono text-rose-400">
            <XCircle className="w-6 h-6 mx-auto mb-2" />
            <span>LỖI TRUY VẤN: {(error as any)?.message || 'Không thể tải dữ liệu'}</span>
          </div>
        ) : filteredUsers.length === 0 ? (
          <div className="p-8 text-center text-xs text-[var(--text-muted)]">
            Không tìm thấy người dùng nào khớp với bộ lọc hiện tại.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-[var(--bg-surface-subtle)] text-[var(--text-muted)] border-b border-[var(--border-hairline)] font-mono text-[11px]">
                  <th className="p-3 w-16">ID</th>
                  <th className="p-3">NGƯỜI DÙNG (USERNAME)</th>
                  <th className="p-3">HỌ VÀ TÊN</th>
                  <th className="p-3">EMAIL</th>
                  <th className="p-3">VAI TRÒ (ROLES)</th>
                  <th className="p-3 text-center w-28">TRẠNG THÁI</th>
                  <th className="p-3 text-right w-44">THAO TÁC</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {filteredUsers.map((u) => {
                  const isCurrent = currentUser?.user_id === u.user_id

                  return (
                    <tr key={u.user_id} className="ops-table-row">
                      <td className="p-3 font-mono text-[var(--text-muted)] tabular-nums">#{u.user_id}</td>
                      <td className="p-3 font-mono font-medium text-[var(--text-primary)]">
                        <div className="flex items-center gap-2">
                          <div className="w-7 h-7 rounded-lg bg-[var(--bg-elevated)] border border-[var(--border-subtle)] flex items-center justify-center text-[var(--text-secondary)]">
                            <User className="w-3.5 h-3.5" />
                          </div>
                          <span>{u.username}</span>
                          {isCurrent && (
                            <span className="text-[9px] px-1.5 py-0.2 bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded-md font-mono">
                              BẠN
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="p-3 text-[var(--text-primary)] font-sans">{u.full_name}</td>
                      <td className="p-3 text-[var(--text-muted)] font-mono text-[11px]">{u.email || '—'}</td>
                      <td className="p-3">
                        <div className="flex flex-wrap gap-1">
                          {u.roles.map((r) => {
                            const roleMeta = AVAILABLE_ROLES.find((ar) => ar.id === r)
                            return (
                              <span
                                key={r}
                                className={`text-[10px] px-2 py-0.5 rounded-md border font-mono font-semibold ${
                                  roleMeta ? roleMeta.badge : 'text-[var(--text-secondary)] border-[var(--border-subtle)] bg-[var(--bg-elevated)]'
                                }`}
                              >
                                {r.replace('ROLE_', '')}
                              </span>
                            )
                          })}
                        </div>
                      </td>
                      <td className="p-3 text-center">
                        {u.is_active ? (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded-full text-[10px] font-semibold">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                            <span>ACTIVE</span>
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-rose-500/10 text-rose-400 border border-rose-500/20 rounded-full text-[10px] font-semibold">
                            <span className="w-1.5 h-1.5 rounded-full bg-rose-400" />
                            <span>LOCKED</span>
                          </span>
                        )}
                      </td>
                      <td className="p-3 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            onClick={() => handleOpenEditRoles(u)}
                            className="ops-btn px-2.5 py-1 bg-[var(--bg-elevated)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-[11px] cursor-pointer"
                            title="Chỉnh sửa vai trò"
                          >
                            Đổi Vai Trò
                          </button>
                          <button
                            disabled={isCurrent || statusMutation.isPending}
                            onClick={() =>
                              statusMutation.mutate({ userId: u.user_id, isActive: !u.is_active })
                            }
                            className={`px-2.5 py-1 border rounded-md text-[11px] font-medium transition-colors ${
                              u.is_active
                                ? 'bg-rose-500/10 hover:bg-rose-500/20 border-rose-500/20 text-rose-300 disabled:opacity-30'
                                : 'bg-emerald-500/10 hover:bg-emerald-500/20 border-emerald-500/20 text-emerald-300 disabled:opacity-30'
                            }`}
                            title={
                              isCurrent
                                ? 'Không thể tự khóa tài khoản của chính mình'
                                : u.is_active
                                ? 'Khóa tài khoản (Tước quyền tức thì)'
                                : 'Kích hoạt lại tài khoản'
                            }
                          >
                            {u.is_active ? 'Khóa' : 'Mở Khóa'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* MODAL: EDIT ROLES */}
      {editRoleUser && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md">
          <div className="ops-card w-full max-w-md shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            <div className="p-4 bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <Shield className="w-5 h-5 text-emerald-400" />
                <h3 className="text-xs font-bold font-mono text-[var(--text-primary)] uppercase">
                  Gán Vai Trò: {editRoleUser.username}
                </h3>
              </div>
              <button
                onClick={() => setEditRoleUser(null)}
                className="p-1 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-subtle)] cursor-pointer"
              >
                <XCircle className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 space-y-3">
              <p className="text-xs text-[var(--text-muted)]">
                Chọn các vai trò phân quyền vật lý (Bảng <code className="text-[var(--text-primary)]">sys_user_roles</code>). Thao tác cập nhật sẽ ngay lập tức xóa cache bộ nhớ TTL:
              </p>

              <div className="space-y-2">
                {AVAILABLE_ROLES.map((r) => {
                  const isChecked = selectedRoles.includes(r.id)
                  return (
                    <label
                      key={r.id}
                      onClick={() => handleToggleRoleSelection(r.id)}
                      className={`flex items-center justify-between p-3 rounded-lg border cursor-pointer text-xs transition-colors ${
                        isChecked
                          ? 'border-emerald-500/40 bg-emerald-500/10 text-[var(--text-primary)]'
                          : 'border-[var(--border-hairline)] bg-[var(--bg-elevated)] text-[var(--text-muted)] hover:bg-[var(--bg-surface-subtle)]'
                      }`}
                    >
                      <div className="flex items-center gap-2.5">
                        <span
                          className={`w-4 h-4 rounded border flex items-center justify-center text-[10px] ${
                            isChecked
                              ? 'border-emerald-500 bg-emerald-500 text-white font-bold'
                              : 'border-slate-600'
                          }`}
                        >
                          {isChecked && '✓'}
                        </span>
                        <span className="font-medium">{r.name}</span>
                      </div>
                    </label>
                  )
                })}
              </div>
            </div>

            <div className="p-4 bg-[var(--bg-elevated)] border-t border-[var(--border-hairline)] flex items-center justify-end gap-2">
              <button
                onClick={() => setEditRoleUser(null)}
                className="ops-btn px-3 py-1.5 bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs cursor-pointer"
              >
                Hủy
              </button>
              <button
                disabled={rolesMutation.isPending}
                onClick={() =>
                  rolesMutation.mutate({ userId: editRoleUser.user_id, roles: selectedRoles })
                }
                className="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs rounded-lg transition-colors"
              >
                {rolesMutation.isPending ? 'Đang lưu...' : 'Lưu Thay Đổi'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* MODAL: CREATE USER */}
      {isCreateOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md">
          <div className="ops-card w-full max-w-lg shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            <div className="p-4 bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <UserPlus className="w-5 h-5 text-emerald-400" />
                <h3 className="text-xs font-bold font-mono text-[var(--text-primary)] uppercase">
                  Tạo Mới Tài Khoản Người Dùng Vật Lý
                </h3>
              </div>
              <button
                onClick={() => setIsCreateOpen(false)}
                className="p-1 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-subtle)] cursor-pointer"
              >
                <XCircle className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateSubmit} className="p-5 space-y-4">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">USERNAME *</label>
                  <input
                    type="text"
                    required
                    value={newUsername}
                    onChange={(e) => setNewUsername(e.target.value)}
                    placeholder="vd: de_lead_02"
                    className="w-full px-3 py-1.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-[var(--border-focus)] rounded-lg text-xs text-[var(--text-primary)] font-mono outline-hidden"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">HỌ VÀ TÊN *</label>
                  <input
                    type="text"
                    required
                    value={newFullName}
                    onChange={(e) => setNewFullName(e.target.value)}
                    placeholder="Nguyễn Văn A"
                    className="w-full px-3 py-1.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-[var(--border-focus)] rounded-lg text-xs text-[var(--text-primary)] font-sans outline-hidden"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">EMAIL</label>
                  <input
                    type="email"
                    value={newEmail}
                    onChange={(e) => setNewEmail(e.target.value)}
                    placeholder="user@lakehouse.local"
                    className="w-full px-3 py-1.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-[var(--border-focus)] rounded-lg text-xs text-[var(--text-primary)] font-mono outline-hidden"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">MẬT KHẨU KHỞI TẠO *</label>
                  <input
                    type="password"
                    required
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Mật khẩu >= 8 ký tự"
                    className="w-full px-3 py-1.5 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-[var(--border-focus)] rounded-lg text-xs text-[var(--text-primary)] font-mono outline-hidden"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-medium text-[var(--text-secondary)] mb-2">GÁN VAI TRÒ BAN ĐẦU *</label>
                <div className="grid grid-cols-2 gap-2">
                  {AVAILABLE_ROLES.map((r) => {
                    const isChecked = newRoles.includes(r.id)
                    return (
                      <label
                        key={r.id}
                        onClick={() => handleToggleNewRole(r.id)}
                        className={`flex items-center gap-2 p-2.5 rounded-lg border cursor-pointer text-xs transition-colors ${
                          isChecked
                            ? 'border-emerald-500/40 bg-emerald-500/10 text-[var(--text-primary)]'
                            : 'border-[var(--border-hairline)] bg-[var(--bg-elevated)] text-[var(--text-muted)]'
                        }`}
                      >
                        <span
                          className={`w-3.5 h-3.5 rounded border flex items-center justify-center text-[10px] ${
                            isChecked
                              ? 'border-emerald-500 bg-emerald-500 text-white font-bold'
                              : 'border-slate-600'
                          }`}
                        >
                          {isChecked && '✓'}
                        </span>
                        <span className="text-[11px] font-mono">{r.id.replace('ROLE_', '')}</span>
                      </label>
                    )
                  })}
                </div>
              </div>

              <div className="p-3 bg-[var(--bg-elevated)] border-t border-[var(--border-hairline)] flex items-center justify-end gap-2 pt-4 -mx-5 -mb-5 mt-4">
                <button
                  type="button"
                  onClick={() => setIsCreateOpen(false)}
                  className="ops-btn px-3 py-1.5 bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={createMutation.isPending}
                  className="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs rounded-lg transition-colors"
                >
                  {createMutation.isPending ? 'Đang tạo...' : 'Tạo Tài Khoản'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* RBAC MATRIX MODAL */}
      <RbacMatrixModal isOpen={isMatrixOpen} onClose={() => setIsMatrixOpen(false)} />
    </div>
  )
}
