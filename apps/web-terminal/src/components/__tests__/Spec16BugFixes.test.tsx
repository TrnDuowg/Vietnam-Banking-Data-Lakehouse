import { render, screen, fireEvent, act } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { OverviewPage } from '../OverviewPage'
import { LeaderboardTable } from '../LeaderboardTable'
import { OverviewMacroRail } from '../OverviewMacroRail'
import { BulletBenchmarkWidget } from '../BulletBenchmarkWidget'
import { ValuationBandChart } from '../ValuationBandChart'
import { IncomeComboBreakdownChart } from '../IncomeComboBreakdownChart'
import { MoversWidget } from '../MoversWidget'
import { InCellSparkline } from '../KpiMiniSparkline'
import { DrawdownUnderwaterChart } from '../DrawdownUnderwaterChart'
import { CorrelationMatrixHeatmap } from '../CorrelationMatrixHeatmap'
import { NewsRatesWidget } from '../news/NewsRatesWidget'
import { BankCommandPalette } from '../BankCommandPalette'
import { ThemeProvider } from '../../context/ThemeContext'
import { useCockpitFilterStore } from '../../context/useCockpitFilterStore'
import type { BankLeaderboardItem } from '../../api'

const mockState = vi.hoisted(() => ({
  echartsOptions: [] as any[],
  banks: [
    {
      symbol: 'VCB',
      bank_name: 'Vietcombank',
      exchange: 'HOSE',
      segment: 'BIG4',
      close: 56.7,
      open: 56.5,
      high: 57.0,
      low: 56.0,
      daily_change_pct: 0.35,
      volume: 1250000,
      pe: 14.2,
      pb: 1.92,
      roe: 20.5,
      roa: 1.8,
      nim: 2.9,
      ldr: 85.4,
      total_assets: 2100000000000000,
      equity: 248490506000000,
      net_profit: 34000000000000,
      quant_score: 72.4,
      quant_rating: 'OUTPERFORM',
      latest_date: '2026-10-09',
      market_cap: 316902.0,
      sparkline_30d: [55.1, 56.0, 56.7],
    },
  ] as BankLeaderboardItem[],
}))

vi.mock('echarts-for-react/lib/core', () => ({
  default: (props: any) => {
    mockState.echartsOptions.push(props.option)
    return (
      <div
        data-testid="echarts-spec16-mock"
        data-grid-top={props.option?.grid?.top ?? ''}
        data-legend-left={props.option?.legend?.left ?? ''}
        data-not-merge={String(Boolean(props.notMerge))}
      />
    )
  },
}))

vi.mock('../../queries/useMarketData', () => ({
  useSectorCapHistory: () => ({
    data: undefined,
    isLoading: false,
  }),
  useSectorPulse: () => ({
    data: {
      avg_return_1d: 0.35,
      advancers: 1,
      decliners: 0,
      unchanged: 0,
      total_volume_m: 1.25,
      est_turnover_ty: 70.9,
      median_pb: 1.92,
      median_pe: 14.2,
      top_roe_bank: 'VCB',
      top_roe_val: 20.5,
      top_nim_bank: 'VCB',
      top_nim_val: 2.9,
      total_assets_k_ty: 2100,
      lead_direction: 'BULLISH',
      median_roe: 20.5,
      high_roe_banks_count: 1,
      bctc_period: 'TTM Q3/2026',
      market_period: '2026-10-09',
    },
    isLoading: false,
    refetch: vi.fn(),
  }),
  useLeaderboard: () => ({
    data: mockState.banks,
    isLoading: false,
    refetch: vi.fn(),
  }),
  useMovers: () => ({
    data: {
      gainers: [{ symbol: 'VCB', bank_name: 'Vietcombank', close: 56.7, metric_val: 0.35, metric_str: '+0.35%' }],
      losers: [],
      volume_leaders: [],
    },
    isLoading: false,
  }),
  useMacroKpis: () => ({
    data: {
      as_of_date: '2026-12-31',
      kpis: [
        { indicator_code: 'SBV_REFINANCING', label: 'Tái cấp vốn', current_value: 4.5, unit: '%' },
        { indicator_code: 'VNIBOR_ON', label: 'Liên ngân hàng ON', current_value: 5.2, unit: '%' },
        { indicator_code: 'USD_VND_CENTRAL', label: 'Tỷ giá trung tâm', current_value: 25120, unit: 'VND' },
        { indicator_code: 'VN10Y', label: 'TPCP 10Y', current_value: 3.45, unit: '%' },
      ],
    },
    isLoading: false,
  }),
  useMacroIndicators: () => ({
    data: {
      total_records: 2,
      records: [
        {
          date: '2026-12-31',
          date_key: 20261231,
          refinancing_rate: 4.5,
          discount_rate: 3.0,
          omo_rate: 4.0,
          interbank_on: 5.2,
          usd_vnd_central: 25120,
          usd_vnd_vcb_sell: 25490,
          usd_vnd_spread: 370,
          vn10y: null,
        },
        {
          date: '2026-12-27',
          date_key: 20261227,
          refinancing_rate: 4.5,
          discount_rate: 3.0,
          omo_rate: 4.0,
          interbank_on: 4.0,
          usd_vnd_central: 25000,
          usd_vnd_vcb_sell: 25400,
          usd_vnd_spread: 400,
          vn10y: null,
        },
      ],
      latest: {
        date: '2026-12-27',
        date_key: 20261227,
        refinancing_rate: 4.5,
        discount_rate: 3.0,
        omo_rate: 4.0,
        interbank_on: 4.0,
        usd_vnd_central: 25000,
        usd_vnd_vcb_sell: 25400,
        usd_vnd_spread: 400,
        vn10y: null,
      },
    },
    isLoading: false,
  }),
  useMarketBenchmarks: () => ({
    data: {
      total_banks: 27,
      as_of_date: '2026-10-09',
      metrics: {
        nim: { min: 1.5, q1: 2.5, median: 3.3, q3: 4.0, max: 5.5 },
        roe: { min: 5.0, q1: 12.0, median: 16.5, q3: 20.0, max: 25.0 },
        roa: { min: 0.4, q1: 1.0, median: 1.5, q3: 2.0, max: 2.8 },
        ldr: { min: 70.0, q1: 95.0, median: 109.08, q3: 118.0, max: 135.0 },
        equity_ratio: { min: 5.5, q1: 7.5, median: 9.0, q3: 11.0, max: 14.5 },
      },
    },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  }),
}))

vi.mock('../../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      getValuationBand: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        mean_pb: 1.25,
        std_pb: 0.25,
        current_pb: 1.22,
        upper_2sigma: 1.75,
        upper_1sigma: 1.5,
        lower_1sigma: 1.0,
        lower_2sigma: 0.75,
        history: [
          { period: 'Q2/2026', year: 2026, quarter: 2, pb: 1.18, equity: 180e12, roe: 16.0 },
          { period: 'Q3/2026', year: 2026, quarter: 3, pb: 1.22, equity: 189e12, roe: 16.4 },
        ],
      }),
      getIncomeBreakdown: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        data: [
          {
            year: 2026,
            quarter: 3,
            period: 'Q3/2026',
            nii: 9200,
            fee_income: 2400,
            other_income: 1100,
            net_profit: 5800,
            roe: 16.4,
            loans: 600000,
            deposits: 520000,
            ldr: 115.4,
          },
          {
            year: 2026,
            quarter: 4,
            period: 'Q4/2026',
            nii: 9000,
            fee_income: 2000,
            other_income: -1000,
            net_profit: 5100,
            roe: null,
            loans: null,
            deposits: 530000,
            ldr: null,
          },
        ],
      }),
      getDrawdown: vi.fn().mockResolvedValue({
        symbols: ['VCB', 'TCB'],
        start_date: '2023-01-01',
        data: [{ date: '2026-10-08', VCB: 56.5, VCB_drawdown: -1.2, TCB: 31.9, TCB_drawdown: -2.5 }],
      }),
      getCorrelationMatrix: vi.fn().mockResolvedValue({
        symbols: ['VCB', 'TCB'],
        matrix: [[1, 0.72], [0.72, 1]],
      }),
    },
  }
})

function renderWithProviders(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <ThemeProvider>
      <QueryClientProvider client={qc}>{ui}</QueryClientProvider>
    </ThemeProvider>
  )
}

describe('SPEC_16 Audit P0 & P1 Regression Gates', () => {
  beforeEach(() => {
    mockState.echartsOptions = []
    useCockpitFilterStore.getState().resetAllFilters()
  })

  it('OverviewPage renders market_cap in nghin ty without dividing Ty VND by 1e12', () => {
    renderWithProviders(<OverviewPage onNavigateToSymbol={vi.fn()} />)
    expect(screen.getByText(/316\.9 nghìn tỷ/i)).toBeInTheDocument()
  })

  it('LeaderboardTable displays Ty VND market_cap directly without dividing by 1e9 and labels price in k₫', () => {
    renderWithProviders(<LeaderboardTable items={mockState.banks} loading={false} />)
    expect(screen.getByText('316.902')).toBeInTheDocument()
    expect(screen.getByText('Giá khớp (k₫)')).toBeInTheDocument()
  })

  it('OverviewMacroRail selects the newest ascending macro record and resolves VN10Y KPI code', () => {
    renderWithProviders(<OverviewMacroRail bankCount={27} />)
    expect(screen.getByText('2026-12-31')).toBeInTheDocument()
    expect(screen.getByText('5.20%')).toBeInTheDocument()
    expect(screen.getByText('3.45%')).toBeInTheDocument()
  })

  it('BulletBenchmarkWidget accurately labels higher-than-median LDR instead of claiming Duoi trung vi nganh', () => {
    const { rerender } = renderWithProviders(
      <BulletBenchmarkWidget
        symbol="TCB"
        currentMetrics={{
          ldr: 126.17,
        }}
      />
    )
    expect(screen.getByText('Cao hơn trung vị (Cần theo dõi)')).toBeInTheDocument()
    expect(screen.queryByText('Dưới trung vị ngành')).not.toBeInTheDocument()

    rerender(
      <ThemeProvider>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <BulletBenchmarkWidget symbol="TCB" currentMetrics={{ ldr: 92.0 }} />
        </QueryClientProvider>
      </ThemeProvider>
    )
    expect(screen.getByText('Thanh khoản dồi dào (Q1)')).toBeInTheDocument()

    rerender(
      <ThemeProvider>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <BulletBenchmarkWidget symbol="TCB" currentMetrics={{ ldr: 102.0 }} />
        </QueryClientProvider>
      </ThemeProvider>
    )
    expect(screen.getByText('Thấp hơn trung vị (Tốt)')).toBeInTheDocument()
  })

  it('ValuationBandChart keeps ±1σ / ±2σ Bands badge outside uppercase h3 so lowercase sigma is preserved', async () => {
    renderWithProviders(<ValuationBandChart symbol="TCB" />)
    const badge = await screen.findByText('±1σ / ±2σ Bands')
    expect(badge.closest('h3')).toBeNull()
    expect(badge.className).toContain('whitespace-nowrap')
  })

  it('IncomeComboBreakdownChart centers top legend, passes notMerge=true, and isolates yAxis options across all 3 tabs', async () => {
    renderWithProviders(<IncomeComboBreakdownChart symbol="TCB" />)
    const chart = await screen.findByTestId('echarts-spec16-mock')
    expect(Number(chart.getAttribute('data-grid-top'))).toBeGreaterThanOrEqual(46)
    expect(chart.getAttribute('data-legend-left')).toBe('center')
    expect(chart.getAttribute('data-not-merge')).toBe('true')

    fireEvent.click(screen.getByRole('button', { name: /2\. Cơ cấu TOI 100%/i }))
    const stackedOpt = mockState.echartsOptions[mockState.echartsOptions.length - 1]
    expect(Array.isArray(stackedOpt?.yAxis)).toBe(false)
    expect(stackedOpt?.yAxis?.name).toBe('Tỷ trọng %')

    fireEvent.click(screen.getByRole('button', { name: /3\. Tín dụng & LDR/i }))
    const ldrOpt = mockState.echartsOptions[mockState.echartsOptions.length - 1]
    expect(Array.isArray(ldrOpt?.yAxis)).toBe(true)
    expect(ldrOpt?.yAxis?.[0]?.max).toBeUndefined()
  })

  it('MoversWidget compact uses short Biến động title to avoid truncation in 240px left rail', () => {
    renderWithProviders(
      <MoversWidget
        movers={{
          gainers: [{ symbol: 'VCB', bank_name: 'Vietcombank', close: 56.7, metric_val: 0.35, metric_str: '+0.35%' }],
          losers: [],
          volume_leaders: [],
        }}
        loading={false}
        compact
      />
    )
    expect(screen.getByText('Biến động')).toBeInTheDocument()
    expect(screen.queryByText('Biến động phiên')).not.toBeInTheDocument()
  })

  it('InCellSparkline centers flat series vertically and drops NaN points', () => {
    const { container } = renderWithProviders(
      <InCellSparkline data={[30, Number.NaN, 30, 30]} width={64} height={16} />
    )
    const pathEl = container.querySelector('svg path')
    const dAttr = pathEl?.getAttribute('d') || ''
    expect(dAttr).not.toContain('NaN')
    expect(dAttr).toContain('8.0')
    expect(dAttr).not.toContain('14.0')
  })

  it('DrawdownUnderwaterChart and CorrelationMatrixHeatmap pass notMerge=true', async () => {
    renderWithProviders(<DrawdownUnderwaterChart symbols={['VCB', 'TCB']} startDate="2023-01-01" />)
    const ddChart = await screen.findByTestId('echarts-spec16-mock')
    expect(ddChart.getAttribute('data-not-merge')).toBe('true')

    renderWithProviders(<CorrelationMatrixHeatmap symbols={['VCB', 'TCB']} startDate="2023-01-01" />)
    const charts = await screen.findAllByTestId('echarts-spec16-mock')
    expect(charts[charts.length - 1].getAttribute('data-not-merge')).toBe('true')
  })

  it('IncomeComboBreakdownChart normalizes negative other_income cleanly and formats null tooltip fields as dash', async () => {
    renderWithProviders(<IncomeComboBreakdownChart symbol="TCB" />)
    await screen.findByTestId('echarts-spec16-mock')

    const comboOpt = mockState.echartsOptions[0]
    const comboTooltip = comboOpt?.tooltip?.formatter?.([
      { name: 'Q4/2026', seriesName: 'Tỷ suất ROE (%)', color: '#f0b541', value: null },
      { name: 'Q4/2026', seriesName: 'Thu nhập lãi thuần (NII)', color: '#ff8a3d', value: 9000 },
    ])
    expect(comboTooltip).toContain('—')
    expect(comboTooltip).not.toContain('0.00%')

    fireEvent.click(screen.getByRole('button', { name: /2\. Cơ cấu TOI 100%/i }))
    const stackedOpt = mockState.echartsOptions[mockState.echartsOptions.length - 1]
    const niiQ4 = stackedOpt?.series?.[0]?.data?.[1]
    const feeQ4 = stackedOpt?.series?.[1]?.data?.[1]
    expect(niiQ4).toBeLessThanOrEqual(80)
    expect(niiQ4 + feeQ4).toBeLessThanOrEqual(100)
  })

  it('NewsRatesWidget picks newest chronological date when records are unsorted', () => {
    renderWithProviders(<NewsRatesWidget />)
    expect(screen.getByText('2026-12-31')).toBeInTheDocument()
    expect(screen.getByText('5.20%')).toBeInTheDocument()
  })

  it('BulletBenchmarkWidget safely ignores NaN metrics instead of rendering NaN%', () => {
    renderWithProviders(<BulletBenchmarkWidget symbol="TCB" currentMetrics={{ ldr: Number.NaN, roe: 16.5 }} />)
    expect(screen.queryByText(/NaN%/)).not.toBeInTheDocument()
    expect(screen.queryByText('Cao hơn trung vị (Cần theo dõi)')).not.toBeInTheDocument()
  })

  it('BankCommandPalette synchronizes theme toggle with ThemeContext storage key', () => {
    vi.useFakeTimers()
    localStorage.setItem('vietbank_lakehouse_theme', 'dark')
    renderWithProviders(<BankCommandPalette currentTab="overview" onNavigateToSymbol={vi.fn()} />)
    fireEvent.click(screen.getByRole('combobox'))
    fireEvent.click(screen.getByText(/Chuyển đổi Giao diện Sáng \/ Tối/i))
    act(() => {
      vi.advanceTimersByTime(500)
    })
    vi.useRealTimers()
    expect(localStorage.getItem('vietbank_lakehouse_theme')).toBe('light')
  })
})
