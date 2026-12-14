import React from 'react'
import { Check, X, Shield, ShieldCheck, XCircle } from 'lucide-react'

interface RbacMatrixModalProps {
  isOpen: boolean
  onClose: () => void
}

interface RbacRule {
  feature: string
  route: string
  admin: boolean
  de: boolean
  auditor: boolean
  viewer: boolean
  description: string
}

const RBAC_RULES: RbacRule[] = [
  {
    feature: 'Đăng nhập Console (:5174)',
    route: '/api/ops/auth/login',
    admin: true,
    de: true,
    auditor: true,
    viewer: true,
    description: 'Xác thực định danh JWT Bearer token HS256',
  },
  {
    feature: 'Xem Tổng quan Telemetry & DAG Flow',
    route: '/api/ops/pipeline/telemetry',
    admin: true,
    de: true,
    auditor: true,
    viewer: true,
    description: 'Giám sát 11 Job pipeline chính thức (SPEC_19–22) và các cổng DQ Gates',
  },
  {
    feature: 'Xem Từ điển Dữ liệu & Living Data Catalog',
    route: '/api/ops/catalog/*',
    admin: true,
    de: true,
    auditor: true,
    viewer: true,
    description: 'Tra cứu bảng, cột, kiểu dữ liệu, SLA freshness và phả hệ thực tế từ DuckDB',
  },
  {
    feature: 'Xem & Xuất bản Master Data (9 Bảng)',
    route: '/api/ops/mdm/*',
    admin: true,
    de: true,
    auditor: true,
    viewer: false,
    description: '27 Ngân hàng, lịch giao dịch HOSE/HNX, hệ thống tài khoản NHNN và xuất CSV',
  },
  {
    feature: 'Khám phá 5 Phân vùng Quarantine DLQ',
    route: '/api/ops/quarantine/records',
    admin: true,
    de: true,
    auditor: true,
    viewer: false,
    description: 'Thẩm tra bản ghi cách ly từ 5 vùng: market, news, financial, filings, macro',
  },
  {
    feature: 'Đối soát SHA-256 Hồ sơ IR/BCTC trên đĩa',
    route: '/api/ops/documents/verify-sha256',
    admin: true,
    de: true,
    auditor: true,
    viewer: false,
    description: 'Lấy mẫu ngẫu nhiên file nhị phân trên đĩa cứng đối chiếu hash CSDL',
  },
  {
    feature: 'Tra cứu Sổ cái Log Truy cập (sys_access_logs)',
    route: '/api/ops/audit-logs',
    admin: true,
    de: false,
    auditor: true,
    viewer: false,
    description: 'Sổ cái bất biến vết truy cập, đo lường độ trễ và tỷ lệ lỗi an ninh',
  },
  {
    feature: 'Điều khiển Thực thi Pipeline (Local CLI & Airflow)',
    route: '/api/ops/execution/* & retry-job',
    admin: true,
    de: true,
    auditor: false,
    viewer: false,
    description: 'Kích hoạt Local CLI Single-Writer (11 jobs), Airflow DAG (:8080), hủy run và đọc log thực tế',
  },
  {
    feature: 'Gửi Test Alert Telegram Webhook (< 500ms)',
    route: '/api/ops/telemetry/test-alert',
    admin: true,
    de: true,
    auditor: false,
    viewer: false,
    description: 'Phát tín hiệu sự cố tức thì tới kênh chỉ huy Telegram SRE',
  },
  {
    feature: 'Quản lý Người dùng & Gán Vai trò RBAC',
    route: '/api/ops/users/*',
    admin: true,
    de: false,
    auditor: false,
    viewer: false,
    description: 'Tạo tài khoản, khóa/mở khóa tức thì (Evict TTL Cache) và phân quyền',
  },
]

export const RbacMatrixModal: React.FC<RbacMatrixModalProps> = ({ isOpen, onClose }) => {
  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md">
      <div className="ops-card w-full max-w-4xl max-h-[90vh] flex flex-col shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* HEADER */}
        <div className="p-4 bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold font-mono text-[var(--text-primary)] uppercase tracking-wide">
                MA TRẬN PHÂN QUYỀN VẬT LÝ 4 VAI TRÒ (RBAC MATRIX)
              </h3>
              <p className="text-xs text-[var(--text-muted)]">
                Single Source of Truth: SPEC_23 &amp; CSDL sys_roles / sys_user_roles
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-subtle)] transition-colors cursor-pointer"
          >
            <XCircle className="w-5 h-5" />
          </button>
        </div>

        {/* CONTENT */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs font-sans">
          {/* ROLES SUMMARY CARDS */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-2.5 text-xs">
            <div className="p-3 bg-rose-500/10 border border-rose-500/25 rounded-lg">
              <div className="font-mono font-bold text-rose-400 mb-1 flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-rose-400" />
                <span>ROLE_ADMIN</span>
              </div>
              <p className="text-[var(--text-muted)] text-[11px] leading-relaxed">
                Quản trị viên toàn quyền. Quyền sinh sát tài khoản, phân quyền, cấu hình và retry.
              </p>
            </div>
            <div className="p-3 bg-sky-500/10 border border-sky-500/25 rounded-lg">
              <div className="font-mono font-bold text-sky-400 mb-1 flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-sky-400" />
                <span>ROLE_DATA_ENGINEER</span>
              </div>
              <p className="text-[var(--text-muted)] text-[11px] leading-relaxed">
                Kỹ sư Dữ liệu. Vận hành pipeline, quản trị MDM, thẩm tra DLQ và chạy lại job.
              </p>
            </div>
            <div className="p-3 bg-amber-500/10 border border-amber-500/25 rounded-lg">
              <div className="font-mono font-bold text-amber-400 mb-1 flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-amber-400" />
                <span>ROLE_AUDITOR</span>
              </div>
              <p className="text-[var(--text-muted)] text-[11px] leading-relaxed">
                Kiểm toán viên an ninh. Tra cứu sổ cái kiểm toán, đối soát mã băm nhị phân SHA-256.
              </p>
            </div>
            <div className="p-3 bg-emerald-500/10 border border-emerald-500/25 rounded-lg">
              <div className="font-mono font-bold text-emerald-400 mb-1 flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-emerald-400" />
                <span>ROLE_VIEWER</span>
              </div>
              <p className="text-[var(--text-muted)] text-[11px] leading-relaxed">
                Khách giám sát chỉ đọc. Chỉ được xem tổng quan Telemetry và Từ điển dữ liệu Catalog.
              </p>
            </div>
          </div>

          {/* RULES MATRIX TABLE */}
          <div className="border border-[var(--border-hairline)] rounded-xl overflow-hidden bg-[var(--bg-elevated)]">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-[var(--bg-surface-subtle)] text-[var(--text-muted)] border-b border-[var(--border-hairline)] font-mono text-[11px]">
                  <tr>
                    <th className="p-3">TÍNH NĂNG / PHÂN HỆ</th>
                    <th className="p-3">ENDPOINT API</th>
                    <th className="p-3 text-center w-20 text-rose-400">ADMIN</th>
                    <th className="p-3 text-center w-20 text-sky-400">DE</th>
                    <th className="p-3 text-center w-20 text-amber-400">AUDITOR</th>
                    <th className="p-3 text-center w-20 text-emerald-400">VIEWER</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/5">
                  {RBAC_RULES.map((rule, idx) => (
                    <tr key={idx} className="ops-table-row">
                      <td className="p-3">
                        <div className="font-medium text-[var(--text-primary)]">{rule.feature}</div>
                        <div className="text-[11px] text-[var(--text-muted)] mt-0.5">{rule.description}</div>
                      </td>
                      <td className="p-3 font-mono text-[11px] text-[var(--text-muted)]">
                        <code>{rule.route}</code>
                      </td>
                      <td className="p-3 text-center">
                        {rule.admin ? (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-500/10 text-emerald-400">
                            <Check className="w-3.5 h-3.5" />
                          </span>
                        ) : (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-rose-500/10 text-rose-400">
                            <X className="w-3.5 h-3.5" />
                          </span>
                        )}
                      </td>
                      <td className="p-3 text-center">
                        {rule.de ? (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-500/10 text-emerald-400">
                            <Check className="w-3.5 h-3.5" />
                          </span>
                        ) : (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-rose-500/10 text-rose-400">
                            <X className="w-3.5 h-3.5" />
                          </span>
                        )}
                      </td>
                      <td className="p-3 text-center">
                        {rule.auditor ? (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-500/10 text-emerald-400">
                            <Check className="w-3.5 h-3.5" />
                          </span>
                        ) : (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-rose-500/10 text-rose-400">
                            <X className="w-3.5 h-3.5" />
                          </span>
                        )}
                      </td>
                      <td className="p-3 text-center">
                        {rule.viewer ? (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-emerald-500/10 text-emerald-400">
                            <Check className="w-3.5 h-3.5" />
                          </span>
                        ) : (
                          <span className="inline-flex items-center justify-center w-5 h-5 rounded-full bg-rose-500/10 text-rose-400">
                            <X className="w-3.5 h-3.5" />
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* FOOTER */}
        <div className="p-4 bg-[var(--bg-elevated)] border-t border-[var(--border-hairline)] flex items-center justify-between text-xs text-[var(--text-muted)]">
          <span>Quyền hạn được thực thi ở tầng FastAPI Dependency Injection `require_role()`</span>
          <button
            onClick={onClose}
            className="ops-btn px-4 py-1.5 bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-[var(--text-primary)] cursor-pointer"
          >
            Đóng Ma Trận
          </button>
        </div>
      </div>
    </div>
  )
}
