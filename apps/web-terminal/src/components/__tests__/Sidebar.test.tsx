import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { Sidebar } from '../Sidebar'

describe('Sidebar Component - Hierarchical 2-Pillar Navigation', () => {
  it('renders Dashboard BI group and News item when expanded', () => {
    const handleTabChange = vi.fn()
    render(
      <Sidebar
        activeTab="overview"
        onTabChange={handleTabChange}
        selectedSymbol="TCB"
        initialExpanded={true}
      />
    )

    // Check presence of Dashboard BI group title
    expect(screen.getByText('DASHBOARD BI')).toBeInTheDocument()

    // Check presence of 5 sub-items
    expect(screen.getByText('Tổng quan ngành')).toBeInTheDocument()
    expect(screen.getByText('Phân tích mã')).toBeInTheDocument()
    expect(screen.getByText('So sánh ngân hàng')).toBeInTheDocument()
    expect(screen.getByText('BCTC & Kiểm toán')).toBeInTheDocument()
    expect(screen.getByText('Kiểm chứng TA')).toBeInTheDocument()

    // Check presence of top-level News sibling
    expect(screen.getByText('Tin tức & Tra cứu')).toBeInTheDocument()
  })

  it('triggers onTabChange when sub-item or news is clicked in expanded mode', () => {
    const handleTabChange = vi.fn()
    render(
      <Sidebar
        activeTab="overview"
        onTabChange={handleTabChange}
        selectedSymbol="TCB"
        initialExpanded={true}
      />
    )

    // Click 'So sánh ngân hàng'
    const compareBtn = screen.getByText('So sánh ngân hàng')
    fireEvent.click(compareBtn)
    expect(handleTabChange).toHaveBeenCalledWith('comparison')

    // Click 'Kiểm chứng TA'
    const taLabBtn = screen.getByText('Kiểm chứng TA')
    fireEvent.click(taLabBtn)
    expect(handleTabChange).toHaveBeenCalledWith('ta-lab')

    // Click 'Tin tức & Tra cứu'
    const newsBtn = screen.getByText('Tin tức & Tra cứu')
    fireEvent.click(newsBtn)
    expect(handleTabChange).toHaveBeenCalledWith('news')
  })

  it('toggles Dashboard group accordion on group header click', () => {
    const handleTabChange = vi.fn()
    render(
      <Sidebar
        activeTab="overview"
        onTabChange={handleTabChange}
        selectedSymbol="TCB"
        initialExpanded={true}
      />
    )

    const groupHeader = screen.getByLabelText('Nhóm phân tích Dashboard BI')
    expect(screen.getByText('Tổng quan ngành')).toBeInTheDocument()

    // Click to collapse
    fireEvent.click(groupHeader)
    expect(screen.queryByText('Tổng quan ngành')).not.toBeInTheDocument()

    // Click to re-expand
    fireEvent.click(groupHeader)
    expect(screen.getByText('Tổng quan ngành')).toBeInTheDocument()
  })

  it('renders compact rail mode with Dashboard BI and News buttons when collapsed', () => {
    const handleTabChange = vi.fn()
    render(
      <Sidebar
        activeTab="overview"
        onTabChange={handleTabChange}
        selectedSymbol="TCB"
        initialExpanded={false}
      />
    )

    expect(screen.getByLabelText('Dashboard BI (5 phân hệ)')).toBeInTheDocument()
    expect(screen.getByLabelText('Tin tức & Tra cứu')).toBeInTheDocument()
  })
})
