/** @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md */
import React, { useState, useEffect, useMemo, useRef } from 'react'
import {
  Clock,
  X,
  ExternalLink,
  Calendar,
  RotateCcw,
  Layers,
  LineChart,
} from 'lucide-react'
import { type NewsArticleItem, type TrendingNewsItem, type BreakingNewsItem } from '../api'
import { useNewsFeed, useArticleEventStudy, useNewsEventStudySummary, useNewsTaxonomySummary } from '../queries/useNews'
import { formatPublishDate, formatFullDateTime } from '../utils/dateUtils'
import { useDebounce } from '../hooks/useDebounce'
import { highlightMatches } from '../utils/textUtils'
import { NewsBreakingTicker } from './news/NewsBreakingTicker'
import { NewsImageWithFallback } from './news/NewsImageWithFallback'
import { NewsAdvancedSearchBox, type SearchModeType } from './news/NewsAdvancedSearchBox'
import { NewsCmisGaugeBadge } from './news/NewsCmisGaugeBadge'
import { NewsMlBadge } from './news/NewsMlBadge'
import { NewsEventStudyDrawerChart } from './news/NewsEventStudyDrawerChart'
import { NewsSeoStructuredData } from './news/NewsSeoStructuredData'
import { NewsTaxonomyBar } from './news/NewsTaxonomyBar'
import { NewsLeadStoryCard } from './news/NewsLeadStoryCard'
import { NewsTrioSubLeads } from './news/NewsTrioSubLeads'
import { NewsMarketMoversWidget } from './news/NewsMarketMoversWidget'
import { NewsRatesWidget } from './news/NewsRatesWidget'
import { NewsTrendingWidget } from './news/NewsTrendingWidget'
import { NewsSmartFallbackCard } from './news/NewsSmartFallbackCard'
import { NewsEditorialSkeleton } from './CockpitSkeleton'

const TOPIC_LABEL_MAP: Record<string, string> = {
  SBV_MONETARY_POLICY: 'Vĩ mô & NHNN',
  EARNINGS_CAPITAL_DIVIDEND: 'KQKD & Cổ tức',
  CREDIT_DEPOSIT_RATES: 'Tín dụng & Lãi suất',
  ASSET_QUALITY_NPL: 'Nợ xấu & Rủi ro',
  GOVERNANCE_EXECUTIVE_LEGAL: 'Quản trị & Pháp trị',
  DIGITAL_RETAIL_ECOSYSTEM: 'Ngân hàng số & Bán lẻ',
}

interface NewsPageProps {
  selectedSymbol?: string
  onSelectSymbol?: (symbol: string) => void
}

export const NewsPage: React.FC<NewsPageProps> = ({
  selectedSymbol: propSymbol,
  onSelectSymbol,
}) => {
  // Read initial filter values from URL search params for deep linking
  const initialParams = useMemo(() => {
    if (typeof window === 'undefined') {
      return {
        q: '',
        mode: 'all' as SearchModeType,
        symbol: propSymbol || 'ALL',
        topic: 'ALL',
        sentiment: 'ALL',
        date: 'ALL',
        articleId: '',
      }
    }
    const params = new URLSearchParams(window.location.search)
    const validModes: SearchModeType[] = ['all', 'ticker', 'news', 'leadership']
    const m = params.get('mode') as SearchModeType

    return {
      q: params.get('q') || '',
      mode: validModes.includes(m) ? m : 'all',
      symbol: params.get('symbol') || propSymbol || 'ALL',
      topic: params.get('topic') || 'ALL',
      sentiment: params.get('sentiment') || 'ALL',
      date: params.get('date') || 'ALL',
      articleId: params.get('article_id') || '',
    }
  }, [propSymbol])

  const [search, setSearch] = useState(initialParams.q)
  const [searchMode, setSearchMode] = useState<SearchModeType>(initialParams.mode)
  const debouncedSearch = useDebounce(search, 300)
  const [dateRange, setDateRange] = useState<string>(initialParams.date)
  const [selectedSymbol, setSelectedSymbol] = useState<string>(initialParams.symbol)
  const [selectedCategory, setSelectedCategory] = useState<string>(initialParams.topic)
  const [selectedSentiment, setSelectedSentiment] = useState<string>(initialParams.sentiment)
  const [includeMacro, setIncludeMacro] = useState<boolean>(false)
  const PAGE_SIZE = 24
  const [page, setPage] = useState(1)
  const feedTopRef = useRef<HTMLDivElement | null>(null)
  const [selectedArticle, setSelectedArticle] = useState<NewsArticleItem | TrendingNewsItem | BreakingNewsItem | null>(null)
  const [hasInteractedWithFilter, setHasInteractedWithFilter] = useState(false)
  const initialArticleResolvedRef = useRef<boolean>(false)

  // Synchronize state with URL search params for deep linking and refresh preservation
  useEffect(() => {
    if (typeof window === 'undefined') return
    const params = new URLSearchParams(window.location.search)

    if (debouncedSearch.trim()) {
      params.set('q', debouncedSearch.trim())
    } else {
      params.delete('q')
    }

    if (searchMode !== 'all') {
      params.set('mode', searchMode)
    } else {
      params.delete('mode')
    }

    if (selectedSymbol && selectedSymbol !== 'ALL') {
      params.set('symbol', selectedSymbol)
    } else {
      params.delete('symbol')
    }

    if (selectedCategory && selectedCategory !== 'ALL') {
      params.set('topic', selectedCategory)
    } else {
      params.delete('topic')
    }

    if (selectedSentiment && selectedSentiment !== 'ALL') {
      params.set('sentiment', selectedSentiment)
    } else {
      params.delete('sentiment')
    }

    if (dateRange && dateRange !== 'ALL') {
      params.set('date', dateRange)
    } else {
      params.delete('date')
    }

    if (selectedArticle?.article_id) {
      params.set('article_id', selectedArticle.article_id)
    } else {
      params.delete('article_id')
    }

    const newQuery = params.toString()
    const newRelativePathQuery = window.location.pathname + (newQuery ? `?${newQuery}` : '')
    const currentQuery = window.location.search.replace(/^\?/, '')

    if (newQuery !== currentQuery) {
      window.history.pushState(null, '', newRelativePathQuery)
    }
  }, [debouncedSearch, searchMode, selectedSymbol, selectedCategory, selectedSentiment, dateRange, selectedArticle])

  // Sync propSymbol from parent cockpit only when propSymbol actually changes after mount
  const prevPropSymbolRef = useRef(propSymbol)
  useEffect(() => {
    if (prevPropSymbolRef.current !== propSymbol) {
      prevPropSymbolRef.current = propSymbol
      if (propSymbol && propSymbol !== selectedSymbol) {
        setSelectedSymbol(propSymbol)
      }
    }
  }, [propSymbol, selectedSymbol])

  // Reset back to page 1 when any filter changes
  useEffect(() => {
    setPage(1)
  }, [debouncedSearch, searchMode, selectedSymbol, selectedCategory, selectedSentiment, dateRange, includeMacro])

  // Fetch Main News Feed (server-side offset pagination; keeps DOM capped at PAGE_SIZE cards)
  const { data: newsData, isLoading: loading } = useNewsFeed({
    symbol: selectedSymbol,
    sentiment: selectedSentiment,
    search: debouncedSearch,
    searchMode: searchMode,
    topic: selectedCategory,
    dateRange: dateRange,
    includeMacro,
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
  })

  const articles: NewsArticleItem[] = useMemo(() => newsData?.articles || [], [newsData])
  const totalCount = newsData?.total_count || 0
  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE))

  const goToPage = (nextPage: number) => {
    const clamped = Math.min(Math.max(1, nextPage), totalPages)
    setPage(clamped)
    feedTopRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  // 60/40 Lead Story + 3-Subleads partitioning
  const leadArticle = articles.length > 0 ? articles[0] : null
  const subLeadArticles = articles.length > 1 ? articles.slice(1, 4) : []
  const streamArticles = articles.length > 4 ? articles.slice(4) : []

  // Resolve initial deep-linked article
  useEffect(() => {
    if (initialArticleResolvedRef.current) return
    if (!initialParams.articleId || articles.length === 0) return

    const matched = articles.find((a) => a.article_id === initialParams.articleId)
    if (matched) {
      setSelectedArticle(matched)
      initialArticleResolvedRef.current = true
    }
  }, [articles, initialParams.articleId])

  // Taxonomy & Econometric Event Study Summary (shared cache with NewsTaxonomyBar)
  const { data: taxonomySummary } = useNewsTaxonomySummary(selectedSymbol)
  const { data: eventStudySummary } = useNewsEventStudySummary(selectedSymbol)

  // Econometric Event Study Detail for selected article
  const {
    data: articleEventStudy,
    isLoading: articleStudyLoading,
    isError: articleStudyError,
    refetch: refetchArticleStudy,
  } = useArticleEventStudy(selectedArticle?.article_id, selectedArticle?.symbol)

  // Focus trap for modal accessibility
  const modalContainerRef = useRef<HTMLDivElement>(null)
  const modalCloseBtnRef = useRef<HTMLButtonElement>(null)
  const lastActiveElementRef = useRef<HTMLElement | null>(null)

  useEffect(() => {
    if (!selectedArticle) return
    lastActiveElementRef.current = document.activeElement as HTMLElement
    modalCloseBtnRef.current?.focus()

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setSelectedArticle(null)
      } else if (e.key === 'Tab' && modalContainerRef.current) {
        const focusable = modalContainerRef.current.querySelectorAll<HTMLElement>(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
        )
        if (focusable.length > 0) {
          const first = focusable[0]
          const last = focusable[focusable.length - 1]
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault()
            last.focus()
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault()
            first.focus()
          }
        }
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      lastActiveElementRef.current?.focus()
    }
  }, [selectedArticle])

  // Preset bank symbols for quick filter pills
  const bankPills = ['ALL', 'TCB', 'VCB', 'MBB', 'ACB', 'STB', 'BID', 'CTG', 'VPB', 'HDB', 'LPB']
  const displayBankPills = useMemo(() => {
    if (selectedSymbol && selectedSymbol !== 'ALL' && !bankPills.includes(selectedSymbol)) {
      return [...bankPills, selectedSymbol]
    }
    return bankPills
  }, [selectedSymbol])

  // Reset all filters
  const handleResetFilters = () => {
    setHasInteractedWithFilter(true)
    setSearch('')
    setSearchMode('all')
    setSelectedSymbol('ALL')
    setSelectedCategory('ALL')
    setSelectedSentiment('ALL')
    setDateRange('ALL')
  }

  // Highlight matched search chunks safely as JSX nodes
  const renderHighlighted = (text: string, query: string) => {
    const chunks = highlightMatches(text, query)
    return chunks.map((chunk, i) =>
      chunk.isMatch ? (
        <mark key={i} className="bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] rounded-[2px] px-0.5">
          {chunk.text}
        </mark>
      ) : (
        chunk.text
      )
    )
  }

  const hasActiveFilters =
    search.trim() !== '' ||
    searchMode !== 'all' ||
    selectedSymbol !== 'ALL' ||
    selectedCategory !== 'ALL' ||
    selectedSentiment !== 'ALL' ||
    dateRange !== 'ALL'

  return (
    <div className="space-y-4">
      {/* SEO & Schema.org JSON-LD Structured Data */}
      <NewsSeoStructuredData
        selectedCategory={selectedCategory}
        selectedSymbol={selectedSymbol}
        article={selectedArticle}
      />

      {/* 1. TOP BREAKING NEWS TICKER */}
      <div className="-mx-4 sm:-mx-6 lg:-mx-8 -mt-4 sm:-mt-6">
        <NewsBreakingTicker onSelectArticle={(item) => setSelectedArticle(item)} />
      </div>

      {/* 2. PAGE HEADER BANNER */}
      <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-lg font-bold text-slate-900 dark:text-[var(--text-primary)] tracking-tight">
              Tin tức tài chính & Truyền thông ngành ngân hàng
            </h1>
          </div>
          <p
            className="text-xs text-[var(--text-muted)] font-mono-tabular mt-1"
            title="Phân tích Event Study CAR [-2, +2] đo biến động giá quanh ngày công bố tin"
          >
            {taxonomySummary?.total_articles !== undefined
              ? taxonomySummary.total_articles.toLocaleString('vi-VN')
              : '—'}{' '}
            bài viết ·{' '}
            {eventStudySummary?.total_events_analyzed !== undefined
              ? eventStudySummary.total_events_analyzed.toLocaleString('vi-VN')
              : '—'}{' '}
            sự kiện đo phản ứng giá · 27 ngân hàng
          </p>
        </div>
      </header>

      {/* 3. UNIFIED TOP FILTER & SEARCH PANEL */}
      <section aria-label="Bộ lọc và tìm kiếm tin tức" className="space-y-2.5">
        <NewsTaxonomyBar
          selectedTopic={selectedCategory}
          onSelectTopic={(code) => {
            setHasInteractedWithFilter(true)
            setSelectedCategory(code)
          }}
          selectedSymbol={selectedSymbol}
        />

        <nav
          aria-label="Bộ lọc ngân hàng, thời gian và sắc thái tin tức"
          className="workstation-pane rounded-[2px] p-4 space-y-3 font-mono"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            {/* Bank Pills */}
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] font-bold text-[var(--text-muted)] uppercase tracking-wider mr-1">
                Ngân hàng:
              </span>
              {displayBankPills.map((sym) => {
                const active = selectedSymbol === sym
                return (
                  <button
                    key={sym}
                    type="button"
                    aria-pressed={active}
                    onClick={() => {
                      setHasInteractedWithFilter(true)
                      setSelectedSymbol(sym)
                      if (sym !== 'ALL' && sym !== 'SECTOR') {
                        onSelectSymbol?.(sym)
                      }
                    }}
                    className={`px-2.5 py-1 rounded-[3px] text-xs font-semibold transition border cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
                      active
                        ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                        : 'bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] border-slate-200 dark:border-[var(--border-hairline)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)]'
                    }`}
                  >
                    {sym === 'ALL' ? 'Tất cả' : sym}
                  </button>
                )
              })}
            </div>

            {/* Secondary Controls: Date Range, Sentiment, Reset */}
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-1 bg-slate-50 dark:bg-[var(--bg-surface-subtle)] px-2 py-1 rounded-[3px] border border-slate-200 dark:border-[var(--border-hairline)] text-xs text-slate-600 dark:text-[var(--text-secondary)]">
                <Calendar className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                <select
                  aria-label="Lọc theo khoảng thời gian"
                  value={dateRange}
                  onChange={(e) => {
                    setHasInteractedWithFilter(true)
                    setDateRange(e.target.value)
                  }}
                  className="bg-transparent text-slate-800 dark:text-[var(--text-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] rounded-[2px] cursor-pointer font-mono text-xs"
                >
                  <option value="ALL">Toàn thời gian</option>
                  <option value="7D">7 ngày qua</option>
                  <option value="30D">30 ngày qua</option>
                  <option value="90D">90 ngày qua</option>
                  <option value="1Y">1 năm qua</option>
                </select>
              </div>

              <select
                aria-label="Lọc theo tâm lý tin tức"
                value={selectedSentiment}
                onChange={(e) => {
                  setHasInteractedWithFilter(true)
                  setSelectedSentiment(e.target.value)
                }}
                className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-800 dark:text-[var(--text-primary)] px-2.5 py-1 rounded-[3px] border border-slate-200 dark:border-[var(--border-hairline)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] cursor-pointer font-mono text-xs"
              >
                <option value="ALL">Tất cả tâm lý</option>
                <option value="POSITIVE">Tích cực (+)</option>
                <option value="NEGATIVE">Tiêu cực (-)</option>
                <option value="NEUTRAL">Trung tính (=)</option>
              </select>

              {selectedSymbol !== 'ALL' && selectedSymbol !== 'SECTOR' && (
                <label className="flex items-center gap-1.5 px-2.5 py-1 rounded-[3px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-xs text-slate-700 dark:text-[var(--text-secondary)] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={includeMacro}
                    onChange={(e) => {
                      setHasInteractedWithFilter(true)
                      setIncludeMacro(e.target.checked)
                    }}
                    className="accent-[var(--accent-tangerine)] cursor-pointer"
                  />
                  <span>Kèm tin vĩ mô</span>
                </label>
              )}

              {hasActiveFilters && (
                <button
                  type="button"
                  onClick={handleResetFilters}
                  className="px-2.5 py-1 rounded-[3px] bg-rose-500/10 text-rose-700 dark:text-[var(--bear-coral)] border border-rose-500/30 hover:bg-rose-500/20 text-xs font-semibold flex items-center gap-1 transition cursor-pointer"
                  title="Đặt lại bộ lọc"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>Đặt lại</span>
                </button>
              )}
            </div>
          </div>

          <NewsAdvancedSearchBox
            searchQuery={search}
            onSearchChange={(q) => {
              setHasInteractedWithFilter(true)
              setSearch(q)
            }}
            searchMode={searchMode}
            onSearchModeChange={(m) => {
              setHasInteractedWithFilter(true)
              setSearchMode(m)
            }}
            onClear={() => {
              setHasInteractedWithFilter(true)
              setSearch('')
            }}
          />

          <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] text-[11px] text-[var(--text-muted)]">
            <span>
              Kết quả tra cứu:{' '}
              <strong className="text-slate-900 dark:text-[var(--text-primary)] font-bold font-mono-tabular">
                {totalCount.toLocaleString()}
              </strong>{' '}
              bài viết
            </span>

            <div role="status" aria-live="polite" className="sr-only">
              {hasInteractedWithFilter
                ? `Bộ lọc tin tức (${selectedSymbol === 'ALL' ? 'Toàn ngành' : selectedSymbol}, chủ đề ${
                    selectedCategory === 'ALL' ? 'Tất cả' : TOPIC_LABEL_MAP[selectedCategory] || selectedCategory
                  }): Hiển thị ${totalCount.toLocaleString('vi-VN')} bài viết`
                : ''}
            </div>

            {selectedCategory !== 'ALL' && (
              <span className="flex items-center gap-1">
                <span>Đang lọc theo chủ đề:</span>
                <strong className="text-emerald-700 dark:text-[var(--bull-mint)]">{TOPIC_LABEL_MAP[selectedCategory] || selectedCategory}</strong>
                <button
                  type="button"
                  aria-label="Xóa bộ lọc chủ đề"
                  onClick={() => setSelectedCategory('ALL')}
                  className="hover:text-[var(--bear-coral)] ml-1 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] rounded-[2px]"
                >
                  <X className="w-3 h-3" aria-hidden="true" />
                </button>
              </span>
            )}
          </div>
        </nav>
      </section>

      {/* 4. EDITORIAL SHOWCASE (60/40 LEAD STORY + 3-COLUMN SUB-LEADS) */}
      {loading && articles.length === 0 ? (
        <NewsEditorialSkeleton />
      ) : leadArticle ? (
        <div className="space-y-4">
          <NewsLeadStoryCard
            article={leadArticle}
            onSelectArticle={(art) => setSelectedArticle(art)}
            onSelectSymbol={(sym) => {
              setSelectedSymbol(sym)
              onSelectSymbol?.(sym)
            }}
          />
          {subLeadArticles.length > 0 && (
            <NewsTrioSubLeads
              articles={subLeadArticles}
              onSelectArticle={(art) => setSelectedArticle(art)}
              onSelectSymbol={(sym) => {
                setSelectedSymbol(sym)
                onSelectSymbol?.(sym)
              }}
            />
          )}
        </div>
      ) : null}

      {/* 7. TWO-COLUMN MAIN BODY (70% STREAM FEED + 30% FINANCIAL SIDEBAR WIDGETS) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* 70% LEFT COLUMN: EDITORIAL STREAM FEED */}
        <div ref={feedTopRef} className="lg:col-span-8 space-y-3 scroll-mt-4">
          <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2">
            <h2 className="text-sm font-bold text-slate-900 dark:text-[var(--text-primary)] uppercase tracking-wider font-mono flex items-center gap-2">
              <Layers className="w-4 h-4 text-[var(--accent-tangerine)]" />
              Tin mới cập nhật
            </h2>
            <span className="text-xs text-[var(--text-muted)] font-mono-tabular">
              Hiển thị {Math.min(articles.length, totalCount)} / {totalCount} bài
            </span>
          </div>

          {loading && articles.length === 0 ? (
            <div className="space-y-3 animate-pulse">
              {[...Array(4)].map((_, i) => (
                <div key={i} className="p-4 workstation-pane rounded-[2px] flex gap-4">
                  <div className="w-32 h-20 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px] shrink-0" />
                  <div className="flex-1 space-y-2">
                    <div className="h-4 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px] w-3/4" />
                    <div className="h-3 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px] w-1/2" />
                  </div>
                </div>
              ))}
            </div>
          ) : articles.length === 0 ? (
            <NewsSmartFallbackCard
              selectedCategory={selectedCategory}
              selectedSymbol={selectedSymbol}
              categoryName={TOPIC_LABEL_MAP[selectedCategory] || selectedCategory}
              onClearSymbol={() => setSelectedSymbol('ALL')}
              onClearCategory={() => setSelectedCategory('ALL')}
              onResetAll={handleResetFilters}
            />
          ) : (
            <div className="space-y-3 font-mono">
              {(streamArticles.length > 0 ? streamArticles : articles).map((art) => {
                const sentimentColor =
                  art.sentiment_score > 0.15
                    ? 'bg-emerald-500/15 text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-500/30 dark:bg-[var(--bull-mint-soft)] dark:border-[var(--bull-mint)]/35'
                    : art.sentiment_score < -0.15
                    ? 'bg-rose-500/15 text-rose-700 dark:text-[var(--bear-coral)] border-rose-500/30 dark:bg-[var(--bear-coral-soft)] dark:border-[var(--bear-coral)]/35'
                    : 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-[var(--bg-surface-subtle)] dark:text-[var(--text-secondary)] dark:border-[var(--border-hairline)]'

                const relatedSyms = art.related_symbols && art.related_symbols.length > 0
                  ? art.related_symbols
                  : art.symbol && art.symbol !== 'SECTOR' ? [art.symbol] : []

                return (
                  <article
                    key={art.article_id}
                    tabIndex={0}
                    onClick={() => setSelectedArticle(art)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        setSelectedArticle(art)
                      }
                    }}
                    className="group cursor-pointer workstation-pane rounded-[2px] hover:border-slate-300 dark:hover:border-[var(--border-subtle)] p-3.5 transition flex flex-col sm:flex-row gap-4 justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)]"
                  >
                    {/* Left Thumbnail (Fixed 140x95) - Editorial Text Card when image_url is null */}
                    {art.image_url ? (
                      <div className="w-full sm:w-36 shrink-0 overflow-hidden rounded-[2px]">
                        <NewsImageWithFallback
                          src={art.image_url}
                          alt={art.title}
                          symbol={art.symbol}
                          aspectRatio="16/9"
                          className="w-full h-full object-cover transition-transform duration-300 group-hover:scale-103"
                        />
                      </div>
                    ) : null}

                    {/* Right Content */}
                    <div className="flex-1 flex flex-col justify-between space-y-2">
                      <div>
                        {/* Meta Top: Badges */}
                        <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1.5 text-[10px]">
                          <div className="flex items-center gap-1.5">
                            {relatedSyms.slice(0, 3).map((s) => (
                              <span
                                key={s}
                                className="font-bold px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-tangerine-soft)] text-orange-700 dark:text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/30"
                              >
                                {s}
                              </span>
                            ))}
                            {relatedSyms.length === 0 && (
                              <span className="px-1.5 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-muted)]">
                                Ngành NH
                              </span>
                            )}
                          </div>

                          <span className={`px-1.5 py-0.5 rounded-[2px] border font-semibold ${sentimentColor}`}>
                            {art.sentiment_label === 'POSITIVE' ? 'Tích cực' : art.sentiment_label === 'NEGATIVE' ? 'Tiêu cực' : 'Trung tính'}
                          </span>
                        </div>

                        {/* Title */}
                        <h3 className="text-xs sm:text-sm font-bold text-slate-900 dark:text-[var(--text-primary)] group-hover:text-orange-800 dark:group-hover:text-[var(--accent-tangerine)] transition line-clamp-2 leading-snug">
                          {renderHighlighted(art.title, debouncedSearch)}
                        </h3>

                        {/* Summary */}
                        {art.summary && (
                          <p className="text-[11px] text-slate-600 dark:text-[var(--text-secondary)] line-clamp-2 leading-relaxed mt-1">
                            {renderHighlighted(art.summary, debouncedSearch)}
                          </p>
                        )}
                      </div>

                      {/* Meta Bottom */}
                      <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] text-[10px] text-[var(--text-muted)] font-mono-tabular">
                        <time
                          dateTime={art.published_at}
                          title={formatFullDateTime(art.published_at)}
                          className="flex items-center gap-1"
                        >
                          <Clock className="w-3 h-3 text-[var(--text-muted)]" />
                          {formatPublishDate(art.published_at)} • {art.source}
                        </time>

                        <div className="flex items-center gap-2">
                          {art.url && /^https?:\/\//i.test(art.url) && (
                            <a
                              href={art.url}
                              target="_blank"
                              rel="noreferrer noopener"
                              onClick={(e) => e.stopPropagation()}
                              className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-[2px] text-emerald-700 dark:text-[var(--bull-mint)] bg-emerald-50 dark:bg-[var(--bull-mint-soft)] border border-emerald-200 dark:border-[var(--bull-mint)]/35 hover:bg-emerald-100 dark:hover:bg-[var(--bull-mint)]/20 transition cursor-pointer font-semibold"
                              title="Mở bài báo gốc trong tab mới"
                              aria-label={`Mở bài báo gốc: ${art.title}`}
                            >
                              <span>Báo gốc</span>
                              <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                          <span className="text-orange-800 dark:text-[var(--accent-tangerine)] font-semibold flex items-center gap-0.5 group-hover:translate-x-0.5 transition-transform">
                            <span>Chi tiết</span>
                          </span>
                        </div>
                      </div>
                    </div>
                  </article>
                )
              })}
            </div>
          )}

          {/* Server-side Pagination */}
          {totalPages > 1 && (
            <nav
              aria-label="Phân trang tin tức"
              className="flex flex-wrap items-center justify-center gap-3 pt-4"
            >
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => goToPage(page - 1)}
                className="px-4 py-2 rounded-[3px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] disabled:opacity-40 disabled:cursor-not-allowed text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular text-xs font-semibold transition cursor-pointer"
              >
                Trang trước
              </button>
              <span className="px-2 font-mono-tabular text-xs text-slate-600 dark:text-[var(--text-secondary)]">
                Trang {page} / {totalPages.toLocaleString('vi-VN')} ({totalCount.toLocaleString('vi-VN')} bài)
              </span>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => goToPage(page + 1)}
                className="px-4 py-2 rounded-[3px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] disabled:opacity-40 disabled:cursor-not-allowed text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular text-xs font-semibold transition cursor-pointer"
              >
                Trang sau
              </button>
            </nav>
          )}
        </div>

        {/* 30% RIGHT COLUMN: FINANCIAL SIDEBAR WIDGETS */}
        <aside className="lg:col-span-4 space-y-4">
          {/* Widget 1: Banking Stock Movers */}
          <NewsMarketMoversWidget
            onSelectSymbol={(sym) => {
              setSelectedSymbol(sym)
              onSelectSymbol?.(sym)
            }}
          />

          {/* Widget 2: Macro Policy Rates & USD/VND FX */}
          <NewsRatesWidget
            onSelectSymbol={(sym) => {
              setSelectedSymbol(sym)
              onSelectSymbol?.(sym)
            }}
          />

          {/* Widget 3: Trending News Articles */}
          <NewsTrendingWidget onSelectArticle={(item) => setSelectedArticle(item)} />
        </aside>
      </div>

      {/* 8. FULL ARTICLE DETAIL MODAL WITH EVENT STUDY & FOCUS TRAP */}
      {selectedArticle && (
        <div
          onClick={() => setSelectedArticle(null)}
          className="fixed inset-0 z-50 bg-[#090d11]/80 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div
            ref={modalContainerRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="news-modal-article-title"
            onClick={(e) => e.stopPropagation()}
            className="workstation-pane border border-slate-200 dark:border-[var(--border-subtle)] rounded-[2px] max-w-2xl w-full p-6 shadow-2xl space-y-4 max-h-[85vh] overflow-y-auto font-mono"
          >
            {/* Modal Header */}
            <div className="flex items-start justify-between">
              <div>
                <span className="px-2 py-0.5 rounded-[2px] text-[11px] font-bold bg-[var(--accent-tangerine-soft)] text-orange-700 dark:text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/35 uppercase">
                  {selectedArticle.symbol}
                </span>
                <time
                  dateTime={selectedArticle.published_at}
                  title={formatFullDateTime(selectedArticle.published_at)}
                  className="text-xs text-[var(--text-muted)] ml-2 font-mono-tabular"
                >
                  {formatFullDateTime(selectedArticle.published_at)}
                </time>
              </div>

              <button
                ref={modalCloseBtnRef}
                type="button"
                aria-label="Đóng cửa sổ chi tiết bài viết"
                onClick={() => setSelectedArticle(null)}
                className="p-1 rounded-[3px] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)] text-slate-500 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] transition cursor-pointer"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            {/* Headline */}
            <h2
              id="news-modal-article-title"
              className="text-base font-bold text-slate-900 dark:text-[var(--text-primary)] leading-snug"
            >
              {selectedArticle.title}
            </h2>

            {/* Cover Image */}
            {'image_url' in selectedArticle && selectedArticle.image_url && (
              <NewsImageWithFallback
                src={selectedArticle.image_url}
                alt={selectedArticle.title}
                symbol={selectedArticle.symbol}
                aspectRatio="16/9"
              />
            )}

            {/* Sapo Summary */}
            {'summary' in selectedArticle && selectedArticle.summary && (
              <div className="p-3.5 bg-slate-50 dark:bg-[var(--bg-surface-subtle)] rounded-[2px] text-xs text-slate-700 dark:text-[var(--text-secondary)] leading-relaxed border border-slate-200 dark:border-[var(--border-hairline)]">
                {selectedArticle.summary}
              </div>
            )}

            {/* Sentiment, CMIS & Salience Badges */}
            <div className="flex flex-wrap items-center gap-3 pt-2 text-xs">
              <NewsCmisGaugeBadge cmisScore={selectedArticle.cmis_score ?? articleEventStudy?.cmis_score ?? 0} />
              {'ml_impact_class' in selectedArticle && (
                <NewsMlBadge
                  impactClass={selectedArticle.ml_impact_class}
                  noiseProb={selectedArticle.ml_noise_prob}
                  predictedCarBps={selectedArticle.ml_predicted_car_bps}
                  topicPred={selectedArticle.ml_topic_pred}
                />
              )}
              <span className="text-slate-500 dark:text-[var(--text-secondary)] font-mono-tabular">
                Sắc thái tâm lý:{' '}
                <strong className="text-slate-900 dark:text-[var(--text-primary)]">
                  {selectedArticle.sentiment_label} ({selectedArticle.sentiment_score.toFixed(2)})
                </strong>
              </span>

              {'entity_salience_score' in selectedArticle && (
                <span className="text-slate-500 dark:text-[var(--text-secondary)] border-l border-slate-200 dark:border-[var(--border-hairline)] pl-3 font-mono-tabular">
                  Độ nổi bật:{' '}
                  <strong className="text-emerald-700 dark:text-[var(--bull-mint)]">
                    {(selectedArticle.entity_salience_score * 100).toFixed(0)}%
                  </strong>
                </span>
              )}
            </div>

            {/* Econometric Event Study CAR[-2, +2] Drawer Chart */}
            <NewsEventStudyDrawerChart
              data={articleEventStudy}
              isLoading={articleStudyLoading}
              isError={articleStudyError}
              onRetry={() => refetchArticleStudy()}
            />

            {/* Modal Actions */}
            <div className="flex flex-wrap items-center justify-between pt-4 border-t border-slate-200 dark:border-[var(--border-hairline)] gap-3">
              {onSelectSymbol && selectedArticle.symbol && selectedArticle.symbol !== 'SECTOR' && (
                <button
                  type="button"
                  onClick={() => {
                    onSelectSymbol(selectedArticle.symbol)
                    setSelectedArticle(null)
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 text-white dark:text-[#090d11] text-xs font-bold transition cursor-pointer"
                >
                  <LineChart className="w-3.5 h-3.5" />
                  <span>Xem phân tích kỹ thuật & BCTC {selectedArticle.symbol}</span>
                </button>
              )}

              <a
                href={
                  selectedArticle.url && (selectedArticle.url.startsWith('http://') || selectedArticle.url.startsWith('https://'))
                    ? selectedArticle.url
                    : `https://www.google.com/search?q=${encodeURIComponent(selectedArticle.title + ' ngân hàng')}`
                }
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-[3px] bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-700 dark:text-[var(--bull-mint)] border border-emerald-500/35 text-xs font-semibold transition ml-auto cursor-pointer"
              >
                <span>Mở bài báo gốc</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
