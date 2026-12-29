import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { PeerComparisonPage } from '../PeerComparisonPage'
import { WaterfallStatementChart, buildWaterfallSteps } from '../WaterfallStatementChart'
import { CamelsRadarChart } from '../CamelsRadarChart'
import { SectorTreemapChart } from '../SectorTreemapChart'
import { useCockpitFilterStore } from '../../context/useCockpitFilterStore'
import type { BankLeaderboardItem, FinancialStatementsPivotResponse } from '../../api'

// Mock echarts-for-react for JSDOM environment
vi.mock('echarts-for-react/lib/core', () => ({
  default: (props: any) => (
    <div
      data-testid="echarts-mock"
      data-has-option={Boolean(props.option)}
      data-leaf-depth={props.option?.series?.[0]?.leafDepth ?? 'auto'}
      data-series-type={props.option?.series?.[0]?.type ?? ''}
    />
  ),
}))

// Mock API / hooks
const mockLeaderboard: BankLeaderboardItem[] = [
  {
    symbol: 'VCB',
    bank_name: 'Vietcombank',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 92000,
    open: 91500,
    high: 93000,
    low: 91000,
    daily_change_pct: 0.55,
    volume: 1500000,
    pe: 14.2,
    pb: 3.1,
    roe: 22.4,
    roa: 2.1,
    nim: 3.2,
    ldr: 78.5,
    total_assets: 1800000000000000,
    equity: 160000000000000,
    net_profit: 35000000000000,
    quant_score: 85.5,
    quant_rating: 'TOP_PICK',
    latest_date: '2026-10-09',
  },
  {
    symbol: 'TCB',
    bank_name: 'Techcombank',
    exchange: 'HOSE',
    segment: 'TOP_PRIVATE',
    close: 24500,
    open: 24000,
    high: 25000,
    low: 23800,
    daily_change_pct: 2.08,
    volume: 8500000,
    pe: 7.8,
    pb: 1.15,
    roe: 17.5,
    roa: 2.5,
    nim: 4.1,
    ldr: 81.2,
    total_assets: 880000000000000,
    equity: 140000000000000,
    net_profit: 26000000000000,
    quant_score: 82.0,
    quant_rating: 'OUTPERFORM',
    latest_date: '2026-10-09',
  },
  {
    symbol: 'BID',
    bank_name: 'BIDV',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 48000,
    open: 48200,
    high: 48500,
    low: 47800,
    daily_change_pct: -0.41,
    volume: 2100000,
    pe: 11.5,
    pb: 2.1,
    roe: 18.2,
    roa: 1.3,
    nim: 2.8,
    ldr: 83.0,
    total_assets: 2300000000000000,
    equity: 120000000000000,
    net_profit: 30000000000000,
    quant_score: 79.5,
    quant_rating: 'NEUTRAL',
    latest_date: '2026-10-09',
  },
]

vi.mock('../../queries/useMarketData', () => ({
  useLeaderboard: () => ({ data: mockLeaderboard, isLoading: false }),
  useSectorPulse: () => ({
    data: { bctc_period: 'TTM Q3/2026', market_period: '2026-10-09' },
    isLoading: false,
  }),
  useHistoricalPerformance: () => ({
    data: {
      symbols: ['VCB', 'TCB', 'BID'],
      start_date: '2026-01-01',
      data: [{ time: '2026-01-02', VCB: 100, TCB: 100, BID: 100 }],
    },
    isLoading: false,
  }),
}))

const mockUseBankAuditLineage = vi.fn((_symbol: string) => ({
  data: {
    symbol: 'BID',
    total_ocr_pages: 0,
    latest_auditor: 'UNKNOWN_SCANNED',
    latest_opinion: 'OTHER',
    latest_fiscal_year: null,
    camels_traces: [],
    filing_traces: [],
  },
  isLoading: false,
}))

vi.mock('../../queries/useFinancials', () => ({
  useBankAuditLineage: (symbol: string) => mockUseBankAuditLineage(symbol),
}))

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  })

describe('PeerComparisonPage Component', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    queryClient = createTestQueryClient()
    useCockpitFilterStore.getState().setComparisonSymbols(['VCB', 'TCB', 'BID'])
    useCockpitFilterStore.getState().clearDrillThrough()
  })

  it('renders peer comparison header, presets, and head-to-head matrix', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <PeerComparisonPage />
      </QueryClientProvider>
    )

    expect(screen.getByText(/So sánh cùng ngành ngân hàng/i)).toBeInTheDocument()
    expect(screen.getByText('Big 4 Ngân hàng Nhà nước')).toBeInTheDocument()
    expect(screen.getByText('Top CASA & Bán lẻ')).toBeInTheDocument()
    expect(screen.getByText('Tăng trưởng tín dụng cao')).toBeInTheDocument()
    expect(screen.getByText(/Bảng đối chiếu chỉ tiêu tài chính/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'YTD' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/TTM Q3\/2026/)).toBeInTheDocument()
    expect(screen.queryByText(/Q2\/2026/)).not.toBeInTheDocument()
  })

  it('allows clicking master time horizon slicers to update active timeframe across charts', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <PeerComparisonPage />
      </QueryClientProvider>
    )

    // Master horizon buttons should be present
    const btn1Y = screen.getAllByRole('button', { name: '1Y' })[0]
    expect(btn1Y).toBeInTheDocument()
    fireEvent.click(btn1Y)

    // Verify the active horizon button updates
    expect(btn1Y).toHaveAttribute('aria-pressed', 'true')
  })

  it('allows clicking preset to update comparison symbols in store', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <PeerComparisonPage />
      </QueryClientProvider>
    )

    const topCasaBtn = screen.getByText('Top CASA & Bán lẻ')
    fireEvent.click(topCasaBtn)

    const state = useCockpitFilterStore.getState()
    expect(state.comparisonSymbols).toEqual(['TCB', 'MBB', 'ACB', 'VPB'])
  })

  it('handles drill-through navigation when clicking arrow icon in matrix', () => {
    const onDrillThrough = vi.fn()
    render(
      <QueryClientProvider client={queryClient}>
        <PeerComparisonPage onDrillThrough={onDrillThrough} />
      </QueryClientProvider>
    )

    const drillBtn = screen.getByTitle('Phân tích kỹ thuật VCB')
    fireEvent.click(drillBtn)

    expect(onDrillThrough).toHaveBeenCalledWith('VCB')
    const state = useCockpitFilterStore.getState()
    expect(state.drillThroughContext).not.toBeNull()
    expect(state.drillThroughContext?.symbol).toBe('VCB')
    expect(state.drillThroughContext?.sourceTab).toBe('comparison')
  })
})

describe('WaterfallStatementChart Component', () => {
  const mockIsData: FinancialStatementsPivotResponse = {
    symbol: 'VCB',
    report_type: 'IS',
    period_type: 'YEARLY',
    periods: ['2025', '2024'],
    rows: [
      {
        item_code: 'IS_01',
        item_name: 'I. Thu nhập lãi thuần',
        values: { '2025': 58000000000000, '2024': 54000000000000 },
      },
      {
        item_code: 'IS_02',
        item_name: 'Tổng thu nhập kinh doanh',
        values: { '2025': 72000000000000, '2024': 68000000000000 },
      },
      {
        item_code: 'IS_03',
        item_name: 'VIII. Chi phí hoạt động',
        values: { '2025': 25000000000000, '2024': 23000000000000 },
      },
      {
        item_code: 'IS_04',
        item_name: 'X. Chi phí dự phòng rủi ro tín dụng',
        values: { '2025': 3000000000000, '2024': 3200000000000 },
      },
      {
        item_code: 'IS_05',
        item_name: 'XI. Tổng lợi nhuận trước thuế',
        values: { '2025': 44000000000000, '2024': 41800000000000 },
      },
      {
        item_code: 'IS_06',
        item_name: 'XIII. Lợi nhuận sau thuế',
        values: { '2025': 35000000000000, '2024': 33500000000000 },
      },
    ],
  }

  it('renders Waterfall chart with periods and decomposition details', () => {
    render(<WaterfallStatementChart data={mockIsData} symbol="VCB" />)

    expect(screen.getByText(/Phân rã lợi nhuận thuần/i)).toBeInTheDocument()
    expect(screen.getByText('VCB')).toBeInTheDocument()
    expect(screen.getByText('Kỳ BCTC:')).toBeInTheDocument()
    expect(screen.getByTestId('echarts-mock')).toBeInTheDocument()
  })

  it('handles empty data gracefully', () => {
    render(<WaterfallStatementChart data={undefined} symbol="CTG" />)
    expect(screen.getByText(/Chưa có đủ số liệu KQKD/i)).toBeInTheDocument()
  })

  it('never fabricates 0.8 * PBT when net profit after tax is missing', () => {
    const missingPatData: FinancialStatementsPivotResponse = {
      symbol: 'BID',
      report_type: 'IS',
      period_type: 'YEARLY',
      periods: ['2025'],
      rows: [
        { item_code: 'IS_01', item_name: 'I. Thu nhập lãi thuần', values: { '2025': 50000000000000 } },
        { item_code: 'IS_02', item_name: 'Tổng thu nhập kinh doanh', values: { '2025': 60000000000000 } },
        { item_code: 'IS_03', item_name: 'VIII. Chi phí hoạt động', values: { '2025': 20000000000000 } },
        { item_code: 'IS_04', item_name: 'X. Chi phí dự phòng rủi ro tín dụng', values: { '2025': 5000000000000 } },
        { item_code: 'IS_05', item_name: 'XI. Tổng lợi nhuận trước thuế', values: { '2025': 35000000000000 } },
      ],
    }

    const steps = buildWaterfallSteps(missingPatData, '2025')
    expect(steps.map((s) => s.name).join(' ')).not.toMatch(/Thuế TNDN|Sau Thuế/i)
    expect(steps.some((s) => s.value === 28000)).toBe(false)

    const fullSteps = buildWaterfallSteps(mockIsData, '2025')
    expect(fullSteps.find((s) => /Thuế TNDN/i.test(s.name))?.value).toBe(9000)
    expect(fullSteps.find((s) => /Sau Thuế/i.test(s.name))?.value).toBe(35000)

    render(<WaterfallStatementChart data={missingPatData} symbol="BID" />)
    expect(screen.queryByText(/28[.,]000/)).not.toBeInTheDocument()
  })
})

describe('CamelsRadarChart Zero-Fake-Data Audit Drawer', () => {
  it('never renders fake PwC / Big 4, 8.0%, < 1.5%, or 75,239 when metrics are absent', () => {
    const queryClient = createTestQueryClient()
    const sparseBank: BankLeaderboardItem = {
      symbol: 'BID',
      bank_name: 'BIDV',
      exchange: 'HOSE',
      segment: 'BIG4',
      close: 48000,
      open: 48000,
      high: null,
      low: null,
      daily_change_pct: 0,
      volume: 100000,
      pe: null,
      pb: null,
      roe: null,
      roa: null,
      nim: null,
      ldr: null,
      total_assets: null,
      equity: null,
      net_profit: null,
      latest_date: '2026-10-09',
    }
    render(
      <QueryClientProvider client={queryClient}>
        <CamelsRadarChart selectedBanks={[sparseBank]} />
      </QueryClientProvider>
    )

    const drawerBtn = screen.getByRole('button', { name: /Bằng chứng OCR \(BID\)/i })
    fireEvent.click(drawerBtn)

    expect(screen.queryByText(/Big 4/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/8\.0%/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/< 1\.5%/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/75,239/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/50\/100/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Q2\/2026/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/\bN\/A\b/i)).not.toBeInTheDocument()
    expect(screen.getAllByText(/Chưa công bố/i).length).toBeGreaterThan(0)
  })
})

describe('SectorTreemapChart Component', () => {
  it('renders Treemap chart for banks partitioned by segment and reveals individual bank tiles', () => {
    render(<SectorTreemapChart banks={mockLeaderboard} />)

    expect(
      screen.getByText(/BẢN ĐỒ VỐN HÓA & QUY MÔ TÀI SẢN/i)
    ).toBeInTheDocument()
    const chartEl = screen.getByTestId('echarts-mock')
    expect(chartEl).toBeInTheDocument()
    expect(chartEl.getAttribute('data-leaf-depth')).not.toBe('1')
  })
})

describe('PeerComparisonPage Unit Normalization', () => {
  it('normalizes close price in kVND and market_cap already expressed in Ty VND alongside raw VND equity', () => {
    const queryClient = createTestQueryClient()
    // Ensure mockLeaderboard[0] works AND verify kVND close (56.7) & Ty VND market_cap (316902)
    mockLeaderboard[0].close = 56.7
    mockLeaderboard[0].market_cap = 316902
    try {
      render(
        <QueryClientProvider client={queryClient}>
          <PeerComparisonPage />
        </QueryClientProvider>
      )
      expect(screen.getByText('56.700 đ')).toBeInTheDocument()
      expect(screen.getByText('316.902 tỷ')).toBeInTheDocument()
      expect(screen.getByText('160.000 tỷ')).toBeInTheDocument()
    } finally {
      mockLeaderboard[0].close = 92000
      mockLeaderboard[0].market_cap = 316902
    }
  })
})
