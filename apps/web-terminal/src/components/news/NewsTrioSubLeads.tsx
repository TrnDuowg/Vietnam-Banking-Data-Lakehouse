/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Trio Sub-leads 3-Column Equal-Height Row (VnExpress Architecture)
 */

import React from 'react'
import { Clock, ExternalLink } from 'lucide-react'
import { type NewsArticleItem, type TrendingNewsItem, type BreakingNewsItem } from '../../api'
import { NewsImageWithFallback } from './NewsImageWithFallback'
import { NewsCmisGaugeBadge } from './NewsCmisGaugeBadge'
import { NewsMlBadge } from './NewsMlBadge'
import { formatPublishDate } from '../../utils/dateUtils'

export interface NewsTrioSubLeadsProps {
  articles: (NewsArticleItem | TrendingNewsItem | BreakingNewsItem)[]
  onSelectArticle: (article: NewsArticleItem | TrendingNewsItem | BreakingNewsItem) => void
  onSelectSymbol?: (symbol: string) => void
}

export const NewsTrioSubLeads: React.FC<NewsTrioSubLeadsProps> = ({
  articles,
  onSelectArticle,
  onSelectSymbol,
}) => {
  if (!articles || articles.length === 0) return null

  // Take up to 3 sub-leads
  const displayArticles = articles.slice(0, 3)

  return (
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      {displayArticles.map((art) => {
        const sym = art.symbol && art.symbol !== 'SECTOR' ? art.symbol : 'TOÀN NGÀNH'

        return (
          <article
            key={art.article_id}
            tabIndex={0}
            role="article"
            aria-labelledby={`sublead-title-${art.article_id}`}
            onClick={() => onSelectArticle(art)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                onSelectArticle(art)
              }
            }}
            className="group flex flex-col justify-between workstation-pane rounded-[2px] p-3.5 hover:border-slate-300 dark:hover:border-[var(--border-subtle)] transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] overflow-hidden"
          >
            <div>
              {/* Thumbnail 16:9 */}
              <div className="overflow-hidden rounded-[2px] mb-3">
                <NewsImageWithFallback
                  src={'image_url' in art ? art.image_url : null}
                  alt={art.title}
                  symbol={art.symbol}
                  aspectRatio="16/9"
                  priority={false}
                  className="w-full object-cover transition-transform duration-300 group-hover:scale-103"
                />
              </div>

              {/* Title */}
              <h3
                id={`sublead-title-${art.article_id}`}
                className="text-xs sm:text-sm font-bold text-slate-900 dark:text-[var(--text-primary)] group-hover:text-orange-800 dark:group-hover:text-[var(--accent-tangerine)] transition-colors line-clamp-2 leading-snug"
              >
                {art.title}
              </h3>
            </div>

            {/* Bottom Meta */}
            <div className="mt-3 pt-2.5 border-t border-slate-100 dark:border-[var(--border-hairline)] flex items-center justify-between text-[11px] font-mono text-[var(--text-muted)]">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation()
                    if (sym !== 'TOÀN NGÀNH') {
                      onSelectSymbol?.(sym)
                    }
                  }}
                  className="px-1.5 py-0.5 rounded-[2px] text-[10px] font-bold bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-primary)] hover:text-orange-800 dark:hover:text-[var(--accent-tangerine)]"
                >
                  {sym}
                </button>
                <div className="flex items-center gap-1 font-mono-tabular">
                  <Clock className="w-2.5 h-2.5 text-[var(--text-muted)]" aria-hidden="true" />
                  <time dateTime={art.published_at}>{formatPublishDate(art.published_at)}</time>
                </div>
              </div>
              <div className="flex items-center gap-1.5">
                {'url' in art && art.url && /^https?:\/\//i.test(art.url) && (
                  <a
                    href={art.url}
                    target="_blank"
                    rel="noreferrer noopener"
                    onClick={(e) => e.stopPropagation()}
                    className="p-1 rounded-[2px] text-emerald-700 dark:text-[var(--bull-mint)] hover:bg-emerald-50 dark:hover:bg-[var(--bull-mint-soft)] transition"
                    title="Mở bài báo gốc"
                    aria-label={`Mở bài báo gốc: ${art.title}`}
                  >
                    <ExternalLink className="w-3 h-3" />
                  </a>
                )}
                <NewsCmisGaugeBadge cmisScore={art.cmis_score} compact />
                {'ml_impact_class' in art && (
                  <NewsMlBadge
                    impactClass={art.ml_impact_class}
                    noiseProb={art.ml_noise_prob}
                    predictedCarBps={art.ml_predicted_car_bps}
                    topicPred={art.ml_topic_pred}
                    compact
                  />
                )}
              </div>
            </div>
          </article>
        )
      })}
    </div>
  )
}
