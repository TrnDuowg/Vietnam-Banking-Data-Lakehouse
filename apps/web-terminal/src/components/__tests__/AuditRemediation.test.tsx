import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BankCommandPalette } from '../BankCommandPalette'
import { MetricTooltip, METRIC_EXPLANATIONS } from '../MetricTooltip'
import { Sidebar } from '../Sidebar'
import { SectorMacroChart } from '../SectorMacroChart'
import { SymbolAnalysisPage } from '../SymbolAnalysisPage'
import { FinancialStatementsPage } from '../FinancialStatementsPage'
import { ThemeProvider } from '../../context/ThemeContext'
import { useCockpitFilterStore } from '../../context/useCockpitFilterStore'
import type { BankLeaderboardItem } from '../../api'

vi.mock('echarts-for-react/lib/core', () => ({
  default: () => <div data-testid="echarts-mock" />,
}))

vi.mock('../TradingViewChart', () => ({
  TradingViewChart: () => <div data-testid="tradingview-mock" />,
}))

vi.mock('../ValuationBandChart', () => ({
  ValuationBandChart: () => <div data-testid="valuation-band-mock" />,
}))

vi.mock('../../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      getLeaderboard: vi.fn().mockResolvedValue([
        {
          symbol: 'TCB',
          bank_name: 'Ngân hàng TMCP Kỹ thương Việt Nam',
          exchange: 'HOSE',
          segment: 'TOP_PRIVATE',
          close: 32.35,
          open: 31.85,
          high: 32.5,
          low: 31.7,
          daily_change_pct: 1.57,
          volume: 15210000,
          pe: 8.5,
          pb: 1.32,
          roe: 16.35,
          roa: 2.43,
          nim: 3.38,
          ldr: 126.17,
          total_assets: 900000000000000,
          equity: 150000000000000,
          net_profit: 22000000000000,
          quant_score: 62.0,
          quant_rating: 'OUTPERFORM',
          latest_date: '2026-10-09',
        },
        {
          symbol: 'VCB',
          bank_name: 'Ngân hàng TMCP Ngoại thương Việt Nam',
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
        },
      ]),
      getSectorPulse: vi.fn().mockResolvedValue({
        avg_return_1d: 0.5,
        advancers: 2,
        decliners: 0,
        unchanged: 0,
        total_volume_m: 16.5,
        est_turnover_ty: 500,
        median_pb: 1.4,
        median_pe: 10.0,
        bctc_period: 'Q2/2026',
        market_period: '2026-10-09',
      }),
      getMarketBenchmarks: vi.fn().mockResolvedValue({
        metrics: { pe: { median: 10.5 }, pb: { median: 1.15 }, roe: { median: 16.35 }, nim: { median: 3.3 } },
        total_banks: 27,
      }),
      getBankProfile: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        bank_name: 'Ngân hàng TMCP Kỹ thương Việt Nam (Techcombank)',
        exchange: 'HOSE',
        segment: 'TOP_PRIVATE',
        founded_year: 1993,
        headquarters: 'Hà Nội, Việt Nam',
        website: 'https://techcombank.com',
        employees: null,
        charter_capital_ty: 70450,
        description: 'Ngân hàng Ngân hàng TMCP Kỹ thương Việt Nam niêm yết sàn HOSE, thành lập năm 1993',
      }),
      getQuantFactors: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        latest_date: '2026-10-09',
        quant_score: 62.0,
        quant_rating: 'OUTPERFORM',
        factors: {},
      }),
      getTechnicalBars: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        timeframe: '1D',
        bars: [
          {
            time: '2026-10-08',
            open: 31.8,
            high: 32.1,
            low: 31.6,
            close: 31.85,
            volume: 13150000,
          },
          {
            time: '2026-10-09',
            open: 31.9,
            high: 32.5,
            low: 31.7,
            close: 32.35,
            volume: 15210000,
          },
        ],
      }),
      getBankAuditLineage: vi.fn().mockResolvedValue({
        symbol: 'TCB',
        filing_traces: [],
        camels_traces: [],
      }),
      getFinancialRatiosHistory: vi.fn().mockResolvedValue({ symbol: 'TCB', ratios: [] }),
      getFinancialStatementsPivot: vi.fn().mockResolvedValue({ symbol: 'TCB', periods: [], rows: [] }),
    },
  }
})

const createClient = () =>
  new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })

describe('WCAG Accessibility & Performance Audit Remediation', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/')
    useCockpitFilterStore.getState().resetAllFilters()
  })

  it('BankCommandPalette hides aria-activedescendant when closed and advances on ArrowDown when open', () => {
    const qc = createClient()
    render(
      <QueryClientProvider client={qc}>
        <ThemeProvider>
          <BankCommandPalette />
        </ThemeProvider>
      </QueryClientProvider>
    )

    const input = screen.getByRole('combobox')
    expect(input).not.toHaveAttribute('aria-activedescendant')

    fireEvent.click(input)
    const initialDescendant = input.getAttribute('aria-activedescendant')
    expect(initialDescendant).toMatch(/-0$/)

    fireEvent.keyDown(input, { key: 'ArrowDown' })
    const nextDescendant = input.getAttribute('aria-activedescendant')
    expect(nextDescendant).toMatch(/-1$/)
    expect(nextDescendant).not.toBe(initialDescendant)
  })

  it('useCockpitFilterStore isolates transient hover symbol highlight without mutating URL search', () => {
    useCockpitFilterStore.getState().setHighlightedSymbol('HDB')
    expect(useCockpitFilterStore.getState().highlightedSymbol).toBe('HDB')
    expect(window.location.search).not.toContain('sym=HDB')
  })

  it('MetricTooltip opens on keyboard focus and dismisses on Escape with visible focus ring', () => {
    render(<MetricTooltip metric="PB" label="P/B" />)
    const btn = screen.getByRole('button', { name: /giải thích chỉ số/i })
    expect(btn.className).toContain('focus-visible:ring-2')

    fireEvent.focus(btn)
    expect(screen.getByText(METRIC_EXPLANATIONS.PB.definition)).toBeInTheDocument()

    fireEvent.keyDown(btn, { key: 'Escape' })
    expect(screen.queryByText(METRIC_EXPLANATIONS.PB.definition)).not.toBeInTheDocument()
  })

  it('Sidebar uses semantic disclosure navigation instead of invalid menubar/menuitem roles', () => {
    const { container } = render(
      <Sidebar activeTab="overview" onTabChange={vi.fn()} selectedSymbol="TCB" initialExpanded={true} />
    )
    expect(container.querySelector('[role="menubar"]')).toBeNull()
    expect(container.querySelector('[role="menu"]')).toBeNull()
    expect(container.querySelector('[role="menuitem"]')).toBeNull()
  })

  it('SectorMacroChart exposes keyboard-accessible quadrant regions and bank bubbles', () => {
    const handleQuadrant = vi.fn()
    const handleHighlight = vi.fn()
    const banks = [
      {
        symbol: 'TCB',
        bank_name: 'Techcombank',
        exchange: 'HOSE',
        segment: 'TOP_PRIVATE',
        close: 32.35,
        open: 31.85,
        daily_change_pct: 1.5,
        pb: 1.1,
        roe: 18.0,
        pe: 8.5,
        nim: 3.4,
        volume: 1000000,
        total_assets: 900000,
        quant_score: 65,
      },
      {
        symbol: 'VCB',
        bank_name: 'Vietcombank',
        exchange: 'HOSE',
        segment: 'BIG4',
        close: 56.7,
        open: 56.5,
        daily_change_pct: 0.35,
        pb: 1.9,
        roe: 20.5,
        pe: 14.2,
        nim: 2.9,
        volume: 1000000,
        total_assets: 1800000,
        quant_score: 75,
      },
    ] as unknown as BankLeaderboardItem[]

    const { container } = render(
      <QueryClientProvider client={createClient()}>
        <SectorMacroChart
          banks={banks}
          medianPb={1.4}
          medianRoe={17.0}
          onSelectSymbol={vi.fn()}
          onSelectQuadrant={handleQuadrant}
          onHighlightSymbol={handleHighlight}
        />
      </QueryClientProvider>
    )

    const svg = container.querySelector('svg[role="img"]')
    expect(svg).not.toBeNull()

    const q1Button = screen.getByRole('button', { name: /Vùng Q1/i })
    expect(q1Button).toHaveAttribute('tabindex', '0')
    fireEvent.keyDown(q1Button, { key: 'Enter' })
    expect(handleQuadrant).toHaveBeenCalledWith('Q1')

    const tcbBubble = screen.getByRole('button', { name: /Ngân hàng TCB/i })
    expect(tcbBubble).toHaveAttribute('tabindex', '0')
    fireEvent.keyDown(tcbBubble, { key: 'Enter' })
    expect(handleHighlight).toHaveBeenCalledWith('TCB')
  })

  it('SymbolAnalysisPage provides ARIA tablist/tab semantics, ArrowRight navigation, and deduplicates description', async () => {
    const qc = createClient()
    render(
      <QueryClientProvider client={qc}>
        <ThemeProvider>
          <SymbolAnalysisPage symbol="TCB" onSelectSymbol={vi.fn()} />
        </ThemeProvider>
      </QueryClientProvider>
    )

    const tablist = screen.getByRole('tablist', { name: /Phân hệ phân tích mã cổ phiếu/i })
    expect(tablist).toBeInTheDocument()
    const tabs = screen.getAllByRole('tab')
    expect(tabs).toHaveLength(3)
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true')

    fireEvent.keyDown(tabs[0], { key: 'ArrowRight' })
    expect(tabs[1]).toHaveAttribute('aria-selected', 'true')

    fireEvent.click(tabs[2])
    expect(await screen.findByText(/Ngân hàng TMCP Kỹ thương Việt Nam niêm yết sàn HOSE/i)).toBeInTheDocument()
    expect(screen.queryByText(/Ngân hàng Ngân hàng/i)).toBeNull()
  })

  it('FinancialStatementsPage supports ArrowRight navigation across tabs', () => {
    const qc = createClient()
    render(
      <QueryClientProvider client={qc}>
        <ThemeProvider>
          <FinancialStatementsPage initialSymbol="TCB" />
        </ThemeProvider>
      </QueryClientProvider>
    )

    const ratiosTab = screen.getByRole('tab', { name: /Tỷ số Tài chính/i })
    const bsTab = screen.getByRole('tab', { name: /Cân đối Kế toán/i })
    expect(ratiosTab).toHaveAttribute('aria-selected', 'true')

    fireEvent.keyDown(ratiosTab, { key: 'ArrowRight' })
    expect(bsTab).toHaveAttribute('aria-selected', 'true')
  })
})
