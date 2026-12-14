/**
 * @spec dac-ta-ky-thuat/SPEC_21_ML_NEWS_CLASSIFICATION_AND_IMPACT_CALIBRATION.md
 * Compact 2-tier ML impact/noise pill for individual financial news cards.
 */
import React from 'react'

export interface NewsMlBadgeProps {
  impactClass?: string | null
  noiseProb?: number | null
  predictedCarBps?: number | null
  topicPred?: string | null
  compact?: boolean
}

export const NewsMlBadge: React.FC<NewsMlBadgeProps> = ({
  impactClass,
  noiseProb,
  predictedCarBps,
  topicPred,
  compact = false,
}) => {
  if (!impactClass && noiseProb == null) {
    return null
  }

  const isHighNoise = (noiseProb ?? 0) > 0.5
  let label = 'ML: Trung tính'
  let colorClass =
    'bg-slate-100 text-slate-700 border-slate-200 dark:bg-[var(--bg-surface-subtle)] dark:text-[var(--text-secondary)] dark:border-[var(--border-hairline)]'

  if (isHighNoise) {
    label = 'ML: Nhiễu cao'
    colorClass =
      'bg-amber-500/15 text-amber-800 border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30'
  } else if (impactClass === 'POS_IMPACT') {
    label = 'ML: Tích cực'
    colorClass =
      'bg-emerald-500/15 text-emerald-700 border-emerald-500/30 dark:bg-[var(--bull-mint-soft)] dark:text-[var(--bull-mint)] dark:border-[var(--bull-mint)]/35'
  } else if (impactClass === 'NEG_IMPACT') {
    label = 'ML: Rủi ro'
    colorClass =
      'bg-rose-500/15 text-rose-700 border-rose-500/30 dark:bg-[var(--bear-coral-soft)] dark:text-[var(--bear-coral)] dark:border-[var(--bear-coral)]/35'
  } else if (impactClass === 'SECTOR_MACRO') {
    label = 'ML: Vĩ mô'
    colorClass =
      'bg-indigo-500/10 text-indigo-700 border-indigo-500/25 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-500/30'
  }

  const carTxt =
    predictedCarBps != null
      ? `CAR(0,+2) ước lượng: ${predictedCarBps >= 0 ? '+' : ''}${predictedCarBps.toFixed(1)} bps`
      : 'Tin vĩ mô toàn ngành'
  const noiseTxt = noiseProb != null ? ` · Xác suất nhiễu: ${(noiseProb * 100).toFixed(0)}%` : ''
  const topicTxt = topicPred ? ` · Chủ đề ML: ${topicPred}` : ''

  return (
    <span
      title={`Mô hình TF-IDF + Ridge (${carTxt}${noiseTxt}${topicTxt})`}
      className={`inline-flex items-center gap-1 rounded-[2px] border font-mono-tabular font-semibold ${
        compact ? 'px-1.5 py-0.5 text-[10px]' : 'px-2 py-0.5 text-[11px]'
      } ${colorClass}`}
    >
      <span>{label}</span>
    </span>
  )
}
