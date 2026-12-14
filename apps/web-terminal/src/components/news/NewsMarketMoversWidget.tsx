/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Top Banking Stock Movers Widget (Sidebar Financial Widget)
 */

import React, { useState } from 'react'
import { TrendingUp, TrendingDown, Activity } from 'lucide-react'
import { useMovers } from '../../queries/useMarketData'

export interface NewsMarketMoversWidgetProps {
  onSelectSymbol?: (symbol: string) => void
}

export const NewsMarketMoversWidget: React.FC<NewsMarketMoversWidgetProps> = ({
  onSelectSymbol,
}) => {
  const { data: movers, isLoading } = useMovers()
  const [tab, setTab] = useState<'gainers' | 'losers' | 'volume'>('gainers')

  const items = React.useMemo(() => {
    if (!movers) return []
    if (tab === 'gainers') return movers.gainers || []
    if (tab === 'losers') return movers.losers || []
    return movers.volume_leaders || []
  }, [movers, tab])

  return (
    <div className="workstation-pane rounded-[2px] p-4">
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-[var(--border-hairline)]">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-[var(--accent-tangerine)]" aria-hidden="true" />
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)] font-mono">
            Biến động cổ phiếu ngân hàng
          </h3>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-1 mt-2.5 mb-3 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] p-0.5 rounded-[3px] text-[11px] font-semibold">
        <button
          type="button"
          onClick={() => setTab('gainers')}
          className={`flex-1 py-1 rounded-[2px] text-center transition cursor-pointer ${
            tab === 'gainers'
              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
              : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
          }`}
        >
          Tăng mạnh
        </button>
        <button
          type="button"
          onClick={() => setTab('losers')}
          className={`flex-1 py-1 rounded-[2px] text-center transition cursor-pointer ${
            tab === 'losers'
              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
              : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
          }`}
        >
          Giảm mạnh
        </button>
        <button
          type="button"
          onClick={() => setTab('volume')}
          className={`flex-1 py-1 rounded-[2px] text-center transition cursor-pointer ${
            tab === 'volume'
              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
              : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
          }`}
        >
          Thanh khoản cao
        </button>
      </div>

      {/* Table rows */}
      <div className="space-y-1.5 min-h-[160px]">
        {isLoading ? (
          <div className="space-y-2 py-4">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-7 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] animate-pulse rounded-[2px]" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="py-6 text-center text-xs text-[var(--text-muted)] font-mono">
            Chưa có dữ liệu phiên hôm nay
          </div>
        ) : (
          items.slice(0, 5).map((m) => {
            const isPositive = m.metric_val > 0
            const isNegative = m.metric_val < 0

            return (
              <div
                key={m.symbol}
                onClick={() => onSelectSymbol?.(m.symbol)}
                className="flex items-center justify-between px-2.5 py-1.5 rounded-[2px] hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition cursor-pointer group"
              >
                <div className="flex items-center gap-2">
                  <span className="font-mono font-bold text-xs text-slate-900 dark:text-[var(--text-primary)] group-hover:text-orange-800 dark:group-hover:text-[var(--accent-tangerine)]">
                    {m.symbol}
                  </span>
                  <span className="text-[11px] text-[var(--text-muted)] font-mono hidden sm:inline truncate max-w-[90px]">
                    {m.bank_name}
                  </span>
                </div>

                <div className="flex items-center gap-3 font-mono-tabular text-xs">
                  <span className="text-slate-700 dark:text-[var(--text-secondary)]">
                    {(m.close || 0).toLocaleString('vi-VN')}
                  </span>
                  <span
                    className={`flex items-center gap-0.5 text-[11px] font-bold px-1.5 py-0.5 rounded-[2px] ${
                      isPositive
                        ? 'text-emerald-700 dark:text-[var(--bull-mint)] bg-emerald-50 dark:bg-[var(--bull-mint-soft)]'
                        : isNegative
                        ? 'text-rose-700 dark:text-[var(--bear-coral)] bg-rose-50 dark:bg-[var(--bear-coral-soft)]'
                        : 'text-slate-600 dark:text-[var(--text-secondary)] bg-slate-100 dark:bg-[var(--bg-surface-subtle)]'
                    }`}
                  >
                    {isPositive ? (
                      <TrendingUp className="w-3 h-3" />
                    ) : isNegative ? (
                      <TrendingDown className="w-3 h-3" />
                    ) : null}
                    {m.metric_str}
                  </span>
                </div>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
