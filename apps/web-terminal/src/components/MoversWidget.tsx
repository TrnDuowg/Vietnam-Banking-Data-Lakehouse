/**
 * @spec dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
 */
import React, { useState } from 'react'
import { TrendingUp, TrendingDown, Flame } from 'lucide-react'
import type { MoversResponse, MoverItem } from '../api'

interface Props {
  movers: MoversResponse | null
  loading: boolean
  onSelectSymbol?: (symbol: string) => void
  compact?: boolean
  tiled?: boolean
}

export const MoversWidget: React.FC<Props> = ({
  movers,
  loading,
  onSelectSymbol,
  compact = false,
  tiled = false,
}) => {
  const [activeTab, setActiveTab] = useState<'gainers' | 'losers' | 'volume'>('gainers')
  const shellClass = tiled ? 'bg-[var(--bg-surface)]' : 'workstation-pane rounded-[2px]'

  if (loading || !movers) {
    return (
      <div className={`${shellClass} p-2.5 animate-pulse`}>
        <div className="h-4 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px] w-2/3 mb-2.5" />
        <div className="space-y-1.5">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-9 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
          ))}
        </div>
      </div>
    )
  }

  const getItems = (): MoverItem[] => {
    const raw =
      activeTab === 'gainers'
        ? movers.gainers || []
        : activeTab === 'losers'
        ? movers.losers || []
        : movers.volume_leaders || []
    return compact ? raw.slice(0, 3) : raw.slice(0, 5)
  }

  const items = getItems()

  return (
    <div className={`${shellClass} p-2.5 flex flex-col justify-between font-mono`}>
      <div>
        <div className="flex items-center justify-between gap-1.5 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2 mb-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <Flame className="w-3.5 h-3.5 text-[var(--accent-tangerine)] shrink-0" aria-hidden="true" />
            <span className="text-[10px] font-bold text-slate-800 dark:text-[var(--text-primary)] uppercase tracking-wider truncate">
              {compact ? 'Biến động' : 'Dẫn dắt & Thanh khoản'}
            </span>
          </div>

          <div className="flex bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] text-[10px]">
            <button
              type="button"
              aria-pressed={activeTab === 'gainers'}
              onClick={() => setActiveTab('gainers')}
              className={`px-1.5 py-0.5 min-h-[24px] rounded-[3px] transition cursor-pointer ${
                activeTab === 'gainers'
                  ? 'bg-[var(--bull-mint)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              Tăng
            </button>
            <button
              type="button"
              aria-pressed={activeTab === 'losers'}
              onClick={() => setActiveTab('losers')}
              className={`px-1.5 py-0.5 min-h-[24px] rounded-[3px] transition cursor-pointer ${
                activeTab === 'losers'
                  ? 'bg-[var(--bear-coral)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              Giảm
            </button>
            <button
              type="button"
              aria-pressed={activeTab === 'volume'}
              onClick={() => setActiveTab('volume')}
              className={`px-1.5 py-0.5 min-h-[24px] rounded-[3px] transition cursor-pointer ${
                activeTab === 'volume'
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              KL
            </button>
          </div>
        </div>

        {items.length === 0 ? (
          <div className="py-4 text-center text-[11px] text-[var(--text-muted)]">
            Chưa có dữ liệu biến động phiên.
          </div>
        ) : (
          <div className="space-y-1">
            {items.map((item) => {
              const isPositive = item.metric_val > 0
              const isGainer = activeTab !== 'volume' && isPositive && item.metric_str.startsWith('+')
              const isLoser = activeTab !== 'volume' && item.metric_val < 0 && item.metric_str.startsWith('-')
              return (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => onSelectSymbol?.(item.symbol)}
                  className="w-full text-left flex items-center justify-between px-2 py-1.5 rounded-[2px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)] border border-slate-200/70 dark:border-[var(--border-hairline)] transition cursor-pointer group"
                >
                  <div className="min-w-0 pr-1">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)] group-hover:text-[var(--accent-tangerine)] transition-colors">
                        {item.symbol}
                      </span>
                      <span className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)] font-mono-tabular">
                        {item.close.toLocaleString('vi-VN')}
                      </span>
                    </div>
                    <div className="text-[10px] text-[var(--text-muted)] truncate max-w-[125px] font-sans">
                      {item.bank_name}
                    </div>
                  </div>

                  <span
                    className={`text-[11px] font-semibold font-mono-tabular inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-[2px] border shrink-0 ${
                      isGainer
                        ? 'text-emerald-700 dark:text-[var(--bull-mint)] bg-emerald-50 dark:bg-[var(--bull-mint-soft)] border-emerald-200 dark:border-[var(--bull-mint)]/30'
                        : isLoser
                        ? 'text-rose-700 dark:text-[var(--bear-coral)] bg-rose-50 dark:bg-[var(--bear-coral-soft)] border-rose-200 dark:border-[var(--bear-coral)]/30'
                        : 'text-amber-800 dark:text-[var(--accent-gold)] bg-amber-50 dark:bg-[var(--accent-gold-soft)] border-amber-200 dark:border-[var(--accent-gold)]/30'
                    }`}
                  >
                    {isGainer ? (
                      <TrendingUp className="w-3 h-3" aria-hidden="true" />
                    ) : isLoser ? (
                      <TrendingDown className="w-3 h-3" aria-hidden="true" />
                    ) : null}
                    {item.metric_str}
                  </span>
                </button>
              )
            })}
          </div>
        )}
      </div>

      <div className="mt-2 pt-1.5 border-t border-slate-200 dark:border-[var(--border-hairline)] flex items-center justify-between text-[9.5px] text-[var(--text-muted)]">
        <span>Dữ liệu khớp EOD</span>
        <span>Top {items.length} mã</span>
      </div>
    </div>
  )
}
