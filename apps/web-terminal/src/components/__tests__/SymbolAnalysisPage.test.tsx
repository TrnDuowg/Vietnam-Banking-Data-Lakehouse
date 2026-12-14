import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { SymbolAnalysisPage } from '../SymbolAnalysisPage'

// Mock echarts-for-react & TradingViewChart
vi.mock('echarts-for-react/lib/core', () => ({
  default: () => <div data-testid="echarts-mock" />,
}))

vi.mock('../TradingViewChart', () => ({
  TradingViewChart: () => <div data-testid="tradingview-chart-mock" />,
}))

vi.mock('../ValuationBandChart', () => ({
  ValuationBandChart: () => <div data-testid="valuation-band-mock" />,
}))

const { mockLeaderboard } = vi.hoisted(() => ({
  mockLeaderboard: [
    {
      symbol: 'VCB',
      bank_name: 'Vietcombank',
      exchange: 'HOSE',
      segment: 'BIG4',
      close: 56.7,
      open: 56.5,
      high: 57.0,
      low: 56.0,
      daily_change_pct: 0.18,
      volume: 1200000,
      pe: 14.2,
      pb: 1.92,
      roe: 23.4,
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
      close: 32.4,
      open: 31.85,
      high: 32.4,
      low: 31.7,
      daily_change_pct: 1.41,
      volume: 5500000,
      pe: 8.5,
      pb: 1.22,
      roe: 16.4,
      roa: 2.5,
      nim: 3.4,
      ldr: 81.2,
      total_assets: 880000000000000,
      equity: 189000000000000,
      net_profit: 22000000000000,
      quant_score: 57.0,
      quant_rating: 'OUTPERFORM',
      latest_date: '2026-10-09',
    },
  ],
}))

// Mock API
vi.mock('../../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      getLeaderboard: vi.fn().mockResolvedValue(mockLeaderboard),
      getMarketBenchmarks: vi.fn().mockResolvedValue({
        metrics: {
          pe: { median: 10.5 },
          pb: { median: 1.15 },
          roe: { median: 16.35 },
          nim: { median: 3.3 },
        },
        total_banks: 27,
      }),
      getBankProfile: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        bank_name: 'Ngân hàng TMCP Kỹ thương Việt Nam (Techcombank)',
        exchange: 'HOSE',
        segment: 'TOP_PRIVATE',
        founded_year: 1993,
        headquarters: 'Số 6 Quang Trung, Hà Nội',
        website: 'https://techcombank.com',
        employees: null,
        charter_capital_ty: 70648.5,
        description: 'Ngân hàng Techcombank niêm yết sàn HOSE, thành lập năm 1993',
      }),
      getQuantFactors: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        composite_score: 57.0,
        rating: 'TÍCH CỰC',
      }),
      getTechnicalBars: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        timeframe: '1D',
        bars: [
          { time: '2026-10-08', open: 31.5, high: 32.0, low: 31.2, close: 31.9, volume: 4200000, volatility_20: 0.2398 },
          { time: '2026-10-09', open: 31.85, high: 32.4, low: 31.7, close: 32.4, volume: 5500000, volatility_20: 0.2271 },
        ],
      }),
      getBankAuditLineage: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        total_ocr_pages: 0,
        latest_auditor: 'OTHER',
        latest_opinion: null,
        latest_fiscal_year: 2025,
        camels_traces: [],
        filing_traces: [
          {
            file_id: 'sha256:tcb-2026',
            fiscal_year: 2026,
            report_period: 'ANNUAL',
            file_name: 'TCB_2026_BCTC_KIEM_TOAN.pdf',
            auditor_name: 'OTHER',
            audit_opinion_type: 'UNQUALIFIED',
            total_pages: 12,
          },
        ],
      }),
    },
  }
})

describe('SymbolAnalysisPage - Empty State & Selection Deck', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: {
        queries: {
          retry: false,
          gcTime: 0,
        },
      },
    })
    vi.clearAllMocks()
  })

  it('kết xuất giao diện Chọn ngân hàng (Empty State) an toàn khi symbol là ALL', async () => {
    const handleSelectSymbol = vi.fn()

    render(
      <QueryClientProvider client={queryClient}>
        <SymbolAnalysisPage symbol="ALL" onSelectSymbol={handleSelectSymbol} />
      </QueryClientProvider>
    )

    expect(screen.getByText('Chưa chọn ngân hàng để phân tích kỹ thuật')).toBeInTheDocument()
    expect(screen.getByText(/Vui lòng chọn một trong 27 ngân hàng/i)).toBeInTheDocument()

    // Có các nút CTA thao tác nhanh
    const tcbButton = screen.getByRole('button', { name: /Phân tích ngay TCB \(Techcombank\)/i })
    expect(tcbButton).toBeInTheDocument()

    fireEvent.click(tcbButton)
    expect(handleSelectSymbol).toHaveBeenCalledWith('TCB')
  })

  it('kết xuất giao diện Chọn ngân hàng khi symbol là chuỗi rỗng hoặc mã không hợp lệ', () => {
    const handleSelectSymbol = vi.fn()

    render(
      <QueryClientProvider client={queryClient}>
        <SymbolAnalysisPage symbol="" onSelectSymbol={handleSelectSymbol} />
      </QueryClientProvider>
    )

    expect(screen.getByText('Chưa chọn ngân hàng để phân tích kỹ thuật')).toBeInTheDocument()
  })

  it('kết xuất trang phân tích kỹ thuật đầy đủ khi chọn mã ngân hàng hợp lệ TCB', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <SymbolAnalysisPage symbol="TCB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    // Không hiển thị empty state
    expect(screen.queryByText('Chưa chọn ngân hàng để phân tích kỹ thuật')).not.toBeInTheDocument()
    // Hiển thị tradingview chart mock và valuation band mock
    expect(screen.getByTestId('tradingview-chart-mock')).toBeInTheDocument()

    // Interactive Target P/B Valuation Simulator
    const pbSlider = await screen.findByLabelText(/Giả lập P\/B mục tiêu/i)
    expect(pbSlider).toBeInTheDocument()
    fireEvent.change(pbSlider, { target: { value: '1.83' } })
    // Implied price = 32.4 * (1.83 / 1.22) = 48.60 -> +50.0%
    expect(screen.getByText(/48\.60/)).toBeInTheDocument()

    // Asset unit label alongside Vốn CSH
    expect(screen.getByText(/TS:\s*880\.0K Tỷ/i)).toBeInTheDocument()

    // Real Session Volume Flow widget
    expect(screen.getByText(/Dòng tiền phiên gần đây/i)).toBeInTheDocument()
  })

  it('hiển thị Chưa công bố thay vì bịa đặt và Việt hóa ý kiến kiểm toán UNQUALIFIED trên Tab 3', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <SymbolAnalysisPage symbol="TCB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    const govTab = await screen.findByRole('tab', { name: /Hồ sơ quản trị & Tin tức/i })
    fireEvent.click(govTab)

    const opinions = await screen.findAllByText(/Chấp nhận toàn phần \(Unqualified\)/i)
    expect(opinions.length).toBeGreaterThanOrEqual(2)
    expect(screen.queryByText(/12\.4%/)).not.toBeInTheDocument()
    expect(screen.queryByText(/1\.35%/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Kiểm toán độc lập Big 4/i)).not.toBeInTheDocument()
    expect(screen.getAllByText(/Chưa công bố/i).length).toBeGreaterThan(0)
    expect(screen.queryByText(/^UNQUALIFIED$/)).not.toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument()
  })

  it('hiển thị HV20 đã chuẩn hóa theo năm (không nhân sqrt(252) lặp lại) và đơn vị nghìn VND rõ ràng', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <SymbolAnalysisPage symbol="TCB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    expect(await screen.findByText('HV20: 22.7%')).toBeInTheDocument()
    expect(screen.getByText('22.7%')).toBeInTheDocument()
    expect(screen.queryByText(/360\.5%/)).not.toBeInTheDocument()
    expect(screen.queryByText('.000 VND')).not.toBeInTheDocument()
    expect(screen.getAllByText('nghìn VND').length).toBeGreaterThanOrEqual(2)
  })

  it('hiển thị profile.description thực tế từ BankProfileResponse thay vì trường ảo overview/tax_code', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <SymbolAnalysisPage symbol="TCB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    const govTab = await screen.findByRole('tab', { name: /Hồ sơ quản trị & Tin tức/i })
    fireEvent.click(govTab)

    expect(await screen.findByText(/Ngân hàng Techcombank niêm yết sàn HOSE, thành lập năm 1993/i)).toBeInTheDocument()
    expect(screen.queryByText(/Mã số thuế:/i)).not.toBeInTheDocument()
  })
})
