/**
 * @spec dac-ta-ky-thuat/SPEC_27_UI_UX_DEDUPLICATION_AND_DESIGN_SYSTEM_UNIFICATION_SPEC.md
 * Cross-Sectional Event Study CAR[-2, +2] Summary Banner (Flat 1-Layer Border Rule).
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
        className="workstation-pane p-4 min-h-[112px] animate-pulse flex flex-col justify-between"
      >
        <div className="h-4 w-72 rounded-[6px] bg-[var(--bg-surface-subtle)]" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mt-3">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-14 rounded-[6px] bg-[var(--bg-surface-subtle)]" />
          ))}
        </div>
      </section>
    )
  }

  if (isError) {
    return (
      <section
        aria-label="Lỗi tải thống kê kiểm định sự kiện"
        className="rounded-[12px] border border-rose-500/35 bg-rose-500/8 px-4 py-3 flex items-center justify-between gap-3"
      >
        <span className="text-xs text-[var(--text-secondary)]">
          Không thể tải dữ liệu kiểm định tác động giá CAR [-2, +2].
        </span>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[8px] text-xs font-bold bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] hover:brightness-110 transition cursor-pointer"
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
      className="workstation-pane overflow-hidden"
    >
      {/* Flat header divider — zero nested card boxes */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-[var(--border-hairline)]">
        <div className="flex items-center gap-2">
          <BarChart3 className="w-4 h-4 text-[var(--accent-tangerine)] shrink-0" aria-hidden="true" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
            Tác động truyền thông &amp; Biến động giá CAR [-2, +2] ({scopeLabel})
          </h2>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-mono-tabular text-[var(--text-secondary)]">
          <span>
            Kiểm định: <strong className="text-[var(--text-primary)]">{summary.total_events_analyzed.toLocaleString('en-US')}</strong> sự kiện
          </span>
          <span aria-hidden="true">·</span>
          <span>
            Rủi ro (CMIS ≤ -60):{' '}
            <strong className="text-[var(--bear-coral)]">
              {summary.severe_negative_count.toLocaleString('en-US')}
            </strong>
          </span>
          <span aria-hidden="true">·</span>
          <span>
            t-stat: <strong className="text-[var(--text-primary)]">{summary.t_statistic.toFixed(2)}</strong> (p = {summary.p_value.toFixed(4)})
          </span>
          <span
            className={`px-1.5 py-0.5 rounded-[4px] text-[10px] font-bold border ${
              summary.h0_rejected
                ? 'bg-emerald-500/12 text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-500/30'
                : 'bg-slate-500/10 text-[var(--text-secondary)] border-[var(--border-hairline)]'
            }`}
            title="Kiểm định Student-t một phía cho giả thuyết CMIS ≤ -60 kéo giảm lợi suất bất thường CAR[0, +2] ở mức ý nghĩa 1%"
          >
            {summary.h0_rejected ? 'Đạt ý nghĩa (p < 0.01)' : 'Chưa đủ ý nghĩa thống kê'}
          </span>
        </div>
      </div>

      {/* 4 CMIS Quantile Buckets — separated strictly by 1-way hairlines (divide-x / divide-y) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border-hairline)]">
        {summary.buckets.map((b) => {
          const isSevere = b.bucket_code === 'SEVERE_NEGATIVE'
          const isPos = b.bucket_code === 'POSITIVE'
          const car02 = b.mean_car_0_plus2_pct
          const car22 = b.mean_car_minus2_plus2_pct

          return (
            <div key={b.bucket_code} className="px-4 py-3 flex flex-col justify-between gap-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold uppercase tracking-tight text-[var(--text-secondary)] truncate">
                  {b.bucket_label}
                </span>
                {isSevere ? (
                  <ShieldAlert className="w-4 h-4 text-[var(--bear-coral)] shrink-0" aria-hidden="true" />
                ) : isPos ? (
                  <TrendingUp className="w-4 h-4 text-[var(--bull-mint)] shrink-0" aria-hidden="true" />
                ) : (
                  <CheckCircle2 className="w-4 h-4 text-[var(--text-muted)] shrink-0" aria-hidden="true" />
                )}
              </div>

              <div className="flex items-baseline justify-between gap-2">
                <div>
                  <span className="text-xs text-[var(--text-muted)] block">Số sự kiện</span>
                  <span className="text-base font-bold font-mono-tabular text-[var(--text-primary)]">
                    {b.event_count.toLocaleString('en-US')}
                  </span>
                </div>
                <div className="text-right">
                  <span className="text-xs text-[var(--text-muted)] block">TB CAR[0,+2]</span>
                  <span
                    className={`text-sm font-bold font-mono-tabular ${
                      car02 >= 0 ? 'text-[var(--bull-mint)]' : 'text-[var(--bear-coral)]'
                    }`}
                  >
                    {car02 >= 0 ? `+${car02.toFixed(2)}%` : `${car02.toFixed(2)}%`}
                  </span>
                </div>
                <div className="text-right">
                  <span className="text-xs text-[var(--text-muted)] block">TB [-2,+2]</span>
                  <span
                    className={`text-xs font-semibold font-mono-tabular ${
                      car22 >= 0 ? 'text-[var(--bull-mint)]' : 'text-[var(--bear-coral)]'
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
