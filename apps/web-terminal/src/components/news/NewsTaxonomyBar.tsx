/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Metadata-Driven Sub-Navigation Taxonomy Bar
 * Synchronized with MDM banking_news_topics & real-time lakehouse article counts
 */

import React, { useRef, useEffect } from 'react'
import { Layers } from 'lucide-react'
import { useNewsTaxonomySummary } from '../../queries/useNews'
import { safeScrollIntoView } from '../../utils/motion'

export interface NewsTaxonomyBarProps {
  selectedTopic: string
  onSelectTopic: (topicCode: string) => void
  selectedSymbol?: string
}

const TOPIC_ORDER = [
  'CREDIT_DEPOSIT_RATES',
  'SBV_MONETARY_POLICY',
  'EARNINGS_CAPITAL_DIVIDEND',
  'GOVERNANCE_EXECUTIVE_LEGAL',
  'ASSET_QUALITY_NPL',
  'DIGITAL_RETAIL_ECOSYSTEM',
]

const TOPIC_SHORT_NAMES: Record<string, string> = {
  CREDIT_DEPOSIT_RATES: 'Tín dụng & Lãi suất',
  SBV_MONETARY_POLICY: 'Vĩ mô & NHNN',
  EARNINGS_CAPITAL_DIVIDEND: 'KQKD & Cổ tức',
  GOVERNANCE_EXECUTIVE_LEGAL: 'Quản trị & Pháp lý',
  ASSET_QUALITY_NPL: 'Nợ xấu & Rủi ro',
  DIGITAL_RETAIL_ECOSYSTEM: 'Ngân hàng số',
}

function formatCount(count: number): string {
  if (count >= 1000) {
    return `${(count / 1000).toFixed(1)}k`
  }
  return String(count)
}

export const NewsTaxonomyBar: React.FC<NewsTaxonomyBarProps> = ({
  selectedTopic,
  onSelectTopic,
  selectedSymbol,
}) => {
  const { data: taxonomy, isLoading } = useNewsTaxonomySummary(selectedSymbol)
  const tabListRef = useRef<HTMLDivElement>(null)

  const topicMap = React.useMemo(() => {
    const map = new Map<string, { count: number; sentiment: number; name: string }>()
    if (taxonomy?.topics) {
      for (const t of taxonomy.topics) {
        map.set(t.topic_code, {
          count: t.article_count,
          sentiment: t.avg_sentiment,
          name: TOPIC_SHORT_NAMES[t.topic_code] || t.topic_name_vi,
        })
      }
    }
    return map
  }, [taxonomy])

  const totalCount = taxonomy?.total_articles ?? 0
  const allTopicCodes = React.useMemo(() => ['ALL', ...TOPIC_ORDER], [])

  // Keyboard navigation for tablist (Enter/Space + ArrowLeft/ArrowRight roving tabindex)
  const handleKeyDown = (e: React.KeyboardEvent, code: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onSelectTopic(code)
      return
    }

    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault()
      const currentIdx = allTopicCodes.indexOf(code)
      if (currentIdx === -1) return
      const offset = e.key === 'ArrowRight' ? 1 : -1
      const nextIdx = (currentIdx + offset + allTopicCodes.length) % allTopicCodes.length
      const nextCode = allTopicCodes[nextIdx]
      onSelectTopic(nextCode)
      const nextBtn = tabListRef.current?.querySelector<HTMLButtonElement>(`[data-topic-code="${nextCode}"]`)
      nextBtn?.focus()
    }
  }

  // Scroll active tab into view if outside container (respecting prefers-reduced-motion)
  useEffect(() => {
    if (!tabListRef.current) return
    const activeBtn = tabListRef.current.querySelector<HTMLButtonElement>('[aria-selected="true"]')
    if (activeBtn) {
      safeScrollIntoView(activeBtn, { block: 'nearest', inline: 'center' })
    }
  }, [selectedTopic])

  return (
    <nav
      aria-label="Thanh chuyên mục tin tức tài chính theo metadata MDM"
      className="relative workstation-pane rounded-[2px] px-2 py-2"
    >
      <div
        ref={tabListRef}
        role="tablist"
        aria-orientation="horizontal"
        className="flex items-center gap-1.5 overflow-x-auto no-scrollbar scroll-smooth px-1"
      >
        {/* ALL TOPICS TAB */}
        <button
          role="tab"
          type="button"
          data-topic-code="ALL"
          aria-selected={selectedTopic === 'ALL'}
          tabIndex={selectedTopic === 'ALL' ? 0 : -1}
          onClick={() => onSelectTopic('ALL')}
          onKeyDown={(e) => handleKeyDown(e, 'ALL')}
          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-semibold whitespace-nowrap transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
            selectedTopic === 'ALL'
              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
              : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)]'
          }`}
        >
          <Layers className="w-3.5 h-3.5" aria-hidden="true" />
          <span>TẤT CẢ</span>
          <span
            className={`text-[10px] px-1.5 py-0.5 rounded-[2px] font-mono-tabular ${
              selectedTopic === 'ALL'
                ? 'bg-white/20 text-white dark:bg-[#090d11]/15 dark:text-[#090d11] font-bold'
                : 'bg-slate-200 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-muted)]'
            }`}
          >
            {isLoading ? '...' : formatCount(totalCount)}
          </span>
        </button>

        {/* 6 MDM TOPIC TABS */}
        {TOPIC_ORDER.map((code) => {
          const info = topicMap.get(code)
          const isSelected = selectedTopic === code
          const count = info?.count ?? 0
          const label = info?.name ?? TOPIC_SHORT_NAMES[code] ?? code
          const sentiment = info?.sentiment ?? 0

          // Sentiment indicator dot
          const sentimentDotColor =
            sentiment > 0.1
              ? 'bg-[var(--bull-mint)]'
              : sentiment < -0.05
              ? 'bg-[var(--bear-coral)]'
              : 'bg-slate-400'

          return (
            <button
              key={code}
              role="tab"
              type="button"
              data-topic-code={code}
              aria-selected={isSelected}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => onSelectTopic(code)}
              onKeyDown={(e) => handleKeyDown(e, code)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-semibold whitespace-nowrap transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
                isSelected
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)]'
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-[1px] shrink-0 ${isSelected ? 'bg-white dark:bg-[#090d11]' : sentimentDotColor}`}
                title={`Sắc thái trung bình: ${sentiment > 0 ? '+' : ''}${sentiment.toFixed(2)}`}
                aria-hidden="true"
              />
              <span>{label}</span>
              <span
                className={`text-[10px] px-1.5 py-0.5 rounded-[2px] font-mono-tabular ${
                  isSelected
                    ? 'bg-white/20 text-white dark:bg-[#090d11]/15 dark:text-[#090d11] font-bold'
                    : 'bg-slate-200 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-muted)]'
                }`}
              >
                {isLoading ? '...' : formatCount(count)}
              </span>
            </button>
          )
        })}
      </div>
    </nav>
  )
}
