import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { CockpitErrorBoundary } from '../CockpitErrorBoundary'

// Component throwing error on demand
const ProblemChild = ({ shouldThrow = true }: { shouldThrow?: boolean }) => {
  if (shouldThrow) {
    throw new Error('DuckDB OLAP Connection Timeout')
  }
  return <div>Nội dung bình thường</div>
}

describe('CockpitErrorBoundary', () => {
  it('kết xuất nội dung con bình thường khi không có lỗi', () => {
    render(
      <CockpitErrorBoundary widgetName="Biểu đồ Thử nghiệm">
        <div>Dữ liệu ổn định</div>
      </CockpitErrorBoundary>
    )
    expect(screen.getByText('Dữ liệu ổn định')).toBeInTheDocument()
  })

  it('hứng ngoại lệ và hiển thị giao diện báo lỗi cục bộ kèm nút Thử lại', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})

    render(
      <CockpitErrorBoundary widgetName="Widget Định lượng">
        <ProblemChild shouldThrow={true} />
      </CockpitErrorBoundary>
    )

    expect(screen.getByText(/Widget Định lượng tạm thời gián đoạn/i)).toBeInTheDocument()
    expect(screen.getByText(/DuckDB OLAP Connection Timeout/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Thử lại kết nối/i })).toBeInTheDocument()

    consoleSpy.mockRestore()
  })

  it('gọi hàm onReset khi người dùng bấm nút Thử lại kết nối', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const handleReset = vi.fn()

    render(
      <CockpitErrorBoundary widgetName="Widget Báo cáo" onReset={handleReset}>
        <ProblemChild shouldThrow={true} />
      </CockpitErrorBoundary>
    )

    const retryButton = screen.getByRole('button', { name: /Thử lại kết nối/i })
    fireEvent.click(retryButton)

    expect(handleReset).toHaveBeenCalledTimes(1)

    consoleSpy.mockRestore()
  })
})
