import React from 'react'
import { Flame } from 'lucide-react'
import { useTrendingNews } from '../../queries/useNews'
import { type TrendingNewsItem } from '../../api'

interface NewsTrendingWidgetProps {
  onSelectArticle?: (item: TrendingNewsItem) => void
}

export const NewsTrendingWidget: React.FC<NewsTrendingWidgetProps> = ({ onSelectArticle }) => {
  const { data, isLoading } = useTrendingNews(8)
  const items = data?.items ?? []

  return (
    <div className="workstation-pane rounded-[2px] p-4 flex flex-col font-mono h-full">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-3 mb-2">
        <div className="flex items-center gap-2">
          <div className="p-1 rounded-[2px] bg-[var(--accent-gold-soft)] border border-[var(--accent-gold)]/35 text-amber-800 dark:text-[var(--accent-gold)]">
            <Flame className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-xs font-bold text-slate-900 dark:text-[var(--text-primary)] uppercase tracking-wider">
              Đọc nhiều nhất
            </h3>
            <span className="text-[10px] text-[var(--text-muted)]">Mức độ quan tâm cao nhất</span>
          </div>
        </div>
        <span className="text-[10px] px-2 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] border border-slate-200 dark:border-[var(--border-hairline)]">
          Top 8
        </span>
      </div>

      {/* List */}
      <div className="flex-1 divide-y divide-slate-100 dark:divide-[var(--border-hairline)] overflow-y-auto">
        {isLoading ? (
          <div className="space-y-3 py-2">
            {[...Array(6)].map((_, i) => (
              <div key={i} className="flex gap-2.5 items-start">
                <div className="w-5 h-5 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] animate-pulse rounded-[2px]" />
                <div className="flex-1 space-y-1.5">
                  <div className="h-3.5 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] animate-pulse rounded-[2px] w-full" />
                  <div className="h-3 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] animate-pulse rounded-[2px] w-1/2" />
                </div>
              </div>
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="py-8 text-center text-xs text-[var(--text-muted)]">
            Chưa có bài viết nổi bật
          </div>
        ) : (
          items.map((item, idx) => {
            return (
              <div
                key={item.article_id || idx}
                onClick={() => onSelectArticle?.(item)}
                className="py-2.5 first:pt-1 last:pb-1 group cursor-pointer transition hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] px-1 rounded-[2px]"
              >
                <div className="flex items-start gap-2.5">
                  {/* Rank Number Badge */}
                  <span
                    className={`shrink-0 w-5 h-5 rounded-[2px] flex items-center justify-center text-[10px] font-bold font-mono-tabular ${
                      idx === 0
                        ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11]'
                        : idx === 1
                        ? 'bg-[var(--accent-gold)] text-white dark:text-[#090d11]'
                        : idx === 2
                        ? 'bg-amber-600/30 text-amber-800 dark:text-[var(--accent-gold)]'
                        : 'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-muted)]'
                    }`}
                  >
                    {idx + 1}
                  </span>

                  {/* Title & Metadata */}
                  <div className="flex-1 min-w-0">
                    <h4 className="text-xs font-semibold text-slate-800 dark:text-[var(--text-primary)] group-hover:text-orange-800 dark:group-hover:text-[var(--accent-tangerine)] transition line-clamp-2 leading-snug">
                      {item.title}
                    </h4>
                    <div className="flex items-center gap-2 mt-1 text-[10px] text-[var(--text-muted)]">
                      <span className="font-bold text-orange-800 dark:text-[var(--accent-tangerine)]">{item.symbol}</span>
                      <span>•</span>
                      <span>{item.source}</span>
                      <span>•</span>
                      <span className="text-emerald-700 dark:text-[var(--bull-mint)] font-semibold font-mono-tabular">
                        ⚡ {item.trending_score.toFixed(2)}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
