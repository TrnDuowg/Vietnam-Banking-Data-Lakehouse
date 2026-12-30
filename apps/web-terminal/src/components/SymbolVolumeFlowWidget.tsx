/**
 * @spec dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
 */
import React, { useMemo, useState } from 'react'
import { Activity } from 'lucide-react'
import type { TechnicalBarItem } from '../api'
import { computeSessionVolumeFlow } from '../utils/quantMath'

interface SymbolVolumeFlowWidgetProps {
  symbol: string
  bars: ReadonlyArray<TechnicalBarItem>
  tiled?: boolean
}

function formatVolumeCompact(volume: number): string {
  const abs = Math.abs(volume)
  const sign = volume < 0 ? '-' : ''
  if (abs >= 1e6) return `${sign}${(abs / 1e6).toFixed(2)}M`
  if (abs >= 1e3) return `${sign}${(abs / 1e3).toFixed(1)}K`
  return `${sign}${abs.toFixed(0)}`
}

export const SymbolVolumeFlowWidget: React.FC<SymbolVolumeFlowWidgetProps> = ({
  symbol,
  bars,
  tiled = false,
}) => {
  const [windowBars, setWindowBars] = useState<5 | 10 | 20>(10)

  const recentSlice = useMemo(() => {
    if (!bars || bars.length === 0) return []
    return bars.slice(-windowBars)
  }, [bars, windowBars])

  const flow = useMemo(() => computeSessionVolumeFlow(recentSlice), [recentSlice])

  const tapeRows = useMemo(() => {
    if (recentSlice.length === 0) return []
    const reversed = [...recentSlice].slice(-5).reverse()
    const maxVol = Math.max(...reversed.map((b) => (b.volume > 0 ? b.volume : 0)), 1)
    return reversed.map((b) => {
      const pctChangeVsOpen = b.open > 0 ? ((b.close - b.open) / b.open) * 100 : 0
      const depthPct = Math.max(4, Math.min(100, (b.volume / maxVol) * 100))
      const isUp = b.close >= b.open
      return {
        date: String(b.time).slice(0, 10),
        close: b.close,
        volume: b.volume,
        pctChangeVsOpen,
        depthPct,
        isUp,
      }
    })
  }, [recentSlice])

  return (
    <div
      className={
        tiled
          ? 'bg-[var(--bg-surface)] p-3 flex flex-col justify-between gap-2.5 flex-1'
          : 'workstation-pane p-3 flex flex-col justify-between gap-2.5'
      }
    >
      {/* Header & Window Switcher */}
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-100 dark:border-[var(--border-hairline)]">
        <div
          title="Dòng tiền phiên gần đây"
          className="flex items-center gap-1.5 text-[11px] font-mono font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)] whitespace-nowrap min-w-0"
        >
          <Activity className="w-3.5 h-3.5 text-[var(--bull-mint)] shrink-0" />
          <span className="truncate">Dòng tiền gần đây</span>
        </div>

        <div className="flex items-center bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)] text-[10px] font-mono shrink-0">
          {([5, 10, 20] as const).map((w) => (
            <button
              key={w}
              type="button"
              aria-pressed={windowBars === w}
              onClick={() => setWindowBars(w)}
              className={`px-1.5 py-0.5 min-h-[24px] rounded-[6px] font-semibold transition cursor-pointer ${
                windowBars === w
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              {w}P
            </button>
          ))}
        </div>
      </div>

      {!flow ? (
        <div className="py-4 text-center text-xs font-mono text-slate-500 dark:text-[var(--text-secondary)]">
          Chưa có chuỗi khối lượng khớp lệnh EOD cho {symbol}.
        </div>
      ) : (
        <>
          {/* Up vs Down Session Pressure Bar */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-[11px] font-mono">
              <span className="text-emerald-700 dark:text-[var(--bull-mint)] font-bold font-mono-tabular">
                Tăng: {flow.upSharePct.toFixed(1)}% ({flow.upSessions}p)
              </span>
              <span className="text-rose-700 dark:text-[var(--bear-coral)] font-bold font-mono-tabular">
                Giảm: {(100 - flow.upSharePct).toFixed(1)}% ({flow.downSessions}p)
              </span>
            </div>

            <div className="w-full h-2 rounded-full bg-slate-100 dark:bg-[var(--bg-canvas)] overflow-hidden flex border border-slate-200 dark:border-[var(--border-hairline)]">
              <div
                style={{ width: `${Math.max(0, Math.min(100, flow.upSharePct))}%` }}
                className="h-full bg-[var(--bull-mint)] transition-all duration-300"
              />
              <div
                style={{ width: `${Math.max(0, Math.min(100, 100 - flow.upSharePct))}%` }}
                className="h-full bg-[var(--bear-coral)] transition-all duration-300"
              />
            </div>

            <div className="grid grid-cols-3 gap-1.5 pt-1 text-[10px] font-mono">
              <div className="p-1.5 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                <div className="text-[var(--text-muted)] uppercase">KL tăng</div>
                <div className="font-bold font-mono-tabular text-emerald-700 dark:text-[var(--bull-mint)] mt-0.5">
                  {formatVolumeCompact(flow.upVolume)}
                </div>
              </div>
              <div className="p-1.5 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                <div className="text-[var(--text-muted)] uppercase">KL giảm</div>
                <div className="font-bold font-mono-tabular text-rose-700 dark:text-[var(--bear-coral)] mt-0.5">
                  {formatVolumeCompact(flow.downVolume)}
                </div>
              </div>
              <div className="p-1.5 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                <div className="text-[var(--text-muted)] uppercase">Cán cân</div>
                <div
                  className={`font-bold font-mono-tabular mt-0.5 ${
                    flow.netFlowVolume >= 0
                      ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                      : 'text-rose-700 dark:text-[var(--bear-coral)]'
                  }`}
                >
                  {flow.netFlowVolume >= 0 ? '+' : ''}
                  {formatVolumeCompact(flow.netFlowVolume)}
                </div>
              </div>
            </div>
          </div>

          {/* 5-Session Mini Volume Depth Tape (Real EOD Bars) */}
          <div className="space-y-1 pt-1.5 border-t border-slate-100 dark:border-[var(--border-hairline)]">
            <div className="flex items-center justify-between text-[10px] font-mono uppercase text-[var(--text-muted)] px-1">
              <span>Phiên</span>
              <span>Đóng cửa</span>
              <span>KL Khớp</span>
            </div>
            <div className="space-y-1">
              {tapeRows.map((row) => (
                <div
                  key={row.date}
                  className="relative flex items-center justify-between px-1.5 py-1 rounded-[6px] text-[11px] font-mono overflow-hidden bg-slate-50/70 dark:bg-[var(--bg-surface-subtle)]"
                >
                  <div
                    style={{ width: `${row.depthPct}%` }}
                    className={`absolute inset-y-0 right-0 pointer-events-none ${
                      row.isUp
                        ? 'bg-emerald-500/10 dark:bg-[var(--bull-mint-soft)]'
                        : 'bg-rose-500/10 dark:bg-[var(--bear-coral-soft)]'
                    }`}
                  />
                  <span className="relative z-10 text-slate-500 dark:text-[var(--text-secondary)]">
                    {row.date.slice(5)}
                  </span>
                  <span
                    className={`relative z-10 font-bold font-mono-tabular ${
                      row.isUp
                        ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                        : 'text-rose-700 dark:text-[var(--bear-coral)]'
                    }`}
                  >
                    {row.close.toFixed(2)} ({row.pctChangeVsOpen >= 0 ? '+' : ''}
                    {row.pctChangeVsOpen.toFixed(1)}%)
                  </span>
                  <span className="relative z-10 font-mono-tabular text-slate-800 dark:text-[var(--text-primary)] font-semibold">
                    {formatVolumeCompact(row.volume)}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="text-[10px] font-mono text-[var(--text-muted)]">
            Thống kê trực tiếp từ nến OHLCV {flow.sessionCount} phiên EOD trên Lakehouse.
          </div>
        </>
      )}
    </div>
  )
}

export default SymbolVolumeFlowWidget
