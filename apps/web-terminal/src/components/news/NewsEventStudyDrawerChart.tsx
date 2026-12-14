/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * OLS Market Model Event Study CAR[-2, +2] Trajectory SVG Chart & Related IR PDF Filings Evidence Box.
 * Enforces Zero CLS (fixed container heights), tabular-nums, and localized Error/Retry handling.
 */
import React from 'react'
import { Activity, FileText, ExternalLink, RefreshCw, Info, Calendar } from 'lucide-react'
import type { ArticleEventStudyResponse } from '../../api'
import { NewsCmisGaugeBadge } from './NewsCmisGaugeBadge'

export interface NewsEventStudyDrawerChartProps {
  data?: ArticleEventStudyResponse | null
  isLoading: boolean
  isError: boolean
  onRetry?: () => void
}

export const NewsEventStudyDrawerChart: React.FC<NewsEventStudyDrawerChartProps> = ({
  data,
  isLoading,
  isError,
  onRetry,
}) => {
  if (isLoading) {
    return (
      <section
        aria-label="Đang tải dữ liệu kiểm định sự kiện Event Study"
        className="workstation-pane rounded-[2px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-4 min-h-[260px] flex flex-col justify-between animate-pulse"
      >
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-3">
          <div className="h-4 w-56 rounded-[2px] bg-slate-200 dark:bg-[var(--bg-hover)]" />
          <div className="h-5 w-32 rounded-[2px] bg-slate-200 dark:bg-[var(--bg-hover)]" />
        </div>
        <div className="h-[180px] w-full rounded-[2px] bg-slate-200/70 dark:bg-[var(--bg-hover)] my-3" />
        <div className="h-8 w-full rounded-[2px] bg-slate-200 dark:bg-[var(--bg-hover)]" />
      </section>
    )
  }

  if (isError) {
    return (
      <section
        aria-label="Lỗi tải dữ liệu kiểm định sự kiện"
        className="rounded-[2px] border border-rose-500/35 bg-rose-500/5 p-4 min-h-[200px] flex flex-col items-center justify-center text-center gap-3"
      >
        <p className="text-xs text-slate-600 dark:text-[var(--text-secondary)] max-w-md">
          Không thể tải dữ liệu kiểm định kinh tế lượng OLS Event Study cho bài báo này. Nội dung bài viết bên dưới vẫn được giữ nguyên.
        </p>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-bold bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] hover:brightness-110 transition cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Thử tải lại dữ liệu kiểm định
          </button>
        )}
      </section>
    )
  }

  if (!data) {
    return null
  }

  const series = data.series || []
  const maxAbs = Math.max(
    1.5,
    ...series.flatMap((pt) => [Math.abs(pt.ar_pct), Math.abs(pt.car_pct)])
  )

  const chartWidth = 520
  const chartHeight = 150
  const zeroY = chartHeight / 2
  const scaleY = (val: number) => zeroY - (val / maxAbs) * (chartHeight * 0.38)
  const colWidth = chartWidth / 5

  const linePoints = series
    .map((pt, idx) => {
      const cx = idx * colWidth + colWidth / 2
      const cy = scaleY(pt.car_pct)
      return `${cx},${cy}`
    })
    .join(' ')

  return (
    <section
      aria-label="Kiểm định Phản ứng Giá Cổ phiếu Event Study CAR[-2, +2]"
      className="rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50/70 dark:bg-[var(--bg-surface-subtle)] p-4 space-y-4"
    >
      {/* Header Strip: Title + CMIS Badge */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-3">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-[var(--accent-tangerine)] shrink-0" aria-hidden="true" />
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)]">
            Phản ứng giá cổ phiếu CAR [-2, +2] ({data.symbol})
          </h3>
        </div>
        <NewsCmisGaugeBadge cmisScore={data.cmis_score} />
      </div>

      {/* Main Chart or Academic Notice Box */}
      {data.has_event_study && series.length === 5 ? (
        <div className="space-y-3">
          {/* OLS Parameters Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[11px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200 dark:border-[var(--border-hairline)] rounded-[2px] p-2.5">
            <div>
              <span className="text-[var(--text-muted)] block">Ngày giao dịch t0</span>
              <span className="font-mono-tabular font-bold text-slate-900 dark:text-[var(--text-primary)] inline-flex items-center gap-1">
                <Calendar className="w-3 h-3 text-[var(--accent-tangerine)]" aria-hidden="true" />
                {data.trading_date_t0 || '—'}
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] block">Hệ số nhạy cảm (β̂)</span>
              <span className="font-mono-tabular font-bold text-slate-900 dark:text-[var(--text-primary)]">
                {data.beta !== null && data.beta !== undefined ? data.beta.toFixed(3) : '—'}
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] block">Hệ số R² (OLS)</span>
              <span className="font-mono-tabular font-bold text-slate-900 dark:text-[var(--text-primary)]">
                {data.r_squared !== null && data.r_squared !== undefined
                  ? `${(data.r_squared * 100).toFixed(1)}%`
                  : '—'}
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] block">Tổng CAR[0, +2]</span>
              <span
                className={`font-mono-tabular font-bold ${
                  (data.car_0_plus2_pct ?? 0) >= 0 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'
                }`}
              >
                {(data.car_0_plus2_pct ?? 0) >= 0 ? '+' : ''}
                {(data.car_0_plus2_pct ?? 0).toFixed(2)}%
              </span>
            </div>
            <div>
              <span className="text-[var(--text-muted)] block">Kiểm định t-stat</span>
              <span className="font-mono-tabular font-bold text-slate-900 dark:text-[var(--text-primary)]">
                {data.t_stat !== null && data.t_stat !== undefined ? data.t_stat.toFixed(2) : '—'}
              </span>
            </div>
          </div>

          {/* Zero-CLS SVG Dual Bar (AR) + Line (CAR) Chart */}
          <div className="bg-white dark:bg-[var(--bg-surface)] border border-slate-200 dark:border-[var(--border-hairline)] rounded-[2px] p-3">
            <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)] mb-1">
              <span>Cột: Lợi suất bất thường phiên (ARτ %)</span>
              <span>Đường: Tích lũy CAR[-2, τ] (%)</span>
            </div>
            <svg
              viewBox={`0 0 ${chartWidth} ${chartHeight}`}
              className="w-full h-[150px] overflow-visible"
              role="img"
              aria-label={`Đồ thị phản ứng giá cổ phiếu ${data.symbol} quanh ngày tin ra`}
            >
              {/* Horizontal Zero Baseline */}
              <line
                x1={0}
                y1={zeroY}
                x2={chartWidth}
                y2={zeroY}
                stroke="currentColor"
                className="text-slate-300 dark:text-slate-700"
                strokeWidth="1"
              />
              {/* Vertical dashed marker at tau = 0 */}
              <line
                x1={2 * colWidth + colWidth / 2}
                y1={10}
                x2={2 * colWidth + colWidth / 2}
                y2={chartHeight - 10}
                stroke="#f0b541"
                strokeWidth="1.2"
                strokeDasharray="4 3"
              />

              {/* AR Bars */}
              {series.map((pt) => {
                const idx = series.indexOf(pt)
                const cx = idx * colWidth + colWidth / 2
                const barW = 28
                const yVal = scaleY(pt.ar_pct)
                const barTop = Math.min(zeroY, yVal)
                const barH = Math.max(2, Math.abs(zeroY - yVal))
                const isPos = pt.ar_pct >= 0
                return (
                  <g key={pt.tau}>
                    <rect
                      x={cx - barW / 2}
                      y={barTop}
                      width={barW}
                      height={barH}
                      rx={2}
                      fill={isPos ? '#35d49a' : '#ff6a5c'}
                      fillOpacity={0.78}
                    />
                  </g>
                )
              })}

              {/* CAR Polyline */}
              <polyline
                fill="none"
                stroke="#38bdf8"
                strokeWidth="2.2"
                points={linePoints}
              />

              {/* CAR Nodes & Labels */}
              {series.map((pt, idx) => {
                const cx = idx * colWidth + colWidth / 2
                const cy = scaleY(pt.car_pct)
                return (
                  <g key={`node-${pt.tau}`}>
                    <circle
                      cx={cx}
                      cy={cy}
                      r={4}
                      fill="#38bdf8"
                      stroke="#090d11"
                      strokeWidth="1.5"
                    />
                    <text
                      x={cx}
                      y={cy - 8}
                      textAnchor="middle"
                      className="fill-slate-900 dark:fill-[var(--text-primary)] text-[10px] font-mono font-bold"
                    >
                      {pt.car_pct >= 0 ? `+${pt.car_pct.toFixed(2)}%` : `${pt.car_pct.toFixed(2)}%`}
                    </text>
                  </g>
                )
              })}
            </svg>

            {/* 5 Session Labels */}
            <div className="grid grid-cols-5 gap-1 pt-2 border-t border-slate-200 dark:border-[var(--border-hairline)] text-center">
              {series.map((pt) => (
                <div key={`lbl-${pt.tau}`} className="flex flex-col items-center">
                  <span
                    className={`text-[11px] font-mono-tabular font-semibold ${
                      pt.tau === 0 ? 'text-amber-800 dark:text-[var(--accent-gold)] font-bold' : 'text-slate-600 dark:text-[var(--text-secondary)]'
                    }`}
                  >
                    {pt.label}
                  </span>
                  <span
                    className={`text-[10px] font-mono-tabular ${
                      pt.ar_pct >= 0 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'
                    }`}
                  >
                    AR: {pt.ar_pct >= 0 ? '+' : ''}
                    {pt.ar_pct.toFixed(2)}%
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-[2px] border border-amber-500/35 bg-amber-500/5 p-3.5 flex items-start gap-2.5 min-h-[96px]">
          <Info className="w-4 h-4 text-amber-800 dark:text-[var(--accent-gold)] shrink-0 mt-0.5" aria-hidden="true" />
          <div className="text-xs text-slate-600 dark:text-[var(--text-secondary)] leading-relaxed">
            <p className="font-semibold text-slate-900 dark:text-[var(--text-primary)] mb-0.5">
              Thông tin cửa sổ kiểm định
            </p>
            <p>
              {data.unavailable_reason ||
                'Bài viết thuộc tin vĩ mô toàn ngành (SECTOR) hoặc mới phát hành chưa đủ 2 phiên giao dịch khớp lệnh sau sự kiện (t+2) để hoàn tất cửa sổ kiểm định OLS.'}
            </p>
          </div>
        </div>
      )}

      {/* Related IR PDF Filings Evidence Section */}
      {data.related_filings && data.related_filings.length > 0 && (
        <div className="pt-2 border-t border-slate-200 dark:border-[var(--border-hairline)]">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-[var(--text-secondary)] mb-2">
            <FileText className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" aria-hidden="true" />
            <span>Tài liệu công bố thông tin & BCTC ({data.symbol})</span>
          </div>
          <div className="grid grid-cols-1 gap-1.5">
            {data.related_filings.map((f) => (
              <div
                key={f.filing_id}
                className="flex items-center justify-between gap-2 px-3 py-2 rounded-[2px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200 dark:border-[var(--border-hairline)] text-xs"
              >
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-slate-900 dark:text-[var(--text-primary)] truncate" title={f.title}>
                    {f.title}
                  </p>
                  <div className="flex items-center gap-2 text-[11px] text-[var(--text-muted)] font-mono-tabular mt-0.5">
                    <span>{f.symbol}</span>
                    <span>•</span>
                    <span>{f.category_code}</span>
                    <span>•</span>
                    <span>{f.publish_date}</span>
                  </div>
                </div>
                {f.source_url &&
                  (f.source_url.startsWith('http://') || f.source_url.startsWith('https://')) && (
                    <a
                      href={f.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[3px] bg-[var(--accent-tangerine-soft)] text-orange-700 dark:text-[var(--accent-tangerine)] hover:bg-[var(--accent-tangerine)] hover:text-white dark:text-[#090d11] text-[11px] font-bold transition-colors shrink-0"
                    >
                      <span>PDF gốc</span>
                      <ExternalLink className="w-3 h-3" aria-hidden="true" />
                    </a>
                  )}
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
