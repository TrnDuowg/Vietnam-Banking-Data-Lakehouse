vi.mock('../../queries/useMarketData', () => ({
  useMovers: vi.fn(() => ({
    data: {
      gainers: [
        { symbol: 'TCB', bank_name: 'Techcombank', close: 24500, metric_val: 3.5, metric_str: '+3.5%' },
        { symbol: 'MBB', bank_name: 'MB Bank', close: 23800, metric_val: 2.1, metric_str: '+2.1%' },
      ],
      losers: [
        { symbol: 'VPB', bank_name: 'VPBank', close: 18900, metric_val: -1.2, metric_str: '-1.2%' },
      ],
      volume_leaders: [
        { symbol: 'SHB', bank_name: 'SHB', close: 11200, metric_val: 25.4, metric_str: '25.4M' },
      ],
    },
    isLoading: false,
  })),
  useSectorPulse: vi.fn(() => ({
    data: {
      avg_return_1d: 0.85,
      advancers: 15,
      decliners: 7,
      unchanged: 5,
      total_volume_m: 142.3,
      est_turnover_ty: 3420.5,
      median_pb: 1.48,
      median_pe: 9.6,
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
      latest: {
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
    },
    isLoading: false,
  })),
}))

/** @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { NewsPage } from '../NewsPage'
import { NewsBreakingTicker } from '../news/NewsBreakingTicker'
import { NewsAdvancedSearchBox } from '../news/NewsAdvancedSearchBox'
import { NewsTrendingWidget } from '../news/NewsTrendingWidget'
import { NewsImageWithFallback } from '../news/NewsImageWithFallback'
import { NewsCmisGaugeBadge } from '../news/NewsCmisGaugeBadge'
import { NewsEventStudyDrawerChart } from '../news/NewsEventStudyDrawerChart'
import { NewsEventStudySummaryBanner } from '../news/NewsEventStudySummaryBanner'
import { NewsSeoStructuredData } from '../news/NewsSeoStructuredData'
import { NewsTaxonomyBar } from '../news/NewsTaxonomyBar'
import { NewsLeadStoryCard } from '../news/NewsLeadStoryCard'
import { NewsTrioSubLeads } from '../news/NewsTrioSubLeads'
import { NewsMarketMoversWidget } from '../news/NewsMarketMoversWidget'
import { NewsRatesWidget } from '../news/NewsRatesWidget'
import { NewsSmartFallbackCard } from '../news/NewsSmartFallbackCard'

// Mock useBreakingNews and useTrendingNews
vi.mock('../../queries/useNews', () => ({
  useNewsTaxonomySummary: vi.fn(() => ({
    data: {
      total_articles: 58839,
      symbol: null,
      topics: [
        { topic_code: 'CREDIT_DEPOSIT_RATES', topic_name_vi: 'Tín dụng & Lãi suất', topic_name_en: 'Credit', impact_weight: 0.9, article_count: 24211, avg_sentiment: 0.062, top_article_id: 'a1', top_article_title: 'Tin 1' },
        { topic_code: 'SBV_MONETARY_POLICY', topic_name_vi: 'Vĩ mô & NHNN', topic_name_en: 'SBV', impact_weight: 0.85, article_count: 9016, avg_sentiment: 0.065, top_article_id: 'a2', top_article_title: 'Tin 2' },
        { topic_code: 'EARNINGS_CAPITAL_DIVIDEND', topic_name_vi: 'KQKD & Cổ tức', topic_name_en: 'Earnings', impact_weight: 1.0, article_count: 2381, avg_sentiment: 0.325, top_article_id: 'a3', top_article_title: 'Tin 3' },
      ],
    },
    isLoading: false,
  })),
  useBreakingNews: vi.fn(() => ({
    data: {
      total: 2,
      items: [
        {
          article_id: 'brk-1',
          symbol: 'VCB',
          title: 'Vietcombank công bố lợi nhuận quý 3 vượt 12.000 tỷ',
          url: 'https://cafef.vn/vcb-q3',
          publish_time_str: '09:45',
          published_at: '2026-10-31 09:45:00',
          sentiment_score: 0.65,
          sentiment_label: 'POSITIVE',
        },
        {
          article_id: 'brk-2',
          symbol: 'SECTOR',
          title: 'Ngân hàng Nhà nước giữ nguyên lãi suất điều hành',
          url: 'https://cafef.vn/sbv-rate',
          publish_time_str: '09:30',
          published_at: '2026-10-31 09:30:00',
          sentiment_score: 0.1,
          sentiment_label: 'NEUTRAL',
        },
      ],
    },
    isLoading: false,
  })),
  useTrendingNews: vi.fn(() => ({
    data: {
      total: 3,
      items: [
        {
          article_id: 'tr-1',
          symbol: 'ACB',
          title: 'ACB tăng trưởng tín dụng bán lẻ dẫn đầu quý 3',
          summary: 'ACB ghi nhận mức tăng trưởng tín dụng ấn tượng.',
          source: 'CafeF',
          url: 'https://cafef.vn/acb-credit',
          image_url: 'https://img.vietstock.vn/logo/ACB.png',
          published_at: '2026-10-30 18:00:00',
          sentiment_score: 0.55,
          sentiment_label: 'POSITIVE',
          entity_salience_score: 0.95,
          trending_score: 1.56,
        },
        {
          article_id: 'tr-2',
          symbol: 'CTG',
          title: 'VietinBank thu hồi nợ xấu kỷ lục',
          summary: 'VietinBank đẩy mạnh xử lý nợ xấu trong kỳ.',
          source: 'Vietstock',
          url: 'https://vietstock.vn/ctg-npl',
          image_url: 'https://img.vietstock.vn/logo/CTG.png',
          published_at: '2026-10-30 15:00:00',
          sentiment_score: 0.4,
          sentiment_label: 'POSITIVE',
          entity_salience_score: 0.85,
          trending_score: 0.77,
        },
      ],
    },
    isLoading: false,
  })),
  useNewsFeed: vi.fn(() => ({
    data: {
      total_count: 6,
      symbol: null,
      articles: [
        { article_id: 'lead-1', symbol: 'VCB', title: 'Lead Story', summary: 'Lead summary', source: 'CafeF', url: 'https://cafef.vn/1', image_url: 'https://cafefcdn.com/1.jpg', published_at: '2026-10-30 10:00:00', sentiment_score: 0.5, sentiment_label: 'POSITIVE', primary_topic_code: 'EARNINGS_CAPITAL_DIVIDEND', cmis_score: 0.8, ml_impact_class: 'POS_IMPACT', ml_noise_prob: 0.08, ml_predicted_car_bps: 38.5, ml_topic_pred: 'EARNINGS_CAPITAL_DIVIDEND' },
        { article_id: 'trio-1', symbol: 'TCB', title: 'Trio 1', summary: 'Trio 1 summary', source: 'CafeF', url: 'https://cafef.vn/2', image_url: 'https://cafefcdn.com/2.jpg', published_at: '2026-10-30 09:50:00', sentiment_score: 0.2, sentiment_label: 'POSITIVE', primary_topic_code: 'CREDIT_DEPOSIT_RATES', cmis_score: 0.7 },
        { article_id: 'trio-2', symbol: 'MBB', title: 'Trio 2', summary: 'Trio 2 summary', source: 'CafeF', url: 'https://cafef.vn/3', image_url: 'https://cafefcdn.com/3.jpg', published_at: '2026-10-30 09:40:00', sentiment_score: 0.1, sentiment_label: 'NEUTRAL', primary_topic_code: 'CREDIT_DEPOSIT_RATES', cmis_score: 0.6 },
        { article_id: 'trio-3', symbol: 'ACB', title: 'Trio 3', summary: 'Trio 3 summary', source: 'CafeF', url: 'https://cafef.vn/4', image_url: 'https://cafefcdn.com/4.jpg', published_at: '2026-10-30 09:30:00', sentiment_score: -0.1, sentiment_label: 'NEGATIVE', primary_topic_code: 'ASSET_QUALITY_NPL', cmis_score: 0.5 },
        { article_id: 'stream-no-img', symbol: 'BID', title: 'Stream No Image Article', summary: 'Stream without image', source: 'CafeF', url: 'https://cafef.vn/5', image_url: null, published_at: '2026-10-30 09:20:00', sentiment_score: 0.0, sentiment_label: 'NEUTRAL', primary_topic_code: 'SBV_MONETARY_POLICY', cmis_score: 0.4 },
        { article_id: 'stream-with-img', symbol: 'CTG', title: 'Stream With Image Article', summary: 'Stream with image', source: 'CafeF', url: 'https://cafef.vn/6', image_url: 'https://cafefcdn.com/stream.jpg', published_at: '2026-10-30 09:10:00', sentiment_score: 0.3, sentiment_label: 'POSITIVE', primary_topic_code: 'CREDIT_DEPOSIT_RATES', cmis_score: 0.75 },
      ],
    },
    isLoading: false,
    isFetching: false,
  })),
  useArticleEventStudy: vi.fn(() => ({ data: null, isLoading: false })),
  useNewsEventStudySummary: vi.fn(() => ({ data: null, isLoading: false })),
  useNewsMlCalibrationSummary: vi.fn(() => ({
    data: {
      model_version: 'spec21_soft_funnel_v1.1.0',
      funnel1_label_source: 'weak_supervision',
      funnel1_test_macro_f1: 0.6171,
      funnel1_test_mcc: 0.5739,
      n_articles_total: 85158,
      n_fact_scored: 58469,
      symbol: 'VCB',
      symbol_scored_count: 142,
      symbol_pos_count: 45,
      symbol_neg_count: 18,
      symbol_noise_count: 6,
      topics: [
        {
          topic_code: 'ASSET_QUALITY_NPL',
          n_events: 250,
          top10_mean_car_bps: 29.71,
          bot10_mean_car_bps: -164.19,
          spread_bps: 193.9,
          t_stat: 1.695,
          p_value: 0.0989,
          fdr_q_value: 0.3415,
          is_significant_fdr: false,
        },
      ],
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

describe('News Subsystem Components (SPEC-13)', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    queryClient = createTestQueryClient()
  })

  it('NewsBreakingTicker renders breaking tag, HH:mm timestamp, and live banking sector breadth (no fake indices)', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <NewsBreakingTicker />
      </QueryClientProvider>
    )

    expect(screen.getByText('MỚI NHẤT')).toBeInTheDocument()
    expect(screen.getByText('09:45')).toBeInTheDocument()
    expect(screen.getByText('Vietcombank công bố lợi nhuận quý 3 vượt 12.000 tỷ')).toBeInTheDocument()
    expect(screen.getByText('Ngành NH:')).toBeInTheDocument()
    expect(screen.getByText('15/27')).toBeInTheDocument()
    expect(screen.getByText('+0.85%')).toBeInTheDocument()
    expect(screen.queryByText('1,280.45')).not.toBeInTheDocument()
    expect(screen.queryByText('234.12')).not.toBeInTheDocument()
  })

  it('NewsAdvancedSearchBox allows switching between Cổ phiếu, Tin tức, and Lãnh đạo modes', () => {
    const handleSearchChange = vi.fn()
    const handleModeChange = vi.fn()

    const { rerender } = render(
      <NewsAdvancedSearchBox
        searchQuery=""
        onSearchChange={handleSearchChange}
        searchMode="ticker"
        onSearchModeChange={handleModeChange}
      />
    )

    expect(screen.getByLabelText('Tìm kiếm tin tức & tài liệu')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Gõ mã CK hoặc tên ngân hàng (VCB, Vietcombank)...')).toBeInTheDocument()

    // Click Lãnh đạo button
    fireEvent.click(screen.getByText('Lãnh đạo'))
    expect(handleModeChange).toHaveBeenCalledWith('leadership')

    // Rerender with leadership mode
    rerender(
      <NewsAdvancedSearchBox
        searchQuery="Chủ tịch"
        onSearchChange={handleSearchChange}
        searchMode="leadership"
        onSearchModeChange={handleModeChange}
      />
    )
    expect(screen.getByPlaceholderText('Tra cứu nhân sự HĐQT, Tổng giám đốc, ĐHĐCĐ...')).toBeInTheDocument()
  })

  it('NewsTrendingWidget renders top ranked articles with trending scores', () => {
    const handleSelect = vi.fn()

    render(
      <QueryClientProvider client={queryClient}>
        <NewsTrendingWidget onSelectArticle={handleSelect} />
      </QueryClientProvider>
    )

    expect(screen.getByText('Đọc nhiều nhất')).toBeInTheDocument()
    expect(screen.getByText('Top 8')).toBeInTheDocument()
    expect(screen.getByText('ACB tăng trưởng tín dụng bán lẻ dẫn đầu quý 3')).toBeInTheDocument()
    expect(screen.getByText('VietinBank thu hồi nợ xấu kỷ lục')).toBeInTheDocument()
    expect(screen.getByText('1.56')).toBeInTheDocument()

    // Click article item
    fireEvent.click(screen.getByText('ACB tăng trưởng tín dụng bán lẻ dẫn đầu quý 3'))
    expect(handleSelect).toHaveBeenCalled()
  })

  it('NewsImageWithFallback displays bank avatar fallback when image errors or is null', () => {
    render(<NewsImageWithFallback src={null} alt="Test Bank" symbol="MBB" />)

    expect(screen.getByText('MBB')).toBeInTheDocument()
    expect(screen.getByText('BẢN TIN NGÂN HÀNG')).toBeInTheDocument()
  })

  it('NewsCmisGaugeBadge displays severe warning for CMIS <= -60 and positive badge for CMIS >= +15', () => {
    const { rerender } = render(<NewsCmisGaugeBadge cmisScore={-72.5} />)
    expect(screen.getByText(/CẢNH BÁO RỦI RO/i)).toBeInTheDocument()
    expect(screen.getByText(/-72\.5/)).toBeInTheDocument()

    rerender(<NewsCmisGaugeBadge cmisScore={45.0} />)
    expect(screen.getByText(/TÍCH CỰC/i)).toBeInTheDocument()
    expect(screen.getByText(/\+45\.0/)).toBeInTheDocument()
  })

  it('NewsEventStudyDrawerChart renders 5 tau points, OLS beta, t-stat, related PDF filings, and fallback notice', () => {
    const mockStudy = {
      article_id: 'art-vcb-01',
      symbol: 'VCB',
      has_event_study: true,
      unavailable_reason: null,
      trading_date_t0: '2026-10-15',
      cmis_score: -68.4,
      sentiment_score: -0.82,
      topic_code: 'ASSET_QUALITY_NPL',
      source_domain: 'CAFEF',
      alpha: 0.0002,
      beta: 1.124,
      r_squared: 0.425,
      sigma_epsilon: 0.014,
      car_minus2_plus2_pct: -3.45,
      car_minus1_plus1_pct: -2.8,
      car_0_plus2_pct: -3.12,
      t_stat: -2.64,
      is_severe_negative: true,
      series: [
        { tau: -2, label: 't-2', ar_pct: -0.2, car_pct: -0.2 },
        { tau: -1, label: 't-1', ar_pct: -0.13, car_pct: -0.33 },
        { tau: 0, label: 't0 (Tin ra)', ar_pct: -1.45, car_pct: -1.78 },
        { tau: 1, label: 't+1', ar_pct: -1.02, car_pct: -2.8 },
        { tau: 2, label: 't+2', ar_pct: -0.65, car_pct: -3.45 },
      ],
      related_filings: [
        {
          filing_id: 'sha256:vcb001',
          symbol: 'VCB',
          title: 'Báo cáo tài chính hợp nhất Quý 3/2026',
          publish_date: '2026-10-20',
          category_code: 'FINANCIAL_STATEMENT',
          source_url: 'https://vietstock.vn/vcb-q3.pdf',
        },
      ],
    }

    const { rerender } = render(
      <NewsEventStudyDrawerChart data={mockStudy} isLoading={false} isError={false} />
    )

    expect(screen.getByText('t-2')).toBeInTheDocument()
    expect(screen.getByText('t-1')).toBeInTheDocument()
    expect(screen.getByText('t0 (Tin ra)')).toBeInTheDocument()
    expect(screen.getByText('t+1')).toBeInTheDocument()
    expect(screen.getByText('t+2')).toBeInTheDocument()
    expect(screen.getByText(/1\.124/)).toBeInTheDocument()
    expect(screen.getByText(/-2\.64/)).toBeInTheDocument()
    expect(screen.getByText('Báo cáo tài chính hợp nhất Quý 3/2026')).toBeInTheDocument()

    // Fallback when has_event_study = false
    rerender(
      <NewsEventStudyDrawerChart
        data={{
          ...mockStudy,
          symbol: 'SECTOR',
          has_event_study: false,
          unavailable_reason: 'Bài viết thuộc tin vĩ mô toàn ngành (SECTOR)',
          series: [],
        }}
        isLoading={false}
        isError={false}
      />
    )
    expect(screen.getByText(/Bài viết thuộc tin vĩ mô toàn ngành/i)).toBeInTheDocument()

    // Error state with localized retry button
    const onRetryMock = vi.fn()
    rerender(
      <NewsEventStudyDrawerChart
        data={null}
        isLoading={false}
        isError={true}
        onRetry={onRetryMock}
      />
    )
    const retryBtn = screen.getByRole('button', { name: /Thử tải lại dữ liệu kiểm định/i })
    expect(retryBtn).toBeInTheDocument()
    fireEvent.click(retryBtn)
    expect(onRetryMock).toHaveBeenCalledTimes(1)
  })

  it('NewsEventStudySummaryBanner renders event counts, CAR metrics, and 4 CMIS buckets', () => {
    const mockSummary = {
      total_events_analyzed: 49482,
      severe_negative_threshold: -60.0,
      severe_negative_count: 240,
      mean_car_0_plus2_pct: -0.42,
      mean_car_minus1_plus1_pct: -0.35,
      mean_car_minus2_plus2_pct: -0.58,
      std_car_0_plus2_pct: 2.15,
      t_statistic: -2.45,
      p_value: 0.0075,
      h0_rejected: true,
      buckets: [
        { bucket_code: 'SEVERE_NEGATIVE', bucket_label: 'Cảnh báo rủi ro (CMIS ≤ -60)', event_count: 240, mean_car_0_plus2_pct: -0.42, mean_car_minus2_plus2_pct: -0.58 },
        { bucket_code: 'MODERATE_NEGATIVE', bucket_label: 'Tiêu cực (-60 < CMIS ≤ -15)', event_count: 8120, mean_car_0_plus2_pct: -0.12, mean_car_minus2_plus2_pct: -0.18 },
        { bucket_code: 'NEUTRAL', bucket_label: 'Trung tính (-15 < CMIS < +15)', event_count: 24500, mean_car_0_plus2_pct: 0.02, mean_car_minus2_plus2_pct: 0.03 },
        { bucket_code: 'POSITIVE', bucket_label: 'Tích cực (CMIS ≥ +15)', event_count: 16622, mean_car_0_plus2_pct: 0.19, mean_car_minus2_plus2_pct: 0.27 },
      ],
    }

    render(<NewsEventStudySummaryBanner summary={mockSummary} isLoading={false} selectedSymbol="ALL" />)
    expect(screen.getByText(/49,482/)).toBeInTheDocument()
    expect(screen.getAllByText(/240/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/Cảnh báo rủi ro \(CMIS ≤ -60\)/)).toBeInTheDocument()
    expect(screen.getByText(/Tích cực \(CMIS ≥ \+15\)/)).toBeInTheDocument()
    expect(screen.getByText(/Đạt ý nghĩa \(p < 0\.01\)/)).toBeInTheDocument()

    render(
      <NewsEventStudySummaryBanner
        summary={{ ...mockSummary, t_statistic: 0.44, p_value: 0.6715, h0_rejected: false }}
        isLoading={false}
        selectedSymbol="ALL"
      />,
    )
    expect(screen.getByText(/Chưa đủ ý nghĩa thống kê/)).toBeInTheDocument()
  })

  it('NewsSeoStructuredData outputs NewsArticle JSON-LD and escapes closing script tags against DOM XSS', () => {
    const { container } = render(
      <NewsSeoStructuredData
        selectedCategory="ASSET_QUALITY_NPL"
        selectedSymbol="VCB"
        article={{
          article_id: 'xss-test-1',
          symbol: 'VCB',
          published_at: '2026-11-09T08:30:00',
          title: 'Tiêu đề kiểm thử </script><script>alert(1)</script>',
          summary: 'Sapo kiểm thử bảo mật JSON-LD',
          source: 'CafeF',
          url: 'https://cafef.vn/vcb-test.chn',
          image_url: 'https://img.vietstock.vn/logo/VCB.png',
          sentiment_score: 0.5,
          sentiment_label: 'POSITIVE',
          entity_salience_score: 0.9,
          cmis_score: 38.2,
        }}
      />
    )

    const scripts = container.querySelectorAll('script[type="application/ld+json"]')
    expect(scripts.length).toBeGreaterThanOrEqual(1)
    const rawContent = Array.from(scripts).map((s) => s.innerHTML).join('\n')
    expect(rawContent).toContain('"@type":"NewsArticle"')
    expect(rawContent).not.toContain('</script>')
    expect(rawContent).toContain('\\u003c/script\\u003e')
  })

  it('NewsTaxonomyBar renders MDM topic tabs with dynamic counts and handles topic selection', () => {
    const handleSelect = vi.fn()
    render(
      <QueryClientProvider client={queryClient}>
        <NewsTaxonomyBar selectedTopic="ALL" onSelectTopic={handleSelect} />
      </QueryClientProvider>
    )

    expect(screen.getByText('TẤT CẢ')).toBeInTheDocument()
    expect(screen.getByText('Tín dụng & Lãi suất')).toBeInTheDocument()
    expect(screen.getByText('Vĩ mô & NHNN')).toBeInTheDocument()
    expect(screen.getByText('24.2k')).toBeInTheDocument()

    // Click on a topic tab
    fireEvent.click(screen.getByText('Tín dụng & Lãi suất'))
    expect(handleSelect).toHaveBeenCalledWith('CREDIT_DEPOSIT_RATES')
  })

  it('NewsLeadStoryCard renders 60/40 lead layout with cover, headline, and related bank badges', () => {
    const handleSelectArt = vi.fn()
    const handleSelectSym = vi.fn()
    const article = {
      article_id: 'lead-test-1',
      symbol: 'TCB',
      title: 'Techcombank đạt lợi nhuận trước thuế kỷ lục năm 2026',
      summary: 'Techcombank tiếp tục khẳng định vị thế dẫn đầu phân khúc ngân hàng tư nhân.',
      source: 'CafeF',
      url: 'https://cafef.vn/tcb-record',
      image_url: 'https://img.vietstock.vn/logo/TCB.png',
      published_at: '2026-11-09T08:00:00',
      sentiment_score: 0.75,
      sentiment_label: 'POSITIVE',
      entity_salience_score: 0.95,
      banking_topic_code: 'EARNINGS_CAPITAL_DIVIDEND',
      cmis_score: 45.2,
      related_symbols: ['TCB', 'MBB', 'VPB'],
    }

    render(
      <NewsLeadStoryCard
        article={article}
        onSelectArticle={handleSelectArt}
        onSelectSymbol={handleSelectSym}
      />
    )

    expect(screen.getByText('Techcombank đạt lợi nhuận trước thuế kỷ lục năm 2026')).toBeInTheDocument()
    expect(screen.getByText('KQKD & Cổ tức')).toBeInTheDocument()
    expect(screen.getByText('TCB')).toBeInTheDocument()
    expect(screen.getByText('MBB')).toBeInTheDocument()

    // Click bank pill
    fireEvent.click(screen.getByText('MBB'))
    expect(handleSelectSym).toHaveBeenCalledWith('MBB')
  })

  it('NewsTrioSubLeads renders 3 equal-height sub-stories with thumbnails and titles', () => {
    const handleSelectArt = vi.fn()
    const articles = [
      {
        article_id: 'sub-1',
        symbol: 'VCB',
        title: 'Vietcombank giảm lãi suất cho vay hỗ trợ doanh nghiệp',
        source: 'VnEconomy',
        url: 'https://vneconomy.vn/vcb',
        published_at: '2026-11-09T07:30:00',
        sentiment_score: 0.6,
        sentiment_label: 'POSITIVE',
        entity_salience_score: 0.8,
        cmis_score: 30.0,
        image_url: null,
        summary: null,
      },
      {
        article_id: 'sub-2',
        symbol: 'BID',
        title: 'BIDV hoàn tất giải ngân gói tín dụng xanh 10.000 tỷ',
        source: 'Vietstock',
        url: 'https://vietstock.vn/bid',
        published_at: '2026-11-09T07:15:00',
        sentiment_score: 0.5,
        sentiment_label: 'POSITIVE',
        entity_salience_score: 0.85,
        cmis_score: 25.0,
        image_url: null,
        summary: null,
      },
    ]

    render(
      <NewsTrioSubLeads
        articles={articles}
        onSelectArticle={handleSelectArt}
      />
    )

    expect(screen.getByText('Vietcombank giảm lãi suất cho vay hỗ trợ doanh nghiệp')).toBeInTheDocument()
    expect(screen.getByText('BIDV hoàn tất giải ngân gói tín dụng xanh 10.000 tỷ')).toBeInTheDocument()
  })

  it('NewsMarketMoversWidget renders top gainers and switcher tabs', () => {
    const handleSelectSym = vi.fn()
    render(
      <QueryClientProvider client={queryClient}>
        <NewsMarketMoversWidget onSelectSymbol={handleSelectSym} />
      </QueryClientProvider>
    )

    expect(screen.getByText('Biến động cổ phiếu ngân hàng')).toBeInTheDocument()
    expect(screen.getByText('TCB')).toBeInTheDocument()
    expect(screen.getByText('+3.5%')).toBeInTheDocument()

    // Switch to Losers
    fireEvent.click(screen.getByText('Giảm mạnh'))
    expect(screen.getByText('VPB')).toBeInTheDocument()
  })

  it('NewsRatesWidget renders live macro SBV/bond yields and USD/VND FX with data gap disclosures', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <NewsRatesWidget />
      </QueryClientProvider>
    )
    expect(screen.getByText('Lãi suất điều hành & TPCP')).toBeInTheDocument()
    expect(screen.getByText('Tái cấp vốn (NHNN)')).toBeInTheDocument()
    expect(screen.getByText('4.50%')).toBeInTheDocument()
    expect(screen.getByText('4.58%')).toBeInTheDocument()
    expect(screen.queryByText('4.60%')).not.toBeInTheDocument()
    expect(screen.getByText(/Biểu lãi suất huy động từng NHTM chưa được nạp/i)).toBeInTheDocument()

    // Switch to FX
    fireEvent.click(screen.getByText('Tỷ giá (VND)'))
    expect(screen.getByText('Tỷ giá USD/VND')).toBeInTheDocument()
    expect(screen.getByText('USD/VND Trung tâm')).toBeInTheDocument()
    expect(screen.getByText('USD/VND VCB bán')).toBeInTheDocument()
    expect(screen.queryByText('EUR/VND')).not.toBeInTheDocument()
    expect(screen.getByText(/EUR\/VND, JPY\/VND chưa được nạp/i)).toBeInTheDocument()
  })

  it('NewsSmartFallbackCard renders context message and action buttons when empty', () => {
    const handleClearSym = vi.fn()
    const handleClearCat = vi.fn()
    const handleReset = vi.fn()

    render(
      <NewsSmartFallbackCard
        selectedCategory="ASSET_QUALITY_NPL"
        selectedSymbol="VAB"
        categoryName="Nợ xấu & Rủi ro"
        onClearSymbol={handleClearSym}
        onClearCategory={handleClearCat}
        onResetAll={handleReset}
      />
    )

    expect(screen.getByText('Chưa có bài viết phù hợp')).toBeInTheDocument()
    expect(screen.getAllByText(/Nợ xấu & Rủi ro/).length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText(/VAB/).length).toBeGreaterThanOrEqual(1)

    fireEvent.click(screen.getByText('Xem tất cả tin của VAB'))
    expect(handleClearCat).toHaveBeenCalled()

    fireEvent.click(screen.getByText('Xem tin Nợ xấu & Rủi ro toàn ngành'))
    expect(handleClearSym).toHaveBeenCalled()
  })

  it('NewsImageWithFallback uses loading="eager", referrerPolicy="no-referrer", and falls back after 5s hang timeout', () => {
    vi.useFakeTimers()
    try {
      render(
        <NewsImageWithFallback
          src="https://example.com/hang.jpg"
          alt="Hang Test"
          symbol="VCB"
        />
      )

      const img = screen.getByAltText('Hang Test')
      expect(img).toHaveAttribute('loading', 'eager')
      expect(img).toHaveAttribute('referrerpolicy', 'no-referrer')

      act(() => {
        vi.advanceTimersByTime(5000)
      })

      expect(screen.queryByAltText('Hang Test')).not.toBeInTheDocument()
      expect(screen.getByText('VCB')).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('NewsPage omits thumbnail container for stream cards when image_url is null (Editorial Text Card)', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <NewsPage />
      </QueryClientProvider>
    )

    expect(screen.getByText('Stream No Image Article')).toBeInTheDocument()
    expect(screen.queryByAltText('Stream No Image Article')).not.toBeInTheDocument()
    expect(screen.queryByText('BẢN TIN NGÂN HÀNG')).not.toBeInTheDocument()
    expect(screen.getByAltText('Stream With Image Article')).toBeInTheDocument()
  })

  it('NewsPage hides Event Study banner and ML calibration card while keeping article ML badges', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <NewsPage />
      </QueryClientProvider>
    )

    expect(screen.queryByText(/Tác động truyền thông & Biến động giá/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Phân loại Tin tức ML/i)).not.toBeInTheDocument()
    expect(screen.getByText('ML: Tích cực')).toBeInTheDocument()
  })
})
