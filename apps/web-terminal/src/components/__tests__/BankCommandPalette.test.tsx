import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, it, expect, vi } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BankCommandPalette } from '../BankCommandPalette'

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

describe('BankCommandPalette (Lucian UX/UI Prompt #046)', () => {
  it('kết xuất ô tìm kiếm ban đầu ở trạng thái viên thuốc thu gọn (pill closed)', () => {
    renderWithClient(<BankCommandPalette />)

    const input = screen.getByRole('combobox', { name: /Tìm kiếm ngân hàng hoặc thao tác nhanh/i })
    expect(input).toBeInTheDocument()
    expect(input).toHaveAttribute('aria-expanded', 'false')

    // Hiển thị phím tắt esc hoặc Ctrl K / ⌘K
    const kbd = screen.getByText(/Ctrl K|⌘K/i)
    expect(kbd).toBeInTheDocument()
  })

  it('mở rộng danh sách khi bấm vào ô nhập hoặc nhấn Ctrl+K', async () => {
    renderWithClient(<BankCommandPalette />)

    const input = screen.getByRole('combobox')
    fireEvent.click(input)

    expect(input).toHaveAttribute('aria-expanded', 'true')

    // Kiểm tra các nhóm lệnh xuất hiện
    expect(screen.getByText(/Lệnh điều hướng nhanh/i)).toBeInTheDocument()
    expect(screen.getByText(/Chuyển sang Tổng quan thị trường/i)).toBeInTheDocument()
  })

  it('lọc danh sách và highlight khi gõ tìm kiếm mã ngân hàng', async () => {
    const handleNavigateToSymbol = vi.fn()
    renderWithClient(<BankCommandPalette onNavigateToSymbol={handleNavigateToSymbol} />)

    const input = screen.getByRole('combobox')
    fireEvent.click(input)

    // Gõ tìm kiếm "TCB"
    fireEvent.change(input, { target: { value: 'TCB' } })

    // Phải tìm thấy mục TCB / Techcombank
    await waitFor(() => {
      const match = screen.getByText(/Techcombank/i)
      expect(match).toBeInTheDocument()
    })
  })

  it('cho phép dùng phím Enter để thực thi lệnh đã chọn', async () => {
    const handleNavigateToTab = vi.fn()
    renderWithClient(<BankCommandPalette onNavigateToTab={handleNavigateToTab} />)

    const input = screen.getByRole('combobox')
    fireEvent.click(input)

    // Gõ tìm 'Tổng quan'
    fireEvent.change(input, { target: { value: 'Tổng quan' } })

    // Nhấn Enter
    fireEvent.keyDown(input, { key: 'Enter' })

    // Chờ callback được gọi sau khi hoàn tất hiệu ứng phản hồi
    await waitFor(() => {
      expect(handleNavigateToTab).toHaveBeenCalledWith('overview')
    }, { timeout: 1000 })
  })

  it('gấp gọn lại (fold) khi nhấn phím Escape', () => {
    renderWithClient(<BankCommandPalette />)

    const input = screen.getByRole('combobox')
    fireEvent.click(input)
    expect(input).toHaveAttribute('aria-expanded', 'true')

    // Nhấn Escape
    fireEvent.keyDown(input, { key: 'Escape' })
    expect(input).toHaveAttribute('aria-expanded', 'false')
  })

  it('hiển thị placeholder động ngắn gọn (<= 20 ký tự, không lặp Ctrl+K) tương ứng với currentTab', () => {
    // 1. Ngữ cảnh financials
    const { unmount } = renderWithClient(<BankCommandPalette currentTab="financials" />)
    const finInput = screen.getByPlaceholderText(/Đổi mã BCTC/i) as HTMLInputElement
    expect(finInput).toBeInTheDocument()
    expect(finInput.placeholder).not.toMatch(/Ctrl\+K/i)
    expect(finInput.placeholder.length).toBeLessThanOrEqual(20)
    unmount()

    // 2. Ngữ cảnh news
    const { unmount: unmountNews } = renderWithClient(<BankCommandPalette currentTab="news" />)
    const newsInput = screen.getByPlaceholderText(/Lọc tin ngân hàng/i) as HTMLInputElement
    expect(newsInput).toBeInTheDocument()
    expect(newsInput.placeholder).not.toMatch(/Ctrl\+K/i)
    expect(newsInput.placeholder.length).toBeLessThanOrEqual(20)
    unmountNews()

    // 3. Ngữ cảnh technical
    renderWithClient(<BankCommandPalette currentTab="technical" />)
    const techInput = screen.getByPlaceholderText(/Đổi mã đồ thị/i) as HTMLInputElement
    expect(techInput).toBeInTheDocument()
    expect(techInput.placeholder).not.toMatch(/Ctrl\+K/i)
    expect(techInput.placeholder.length).toBeLessThanOrEqual(20)
  })

  it('thông báo doneText phản ánh đúng ngữ cảnh trang khi chọn ngân hàng', async () => {
    const handleNavigate = vi.fn()
    renderWithClient(<BankCommandPalette currentTab="financials" onNavigateToSymbol={handleNavigate} />)

    const input = screen.getByRole('combobox')
    fireEvent.click(input)

    // Gõ tìm kiếm "BID"
    fireEvent.change(input, { target: { value: 'BID' } })

    // Nhấn Enter
    fireEvent.keyDown(input, { key: 'Enter' })

    // Thông báo doneText phải là "Đã mở BCTC & Kiểm toán BID"
    await waitFor(() => {
      expect(screen.getByText(/Đã mở BCTC & Kiểm toán BID/i)).toBeInTheDocument()
    })
  })
})
