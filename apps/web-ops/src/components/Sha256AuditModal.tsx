import React, { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  FileCheck,
  FileText,
  Fingerprint,
  HardDrive,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { opsApi } from '../api/opsApi'
import type { VerifySha256Response } from '../api/types'

interface Sha256AuditModalProps {
  isOpen: boolean
  onClose: () => void
}

export const Sha256AuditModal: React.FC<Sha256AuditModalProps> = ({ isOpen, onClose }) => {
  const [sampleSize, setSampleSize] = useState(5)
  const [auditResult, setAuditResult] = useState<VerifySha256Response | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const verifyMutation = useMutation({
    mutationFn: (size: number) => opsApi.verifySha256(size),
    onSuccess: (data) => {
      setAuditResult(data)
      setErrorMessage(null)
    },
    onError: (err: any) => {
      setErrorMessage(err.response?.data?.detail || err.message || 'Lỗi đối soát mã băm SHA-256.')
    },
  })

  if (!isOpen) return null

  const handleStartAudit = () => {
    setAuditResult(null)
    setErrorMessage(null)
    verifyMutation.mutate(sampleSize)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-md">
      <div className="ops-card w-full max-w-4xl max-h-[90vh] flex flex-col shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* HEADER */}
        <div className="p-4 bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-700 dark:text-emerald-400">
              <Fingerprint className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[var(--text-primary)] uppercase tracking-wide font-mono">
                ĐỐI SOÁT TÍNH TOÀN VẸN MÃ BĂM NHỊ PHÂN SHA-256 (DISC AUDIT)
              </h3>
              <p className="text-xs text-[var(--text-muted)]">
                Thẩm tra thực nghiệm: Đọc tệp PDF vật lý từ đĩa cứng và băm lại trực tiếp (Single Source of Truth)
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
        <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
          {/* CONTROL BAR */}
          <div className="p-3.5 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-lg flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="text-[var(--text-secondary)] font-medium">Kích thước mẫu ngẫu nhiên:</span>
              <div className="flex items-center gap-1.5">
                {[3, 5, 10, 15].map((sz) => (
                  <button
                    key={sz}
                    onClick={() => setSampleSize(sz)}
                    className={`px-3 py-1 rounded-md border text-xs font-mono transition-colors ${
                      sampleSize === sz
                        ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40 font-bold'
                        : 'bg-[var(--bg-surface)] text-[var(--text-muted)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {sz} tệp
                  </button>
                ))}
              </div>
            </div>

            <button
              disabled={verifyMutation.isPending}
              onClick={handleStartAudit}
              className="flex items-center gap-2 px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs rounded-lg transition-colors shadow-sm disabled:opacity-50"
            >
              {verifyMutation.isPending ? (
                <>
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  <span>ĐANG ĐỌC ĐĨA & TÍNH SHA-256...</span>
                </>
              ) : (
                <>
                  <HardDrive className="w-4 h-4" />
                  <span>BẮT ĐẦU ĐỐI SOÁT VẬT LÝ</span>
                </>
              )}
            </button>
          </div>

          {errorMessage && (
            <div className="p-3.5 bg-rose-500/10 border border-rose-500/30 rounded-lg flex items-center gap-2 text-rose-700 dark:text-rose-300">
              <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
              <span>{errorMessage}</span>
            </div>
          )}

          {/* AUDIT SUMMARY STATUS */}
          {auditResult && (
            <div
              className={`p-4 rounded-xl border ${
                auditResult.all_passed
                  ? 'bg-emerald-500/10 border-emerald-500/30'
                  : 'bg-rose-500/10 border-rose-500/30'
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  {auditResult.all_passed ? (
                    <ShieldCheck className="w-6 h-6 text-emerald-400" />
                  ) : (
                    <AlertTriangle className="w-6 h-6 text-rose-400" />
                  )}
                  <div>
                    <h4 className="text-sm font-bold text-[var(--text-primary)]">
                      {auditResult.all_passed
                        ? 'XÁC NHẬN TOÀN VẸN 100%: TẤT CẢ FILE ĐỐI SOÁT KHỚP MÃ HASH'
                        : 'CẢNH BÁO: PHÁT HIỆN SAI LỆCH MÃ HASH HOẶC THIẾU TỆP TRÊN ĐĨA'}
                    </h4>
                    <p className="text-xs text-[var(--text-muted)] mt-0.5">
                      Đã kiểm tra {auditResult.total_checked} tệp PDF ngẫu nhiên từ kho 12.176 filings.
                    </p>
                  </div>
                </div>

                <span
                  className={`px-3 py-1 rounded-full text-xs font-semibold font-mono border ${
                    auditResult.all_passed
                      ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                      : 'bg-rose-500/10 text-rose-400 border-rose-500/20'
                  }`}
                >
                  {auditResult.all_passed ? 'FORENSIC AUDIT PASS' : 'INTEGRITY FAIL'}
                </span>
              </div>
            </div>
          )}

          {/* AUDIT DETAILS TABLE */}
          {auditResult && (
            <div className="border border-[var(--border-hairline)] rounded-xl overflow-hidden bg-[var(--bg-elevated)]">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-[var(--bg-surface-subtle)] text-[var(--text-muted)] border-b border-[var(--border-hairline)] font-mono text-[11px]">
                    <tr>
                      <th className="p-3">TRẠNG THÁI</th>
                      <th className="p-3">MÃ CK</th>
                      <th className="p-3">TÊN TỆP TIN PDF</th>
                      <th className="p-3">HASH LƯU TRỮ (METADATA)</th>
                      <th className="p-3">HASH THỰC TẾ TRÊN ĐĨA</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/5">
                    {auditResult.results.map((item, idx) => (
                      <tr key={idx} className="ops-table-row">
                        <td className="p-3">
                          {item.is_match ? (
                            <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                              <CheckCircle2 className="w-3 h-3" />
                              <span>MATCH</span>
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/10 text-rose-400 border border-rose-500/20">
                              <XCircle className="w-3 h-3" />
                              <span>MISMATCH</span>
                            </span>
                          )}
                        </td>
                        <td className="p-3 font-bold text-[var(--text-primary)] font-mono">{item.symbol}</td>
                        <td className="p-3 text-[var(--text-secondary)] font-mono max-w-xs truncate" title={item.file_name}>
                          {item.file_name}
                        </td>
                        <td className="p-3 font-mono text-[11px] text-[var(--text-muted)] truncate max-w-xs" title={item.stored_sha256}>
                          {item.stored_sha256}
                        </td>
                        <td className="p-3 font-mono text-[11px] text-[var(--text-muted)] truncate max-w-xs" title={item.computed_sha256}>
                          {item.computed_sha256 || '(Không tìm thấy tệp trên đĩa)'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        {/* FOOTER */}
        <div className="p-4 bg-[var(--bg-elevated)] border-t border-[var(--border-hairline)] flex items-center justify-between text-xs text-[var(--text-muted)]">
          <span>Công cụ đối soát ngoại quan đĩa cứng tự động • Ngăn chặn File Tampering</span>
          <button
            onClick={onClose}
            className="ops-btn px-4 py-1.5 bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-[var(--text-primary)] cursor-pointer"
          >
            Đóng
          </button>
        </div>
      </div>
    </div>
  )
}
