import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { DividendTrackerWidget } from '../DividendTrackerWidget'

// Mock the API hooks
vi.mock('../../queries/useFinancials', () => ({
  useDividendRanking: vi.fn(() => ({
    data: {
      count: 3,
      ranking: [
        {
          symbol: 'TCB',
          bank_name: 'Ngân hàng TMCP Kỹ thương Việt Nam',
          latest_year: 2026,
          latest_cash_rate: 0.0,
          latest_stock_rate: 60.0,
          total_rate: 60.0,
          history_count: 2,
        },
        {
          symbol: 'TPB',
          bank_name: 'Ngân hàng TMCP Tiên Phong',
          latest_year: 2026,
          latest_cash_rate: 5.0,
          latest_stock_rate: 15.0,
          total_rate: 20.0,
          history_count: 4,
        },
        {
          symbol: 'VCB',
          bank_name: 'Ngân hàng TMCP Ngoại thương Việt Nam',
          latest_year: 2025,
          latest_cash_rate: 0.0,
          latest_stock_rate: 18.1,
          total_rate: 18.1,
          history_count: 5,
        },
      ],
    },
    isLoading: false,
    refetch: vi.fn(),
  })),
  useBankDividends: vi.fn((symbol: string) => ({
    data: {
      symbol,
      count: 2,
      history: [
        {
          year: 2026,
          cash_rate: null,
          stock_rate: 60.0,
          total_rate: 60.0,
          filing_name: 'TCB_2026_AGM_RESOLUTION.pdf',
          filing_category: 'RESOLUTION',
        },
        {
          year: 2025,
          cash_rate: null,
          stock_rate: 10.0,
          total_rate: 10.0,
          filing_name: 'TCB_2025_BOD_RESOLUTION.pdf',
          filing_category: 'PROCEDURAL',
        },
      ],
    },
    isLoading: false,
  })),
}))

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  })

describe('DividendTrackerWidget Component', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    queryClient = createTestQueryClient()
    vi.clearAllMocks()
  })

  it('renders stats banner and ranking table with institutional metrics', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <DividendTrackerWidget selectedSymbol="TCB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    expect(screen.getByText(/Bảng Xếp Hạng Chi Trả Cổ Tức Mới Nhất/i)).toBeInTheDocument()
    expect(screen.getAllByText('TCB').length).toBeGreaterThan(0)
    expect(screen.getAllByText('60.0%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('TPB').length).toBeGreaterThan(0)
    expect(screen.getByText('VCB')).toBeInTheDocument()
  })

  it('triggers onSelectSymbol callback when clicking a bank row in the ranking table', () => {
    const onSelectSymbol = vi.fn()
    render(
      <QueryClientProvider client={queryClient}>
        <DividendTrackerWidget selectedSymbol="TCB" onSelectSymbol={onSelectSymbol} />
      </QueryClientProvider>
    )

    const tpbCells = screen.getAllByText('TPB')
    // Click on the table cell (the span with font-mono)
    fireEvent.click(tpbCells[tpbCells.length - 1])

    expect(onSelectSymbol).toHaveBeenCalledWith('TPB')
  })

  it('displays the detailed timeline and resolution for the selected bank', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <DividendTrackerWidget selectedSymbol="TCB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    expect(screen.getByText(/Lịch Sử Cổ Tức TCB/i)).toBeInTheDocument()
    expect(screen.getByText(/Niên độ tài chính 2026/i)).toBeInTheDocument()
    expect(screen.getByText(/TCB_2026_AGM_RESOLUTION.pdf/i)).toBeInTheDocument()
  })

  it('renders CAR Basel II capital retention badge for zero-dividend bank ABB', async () => {
    const { useBankDividends } = await import('../../queries/useFinancials')
    vi.mocked(useBankDividends).mockReturnValueOnce({
      data: { symbol: 'ABB', count: 0, history: [] },
      isLoading: false,
    } as any)

    render(
      <QueryClientProvider client={queryClient}>
        <DividendTrackerWidget selectedSymbol="ABB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    expect(screen.getByText(/Giữ lại 100% LN \(CAR Basel II\)/i)).toBeInTheDocument()
    expect(screen.getByText(/hệ số an toàn vốn CAR chuẩn Basel II/i)).toBeInTheDocument()
  })

  it('renders pending AGM resolution badge for bank VBB', async () => {
    const { useBankDividends } = await import('../../queries/useFinancials')
    vi.mocked(useBankDividends).mockReturnValueOnce({
      data: { symbol: 'VBB', count: 0, history: [] },
      isLoading: false,
    } as any)

    render(
      <QueryClientProvider client={queryClient}>
        <DividendTrackerWidget selectedSymbol="VBB" onSelectSymbol={vi.fn()} />
      </QueryClientProvider>
    )

    expect(screen.getByText(/Chưa công bố nghị quyết ĐHĐCĐ/i)).toBeInTheDocument()
    expect(screen.getByText(/chuẩn bị công bố tài liệu phiên họp ĐHĐCĐ/i)).toBeInTheDocument()
  })
})
