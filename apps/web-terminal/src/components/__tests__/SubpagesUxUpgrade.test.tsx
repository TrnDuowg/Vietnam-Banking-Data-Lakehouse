/**
 * TDD Test Suite for feat-016: Sub-Pages UX & Micro-Interactions Upgrade (Option A)
 * Covers:
 * 1. TradingViewChart: Alt+1..4 / Alt+V / Alt+B keyboard shortcuts, aria-pressed, ARIA live status
 * 2. FinancialStatementsPage: Expand/Collapse All tree-grid toggle, ArrowLeft/ArrowRight keyboard nav, Common-Size % benchmark banner
 * 3. NewsTaxonomyBar & NewsPage: safeScrollIntoView reduced-motion guard, ArrowLeft/ArrowRight roving tabindex, ARIA live filter status
 * 4. PeerComparisonPage: Active preset indicator (aria-pressed), Reset to default cohort ['VCB','TCB','BID'], Master Horizon ArrowLeft/ArrowRight
 */
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ThemeProvider } from '../../context/ThemeContext'
import { useCockpitFilterStore } from '../../context/useCockpitFilterStore'
import { api } from '../../api'

// Mock ResizeObserver for JSDOM
class MockResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
if (typeof globalThis.ResizeObserver === 'undefined') {
  globalThis.ResizeObserver = MockResizeObserver as unknown as typeof ResizeObserver
}

// Mock lightweight-charts cleanly
vi.mock('lightweight-charts', () => {
  const createMockSeries = () => ({
    setData: vi.fn(),
    applyOptions: vi.fn(),
  })
  const mockTimeScale = {
    setVisibleLogicalRange: vi.fn(),
    subscribeVisibleLogicalRangeChange: vi.fn(),
    unsubscribeVisibleLogicalRangeChange: vi.fn(),
    getVisibleLogicalRange: vi.fn(() => ({ from: 0, to: 10 })),
    fitContent: vi.fn(),
  }
  return {
    createChart: vi.fn(() => ({
      addSeries: vi.fn(() => createMockSeries()),
      removeSeries: vi.fn(),
      priceScale: vi.fn(() => ({ applyOptions: vi.fn() })),
      timeScale: vi.fn(() => mockTimeScale),
      applyOptions: vi.fn(),
      subscribeCrosshairMove: vi.fn(),
      unsubscribeCrosshairMove: vi.fn(),
      resize: vi.fn(),
      remove: vi.fn(),
    })),
    ColorType: { Solid: 'solid' },
    CrosshairMode: { Normal: 0 },
    LineSeries: 'Line',
    CandlestickSeries: 'Candlestick',
    HistogramSeries: 'Histogram',
  }
})

// Mock echarts-for-react cleanly
vi.mock('echarts-for-react/lib/core', () => ({
  default: () => <div data-testid="echarts-mock" />,
}))

import { TradingViewChart } from '../TradingViewChart'
import { FinancialStatementsPage } from '../FinancialStatementsPage'
import { NewsTaxonomyBar } from '../news/NewsTaxonomyBar'
import { NewsPage } from '../NewsPage'
import { PeerComparisonPage } from '../PeerComparisonPage'

function createTestClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
}

describe('feat-016: Sub-Pages UX & Micro-Interactions TDD Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    useCockpitFilterStore.getState().setComparisonSymbols(['VCB', 'TCB', 'BID'])
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  describe('1. TradingViewChart Keyboard Shortcuts & ARIA Live Feedback', () => {
    it('hỗ trợ phím tắt Alt+1..4 chuyển khung nến và Alt+V / Alt+B bật tắt chỉ báo, bỏ qua khi focus trong input', async () => {
      vi.spyOn(api, 'getTechnicalBars').mockResolvedValue({
        symbol: 'VCB',
        timeframe: '1D',
        latency_ms: 8.5,
        bars: [
          {
            time: '2026-10-08',
            open: 56.0,
            high: 57.0,
            low: 55.8,
            close: 56.5,
            volume: 1200000,
            vwap: 56.3,
            bb_upper: 58.0,
            bb_middle: 56.2,
            bb_lower: 54.4,
          },
          {
            time: '2026-10-09',
            open: 56.5,
            high: 57.2,
            low: 56.1,
            close: 56.7,
            volume: 1500000,
            vwap: 56.6,
            bb_upper: 58.1,
            bb_middle: 56.3,
            bb_lower: 54.5,
          },
        ],
      } as any)

      const client = createTestClient()
      render(
        <QueryClientProvider client={client}>
          <ThemeProvider>
            <input aria-label="dummy input" />
            <TradingViewChart selectedSymbol="VCB" />
          </ThemeProvider>
        </QueryClientProvider>
      )

      const btn15m = screen.getByRole('button', { name: '15m' })
      const btn1H = screen.getByRole('button', { name: '1H' })
      const btn1D = screen.getByRole('button', { name: '1D' })
      const btn1W = screen.getByRole('button', { name: '1W' })
      const btnVwap = screen.getByRole('button', { name: 'VWAP' })
      const btnBbands = screen.getByRole('button', { name: /Bollinger/i })

      expect(btn1D).toHaveAttribute('aria-pressed', 'true')
      expect(btn15m.getAttribute('title')).toMatch(/Alt\+1/i)
      expect(btnVwap.getAttribute('title')).toMatch(/Alt\+V/i)
      expect(btnBbands.getAttribute('title')).toMatch(/Alt\+B/i)

      // Alt+1 -> 15m
      fireEvent.keyDown(window, { key: '1', altKey: true })
      expect(btn15m).toHaveAttribute('aria-pressed', 'true')
      expect(btn1D).toHaveAttribute('aria-pressed', 'false')

      // Alt+2 -> 1H
      fireEvent.keyDown(window, { key: '2', altKey: true })
      expect(btn1H).toHaveAttribute('aria-pressed', 'true')

      // Alt+4 -> 1W
      fireEvent.keyDown(window, { key: '4', altKey: true })
      expect(btn1W).toHaveAttribute('aria-pressed', 'true')

      // Alt+V -> toggle VWAP off
      expect(btnVwap).toHaveAttribute('aria-pressed', 'true')
      fireEvent.keyDown(window, { key: 'v', altKey: true })
      expect(btnVwap).toHaveAttribute('aria-pressed', 'false')

      // Alt+B -> toggle Bollinger off
      expect(btnBbands).toHaveAttribute('aria-pressed', 'true')
      fireEvent.keyDown(window, { key: 'b', altKey: true })
      expect(btnBbands).toHaveAttribute('aria-pressed', 'false')

      // ARIA live announcement
      const liveRegion = screen.getByRole('status')
      expect(liveRegion).toHaveAttribute('aria-live', 'polite')
      expect(liveRegion.textContent).toMatch(/Bollinger/i)

      // Ignore shortcuts when inside an input
      const dummyInput = screen.getByLabelText('dummy input')
      dummyInput.focus()
      fireEvent.keyDown(dummyInput, { key: '3', altKey: true })
      expect(btn1W).toHaveAttribute('aria-pressed', 'true')
    })
  })

  describe('2. FinancialStatementsPage Tree Grid Controls, Keyboard Nav & Common-Size Banner', () => {
    it('hỗ trợ nút Thu gọn tất cả / Mở rộng tất cả, phím ArrowLeft/ArrowRight trên hàng Level 1 và banner Common-Size (%)', async () => {
      vi.spyOn(api, 'getLeaderboard').mockResolvedValue([])
      vi.spyOn(api, 'getFinancialRatiosHistory').mockResolvedValue({ symbol: 'VCB', count: 0, ratios: [] })
      vi.spyOn(api, 'getBankAuditLineage').mockResolvedValue({
        symbol: 'VCB',
        total_ocr_pages: 100,
        latest_auditor: 'PwC',
        latest_opinion: 'UNQUALIFIED',
        latest_fiscal_year: 2025,
        camels_traces: [],
        filing_traces: [],
      })
      vi.spyOn(api, 'getIncomeBreakdown').mockResolvedValue({ symbol: 'VCB', period_type: 'QUARTERLY', count: 0, data: [] } as any)
      vi.spyOn(api, 'getFinancialStatementsPivot').mockResolvedValue({
        symbol: 'VCB',
        report_type: 'BS',
        period_type: 'QUARTERLY',
        periods: ['Q2/2026'],
        rows: [
          {
            item_code: 'BS_GRP_1',
            item_name: 'TỔNG TÀI SẢN',
            hierarchy_level: 1,
            is_summary: true,
            values: { 'Q2/2026': 2000e12 },
          },
          {
            item_code: 'BS_CHILD_1',
            item_name: 'Tiền mặt và vàng bạc',
            hierarchy_level: 2,
            is_summary: false,
            values: { 'Q2/2026': 20e12 },
          },
          {
            item_code: 'BS_GRP_2',
            item_name: 'NỢ PHẢI TRẢ',
            hierarchy_level: 1,
            is_summary: true,
            values: { 'Q2/2026': 1800e12 },
          },
          {
            item_code: 'BS_CHILD_2',
            item_name: 'Tiền gửi của khách hàng',
            hierarchy_level: 2,
            is_summary: false,
            values: { 'Q2/2026': 1500e12 },
          },
        ],
      })

      const client = createTestClient()
      render(
        <QueryClientProvider client={client}>
          <FinancialStatementsPage initialSymbol="VCB" />
        </QueryClientProvider>
      )

      // Chuyển sang tab Cân đối Kế toán
      fireEvent.click(screen.getByRole('tab', { name: /Cân đối Kế toán/i }))

      expect(await screen.findByText('Tiền mặt và vàng bạc')).toBeInTheDocument()
      expect(screen.getByText('Tiền gửi của khách hàng')).toBeInTheDocument()

      // Bấm "Thu gọn tất cả"
      const toggleAllBtn = screen.getByRole('button', { name: /Thu gọn tất cả/i })
      fireEvent.click(toggleAllBtn)

      expect(screen.queryByText('Tiền mặt và vàng bạc')).not.toBeInTheDocument()
      expect(screen.queryByText('Tiền gửi của khách hàng')).not.toBeInTheDocument()

      // Nút đổi thành "Mở rộng tất cả"
      const expandAllBtn = screen.getByRole('button', { name: /Mở rộng tất cả/i })
      fireEvent.click(expandAllBtn)
      expect(screen.getByText('Tiền mặt và vàng bạc')).toBeInTheDocument()

      // Phím ArrowLeft / ArrowRight trên nút cấp 1 đầu tiên
      const grp1Btn = screen.getByRole('button', { name: /Thu gọn mục TỔNG TÀI SẢN/i })
      fireEvent.keyDown(grp1Btn, { key: 'ArrowLeft' })
      expect(screen.queryByText('Tiền mặt và vàng bạc')).not.toBeInTheDocument()

      const grp1BtnCollapsed = screen.getByRole('button', { name: /Mở rộng mục TỔNG TÀI SẢN/i })
      fireEvent.keyDown(grp1BtnCollapsed, { key: 'ArrowRight' })
      expect(screen.getByText('Tiền mặt và vàng bạc')).toBeInTheDocument()

      // Bật Common-Size (%) -> hiện banner chuẩn hóa theo Tổng Tài Sản
      fireEvent.click(screen.getByRole('button', { name: /Common-Size/i }))
      expect(screen.getByText(/Chuẩn hóa theo tỷ trọng % trên Tổng Tài Sản/i)).toBeInTheDocument()
    })

    it('cô lập lỗi tải Hồ sơ PDF & Kiểm toán trong tabpanel thay vì đánh sập tab Lịch sử Cổ tức', async () => {
      vi.spyOn(api, 'getLeaderboard').mockResolvedValue([])
      vi.spyOn(api, 'getFinancialRatiosHistory').mockResolvedValue({ symbol: 'VCB', count: 0, ratios: [] })
      vi.spyOn(api, 'getFinancialStatementsPivot').mockResolvedValue({
        symbol: 'VCB',
        report_type: 'BS',
        period_type: 'QUARTERLY',
        periods: [],
        rows: [],
      })
      vi.spyOn(api, 'getBankAuditLineage').mockResolvedValue({
        symbol: 'VCB',
        total_ocr_pages: 100,
        latest_auditor: 'PwC',
        latest_opinion: 'UNQUALIFIED',
        latest_fiscal_year: 2025,
        camels_traces: [],
        filing_traces: [],
      })
      vi.spyOn(api, 'getBankFilings').mockRejectedValue(new Error('500 Internal Server Error'))
      vi.spyOn(api, 'getDividendRanking').mockResolvedValue({ count: 1, ranking: [{ symbol: 'VCB', bank_name: 'Vietcombank', latest_year: 2025, latest_cash_rate: 0, latest_stock_rate: 18.1, total_rate: 18.1, history_count: 5 }] })
      vi.spyOn(api, 'getBankDividends').mockResolvedValue({ symbol: 'VCB', count: 1, history: [{ year: 2025, cash_rate: null, stock_rate: 18.1, total_rate: 18.1, filing_name: 'VCB_2025.pdf', filing_category: 'AGM_RESOLUTION' }] })

      const strictClient = new QueryClient({
        defaultOptions: { queries: { retry: false, throwOnError: true } },
      })

      render(
        <QueryClientProvider client={strictClient}>
          <FinancialStatementsPage initialSymbol="VCB" />
        </QueryClientProvider>
      )

      fireEvent.click(screen.getByRole('tab', { name: /Hồ sơ PDF & Kiểm toán/i }))
      expect(await screen.findByText(/Không thể tải danh mục hồ sơ PDF/i)).toBeInTheDocument()

      // Thanh tab phải còn nguyên và chuyển sang Lịch sử Cổ tức hoạt động bình thường
      const dividendsTab = screen.getByRole('tab', { name: /Lịch sử Cổ tức/i })
      expect(dividendsTab).toBeInTheDocument()
      fireEvent.click(dividendsTab)
      expect(await screen.findByText(/Lịch Sử Cổ Tức VCB/i)).toBeInTheDocument()
    })
  })

  describe('3. NewsTaxonomyBar Reduced-Motion Safe Scroll & Roving Tabindex', () => {
    it('sử dụng safeScrollIntoView tôn trọng prefers-reduced-motion và điều hướng tab bằng ArrowRight/ArrowLeft', async () => {
      vi.spyOn(api, 'getNewsTaxonomySummary').mockResolvedValue({
        total_articles: 150,
        symbol: 'ALL',
        topics: [
          { topic_code: 'CREDIT_DEPOSIT_RATES', topic_name_vi: 'Tín dụng & Lãi suất', article_count: 50, avg_sentiment: 0.2 },
          { topic_code: 'SBV_MONETARY_POLICY', topic_name_vi: 'Vĩ mô & NHNN', article_count: 30, avg_sentiment: 0.1 },
        ],
      } as any)

      const originalMatchMedia = window.matchMedia
      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: vi.fn().mockImplementation((q: string) => ({
          matches: q.includes('prefers-reduced-motion: reduce'),
          media: q,
          onchange: null,
          addListener: vi.fn(),
          removeListener: vi.fn(),
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
          dispatchEvent: vi.fn(),
        })),
      })

      const scrollMock = vi.fn()
      Element.prototype.scrollIntoView = scrollMock

      const onSelectTopic = vi.fn()
      const client = createTestClient()
      render(
        <QueryClientProvider client={client}>
          <NewsTaxonomyBar selectedTopic="ALL" onSelectTopic={onSelectTopic} />
        </QueryClientProvider>
      )

      const allTab = screen.getByRole('tab', { name: /TẤT CẢ/i })
      expect(allTab).toHaveAttribute('aria-selected', 'true')
      expect(scrollMock).toHaveBeenCalledWith({
        block: 'nearest',
        inline: 'center',
        behavior: 'auto',
      })

      // ArrowRight chuyển sang tab tiếp theo ('CREDIT_DEPOSIT_RATES')
      fireEvent.keyDown(allTab, { key: 'ArrowRight' })
      expect(onSelectTopic).toHaveBeenCalledWith('CREDIT_DEPOSIT_RATES')

      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: originalMatchMedia,
      })
    })

    it('phát thông báo aria-live="polite" trong NewsPage khi người dùng thay đổi bộ lọc tin tức', async () => {
      vi.spyOn(api, 'getNewsTaxonomySummary').mockResolvedValue({
        total_articles: 42,
        symbol: 'ALL',
        topics: [
          { topic_code: 'CREDIT_DEPOSIT_RATES', topic_name_vi: 'Tín dụng & Lãi suất', article_count: 15, avg_sentiment: 0.2 },
        ],
      } as any)
      vi.spyOn(api, 'getNewsEventStudySummary').mockResolvedValue({
        total_events_analyzed: 120,
        severe_negative_count: 10,
        t_statistic: 2.35,
        p_value: 0.019,
        buckets: [],
        early_warning_hypothesis: {
          confirmed: true,
          headline: 'Giả thuyết cảnh báo sớm xác nhận',
          severe_negative_mean_car_pct: -1.45,
          positive_mean_car_pct: 1.12,
          spread_pct: 2.57,
        },
      } as any)
      vi.spyOn(api, 'getNews').mockResolvedValue({
        total_count: 15,
        articles: [],
      } as any)
      vi.spyOn(api, 'getTrendingNews').mockResolvedValue([] as any)
      vi.spyOn(api, 'getBreakingNews').mockResolvedValue([] as any)
      vi.spyOn(api, 'getMovers').mockResolvedValue({ gainers: [], losers: [], volume_leaders: [] } as any)
      vi.spyOn(api, 'getMacroIndicators').mockResolvedValue({ records: [], latest: null } as any)

      const client = createTestClient()
      render(
        <QueryClientProvider client={client}>
          <NewsPage />
        </QueryClientProvider>
      )

      const vcbBtn = await screen.findByRole('button', { name: 'VCB' })
      fireEvent.click(vcbBtn)

      await waitFor(() => {
        const statuses = screen.getAllByRole('status')
        const filterAnnouncement = statuses.find((el) =>
          /Hiển thị .* bài viết/i.test(el.textContent || '')
        )
        expect(filterAnnouncement).toBeDefined()
        expect(filterAnnouncement).toHaveAttribute('aria-live', 'polite')
      })
    })
  })

  describe('4. PeerComparisonPage Active Preset Highlight, Reset Cohort & Horizon Keyboard Nav', () => {
    it('hiển thị trạng thái aria-pressed cho Preset đang chọn, nút Đặt lại mặc định và hỗ trợ ArrowLeft/ArrowRight trên khung thời gian', async () => {
      vi.spyOn(api, 'getLeaderboard').mockResolvedValue([
        { symbol: 'VCB', bank_name: 'Vietcombank', exchange: 'HOSE', segment: 'BIG4', close: 56.7, daily_change_pct: 0.2, volume: 1e6, pb: 1.9, pe: 14, roe: 23, nim: 3.2, ldr: 78, total_assets: 1800e12, equity: 160e12, net_profit: 35e12 } as any,
        { symbol: 'BID', bank_name: 'BIDV', exchange: 'HOSE', segment: 'BIG4', close: 33.9, daily_change_pct: 0, volume: 1e6, pb: 1.5, pe: 11, roe: 17, nim: 2.8, ldr: 83, total_assets: 2300e12, equity: 120e12, net_profit: 25e12 } as any,
        { symbol: 'CTG', bank_name: 'VietinBank', exchange: 'HOSE', segment: 'BIG4', close: 29.5, daily_change_pct: 1.0, volume: 1e6, pb: 1.3, pe: 9, roe: 23, nim: 2.9, ldr: 82, total_assets: 2100e12, equity: 130e12, net_profit: 26e12 } as any,
        { symbol: 'TCB', bank_name: 'Techcombank', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: 32.4, daily_change_pct: 1.4, volume: 2e6, pb: 1.2, pe: 8, roe: 16.5, nim: 3.6, ldr: 80, total_assets: 900e12, equity: 140e12, net_profit: 22e12 } as any,
      ])
      vi.spyOn(api, 'getSectorPulse').mockResolvedValue({ bctc_period: 'TTM Q2/2026', market_period: '2026-10-09' } as any)
      vi.spyOn(api, 'getHistoricalPerformance').mockResolvedValue({ symbols: ['VCB', 'BID', 'CTG'], start_date: '2026-01-01', data: [] })
      vi.spyOn(api, 'getDrawdown').mockResolvedValue({ symbols: ['VCB', 'BID', 'CTG'], start_date: '2026-01-01', data: [], max_drawdowns: {} } as any)
      vi.spyOn(api, 'getCorrelationMatrix').mockResolvedValue({ symbols: ['VCB', 'BID', 'CTG'], matrix: [] } as any)

      const client = createTestClient()
      render(
        <QueryClientProvider client={client}>
          <PeerComparisonPage />
        </QueryClientProvider>
      )

      const big4PresetBtn = await screen.findByRole('button', { name: 'Big 4 Ngân hàng Nhà nước' })
      expect(big4PresetBtn).toHaveAttribute('aria-pressed', 'false')

      // Khi ở mặc định ['VCB', 'TCB', 'BID'], nút Đặt lại mặc định bị disabled hoặc ẩn
      const resetDefaultBtn = screen.queryByRole('button', { name: /Đặt lại mặc định/i })
      if (resetDefaultBtn) {
        expect(resetDefaultBtn).toBeDisabled()
      }

      // Bấm chọn Big 4 -> aria-pressed="true" và nút Đặt lại mặc định bật sáng
      fireEvent.click(big4PresetBtn)
      expect(big4PresetBtn).toHaveAttribute('aria-pressed', 'true')
      const activeResetBtn = screen.getByRole('button', { name: /Đặt lại mặc định/i })
      expect(activeResetBtn).not.toBeDisabled()

      // Bấm Đặt lại mặc định -> khôi phục ['VCB', 'TCB', 'BID']
      fireEvent.click(activeResetBtn)
      expect(useCockpitFilterStore.getState().comparisonSymbols).toEqual(['VCB', 'TCB', 'BID'])
      expect(big4PresetBtn).toHaveAttribute('aria-pressed', 'false')

      // Phím ArrowRight trên Master Time Horizon
      const ytdBtn = screen.getByRole('button', { name: 'YTD' })
      expect(ytdBtn).toHaveAttribute('aria-pressed', 'true')
      fireEvent.keyDown(ytdBtn, { key: 'ArrowRight' })
      expect(ytdBtn).toHaveAttribute('aria-pressed', 'false')
    })
  })
})
