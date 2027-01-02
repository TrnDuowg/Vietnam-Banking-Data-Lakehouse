/**
 * @spec dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
 */
import React, { useState, useMemo, useEffect } from 'react'
import {
  Search,
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
  ArrowUpRight,
  Download,
  FileText,
  RefreshCw,
  RotateCcw,
  Eye,
  X,
} from 'lucide-react'
import type { BankLeaderboardItem } from '../api'
import { InCellSparkline } from './KpiMiniSparkline'
import { MetricTooltip } from './MetricTooltip'
import { NoDataCure } from './CockpitSkeleton'
import { matchesVietnameseSearch } from '../utils/textUtils'
import { useDebounce } from '../hooks/useDebounce'
import type { QuadrantType } from './SectorMacroChart'

export type ScreenerSortKey =
  | 'symbol'
  | 'close'
  | 'daily_change_pct'
  | 'market_cap'
  | 'pb'
  | 'pe'
  | 'roe'
  | 'nim'
  | 'casa'
  | 'npl'
  | 'quant_score'
  | 'volume'

export type ScreenerSortOrder = 'asc' | 'desc'

interface LeaderboardTableProps {
  items: BankLeaderboardItem[]
  loading?: boolean
  onSelectSymbol?: (symbol: string) => void
  onOpenFinancials?: (symbol: string) => void
  totalBankCount?: number
  medianPb?: number | null
  medianRoe?: number | null
  bctcPeriod?: string | null
  marketPeriod?: string | null
  highlightedSymbol?: string | null
  onHighlightSymbol?: (symbol: string | null) => void
  filterMode?: 'internal' | 'external'
  searchQuery?: string
  onSearchChange?: (query: string) => void
  sortKey?: ScreenerSortKey
  sortOrder?: ScreenerSortOrder
  onSortChange?: (key: ScreenerSortKey, order: ScreenerSortOrder) => void
  selectedQuadrant?: QuadrantType
  onSelectQuadrant?: (q: QuadrantType) => void
  q1Count?: number
  onResetFilters?: () => void
  activeFilterDescription?: string
  onExportCsv?: () => void
  tiled?: boolean
}

function getQuadrantShortTag(
  pb: number | null | undefined,
  roe: number | null | undefined,
  medianPb: number | null,
  medianRoe: number | null
): { id: Exclude<QuadrantType, 'ALL'>; style: string; title: string } | null {
  if (pb == null || roe == null || medianPb == null || medianRoe == null) return null
  if (pb < medianPb && roe >= medianRoe) {
    return {
      id: 'Q1',
      style: 'text-[var(--bull-mint)] bg-[var(--bull-mint-soft)] border-[var(--bull-mint)]/30',
      title: 'Q1: P/B thấp · ROE cao',
    }
  }
  if (pb >= medianPb && roe >= medianRoe) {
    return {
      id: 'Q2',
      style: 'text-[var(--accent-tangerine)] bg-[var(--accent-tangerine-soft)] border-[var(--accent-tangerine)]/30',
      title: 'Q2: Đầu ngành định giá cao',
    }
  }
  if (pb < medianPb && roe < medianRoe) {
    return {
      id: 'Q3',
      style: 'text-slate-600 dark:text-[var(--text-secondary)] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border-slate-200 dark:border-[var(--border-hairline)]',
      title: 'Q3: P/B thấp · ROE thấp',
    }
  }
  return {
    id: 'Q4',
    style: 'text-[var(--bear-coral)] bg-[var(--bear-coral-soft)] border-[var(--bear-coral)]/30',
    title: 'Q4: Rủi ro định giá cao',
  }
}

const renderCarriedPeriodTag = (period?: string | null, isCarried?: boolean | null) => {
  if (!isCarried || !period) return null
  const label = `Số liệu từ hồ sơ kỳ ${period} do kỳ gần nhất chưa công bố`
  return (
    <span
      tabIndex={0}
      aria-label={label}
      title={label}
      className="text-[9px] text-[var(--text-muted)] cursor-help focus-visible:outline-none focus-visible:underline"
    >
      {period}
    </span>
  )
}

export const LeaderboardTable: React.FC<LeaderboardTableProps> = ({
  items,
  loading = false,
  onSelectSymbol,
  onOpenFinancials,
  totalBankCount,
  medianPb = null,
  medianRoe = null,
  bctcPeriod,
  marketPeriod,
  highlightedSymbol = null,
  onHighlightSymbol,
  filterMode = 'internal',
  searchQuery: externalSearchQuery,
  onSearchChange,
  sortKey: externalSortKey,
  sortOrder: externalSortOrder,
  onSortChange,
  selectedQuadrant = 'ALL',
  onSelectQuadrant,
  q1Count,
  onResetFilters,
  activeFilterDescription,
  onExportCsv,
  tiled = false,
}) => {
  const [internalExchange, setInternalExchange] = useState<string>('ALL')
  const [internalSegment, setInternalSegment] = useState<'ALL' | 'BIG4' | 'TOP_PRIVATE' | 'MID_SMALL'>('ALL')
  const [changeHorizon, setChangeHorizon] = useState<'1D' | '1W' | '1M'>('1D')
  const [quickLookBank, setQuickLookBank] = useState<BankLeaderboardItem | null>(null)

  useEffect(() => {
    if (!quickLookBank) return
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        setQuickLookBank(null)
      }
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [quickLookBank])
  const [internalSearch, setInternalSearch] = useState('')
  const [internalSortKey, setInternalSortKey] = useState<ScreenerSortKey>('quant_score')
  const [internalSortOrder, setInternalSortOrder] = useState<ScreenerSortOrder>('desc')

  const isExternal = filterMode === 'external'
  const effectiveSearch = isExternal ? (externalSearchQuery ?? '') : internalSearch
  const [draftSearch, setDraftSearch] = useState(effectiveSearch)
  const debouncedDraftSearch = useDebounce(draftSearch, 150)

  useEffect(() => {
    setDraftSearch(effectiveSearch)
  }, [effectiveSearch])

  useEffect(() => {
    if (debouncedDraftSearch !== effectiveSearch) {
      if (isExternal && onSearchChange) onSearchChange(debouncedDraftSearch)
      else setInternalSearch(debouncedDraftSearch)
    }
  }, [debouncedDraftSearch, effectiveSearch, isExternal, onSearchChange])

  const effectiveSortKey = isExternal && externalSortKey ? externalSortKey : internalSortKey
  const effectiveSortOrder = isExternal && externalSortOrder ? externalSortOrder : internalSortOrder

  const setSearchValueImmediate = (val: string) => {
    setDraftSearch(val)
    if (isExternal && onSearchChange) onSearchChange(val)
    else setInternalSearch(val)
  }

  const updateSort = (key: ScreenerSortKey) => {
    const nextOrder: ScreenerSortOrder =
      effectiveSortKey === key ? (effectiveSortOrder === 'asc' ? 'desc' : 'asc') : 'desc'
    if (isExternal && onSortChange) onSortChange(key, nextOrder)
    else {
      setInternalSortKey(key)
      setInternalSortOrder(nextOrder)
    }
  }

  const setSortPreset = (key: ScreenerSortKey, order: ScreenerSortOrder) => {
    if (isExternal && onSortChange) onSortChange(key, order)
    else {
      setInternalSortKey(key)
      setInternalSortOrder(order)
    }
  }

  const processedItems = useMemo(() => {
    let result = [...items]

    if (!isExternal) {
      if (internalExchange !== 'ALL') {
        result = result.filter((item) => item.exchange === internalExchange)
      }
      if (internalSegment !== 'ALL') {
        result = result.filter((item) => item.segment === internalSegment)
      }
      if (effectiveSearch.trim()) {
        result = result.filter(
          (item) =>
            matchesVietnameseSearch(item.symbol, effectiveSearch) ||
            matchesVietnameseSearch(item.bank_name, effectiveSearch)
        )
      }
      result.sort((a, b) => {
        if (effectiveSortKey === 'symbol') {
          const sa = a.symbol || ''
          const sb = b.symbol || ''
          return effectiveSortOrder === 'asc' ? sa.localeCompare(sb) : sb.localeCompare(sa)
        }
        const rawA = a[effectiveSortKey]
        const rawB = b[effectiveSortKey]
        const numA =
          typeof rawA === 'number' && !Number.isNaN(rawA)
            ? rawA
            : effectiveSortOrder === 'asc'
            ? Infinity
            : -Infinity
        const numB =
          typeof rawB === 'number' && !Number.isNaN(rawB)
            ? rawB
            : effectiveSortOrder === 'asc'
            ? Infinity
            : -Infinity
        return effectiveSortOrder === 'asc' ? numA - numB : numB - numA
      })
    }

    return result
  }, [
    items,
    isExternal,
    internalExchange,
    internalSegment,
    effectiveSearch,
    effectiveSortKey,
    effectiveSortOrder,
  ])

  const renderSortIcon = (key: ScreenerSortKey) => {
    if (effectiveSortKey !== key) {
      return <ArrowUpDown className="w-3 h-3 text-[var(--text-muted)] inline ml-1 opacity-60" />
    }
    return effectiveSortOrder === 'asc' ? (
      <ArrowUp className="w-3 h-3 text-[var(--accent-tangerine)] inline ml-1" />
    ) : (
      <ArrowDown className="w-3 h-3 text-[var(--accent-tangerine)] inline ml-1" />
    )
  }

  const countDenominator = totalBankCount ?? items.length

  return (
    <section
      className={
        tiled
          ? 'bg-[var(--bg-surface)] p-3 space-y-2 transition-colors'
          : 'workstation-pane p-3.5 space-y-2.5 transition-colors'
      }
      aria-label="Bảng Screener định giá 27 ngân hàng"
    >
      {/* Top Header & Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-xs sm:text-sm font-bold uppercase tracking-wider font-mono text-slate-900 dark:text-[var(--text-primary)]">
              Screener Định Giá & Hiệu Suất 27 Ngân Hàng
            </h2>
            <span className="text-[10px] font-mono-tabular px-1.5 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-slate-700 dark:text-[var(--text-secondary)]">
              {processedItems.length}/{countDenominator} mã
            </span>
          </div>
          <p className="text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mt-0.5">
            Phiên EOD: {marketPeriod ?? 'Lakehouse Gold'} • Chuẩn hóa TTM: {bctcPeriod ?? 'Chưa cập nhật'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!isExternal && (
            <>
              <div className="flex bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)] text-[11px] font-mono">
                {[
                  { id: 'ALL' as const, label: 'Tất cả' },
                  { id: 'BIG4' as const, label: 'Quốc doanh' },
                  { id: 'TOP_PRIVATE' as const, label: 'TMCP Lớn' },
                  { id: 'MID_SMALL' as const, label: 'Vừa & Nhỏ' },
                ].map((seg) => (
                  <button
                    key={seg.id}
                    type="button"
                    onClick={() => setInternalSegment(seg.id)}
                    className={`px-2 py-0.5 rounded-[8px] transition cursor-pointer ${
                      internalSegment === seg.id
                        ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                        : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {seg.label}
                  </button>
                ))}
              </div>
              <div className="flex bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)] text-[11px] font-mono">
                {['ALL', 'HOSE', 'HNX', 'UPCOM'].map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    onClick={() => setInternalExchange(ex)}
                    className={`px-2 py-0.5 rounded-[8px] transition cursor-pointer ${
                      internalExchange === ex
                        ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                        : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {ex === 'ALL' ? '3 Sàn' : ex}
                  </button>
                ))}
              </div>
            </>
          )}

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="text"
              aria-label="Tìm mã hoặc tên ngân hàng trong Screener"
              placeholder="Tìm mã hoặc tên ngân hàng..."
              value={draftSearch}
              onChange={(e) => setDraftSearch(e.target.value)}
              className="pl-8 pr-7 py-1.5 rounded-[8px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-xs text-slate-900 dark:text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] w-48 sm:w-56 font-mono transition-colors"
            />
            {draftSearch && (
              <button
                type="button"
                onClick={() => setSearchValueImmediate('')}
                className="absolute right-1.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-slate-700 dark:hover:text-[var(--text-primary)] p-1 min-w-[24px] min-h-[24px] inline-flex items-center justify-center rounded-[6px] cursor-pointer"
                title="Xóa tìm kiếm"
                aria-label="Xóa tìm kiếm"
              >
                <X className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            )}
          </div>

          {onExportCsv && (
            <button
              type="button"
              onClick={onExportCsv}
              className="px-2.5 py-1.5 rounded-[8px] bg-slate-50 hover:bg-slate-100 dark:bg-[var(--bg-surface-subtle)] dark:hover:bg-[var(--bg-hover)] border border-slate-200 dark:border-[var(--border-hairline)] text-xs text-slate-700 dark:text-[var(--text-primary)] font-mono transition-colors flex items-center gap-1.5 cursor-pointer shrink-0"
              title={`Xuất ${processedItems.length} ngân hàng đang lọc ra tệp CSV`}
            >
              <Download className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" aria-hidden="true" />
              <span className="hidden sm:inline">Xuất CSV</span>
              <span className="text-[10px] text-slate-600 dark:text-[var(--text-secondary)] font-bold">({processedItems.length})</span>
            </button>
          )}
        </div>
      </div>

      {/* Thanh sắp xếp nhanh */}
      <div className="flex flex-wrap items-center justify-between gap-2 py-1.5 border-t border-slate-100 dark:border-[var(--border-hairline)] text-xs font-mono">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)] mr-1">
            Sắp xếp nhanh:
          </span>
          <button
            type="button"
            aria-pressed={effectiveSortKey === 'quant_score' && selectedQuadrant === 'ALL'}
            onClick={() => {
              setSortPreset('quant_score', 'desc')
              onResetFilters?.()
            }}
            className={`px-2.5 py-1 rounded-[8px] text-[11px] transition cursor-pointer border ${
              effectiveSortKey === 'quant_score' && selectedQuadrant === 'ALL'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                : 'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] border-slate-200 dark:border-[var(--border-hairline)] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)]'
            }`}
          >
            Tất cả ({countDenominator})
          </button>
          <button
            type="button"
            aria-pressed={effectiveSortKey === 'daily_change_pct' && effectiveSortOrder === 'desc'}
            onClick={() => setSortPreset('daily_change_pct', 'desc')}
            className={`px-2.5 py-1 rounded-[8px] text-[11px] transition cursor-pointer border ${
              effectiveSortKey === 'daily_change_pct' && effectiveSortOrder === 'desc'
                ? 'bg-[var(--bull-mint)] text-white dark:text-[#090d11] font-bold border-transparent'
                : 'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-emerald-700 dark:text-[var(--bull-mint)] border-slate-200 dark:border-[var(--border-hairline)] hover:bg-[var(--bull-mint-soft)]'
            }`}
          >
            Tăng mạnh
          </button>
          <button
            type="button"
            aria-pressed={effectiveSortKey === 'daily_change_pct' && effectiveSortOrder === 'asc'}
            onClick={() => setSortPreset('daily_change_pct', 'asc')}
            className={`px-2.5 py-1 rounded-[8px] text-[11px] transition cursor-pointer border ${
              effectiveSortKey === 'daily_change_pct' && effectiveSortOrder === 'asc'
                ? 'bg-[var(--bear-coral)] text-white dark:text-[#090d11] font-bold border-transparent'
                : 'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-rose-700 dark:text-[var(--bear-coral)] border-slate-200 dark:border-[var(--border-hairline)] hover:bg-[var(--bear-coral-soft)]'
            }`}
          >
            Giảm mạnh
          </button>
          <button
            type="button"
            aria-pressed={effectiveSortKey === 'volume'}
            onClick={() => setSortPreset('volume', 'desc')}
            className={`px-2.5 py-1 rounded-[8px] text-[11px] transition cursor-pointer border ${
              effectiveSortKey === 'volume'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                : 'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] border-slate-200 dark:border-[var(--border-hairline)] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)]'
            }`}
          >
            Thanh khoản cao
          </button>
          <div
            className="inline-flex items-center rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 ml-1"
            role="group"
            aria-label="Khung thời gian biến động giá"
          >
            {(['1D', '1W', '1M'] as const).map((h) => (
              <button
                key={h}
                type="button"
                aria-pressed={changeHorizon === h}
                onClick={() => setChangeHorizon(h)}
                className={`px-1.5 py-0.5 rounded-[6px] text-[10.5px] font-mono font-semibold cursor-pointer ${
                  changeHorizon === h
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11]'
                    : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                }`}
              >
                {h}
              </button>
            ))}
          </div>
          {onSelectQuadrant && (
            <button
              type="button"
              onClick={() => onSelectQuadrant(selectedQuadrant === 'Q1' ? 'ALL' : 'Q1')}
              className={`px-2.5 py-1 rounded-[8px] text-[11px] transition cursor-pointer border ${
                selectedQuadrant === 'Q1'
                  ? 'bg-[var(--accent-gold)] text-white dark:text-[#090d11] font-bold border-transparent'
                  : 'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-amber-800 dark:text-[var(--accent-gold)] border-slate-200 dark:border-[var(--border-hairline)] hover:bg-[var(--accent-gold-soft)]'
              }`}
            >
              Vùng Q1 (P/B thấp, ROE cao{typeof q1Count === 'number' ? `: ${q1Count} mã` : ''})
            </button>
          )}
        </div>

        {onResetFilters && activeFilterDescription && (
          <button
            type="button"
            onClick={onResetFilters}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-[var(--bear-coral-soft)] text-rose-700 dark:text-[var(--bear-coral)] border border-[var(--bear-coral)]/30 text-[11px] font-semibold cursor-pointer"
          >
            <RotateCcw className="w-3 h-3" aria-hidden="true" />
            <span>Đặt lại lọc</span>
          </button>
        )}
      </div>

      {/* 14-Column Screener Table */}
      {processedItems.length === 0 && !loading ? (
        <NoDataCure
          title="Không tìm thấy ngân hàng nào phù hợp"
          description={
            activeFilterDescription ||
            'Bộ lọc hoặc từ khóa tìm kiếm hiện tại không khớp với ngân hàng nào.'
          }
          primaryCtaLabel={onResetFilters ? 'Đặt lại toàn bộ bộ lọc' : undefined}
          onPrimaryCta={onResetFilters}
        />
      ) : (
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto border border-slate-200 dark:border-[var(--border-hairline)] rounded-[6px]">
          <table className="w-full text-left text-xs font-mono border-collapse">
            <thead className="sticky top-0 bg-slate-50 dark:bg-[var(--bg-surface)] z-10 border-b border-slate-200 dark:border-[var(--border-hairline)]">
              <tr className="text-slate-600 dark:text-[var(--text-secondary)] text-[10px] font-bold tracking-wider uppercase select-none">
                {/* 1. # */}
                <th scope="col" className="py-1.5 px-2 text-center w-9">
                  #
                </th>
                {/* 2. Ngân hàng */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'symbol' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-left"
                >
                  <button
                    type="button"
                    onClick={() => updateSort('symbol')}
                    className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)]"
                  >
                    <span>Ngân hàng</span>
                    {renderSortIcon('symbol')}
                  </button>
                </th>
                {/* 3. Sàn */}
                <th scope="col" className="py-1.5 px-1.5 text-center">
                  Sàn
                </th>
                {/* 4. Giá khớp */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'close' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <button
                    type="button"
                    onClick={() => updateSort('close')}
                    className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)] ml-auto"
                  >
                    <span>Giá khớp (k₫)</span>
                    {renderSortIcon('close')}
                  </button>
                </th>
                {/* 5. Biến động (%) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'daily_change_pct' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <button
                    type="button"
                    onClick={() => updateSort('daily_change_pct')}
                    className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)] ml-auto"
                  >
                    <span>Biến động ({changeHorizon})</span>
                    {renderSortIcon('daily_change_pct')}
                  </button>
                </th>
                {/* 6. Vốn hóa (Tỷ) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'market_cap' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <button
                    type="button"
                    onClick={() => updateSort('market_cap')}
                    className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)] ml-auto"
                  >
                    <span>Vốn hóa (Tỷ)</span>
                    {renderSortIcon('market_cap')}
                  </button>
                </th>
                {/* 7. Xu hướng 30P */}
                <th scope="col" className="py-1.5 px-1.5 text-center">
                  Xu hướng 30P
                </th>
                {/* 8. P/B (x) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'pb' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <div className="inline-flex items-center gap-1 justify-end ml-auto">
                    <button
                      type="button"
                      onClick={() => updateSort('pb')}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)]"
                    >
                      <span>P/B</span>
                      {renderSortIcon('pb')}
                    </button>
                    <MetricTooltip metric="PB" align="right" />
                  </div>
                </th>
                {/* 9. P/E (x) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'pe' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <div className="inline-flex items-center gap-1 justify-end ml-auto">
                    <button
                      type="button"
                      onClick={() => updateSort('pe')}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)]"
                    >
                      <span>P/E</span>
                      {renderSortIcon('pe')}
                    </button>
                    <MetricTooltip metric="PE" align="right" />
                  </div>
                </th>
                {/* 10. ROE (%) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'roe' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <div className="inline-flex items-center gap-1 justify-end ml-auto">
                    <button
                      type="button"
                      onClick={() => updateSort('roe')}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)]"
                    >
                      <span>ROE</span>
                      {renderSortIcon('roe')}
                    </button>
                    <MetricTooltip metric="ROE" align="right" />
                  </div>
                </th>
                {/* 11. NIM (%) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'nim' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <div className="inline-flex items-center gap-1 justify-end ml-auto">
                    <button
                      type="button"
                      onClick={() => updateSort('nim')}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)]"
                    >
                      <span>NIM</span>
                      {renderSortIcon('nim')}
                    </button>
                    <MetricTooltip metric="NIM" align="right" />
                  </div>
                </th>
                {/* 12. CASA (%) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'casa' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <div className="inline-flex items-center gap-1 justify-end ml-auto">
                    <button
                      type="button"
                      onClick={() => updateSort('casa')}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)]"
                    >
                      <span>CASA</span>
                      {renderSortIcon('casa')}
                    </button>
                    <MetricTooltip metric="CASA" align="right" />
                  </div>
                </th>
                {/* 13. NPL (%) */}
                <th
                  scope="col"
                  aria-sort={effectiveSortKey === 'npl' ? (effectiveSortOrder === 'asc' ? 'ascending' : 'descending') : 'none'}
                  className="py-1.5 px-2 text-right"
                >
                  <div className="inline-flex items-center gap-1 justify-end ml-auto">
                    <button
                      type="button"
                      onClick={() => updateSort('npl')}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-slate-900 dark:hover:text-[var(--text-primary)]"
                    >
                      <span>NPL</span>
                      {renderSortIcon('npl')}
                    </button>
                    <MetricTooltip metric="NPL" align="right" />
                  </div>
                </th>
                {/* 14. NN Ròng 10P */}
                <th scope="col" className="py-1.5 px-2 text-right" title="Giá trị mua/bán ròng Khối ngoại 10 phiên gần nhất (tỷ VND)">
                  NN Ròng 10P
                </th>
                {/* 15. Thao tác */}
                <th scope="col" className="py-1.5 px-2 text-center">
                  Thao tác
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)] font-mono-tabular">
              {loading && processedItems.length === 0 ? (
                <tr>
                  <td colSpan={15} className="py-8 text-center text-[var(--text-secondary)]">
                    <div className="flex items-center justify-center gap-2">
                      <RefreshCw className="w-4 h-4 animate-spin text-[var(--accent-tangerine)]" />
                      <span>Đang tải ma trận định giá 27 ngân hàng...</span>
                    </div>
                  </td>
                </tr>
              ) : (
                processedItems.map((b, idx) => {
                  const activeChangePct =
                    changeHorizon === '1W'
                      ? b.change_1w_pct ?? null
                      : changeHorizon === '1M'
                      ? b.change_1m_pct ?? null
                      : b.daily_change_pct
                  const isPositive = (activeChangePct ?? 0) >= 0
                  const isHighlighted = highlightedSymbol === b.symbol
                  const quadrantTag = getQuadrantShortTag(b.pb, b.roe, medianPb, medianRoe)
                  const pbBarRatio =
                    b.pb != null && medianPb != null && medianPb > 0
                      ? Math.min(100, Math.max(8, (b.pb / (medianPb * 2)) * 100))
                      : null

                  return (
                    <tr
                      key={b.symbol}
                      id={`bank-row-${b.symbol}`}
                      onMouseEnter={() => onHighlightSymbol?.(b.symbol)}
                      onMouseLeave={() => onHighlightSymbol?.(null)}
                      onClick={() => onSelectSymbol?.(b.symbol)}
                      className={`kestro-table-row h-[36px] cursor-pointer group even:bg-slate-50/40 dark:even:bg-[var(--bg-surface-subtle)]/40 ${
                        isHighlighted
                          ? 'bg-[var(--accent-tangerine-soft)] border-l-2 border-[var(--accent-tangerine)]'
                          : 'hover:bg-slate-100/70 dark:hover:bg-[var(--bg-hover)]'
                      }`}
                    >
                      {/* 1. # */}
                      <td className="py-0.5 px-2 text-center text-[10px] text-[var(--text-muted)]">
                        {String(idx + 1).padStart(2, '0')}
                      </td>

                      {/* 2. Ngân hàng */}
                      <td className="py-0.5 px-2 text-left">
                        <div className="flex items-center gap-1.5">
                          <div className="w-5 h-5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] flex items-center justify-center font-mono font-bold text-[9.5px] text-slate-700 dark:text-[var(--text-secondary)] group-hover:bg-[var(--accent-tangerine)] group-hover:text-white dark:group-hover:text-[#090d11] transition-colors shrink-0">
                            {b.symbol.slice(0, 2)}
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1 leading-[14px]">
                              <button
                                type="button"
                                aria-label={`Mở phân tích ngân hàng ${b.symbol} - ${b.bank_name}`}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  onSelectSymbol?.(b.symbol)
                                }}
                                className="font-bold text-xs leading-[14px] text-slate-900 dark:text-[var(--text-primary)] group-hover:text-[var(--accent-tangerine)] hover:underline transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--accent-tangerine)] rounded-[6px]"
                              >
                                {b.symbol}
                              </button>
                              {quadrantTag && (
                                <span
                                  className={`text-[8.5px] leading-[12px] font-bold px-1 rounded-[6px] border ${quadrantTag.style}`}
                                  title={quadrantTag.title}
                                >
                                  {quadrantTag.id}
                                </span>
                              )}
                            </div>
                            <div className="text-[9.5px] text-[var(--text-muted)] font-sans truncate max-w-[130px] leading-[10px] mt-0.5">
                              {b.bank_name}
                            </div>
                          </div>
                        </div>
                      </td>

                      {/* 3. Sàn */}
                      <td className="py-0.5 px-1.5 text-center">
                        <span className="px-1.5 py-0.5 rounded-[8px] text-[9.5px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-slate-600 dark:text-[var(--text-secondary)]">
                          {b.exchange}
                        </span>
                      </td>

                      {/* 4. Giá khớp */}
                      <td className="py-0.5 px-2 text-right font-bold text-xs text-slate-900 dark:text-[var(--text-primary)]">
                        {b.close != null ? b.close.toLocaleString('vi-VN') : '—'}
                      </td>

                      {/* 5. Biến động (%) */}
                      <td className="py-0.5 px-2 text-right">
                        <span
                          className={`inline-block px-1.5 py-0.5 rounded-[6px] text-[10.5px] font-bold border ${
                            activeChangePct == null
                              ? 'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-[var(--text-muted)] border-slate-200 dark:border-[var(--border-hairline)]'
                              : isPositive
                              ? 'bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-200 dark:border-[var(--bull-mint)]/30'
                              : 'bg-rose-50 dark:bg-[var(--bear-coral-soft)] text-rose-700 dark:text-[var(--bear-coral)] border-rose-200 dark:border-[var(--bear-coral)]/30'
                          }`}
                        >
                          {activeChangePct == null
                            ? '—'
                            : `${isPositive ? '+' : ''}${activeChangePct.toFixed(2)}%`}
                        </span>
                      </td>

                      {/* 6. Vốn hóa (Tỷ) */}
                      <td className="py-1 px-2 text-right text-xs text-slate-700 dark:text-[var(--text-secondary)]">
                        {b.market_cap != null && b.market_cap > 0
                          ? Math.round(b.market_cap).toLocaleString('vi-VN')
                          : '—'}
                      </td>

                      {/* 7. Xu hướng 30P */}
                      <td className="py-1 px-1.5 text-center" onClick={(e) => e.stopPropagation()}>
                        <InCellSparkline
                          data={b.sparkline_30d}
                          width={64}
                          height={16}
                          title={`${b.symbol} 30 phiên gần nhất`}
                        />
                      </td>

                      {/* 8. P/B (x) + 2px Benchmark Bar vs Median */}
                      <td
                        className="py-1 px-2 text-right text-xs font-medium text-slate-900 dark:text-[var(--text-primary)]"
                        title={
                          b.pb != null && medianPb != null
                            ? `P/B ${b.pb.toFixed(2)}x (${b.pb < medianPb ? 'Thấp hơn' : 'Cao hơn'} trung vị ${medianPb.toFixed(2)}x)`
                            : undefined
                        }
                      >
                        {b.pb != null ? (
                          <div className="inline-flex flex-col items-end w-12 ml-auto">
                            <span>{b.pb.toFixed(2)}x</span>
                            {pbBarRatio !== null && (
                              <div className="relative w-full h-[2px] bg-slate-200 dark:bg-[var(--bg-surface-subtle)] mt-0.5 overflow-hidden">
                                <div
                                  className={`h-full ${
                                    medianPb != null && b.pb < medianPb
                                      ? 'bg-[var(--bull-mint)]'
                                      : 'bg-[var(--accent-gold)]'
                                  }`}
                                  style={{ width: `${pbBarRatio}%` }}
                                />
                              </div>
                            )}
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* 9. P/E (x) */}
                      <td className="py-1 px-2 text-right text-xs text-slate-700 dark:text-[var(--text-secondary)]">
                        {b.pe != null ? `${b.pe.toFixed(1)}x` : '—'}
                      </td>

                      {/* 10. ROE (%) */}
                      <td className="py-1 px-2 text-right text-xs text-slate-900 dark:text-[var(--text-primary)]">
                        {b.roe != null ? (
                          <div className="inline-flex items-center justify-end gap-1.5 ml-auto">
                            <span>{b.roe.toFixed(1)}%</span>
                            <div className="w-5 h-1 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] overflow-hidden">
                              <div
                                className="h-full bg-[var(--bull-mint)]"
                                style={{ width: `${Math.min(100, Math.max(8, (b.roe / 30) * 100))}%` }}
                              />
                            </div>
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* 11. NIM (%) */}
                      <td className="py-1 px-2 text-right text-xs text-slate-700 dark:text-[var(--text-secondary)]">
                        {b.nim != null ? (
                          <div className="inline-flex items-center justify-end gap-1.5 ml-auto">
                            <span>{b.nim.toFixed(2)}%</span>
                            <div className="w-5 h-1 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] overflow-hidden">
                              <div
                                className="h-full bg-[var(--accent-tangerine)]"
                                style={{ width: `${Math.min(100, Math.max(8, (b.nim / 6) * 100))}%` }}
                              />
                            </div>
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* 12. CASA (%) */}
                      <td className="py-1 px-2 text-right text-xs text-slate-700 dark:text-[var(--text-secondary)]">
                        {b.casa != null ? (
                          <div className="inline-flex flex-col items-end leading-tight ml-auto">
                            <div className="inline-flex items-center justify-end gap-1.5">
                              <span>{b.casa.toFixed(1)}%</span>
                              <div className="w-5 h-1 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] overflow-hidden">
                                <div
                                  className="h-full bg-[var(--accent-gold)]"
                                  style={{ width: `${Math.min(100, Math.max(8, (b.casa / 50) * 100))}%` }}
                                />
                              </div>
                            </div>
                            {renderCarriedPeriodTag(b.casa_period, b.is_casa_carried_forward)}
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* 13. NPL (%) */}
                      <td className="py-1 px-2 text-right text-xs">
                        {b.npl != null ? (
                          <div className="inline-flex flex-col items-end leading-tight ml-auto">
                            <div className="inline-flex items-center justify-end gap-1.5">
                              <span
                                className={
                                  b.npl <= 1.5
                                    ? 'text-emerald-700 dark:text-[var(--bull-mint)] font-semibold'
                                    : b.npl > 3.0
                                    ? 'text-rose-700 dark:text-[var(--bear-coral)] font-bold'
                                    : 'text-slate-700 dark:text-[var(--text-secondary)]'
                                }
                              >
                                {b.npl.toFixed(2)}%
                              </span>
                              <div className="w-5 h-1 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] overflow-hidden">
                                <div
                                  className={`h-full ${
                                    b.npl <= 1.5
                                      ? 'bg-[var(--bull-mint)]'
                                      : b.npl > 3.0
                                      ? 'bg-[var(--bear-coral)]'
                                      : 'bg-[var(--warn-amber)]'
                                  }`}
                                  style={{ width: `${Math.min(100, Math.max(8, (b.npl / 4) * 100))}%` }}
                                />
                              </div>
                            </div>
                            {renderCarriedPeriodTag(b.npl_period, b.is_npl_carried_forward)}
                          </div>
                        ) : (
                          '—'
                        )}
                      </td>

                      {/* 14. NN Ròng 10P (tỷ VND) */}
                      <td className="py-1 px-2 text-right text-xs font-mono tabular-nums">
                        {b.foreign_net_10d != null ? (
                          <span
                            className={
                              b.foreign_net_10d >= 0
                                ? 'text-emerald-700 dark:text-[var(--bull-mint)] font-semibold'
                                : 'text-rose-700 dark:text-[var(--bear-coral)] font-semibold'
                            }
                          >
                            {b.foreign_net_10d >= 0 ? '+' : ''}
                            {b.foreign_net_10d.toFixed(1)}tỷ
                          </span>
                        ) : (
                          <span className="text-[var(--text-muted)]">—</span>
                        )}
                      </td>

                      {/* 15. Thao tác */}
                      <td className="py-1 px-2 text-center" onClick={(e) => e.stopPropagation()}>
                        <div className="inline-flex items-center justify-center gap-1">
                          <button
                            type="button"
                            onClick={() => setQuickLookBank(b)}
                            className="p-1 rounded-[6px] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] text-slate-500 hover:text-[var(--accent-tangerine)] cursor-pointer"
                            title={`Xem nhanh ${b.symbol}`}
                            aria-label={`Xem nhanh ${b.symbol}`}
                          >
                            <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            onClick={() => onSelectSymbol?.(b.symbol)}
                            className="inline-flex items-center gap-1 px-2 py-0.5 min-h-[24px] rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] hover:bg-[var(--accent-tangerine)] text-slate-700 dark:text-[var(--text-primary)] hover:text-white dark:hover:text-[#090d11] border border-slate-200 dark:border-[var(--border-hairline)] text-[10.5px] font-semibold cursor-pointer"
                            title={`Mở trạm phân tích kỹ thuật ${b.symbol}`}
                            aria-label={`Mở trạm phân tích kỹ thuật ${b.symbol}`}
                          >
                            <span>Mở</span>
                            <ArrowUpRight className="w-3 h-3" aria-hidden="true" />
                          </button>
                          {onOpenFinancials && (
                            <button
                              type="button"
                              onClick={() => onOpenFinancials(b.symbol)}
                              className="p-1 rounded-[6px] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] text-slate-500 hover:text-[var(--accent-tangerine)] transition cursor-pointer"
                              title={`Xem BCTC ${b.symbol}`}
                              aria-label={`Xem BCTC ${b.symbol}`}
                            >
                              <FileText className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Footer Info */}
      <div className="flex flex-wrap items-center justify-between pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] gap-2">
        <span>
          Hiển thị {processedItems.length} / {countDenominator} ngân hàng niêm yết • Kỳ BCTC: {bctcPeriod ?? 'Chưa cập nhật'}
        </span>
        <div className="flex items-center gap-3">
          <span className="hidden sm:inline text-[var(--text-muted)]">
            Chọn hàng hoặc bấm Mở để truy cập biểu đồ nến & CAMELS
          </span>
          {effectiveSearch && (
            <button
              type="button"
              onClick={() => setSearchValueImmediate('')}
              className="text-orange-700 dark:text-[var(--accent-tangerine)] hover:underline cursor-pointer font-semibold"
            >
              Xóa tìm kiếm
            </button>
          )}
        </div>
      </div>

      {/* Kestro Quick Look Modal */}
      {quickLookBank && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 backdrop-blur-[2px] p-4"
          onClick={() => setQuickLookBank(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Xem nhanh ${quickLookBank.symbol} - ${quickLookBank.bank_name}`}
            className="kestro-modal-enter w-full max-w-md rounded-[12px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-bold font-mono text-[var(--accent-tangerine)]">
                    {quickLookBank.symbol}
                  </span>
                  <span className="px-1.5 py-0.5 rounded-[6px] text-[10px] font-mono border border-[var(--border-hairline)] text-[var(--text-secondary)]">
                    {quickLookBank.exchange}
                  </span>
                </div>
                <div className="text-xs text-[var(--text-secondary)] mt-0.5">
                  {quickLookBank.bank_name}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setQuickLookBank(null)}
                aria-label={`Đóng xem nhanh ${quickLookBank.symbol}`}
                className="p-1 rounded-[6px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <div className="p-4 grid grid-cols-2 gap-2.5 text-xs">
              <div className="p-2.5 rounded-[6px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Giá đóng cửa</div>
                <div className="text-sm font-bold font-mono-tabular text-[var(--text-primary)] mt-0.5">
                  {quickLookBank.close != null ? quickLookBank.close.toLocaleString('vi-VN') : '—'}
                </div>
              </div>
              <div className="p-2.5 rounded-[6px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Định giá P/B</div>
                <div className="text-sm font-bold font-mono-tabular text-[var(--text-primary)] mt-0.5">
                  {quickLookBank.pb != null ? quickLookBank.pb.toFixed(2) : '—'}
                </div>
              </div>
              <div className="p-2.5 rounded-[6px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">ROE / NIM</div>
                <div className="text-sm font-bold font-mono-tabular text-[var(--text-primary)] mt-0.5">
                  {quickLookBank.roe != null ? `${quickLookBank.roe.toFixed(1)}%` : '—'} /{' '}
                  {quickLookBank.nim != null ? `${quickLookBank.nim.toFixed(2)}%` : '—'}
                </div>
              </div>
              <div className="p-2.5 rounded-[6px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
                <div className="text-[10px] uppercase text-[var(--text-muted)]">Nợ xấu (NPL) · CASA</div>
                <div className="text-sm font-bold font-mono-tabular text-[var(--text-primary)] mt-0.5">
                  {quickLookBank.npl != null
                    ? `${quickLookBank.npl.toFixed(2)}%${quickLookBank.is_npl_carried_forward && quickLookBank.npl_period ? ` (${quickLookBank.npl_period})` : ''}`
                    : '—'}{' '}
                  ·{' '}
                  {quickLookBank.casa != null
                    ? `${quickLookBank.casa.toFixed(1)}%${quickLookBank.is_casa_carried_forward && quickLookBank.casa_period ? ` (${quickLookBank.casa_period})` : ''}`
                    : '—'}
                </div>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2 px-4 py-3 border-t border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
              {onOpenFinancials && (
                <button
                  type="button"
                  onClick={() => {
                    const sym = quickLookBank.symbol
                    setQuickLookBank(null)
                    onOpenFinancials(sym)
                  }}
                  className="px-3 py-1.5 rounded-[8px] border border-[var(--border-hairline)] text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                >
                  Xem BCTC
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  const sym = quickLookBank.symbol
                  setQuickLookBank(null)
                  onSelectSymbol?.(sym)
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[8px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] text-xs font-bold hover:opacity-90"
              >
                <span>Mở phân tích mã</span>
                <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
export default LeaderboardTable
