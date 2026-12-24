import React from 'react'
import { Search, X, Building2, Newspaper, UserCheck } from 'lucide-react'

export type SearchModeType = 'all' | 'ticker' | 'news' | 'leadership'

interface NewsAdvancedSearchBoxProps {
  searchQuery: string
  onSearchChange: (q: string) => void
  searchMode: SearchModeType
  onSearchModeChange: (mode: SearchModeType) => void
  onClear?: () => void
}

export const NewsAdvancedSearchBox: React.FC<NewsAdvancedSearchBoxProps> = ({
  searchQuery,
  onSearchChange,
  searchMode,
  onSearchModeChange,
  onClear,
}) => {
  const getPlaceholder = () => {
    switch (searchMode) {
      case 'ticker':
        return 'Gõ mã CK hoặc tên ngân hàng (VCB, Vietcombank)...'
      case 'leadership':
        return 'Tra cứu nhân sự HĐQT, Tổng giám đốc, ĐHĐCĐ...'
      case 'news':
      default:
        return 'Tìm kiếm nội dung bài báo, chính sách, vĩ mô...'
    }
  }

  const modes: { id: SearchModeType; label: string; icon: React.FC<{ className?: string }> }[] = [
    { id: 'ticker', label: 'Cổ phiếu', icon: Building2 },
    { id: 'news', label: 'Tin tức', icon: Newspaper },
    { id: 'leadership', label: 'Lãnh đạo', icon: UserCheck },
  ]

  return (
    <div className="workstation-pane rounded-[2px] p-4 space-y-3 font-mono">
      <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2">
        <span className="text-xs font-bold text-slate-800 dark:text-[var(--text-primary)] uppercase tracking-wider flex items-center gap-1.5">
          <Search className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
          Tìm kiếm tin tức & tài liệu
        </span>
        <span className="text-[10px] text-[var(--text-muted)]">Dữ liệu 27 ngân hàng</span>
      </div>

      {/* Input Box */}
      <div className="relative">
        <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[var(--text-muted)]">
          <Search className="w-4 h-4" />
        </div>
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder={getPlaceholder()}
          className="w-full pl-9 pr-9 py-2 bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] rounded-[3px] text-xs text-slate-900 dark:text-[var(--text-primary)] placeholder-slate-400 dark:placeholder-[var(--text-muted)] focus:outline-none focus:border-[var(--accent-tangerine)] focus:ring-1 focus:ring-[var(--accent-tangerine)]/40 transition"
        />
        {searchQuery && (
          <button
            type="button"
            aria-label="Xóa từ khóa tìm kiếm"
            onClick={() => {
              onSearchChange('')
              onClear?.()
            }}
            className="absolute inset-y-0 right-0 pr-3 flex items-center text-[var(--text-muted)] hover:text-slate-700 dark:hover:text-[var(--text-primary)] transition cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {/* Radio Modes */}
      <div className="grid grid-cols-3 gap-1.5 pt-1">
        {modes.map((m) => {
          const Icon = m.icon
          const isActive = searchMode === m.id
          return (
            <button
              type="button"
              key={m.id}
              onClick={() => onSearchModeChange(searchMode === m.id ? 'all' : m.id)}
              className={`flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-[3px] text-[11px] font-semibold transition border cursor-pointer ${
                isActive
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                  : 'bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] border-slate-200 dark:border-[var(--border-hairline)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              <Icon className="w-3 h-3" />
              <span>{m.label}</span>
            </button>
          )
        })}
      </div>

      {/* Mode hint caption */}
      <div className="text-[10px] text-[var(--text-muted)] leading-relaxed bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-2 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)]">
        {searchMode === 'ticker' && (
          <span>Tra cứu theo 27 mã ngân hàng niêm yết & công ty chứng khoán liên kết.</span>
        )}
        {searchMode === 'news' && (
          <span>Tìm kiếm toàn văn không dấu trên tiêu đề & nội dung phân tích.</span>
        )}
        {searchMode === 'leadership' && (
          <span>Lọc tự động chuyên đề HĐQT, Tổng giám đốc, bổ nhiệm và ĐHĐCĐ thường niên.</span>
        )}
        {searchMode === 'all' && (
          <span>Quét toàn bộ dữ liệu tin tức ngành ngân hàng trong Lakehouse.</span>
        )}
      </div>
    </div>
  )
}

