import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { LandingPage } from '../LandingPage'
import { resolveRouteFromLocation } from '../../App'

describe('LandingPage Component', () => {
  it('renders landing page hero titles and live metric counters', () => {
    const handleLaunchTerminal = vi.fn()
    const handleExploreFinancials = vi.fn()
    const handleExploreNews = vi.fn()

    render(
      <LandingPage
        onLaunchTerminal={handleLaunchTerminal}
        onExploreFinancials={handleExploreFinancials}
        onExploreNews={handleExploreNews}
      />
    )

    // Check Brand and Hero Heading
    expect(screen.getAllByText(/VN Bank/i)[0]).toBeInTheDocument()
    expect(screen.getAllByText(/Lakehouse/i)[0]).toBeInTheDocument()
    expect(screen.getAllByText(/27 ngân hàng Việt Nam/i)[0]).toBeInTheDocument()

    // Check summary strip
    expect(screen.getByText('27')).toBeInTheDocument()
    expect(screen.getByText('4 khung')).toBeInTheDocument()
    expect(screen.getAllByText('65')[0]).toBeInTheDocument()
    expect(screen.getAllByText('DuckDB')[0]).toBeInTheDocument()
  })

  it('triggers onLaunchTerminal when clicking CTA buttons', () => {
    const handleLaunchTerminal = vi.fn()
    const handleExploreFinancials = vi.fn()
    const handleExploreNews = vi.fn()

    render(
      <LandingPage
        onLaunchTerminal={handleLaunchTerminal}
        onExploreFinancials={handleExploreFinancials}
        onExploreNews={handleExploreNews}
      />
    )

    const ctaButton = screen.getByText('Mở hệ thống')
    fireEvent.click(ctaButton)
    expect(handleLaunchTerminal).toHaveBeenCalledTimes(1)
  })

  it('triggers onExploreFinancials when clicking financial filings CTA', () => {
    const handleLaunchTerminal = vi.fn()
    const handleExploreFinancials = vi.fn()
    const handleExploreNews = vi.fn()

    render(
      <LandingPage
        onLaunchTerminal={handleLaunchTerminal}
        onExploreFinancials={handleExploreFinancials}
        onExploreNews={handleExploreNews}
      />
    )

    const finButton = screen.getByText('Xem dữ liệu báo cáo')
    fireEvent.click(finButton)
    expect(handleExploreFinancials).toHaveBeenCalledTimes(1)
  })

  it('resolves root path "/" and "/landing" to LandingPage while "/dashboard/overview" opens terminal', () => {
    expect(resolveRouteFromLocation('/', '')).toEqual({
      isLanding: true,
      activeTab: 'overview',
      selectedSymbol: undefined,
    })
    expect(resolveRouteFromLocation('/landing', '')).toEqual({
      isLanding: true,
      activeTab: 'overview',
      selectedSymbol: undefined,
    })
    expect(resolveRouteFromLocation('/dashboard/overview', '')).toEqual({
      isLanding: false,
      activeTab: 'overview',
      selectedSymbol: undefined,
    })
  })

  it('uses Data Lakehouse terminology instead of "Kho dữ liệu" and renders author, contact, disclaimer, and feedback form link', () => {
    const handleOpenAboutFeedback = vi.fn()
    render(
      <LandingPage
        onLaunchTerminal={vi.fn()}
        onExploreFinancials={vi.fn()}
        onExploreNews={vi.fn()}
        onOpenAboutFeedback={handleOpenAboutFeedback}
      />
    )

    expect(screen.queryAllByText(/kho dữ liệu/i)).toHaveLength(0)
    expect(screen.getByText(/Data Lakehouse ngành ngân hàng Việt Nam/i)).toBeInTheDocument()
    expect(screen.getByText(/Trần Dương/i)).toBeInTheDocument()
    expect(screen.getByText(/không phải khuyến nghị đầu tư/i)).toBeInTheDocument()

    const emailLink = screen.getByRole('link', { name: /duongoce2005@gmail\.com/i })
    expect(emailLink).toHaveAttribute('href', 'mailto:duongoce2005@gmail.com')

    const formLink = screen.getByRole('link', { name: /Góp ý qua Google Form/i })
    expect(formLink).toHaveAttribute('href', expect.stringContaining('docs.google.com/forms/'))
    expect(formLink).toHaveAttribute('target', '_blank')
    expect(formLink).toHaveAttribute('rel', expect.stringContaining('noopener'))

    const modalBtn = screen.getByRole('button', { name: /Xem thông tin & liên hệ/i })
    fireEvent.click(modalBtn)
    expect(handleOpenAboutFeedback).toHaveBeenCalledTimes(1)
  })
})
