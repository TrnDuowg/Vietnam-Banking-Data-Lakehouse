import React from 'react'
import { Inbox, RotateCcw } from 'lucide-react'

// Zero-CLS KPI Card Skeleton preserving exact 4-tier height
export const KpiCardSkeleton: React.FC = () => {
  return (
    <div className="workstation-pane rounded-xs p-3 animate-pulse relative overflow-hidden flex flex-col justify-between min-h-[116px] h-[116px]">
      <div className="flex items-center justify-between">
        <div className="h-3 w-28 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-xs" />
        <div className="h-4 w-12 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-xs" />
      </div>
      <div className="flex items-baseline justify-between my-1">
        <div className="h-7 w-24 bg-slate-300 dark:bg-[var(--bg-hover)] rounded-xs" />
        <div className="h-5 w-16 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-xs" />
      </div>
      <div className="flex items-center justify-between pt-1 border-t border-slate-100 dark:border-[var(--border-hairline)]">
        <div className="h-2.5 w-24 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-xs" />
        <div className="h-2.5 w-16 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-xs" />
      </div>
    </div>
  )
}

// Zero-CLS Chart Skeleton preserving exact aspect-ratio
export const ChartSkeleton: React.FC<{ heightClass?: string; label?: string }> = ({
  heightClass = 'h-[460px]',
  label = 'Đang tải dữ liệu đồ thị...'
}) => {
  return (
    <div
      className={`w-full ${heightClass} workstation-pane rounded-xs p-4 flex flex-col items-center justify-center animate-pulse relative overflow-hidden`}
    >
      <div className="absolute inset-x-0 top-0 h-10 border-b border-slate-200 dark:border-[var(--border-hairline)] flex items-center justify-between px-4">
        <div className="h-3.5 w-44 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-xs" />
        <div className="h-5 w-28 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-xs" />
      </div>
      <div className="flex flex-col items-center space-y-3">
        <div className="w-10 h-10 rounded-[2px] bg-white dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] flex items-center justify-center text-[var(--text-muted)]">
          <div className="w-4 h-4 border-2 border-[var(--accent-tangerine)] border-t-transparent rounded-[2px] animate-spin" />
        </div>
        <div className="text-xs font-mono text-[var(--text-muted)]">{label}</div>
      </div>
    </div>
  )
}

// Khử độc "No Data": Onboarding Checklist kèm 1 Primary CTA dẫn dắt kích hoạt
interface NoDataCureProps {
  title?: string
  description?: string
  checklist?: string[]
  primaryCtaLabel?: string
  onPrimaryCta?: () => void
}

export const NoDataCure: React.FC<NoDataCureProps> = ({
  title = 'Không tìm thấy dữ liệu phù hợp',
  description = 'Bộ lọc hiện tại không khớp với bất kỳ bản ghi nào trong 27 ngân hàng niêm yết.',
  checklist = [
    'Thử chuyển sang sàn niêm yết "Tất cả" (HOSE, HNX, UPCoM)',
    'Mở rộng phân nhóm quy mô sang cả Big 4 và TMCP Tư nhân',
    'Kiểm tra lại từ khóa tìm kiếm mã cổ phiếu hoặc tên ngân hàng'
  ],
  primaryCtaLabel = 'Đặt lại toàn bộ bộ lọc',
  onPrimaryCta
}) => {
  return (
    <div className="w-full py-8 px-4 workstation-pane rounded-xs flex flex-col items-center justify-center text-center font-mono">
      <div className="w-10 h-10 rounded-xs bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-amber-500 dark:text-[var(--accent-tangerine)] flex items-center justify-center mb-3 shadow-xs">
        <Inbox className="w-5 h-5" />
      </div>
      <div className="text-sm font-bold text-slate-900 dark:text-slate-100 mb-1">{title}</div>
      <p className="text-xs text-[var(--text-muted)] max-w-md leading-relaxed mb-4">{description}</p>

      {checklist.length > 0 && (
        <div className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-3 rounded-xs border border-slate-200 dark:border-[var(--border-hairline)] text-left max-w-sm w-full mb-4 space-y-1.5 text-[11px] text-slate-700 dark:text-slate-300">
          <div className="text-[10px] text-[var(--text-muted)] uppercase font-bold tracking-wider mb-1">
            Gợi ý tác nghiệp:
          </div>
          {checklist.map((item, idx) => (
            <div key={idx} className="flex items-start space-x-2">
              <span className="text-[var(--accent-tangerine)] font-bold">•</span>
              <span>{item}</span>
            </div>
          ))}
        </div>
      )}

      {onPrimaryCta && (
        <button
          type="button"
          onClick={onPrimaryCta}
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 text-white dark:text-[#090d11] text-xs font-bold transition cursor-pointer font-mono"
        >
          <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{primaryCtaLabel}</span>
        </button>
      )}
    </div>
  )
}

export const OverviewSkeleton: React.FC = () => {
  return (
    <div className="space-y-3 animate-pulse">
      {/* Pulse Strip Placeholder matching OverviewPage */}
      <div className="workstation-pane rounded-[2px] px-3 py-2 h-[38px]" />

      {/* 3-Column Workstation Grid matching [240px | 1fr | 280px] */}
      <div className="grid grid-cols-1 xl:grid-cols-[240px_minmax(0,1fr)_280px] gap-3 items-start">
        <div className="space-y-3">
          <div className="workstation-pane rounded-[2px] p-3 h-[215px]" />
          <div className="workstation-pane rounded-[2px] p-3 h-[175px]" />
          <div className="workstation-pane rounded-[2px] p-3 h-[180px]" />
        </div>

        <div className="space-y-3 min-w-0">
          {/* 4 KPI Cells Matching min-h-[116px] */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {[...Array(4)].map((_, i) => (
              <div key={i} className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between min-h-[116px] h-[116px]">
                <div className="flex items-center justify-between">
                  <div className="h-3 w-24 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
                  <div className="h-3 w-12 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
                </div>
                <div className="flex items-baseline justify-between my-1">
                  <div className="h-7 w-20 bg-slate-300 dark:bg-[var(--bg-hover)] rounded-[2px]" />
                  <div className="h-5 w-16 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
                </div>
                <div className="pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] flex justify-between">
                  <div className="h-2.5 w-20 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
                  <div className="h-2.5 w-12 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
                </div>
              </div>
            ))}
          </div>

          {/* Institutional Workstation Center Chart min-h-[460px] */}
          <div className="w-full min-h-[460px] h-[460px] workstation-pane rounded-[2px] p-3.5 flex flex-col justify-between">
            <div className="flex justify-between items-center pb-2 border-b border-slate-100 dark:border-[var(--border-hairline)]">
              <div className="h-7 w-64 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
              <div className="h-4 w-40 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
            </div>
            <div className="flex-1 flex flex-col items-center justify-center space-y-3">
              <div className="w-8 h-8 rounded-[2px] border-2 border-[var(--accent-tangerine)] border-t-transparent animate-spin" />
              <div className="text-xs font-mono text-[var(--text-secondary)]">Đang nạp biểu đồ định giá và hiệu năng ngành ngân hàng...</div>
            </div>
          </div>
        </div>

        <div className="space-y-3">
          <div className="workstation-pane rounded-[2px] p-3 h-[150px]" />
          <div className="workstation-pane rounded-[2px] p-3 h-[195px]" />
          <div className="workstation-pane rounded-[2px] p-3 h-[115px]" />
          <div className="workstation-pane rounded-[2px] p-3 h-[125px]" />
        </div>
      </div>
    </div>
  )
}

// Zero-CLS Editorial News Portal Skeleton matching 60/40 lead + 3-subleads + widgets
export const NewsEditorialSkeleton: React.FC = () => {
  return (
    <div className="space-y-4 animate-pulse">
      {/* 60/40 Lead Story Skeleton */}
      <div className="workstation-pane rounded-[2px] p-4 sm:p-5 min-h-[340px]">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-center">
          <div className="lg:col-span-7 aspect-video bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
          <div className="lg:col-span-5 space-y-4">
            <div className="flex gap-2">
              <div className="h-4 w-24 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
              <div className="h-4 w-16 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
            </div>
            <div className="h-6 w-full bg-slate-300 dark:bg-[var(--bg-hover)] rounded-[2px]" />
            <div className="h-6 w-3/4 bg-slate-300 dark:bg-[var(--bg-hover)] rounded-[2px]" />
            <div className="space-y-2 pt-1">
              <div className="h-3.5 w-full bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
              <div className="h-3.5 w-5/6 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
            </div>
            <div className="pt-3 border-t border-slate-100 dark:border-[var(--border-hairline)] flex justify-between">
              <div className="h-5 w-20 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
              <div className="h-5 w-16 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
            </div>
          </div>
        </div>
      </div>

      {/* Trio Sub-leads Skeleton */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {[1, 2, 3].map((i) => (
          <div key={i} className="workstation-pane rounded-[2px] p-3.5 space-y-3 min-h-[200px]">
            <div className="aspect-video bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
            <div className="h-4 w-full bg-slate-300 dark:bg-[var(--bg-hover)] rounded-[2px]" />
            <div className="h-4 w-2/3 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
            <div className="flex justify-between pt-2">
              <div className="h-3 w-12 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
              <div className="h-3 w-16 bg-slate-200 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

