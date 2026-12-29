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
    <div className="flex flex-col sm:flex-row sm:items-center gap-2">
      <div className="relative flex-1 min-w-0">
        <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-[var(--text-muted)]">
          <Search className="w-4 h-4" aria-hidden="true" />
        </div>
        <input
          type="text"
          aria-label="Tìm kiếm tin tức & tài liệu"
          value={searchQuery}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder={getPlaceholder()}
          className="w-full pl-9 pr-9 py-2 bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] rounded-[8px] text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none focus:border-[var(--accent-tangerine)] transition"
        />
        {searchQuery && (
          <button
            type="button"
            aria-label="Xóa từ khóa tìm kiếm"
            onClick={() => {
              onSearchChange('')
              onClear?.()
            }}
            className="absolute inset-y-0 right-0 pr-3 flex items-center text-[var(--text-muted)] hover:text-[var(--text-primary)] transition cursor-pointer"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-1.5 shrink-0" role="group" aria-label="Chế độ tìm kiếm">
        {modes.map((m) => {
          const Icon = m.icon
          const isActive = searchMode === m.id
          return (
            <button
              type="button"
              key={m.id}
              aria-pressed={isActive}
              onClick={() => onSearchModeChange(searchMode === m.id ? 'all' : m.id)}
              className={`inline-flex items-center gap-1.5 py-2 px-3 rounded-[8px] text-xs font-semibold transition border cursor-pointer whitespace-nowrap ${
                isActive
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                  : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-hairline)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
              }`}
            >
              <Icon className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{m.label}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}
