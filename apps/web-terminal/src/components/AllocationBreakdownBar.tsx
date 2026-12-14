import React, { useMemo, useState } from 'react'
import { Layers } from 'lucide-react'
import type { FinancialStatementsPivotResponse } from '../api'
import { computeAllocationSegments } from '../utils/quantMath'

export interface AllocationBreakdownBarProps {
  bsData?: FinancialStatementsPivotResponse
  casaPct?: number | null
  isLoading?: boolean
}

export const AllocationBreakdownBar: React.FC<AllocationBreakdownBarProps> = ({
  bsData,
  casaPct,
  isLoading = false,
}) => {
  const [mode, setMode] = useState<'ASSETS' | 'FUNDING'>('ASSETS')

  const latestPeriod = bsData?.periods?.[0] || ''

  const breakdown = useMemo(() => {
    if (!bsData?.rows || bsData.rows.length === 0 || !latestPeriod) return null
    return computeAllocationSegments(bsData.rows, latestPeriod, mode, casaPct)
  }, [bsData, latestPeriod, mode, casaPct])

  if (isLoading) {
    return (
      <div
        className="workstation-pane rounded-[2px] p-3.5 animate-pulse space-y-2.5 min-h-[104px]"
        aria-label="Đang tải cơ cấu bảng cân đối kế toán"
      >
        <div className="flex items-center justify-between gap-3">
          <div className="h-3.5 w-52 bg-slate-200 dark:bg-[var(--bg-elevated)] rounded-[2px]" />
          <div className="h-6 w-48 bg-slate-200 dark:bg-[var(--bg-elevated)] rounded-[2px]" />
        </div>
        <div className="h-[10px] w-full bg-slate-200 dark:bg-[var(--bg-elevated)] rounded-[1px]" />
        <div className="flex gap-4">
          <div className="h-3 w-28 bg-slate-200 dark:bg-[var(--bg-elevated)] rounded-[2px]" />
          <div className="h-3 w-28 bg-slate-200 dark:bg-[var(--bg-elevated)] rounded-[2px]" />
          <div className="h-3 w-28 bg-slate-200 dark:bg-[var(--bg-elevated)] rounded-[2px]" />
        </div>
      </div>
    )
  }

  if (!breakdown) {
    return (
      <div className="workstation-pane rounded-[2px] p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-slate-500 dark:text-[var(--text-secondary)]">
        <span className="flex items-center gap-2">
          <Layers className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
          Chưa có dữ liệu bảng cân đối kế toán để phân rã tỷ trọng.
        </span>
      </div>
    )
  }

  const totalThousandBillion = breakdown.totalValue / 1e12
  const hasRealCasa = typeof casaPct === 'number' && Number.isFinite(casaPct) && casaPct > 0

  return (
    <section
      aria-label="Phân bổ cơ cấu tài sản và nguồn vốn"
      className="workstation-pane rounded-[2px] p-3.5 space-y-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)]">
            <Layers className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
            <span>Cơ cấu Tài sản &amp; Nguồn vốn</span>
          </span>
          <span className="px-1.5 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-[10px] font-mono-tabular font-semibold text-slate-700 dark:text-[var(--text-secondary)]">
            {breakdown.period}
          </span>
          <span className="text-[11px] font-mono-tabular text-slate-600 dark:text-[var(--text-secondary)]">
            Tổng quy mô:{' '}
            <strong className="text-slate-900 dark:text-[var(--text-primary)]">
              {totalThousandBillion.toLocaleString('vi-VN', { maximumFractionDigits: 1 })} nghìn tỷ
            </strong>
          </span>
        </div>

        <div
          role="group"
          aria-label="Chọn góc nhìn cơ cấu cân đối kế toán"
          className="inline-flex items-center gap-0.5 p-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-[11px] font-mono"
        >
          <button
            type="button"
            aria-pressed={mode === 'ASSETS'}
            onClick={() => setMode('ASSETS')}
            className={`px-2.5 py-1 rounded-[3px] transition cursor-pointer ${
              mode === 'ASSETS'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Cơ cấu Tài sản
          </button>
          <button
            type="button"
            aria-pressed={mode === 'FUNDING'}
            onClick={() => setMode('FUNDING')}
            className={`px-2.5 py-1 rounded-[3px] transition cursor-pointer ${
              mode === 'FUNDING'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Cơ cấu Nguồn vốn
          </button>
        </div>
      </div>

      {/* Continuous Segmented Allocation Bar */}
      <div
        data-testid="allocation-segment-bar"
        className="w-full h-[10px] rounded-[1px] bg-slate-100 dark:bg-[var(--bg-canvas)] overflow-hidden flex gap-0.5"
      >
        {breakdown.segments.map((seg) =>
          seg.pct > 0 ? (
            <div
              key={seg.key}
              style={{
                width: `${seg.pct}%`,
                backgroundColor: seg.color,
              }}
              className="h-full rounded-[1px] transition-all duration-300"
              title={`${seg.label}: ${seg.pct.toFixed(1)}%`}
            />
          ) : null
        )}
      </div>

      {/* Inline Legend Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px]">
          {breakdown.segments.map((seg) => (
            <span key={seg.key} className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-[1px] shrink-0"
                style={{ backgroundColor: seg.color }}
                aria-hidden="true"
              />
              <span className="text-slate-700 dark:text-[var(--text-secondary)] font-medium">
                {seg.label}:
              </span>
              <span className="font-mono-tabular font-bold text-slate-900 dark:text-[var(--text-primary)]">
                {seg.pct.toFixed(1)}%
              </span>
            </span>
          ))}
        </div>

        {mode === 'FUNDING' && !hasRealCasa && (
          <span className="text-[10px] font-mono text-[var(--text-muted)]">
            Hiển thị gộp Tiền gửi khách hàng do kỳ dữ liệu chưa tách riêng CASA.
          </span>
        )}
      </div>
    </section>
  )
}

export default AllocationBreakdownBar
