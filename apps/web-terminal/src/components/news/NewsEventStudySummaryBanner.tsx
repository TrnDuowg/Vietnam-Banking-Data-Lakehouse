/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Cross-Sectional Event Study CAR[-2, +2] & Early Warning Hypothesis Summary Banner.
 * Enforces 4-tier KPI Cockpit architecture, tabular-nums, and Zero CLS skeleton state.
 */
import React from 'react'
import { BarChart3, ShieldAlert, TrendingUp, CheckCircle2, RefreshCw } from 'lucide-react'
import type { NewsEventStudySummaryResponse } from '../../api'

export interface NewsEventStudySummaryBannerProps {
  summary?: NewsEventStudySummaryResponse | null
  isLoading: boolean
  isError?: boolean
  onRetry?: () => void
  selectedSymbol?: string
}

export const NewsEventStudySummaryBanner: React.FC<NewsEventStudySummaryBannerProps> = ({
  summary,
  isLoading,
  isError = false,
  onRetry,
  selectedSymbol = 'ALL',
}) => {
  if (isLoading) {
    return (
      <section
        aria-label="Đang tải thống kê kiểm định sự kiện toàn ngành"
        className="workstation-pane rounded-[2px] p-4 min-h-[132px] animate-pulse flex flex-col justify-between"
      >
        <div className="h-4 w-72 rounded-[2px] bg-slate-200 dark:bg-[var(--bg-surface-subtle)]" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-3">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-16 rounded-[2px] bg-slate-200 dark:bg-[var(--bg-surface-subtle)]" />
          ))}
        </div>
      </section>
    )
  }

  if (isError) {
    return (
      <section
        aria-label="Lỗi tải thống kê kiểm định sự kiện"
        className="rounded-[2px] border border-rose-500/35 bg-rose-500/5 p-3 flex items-center justify-between gap-3"
      >
        <span className="text-xs text-slate-600 dark:text-[var(--text-secondary)]">
          Không thể tải dữ liệu kiểm định tác động giá CAR [-2, +2].
        </span>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-[3px] text-xs font-bold bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] hover:brightness-110 transition cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Thử lại
          </button>
        )}
      </section>
    )
  }

  if (!summary) {
    return null
  }

  const scopeLabel =
    selectedSymbol && selectedSymbol !== 'ALL' && selectedSymbol !== 'SECTOR'
      ? `Ngân hàng ${selectedSymbol}`
      : 'Toàn ngành 27 Ngân hàng'

  return (
    <section
      aria-label="Tổng hợp Kiểm định Sự kiện Truyền thông OLS Market Model"
      className="workstation-pane rounded-[2px] p-4 space-y-3"
    >
      {/* Top Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2.5">
        <div className="flex items-center gap-2">
          <BarChart3 className="w-4 h-4 text-[var(--accent-tangerine)] shrink-0" aria-hidden="true" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)]">
            Tác động truyền thông & Biến động giá CAR [-2, +2] ({scopeLabel})
          </h2>
        </div>
        <div className="flex items-center gap-3 text-[11px] font-mono-tabular text-slate-600 dark:text-[var(--text-secondary)]">
          <span>
            Dữ liệu kiểm định:{' '}
            <strong className="text-slate-900 dark:text-[var(--text-primary)]">
              {summary.total_events_analyzed.toLocaleString('en-US')}
            </strong>{' '}
            sự kiện
          </span>
          <span>•</span>
          <span>
            Sự kiện rủi ro (CMIS ≤ -60):{' '}
            <strong className="text-rose-700 dark:text-[var(--bear-coral)]">
              {summary.severe_negative_count.toLocaleString('en-US')}
            </strong>
          </span>
          <span>•</span>
          <span>
            t-stat:{' '}
            <strong className="text-slate-900 dark:text-[var(--text-primary)]">{summary.t_statistic.toFixed(2)}</strong> (p ={' '}
            {summary.p_value.toFixed(4)})
          </span>
        </div>
      </div>

      {/* 4 CMIS Quantile Buckets Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {summary.buckets.map((b) => {
          const isSevere = b.bucket_code === 'SEVERE_NEGATIVE'
          const isPos = b.bucket_code === 'POSITIVE'
          const car02 = b.mean_car_0_plus2_pct
          const car22 = b.mean_car_minus2_plus2_pct

          return (
            <div
              key={b.bucket_code}
              className={`rounded-[2px] border p-3 flex flex-col justify-between ${
                isSevere
                  ? 'border-rose-500/35 bg-rose-500/5 dark:bg-[var(--bear-coral-soft)]'
                  : isPos
                  ? 'border-emerald-500/30 bg-emerald-500/5 dark:bg-[var(--bull-mint-soft)]'
                  : 'border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50/70 dark:bg-[var(--bg-surface-subtle)]'
              }`}
            >
              <div className="flex items-center justify-between gap-1.5 mb-1.5">
                <span className="text-[11px] font-bold uppercase tracking-tight text-slate-700 dark:text-[var(--text-secondary)] truncate">
                  {b.bucket_label}
                </span>
                {isSevere ? (
                  <ShieldAlert className="w-3.5 h-3.5 text-rose-500 dark:text-[var(--bear-coral)] shrink-0" aria-hidden="true" />
                ) : isPos ? (
                  <TrendingUp className="w-3.5 h-3.5 text-emerald-500 dark:text-[var(--bull-mint)] shrink-0" aria-hidden="true" />
                ) : (
                  <CheckCircle2 className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" aria-hidden="true" />
                )}
              </div>

              <div className="flex items-baseline justify-between gap-2">
                <div>
                  <span className="text-[10px] text-[var(--text-muted)] block">Số sự kiện</span>
                  <span className="text-base font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)]">
                    {b.event_count.toLocaleString('en-US')}
                  </span>
                </div>
                <div className="text-right">
                  <span className="text-[10px] text-[var(--text-muted)] block">TB CAR[0, +2]</span>
                  <span
                    className={`text-sm font-bold font-mono-tabular ${
                      car02 >= 0 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'
                    }`}
                  >
                    {car02 >= 0 ? `+${car02.toFixed(2)}%` : `${car02.toFixed(2)}%`}
                  </span>
                </div>
                <div className="text-right">
                  <span className="text-[10px] text-[var(--text-muted)] block">TB CAR[-2, +2]</span>
                  <span
                    className={`text-xs font-semibold font-mono-tabular ${
                      car22 >= 0 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'
                    }`}
                  >
                    {car22 >= 0 ? `+${car22.toFixed(2)}%` : `${car22.toFixed(2)}%`}
                  </span>
                </div>
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}
