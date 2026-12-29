import React from 'react'
import {
  Download,
  Bell,
  Clock,
  ArrowLeft,
  HelpCircle,
  MessageSquareText
} from 'lucide-react'
import { useCockpitFilterStore } from '../context/useCockpitFilterStore'
import { useSectorPulse } from '../queries/useMarketData'
import { DayNightSwitch } from './DayNightSwitch'
import { BankCommandPalette } from './BankCommandPalette'
import { MicroTickerRibbon } from './MicroTickerRibbon'
import { SystemTelemetry } from './SystemTelemetry'
import { LakehouseStatusPopover } from './LakehouseStatusPopover'

interface HeaderProps {
  currentTab?: string
  onExportReport?: () => void
  onNavigateBack?: (sourceTab: string) => void
  onNavigateToSymbol?: (symbol: string) => void
  onNavigateToTab?: (tab: string) => void
  onOpenShortcuts?: () => void
  onOpenAboutFeedback?: () => void
}

export const Header: React.FC<HeaderProps> = ({
  currentTab = 'overview',
  onExportReport,
  onNavigateBack,
  onNavigateToSymbol,
  onNavigateToTab,
  onOpenShortcuts,
  onOpenAboutFeedback
}) => {
  const drillThroughContext = useCockpitFilterStore((state) => state.drillThroughContext)
  const clearDrillThrough = useCockpitFilterStore((state) => state.clearDrillThrough)
  const { isError: pulseError, isFetching: pulseFetching } = useSectorPulse()
  const [isStatusOpen, setIsStatusOpen] = React.useState(false)
  const bellButtonRef = React.useRef<HTMLButtonElement | null>(null)

  const handleToggleStatusPopover = () => {
    setIsStatusOpen((prev) => {
      const next = !prev
      if (next && typeof window !== 'undefined') {
        window.dispatchEvent(
          new CustomEvent('kestro:overlay-open', { detail: { source: 'lakehouse-popover' } })
        )
      }
      return next
    })
  }

  const handleNavigateBack = () => {
    if (drillThroughContext) {
      const src = drillThroughContext.sourceTab
      clearDrillThrough()
      onNavigateBack?.(src)
    }
  }

  const todayStr = React.useMemo(() => {
    const d = new Date()
    const days = ['Chủ Nhật', 'Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy']
    return `${days[d.getDay()]}, ${d.getDate()} tháng ${d.getMonth() + 1}, ${d.getFullYear()}`
  }, [])

  return (
    <header className="relative z-40 h-12 bg-[var(--bg-surface)] border-b border-[var(--border-hairline)] px-2 sm:px-3.5 flex items-center justify-between gap-1.5 sm:gap-2 shrink-0 select-none transition-colors duration-200">
      {/* Left: Date / Back Button & Active Route Crumb */}
      <div className="flex items-center gap-1.5 sm:gap-2.5 min-w-0 shrink-0">
        {drillThroughContext ? (
          <button
            type="button"
            onClick={handleNavigateBack}
            className="flex items-center space-x-1.5 px-2 sm:px-2.5 py-1 rounded-[3px] bg-[var(--accent-tangerine-soft)] hover:brightness-110 text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/35 text-xs font-mono font-semibold transition cursor-pointer shrink-0 max-w-[140px] sm:max-w-none"
          >
            <ArrowLeft className="w-3.5 h-3.5 shrink-0" />
            <span className="truncate">
              Quay lại{' '}
              {drillThroughContext.sourceTab === 'overview'
                ? 'Tổng quan ngành'
                : drillThroughContext.sourceTab === 'comparison'
                ? 'So sánh ngân hàng'
                : 'Trang trước'}
            </span>
          </button>
        ) : (
          <div className="hidden md:flex lg:hidden items-center space-x-1.5 text-xs text-[var(--text-secondary)] font-medium shrink-0">
            <Clock className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span className="font-mono-tabular text-[11px] text-[var(--text-secondary)] font-medium whitespace-nowrap">{todayStr}</span>
          </div>
        )}

        <div className={`h-3.5 w-px bg-[var(--border-hairline)] shrink-0 ${drillThroughContext ? 'hidden sm:block' : 'hidden md:block lg:hidden'}`} />

        {/* Navigation Breadcrumb Indicator */}
        <div className="hidden sm:flex items-center space-x-1.5 px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-xs font-mono shrink-0">
          <span className="hidden 2xl:inline text-[10px] font-bold tracking-wider text-[var(--text-muted)] uppercase">
            {currentTab === 'news' ? 'TIN TỨC NGÂN HÀNG' : 'PHÂN TÍCH THỊ TRƯỜNG'}
          </span>
          <span className="hidden 2xl:inline text-[var(--text-muted)]">/</span>
          <span className="text-[11px] font-bold text-[var(--accent-tangerine)] whitespace-nowrap">
            {currentTab === 'overview'
              ? 'Tổng quan ngành'
              : currentTab === 'technical'
              ? 'Phân tích mã'
              : currentTab === 'comparison'
              ? 'So sánh ngân hàng'
              : currentTab === 'financials'
              ? 'BCTC & Kiểm toán'
              : currentTab === 'ta-lab'
              ? 'Kiểm định TA'
              : currentTab === 'graph'
              ? 'Đồ thị sở hữu'
              : 'Tin tức & Tra cứu'}
          </span>
          {drillThroughContext?.symbol && (
            <>
              <span className="text-[var(--text-muted)]">/</span>
              <span className="text-[11px] font-bold text-[var(--text-primary)] whitespace-nowrap">
                {drillThroughContext.symbol}
              </span>
            </>
          )}
        </div>
      </div>

      {/* Middle: Institutional Micro Ticker Ribbon (shown on wide 2xl+ screens so Command Palette stays wide at 1280-1440px) */}
      {currentTab !== 'overview' && (
        <div className="hidden 2xl:flex shrink-0">
          <MicroTickerRibbon onSelectSymbol={onNavigateToSymbol} />
        </div>
      )}

      {/* Center: Global Bank & Command Palette */}
      <div className="flex-1 min-w-0 sm:min-w-[220px] max-w-[320px] flex justify-center">
        <BankCommandPalette
          currentTab={currentTab}
          onNavigateToSymbol={onNavigateToSymbol}
          onNavigateToTab={onNavigateToTab}
          onExportReport={onExportReport}
        />
      </div>

      {/* Right: Telemetry & System Badges & Analyst Actions */}
      <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
        <SystemTelemetry />

        <div className="h-3.5 w-px bg-[var(--border-hairline)] hidden xl:block" />

        <DayNightSwitch compact={true} />

        <button
          type="button"
          onClick={onExportReport}
          aria-label="Xuất bảng số liệu 27 ngân hàng định dạng CSV"
          className="flex items-center space-x-1.5 px-2 sm:px-2.5 py-1 rounded-[3px] bg-[var(--bg-surface-subtle)] hover:bg-[var(--bg-hover)] border border-[var(--border-hairline)] text-[var(--text-primary)] text-xs font-medium transition cursor-pointer whitespace-nowrap"
          title="Xuất bảng số liệu 27 ngân hàng định dạng CSV"
        >
          <Download className="w-3.5 h-3.5 text-[var(--text-secondary)] shrink-0" aria-hidden="true" />
          <span className="hidden sm:inline text-xs font-mono font-medium">Xuất CSV</span>
        </button>

        <button
          ref={bellButtonRef}
          type="button"
          aria-label="Trạng thái kết nối Lakehouse và thông báo"
          aria-expanded={isStatusOpen}
          aria-haspopup="dialog"
          onClick={handleToggleStatusPopover}
          className="relative p-1.5 rounded-[3px] bg-[var(--bg-surface-subtle)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] transition border border-[var(--border-hairline)] cursor-pointer shrink-0"
          title="Trạng thái kết nối Lakehouse và thông báo"
        >
          <Bell className="w-3.5 h-3.5 text-[var(--text-secondary)]" aria-hidden="true" />
          {pulseError ? (
            <span
              className="absolute top-1 right-1 w-1.5 h-1.5 rounded-[1px] bg-[var(--bear-coral)]"
              aria-hidden="true"
            />
          ) : pulseFetching ? (
            <span
              className="absolute top-1 right-1 w-1.5 h-1.5 rounded-[1px] bg-[var(--accent-gold)] animate-pulse"
              aria-hidden="true"
            />
          ) : null}
        </button>

        {onOpenAboutFeedback && (
          <button
            type="button"
            onClick={onOpenAboutFeedback}
            aria-label="Mở thông tin tác giả, liên hệ và góp ý"
            className="p-1.5 rounded-[3px] bg-[var(--bg-surface-subtle)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] border border-[var(--border-hairline)] cursor-pointer shrink-0"
            title="Tác giả, liên hệ & góp ý"
          >
            <MessageSquareText className="w-3.5 h-3.5 text-[var(--text-secondary)]" aria-hidden="true" />
          </button>
        )}

        {onOpenShortcuts && (
          <button
            type="button"
            onClick={onOpenShortcuts}
            aria-label="Mở bảng phím tắt (?)"
            className="p-1.5 rounded-[3px] bg-[var(--bg-surface-subtle)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] border border-[var(--border-hairline)] cursor-pointer shrink-0"
            title="Phím tắt (?)"
          >
            <HelpCircle className="w-3.5 h-3.5 text-[var(--text-secondary)]" aria-hidden="true" />
          </button>
        )}

        <LakehouseStatusPopover
          isOpen={isStatusOpen}
          triggerRef={bellButtonRef}
          onClose={(restoreFocus) => {
            setIsStatusOpen(false)
            if (restoreFocus) {
              bellButtonRef.current?.focus()
            }
          }}
        />
      </div>
    </header>
  )
}
