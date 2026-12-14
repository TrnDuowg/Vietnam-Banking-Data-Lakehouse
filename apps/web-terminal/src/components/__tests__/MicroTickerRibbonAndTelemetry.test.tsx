import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MicroTickerRibbon } from '../MicroTickerRibbon'
import { SystemTelemetry } from '../SystemTelemetry'

const mockLeaderboard = [
  { symbol: 'VCB', bank_name: 'Vietcombank', exchange: 'HOSE', close: 68.5, daily_change_pct: 1.25, volume: 1000000 },
  { symbol: 'BID', bank_name: 'BIDV', exchange: 'HOSE', close: 42.1, daily_change_pct: -0.5, volume: 800000 },
  { symbol: 'TCB', bank_name: 'Techcombank', exchange: 'HOSE', close: 24.3, daily_change_pct: 2.1, volume: 1500000 },
  { symbol: 'MBB', bank_name: 'MB Bank', exchange: 'HOSE', close: 22.8, daily_change_pct: 0.0, volume: 1200000 },
]

vi.mock('../../queries/useMarketData', () => ({
  useLeaderboard: () => ({
    data: mockLeaderboard,
    isLoading: false,
  }),
  useSectorPulse: () => ({
    data: {
      market_period: '2026-10-09',
      bctc_period: 'TTM Q3/2026',
    },
    isFetching: false,
    isError: false,
  }),
}))

describe('MicroTickerRibbon Component', () => {
  const queryClient = new QueryClient()

  it('kết xuất danh sách các mã ngân hàng dẫn dắt thanh khoản với giá và biến động', () => {
    const handleSelectSymbol = vi.fn()
    render(
      <QueryClientProvider client={queryClient}>
        <MicroTickerRibbon onSelectSymbol={handleSelectSymbol} />
      </QueryClientProvider>
    )

    expect(screen.getByText('VCB')).toBeInTheDocument()
    expect(screen.getByText('TCB')).toBeInTheDocument()
    expect(screen.getByText('+1.3%')).toBeInTheDocument()
    expect(screen.getByText('-0.5%')).toBeInTheDocument()
  })

  it('gọi hàm onSelectSymbol khi người dùng click vào mã cổ phiếu', () => {
    const handleSelectSymbol = vi.fn()
    render(
      <QueryClientProvider client={queryClient}>
        <MicroTickerRibbon onSelectSymbol={handleSelectSymbol} />
      </QueryClientProvider>
    )

    const vcbButton = screen.getByRole('button', { name: /Mở mã VCB/i })
    fireEvent.click(vcbButton)
    expect(handleSelectSymbol).toHaveBeenCalledWith('VCB')
  })
})

describe('SystemTelemetry Component', () => {
  const queryClient = new QueryClient()

  it('kết xuất trạng thái đồng bộ Lakehouse từ DuckDB, không lặp tiền tố EOD và hiển thị UTC+7', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <SystemTelemetry />
      </QueryClientProvider>
    )

    expect(screen.getByText(/SYNCED/i)).toBeInTheDocument()
    expect(screen.getByText('EOD 2026-10-09')).toBeInTheDocument()
    expect(screen.queryByText(/EOD EOD/i)).not.toBeInTheDocument()
    expect(screen.getByText('DUCKDB GOLD')).toBeInTheDocument()
    expect(screen.getByText('UTC+7')).toBeInTheDocument()
  })
})
