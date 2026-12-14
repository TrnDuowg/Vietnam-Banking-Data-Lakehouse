import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { WatchlistBar } from '../WatchlistBar'
import { SymbolInvestorFlowPanel } from '../SymbolInvestorFlowPanel'

describe('Phase 3 Features', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('WatchlistBar toggles onlyWatchlist filter and shows default watched banks', () => {
    let only = false
    const { rerender } = render(
      <WatchlistBar
        onlyWatchlist={only}
        onToggleOnlyWatchlist={() => {
          only = !only
        }}
      />
    )
    const btn = screen.getByRole('button', { name: /Chỉ xem Watchlist/i })
    expect(btn).toBeInTheDocument()
    expect(screen.getByText('VCB')).toBeInTheDocument()
    fireEvent.click(btn)
    rerender(<WatchlistBar onlyWatchlist={only} onToggleOnlyWatchlist={() => {}} />)
    expect(screen.getByRole('button', { name: /Chỉ xem Watchlist/i })).toHaveAttribute('aria-pressed', 'true')
  })

  it('SymbolInvestorFlowPanel renders loading state cleanly', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <SymbolInvestorFlowPanel symbol="VCB" />
      </QueryClientProvider>
    )
    expect(screen.getByText(/Đang tải dòng tiền Khối ngoại/i)).toBeInTheDocument()
  })
})
