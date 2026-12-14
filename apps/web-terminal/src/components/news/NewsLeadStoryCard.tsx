/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * 60/40 Asymmetric Lead Story Feature Card (VnExpress Editorial Layout)
 */

import React from 'react'
import { Clock, LineChart, ExternalLink } from 'lucide-react'
import { type NewsArticleItem, type TrendingNewsItem, type BreakingNewsItem } from '../../api'
import { NewsImageWithFallback } from './NewsImageWithFallback'
import { NewsCmisGaugeBadge } from './NewsCmisGaugeBadge'
import { NewsMlBadge } from './NewsMlBadge'
import { formatPublishDate } from '../../utils/dateUtils'

export interface NewsLeadStoryCardProps {
  article: NewsArticleItem | TrendingNewsItem | BreakingNewsItem
  onSelectArticle: (article: NewsArticleItem | TrendingNewsItem | BreakingNewsItem) => void
  onSelectSymbol?: (symbol: string) => void
}

const TOPIC_NAMES: Record<string, string> = {
  CREDIT_DEPOSIT_RATES: 'Tín dụng & Lãi suất',
  SBV_MONETARY_POLICY: 'Vĩ mô & NHNN',
  EARNINGS_CAPITAL_DIVIDEND: 'KQKD & Cổ tức',
  GOVERNANCE_EXECUTIVE_LEGAL: 'Quản trị & Pháp trị',
  ASSET_QUALITY_NPL: 'Nợ xấu & Rủi ro',
  DIGITAL_RETAIL_ECOSYSTEM: 'Ngân hàng số',
}

export const NewsLeadStoryCard: React.FC<NewsLeadStoryCardProps> = ({
  article,
  onSelectArticle,
  onSelectSymbol,
}) => {
  const isTrending = 'trending_score' in article
  const isBreaking = 'publish_time_str' in article
  const topicCode = 'banking_topic_code' in article ? (article.banking_topic_code || '') : ''
  const topicLabel = TOPIC_NAMES[topicCode] || topicCode || 'TÀI CHÍNH NGÂN HÀNG'

  const relatedSymbols: string[] = React.useMemo(() => {
    if ('related_symbols' in article && Array.isArray(article.related_symbols) && article.related_symbols.length > 0) {
      return article.related_symbols
    }
    if (article.symbol && article.symbol !== 'SECTOR') {
      return [article.symbol]
    }
    return []
  }, [article])

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onSelectArticle(article)
    }
  }

  return (
    <article
      tabIndex={0}
      role="article"
      aria-labelledby={`lead-title-${article.article_id}`}
      onClick={() => onSelectArticle(article)}
      onKeyDown={handleKeyDown}
      className="group relative workstation-pane rounded-[2px] hover:border-slate-300 dark:hover:border-[var(--border-subtle)] transition-all duration-300 p-4 sm:p-5 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] overflow-hidden"
    >
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
        {/* 60% LEFT COLUMN: COVER IMAGE WITH EAGER LCP LOADING */}
        <div className="lg:col-span-7 overflow-hidden rounded-[2px] relative">
          <NewsImageWithFallback
            src={'image_url' in article ? article.image_url : null}
            alt={article.title}
            symbol={article.symbol}
            aspectRatio="16/9"
            priority={true}
            className="w-full object-cover transition-transform duration-500 group-hover:scale-102"
          />
          <div className="absolute top-3 left-3 flex items-center gap-1.5 z-10">
            <span className="px-2.5 py-1 rounded-[2px] text-[11px] font-bold tracking-wider uppercase bg-[var(--accent-tangerine)] text-white dark:text-[#090d11]">
              TIÊU ĐIỂM
            </span>
            {isTrending && (
              <span className="px-2 py-0.5 rounded-[2px] text-[10px] font-bold tracking-wider uppercase bg-[var(--accent-gold)] text-white dark:text-[#090d11]">
                NỔI BẬT
              </span>
            )}
            {isBreaking && (
              <span className="px-2 py-0.5 rounded-[2px] text-[10px] font-bold tracking-wider uppercase bg-[var(--bear-coral)] text-[#090d11] animate-pulse">
                TIN NÓNG
              </span>
            )}
          </div>
        </div>

        {/* 40% RIGHT COLUMN: EDITORIAL CONTENT & METADATA */}
        <div className="lg:col-span-5 flex flex-col justify-between h-full space-y-4">
          <div>
            {/* Meta badges row */}
            <div className="flex flex-wrap items-center gap-2 mb-2.5">
              <span className="text-[11px] font-semibold text-orange-700 dark:text-[var(--accent-tangerine)] bg-[var(--accent-tangerine-soft)] px-2 py-0.5 rounded-[2px] border border-[var(--accent-tangerine)]/30">
                {topicLabel}
              </span>
              <NewsCmisGaugeBadge cmisScore={article.cmis_score} compact />
              {'ml_impact_class' in article && (
                <NewsMlBadge
                  impactClass={article.ml_impact_class}
                  noiseProb={article.ml_noise_prob}
                  predictedCarBps={article.ml_predicted_car_bps}
                  topicPred={article.ml_topic_pred}
                  compact
                />
              )}
              <div className="flex items-center gap-1 text-[11px] text-[var(--text-muted)] font-mono-tabular ml-auto">
                <Clock className="w-3 h-3 text-[var(--text-muted)]" aria-hidden="true" />
                <time dateTime={article.published_at}>{formatPublishDate(article.published_at)}</time>
              </div>
            </div>

            {/* Headline */}
            <h2
              id={`lead-title-${article.article_id}`}
              className="text-lg sm:text-2xl font-bold tracking-tight text-slate-900 dark:text-[var(--text-primary)] group-hover:text-orange-800 dark:group-hover:text-[var(--accent-tangerine)] transition-colors leading-snug line-clamp-3"
            >
              {article.title}
            </h2>

            {/* Sapo / Summary */}
            {'summary' in article && article.summary && (
              <p className="text-xs sm:text-sm text-slate-600 dark:text-[var(--text-secondary)] line-clamp-3 sm:line-clamp-4 leading-relaxed mt-3">
                {article.summary}
              </p>
            )}
          </div>

          {/* Bottom metadata: related symbols, source, and event study CTA */}
          <div className="pt-3 border-t border-slate-100 dark:border-[var(--border-hairline)] flex flex-wrap items-center justify-between gap-2 text-xs">
            {/* Bank pills */}
            <div className="flex flex-wrap items-center gap-1.5">
              {relatedSymbols.length > 0 ? (
                relatedSymbols.slice(0, 4).map((sym) => (
                  <button
                    key={sym}
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      onSelectSymbol?.(sym)
                    }}
                    className="px-2 py-0.5 rounded-[2px] text-[11px] font-mono font-bold bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-primary)] hover:bg-[var(--accent-tangerine-soft)] hover:text-orange-700 dark:hover:text-[var(--accent-tangerine)] transition border border-slate-200 dark:border-[var(--border-hairline)] cursor-pointer"
                  >
                    {sym}
                  </button>
                ))
              ) : (
                <span className="px-2 py-0.5 rounded-[2px] text-[11px] font-mono text-[var(--text-muted)] bg-slate-100 dark:bg-[var(--bg-surface-subtle)]">
                  TOÀN NGÀNH
                </span>
              )}
              {relatedSymbols.length > 4 && (
                <span className="text-[10px] text-[var(--text-muted)] font-mono-tabular">
                  +{relatedSymbols.length - 4}
                </span>
              )}
            </div>

            {/* Source, External link & Drilldown icon */}
            <div className="flex items-center gap-2.5 text-[var(--text-muted)] font-mono text-[11px]">
              {'source' in article && <span>{article.source}</span>}
              {'url' in article && article.url && /^https?:\/\//i.test(article.url) && (
                <a
                  href={article.url}
                  target="_blank"
                  rel="noreferrer noopener"
                  onClick={(e) => e.stopPropagation()}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] text-emerald-700 dark:text-[var(--bull-mint)] bg-emerald-50 dark:bg-[var(--bull-mint-soft)] border border-emerald-200 dark:border-[var(--bull-mint)]/35 hover:bg-emerald-100 dark:hover:bg-[var(--bull-mint)]/20 transition cursor-pointer font-semibold"
                  title="Mở bài báo gốc trong tab mới"
                >
                  <span>Báo gốc</span>
                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                </a>
              )}
              <div className="flex items-center gap-1 text-orange-800 dark:text-[var(--accent-tangerine)] font-semibold group-hover:translate-x-0.5 transition-transform">
                <LineChart className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Chi tiết</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </article>
  )
}
