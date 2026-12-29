import React from 'react'
import { Flame } from 'lucide-react'
import { useTrendingNews } from '../../queries/useNews'
import { type TrendingNewsItem } from '../../api'

interface NewsTrendingWidgetProps {
  onSelectArticle?: (item: TrendingNewsItem) => void
  layout?: 'vertical' | 'horizontal-grid'
}

export const NewsTrendingWidget: React.FC<NewsTrendingWidgetProps> = ({
  onSelectArticle,
  layout = 'vertical',
}) => {
  const { data, isLoading } = useTrendingNews(8)
  const items = data?.items ?? []
  const isGrid = layout === 'horizontal-grid'

  return (
    <div className="workstation-pane p-4 flex flex-col font-sans">
      <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-2.5 mb-3">
        <div className="flex items-center gap-2">
          <Flame className="w-4 h-4 text-[var(--accent-gold)] shrink-0" aria-hidden="true" />
          <h3 className="text-xs font-bold text-[var(--text-primary)] uppercase tracking-wider">
            Đọc nhiều nhất
          </h3>
          <span className="text-xs text-[var(--text-muted)] hidden sm:inline">
            · Mức độ quan tâm cao nhất
          </span>
        </div>
        <span className="text-xs px-2 py-0.5 rounded-[6px] bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] font-mono-tabular">
          Top 8
        </span>
      </div>

      {isLoading ? (
        <div className={isGrid ? 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3' : 'space-y-3 py-2'}>
          {[...Array(isGrid ? 4 : 6)].map((_, i) => (
            <div key={i} className="h-16 bg-[var(--bg-surface-subtle)] animate-pulse rounded-[8px]" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="py-6 text-center text-xs text-[var(--text-muted)]">
          Chưa có bài viết nổi bật
        </div>
      ) : (
        <div
          className={
            isGrid
              ? 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4'
              : 'flex-1 divide-y divide-[var(--border-hairline)] overflow-y-auto'
          }
        >
          {items.map((item, idx) => (
            <div
              key={item.article_id || idx}
              onClick={() => onSelectArticle?.(item)}
              className={`${
                isGrid
                  ? 'p-2.5 rounded-[8px] hover:bg-[var(--bg-hover)]'
                  : 'py-2.5 first:pt-1 last:pb-1 px-1.5 rounded-[6px] hover:bg-[var(--bg-hover)]'
              } group cursor-pointer transition`}
            >
              <div className="flex items-start gap-2.5">
                <span
                  className={`shrink-0 w-6 h-6 rounded-[6px] flex items-center justify-center text-xs font-bold font-mono-tabular ${
                    idx === 0
                      ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11]'
                      : idx === 1
                      ? 'bg-[var(--accent-gold)] text-white dark:text-[#090d11]'
                      : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)]'
                  }`}
                >
                  {idx + 1}
                </span>

                <div className="flex-1 min-w-0">
                  <h4 className="text-xs font-semibold text-[var(--text-primary)] group-hover:text-[var(--accent-tangerine)] transition line-clamp-2 leading-snug">
                    {item.title}
                  </h4>
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 mt-1 text-xs text-[var(--text-muted)]">
                    <span className="font-bold text-[var(--accent-tangerine)] font-mono">{item.symbol}</span>
                    <span aria-hidden="true">·</span>
                    <span>{item.source}</span>
                    <span aria-hidden="true">·</span>
                    <span className="text-[var(--bull-mint)] font-semibold font-mono-tabular">
                      {item.trending_score.toFixed(2)}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
