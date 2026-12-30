import React, { useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useLeaderboard } from '../queries/useMarketData'

interface MicroTickerRibbonProps {
  onSelectSymbol?: (symbol: string) => void
}

const TOP_LIQUID_SYMBOLS = ['VCB', 'BID', 'CTG', 'TCB', 'MBB', 'VPB', 'ACB', 'HDB']
const PAGE_SIZE = 4

export const MicroTickerRibbon: React.FC<MicroTickerRibbonProps> = ({ onSelectSymbol }) => {
  const { data: leaderboard = [] } = useLeaderboard()
  const [pageIndex, setPageIndex] = useState(0)

  const displayBanks = React.useMemo(() => {
    if (leaderboard.length === 0) return []
    // Ưu tiên hiển thị 8 mã thanh khoản / vốn hóa dẫn dắt toàn ngành
    const matched = TOP_LIQUID_SYMBOLS.map((sym) =>
      leaderboard.find((b) => b.symbol.toUpperCase() === sym)
    ).filter((b): b is NonNullable<typeof b> => Boolean(b))

    return matched.length > 0 ? matched : leaderboard.slice(0, 8)
  }, [leaderboard])

  if (displayBanks.length === 0) return null

  const hasMultiplePages = displayBanks.length > PAGE_SIZE
  const totalPages = Math.max(1, Math.ceil(displayBanks.length / PAGE_SIZE))
  const safePage = pageIndex >= totalPages ? 0 : pageIndex
  const visibleBanks = hasMultiplePages
    ? displayBanks.slice(safePage * PAGE_SIZE, safePage * PAGE_SIZE + PAGE_SIZE)
    : displayBanks

  return (
    <nav
      aria-label="Dải thị giá trực tiếp 8 ngân hàng hàng đầu"
      className="hidden lg:flex items-center divide-x divide-[var(--border-hairline)] border border-[var(--border-hairline)] rounded-[8px] h-7 overflow-hidden font-mono text-xs shrink-0 select-none bg-[var(--bg-surface-subtle)]"
    >
      {hasMultiplePages && (
        <button
          type="button"
          onClick={() => setPageIndex((prev) => (prev - 1 + totalPages) % totalPages)}
          aria-label="Xem nhóm mã ngân hàng trước đó"
          title={`Nhóm ${safePage + 1}/${totalPages} — Bấm để xem nhóm trước`}
          className="flex items-center justify-center w-5 h-full text-[var(--text-muted)] hover:text-[var(--accent-tangerine)] hover:bg-[var(--bg-elevated-hover)] transition-colors cursor-pointer shrink-0 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--accent-tangerine)]"
        >
          <ChevronLeft className="w-3 h-3" aria-hidden="true" />
        </button>
      )}

      {visibleBanks.map((bank, idx) => {
        const isPositive = bank.daily_change_pct >= 0
        const compactPrice =
          bank.close != null
            ? bank.close < 500
              ? bank.close.toFixed(1)
              : bank.close.toLocaleString('vi-VN')
            : '—'
        const fullPrice =
          bank.close != null
            ? bank.close < 500
              ? (bank.close * 1000).toLocaleString('vi-VN')
              : bank.close.toLocaleString('vi-VN')
            : '—'
        // Ở màn hình lg-xl (1024px-1399px), ẩn mã thứ 4 trong trang để đảm bảo 0px tràn ngang tại 1280px
        const responsiveVisibility = idx === 3 ? 'hidden min-[1400px]:flex' : 'flex'

        return (
          <button
            key={bank.symbol}
            type="button"
            onClick={() => onSelectSymbol?.(bank.symbol)}
            aria-label={`Mở mã ${bank.symbol}, giá ${fullPrice}, biến động ${isPositive ? '+' : ''}${bank.daily_change_pct.toFixed(2)}%`}
            className={`${responsiveVisibility} items-center space-x-1 px-2 h-full hover:bg-[var(--bg-elevated-hover)] hover:text-[var(--accent-tangerine)] transition-colors shrink-0 group cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--accent-tangerine)]`}
            title={`${bank.symbol} - ${bank.bank_name}: ${fullPrice} VND (${isPositive ? '+' : ''}${bank.daily_change_pct.toFixed(2)}%)`}
          >
            <span className="font-bold text-[11px] text-slate-800 dark:text-[var(--text-primary)] group-hover:text-[var(--accent-tangerine)] transition-colors">
              {bank.symbol}
            </span>
            <span className="text-[10.5px] font-mono-tabular text-slate-600 dark:text-[var(--text-secondary)]">
              {compactPrice}
            </span>
            <span
              className={`text-[10px] font-mono-tabular font-semibold ${
                isPositive
                  ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                  : 'text-rose-700 dark:text-[var(--bear-coral)]'
              }`}
            >
              {isPositive ? '+' : ''}
              {bank.daily_change_pct.toFixed(1)}%
            </span>
          </button>
        )
      })}

      {hasMultiplePages && (
        <button
          type="button"
          onClick={() => setPageIndex((prev) => (prev + 1) % totalPages)}
          aria-label="Xem nhóm mã ngân hàng tiếp theo"
          title={`Nhóm ${safePage + 1}/${totalPages} — Bấm để xem nhóm tiếp theo`}
          className="flex items-center justify-center w-5 h-full text-[var(--text-muted)] hover:text-[var(--accent-tangerine)] hover:bg-[var(--bg-elevated-hover)] transition-colors cursor-pointer shrink-0 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--accent-tangerine)]"
        >
          <ChevronRight className="w-3 h-3" aria-hidden="true" />
        </button>
      )}
    </nav>
  )
}
