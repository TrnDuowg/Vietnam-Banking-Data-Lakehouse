// @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { NewsPage } from '../NewsPage'
import { resolveRouteFromLocation } from '../../App'

vi.mock('../../queries/useMarketData', () => ({
  useMovers: vi.fn(() => ({
    data: { gainers: [], losers: [], volume_leaders: [] },
    isLoading: false,
  })),
  useSectorPulse: vi.fn(() => ({
    data: {
      avg_return_1d: 0.42,
      advancers: 14,
      decliners: 9,
      unchanged: 4,
      total_volume_m: 120.5,
      est_turnover_ty: 2890,
      median_pb: 1.45,
      median_pe: 9.2,
      top_roe_bank: 'ACB',
      top_roe_val: 23.4,
      top_nim_bank: 'VPB',
      top_nim_val: 5.8,
      total_assets_k_ty: 18500,
      lead_direction: 'BULLISH',
      market_period: '2026-10-09',
      bctc_period: 'Q3/2026',
    },
    isLoading: false,
  })),
  useMacroIndicators: vi.fn(() => ({
    data: {
      total_records: 1,
      records: [
        {
          date: '2026-10-09',
          date_key: 20261009,
          refinancing_rate: 4.5,
          interbank_on: 4.12,
          vn01y: 3.15,
          vn05y: 3.82,
          vn10y: 4.58,
          usd_vnd_central: 25595.6,
          usd_vnd_vcb_sell: 25802.0,
          usd_vnd_spread: 206.4,
        },
      ],
      latest: null,
    },
    isLoading: false,
  })),
}))

// Mock news hooks
vi.mock('../../queries/useNews', () => ({
  useBreakingNews: vi.fn(() => ({
    data: { total: 0, items: [] },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
  useTrendingNews: vi.fn(() => ({
    data: { total: 0, items: [] },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
  useTrendingTopics: vi.fn(() => ({
    data: [],
    isLoading: false,
  })),
  useNewsSentimentAnalytics: vi.fn(() => ({
    data: null,
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
  useNewsEventStudySummary: vi.fn(() => ({
    data: null,
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
  useNewsMlCalibrationSummary: vi.fn(() => ({
    data: null,
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
  useNewsTaxonomySummary: vi.fn(() => ({
    data: {
      total_articles: 100,
      symbol: null,
      topics: [
        { topic_code: 'CREDIT_DEPOSIT_RATES', topic_name_vi: 'Tín dụng & Lãi suất', topic_name_en: 'Credit', impact_weight: 0.9, article_count: 50, avg_sentiment: 0.1, top_article_id: null, top_article_title: null },
        { topic_code: 'SBV_MONETARY_POLICY', topic_name_vi: 'Vĩ mô & NHNN', topic_name_en: 'SBV', impact_weight: 0.85, article_count: 20, avg_sentiment: 0.05, top_article_id: null, top_article_title: null },
        { topic_code: 'EARNINGS_CAPITAL_DIVIDEND', topic_name_vi: 'KQKD & Cổ tức', topic_name_en: 'Earnings', impact_weight: 1.0, article_count: 15, avg_sentiment: 0.2, top_article_id: null, top_article_title: null },
        { topic_code: 'GOVERNANCE_EXECUTIVE_LEGAL', topic_name_vi: 'Quản trị & Pháp lý', topic_name_en: 'Governance', impact_weight: 0.95, article_count: 10, avg_sentiment: 0.0, top_article_id: null, top_article_title: null },
        { topic_code: 'ASSET_QUALITY_NPL', topic_name_vi: 'Nợ xấu & Rủi ro', topic_name_en: 'NPL', impact_weight: 1.0, article_count: 3, avg_sentiment: -0.1, top_article_id: null, top_article_title: null },
        { topic_code: 'DIGITAL_RETAIL_ECOSYSTEM', topic_name_vi: 'Ngân hàng số', topic_name_en: 'Digital', impact_weight: 0.7, article_count: 2, avg_sentiment: 0.1, top_article_id: null, top_article_title: null },
      ],
    },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
  useArticleEventStudy: vi.fn(() => ({
    data: null,
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
  useNewsFeed: vi.fn((params) => ({
    data: {
      articles: [
        {
          article_id: 'test-1',
          symbol: params.symbol || 'VCB',
          published_at: '2026-10-31 09:00:00',
          title: `Bài viết test cho ${params.symbol || 'ALL'} (${params.searchMode})`,
          summary: 'Tóm tắt bài viết test',
          source: 'CafeF',
          url: 'https://cafef.vn/test',
          sentiment_score: 0.5,
          sentiment_label: 'POSITIVE',
          entity_salience_score: 0.9,
          cmis_score: 40.0,
        },
      ],
      total_count: 1,
      page: 1,
      limit: 24,
      total_pages: 1,
    },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  })),
}))

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  })

describe('NewsPage URL Deep Linking & Search Params Sync', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    queryClient = createTestQueryClient()
  })

  afterEach(() => {
    window.history.replaceState(null, '', '/')
  })

  it('initializes filter state from URL search params on mount', () => {
    window.history.replaceState(null, '', '/?symbol=VCB&mode=leadership&topic=ASSET_QUALITY_NPL&q=CTHDQT')

    render(
      <QueryClientProvider client={queryClient}>
        <NewsPage />
      </QueryClientProvider>
    )

    // Verify search input populated from URL
    const searchInput = screen.getByDisplayValue('CTHDQT')
    expect(searchInput).toBeInTheDocument()

    // Verify article rendered using synced symbol
    const titles = screen.getAllByText('Bài viết test cho VCB (leadership)')
    expect(titles.length).toBeGreaterThan(0)
  })

  it('synchronizes browser history when URL search params are modified', () => {
    window.history.replaceState(null, '', '/?symbol=TCB')

    render(
      <QueryClientProvider client={queryClient}>
        <NewsPage />
      </QueryClientProvider>
    )

    expect(window.location.search).toContain('symbol=TCB')
  })

  it('renders live article counts from taxonomy/event-study API instead of hardcoded 58.839 / 49.482 literals', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <NewsPage />
      </QueryClientProvider>
    )

    expect(screen.getByText(/100 bài viết/i)).toBeInTheDocument()
    expect(screen.queryByText(/58\.839/)).not.toBeInTheDocument()
    expect(screen.queryByText(/49\.482/)).not.toBeInTheDocument()
  })

  it('preserves symbol=ALL from URL on mount even when parent passes selectedSymbol="TCB"', () => {
    window.history.replaceState(null, '', '/news?symbol=ALL')

    render(
      <QueryClientProvider client={queryClient}>
        <NewsPage selectedSymbol="TCB" />
      </QueryClientProvider>
    )

    expect(window.location.search).not.toContain('symbol=TCB')
    const titles = screen.getAllByText('Bài viết test cho ALL (all)')
    expect(titles.length).toBeGreaterThan(0)
  })

  it('resolveRouteFromLocation keeps selectedSymbol="ALL" for /news?symbol=ALL and defaults /news to "ALL"', () => {
    expect(resolveRouteFromLocation('/news', '?symbol=ALL')).toEqual({
      isLanding: false,
      activeTab: 'news',
      selectedSymbol: 'ALL',
    })
    expect(resolveRouteFromLocation('/news', '')).toEqual({
      isLanding: false,
      activeTab: 'news',
      selectedSymbol: 'ALL',
    })
    expect(resolveRouteFromLocation('/news', '?symbol=VCB')).toEqual({
      isLanding: false,
      activeTab: 'news',
      selectedSymbol: 'VCB',
    })
  })

  it('removes duplicate ticker/movers/rates widgets, fixes topic typo, and mounts Event Study summary banner (1A)', async () => {
    const useNewsMod = await import('../../queries/useNews')
    vi.mocked(useNewsMod.useNewsEventStudySummary).mockReturnValue({
      data: {
        total_events_analyzed: 7576,
        severe_negative_count: 142,
        t_statistic: -2.41,
        p_value: 0.016,
        buckets: [
          { bucket_code: 'SEVERE_NEGATIVE', bucket_label: 'Tiêu cực mạnh', event_count: 142, mean_car_0_plus2_pct: -0.84, mean_car_minus2_plus2_pct: -1.12 },
          { bucket_code: 'MILD_NEGATIVE', bucket_label: 'Tiêu cực nhẹ', event_count: 1200, mean_car_0_plus2_pct: -0.21, mean_car_minus2_plus2_pct: -0.3 },
          { bucket_code: 'NEUTRAL', bucket_label: 'Trung tính', event_count: 5000, mean_car_0_plus2_pct: 0.05, mean_car_minus2_plus2_pct: 0.08 },
          { bucket_code: 'POSITIVE', bucket_label: 'Tích cực', event_count: 1234, mean_car_0_plus2_pct: 0.42, mean_car_minus2_plus2_pct: 0.61 },
        ],
      },
      isLoading: false,
      isError: false,
      refetch: vi.fn(),
    } as never)

    render(
      <QueryClientProvider client={queryClient}>
        <NewsPage />
      </QueryClientProvider>
    )

    // Duplicate breaking ticker & Overview widgets must NOT be mounted on NewsPage
    expect(screen.queryByRole('region', { name: /Tin nóng ngành ngân hàng/i })).not.toBeInTheDocument()
    expect(screen.queryByText(/Biến động cổ phiếu ngân hàng/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Lãi suất điều hành & Tỷ giá/i)).not.toBeInTheDocument()

    // Event Study CAR[-2,+2] summary banner MUST be visible
    expect(screen.getByRole('region', { name: /Tổng hợp Kiểm định Sự kiện Truyền thông/i })).toBeInTheDocument()
    expect(screen.getByText('Tiêu cực mạnh')).toBeInTheDocument()

    // Typo 'Quản trị & Pháp trị' must be gone
    expect(screen.queryByText('Quản trị & Pháp trị')).not.toBeInTheDocument()
  })
})
