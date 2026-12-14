import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect } from 'vitest'
import { AllocationBreakdownBar } from '../AllocationBreakdownBar'
import type { FinancialStatementsPivotResponse } from '../../api'

const mockBsData: FinancialStatementsPivotResponse = {
  symbol: 'TCB',
  report_type: 'BS',
  period_type: 'QUARTERLY',
  periods: ['Q3/2026', 'Q2/2026'],
  rows: [
    { item_code: 'BS_21c590d125', item_name: 'TỔNG TÀI SẢN CÓ', values: { 'Q3/2026': 1000e12, 'Q2/2026': 950e12 } },
    { item_code: 'BS_71d1924f81', item_name: 'VI. Cho vay khách hàng', values: { 'Q3/2026': 650e12, 'Q2/2026': 610e12 } },
    { item_code: 'BS_de63c964fe', item_name: 'VIII. Chứng khoán đầu tư', values: { 'Q3/2026': 100e12, 'Q2/2026': 95e12 } },
    { item_code: 'BS_a39274ca6a', item_name: 'IV. Chứng khoán kinh doanh', values: { 'Q3/2026': 50e12, 'Q2/2026': 45e12 } },
    { item_code: 'BS_0fde3876a5', item_name: 'II. Tiền gửi tại Ngân hàng Nhà nước', values: { 'Q3/2026': 40e12, 'Q2/2026': 35e12 } },
    { item_code: 'BS_46c2b80e12', item_name: 'III. Tiền gửi và cho vay các tổ chức tín dụng khác', values: { 'Q3/2026': 110e12, 'Q2/2026': 115e12 } },
    { item_code: 'BS_6ce46a8738', item_name: 'TỔNG NỢ PHẢI TRẢ VÀ VỐN CHỦ SỞ HỮU', values: { 'Q3/2026': 1000e12, 'Q2/2026': 950e12 } },
    { item_code: 'BS_44e3331dd6', item_name: 'III. Tiền gửi của khách hàng', values: { 'Q3/2026': 700e12, 'Q2/2026': 670e12 } },
    { item_code: 'BS_80d4cc3e55', item_name: 'VI. Phát hành giấy tờ có giá', values: { 'Q3/2026': 80e12, 'Q2/2026': 75e12 } },
    { item_code: 'BS_6d3e633b54', item_name: 'II. Tiền gửi và vay các tổ chức tín dụng khác', values: { 'Q3/2026': 70e12, 'Q2/2026': 65e12 } },
    { item_code: 'BS_1dd052ade7', item_name: 'VIII. Vốn chủ sở hữu', values: { 'Q3/2026': 100e12, 'Q2/2026': 95e12 } },
  ],
}

describe('AllocationBreakdownBar Component (SPEC_16 Section 4.4)', () => {
  it('renders Asset Allocation mode from canonical SBV rows with tabular percentages and crisp swatches', () => {
    const { container } = render(
      <AllocationBreakdownBar bsData={mockBsData} casaPct={40} isLoading={false} />
    )

    expect(screen.getByText(/Cơ cấu Tài sản & Nguồn vốn/i)).toBeInTheDocument()
    expect(screen.getByText(/Q3\/2026/)).toBeInTheDocument()
    expect(screen.getByText(/Cho vay khách hàng/i)).toBeInTheDocument()
    expect(screen.getByText('65.0%')).toBeInTheDocument()
    expect(screen.getByText(/Chứng khoán đầu tư & KD/i)).toBeInTheDocument()
    expect(screen.getByText(/NHNN & Cho vay TCTD khác/i)).toBeInTheDocument()
    expect(screen.getAllByText('15.0%').length).toBeGreaterThanOrEqual(2)
    expect(screen.getByText(/Tài sản Có khác/i)).toBeInTheDocument()
    expect(screen.getByText('5.0%')).toBeInTheDocument()

    expect(container.querySelectorAll('.rounded-full').length).toBe(0)
    expect(container.querySelectorAll('.rounded-\\[1px\\]').length).toBeGreaterThanOrEqual(4)
  })

  it('splits CASA vs Term deposits in FUNDING mode only when positive real casaPct is supplied', () => {
    const { rerender } = render(
      <AllocationBreakdownBar bsData={mockBsData} casaPct={40} isLoading={false} />
    )

    fireEvent.click(screen.getByRole('button', { name: /Cơ cấu Nguồn vốn/i }))
    expect(screen.getByText(/Tiền gửi không kỳ hạn \(CASA\)/i)).toBeInTheDocument()
    expect(screen.getByText('28.0%')).toBeInTheDocument()
    expect(screen.getByText(/Tiền gửi có kỳ hạn/i)).toBeInTheDocument()
    expect(screen.getByText('42.0%')).toBeInTheDocument()
    expect(screen.getByText(/Vốn chủ sở hữu/i)).toBeInTheDocument()
    expect(screen.getByText('10.0%')).toBeInTheDocument()

    // Zero-Fake-Data rule: missing casaPct must NOT synthesize CASA segment
    rerender(<AllocationBreakdownBar bsData={mockBsData} casaPct={null} isLoading={false} />)
    expect(screen.queryByText(/Tiền gửi không kỳ hạn \(CASA\)/i)).not.toBeInTheDocument()
    expect(screen.getByText(/^Tiền gửi khách hàng:/i)).toBeInTheDocument()
    expect(screen.getByText('70.0%')).toBeInTheDocument()
  })

  it('renders Zero-CLS loading skeleton and clean empty fallback when BS data is unavailable', () => {
    const { container, rerender } = render(
      <AllocationBreakdownBar bsData={undefined} casaPct={null} isLoading={true} />
    )
    expect(container.firstChild).toHaveClass('animate-pulse')

    rerender(<AllocationBreakdownBar bsData={undefined} casaPct={null} isLoading={false} />)
    expect(screen.getByText(/Chưa có dữ liệu bảng cân đối kế toán để phân rã tỷ trọng/i)).toBeInTheDocument()
  })
})
