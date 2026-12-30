import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Check, Copy, ExternalLink, GitBranch, Mail, MessageSquareText, ShieldAlert, User, X } from 'lucide-react'
import {
  AUTHOR_CONTEXT,
  AUTHOR_EMAIL,
  AUTHOR_HANDLE,
  AUTHOR_NAME,
  FEEDBACK_FORM_URL,
  PROJECT_GITHUB_URL,
} from '../config/features'

interface AboutFeedbackModalProps {
  isOpen: boolean
  onClose: () => void
}

/** Modal displaying project author metadata, contact channels, disclaimer, and Google Form feedback CTA. */
export const AboutFeedbackModal: React.FC<AboutFeedbackModalProps> = ({ isOpen, onClose }) => {
  const [copied, setCopied] = useState(false)
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const handleClose = useCallback(() => {
    setCopied(false)
    onClose()
  }, [onClose])

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current)
    }
  }, [])

  useEffect(() => {
    if (!isOpen) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        handleClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, handleClose])

  const handleCopyEmail = async () => {
    try {
      await navigator.clipboard?.writeText(AUTHOR_EMAIL)
      setCopied(true)
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current)
      copyTimerRef.current = setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard API may be blocked in insecure contexts
    }
  }

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 backdrop-blur-[2px] p-4"
      onClick={handleClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Thông tin tác giả, liên hệ và góp ý"
        className="kestro-modal-enter w-full max-w-lg rounded-[12px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
          <div className="flex items-center gap-2">
            <MessageSquareText className="w-4 h-4 text-[var(--accent-tangerine)]" aria-hidden="true" />
            <h2 className="text-sm font-bold text-[var(--text-primary)]">
              Tác giả, Liên hệ &amp; Góp ý
            </h2>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Đóng hộp thoại tác giả và góp ý"
            className="p-1 rounded-[6px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="p-4 space-y-4 max-h-[80vh] overflow-y-auto text-xs">
          {/* Author Card */}
          <div className="p-3 rounded-[6px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] space-y-2">
            <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
              <User className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" aria-hidden="true" />
              <span>Tác giả &amp; Mã nguồn</span>
            </div>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <div className="text-sm font-bold text-[var(--text-primary)]">
                  {AUTHOR_NAME}{' '}
                  <span className="font-mono-tabular text-xs font-normal text-[var(--text-secondary)]">
                    ({AUTHOR_HANDLE})
                  </span>
                </div>
                <div className="text-[11px] font-mono-tabular text-[var(--text-secondary)] mt-0.5">
                  VN Bank Lakehouse · {AUTHOR_CONTEXT}
                </div>
              </div>
              <a
                href={PROJECT_GITHUB_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)]/60 text-[var(--text-primary)] font-mono-tabular text-[11px] font-semibold transition-colors"
              >
                <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
                <span>GitHub Repo</span>
                <ExternalLink className="w-3 h-3 text-[var(--text-muted)]" aria-hidden="true" />
              </a>
            </div>
          </div>

          {/* Contact */}
          <div className="p-3 rounded-[6px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] space-y-2">
            <div className="flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
              <Mail className="w-3.5 h-3.5 text-[var(--accent-gold)]" aria-hidden="true" />
              <span>Liên hệ trực tiếp</span>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <a
                href={`mailto:${AUTHOR_EMAIL}`}
                className="font-mono-tabular text-xs text-[var(--text-primary)] hover:text-[var(--accent-tangerine)] underline underline-offset-2 transition-colors"
              >
                {AUTHOR_EMAIL}
              </a>
              <button
                type="button"
                onClick={handleCopyEmail}
                aria-label="Sao chép email liên hệ"
                className="inline-flex items-center gap-1 px-2 py-1 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] font-mono-tabular text-[11px] transition-colors cursor-pointer"
              >
                {copied ? (
                  <>
                    <Check className="w-3 h-3 text-[var(--bull-mint)]" aria-hidden="true" />
                    <span className="text-[var(--bull-mint)] font-semibold">Đã chép</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3 h-3" aria-hidden="true" />
                    <span>Sao chép email</span>
                  </>
                )}
              </button>
            </div>
          </div>

          {/* Google Form Feedback CTA */}
          <div className="p-3 rounded-[6px] border border-[var(--accent-tangerine)]/35 bg-[var(--accent-tangerine)]/5 space-y-2.5">
            <div className="text-xs font-bold text-[var(--text-primary)]">
              Góp ý &amp; Báo lỗi hệ thống
            </div>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              Nếu bạn phát hiện sai lệch số liệu, lỗi hiển thị hoặc muốn đề xuất thêm chỉ số mới, hãy gửi phản hồi qua Google Form (không yêu cầu đăng nhập tài khoản Google).
            </p>
            <a
              href={FEEDBACK_FORM_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-[8px] bg-[var(--accent-tangerine)] hover:brightness-110 active:scale-[0.99] text-white dark:text-[#090d11] font-mono-tabular font-bold text-xs transition-all"
            >
              <span>Mở Google Form góp ý</span>
              <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
            </a>
          </div>

          {/* Academic Disclaimer */}
          <div className="flex items-start gap-2 pt-1 text-[11px] text-[var(--text-muted)] leading-relaxed">
            <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[var(--text-muted)]" aria-hidden="true" />
            <span>
              Dữ liệu và kết quả kiểm định phục vụ mục đích nghiên cứu học thuật và phân tích kỹ thuật, không phải khuyến nghị đầu tư tài chính.
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
export default AboutFeedbackModal
