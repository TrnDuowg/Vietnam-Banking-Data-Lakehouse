import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { LeaderboardTable } from '../LeaderboardTable'
import type { BankLeaderboardItem } from '../../api'

const sampleBanks: BankLeaderboardItem[] = [
  {
    symbol: 'TCB',
    bank_name: 'Techcombank',
    exchange: 'HOSE',
    segment: 'TOP_PRIVATE',
    close: 35000,
    open: 34500,
    high: 35200,
    low: 34400,
    daily_change_pct: 1.45,
    volume: 12000000,
    pe: 7.5,
    pb: 1.3,
    roe: 16.5,
    roa: 2.3,
    nim: 4.1,
    ldr: 78.2,
    total_assets: 950000,
    equity: 150000,
    net_profit: 7200,
    latest_date: '2026-12-30',
    casa: 40.9,
    casa_period: 'Q4/2025',
    is_casa_carried_forward: true,
    npl: 1.13,
    npl_period: 'Q3/2026',
    is_npl_carried_forward: false,
  },
  {
    symbol: 'BID',
    bank_name: 'BIDV',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 42000,
    open: 42100,
    high: 42300,
    low: 41800,
    daily_change_pct: -0.24,
    volume: 4500000,
    pe: 10.1,
    pb: 1.7,
    roe: 18.2,
    roa: 1.0,
    nim: 2.5,
    ldr: 81.4,
    total_assets: 2500000,
    equity: 140000,
    net_profit: 7800,
    latest_date: '2026-12-30',
    casa: null,
    casa_period: null,
    is_casa_carried_forward: null,
    npl: 1.26,
    npl_period: 'Q4/2025',
    is_npl_carried_forward: true,
  },
]

describe('LeaderboardTable provenance badges', () => {
  it('shows carried-forward period tags for older CASA/NPL filings and keeps missing CASA blank', () => {
    render(
      <LeaderboardTable
        items={sampleBanks}
        loading={false}
        onSelectSymbol={vi.fn()}
      />
    )

    const tcbRow = screen.getByText('TCB').closest('tr')
    expect(tcbRow).not.toBeNull()
    const tcbBadge = within(tcbRow as HTMLElement).getByText('Q4/2025')
    expect(tcbBadge).toHaveAttribute('tabindex', '0')
    expect(tcbBadge.getAttribute('title')).toMatch(/Q4\/2025/)
    expect(within(tcbRow as HTMLElement).getByText('40.9%')).toBeInTheDocument()
    expect(within(tcbRow as HTMLElement).getByText('1.13%')).toBeInTheDocument()
    expect(within(tcbRow as HTMLElement).queryByText('Q3/2026')).not.toBeInTheDocument()

    const bidRow = screen.getByText('BID').closest('tr')
    expect(bidRow).not.toBeNull()
    const bidCells = within(bidRow as HTMLElement).getAllByRole('cell')
    // Column index 11 is CASA (0-based among 15 columns)
    expect(bidCells[11]).toHaveTextContent('—')
    const bidNplBadge = within(bidCells[12]).getByText('Q4/2025')
    expect(bidNplBadge).toHaveAttribute('tabindex', '0')
    expect(bidNplBadge.getAttribute('title')).toMatch(/Q4\/2025/)
  })
})
