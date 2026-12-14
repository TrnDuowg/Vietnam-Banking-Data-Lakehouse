import React, { useEffect } from 'react'
import { Keyboard, X } from 'lucide-react'
import { ENABLE_GRAPH_EXPLORER } from '../config/features'

interface KeyboardShortcutsModalProps {
  isOpen: boolean
  onClose: () => void
}

interface ShortcutRow {
  keys: string[]
  description: string
}

const SHORTCUT_GROUPS: Array<{ title: string; items: ShortcutRow[] }> = [
  {
    title: 'Điều hướng & Không gian làm việc',
    items: [
      { keys: ['⌘K', 'Ctrl+K'], description: 'Mở hộp tìm kiếm mã ngân hàng và thao tác nhanh' },
      { keys: ['['], description: 'Thu gọn hoặc mở rộng thanh điều hướng bên trái' },
      { keys: ['?'], description: 'Mở bảng tra cứu phím tắt này' },
      { keys: ['Esc'], description: 'Đóng hộp thoại, bảng xem nhanh hoặc menu đang mở' },
    ],
  },
  {
    title: 'Chuyển nhanh phân hệ & Giao diện',
    items: [
      { keys: ['Alt+1'], description: 'Tổng quan ngành (Overview)' },
      { keys: ['Alt+2'], description: 'Phân tích mã (Symbol Analysis)' },
      { keys: ['Alt+3'], description: 'So sánh ngân hàng (Peer Comparison)' },
      { keys: ['Alt+4'], description: 'BCTC & Kiểm toán (Financials)' },
      { keys: ['Alt+5'], description: 'Tin tức & Tra cứu (News)' },
      { keys: ['Alt+6'], description: 'Kiểm chứng 65 mô hình TA (TA Lab)' },
      ...(ENABLE_GRAPH_EXPLORER
        ? [{ keys: ['Alt+7'], description: 'Đồ thị sở hữu & quản trị (Knowledge Graph)' }]
        : []),
      { keys: ['Ctrl+Shift+L'], description: 'Chuyển đổi nhanh giao diện Sáng / Tối' },
    ],
  },
]

export const KeyboardShortcutsModal: React.FC<KeyboardShortcutsModalProps> = ({
  isOpen,
  onClose,
}) => {
  useEffect(() => {
    if (!isOpen) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isOpen, onClose])

  if (!isOpen) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 backdrop-blur-[2px] p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Bảng phím tắt điều hướng Terminal"
        className="kestro-modal-enter w-full max-w-xl rounded-[4px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
          <div className="flex items-center gap-2">
            <Keyboard className="w-4 h-4 text-[var(--accent-tangerine)]" aria-hidden="true" />
            <h2 className="text-sm font-bold text-[var(--text-primary)]">
              Phím tắt điều hướng nhanh
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng bảng phím tắt"
            className="p-1 rounded-[3px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="p-4 space-y-4 max-h-[75vh] overflow-y-auto">
          {SHORTCUT_GROUPS.map((group) => (
            <div key={group.title} className="space-y-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                {group.title}
              </div>
              <div className="divide-y divide-[var(--border-hairline)] border border-[var(--border-hairline)] rounded-[3px]">
                {group.items.map((item) => (
                  <div
                    key={item.description}
                    className="flex items-center justify-between gap-3 px-3 py-2 text-xs bg-[var(--bg-surface)]"
                  >
                    <span className="text-[var(--text-primary)]">{item.description}</span>
                    <div className="flex items-center gap-1 shrink-0">
                      {item.keys.map((k) => (
                        <kbd
                          key={k}
                          className="px-1.5 py-0.5 rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] font-mono text-[11px] font-semibold text-[var(--accent-tangerine)]"
                        >
                          {k}
                        </kbd>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
