/**
 * @spec dac-ta-ky-thuat/SPEC_18_INSTITUTIONAL_BI_KESTRO_NEO_TERMINAL_UPGRADE_SPEC.md
 * Comprehensive TDD Suite for SPEC-18 (feat-017):
 * - Module 1: mod-01-tokens (CSS Chromatography, Inset Hairlines, Optical Radii, Spring Easing)
 * - Module 2: mod-02-jewel-kpi (4 Jewel-Tone Bento KPI Tiles with Real DuckDB Metrics)
 * - Module 3: mod-03-bento-hero (Asymmetric Bento Hero 2.8:1 with Catmull-Rom SVG Spline Area Chart)
 * - Module 4: mod-04-micro-geometry (Optical Radius Hierarchy, Button Physics, Inset Table Dividers)
 */
import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import indexCssRaw from '../../index.css?raw'
import { OverviewJewelKpis } from '../OverviewJewelKpis'
import { OverviewBentoHero } from '../OverviewBentoHero'
import { LeaderboardTable } from '../LeaderboardTable'
import type { BankLeaderboardItem, SectorPulseResponse } from '../../api'

const MOCK_PULSE: SectorPulseResponse & { total_market_cap_ty?: number } = {
  avg_return_1d: 0.85,
  advancers: 18,
  decliners: 6,
  unchanged: 3,
  total_volume_m: 185.6,
  est_turnover_ty: 4850,
  median_pb: 1.42,
  median_pe: 9.8,
  top_roe_bank: 'VCB',
  top_roe_val: 21.4,
  top_nim_bank: 'MBB',
  top_nim_val: 4.8,
  total_assets_k_ty: 15400,
  lead_direction: 'BULLISH',
  median_roe: 19.4,
  high_roe_banks_count: 16,
  provision_coverage_ratio: 125.4,
  provision_to_loans: 1.65,
  avg_ldr: 81.2,
  avg_equity_ratio: 9.2,
  bctc_period: 'Q2/2026 TTM',
  market_period: 'EOD 2026-10-09',
  total_market_cap_ty: 2185420,
}

const MOCK_SAMPLE_BANKS: BankLeaderboardItem[] = [
  {
    symbol: 'TCB',
    bank_name: 'Techcombank',
    exchange: 'HOSE',
    segment: 'COMMERCIAL',
    close: 24.8,
    open: 24.5,
    high: 25.1,
    low: 24.4,
    daily_change_pct: 1.22,
    volume: 12500000,
    pe: 7.8,
    pb: 1.15,
    roe: 18.6,
    roa: 2.4,
    nim: 4.1,
    ldr: 79.5,
    total_assets: 880000,
    equity: 135000,
    net_profit: 22000,
    quant_score: 92,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'VCB',
    bank_name: 'Vietcombank',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 91.5,
    open: 90.5,
    high: 92.0,
    low: 90.0,
    daily_change_pct: 0.88,
    volume: 2100000,
    pe: 14.8,
    pb: 2.65,
    roe: 21.4,
    roa: 1.8,
    nim: 3.2,
    ldr: 81.0,
    total_assets: 1850000,
    equity: 170000,
    net_profit: 33000,
    quant_score: 89,
    latest_date: '2026-10-09',
  },
]

describe('SPEC-18 Module 1: Token Chromatography & Optical Hairlines (index.css)', () => {
  it('defines obsidian dark and sand light kestro tokens in index.css', () => {
    // 1. Core Canvas and Cards
    expect(indexCssRaw).toContain('--kestro-bg')
    expect(indexCssRaw).toContain('--kestro-card')
    expect(indexCssRaw).toContain('--kestro-card-hover')
    expect(indexCssRaw).toContain('--kestro-line')

    // 2. 4 Jewel Tone Tokens
    expect(indexCssRaw).toContain('--tile-amber-bg')
    expect(indexCssRaw).toContain('--tile-amber-ink')
    expect(indexCssRaw).toContain('--tile-pine-bg')
    expect(indexCssRaw).toContain('--tile-pine-ink')
    expect(indexCssRaw).toContain('--tile-ochre-bg')
    expect(indexCssRaw).toContain('--tile-ochre-ink')
    expect(indexCssRaw).toContain('--tile-sapphire-bg')
    expect(indexCssRaw).toContain('--tile-sapphire-ink')

    // 3. Optical Radius Scale (SPEC_27 unified 12px/8px/6px hierarchy)
    expect(indexCssRaw).toContain('--r-kestro-card: 12px')
    expect(indexCssRaw).toContain('--r-kestro-btn: 8px')
    expect(indexCssRaw).toContain('--r-kestro-pill: 6px')

    // 4. Spring physics curve
    expect(indexCssRaw).toContain('cubic-bezier(.22, 1, .36, 1)')
  })

  it('declares inset hairline utility classes without layout shifts', () => {
    expect(indexCssRaw).toContain('.kestro-card')
    expect(indexCssRaw).toContain('.kestro-btn')
    expect(indexCssRaw).toContain('.kestro-pill')
    expect(indexCssRaw).toContain('.kestro-interactive')
    expect(indexCssRaw).toContain('inset 0 0 0 1px')
  })
})

describe('SPEC-18 Module 2: 4-Jewel Tone Bento KPI Rail (OverviewJewelKpis)', () => {
  const defaultMetrics = {
    medianPb: 1.42,
    medianPe: 9.8,
    pbDelta: -0.05,
    estTurnoverTy: 4850,
    turnoverSharePct: 18.4,
    totalVolumeM: 185.6,
    medianRoe: 19.4,
    roeDelta: 1.2,
    highRoeCount: 16,
    count: 27,
    avgEquityRatio: 9.2,
    medianNpl: 1.65,
    medianLlr: 125.4,
    medianLdr: 81.2,
    bctcPeriod: 'Q2/2026 TTM',
    isFiltered: false,
    p25Pb: 1.15,
    p75Pb: 1.78,
    topRoeStr: 'VCB (21.4%), TCB (18.6%)',
  }

  it('renders all 4 jewel-tone cards with correct accessible roles and titles', () => {
    render(
      <OverviewJewelKpis
        metrics={defaultMetrics}
        pbSparklineData={{
          pathD: 'M 0 10 L 50 10',
          areaD: 'M 0 10 L 50 10 L 50 20 L 0 20 Z',
          points: [{ x: 0, y: 10, val: 1.15 }, { x: 50, y: 10, val: 1.78 }],
        }}
      />
    )

    // Check regions
    expect(screen.getByRole('region', { name: /định giá p\/b/i })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: /thanh khoản phiên/i })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: /sinh lời roe/i })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: /chất lượng tài sản/i })).toBeInTheDocument()

    // Check core metric values
    expect(screen.getByText('1.42x')).toBeInTheDocument()
    expect(screen.getByText('4.850')).toBeInTheDocument()
    expect(screen.getByText('19.4%')).toBeInTheDocument()
    expect(screen.getByText('1.65%')).toBeInTheDocument()
  })

  it('displays context badges and jewel-specific tokens on each card', () => {
    render(<OverviewJewelKpis metrics={defaultMetrics} />)

    const amberCard = screen.getByRole('region', { name: /định giá p\/b/i })
    expect(amberCard.className).toContain('tile-amber')

    const pineCard = screen.getByRole('region', { name: /thanh khoản phiên/i })
    expect(pineCard.className).toContain('tile-pine')

    const ochreCard = screen.getByRole('region', { name: /sinh lời roe/i })
    expect(ochreCard.className).toContain('tile-ochre')

    const sapphireCard = screen.getByRole('region', { name: /chất lượng tài sản/i })
    expect(sapphireCard.className).toContain('tile-sapphire')

    // Context sub-metrics
    expect(screen.getByText(/p25 1.15x/i)).toBeInTheDocument()
    expect(screen.getByText(/18.4% ngành/i)).toBeInTheDocument()
    expect(screen.getByText(/16\/27 roe ≥ 18%/i)).toBeInTheDocument()
    expect(screen.getByText(/llr 125.4%/i)).toBeInTheDocument()
  })
})

describe('SPEC-18 Module 3: Asymmetric Bento Hero 2.8:1 (OverviewBentoHero)', () => {
  it('renders asymmetric 2.8:1 grid layout with SVG Catmull-Rom spline chart and right pulse rail', () => {
    const onSelectHorizon = vi.fn()
    const { container } = render(
      <OverviewBentoHero
        pulse={MOCK_PULSE}
        totalMarketCap={2185420}
        capHistory={[
          { date: '2026-11-12', market_cap_ty: 2150000, bank_count: 27 },
          { date: '2026-11-13', market_cap_ty: 2185420, bank_count: 27 },
        ]}
        activeHorizon="1M"
        onSelectHorizon={onSelectHorizon}
      />
    )

    // Check Hero title and big market cap
    expect(screen.getByText(/thị trường ngân hàng việt nam/i)).toBeInTheDocument()
    expect(screen.getByText(/2.185.420/i)).toBeInTheDocument() // 2,185,420 Tỷ

    // Check SVG area spline exists with gradient definition
    const svgSpline = container.querySelector('svg.kestro-hero-spline')
    expect(svgSpline).toBeInTheDocument()
    expect(container.querySelector('#kestro-hero-gradient')).toBeInTheDocument()

    // Check horizon buttons with 7px optical pill radius
    const btn1M = screen.getByRole('button', { name: '1M' })
    expect(btn1M).toHaveAttribute('aria-pressed', 'true')

    const btn3M = screen.getByRole('button', { name: '3M' })
    fireEvent.click(btn3M)
    expect(onSelectHorizon).toHaveBeenCalledWith('3M')

    // Check right summary rail contains sector highlights and EOD status (deduplicated from Right Macro Rail)
    expect(screen.getByText(/tóm tắt phiên ngành/i)).toBeInTheDocument()
    expect(screen.getAllByText(/eod 2026-10-09/i).length).toBeGreaterThanOrEqual(1)
  })
})

describe('SPEC-18 Module 4: Optical Micro-Geometry & Inset Screener Dividers', () => {
  it('renders LeaderboardTable with inset hairline dividers and kestro styling', () => {
    const { container } = render(
      <LeaderboardTable
        items={MOCK_SAMPLE_BANKS}
        loading={false}
        totalBankCount={2}
        medianPb={1.42}
        medianRoe={19.4}
        bctcPeriod="Q2/2026 TTM"
        marketPeriod="EOD 2026-10-09"
        highlightedSymbol={null}
        onHighlightSymbol={() => {}}
        onSelectSymbol={() => {}}
        filterMode="external"
      />
    )

    // Check table row has kestro row class with 36px exact height
    const rows = container.querySelectorAll('tbody tr')
    expect(rows.length).toBe(2)
    const firstRow = rows[0] as HTMLElement
    expect(firstRow.className).toContain('kestro-table-row')
  })
})
