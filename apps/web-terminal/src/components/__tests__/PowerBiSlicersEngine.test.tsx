import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { SectorMacroChart } from '../SectorMacroChart'
import type { BankLeaderboardItem } from '../../api'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: false }
  }
})

const renderWithClient = (ui: React.ReactElement) => {
  return render(
    <QueryClientProvider client={queryClient}>
      {ui}
    </QueryClientProvider>
  )
}

const mockBanks = [
  {
    symbol: 'VCB',
    bank_name: 'Ngân hàng TMCP Ngoại thương Việt Nam',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 92000,
    open: 91500,
    daily_change_pct: 0.55,
    pb: 3.1,
    roe: 22.4,
    pe: 14.2,
    nim: 3.2,
    volume: 1500000,
    total_assets: 1800000000000,
    quant_score: 85
  },
  {
    symbol: 'BID',
    bank_name: 'Ngân hàng TMCP Đầu tư và Phát triển Việt Nam',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 48000,
    open: 48200,
    daily_change_pct: -0.41,
    pb: 2.1,
    roe: 18.2,
    pe: 11.5,
    nim: 2.8,
    volume: 2100000,
    total_assets: 2100000000000,
    quant_score: 80
  },
  {
    symbol: 'TCB',
    bank_name: 'Ngân hàng TMCP Kỹ thương Việt Nam',
    exchange: 'HOSE',
    segment: 'TOP_PRIVATE',
    close: 24500,
    open: 24000,
    daily_change_pct: 2.08,
    pb: 1.1,
    roe: 16.5,
    pe: 7.2,
    nim: 4.1,
    volume: 8500000,
    total_assets: 800000000000,
    quant_score: 88
  },
  {
    symbol: 'BVB',
    bank_name: 'Ngân hàng TMCP Bản Việt',
    exchange: 'UPCOM',
    segment: 'MID_SMALL',
    close: 11200,
    open: 11200,
    daily_change_pct: 0.0,
    pb: 0.85,
    roe: 8.5,
    pe: 9.1,
    nim: 2.3,
    volume: 350000,
    total_assets: 90000000000,
    quant_score: 65
  }
] as unknown as BankLeaderboardItem[]

describe('Power BI In-Memory Engine & Cross-Filtering Interactions', () => {
  it('SectorMacroChart hiển thị các nút Slicer phân khúc trên header và cho phép tương tác lọc chéo', () => {
    const handleSelectSegment = vi.fn()
    const handleSelectSymbol = vi.fn()
    const handleHighlightSymbol = vi.fn()

    renderWithClient(
      <SectorMacroChart
        banks={mockBanks}
        medianPb={1.6}
        medianRoe={17.3}
        onSelectSymbol={handleSelectSymbol}
        onSelectSegment={handleSelectSegment}
        onHighlightSymbol={handleHighlightSymbol}
        selectedSegment="ALL"
      />
    )

    // Kiểm tra các nút Slicer phân khúc trên header (nhãn Quốc doanh thay vì Big 4)
    const big4Btn = screen.getByRole('button', { name: /^Quốc doanh \(/i })
    expect(big4Btn).toBeInTheDocument()

    const topPrivateBtn = screen.getByRole('button', { name: /^TMCP Lớn \(/i })
    expect(topPrivateBtn).toBeInTheDocument()

    // Bấm chọn Quốc doanh -> gọi hàm callback onSelectSegment với 'BIG4'
    fireEvent.click(big4Btn)
    expect(handleSelectSegment).toHaveBeenCalledWith('BIG4')
  })

  it('SectorMacroChart cho phép bấm vào legend bên dưới để kích hoạt lọc phân khúc kiểu Power BI', () => {
    const handleSelectSegment = vi.fn()
    const handleSelectSymbol = vi.fn()

    renderWithClient(
      <SectorMacroChart
        banks={mockBanks}
        medianPb={1.6}
        medianRoe={17.3}
        onSelectSymbol={handleSelectSymbol}
        onSelectSegment={handleSelectSegment}
        selectedSegment="BIG4"
      />
    )

    // Nút legend bên dưới cho Quốc doanh có class active
    const legendBig4 = screen.getByRole('button', { name: /Nhóm Quốc Doanh/i })
    expect(legendBig4).toBeInTheDocument()
    expect(legendBig4.className).toContain('text-emerald-300')

    // Bấm vào TMCP Đầu Ngành
    const legendPrivate = screen.getByRole('button', { name: /TMCP Đầu Ngành/i })
    fireEvent.click(legendPrivate)
    expect(handleSelectSegment).toHaveBeenCalledWith('TOP_PRIVATE')
  })

  it('SectorMacroChart cho phép bấm vào vùng Q1-Q4 để kích hoạt Visual Cross-Filtering', () => {
    const handleSelectQuadrant = vi.fn()
    const handleSelectSymbol = vi.fn()

    renderWithClient(
      <SectorMacroChart
        banks={mockBanks}
        medianPb={1.6}
        medianRoe={17.3}
        onSelectSymbol={handleSelectSymbol}
        onSelectQuadrant={handleSelectQuadrant}
        selectedQuadrant="ALL"
      />
    )

    // Tìm nhãn Q1
    const q1Text = screen.getByText(/Q1: RẺ · SINH LỜI CAO/i)
    expect(q1Text).toBeInTheDocument()

    // Bấm vào vùng Q1
    fireEvent.click(q1Text)
    expect(handleSelectQuadrant).toHaveBeenCalledWith('Q1')
  })

  it('SectorMacroChart loại trừ ngân hàng thiếu pb/roe khỏi tổng đếm Q1-Q4 thay vì ép về 0', () => {
    const banksWithNulls = [
      ...mockBanks,
      {
        symbol: 'OCB',
        bank_name: 'Phương Đông',
        exchange: 'HOSE',
        segment: 'MID_SMALL',
        close: 12.1,
        open: 12.0,
        daily_change_pct: 0.2,
        pb: null,
        roe: null,
        pe: null,
        nim: 3.1,
        volume: 100000,
        total_assets: 200000000000,
        quant_score: 50,
      },
      {
        symbol: 'SGB',
        bank_name: 'Saigonbank',
        exchange: 'UPCOM',
        segment: 'MID_SMALL',
        close: 13.0,
        open: 13.0,
        daily_change_pct: 0.0,
        pb: null,
        roe: 9.2,
        pe: 12.0,
        nim: 2.8,
        volume: 50000,
        total_assets: 30000000000,
        quant_score: 42,
      },
    ] as unknown as BankLeaderboardItem[]

    renderWithClient(
      <SectorMacroChart
        banks={banksWithNulls}
        medianPb={1.6}
        medianRoe={17.3}
        onSelectSymbol={vi.fn()}
      />
    )

    // TCB (pb=1.1, roe=16.5) và BVB (pb=0.85, roe=8.5) là 2 mã hợp lệ thuộc Q3; OCB & SGB thiếu pb/roe phải bị loại (Q3 = 2, không phải 4)
    expect(screen.getByText(/Q3: ĐỊNH GIÁ THẤP · SINH LỜI THẤP \(2 MÃ\)/i)).toBeInTheDocument()
  })
})
