import React from 'react'
import { Search, SlidersHorizontal, Eye, EyeOff, ArrowLeftRight } from 'lucide-react'
import { ALL_BANK_SYMBOLS } from '../../api'

interface GraphFilterBarProps {
  scopeSymbol: string
  onScopeSymbolChange: (symbol: string) => void
  year: number
  onYearChange: (year: number) => void
  includeZeroShareRelatives: boolean
  onToggleZeroShareRelatives: (checked: boolean) => void
  hiddenFamilyCount: number
  includeTransactionsOnly: boolean
  onToggleTransactionsOnly: (checked: boolean) => void
  boardGroup: string
  onBoardGroupChange: (bg: string) => void
  searchQuery: string
  onSearchQueryChange: (q: string) => void
}

export const GraphFilterBar: React.FC<GraphFilterBarProps> = ({
  scopeSymbol,
  onScopeSymbolChange,
  year,
  onYearChange,
  includeZeroShareRelatives,
  onToggleZeroShareRelatives,
  hiddenFamilyCount,
  includeTransactionsOnly,
  onToggleTransactionsOnly,
  boardGroup,
  onBoardGroupChange,
  searchQuery,
  onSearchQueryChange,
}) => {
  const isOverview = scopeSymbol === 'SYSTEM'

  return (
    <div className="workstation-pane rounded-[4px] p-3 space-y-2.5">
      <div className="flex flex-wrap items-center gap-3 justify-between">
        {/* Scope + Board Group + Search */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1.5 text-xs font-mono text-[var(--text-secondary)]">
            <SlidersHorizontal className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
            <span>Phạm vi:</span>
          </div>
          <select
            aria-label="Chọn phạm vi ngân hàng"
            value={scopeSymbol}
            onChange={(e) => onScopeSymbolChange(e.target.value)}
            className="px-2.5 py-1.5 rounded-[3px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-xs font-mono font-semibold text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent-tangerine)]"
          >
            <option value="SYSTEM">Toàn hệ thống (27 NH liên thông)</option>
            {ALL_BANK_SYMBOLS.map((sym) => (
              <option key={sym} value={sym}>
                Ngân hàng {sym}
              </option>
            ))}
          </select>

          {!isOverview && (
            <select
              aria-label="Nhóm quản trị"
              value={boardGroup}
              onChange={(e) => onBoardGroupChange(e.target.value)}
              className="px-2.5 py-1.5 rounded-[3px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-xs font-mono text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent-tangerine)]"
            >
              <option value="ALL">Tất cả ban bệ</option>
              <option value="HDQT">Hội đồng Quản trị (HĐQT)</option>
              <option value="BDH">Ban Điều hành</option>
              <option value="BKS">Ban Kiểm soát</option>
            </select>
          )}

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchQueryChange(e.target.value)}
              placeholder="Tìm tên lãnh đạo, quỹ, công ty..."
              aria-label="Tìm tên thực thể trên đồ thị"
              className="pl-8 pr-2.5 py-1.5 w-72 rounded-[3px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-xs font-mono text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none focus:border-[var(--accent-tangerine)]"
            />
          </div>
        </div>

        {/* Anti-Hairball Toggle & Tx Filter */}
        <div className="flex flex-wrap items-center gap-2">
          {!isOverview && (
            <>
              <button
                type="button"
                aria-pressed={includeZeroShareRelatives}
                onClick={() => onToggleZeroShareRelatives(!includeZeroShareRelatives)}
                title="Mặc định ẩn người thân Phụ lục II không nắm giữ cổ phần và không giữ chức vụ để đồ thị gọn, dễ đọc"
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-[3px] border text-xs font-mono cursor-pointer transition ${
                  includeZeroShareRelatives
                    ? 'bg-[var(--accent-tangerine-soft)] border-[var(--accent-tangerine)] text-[var(--accent-tangerine)] font-semibold'
                    : 'bg-[var(--bg-surface)] border-[var(--border-hairline)] text-[var(--text-secondary)] hover:border-[var(--accent-tangerine)]'
                }`}
              >
                {includeZeroShareRelatives ? (
                  <Eye className="w-3.5 h-3.5" />
                ) : (
                  <EyeOff className="w-3.5 h-3.5" />
                )}
                <span>
                  {includeZeroShareRelatives
                    ? 'Đang hiện cả người thân 0 CP'
                    : `Đang ẩn ${hiddenFamilyCount.toLocaleString('en-US')} người thân 0 CP — Bấm để xem`}
                </span>
              </button>

              <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-[3px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-xs font-mono text-[var(--text-secondary)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={includeTransactionsOnly}
                  onChange={(e) => onToggleTransactionsOnly(e.target.checked)}
                  className="accent-[var(--accent-tangerine)]"
                />
                <ArrowLeftRight className="w-3.5 h-3.5 text-[var(--bull-mint)]" />
                <span>Chỉ hiện người có giao dịch cổ phiếu</span>
              </label>
            </>
          )}
        </div>
      </div>

      {/* Time-Slider 2010–2026 */}
      <div className="flex flex-wrap items-center gap-3 pt-1.5 border-t border-[var(--border-hairline)] text-xs font-mono">
        <span className="text-[var(--text-secondary)] whitespace-nowrap">
          Giai đoạn lịch sử:{' '}
          <strong className="text-[var(--accent-tangerine)] font-mono-tabular">
            {year === 0 ? 'Tất cả (2010–2026)' : `Năm ${year}`}
          </strong>
        </span>

        <input
          type="range"
          min={2010}
          max={2026}
          step={1}
          value={year === 0 ? 2025 : year}
          onChange={(e) => onYearChange(Number(e.target.value))}
          aria-label="Thanh trượt năm lịch sử 2010 đến 2026"
          className="flex-1 min-w-[160px] accent-[var(--accent-tangerine)] cursor-pointer"
        />

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => onYearChange(2025)}
            className={`px-2 py-1 rounded-[3px] border text-[11px] cursor-pointer ${
              year === 2025 || year === 2026
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent font-bold'
                : 'bg-[var(--bg-surface)] border-[var(--border-hairline)] text-[var(--text-secondary)]'
            }`}
          >
            2025–2026 (Mặc định)
          </button>
          <button
            type="button"
            onClick={() => onYearChange(0)}
            className={`px-2 py-1 rounded-[3px] border text-[11px] cursor-pointer ${
              year === 0
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent font-bold'
                : 'bg-[var(--bg-surface)] border-[var(--border-hairline)] text-[var(--text-secondary)]'
            }`}
          >
            Tất cả giai đoạn
          </button>
        </div>
      </div>
    </div>
  )
}
