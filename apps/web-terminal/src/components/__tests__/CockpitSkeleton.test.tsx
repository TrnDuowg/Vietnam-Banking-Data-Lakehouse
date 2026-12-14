import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { KpiCardSkeleton, ChartSkeleton, NoDataCure } from '../CockpitSkeleton'

describe('CockpitSkeleton & NoDataCure', () => {
  it('kết xuất KpiCardSkeleton với chiều cao cố định 116px để bảo đảm Zero CLS', () => {
    const { container } = render(<KpiCardSkeleton />)
    const skeletonDiv = container.firstChild as HTMLElement
    expect(skeletonDiv.className).toContain('h-[116px]')
    expect(skeletonDiv.className).toContain('animate-pulse')
  })

  it('kết xuất ChartSkeleton với nhãn tùy biến', () => {
    render(<ChartSkeleton label="Đang nạp 120 nến từ DuckDB..." />)
    expect(screen.getByText('Đang nạp 120 nến từ DuckDB...')).toBeInTheDocument()
  })

  it('kết xuất NoDataCure với checklist và gọi hàm callback khi bấm nút CTA', () => {
    const handleCta = vi.fn()
    render(
      <NoDataCure
        title="Không có bản ghi"
        description="Vui lòng điều chỉnh tiêu chí lọc"
        checklist={['Thử chọn sàn HOSE', 'Xóa từ khóa tìm kiếm']}
        primaryCtaLabel="Đặt lại bộ lọc"
        onPrimaryCta={handleCta}
      />
    )

    expect(screen.getByText('Không có bản ghi')).toBeInTheDocument()
    expect(screen.getByText('Vui lòng điều chỉnh tiêu chí lọc')).toBeInTheDocument()
    expect(screen.getByText('Thử chọn sàn HOSE')).toBeInTheDocument()
    expect(screen.getByText('Xóa từ khóa tìm kiếm')).toBeInTheDocument()

    const button = screen.getByRole('button', { name: /Đặt lại bộ lọc/i })
    expect(button).toBeInTheDocument()

    fireEvent.click(button)
    expect(handleCta).toHaveBeenCalledTimes(1)
  })
})
