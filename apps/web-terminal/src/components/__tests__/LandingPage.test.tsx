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
    expect(screen.getAllByText(/VietBank/i)[0]).toBeInTheDocument()
    expect(screen.getAllByText(/Lakehouse/i)[0]).toBeInTheDocument()
    expect(screen.getAllByText(/27 Ngân Hàng Niêm Yết/i)[0]).toBeInTheDocument()

    // Check Live Metric counters
    expect(screen.getByText('27')).toBeInTheDocument()
    expect(screen.getAllByText('289,400+')[0]).toBeInTheDocument()
    expect(screen.getAllByText('65')[0]).toBeInTheDocument()
    expect(screen.getByText('< 35ms')).toBeInTheDocument()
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

    const ctaButton = screen.getByText('Vào Terminal')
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

    const finButton = screen.getByText('Khám phá BCTC & Kiểm toán')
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
})
