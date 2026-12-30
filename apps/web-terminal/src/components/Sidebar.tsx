/* Lucian UX/UI Prompt #040 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#040 */

import React, { useState, useCallback, useRef, useLayoutEffect, useEffect } from 'react'
import {
  LayoutDashboard,
  LineChart,
  Newspaper,
  Landmark,
  GitCompare,
  Cpu,
  FlaskConical,
  Network,
  ChevronRight,
  ChevronDown
} from 'lucide-react'
import { isBankSymbol } from '../api'
import { BrandLogo } from './BrandLogo'
import { ENABLE_GRAPH_EXPLORER } from '../config/features'
import './Sidebar.css'

export type TabId = 'overview' | 'technical' | 'comparison' | 'financials' | 'ta-lab' | 'graph' | 'news'

export interface NavItemConfig {
  id: TabId
  label: string
  shortcut: string
  desc: string
  icon: React.ComponentType<{ className?: string }>
  badge?: string
}

interface SidebarProps {
  activeTab: TabId
  onTabChange: (tab: TabId) => void
  selectedSymbol: string
  onOpenLanding?: () => void
  initialExpanded?: boolean
}

interface TooltipState {
  label: string
  shortcut?: string
  desc: string
  top: number
  badge?: string
}

const SIDEBAR_STORAGE_KEY = 'vietbank_sidebar_expanded'
const DASHBOARD_OPEN_STORAGE_KEY = 'vietbank_sidebar_dashboard_open'

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  onTabChange,
  selectedSymbol,
  onOpenLanding,
  initialExpanded
}) => {
  // 1. Expand / Collapse State persisted in localStorage
  const [isExpanded, setIsExpanded] = useState<boolean>(() => {
    if (initialExpanded !== undefined) return initialExpanded
    try {
      return localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true'
    } catch {
      return false
    }
  })

  // 2. Dashboard BI accordion group state
  const [isDashboardOpen, setIsDashboardOpen] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem(DASHBOARD_OPEN_STORAGE_KEY)
      return saved !== null ? saved === 'true' : true
    } catch {
      return true
    }
  })

  const [activeTooltip, setActiveTooltip] = useState<TooltipState | null>(null)
  const [isRailFlyoutOpen, setIsRailFlyoutOpen] = useState<boolean>(false)
  const flyoutCloseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  // Sub-items belonging to the DASHBOARD BI group
  const dashboardSubItems: NavItemConfig[] = [
    {
      id: 'overview',
      label: 'Tổng quan ngành',
      shortcut: 'Alt+1',
      desc: 'Bản đồ định giá 27 cổ phiếu và 4 phân vị P/B, ROE',
      icon: LayoutDashboard,
    },
    {
      id: 'technical',
      label: 'Phân tích mã',
      shortcut: 'Alt+2',
      desc: 'Đồ thị nến OHLCV, dòng tiền & chỉ báo RSI/MACD',
      icon: LineChart,
      badge: isBankSymbol(selectedSymbol) ? selectedSymbol : undefined,
    },
    {
      id: 'comparison',
      label: 'So sánh ngân hàng',
      shortcut: 'Alt+3',
      desc: 'Tương quan biến động giá, mức giảm từ đỉnh & chỉ số CAMELS',
      icon: GitCompare,
    },
    {
      id: 'financials',
      label: 'BCTC & Kiểm toán',
      shortcut: 'Alt+4',
      desc: 'Báo cáo tài chính, cơ cấu thu nhập và đối chiếu kiểm toán độc lập',
      icon: Landmark,
    },
    {
      id: 'ta-lab',
      label: 'Kiểm định TA',
      shortcut: 'Alt+6',
      desc: 'Chạy thử 65 mô hình kỹ thuật trên dữ liệu lịch sử, lọc tín hiệu ăn may',
      icon: FlaskConical,
      badge: '65',
    },
    ...(ENABLE_GRAPH_EXPLORER
      ? [
          {
            id: 'graph' as TabId,
            label: 'Đồ thị sở hữu',
            shortcut: 'Alt+7',
            desc: 'Mạng lưới lãnh đạo, cổ đông lớn và doanh nghiệp liên quan',
            icon: Network,
          },
        ]
      : []),
  ]

  // Top-level Sibling: News & Intelligence
  const newsItem: NavItemConfig = {
    id: 'news',
    label: 'Tin tức & Tra cứu',
    shortcut: 'Alt+5',
    desc: 'Tin tức tài chính, tâm lý thị trường và chính sách tiền tệ',
    icon: Newspaper,
  }

  // Combined item list for keyboard navigation
  const allNavItems = [...dashboardSubItems, newsItem]

  // DOM element refs for calculating sliding highlight pill
  const itemRefs = useRef<Record<string, HTMLLIElement | null>>({})
  const buttonRefs = useRef<Record<string, HTMLButtonElement | null>>({})

  // Deterministic Highlight Pill Offset
  const [highlightY, setHighlightY] = useState<number>(0)

  useLayoutEffect(() => {
    // In collapsed rail mode: highlight rail button (Dashboard BI or News)
    if (!isExpanded) {
      const railKey = activeTab === 'news' ? 'news' : 'dashboard-group'
      const el = itemRefs.current[railKey]
      if (el && typeof el.offsetTop === 'number') {
        setHighlightY(el.offsetTop)
      }
      return
    }

    // In expanded mode: only top-level items (News) use the top-level sliding pill
    // Nested sub-items in Dashboard BI have their own dedicated .is-active indicator
    if (activeTab === 'news') {
      const el = itemRefs.current['news']
      if (el && typeof el.offsetTop === 'number') {
        setHighlightY(el.offsetTop)
      }
    }
  }, [activeTab, isExpanded, isDashboardOpen])

  // Dispatch window resize event after expand/collapse animation finishes
  const toggleExpand = useCallback(() => {
    setIsExpanded((prev) => {
      const next = !prev
      try {
        localStorage.setItem(SIDEBAR_STORAGE_KEY, String(next))
      } catch {
        // ignore
      }
      return next
    })
  }, [])

  const toggleDashboardGroup = useCallback(() => {
    setIsDashboardOpen((prev) => {
      const next = !prev
      try {
        localStorage.setItem(DASHBOARD_OPEN_STORAGE_KEY, String(next))
      } catch {
        // ignore
      }
      return next
    })
  }, [])

  useEffect(() => {
    const timer = setTimeout(() => {
      window.dispatchEvent(new Event('resize'))
    }, 430)
    return () => clearTimeout(timer)
  }, [isExpanded])

  // Global '[' shortcut to toggle sidebar rail (Kestro UX)
  useEffect(() => {
    if (typeof window === 'undefined') return
    const handleBracketShortcut = (e: KeyboardEvent) => {
      if (e.key !== '[' || e.ctrlKey || e.metaKey || e.altKey) return
      const target = e.target as HTMLElement | null
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return
      }
      e.preventDefault()
      toggleExpand()
    }
    window.addEventListener('keydown', handleBracketShortcut)
    return () => window.removeEventListener('keydown', handleBracketShortcut)
  }, [toggleExpand])

  useEffect(() => {
    if (!isExpanded || typeof window === 'undefined') return
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && window.innerWidth < 768) {
        toggleExpand()
      }
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [isExpanded, toggleExpand])

  // Clear flyout timer on unmount
  useEffect(() => {
    return () => {
      if (flyoutCloseTimerRef.current) clearTimeout(flyoutCloseTimerRef.current)
    }
  }, [])

  // Keyboard navigation
  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLButtonElement>, currentId: TabId) => {
      let targetIndex = -1
      const currentIndex = allNavItems.findIndex((it) => it.id === currentId)
      if (e.key === 'ArrowDown') {
        e.preventDefault()
        targetIndex = (currentIndex + 1) % allNavItems.length
      } else if (e.key === 'ArrowUp') {
        e.preventDefault()
        targetIndex = (currentIndex - 1 + allNavItems.length) % allNavItems.length
      } else if (e.key === 'Home') {
        e.preventDefault()
        targetIndex = 0
      } else if (e.key === 'End') {
        e.preventDefault()
        targetIndex = allNavItems.length - 1
      } else if (e.key === 'Escape') {
        e.preventDefault()
        if (isRailFlyoutOpen) {
          setIsRailFlyoutOpen(false)
        } else if (isExpanded) {
          toggleExpand()
        }
      }

      if (targetIndex >= 0) {
        const targetId = allNavItems[targetIndex].id
        buttonRefs.current[targetId]?.focus()
      }
    },
    [allNavItems, isExpanded, isRailFlyoutOpen, toggleExpand]
  )

  // Floating Tooltip handlers
  const handleMouseEnter = useCallback(
    (e: React.MouseEvent<HTMLElement>, item: { label: string; shortcut?: string; desc: string; badge?: string }) => {
      if (isExpanded) {
        setActiveTooltip(null)
        return
      }
      const rect = e.currentTarget.getBoundingClientRect()
      setActiveTooltip({
        label: item.label,
        shortcut: item.shortcut,
        desc: item.desc,
        badge: item.badge,
        top: rect.top + rect.height / 2,
      })
    },
    [isExpanded]
  )

  const handleMouseLeave = useCallback(() => {
    setActiveTooltip(null)
  }, [])

  // Rail Flyout Mouse Event Handlers
  const handleRailDashboardEnter = useCallback(() => {
    if (isExpanded) return
    if (flyoutCloseTimerRef.current) {
      clearTimeout(flyoutCloseTimerRef.current)
      flyoutCloseTimerRef.current = null
    }
    setActiveTooltip(null)
    setIsRailFlyoutOpen(true)
  }, [isExpanded])

  const handleRailDashboardLeave = useCallback(() => {
    if (isExpanded) return
    flyoutCloseTimerRef.current = setTimeout(() => {
      setIsRailFlyoutOpen(false)
    }, 200)
  }, [isExpanded])

  const handleFlyoutMouseEnter = useCallback(() => {
    if (flyoutCloseTimerRef.current) {
      clearTimeout(flyoutCloseTimerRef.current)
      flyoutCloseTimerRef.current = null
    }
  }, [])

  const handleFlyoutMouseLeave = useCallback(() => {
    setIsRailFlyoutOpen(false)
  }, [])

  const isBiActive = activeTab !== 'news'

  return (
    <>
      {isExpanded && (
        <div
          className="u040-mobile-backdrop"
          onClick={toggleExpand}
          aria-hidden="true"
        />
      )}
      {/* 1. EXPANDING SIDE RAIL */}
      <aside
        className={`u040-rail ${isExpanded ? 'is-wide' : ''}`}
        aria-label="Menu điều hướng chính"
      >
        {/* Top: Brand Emblem + Title + Toggle Button */}
        <div>
          <div className="u040-top">
            <button
              onClick={onOpenLanding}
              onMouseEnter={(e) =>
                handleMouseEnter(e, {
                  label: 'VN Bank Lakehouse',
                  shortcut: 'Trang chủ',
                  desc: 'Cổng thông tin & Kiến trúc Medallion',
                })
              }
              onMouseLeave={handleMouseLeave}
              className="u040-logo-btn group"
              title="VN Bank Lakehouse"
              aria-label="VN Bank Lakehouse"
            >
              <BrandLogo className="w-5 h-5 text-[var(--text-primary)] transition-transform duration-200 group-hover:scale-105" />
            </button>

            <div className="u040-brand-info">
              <span className="u040-brand-title">VN Bank Lakehouse</span>
              <span className="u040-brand-sub">Medallion OLAP</span>
            </div>

            <button
              className="u040-tog"
              type="button"
              onClick={toggleExpand}
              aria-expanded={isExpanded}
              aria-label={isExpanded ? 'Thu gọn menu' : 'Mở rộng menu'}
              title={isExpanded ? 'Thu gọn menu' : 'Mở rộng menu'}
            >
              <ChevronRight aria-hidden="true" />
            </button>
          </div>

          {/* Navigation Item List */}
          <nav className="w-full pt-1" aria-label="Thanh điều hướng chính">
            <ul className="u040-nav">
              {/* Sliding Highlight Pill (Chỉ kích hoạt ở Rail mode hoặc mục Tin tức cấp 1) */}
              {(!isExpanded || activeTab === 'news') && (
                <li
                  className="u040-hl"
                  aria-hidden="true"
                  style={{ '--y': `${highlightY}px` } as React.CSSProperties}
                />
              )}

              {/* A. EXPANDED VIEW: HIERARCHICAL ACCORDION */}
              {isExpanded ? (
                <>
                  {/* Category 1: Dashboard BI Group */}
                  <li
                    className="w-full"
                    ref={(el) => {
                      itemRefs.current['dashboard-group'] = el
                    }}
                  >
                    <button
                      type="button"
                      onClick={toggleDashboardGroup}
                      className="u040-group-btn"
                      aria-expanded={isDashboardOpen}
                      aria-label="Nhóm phân tích Dashboard BI"
                    >
                      <div className="flex items-center gap-2.5">
                        <LayoutDashboard className={`w-4 h-4 ${isBiActive ? 'text-[var(--accent-tangerine)]' : 'text-[var(--text-muted)]'}`} aria-hidden="true" />
                        <span className="u040-group-title">DASHBOARD BI</span>
                      </div>
                      <div className="flex items-center gap-1.5 text-[var(--text-muted)]">
                        <span className="text-[10px] font-mono font-semibold px-1.5 py-0.2 rounded-[6px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-secondary)]">
                          {dashboardSubItems.length}
                        </span>
                        {isDashboardOpen ? (
                          <ChevronDown className="w-3.5 h-3.5 transition-transform" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="w-3.5 h-3.5 transition-transform" aria-hidden="true" />
                        )}
                      </div>
                    </button>

                    {/* Sub-items Container */}
                    {isDashboardOpen && (
                      <ul className="u040-sub-list">
                        {dashboardSubItems.map((item, index) => {
                          const Icon = item.icon
                          const isActive = activeTab === item.id

                          return (
                            <li
                              key={item.id}
                              ref={(el) => {
                                itemRefs.current[item.id] = el
                              }}
                              className="w-full"
                            >
                              <button
                                ref={(el) => {
                                  buttonRefs.current[item.id] = el
                                }}
                                type="button"
                                onClick={() => onTabChange(item.id)}
                                onKeyDown={(e) => handleKeyDown(e, item.id)}
                                className={`u040-sub-it ${isActive ? 'is-active' : ''}`}
                                style={{ '--i': index } as React.CSSProperties}
                                aria-current={isActive ? 'page' : undefined}
                                aria-label={item.label}
                              >
                                <span className="u040-sub-bullet" aria-hidden="true" />
                                <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                                <span className="truncate">{item.label}</span>

                                {item.badge && (
                                  <em
                                    className="u040-bd"
                                    aria-label={`Mã đang chọn: ${item.badge}`}
                                  >
                                    {item.badge}
                                  </em>
                                )}
                              </button>
                            </li>
                          )
                        })}
                      </ul>
                    )}
                  </li>

                  {/* Section Divider */}
                  <li aria-hidden="true" className="my-1.5 px-2">
                    <div className="h-px bg-[var(--border-hairline)]" />
                  </li>

                  {/* Category 2: News & Intelligence Sibling */}
                  <li
                    key={newsItem.id}
                    ref={(el) => {
                      itemRefs.current[newsItem.id] = el
                    }}
                    className="w-full"
                  >
                    <button
                      ref={(el) => {
                        buttonRefs.current[newsItem.id] = el
                      }}
                      type="button"
                      onClick={() => onTabChange(newsItem.id)}
                      onKeyDown={(e) => handleKeyDown(e, newsItem.id)}
                      className="u040-it"
                      style={{ '--i': 4 } as React.CSSProperties}
                      aria-current={activeTab === newsItem.id ? 'page' : undefined}
                      aria-label={newsItem.label}
                    >
                      <Newspaper aria-hidden="true" />
                      <span>{newsItem.label}</span>
                    </button>
                  </li>
                </>
              ) : (
                /* B. COLLAPSED VIEW: DUAL PILLAR RAIL (Dashboard Icon + News Icon) */
                <>
                  {/* 1. Dashboard BI Hub Icon in Rail */}
                  <li
                    ref={(el) => {
                      itemRefs.current['dashboard-group'] = el
                    }}
                    className="w-full"
                    onMouseEnter={handleRailDashboardEnter}
                    onMouseLeave={handleRailDashboardLeave}
                  >
                    <button
                      type="button"
                      onClick={() => onTabChange('overview')}
                      className="u040-it"
                      aria-current={isBiActive ? 'page' : undefined}
                      aria-label="Dashboard BI (5 phân hệ)"
                    >
                      <LayoutDashboard aria-hidden="true" />
                      <span>Dashboard BI</span>
                    </button>
                  </li>

                  {/* 2. News Sibling Icon in Rail */}
                  <li
                    ref={(el) => {
                      itemRefs.current['news'] = el
                    }}
                    className="w-full"
                    onMouseEnter={(e) => handleMouseEnter(e, newsItem)}
                    onMouseLeave={handleMouseLeave}
                  >
                    <button
                      ref={(el) => {
                        buttonRefs.current['news'] = el
                      }}
                      type="button"
                      onClick={() => {
                        setIsRailFlyoutOpen(false)
                        onTabChange('news')
                      }}
                      className="u040-it"
                      aria-current={activeTab === 'news' ? 'page' : undefined}
                      aria-label={newsItem.label}
                    >
                      <Newspaper aria-hidden="true" />
                      <span>{newsItem.label}</span>
                    </button>
                  </li>
                </>
              )}
            </ul>
          </nav>

          {isExpanded && (
            <div className="mt-4 pt-3 border-t border-[var(--border-hairline)] space-y-2.5 px-1">
              <div className="rounded-[6px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]/70 p-2.5 space-y-1.5 font-mono-tabular">
                <div className="text-[9.5px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                  Phạm vi dữ liệu
                </div>
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">Ngân hàng</span>
                  <span className="font-bold text-[var(--text-primary)]">27 mã niêm yết</span>
                </div>
                <div className="flex flex-wrap gap-1 text-[10px] text-[var(--text-muted)]">
                  <span className="px-1.5 py-0.5 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] whitespace-nowrap">17 HOSE</span>
                  <span className="px-1.5 py-0.5 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] whitespace-nowrap">2 HNX</span>
                  <span className="px-1.5 py-0.5 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] whitespace-nowrap">8 UPCoM</span>
                </div>
                <div className="flex items-center justify-between text-[11px] pt-1 border-t border-[var(--border-hairline)]">
                  <span className="text-[var(--text-secondary)]">Thống kê</span>
                  <span className="font-bold text-[var(--accent-tangerine)]">65 mô hình</span>
                </div>
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-[var(--text-secondary)]">Nối dữ liệu</span>
                  <span className="font-semibold text-[var(--bull-mint)]">As-Of Join</span>
                </div>
              </div>

              <div className="rounded-[6px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]/50 p-2.5 space-y-1.5 font-mono-tabular">
                <div className="text-[9.5px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                  Phím tắt nhanh
                </div>
                <div className="flex items-center justify-between text-[10.5px]">
                  <span className="text-[var(--text-secondary)]">Tìm mã nhanh</span>
                  <kbd className="px-1.5 py-0.5 text-[9.5px] rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)]">
                    Ctrl+K
                  </kbd>
                </div>
                <div className="flex items-center justify-between text-[10.5px]">
                  <span className="text-[var(--text-secondary)]">Chuyển phân hệ</span>
                  <kbd className="px-1.5 py-0.5 text-[9.5px] rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)]">
                    Alt+1..6
                  </kbd>
                </div>
                <div className="flex items-center justify-between text-[10.5px]">
                  <span className="text-[var(--text-secondary)]">Đổi giao diện</span>
                  <kbd className="px-1.5 py-0.5 text-[9.5px] rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-[var(--text-primary)]">
                    Ctrl+⇧+L
                  </kbd>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Bottom: OLAP Engine Status Footer */}
        <button
          type="button"
          className="u040-footer group text-left"
          onClick={onOpenLanding}
          onMouseEnter={(e) =>
            handleMouseEnter(e, {
              label: 'Động cơ Phân tích DuckDB OLAP',
              shortcut: 'Gold Tier',
              desc: 'Truy vấn dạng cột Gold Tier • Chế độ Read-Only an toàn',
            })
          }
          onMouseLeave={handleMouseLeave}
          aria-label="DuckDB OLAP Engine Telemetry"
        >
          <div className="u040-footer-icon">
            <span className="u040-footer-dot" aria-hidden="true" />
            <Cpu className="w-3.5 h-3.5" aria-hidden="true" />
          </div>

          <div className="u040-footer-info">
            <span className="u040-footer-title">DuckDB OLAP</span>
            <span className="u040-footer-sub">Gold Tier • Read-Only</span>
          </div>
        </button>
      </aside>

      {/* 2. RAIL FLOATING FLYOUT SUBMENU (When collapsed rail hovers Dashboard BI) */}
      {isRailFlyoutOpen && !isExpanded && (
        <div
          className="fixed z-[99999] transition-all duration-150 ease-out"
          style={{
            top: '72px',
            left: '74px',
          }}
          onMouseEnter={handleFlyoutMouseEnter}
          onMouseLeave={handleFlyoutMouseLeave}
        >
          <div className="bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-hairline)] rounded-[12px] p-2.5 shadow-2xl min-w-[244px] font-mono">
            {/* Header */}
            <div className="px-2 py-1.5 mb-1.5 border-b border-[var(--border-hairline)] flex items-center justify-between">
              <div>
                <div className="text-[11px] font-bold text-[var(--text-primary)] tracking-wider">
                  Phân tích dữ liệu ngành
                </div>
                <div className="text-[9.5px] text-[var(--text-muted)]">
                  5 phân hệ tài chính và thị trường
                </div>
              </div>
              <span className="w-1.5 h-1.5 rounded-full bg-[var(--bull-mint)]" />
            </div>

            {/* List of 5 sub-items */}
            <div className="space-y-1">
              {dashboardSubItems.map((item) => {
                const Icon = item.icon
                const isActive = activeTab === item.id

                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setIsRailFlyoutOpen(false)
                      onTabChange(item.id)
                    }}
                    className={`w-full flex items-center justify-between px-2.5 py-2 rounded-[6px] text-xs transition cursor-pointer text-left ${
                      isActive
                        ? 'bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] font-bold border border-[var(--accent-tangerine)]/35'
                        : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <div className="flex items-center gap-2 truncate">
                      <Icon className="w-4 h-4 shrink-0 text-[var(--text-muted)]" />
                      <span className="truncate">{item.label}</span>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0 ml-2">
                      {item.badge && (
                        <span className="text-[9px] font-bold px-1 rounded-[6px] bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)]">
                          {item.badge}
                        </span>
                      )}
                      <kbd className="text-[9px] px-1 py-0.5 rounded-[6px] bg-[var(--bg-surface-subtle)] text-[var(--text-muted)] border border-[var(--border-hairline)]">
                        {item.shortcut}
                      </kbd>
                    </div>
                  </button>
                )
              })}
            </div>

            {/* Caret pointing left */}
            <div className="absolute -left-1.5 top-5 w-3 h-3 bg-[var(--bg-surface)] border-l border-b border-[var(--border-hairline)] rotate-45" />
          </div>
        </div>
      )}

      {/* 3. FLOATING ADAPTIVE TOOLTIP (Shown for standalone items like News or Logo when collapsed) */}
      {activeTooltip && !isExpanded && !isRailFlyoutOpen && (
        <div
          className="fixed z-[99999] pointer-events-none transition-opacity duration-150 ease-out"
          style={{
            top: `${activeTooltip.top}px`,
            left: '78px',
            transform: 'translateY(-50%)',
          }}
        >
          <div className="bg-[var(--bg-surface)] text-[var(--text-primary)] border border-[var(--border-hairline)] rounded-[12px] px-3 py-2 shadow-xl whitespace-nowrap min-w-[180px] max-w-[280px]">
            {/* Header: Label & Shortcut / Badge */}
            <div className="flex items-center justify-between gap-2.5 mb-1">
              <span className="text-xs font-bold text-[var(--text-primary)] tracking-tight">
                {activeTooltip.label}
              </span>
              <div className="flex items-center gap-1">
                {activeTooltip.badge && (
                  <span className="text-[10px] font-mono font-bold px-1.5 py-0.2 rounded-[6px] bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/30">
                    {activeTooltip.badge}
                  </span>
                )}
                {activeTooltip.shortcut && (
                  <kbd className="text-[10px] font-mono px-1.5 py-0.5 rounded-[6px] bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] border border-[var(--border-hairline)]">
                    {activeTooltip.shortcut}
                  </kbd>
                )}
              </div>
            </div>

            {/* Description */}
            <p className="text-[11px] font-mono text-[var(--text-secondary)] leading-tight">
              {activeTooltip.desc}
            </p>

            {/* Pointer Caret / Arrow pointing left */}
            <div className="absolute -left-1.5 top-1/2 -translate-y-1/2 w-3 h-3 bg-[var(--bg-surface)] border-l border-b border-[var(--border-hairline)] rotate-45" />
          </div>
        </div>
      )}
    </>
  )
}
export default Sidebar
