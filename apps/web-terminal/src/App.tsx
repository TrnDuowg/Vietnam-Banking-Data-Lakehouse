import { useState, useEffect, useCallback, lazy, Suspense } from 'react'
import { QueryErrorResetBoundary } from '@tanstack/react-query'
import { Sidebar, type TabId } from './components/Sidebar'
import { Header } from './components/Header'
import { OverviewSkeleton } from './components/CockpitSkeleton'
import { api, isBankSymbol } from './api'
import { safeScrollIntoView } from './utils/motion'
import { ThemeProvider } from './context/ThemeContext'
import { useCockpitFilterStore } from './context/useCockpitFilterStore'
import { CockpitErrorBoundary } from './components/CockpitErrorBoundary'
import { KeyboardShortcutsModal } from './components/KeyboardShortcutsModal'
import { AboutFeedbackModal } from './components/AboutFeedbackModal'
import { ENABLE_GRAPH_EXPLORER } from './config/features'

const LandingPage = lazy(() => import('./components/LandingPage').then((m) => ({ default: m.LandingPage })))
const OverviewPage = lazy(() => import('./components/OverviewPage').then((m) => ({ default: m.OverviewPage })))
const SymbolAnalysisPage = lazy(() => import('./components/SymbolAnalysisPage').then((m) => ({ default: m.SymbolAnalysisPage })))
const PeerComparisonPage = lazy(() => import('./components/PeerComparisonPage').then((m) => ({ default: m.PeerComparisonPage })))
const NewsPage = lazy(() => import('./components/NewsPage').then((m) => ({ default: m.NewsPage })))
const FinancialStatementsPage = lazy(() => import('./components/FinancialStatementsPage').then((m) => ({ default: m.FinancialStatementsPage })))
const VerificationLabPage = lazy(() => import('./components/ta-lab/VerificationLabPage').then((m) => ({ default: m.VerificationLabPage })))
const GraphExplorerPage = lazy(() => import('./components/graph/GraphExplorerPage').then((m) => ({ default: m.GraphExplorerPage })))

interface ResolvedRouteState {
  isLanding: boolean
  activeTab: TabId
  selectedSymbol?: string
}

export function resolveRouteFromLocation(path: string, search: string): ResolvedRouteState {
  let isLanding = false
  let activeTab: TabId = 'overview'
  let selectedSymbol: string | undefined

  if (path === '/' || path === '' || path === '/landing') {
    isLanding = true
  } else if (path.startsWith('/news')) {
    activeTab = 'news'
  } else if (
    path.startsWith('/comparison') ||
    path.startsWith('/peer') ||
    path.startsWith('/dashboard/comparison')
  ) {
    activeTab = 'comparison'
  } else if (
    path.startsWith('/financials') ||
    path.startsWith('/filings') ||
    path.startsWith('/dashboard/financials')
  ) {
    activeTab = 'financials'
  } else if (
    ENABLE_GRAPH_EXPLORER &&
    (path.startsWith('/graph') || path.startsWith('/dashboard/graph'))
  ) {
    activeTab = 'graph'
  } else if (
    path.startsWith('/ta-lab') ||
    path.startsWith('/dashboard/ta-lab')
  ) {
    activeTab = 'ta-lab'
    const maybeSym = path
      .replace('/dashboard/ta-lab/', '')
      .replace('/dashboard/ta-lab', '')
      .replace('/ta-lab/', '')
      .replace('/ta-lab', '')
      .trim()
      .toUpperCase()
    if (maybeSym && isBankSymbol(maybeSym)) {
      selectedSymbol = maybeSym
    }
  } else if (path.startsWith('/symbol/') || path.startsWith('/dashboard/symbol/')) {
    const sym = path
      .replace('/dashboard/symbol/', '')
      .replace('/symbol/', '')
      .trim()
      .toUpperCase()
    if (sym) {
      selectedSymbol = sym
      activeTab = 'technical'
    }
  } else if (path === '/technical' || path === '/dashboard/technical') {
    activeTab = 'technical'
  }

  try {
    const searchParams = new URLSearchParams(search)
    const qSym = searchParams.get('symbol') || searchParams.get('sym')
    const upperQSym = qSym?.toUpperCase()
    if (upperQSym && (upperQSym === 'ALL' || isBankSymbol(upperQSym))) {
      selectedSymbol = upperQSym
    }
  } catch {
    // Safe query parsing
  }

  if (activeTab === 'news' && !selectedSymbol) {
    selectedSymbol = 'ALL'
  }

  return { isLanding, activeTab, selectedSymbol }
}

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>(() => {
    if (typeof window === 'undefined') return 'overview'
    return resolveRouteFromLocation(window.location.pathname, window.location.search).activeTab
  })
  const [selectedSymbol, setSelectedSymbol] = useState<string>(() => {
    if (typeof window === 'undefined') return 'TCB'
    return resolveRouteFromLocation(window.location.pathname, window.location.search).selectedSymbol || 'TCB'
  })
  const [isLanding, setIsLanding] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false
    return resolveRouteFromLocation(window.location.pathname, window.location.search).isLanding
  })

  // Listen to popstate (browser back/forward)
  useEffect(() => {
    const handlePopState = () => {
      const next = resolveRouteFromLocation(window.location.pathname, window.location.search)
      setIsLanding(next.isLanding)
      setActiveTab(next.activeTab)
      if (next.selectedSymbol) {
        setSelectedSymbol(next.selectedSymbol)
      }
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  // Sync state changes with browser URL
  const handleTabChange = useCallback((tab: TabId) => {
    setIsLanding(false)
    setActiveTab(tab)
    let url = '/dashboard/overview'
    if (tab === 'news') url = '/news'
    else if (tab === 'comparison') url = '/dashboard/comparison'
    else if (tab === 'financials') url = '/dashboard/financials'
    else if (tab === 'ta-lab')
      url = isBankSymbol(selectedSymbol)
        ? `/dashboard/ta-lab/${selectedSymbol}`
        : '/dashboard/ta-lab/VCB'
    else if (tab === 'graph' && ENABLE_GRAPH_EXPLORER)
      url = '/graph'
    else if (tab === 'graph')
      url = '/dashboard/overview'
    else if (tab === 'technical')
      url = isBankSymbol(selectedSymbol)
        ? `/dashboard/symbol/${selectedSymbol}`
        : '/dashboard/symbol/ALL'
    else url = '/dashboard/overview'

    const search = window.location.search
    const fullUrl = search ? `${url}${search}` : url
    if (window.location.pathname !== url) {
      window.history.pushState(null, '', fullUrl)
    }
  }, [selectedSymbol])

  const handleOpenLanding = useCallback(() => {
    setIsLanding(true)
    if (window.location.pathname !== '/') {
      window.history.pushState(null, '', '/')
    }
  }, [])

  // Drill-through chuyển sâu sang Phân tích kỹ thuật (khi click hàng trong bảng, thẻ hoặc biểu đồ)
  const handleDrillThroughToSymbol = useCallback((sym: string) => {
    setSelectedSymbol(sym)
    setActiveTab('technical')
    const url = isBankSymbol(sym) ? `/dashboard/symbol/${sym}` : '/dashboard/symbol/ALL'
    if (window.location.pathname !== url) {
      window.history.pushState(null, '', url)
    }
  }, [])

  // Điều hướng nhận biết ngữ cảnh từ Command Palette ở Header
  const handleContextAwareSelectSymbol = useCallback((sym: string) => {
    setSelectedSymbol(sym)

    const pushIfChanged = (targetUrl: string) => {
      const currentFull = `${window.location.pathname}${window.location.search}`
      if (currentFull !== targetUrl) {
        window.history.pushState(null, '', targetUrl)
      }
    }

    const withUpdatedSymbolParam = (basePath: string) => {
      const params = new URLSearchParams(window.location.search)
      params.set('symbol', sym)
      const qs = params.toString()
      return qs ? `${basePath}?${qs}` : basePath
    }

    if (isLanding) {
      setIsLanding(false)
      setActiveTab('technical')
      pushIfChanged(`/dashboard/symbol/${sym}`)
      return
    }

    if (activeTab === 'technical') {
      pushIfChanged(`/dashboard/symbol/${sym}`)
    } else if (activeTab === 'financials') {
      pushIfChanged(withUpdatedSymbolParam('/dashboard/financials'))
    } else if (activeTab === 'ta-lab') {
      pushIfChanged(`/dashboard/ta-lab/${sym}`)
    } else if (activeTab === 'graph' && ENABLE_GRAPH_EXPLORER) {
      pushIfChanged(withUpdatedSymbolParam('/graph'))
    } else if (activeTab === 'news') {
      pushIfChanged(withUpdatedSymbolParam('/news'))
    } else if (activeTab === 'comparison') {
      useCockpitFilterStore.getState().addComparisonSymbol(sym)
      pushIfChanged('/dashboard/comparison')
    } else if (activeTab === 'overview') {
      useCockpitFilterStore.getState().setHighlightedSymbol(sym)
      setTimeout(() => {
        const row = document.getElementById(`bank-row-${sym}`)
        if (row) {
          safeScrollIntoView(row, { block: 'center' })
        }
      }, 80)
    }
  }, [activeTab, isLanding])

  // Export report handler: Downloads CSV of 27 banks with formula injection defense
  const handleExportReport = useCallback(async () => {
    try {
      const data = await api.getLeaderboard()
      if (!data || data.length === 0) return

      const sanitizeCsvField = (val: string | number | null | undefined): string => {
        if (val === null || val === undefined) return '""'
        const str = String(val)
        // Phòng vệ CWE-1236 CSV Formula Injection: ký tự =, +, -, @, tab, CR ở đầu chuỗi
        const clean = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str
        return `"${clean.replace(/"/g, '""')}"`
      }

      const headers = ['Symbol', 'Bank Name', 'Exchange', 'Segment', 'Close (VND)', 'Daily Change (%)', 'Volume', 'P/E', 'P/B', 'ROE (%)', 'NIM (%)']
      const rows = data.map((b) => [
        sanitizeCsvField(b.symbol),
        sanitizeCsvField(b.bank_name),
        sanitizeCsvField(b.exchange),
        sanitizeCsvField(b.segment),
        sanitizeCsvField(b.close != null ? (b.close < 500 ? Math.round(b.close * 1000) : Math.round(b.close)) : ''),
        sanitizeCsvField(b.daily_change_pct),
        sanitizeCsvField(b.volume),
        sanitizeCsvField(b.pe),
        sanitizeCsvField(b.pb),
        sanitizeCsvField(b.roe),
        sanitizeCsvField(b.nim),
      ])

      const csvContent = '\uFEFF' + [headers.map(h => `"${h}"`).join(','), ...rows.map((r) => r.join(','))].join('\r\n')
      const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.setAttribute('href', url)
      link.setAttribute('download', `vietbank_lakehouse_report_${new Date().toISOString().slice(0, 10)}.csv`)
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
    } catch (err) {
      console.error('Export report failed:', err)
    }
  }, [])

  const [isShortcutsOpen, setIsShortcutsOpen] = useState(false)
  const [isAboutOpen, setIsAboutOpen] = useState(false)

  useEffect(() => {
    const handleGlobalShortcuts = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const inEditable = Boolean(
        target &&
          (target.tagName === 'INPUT' ||
            target.tagName === 'TEXTAREA' ||
            target.tagName === 'SELECT' ||
            target.isContentEditable)
      )
      if (inEditable) return

      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        const altMap: Record<string, TabId> = {
          '1': 'overview',
          '2': 'technical',
          '3': 'comparison',
          '4': 'financials',
          '5': 'news',
          '6': 'ta-lab',
          ...(ENABLE_GRAPH_EXPLORER ? { '7': 'graph' as TabId } : {}),
        }
        const nextTab = altMap[e.key]
        if (nextTab) {
          e.preventDefault()
          handleTabChange(nextTab)
          return
        }
      }

      if (e.key !== '?' || e.ctrlKey || e.metaKey || e.altKey) return
      e.preventDefault()
      setIsShortcutsOpen((prev) => !prev)
    }
    window.addEventListener('keydown', handleGlobalShortcuts)
    return () => window.removeEventListener('keydown', handleGlobalShortcuts)
  }, [handleTabChange])

  // If user navigated to landing page, display rich public landing page
  if (isLanding) {
    return (
      <ThemeProvider>
        <Suspense fallback={<OverviewSkeleton />}>
          <LandingPage
            onLaunchTerminal={() => handleTabChange('overview')}
            onExploreFinancials={() => handleTabChange('financials')}
            onExploreNews={() => handleTabChange('news')}
            onExploreSymbol={(sym = 'TCB') => {
              setIsLanding(false)
              setSelectedSymbol(sym)
              setActiveTab('technical')
              window.history.pushState(null, '', `/dashboard/symbol/${sym}`)
            }}
            onExploreComparison={() => handleTabChange('comparison')}
            onExploreTaLab={(sym = 'VCB') => {
              setIsLanding(false)
              setSelectedSymbol(sym)
              setActiveTab('ta-lab')
              window.history.pushState(null, '', `/dashboard/ta-lab/${sym}`)
            }}
            onOpenAboutFeedback={() => setIsAboutOpen(true)}
          />
        </Suspense>
        <AboutFeedbackModal
          isOpen={isAboutOpen}
          onClose={() => setIsAboutOpen(false)}
        />
      </ThemeProvider>
    )
  }

  return (
    <ThemeProvider>
      <div className="flex h-screen bg-[var(--bg-canvas)] text-slate-900 dark:text-[var(--text-primary)] overflow-hidden font-sans antialiased transition-colors duration-200">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[100] focus:px-3 focus:py-1.5 focus:rounded-[3px] focus:bg-[var(--accent-tangerine)] focus:text-white dark:focus:text-[#090d11] focus:font-mono focus:text-xs focus:font-bold"
        >
          Chuyển tới nội dung chính
        </a>
        {/* 1. Persistent Left Sidebar (64px Icon Rail) */}
        <Sidebar
          activeTab={activeTab}
          onTabChange={handleTabChange}
          selectedSymbol={selectedSymbol}
          onOpenLanding={handleOpenLanding}
        />

        {/* 2. Main Right Container */}
        <div className="flex-1 flex flex-col min-w-0 overflow-hidden bg-[var(--bg-canvas)] transition-colors duration-200">
          {/* Institutional Analyst Header */}
          <CockpitErrorBoundary widgetName="Thanh điều khiển">
            <Header
              currentTab={activeTab}
              onExportReport={handleExportReport}
              onNavigateBack={(sourceTab) => handleTabChange(sourceTab as TabId)}
              onNavigateToSymbol={handleContextAwareSelectSymbol}
              onNavigateToTab={(tab) => handleTabChange(tab as TabId)}
              onOpenShortcuts={() => setIsShortcutsOpen(true)}
              onOpenAboutFeedback={() => setIsAboutOpen(true)}
            />
          </CockpitErrorBoundary>

          <KeyboardShortcutsModal
            isOpen={isShortcutsOpen}
            onClose={() => setIsShortcutsOpen(false)}
          />

          <AboutFeedbackModal
            isOpen={isAboutOpen}
            onClose={() => setIsAboutOpen(false)}
          />

          {/* Scrollable Page Body - Cockpit Density 8-10 */}
          <main id="main-content" tabIndex={-1} className="flex-1 overflow-y-auto p-3 lg:p-3.5 bg-[var(--bg-canvas)] focus:outline-none">
            <div className="max-w-[1520px] mx-auto space-y-3">
              <QueryErrorResetBoundary>
                {({ reset }) => (
                  <Suspense fallback={<OverviewSkeleton />}>
                    {activeTab === 'overview' && (
                      <CockpitErrorBoundary widgetName="Tổng quan thị trường" onReset={reset}>
                        <OverviewPage
                          onNavigateToSymbol={handleDrillThroughToSymbol}
                          onNavigateToAllBanks={() => {
                            const tableElem = document.querySelector('table')
                            safeScrollIntoView(tableElem)
                          }}
                        />
                      </CockpitErrorBoundary>
                    )}

                    {activeTab === 'technical' && (
                      <CockpitErrorBoundary widgetName="Phân tích kỹ thuật" onReset={reset}>
                        <SymbolAnalysisPage
                          symbol={selectedSymbol}
                          onSelectSymbol={(sym) => {
                            setSelectedSymbol(sym)
                            const target = `/dashboard/symbol/${sym}`
                            if (window.location.pathname !== target) {
                              window.history.pushState(null, '', target)
                            }
                          }}
                          onNavigateToNews={() => handleTabChange('news')}
                          onNavigateToOverview={() => handleTabChange('overview')}
                          onNavigateToComparison={() => handleTabChange('comparison')}
                          onNavigateToGraph={
                            ENABLE_GRAPH_EXPLORER
                              ? () => {
                                  const sym = isBankSymbol(selectedSymbol) ? selectedSymbol : 'VCB'
                                  setIsLanding(false)
                                  setSelectedSymbol(sym)
                                  setActiveTab('graph')
                                  window.history.pushState(null, '', `/graph?symbol=${sym}&year=2025`)
                                }
                              : undefined
                          }
                        />
                      </CockpitErrorBoundary>
                    )}

                    {activeTab === 'comparison' && (
                      <CockpitErrorBoundary widgetName="So sánh đồng cấp" onReset={reset}>
                        <PeerComparisonPage
                          onDrillThrough={(sym) => handleDrillThroughToSymbol(sym)}
                        />
                      </CockpitErrorBoundary>
                    )}

                    {activeTab === 'financials' && (
                      <CockpitErrorBoundary widgetName="Báo cáo tài chính và CAMELS" onReset={reset}>
                        <FinancialStatementsPage
                          initialSymbol={isBankSymbol(selectedSymbol) ? selectedSymbol : 'TCB'}
                          onSelectSymbol={setSelectedSymbol}
                        />
                      </CockpitErrorBoundary>
                    )}

                    {activeTab === 'ta-lab' && (
                      <CockpitErrorBoundary widgetName="Kiểm chứng 65 Mô hình TA" onReset={reset}>
                        <VerificationLabPage
                          symbol={isBankSymbol(selectedSymbol) ? selectedSymbol : 'VCB'}
                          onSelectSymbol={(sym) => {
                            setSelectedSymbol(sym)
                            const target = `/dashboard/ta-lab/${sym}`
                            if (window.location.pathname !== target) {
                              window.history.pushState(null, '', target)
                            }
                          }}
                        />
                      </CockpitErrorBoundary>
                    )}

                    {ENABLE_GRAPH_EXPLORER && activeTab === 'graph' && (
                      <CockpitErrorBoundary widgetName="Đồ thị sở hữu ngân hàng" onReset={reset}>
                        <GraphExplorerPage
                          selectedSymbol={selectedSymbol}
                          onSelectSymbol={setSelectedSymbol}
                        />
                      </CockpitErrorBoundary>
                    )}

                    {activeTab === 'news' && (
                      <CockpitErrorBoundary widgetName="Tin tức và Phân tích sự kiện" onReset={reset}>
                        <NewsPage
                          selectedSymbol={selectedSymbol}
                          onSelectSymbol={setSelectedSymbol}
                        />
                      </CockpitErrorBoundary>
                    )}
                  </Suspense>
                )}
              </QueryErrorResetBoundary>
            </div>
          </main>
        </div>
      </div>
    </ThemeProvider>
  )
}
export default App
