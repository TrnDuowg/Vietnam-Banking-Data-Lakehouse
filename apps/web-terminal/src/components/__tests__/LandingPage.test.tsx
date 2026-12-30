import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { LandingPage } from '../LandingPage'
import landingRaw from '../LandingPage.tsx?raw'
import previewRaw from '../LandingProductPreview.tsx?raw'
import { resolveRouteFromLocation } from '../../App'
import { ThemeProvider } from '../../context/ThemeContext'

function renderLanding(props: React.ComponentProps<typeof LandingPage>) {
  return render(
    <ThemeProvider>
      <LandingPage {...props} />
    </ThemeProvider>
  )
}

describe('LandingPage Component', () => {
  it('renders landing page hero titles and live metric counters', () => {
    const handleLaunchTerminal = vi.fn()
    const handleExploreFinancials = vi.fn()
    const handleExploreNews = vi.fn()

    renderLanding({
      onLaunchTerminal: handleLaunchTerminal,
      onExploreFinancials: handleExploreFinancials,
      onExploreNews: handleExploreNews,
    })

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

    renderLanding({
      onLaunchTerminal: handleLaunchTerminal,
      onExploreFinancials: handleExploreFinancials,
      onExploreNews: handleExploreNews,
    })

    const ctaButton = screen.getByText('Mở hệ thống')
    fireEvent.click(ctaButton)
    expect(handleLaunchTerminal).toHaveBeenCalledTimes(1)
  })

  it('triggers onExploreFinancials when clicking financial filings CTA', () => {
    const handleLaunchTerminal = vi.fn()
    const handleExploreFinancials = vi.fn()
    const handleExploreNews = vi.fn()

    renderLanding({
      onLaunchTerminal: handleLaunchTerminal,
      onExploreFinancials: handleExploreFinancials,
      onExploreNews: handleExploreNews,
    })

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
    renderLanding({
      onLaunchTerminal: vi.fn(),
      onExploreFinancials: vi.fn(),
      onExploreNews: vi.fn(),
      onOpenAboutFeedback: handleOpenAboutFeedback,
    })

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

  it('renders DayNightSwitch theme toggle inside LandingPage Navbar (SPEC_28)', () => {
    renderLanding({
      onLaunchTerminal: vi.fn(),
      onExploreFinancials: vi.fn(),
      onExploreNews: vi.fn(),
    })

    const switchBtn = screen.getByRole('switch', { name: /chế độ|giao diện/i })
    expect(switchBtn).toBeInTheDocument()
  })

  it('switches all 3 accessible Hero preview tabs via click and ArrowRight/ArrowLeft with illustration label (SPEC_28)', () => {
    renderLanding({
      onLaunchTerminal: vi.fn(),
      onExploreFinancials: vi.fn(),
      onExploreNews: vi.fn(),
    })

    expect(screen.getByText(/Minh họa giao diện/i)).toBeInTheDocument()

    const overviewTab = screen.getByRole('tab', { name: /Tổng quan 27 mã/i })
    const symbolTab = screen.getByRole('tab', { name: /Phân tích TCB/i })
    const taLabTab = screen.getByRole('tab', { name: /Kiểm định 65 mô hình/i })

    expect(overviewTab).toHaveAttribute('aria-selected', 'true')
    fireEvent.click(symbolTab)
    expect(symbolTab).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText(/Techcombank · HOSE/i)).toBeInTheDocument()

    fireEvent.keyDown(symbolTab, { key: 'ArrowRight' })
    expect(taLabTab).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText(/Data Snooping Guard/i)).toBeInTheDocument()

    fireEvent.keyDown(taLabTab, { key: 'ArrowLeft' })
    expect(symbolTab).toHaveAttribute('aria-selected', 'true')
  })

  it('wires all 6 module cards as semantic button elements to exact deep-link callbacks (SPEC_28)', () => {
    const onLaunchTerminal = vi.fn()
    const onExploreTaLab = vi.fn()
    const onExploreSymbol = vi.fn()
    const onExploreComparison = vi.fn()
    const onExploreFinancials = vi.fn()
    const onExploreNews = vi.fn()

    renderLanding({
      onLaunchTerminal,
      onExploreTaLab,
      onExploreSymbol,
      onExploreComparison,
      onExploreFinancials,
      onExploreNews,
    })

    fireEvent.click(screen.getByRole('button', { name: /Mở Tổng quan ngành/i }))
    expect(onLaunchTerminal).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /Vào trang Kiểm định/i }))
    expect(onExploreTaLab).toHaveBeenCalledWith('VCB')

    fireEvent.click(screen.getByRole('button', { name: /Mở Phân tích mã/i }))
    expect(onExploreSymbol).toHaveBeenCalledWith('TCB')

    fireEvent.click(screen.getByRole('button', { name: /Mở So sánh ngân hàng/i }))
    expect(onExploreComparison).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /Tra cứu báo cáo/i }))
    expect(onExploreFinancials).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /Xem dòng tin/i }))
    expect(onExploreNews).toHaveBeenCalledTimes(1)
  })

  it('enforces unified 12px/8px/6px optical radius tokens with zero legacy sharp classes in LandingPage (SPEC_28)', () => {
    expect(landingRaw).not.toMatch(/\brounded-(?:\[(?:1|2|3|4|5|7|9)px\]|xs|sm|md)\b/)
    expect(previewRaw).not.toMatch(/\brounded-(?:\[(?:1|2|3|4|5|7|9)px\]|xs|sm|md)\b/)
  })
})
