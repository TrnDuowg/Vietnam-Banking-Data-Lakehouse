import React, { useState, useEffect } from 'react'
import { TrendingUp, TrendingDown, Clock } from 'lucide-react'
import { useBreakingNews } from '../../queries/useNews'
import { useSectorPulse } from '../../queries/useMarketData'
import { type BreakingNewsItem } from '../../api'

interface NewsBreakingTickerProps {
  onSelectArticle?: (item: BreakingNewsItem) => void
}

export const NewsBreakingTicker: React.FC<NewsBreakingTickerProps> = ({ onSelectArticle }) => {
  const { data, isLoading } = useBreakingNews(10)
  const { data: pulse } = useSectorPulse()
  const items = data?.items ?? []
  const [currentIndex, setCurrentIndex] = useState(0)
  const [isPaused, setIsPaused] = useState(false)

  // Auto-advance ticker every 5 seconds if not hovered
  useEffect(() => {
    if (items.length <= 1 || isPaused) return
    const timer = setInterval(() => {
      setCurrentIndex((prev) => (prev + 1) % items.length)
    }, 5000)
    return () => clearInterval(timer)
  }, [items.length, isPaused])

  const activeArticle = items.length > 0 ? items[currentIndex % items.length] : undefined
  const sectorTotal = pulse ? pulse.advancers + pulse.decliners + pulse.unchanged : 27
  const avgRet = pulse?.avg_return_1d ?? null

  return (
    <div
      className="w-full bg-white/95 dark:bg-[var(--bg-surface)] backdrop-blur-md border-b border-slate-200 dark:border-[var(--border-hairline)] px-4 py-2 flex items-center justify-between gap-4 text-xs font-mono"
      onMouseEnter={() => setIsPaused(true)}
      onMouseLeave={() => setIsPaused(false)}
    >
      {/* Left: Breaking Tag & Active Article */}
      <div className="flex items-center gap-3 min-w-0 flex-1 overflow-hidden">
        <div className="flex items-center gap-1.5 shrink-0 px-2 py-0.5 rounded-[2px] bg-rose-500/15 border border-rose-500/35 text-rose-700 dark:text-[var(--bear-coral)] font-bold tracking-wider text-[11px]">
          <span className="relative flex h-2 w-2">
            <span className="animate-ping absolute inline-flex h-full w-full rounded-[1px] bg-rose-400 opacity-75" />
            <span className="relative inline-flex rounded-[1px] h-2 w-2 bg-[var(--bear-coral)]" />
          </span>
          <span>MỚI NHẤT</span>
        </div>

        {isLoading ? (
          <div className="h-4 w-72 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] animate-pulse rounded-[2px]" />
        ) : activeArticle ? (
          <div className="flex items-center gap-2 min-w-0 truncate">
            <span className="text-slate-500 dark:text-[var(--text-secondary)] shrink-0 flex items-center gap-1 font-semibold font-mono-tabular">
              <Clock className="w-3 h-3 text-[var(--text-muted)]" />
              {activeArticle.publish_time_str}
            </span>
            <span className="px-1.5 py-0.2 rounded-[2px] bg-[var(--accent-tangerine-soft)] text-orange-700 dark:text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/30 shrink-0 font-bold text-[10px]">
              {activeArticle.symbol}
            </span>
            <button
              type="button"
              onClick={() => onSelectArticle?.(activeArticle)}
              className="text-slate-800 dark:text-[var(--text-primary)] hover:text-orange-800 dark:hover:text-[var(--accent-tangerine)] transition truncate text-left cursor-pointer hover:underline text-xs"
              title={activeArticle.title}
            >
              {activeArticle.title}
            </button>
          </div>
        ) : (
          <span className="text-[var(--text-muted)] text-xs">Chưa có tin mới trong ngày</span>
        )}
      </div>

      {/* Middle: Carousel segments for quick jumping */}
      {items.length > 1 && (
        <div className="hidden lg:flex items-center gap-1 shrink-0">
          {items.map((_, idx) => (
            <button
              type="button"
              key={idx}
              onClick={() => setCurrentIndex(idx)}
              aria-label={`Tin ${idx + 1} trên ${items.length}`}
              className={`h-1.5 rounded-[1px] transition-all cursor-pointer ${
                idx === currentIndex
                  ? 'w-4 bg-[var(--accent-tangerine)]'
                  : 'w-1.5 bg-slate-300 dark:bg-[var(--bg-hover)] hover:bg-slate-400 dark:hover:bg-[var(--text-muted)]'
              }`}
              title={`Tin ${idx + 1}/${items.length}`}
            />
          ))}
        </div>
      )}

      {/* Right: Live Banking Sector Breadth from DuckDB Sector Pulse */}
      <div className="hidden sm:flex items-center gap-3 shrink-0 border-l border-slate-200 dark:border-[var(--border-hairline)] pl-3 font-mono-tabular">
        <div className="flex items-center gap-1.5">
          <span className="text-[var(--text-muted)] text-[11px] font-medium">Ngành NH:</span>
          <span className="text-slate-900 dark:text-[var(--text-primary)] font-bold">
            {pulse ? `${pulse.advancers}/${sectorTotal}` : '—'}
          </span>
          <span
            className={`text-[10px] flex items-center font-semibold ${
              avgRet === null
                ? 'text-[var(--text-muted)]'
                : avgRet >= 0
                ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                : 'text-rose-700 dark:text-[var(--bear-coral)]'
            }`}
          >
            {avgRet !== null && avgRet >= 0 && <TrendingUp className="w-2.5 h-2.5 mr-0.5" />}
            {avgRet !== null && avgRet < 0 && <TrendingDown className="w-2.5 h-2.5 mr-0.5" />}
            {avgRet !== null ? `${avgRet >= 0 ? '+' : ''}${avgRet.toFixed(2)}%` : '—'}
          </span>
        </div>
        <div className="flex items-center gap-1.5 border-l border-slate-200 dark:border-[var(--border-hairline)] pl-3">
          <span className="text-[var(--text-muted)] text-[11px] font-medium">GTGD:</span>
          <span className="text-slate-900 dark:text-[var(--text-primary)] font-bold">
            {pulse && pulse.est_turnover_ty > 0
              ? `${Math.round(pulse.est_turnover_ty).toLocaleString('vi-VN')} tỷ`
              : '—'}
          </span>
        </div>
      </div>
    </div>
  )
}
