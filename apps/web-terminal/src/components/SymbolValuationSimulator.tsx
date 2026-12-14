/**
 * @spec dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
 */
import React, { useEffect, useState } from 'react'
import { RotateCcw, SlidersHorizontal } from 'lucide-react'
import { computeTargetPbValuation } from '../utils/quantMath'

interface SymbolValuationSimulatorProps {
  symbol: string
  closePrice: number | null | undefined
  currentPb: number | null | undefined
  roePct?: number | null
  sectorMedianPb?: number | null
  isLoading?: boolean
  tiled?: boolean
}

export const SymbolValuationSimulator: React.FC<SymbolValuationSimulatorProps> = ({
  symbol,
  closePrice,
  currentPb,
  roePct,
  sectorMedianPb,
  isLoading = false,
  tiled = false,
}) => {
  const [customTargetPb, setCustomTargetPb] = useState<number | null>(null)

  useEffect(() => {
    setCustomTargetPb(null)
  }, [symbol])

  const paneClass = tiled ? 'bg-[var(--bg-surface)] p-3' : 'workstation-pane rounded-[2px] p-3'

  const hasValidInputs =
    typeof closePrice === 'number' &&
    Number.isFinite(closePrice) &&
    closePrice > 0 &&
    typeof currentPb === 'number' &&
    Number.isFinite(currentPb) &&
    currentPb > 0

  if (isLoading && !hasValidInputs) {
    return (
      <div className={`${paneClass} animate-pulse space-y-2.5`}>
        <div className="h-4 w-44 bg-slate-200 dark:bg-[var(--bg-elevated)] rounded-[2px]" />
        <div className="h-12 w-full bg-slate-100 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
        <div className="h-24 w-full bg-slate-100 dark:bg-[var(--bg-surface-subtle)] rounded-[2px]" />
      </div>
    )
  }

  if (!hasValidInputs) {
    return (
      <div className={`${paneClass} space-y-2`}>
        <div className="flex items-center justify-between pb-2 border-b border-slate-100 dark:border-[var(--border-hairline)]">
          <div className="flex items-center gap-1.5 text-[11px] font-mono font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)]">
            <SlidersHorizontal className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
            <span>Giả lập định giá P/B</span>
          </div>
          <span className="text-[10px] font-mono text-[var(--text-muted)]">
            {symbol}
          </span>
        </div>
        <div className="py-5 text-center text-xs font-mono text-slate-500 dark:text-[var(--text-secondary)]">
          Chưa đủ dữ liệu giá hoặc P/B thực tế cho {symbol} để chạy kịch bản.
        </div>
      </div>
    )
  }

  const basePb = Math.min(3.5, Math.max(0.4, Number(currentPb.toFixed(2))))
  const activeTargetPb = customTargetPb ?? basePb
  const isAtBaseline = Math.abs(activeTargetPb - basePb) < 0.015

  const scenario = computeTargetPbValuation({
    closePrice,
    currentPb,
    roePct,
    targetPb: activeTargetPb,
  })

  const presets: Array<{ label: string; value: number; desc: string }> = [
    { label: '-15%', value: Number(Math.max(0.4, currentPb * 0.85).toFixed(2)), desc: 'Giảm 15% so với P/B hiện tại' },
    { label: 'Gốc', value: basePb, desc: 'P/B thực tế hiện tại' },
    ...(typeof sectorMedianPb === 'number' && Number.isFinite(sectorMedianPb) && sectorMedianPb > 0
      ? [{ label: 'Ngành', value: Number(Math.min(3.5, Math.max(0.4, sectorMedianPb)).toFixed(2)), desc: 'Trung vị P/B toàn ngành' }]
      : []),
    { label: '+25%', value: Number(Math.min(3.5, currentPb * 1.25).toFixed(2)), desc: 'Tăng 25% so với P/B hiện tại' },
    { label: '+50%', value: Number(Math.min(3.5, currentPb * 1.5).toFixed(2)), desc: 'Tăng 50% so với P/B hiện tại' },
  ]

  const isUpside = (scenario?.upsidePct ?? 0) >= 0

  return (
    <div className={`${paneClass} flex flex-col justify-between gap-2.5`}>
      {/* Header */}
      <div className="flex items-center justify-between pb-2 border-b border-slate-100 dark:border-[var(--border-hairline)]">
        <div className="flex items-center gap-1.5 text-[11px] font-mono font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)]">
          <SlidersHorizontal className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
          <span>Giả lập định giá P/B</span>
        </div>
        <span className="px-1.5 py-0.5 rounded-[3px] text-[10px] font-mono font-semibold bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] border border-slate-200 dark:border-[var(--border-hairline)]">
          P/B {currentPb.toFixed(2)}x
        </span>
      </div>

      {/* Implied Price Readout */}
      <div className="p-2.5 rounded-[2px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
        <div className="flex items-center justify-between text-[10px] font-mono uppercase tracking-wider text-slate-500 dark:text-[var(--text-secondary)]">
          <span>Thị giá mục tiêu ước tính</span>
          {scenario && (
            <span
              className={`px-1.5 py-0.5 rounded-[3px] font-bold font-mono-tabular ${
                isUpside
                  ? 'bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)]'
                  : 'bg-rose-50 dark:bg-[var(--bear-coral-soft)] text-rose-700 dark:text-[var(--bear-coral)]'
              }`}
            >
              {isUpside ? '+' : ''}
              {scenario.upsidePct.toFixed(1)}%
            </span>
          )}
        </div>
        <div className="flex items-baseline justify-between mt-1">
          <div className="text-xl font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)]">
            {scenario ? `${scenario.impliedPriceThousandVnd.toFixed(2)}` : '—'}
            <span className="text-[11px] font-normal text-slate-500 dark:text-[var(--text-secondary)] ml-1">
              nghìn VND
            </span>
          </div>
          <div className="text-right font-mono text-xs font-bold text-amber-800 dark:text-[var(--accent-tangerine)] font-mono-tabular">
            {activeTargetPb.toFixed(2)}x P/B
          </div>
        </div>
      </div>

      {/* Slider Track & Presets */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between text-[10px] font-mono text-slate-500 dark:text-[var(--text-secondary)]">
          <label htmlFor={`pb-sim-${symbol}`} className="font-semibold uppercase tracking-wider">
            P/B mục tiêu ({symbol})
          </label>
          <span className="font-mono-tabular">0.40x — 3.50x</span>
        </div>

          <input
            id={`pb-sim-${symbol}`}
            type="range"
            aria-label="Giả lập P/B mục tiêu"
            min={0.4}
            max={3.5}
            step={0.01}
            value={activeTargetPb}
            aria-valuemin={0.4}
            aria-valuemax={3.5}
            aria-valuenow={Number(activeTargetPb.toFixed(2))}
            aria-valuetext={
              scenario
                ? `${activeTargetPb.toFixed(2)}x P/B, thị giá ước tính ${scenario.impliedPriceThousandVnd.toFixed(2)} nghìn VND`
                : `${activeTargetPb.toFixed(2)}x P/B`
            }
            onChange={(e) => {
              const parsed = Number.parseFloat(e.target.value)
              if (Number.isFinite(parsed)) {
                setCustomTargetPb(parsed)
              }
            }}
            className="w-full accent-[var(--accent-tangerine)] cursor-pointer min-h-[24px] py-2"
          />

        <div className="grid grid-cols-5 gap-1">
          {presets.slice(0, 5).map((preset) => {
            const isSelected = Math.abs(activeTargetPb - preset.value) < 0.015
            return (
              <button
                key={preset.label}
                type="button"
                aria-pressed={isSelected}
                onClick={() => setCustomTargetPb(preset.value)}
                className={`py-1 min-h-[24px] px-1 rounded-[3px] text-[10px] font-mono font-semibold transition cursor-pointer border truncate ${
                  isSelected
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent font-bold'
                    : 'bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] border-slate-200 dark:border-[var(--border-hairline)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                }`}
                title={`${preset.desc} (${preset.value.toFixed(2)}x)`}
              >
                {preset.label}
              </button>
            )
          })}
        </div>
      </div>

      {/* Implied Breakdown Lines */}
      <div className="space-y-1 pt-1.5 border-t border-slate-100 dark:border-[var(--border-hairline)] text-[11px] font-mono">
        <div className="flex items-center justify-between">
          <span className="text-slate-500 dark:text-[var(--text-secondary)]">Giá khớp hiện tại</span>
          <span className="font-mono-tabular font-semibold text-slate-800 dark:text-[var(--text-primary)]">
            {closePrice.toFixed(2)}k
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-slate-500 dark:text-[var(--text-secondary)]">BVPS ngầm định</span>
          <span className="font-mono-tabular font-semibold text-slate-800 dark:text-[var(--text-primary)]">
            {scenario ? `${scenario.impliedBvpsThousandVnd.toFixed(2)}k` : '—'}
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-slate-500 dark:text-[var(--text-secondary)]">P/E ước tính (TTM ROE)</span>
          <span className="font-mono-tabular font-semibold text-slate-800 dark:text-[var(--text-primary)]">
            {scenario?.impliedPe !== null && scenario?.impliedPe !== undefined
              ? `${scenario.impliedPe.toFixed(1)}x`
              : '—'}
          </span>
        </div>
      </div>

      {/* Action Reset */}
      <button
        type="button"
        disabled={isAtBaseline}
        onClick={() => setCustomTargetPb(basePb)}
        className="w-full py-1.5 min-h-[26px] px-3 rounded-[3px] bg-[var(--accent-tangerine)] hover:brightness-110 text-white dark:text-[#090d11] disabled:bg-slate-200 dark:disabled:bg-[var(--bg-surface-subtle)] disabled:text-slate-600 dark:disabled:text-[var(--text-secondary)] disabled:border disabled:border-slate-300 dark:disabled:border-[var(--border-hairline)] disabled:hover:brightness-100 disabled:cursor-not-allowed text-[11px] font-mono font-bold transition flex items-center justify-center gap-1.5 cursor-pointer"
      >
        <RotateCcw className="w-3 h-3" />
        <span>Đặt lại P/B thực ({basePb.toFixed(2)}x)</span>
      </button>
    </div>
  )
}

export default SymbolValuationSimulator
