/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Continuous Media Impact Score (CMIS) Gauge Badge [-100, +100].
 * Enforces tabular-nums, WCAG AA contrast, and semantic status tiers.
 */
import React from 'react'
import { AlertTriangle, TrendingDown, Minus, TrendingUp } from 'lucide-react'

export interface NewsCmisGaugeBadgeProps {
  cmisScore?: number | null
  compact?: boolean
  className?: string
}

export const NewsCmisGaugeBadge: React.FC<NewsCmisGaugeBadgeProps> = ({
  cmisScore = 0.0,
  compact = false,
  className = '',
}) => {
  const score = typeof cmisScore === 'number' && !Number.isNaN(cmisScore) ? cmisScore : 0.0
  const formattedScore = `${score >= 0 ? '+' : ''}${score.toFixed(1)}`

  if (score <= -60.0) {
    return (
      <span
        title={`Điểm tác động truyền thông liên tục CMIS = ${formattedScore} (Ngưỡng cảnh báo rủi ro ≤ -60.0)`}
        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] text-[11px] font-bold tracking-tight tabular-nums font-mono border bg-rose-500/15 text-rose-700 dark:text-[var(--bear-coral)] border-rose-500/40 ${className}`}
      >
        <AlertTriangle className="w-3 h-3 shrink-0" aria-hidden="true" />
        <span className={compact ? 'sr-only' : 'font-sans'}>CẢNH BÁO RỦI RO</span>
        <span>CMIS: {formattedScore}</span>
      </span>
    )
  }

  if (score <= -15.0) {
    return (
      <span
        title={`Điểm tác động truyền thông liên tục CMIS = ${formattedScore} (Tiêu cực)`}
        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] text-[11px] font-semibold tracking-tight tabular-nums font-mono border bg-rose-500/10 text-rose-700 dark:text-[var(--bear-coral)] border-rose-500/25 ${className}`}
      >
        <TrendingDown className="w-3 h-3 shrink-0" aria-hidden="true" />
        <span className={compact ? 'sr-only' : 'font-sans'}>TIÊU CỰC</span>
        <span>CMIS: {formattedScore}</span>
      </span>
    )
  }

  if (score >= 15.0) {
    return (
      <span
        title={`Điểm tác động truyền thông liên tục CMIS = ${formattedScore} (Tích cực)`}
        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] text-[11px] font-semibold tracking-tight tabular-nums font-mono border bg-emerald-500/10 text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-500/25 ${className}`}
      >
        <TrendingUp className="w-3 h-3 shrink-0" aria-hidden="true" />
        <span className={compact ? 'sr-only' : 'font-sans'}>TÍCH CỰC</span>
        <span>CMIS: {formattedScore}</span>
      </span>
    )
  }

  return (
    <span
      title={`Điểm tác động truyền thông liên tục CMIS = ${formattedScore} (Trung tính)`}
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] text-[11px] font-medium tracking-tight tabular-nums font-mono border bg-slate-500/10 text-slate-600 dark:text-[var(--text-secondary)] border-slate-500/20 ${className}`}
    >
      <Minus className="w-3 h-3 shrink-0" aria-hidden="true" />
      <span className={compact ? 'sr-only' : 'font-sans'}>TRUNG TÍNH</span>
      <span>CMIS: {formattedScore}</span>
    </span>
  )
}
