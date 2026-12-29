/** @spec dac-ta-ky-thuat/SPEC_27_UI_UX_DEDUPLICATION_AND_DESIGN_SYSTEM_UNIFICATION_SPEC.md */
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { PeerComparisonPage } from '../PeerComparisonPage'
import { SymbolAnalysisPage } from '../SymbolAnalysisPage'

vi.mock('echarts-for-react', () => ({ default: () => <div data-testid="echarts-mock" /> }))
vi.mock('echarts-for-react/lib/core', () => ({ default: () => <div data-testid="echarts-mock" /> }))
vi.mock('../TradingViewChart', () => ({ TradingViewChart: () => <div data-testid="tv-chart-mock" /> }))

const sampleBanks = [
  { symbol: 'TCB', bank_name: 'Techcombank', exchange: 'HOSE', close: 24500, daily_change_pct: 1.2, pb: 1.15, pe: 7.4, roe: 16.5, nim: 4.1, npl: 1.2, car: 14.5, casa: 36.2, cir: 33.1, market_cap: 170000 },
  { symbol: 'VCB', bank_name: 'Vietcombank', exchange: 'HOSE', close: 44000, daily_change_pct: -0.2, pb: 1.45, pe: 12.1, roe: 17.3, nim: 3.1, npl: 0.9, car: 11.8, casa: 32.0, cir: 31.5, market_cap: 450000 },
  { symbol: 'BID', bank_name: 'BIDV', exchange: 'HOSE', close: 23000, daily_change_pct: 0.4, pb: 0.88, pe: 8.5, roe: 18.4, nim: 2.6, npl: 1.3, car: 9.8, casa: 20.1, cir: 34.0, market_cap: 280000 },
]

vi.mock('../../queries/useMarketData', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../queries/useMarketData')>()
  return {
    ...actual,
    useBankProfile: vi.fn(() => ({
      data: {
        symbol: 'TCB',
        bank_name: 'Techcombank',
        exchange: 'HOSE',
        latest_price: 24500,
        change_1d_pct: 1.2,
        pb: 1.15,
        pe: 7.4,
        roe: 16.5,
        market_cap: 170000,
      },
      isLoading: false,
    })),
    useMarketBars: vi.fn(() => ({
      data: { bars: [], latest_price: 24500 },
      isLoading: false,
    })),
    useLeaderboard: vi.fn(() => ({
      data: sampleBanks,
      isLoading: false,
    })),
    usePeerComparison: vi.fn(() => ({
      data: {
        symbols: ['VCB', 'TCB', 'BID'],
        metrics: [],
        camels_radar: [],
        normalized_returns: [],
        drawdowns: [],
        correlation_matrix: [],
      },
      isLoading: false,
    })),
    useNews: vi.fn(() => ({
      data: { articles: [], total_count: 0 },
      isLoading: false,
    })),
    useInvestorFlow: vi.fn(() => ({
      data: { rows: [] },
      isLoading: false,
    })),
    useBankAuditLineage: vi.fn(() => ({
      data: null,
      isLoading: false,
    })),
  }
})

describe('SPEC_27 UI Deduplication & Heading Hierarchy', () => {
  it('PeerComparisonPage exposes h1 with lg+ typography hierarchy', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <PeerComparisonPage />
      </QueryClientProvider>
    )

    const h1 = screen.getByRole('heading', { level: 1 })
    expect(h1.className).toMatch(/text-(?:base|lg|xl|2xl)/)
  })

  it('SymbolAnalysisPage surfaces clear navigation CTAs to Comparison and News tabs', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const onNavigateToComparison = vi.fn()
    const onNavigateToNews = vi.fn()

    render(
      <QueryClientProvider client={qc}>
        <SymbolAnalysisPage
          symbol="TCB"
          onSelectSymbol={vi.fn()}
          onNavigateToComparison={onNavigateToComparison}
          onNavigateToNews={onNavigateToNews}
        />
      </QueryClientProvider>
    )

    fireEvent.click(screen.getByRole('tab', { name: /Định giá dải P\/B/i }))
    const cmpBtn = screen.getByRole('button', { name: /So sánh sâu đa mã/i })
    fireEvent.click(cmpBtn)
    expect(onNavigateToComparison).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('tab', { name: /Hồ sơ quản trị & Tin tức/i }))
    const newsBtn = screen.getByRole('button', { name: /Xem toàn bộ tin.*Event Study/i })
    fireEvent.click(newsBtn)
    expect(onNavigateToNews).toHaveBeenCalledTimes(1)
  })
})
