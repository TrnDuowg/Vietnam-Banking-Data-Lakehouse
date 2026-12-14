/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Live Macro Policy Rates, Bond Yields & USD/VND FX Widget backed by DuckDB gold.fact_macro_daily.
 */

import React, { useState } from 'react'
import { DollarSign, Percent } from 'lucide-react'
import { useMacroIndicators } from '../../queries/useMarketData'

export interface NewsRatesWidgetProps {
  onSelectSymbol?: (symbol: string) => void
}

export const NewsRatesWidget: React.FC<NewsRatesWidgetProps> = ({
  onSelectSymbol: _onSelectSymbol,
}) => {
  const [view, setView] = useState<'deposit' | 'fx'>('deposit')
  const { data: macroData, isLoading } = useMacroIndicators(30)

  const records = macroData?.records ?? []
  const candidates = macroData?.latest ? [...records, macroData.latest] : records
  const latest =
    candidates.length > 0
      ? candidates.reduce((newest, curr) => (String(curr.date || '') >= String(newest.date || '') ? curr : newest))
      : null

  const policyRateRows: { label: string; value: number | null | undefined; highlight?: boolean }[] = [
    { label: 'Tái cấp vốn (NHNN)', value: latest?.refinancing_rate, highlight: true },
    { label: 'Liên ngân hàng O/N', value: latest?.interbank_on },
    { label: 'Lợi suất TPCP 10Y', value: latest?.vn10y, highlight: true },
    { label: 'Lợi suất TPCP 5Y', value: latest?.vn05y },
    { label: 'Lợi suất TPCP 1Y', value: latest?.vn01y },
  ]

  const fxRows: { label: string; value: number | null | undefined; digits: number; signed?: boolean }[] = [
    { label: 'USD/VND Trung tâm', value: latest?.usd_vnd_central, digits: 1 },
    { label: 'USD/VND VCB bán', value: latest?.usd_vnd_vcb_sell, digits: 0 },
    { label: 'Chênh lệch VCB - TT', value: latest?.usd_vnd_spread, digits: 1, signed: true },
  ]

  return (
    <div className="workstation-pane rounded-[2px] p-4">
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-[var(--border-hairline)]">
        <div className="flex items-center gap-2">
          {view === 'deposit' ? (
            <Percent className="w-4 h-4 text-emerald-700 dark:text-[var(--bull-mint)]" aria-hidden="true" />
          ) : (
            <DollarSign className="w-4 h-4 text-amber-800 dark:text-[var(--accent-gold)]" aria-hidden="true" />
          )}
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)] font-mono">
            {view === 'deposit' ? 'Lãi suất điều hành & TPCP' : 'Tỷ giá USD/VND'}
          </h3>
        </div>
        <span className="text-[10px] font-mono-tabular text-[var(--text-muted)]">
          {latest?.date ?? '—'}
        </span>
      </div>

      {/* Switcher */}
      <div className="flex items-center gap-1 mt-2.5 mb-3 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] p-0.5 rounded-[3px] text-[11px] font-semibold">
        <button
          type="button"
          onClick={() => setView('deposit')}
          className={`flex-1 py-1 rounded-[2px] text-center transition cursor-pointer ${
            view === 'deposit'
              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
              : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
          }`}
        >
          Lãi suất (%/năm)
        </button>
        <button
          type="button"
          onClick={() => setView('fx')}
          className={`flex-1 py-1 rounded-[2px] text-center transition cursor-pointer ${
            view === 'fx'
              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
              : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
          }`}
        >
          Tỷ giá (VND)
        </button>
      </div>

      {/* Content */}
      {isLoading ? (
        <div className="space-y-2 py-2 animate-pulse">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-6 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
          ))}
        </div>
      ) : view === 'deposit' ? (
        <div className="space-y-1.5 font-mono text-xs">
          <div className="grid grid-cols-12 text-[10px] uppercase font-bold text-[var(--text-muted)] px-2 pb-1 border-b border-slate-200 dark:border-[var(--border-hairline)]">
            <span className="col-span-8 text-left">Chỉ tiêu vĩ mô</span>
            <span className="col-span-4 text-right">Mức hiện hành</span>
          </div>
          {policyRateRows.map((row) => {
            const hasVal = typeof row.value === 'number' && !Number.isNaN(row.value)
            return (
              <div
                key={row.label}
                className="grid grid-cols-12 items-center px-2 py-1.5 rounded-[2px] hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition font-mono-tabular"
              >
                <span className="col-span-8 text-slate-700 dark:text-[var(--text-secondary)] truncate">
                  {row.label}
                </span>
                <span
                  className={`col-span-4 text-right font-bold ${
                    !hasVal
                      ? 'text-[var(--text-muted)]'
                      : row.highlight
                      ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                      : 'text-slate-900 dark:text-[var(--text-primary)]'
                  }`}
                >
                  {hasVal ? `${(row.value as number).toFixed(2)}%` : '—'}
                </span>
              </div>
            )
          })}
          <p className="text-[10px] text-[var(--text-muted)] pt-2 border-t border-slate-200 dark:border-[var(--border-hairline)] leading-relaxed">
            Ghi chú: Biểu lãi suất huy động từng NHTM chưa được nạp vào hệ thống.
          </p>
        </div>
      ) : (
        <div className="space-y-1.5 font-mono text-xs">
          <div className="grid grid-cols-12 text-[10px] uppercase font-bold text-[var(--text-muted)] px-2 pb-1 border-b border-slate-200 dark:border-[var(--border-hairline)]">
            <span className="col-span-7 text-left">Cặp ngoại tệ</span>
            <span className="col-span-5 text-right">Giá trị (VND)</span>
          </div>
          {fxRows.map((fx) => {
            const hasVal = typeof fx.value === 'number' && !Number.isNaN(fx.value)
            const valNum = fx.value as number
            return (
              <div
                key={fx.label}
                className="grid grid-cols-12 items-center px-2 py-1.5 rounded-[2px] hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition font-mono-tabular"
              >
                <span className="col-span-7 font-semibold text-slate-800 dark:text-[var(--text-primary)]">
                  {fx.label}
                </span>
                <span className="col-span-5 text-right font-bold text-slate-900 dark:text-[var(--text-primary)]">
                  {hasVal
                    ? `${fx.signed && valNum > 0 ? '+' : ''}${valNum.toLocaleString('en-US', {
                        minimumFractionDigits: fx.digits,
                        maximumFractionDigits: fx.digits,
                      })}`
                    : '—'}
                </span>
              </div>
            )
          })}
          <p className="text-[10px] text-[var(--text-muted)] pt-2 border-t border-slate-200 dark:border-[var(--border-hairline)] leading-relaxed">
            Dữ liệu vĩ mô chuẩn hóa từ NHNN & VCB; cặp EUR/VND, JPY/VND chưa được nạp.
          </p>
        </div>
      )}
    </div>
  )
}
