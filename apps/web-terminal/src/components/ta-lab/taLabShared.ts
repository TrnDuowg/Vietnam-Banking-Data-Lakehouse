export const TA_ALLOWED_TIMEFRAMES = ['1D', '1W', '1H', '30m', '15m', '5m'] as const
export type TaTimeframe = (typeof TA_ALLOWED_TIMEFRAMES)[number]

export const TA_HORIZONS = [3, 5, 10, 20] as const
export type TaHorizon = (typeof TA_HORIZONS)[number]

export const TA_REGIMES = [
  { id: 'ALL', label: 'Tất cả chế độ' },
  { id: 'TRENDING', label: 'Có xu hướng (ADX≥25)' },
  { id: 'SIDEWAY', label: 'Đi ngang (Sideway)' },
] as const

export interface VerdictStyle {
  labelVi: string
  shortVi: string
  className: string
}

export function getVerdictStyle(verdict: string): VerdictStyle {
  switch (verdict) {
    case 'VERIFIED_SURVIVOR':
      return {
        labelVi: 'VƯỢT KIỂM ĐỊNH',
        shortVi: 'Đạt kiểm định',
        className:
          'bg-emerald-500/12 text-emerald-700 dark:text-[var(--bull-mint)] border border-emerald-500/35',
      }
    case 'MARGINAL_EDGE':
      return {
        labelVi: 'CẬN BIÊN YẾU',
        shortVi: 'Cận biên',
        className:
          'bg-amber-500/12 text-amber-800 dark:text-[var(--warn-amber)] border border-amber-500/35',
      }
    case 'INSUFFICIENT_DATA':
      return {
        labelVi: 'THIẾU MẪU',
        shortVi: 'Thiếu mẫu',
        className:
          'bg-slate-500/10 text-slate-600 dark:text-slate-400 border border-slate-400/30',
      }
    case 'SNOOPING_NOISE':
    default:
      return {
        labelVi: 'NHIỄU NGẪU NHIÊN',
        shortVi: 'Nhiễu',
        className:
          'bg-rose-500/10 text-rose-700 dark:text-[var(--bear-coral)] border border-rose-500/30',
      }
  }
}

export function formatPct(value: number, digits = 1): string {
  if (!Number.isFinite(value)) return '0.0%'
  return `${(value * 100).toFixed(digits)}%`
}

export function formatSignedBps(value: number): string {
  if (!Number.isFinite(value)) return '0.0'
  const prefix = value > 0 ? '+' : ''
  return `${prefix}${value.toFixed(1)}`
}

export function formatPValue(value: number): string {
  if (!Number.isFinite(value)) return '1.000'
  if (value < 0.001) return '<0.001'
  return value.toFixed(3)
}
