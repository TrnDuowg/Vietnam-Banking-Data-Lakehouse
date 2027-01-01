import React, { useMemo, useState } from 'react'
import ReactECharts from '../EChartsCanvas'
import { Compass, Network, RotateCcw, ArrowLeftRight } from 'lucide-react'
import { useTaCrossStock } from '../../queries/useTaLab'
import { useTheme } from '../../context/ThemeContext'
import { isBankSymbol } from '../../api'
import { ChartSkeleton } from '../CockpitSkeleton'
import { escapeHtml } from '../../utils/textUtils'
import { formatPct } from './taLabShared'

interface TaIntermarketPanelProps {
  activeSymbol: string
  timeframe: string
  onSelectSymbol: (symbol: string) => void
}

const QUADRANT_COLORS: Record<string, string> = {
  LEADING: '#059669',
  WEAKENING: '#d97706',
  LAGGING: '#dc2626',
  IMPROVING: '#0284c7',
}

const BIG4_LEADERS = ['ALL', 'VCB', 'BID', 'CTG'] as const

export const TaIntermarketPanel: React.FC<TaIntermarketPanelProps> = ({
  activeSymbol,
  timeframe,
  onSelectSymbol,
}) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'
  const [leaderFilter, setLeaderFilter] = useState<string>('ALL')
  const { data, isLoading, isError, error, refetch } = useTaCrossStock(
    timeframe,
    leaderFilter === 'ALL' ? undefined : leaderFilter
  )

  const rrgOption = useMemo(() => {
    if (!data || data.rrg.length === 0) return null

    const xs = data.rrg.map((r) => r.rs_ratio)
    const ys = data.rrg.map((r) => r.rs_momentum)
    const maxDevX = Math.max(1.5, ...xs.map((x) => Math.abs(x - 100)))
    const maxDevY = Math.max(1.5, ...ys.map((y) => Math.abs(y - 100)))
    const spanX = Number((maxDevX * 1.25).toFixed(1))
    const spanY = Number((maxDevY * 1.25).toFixed(1))
    const minX = Number((100 - spanX).toFixed(1))
    const maxX = Number((100 + spanX).toFixed(1))
    const minY = Number((100 - spanY).toFixed(1))
    const maxY = Number((100 + spanY).toFixed(1))

    const scatterPoints = data.rrg.map((item) => {
      const qKey = item.quadrant.toUpperCase()
      const color = QUADRANT_COLORS[qKey] ?? '#64748b'
      const isFocused = item.symbol === activeSymbol
      return {
        value: [item.rs_ratio, item.rs_momentum],
        name: item.symbol,
        symbolName: item.symbol,
        quadrant: qKey,
        rel20d: item.relative_return_20d,
        symbolSize: isFocused ? 16 : 10,
        itemStyle: {
          color,
          borderColor: isFocused ? (isLight ? '#0f172a' : '#f8fafc') : 'transparent',
          borderWidth: isFocused ? 2.5 : 0,
        },
        label: {
          show: true,
          formatter: item.symbol,
          position: 'top',
          fontFamily: 'Fira Code, monospace',
          fontSize: isFocused ? 11 : 9,
          fontWeight: isFocused ? 'bold' : 'normal',
          color: isLight ? '#0f172a' : '#e2e8f0',
        },
      }
    })

    const activeItem = data.rrg.find((r) => r.symbol === activeSymbol)
    const trailSeries =
      activeItem && activeItem.trail && activeItem.trail.length > 1
        ? [
            {
              name: `${activeItem.symbol} Trail`,
              type: 'line',
              data: activeItem.trail.map((pt) => [pt.rs_ratio, pt.rs_momentum]),
              showSymbol: true,
              symbolSize: 4,
              lineStyle: { width: 1.8, type: 'dotted', color: '#ea580c' },
              itemStyle: { color: '#ea580c' },
              silent: true,
            },
          ]
        : []

    return {
      backgroundColor: 'transparent',
      grid: { left: 50, right: 24, top: 28, bottom: 36 },
      tooltip: {
        trigger: 'item',
        backgroundColor: isLight ? 'rgba(255,255,255,0.97)' : 'rgba(15,21,27,0.97)',
        borderColor: isLight ? '#cbd5e1' : 'rgba(233,243,240,0.14)',
        textStyle: {
          color: isLight ? '#0f172a' : '#e2e8f0',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
        },
        formatter: (params: unknown) => {
          const p = params as {
            data?: {
              symbolName?: string
              quadrant?: string
              rel20d?: number
              value?: [number, number]
            }
          }
          const d = p?.data
          if (!d || !d.value) return ''
          return `<div><strong>${escapeHtml(d.symbolName)}</strong> (${escapeHtml(d.quadrant)})<br/>RS-Ratio: ${d.value[0].toFixed(2)}<br/>RS-Momentum: ${d.value[1].toFixed(2)}<br/>Rel 20D: ${(Number(d.rel20d ?? 0) * 100).toFixed(2)}%</div>`
        },
      },
      xAxis: {
        type: 'value',
        name: 'JdK RS-Ratio',
        nameLocation: 'middle',
        nameGap: 22,
        min: minX,
        max: maxX,
        axisLabel: {
          color: isLight ? '#64748b' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 10,
        },
        splitLine: { lineStyle: { color: isLight ? '#e2e8f0' : 'rgba(233,243,240,0.06)' } },
      },
      yAxis: {
        type: 'value',
        name: 'RS-Mom',
        min: minY,
        max: maxY,
        axisLabel: {
          color: isLight ? '#64748b' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 10,
        },
        splitLine: { lineStyle: { color: isLight ? '#e2e8f0' : 'rgba(233,243,240,0.06)' } },
      },
      series: [
        ...trailSeries,
        {
          name: '27 Ngân hàng',
          type: 'scatter',
          data: scatterPoints,
          labelLayout: { hideOverlap: true },
          markLine: {
            silent: true,
            symbol: 'none',
            label: { show: false },
            lineStyle: { color: isLight ? '#64748b' : '#94a3b8', type: 'dashed', width: 1.2 },
            data: [{ xAxis: 100 }, { yAxis: 100 }],
          },
        },
      ],
    }
  }, [data, activeSymbol, isLight])

  if (isLoading) {
    return (
      <ChartSkeleton
        heightClass="h-[420px]"
        label="Đang nạp bản đồ xoay vòng JdK RRG 27 ngân hàng & ma trận Lead-Lag..."
      />
    )
  }

  if (isError || !data) {
    return (
      <div className="workstation-pane p-6 text-center space-y-2">
        <div className="text-xs font-bold text-rose-700 dark:text-[var(--bear-coral)]">
          Không thể tải phân tích liên cổ phiếu ({timeframe})
        </div>
        <p className="text-[11px] text-[var(--text-muted)]">
          {error instanceof Error ? error.message : 'Vui lòng kiểm tra kết nối FastAPI.'}
        </p>
        <button
          type="button"
          onClick={() => refetch()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold rounded-[8px] bg-[var(--accent-tangerine)] text-white cursor-pointer"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          Thử lại
        </button>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      {/* Row 1: JdK RRG 4-Quadrant (2:1 Cockpit Ratio) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <div className="lg:col-span-8 workstation-pane p-3">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 mb-2 border-b border-[var(--border-hairline)]">
            <div
              className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]"
              title="Biểu đồ xoay vòng sức mạnh tương đối JdK RRG (RS-Ratio và RS-Momentum)"
            >
              <Compass className="w-4 h-4 text-[var(--accent-tangerine)]" />
              Chu Kỳ Sức Mạnh Ngành ({data.rrg.length} Ngân Hàng · {data.timeframe})
            </div>
            <div className="flex items-center gap-2 text-[10px] font-mono">
              <span className="text-emerald-700 dark:text-[var(--bull-mint)]" title="Leading: Mạnh hơn ngành và đang tăng tốc">● Dẫn dắt</span>
              <span className="text-amber-700 dark:text-[var(--warn-amber)]" title="Weakening: Vẫn mạnh nhưng đang chững lại">● Yếu dần</span>
              <span className="text-rose-700 dark:text-[var(--bear-coral)]" title="Lagging: Yếu hơn ngành và còn giảm">● Tụt hậu</span>
              <span className="text-sky-600 dark:text-sky-400" title="Improving: Đang hồi phục đà tăng">● Hồi phục</span>
            </div>
          </div>

          {rrgOption && (
            <ReactECharts
              option={rrgOption}
              style={{ height: '340px', width: '100%' }}
              onEvents={{
                click: (params: unknown) => {
                  const p = params as { data?: { symbolName?: string } }
                  const sym = p?.data?.symbolName
                  if (sym && isBankSymbol(sym)) onSelectSymbol(sym)
                },
              }}
              notMerge
            />
          )}
        </div>

        {/* Quadrant Summary List */}
        <div className="lg:col-span-4 workstation-pane p-3 flex flex-col">
          <div className="text-xs font-bold uppercase tracking-wider text-[var(--text-primary)] pb-2 mb-2 border-b border-[var(--border-hairline)]">
            Vị Thế 27 Ngân Hàng (Bấm để xem)
          </div>
          <div className="max-h-[340px] overflow-y-auto divide-y divide-[var(--border-hairline)]">
            {data.rrg.map((item) => {
              const qKey = item.quadrant.toUpperCase()
              const active = item.symbol === activeSymbol
              return (
                <button
                  key={item.symbol}
                  type="button"
                  onClick={() => onSelectSymbol(item.symbol)}
                  className={`w-full py-1.5 px-2 flex items-center justify-between text-xs cursor-pointer transition ${
                    active ? 'bg-[var(--accent-tangerine-soft)] font-bold' : 'hover:bg-[var(--bg-hover)]'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-[var(--text-primary)]">{item.symbol}</span>
                    <span
                      className="text-[10px] font-mono px-1 rounded-[6px]"
                      style={{ color: QUADRANT_COLORS[qKey] ?? '#64748b' }}
                    >
                      {qKey}
                    </span>
                  </div>
                  <div className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                    {item.rs_ratio.toFixed(1)} / {item.rs_momentum.toFixed(1)}
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      </div>

      {/* Row 2: Big-4 Lead-Lag Table + Pair Ratio Bollinger Spreads */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        {/* Big-4 Lead-Lag */}
        <div className="lg:col-span-7 workstation-pane overflow-hidden">
          <div className="p-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] flex flex-wrap items-center justify-between gap-2">
            <div
              className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]"
              title="Kiểm định Granger Lead-Lag: kiểm tra xem biến động của nhóm Big-4 có đi trước các ngân hàng khác hay không"
            >
              <Network className="w-4 h-4 text-sky-500" />
              Cổ Phiếu Dẫn Sóng Big-4 (Lead-Lag)
            </div>
            <div className="flex items-center gap-1 text-[11px]">
              {BIG4_LEADERS.map((l) => (
                <button
                  key={l}
                  type="button"
                  onClick={() => setLeaderFilter(l)}
                  className={`px-2 py-0.5 rounded-[6px] font-mono cursor-pointer transition ${
                    leaderFilter === l
                      ? 'bg-[var(--accent-tangerine)] text-white font-bold'
                      : 'border border-[var(--border-hairline)] text-[var(--text-secondary)]'
                  }`}
                >
                  {l === 'ALL' ? 'Tất cả Big-4' : l}
                </button>
              ))}
            </div>
          </div>

          <div className="max-h-[300px] overflow-auto">
            <table className="w-full text-xs border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)] text-[10px] uppercase text-[var(--text-muted)]">
                <tr>
                  <th className="py-2 px-3 text-left">Dẫn Dắt → Theo Sau</th>
                  <th className="py-2 px-2 text-right">Độ Trễ k</th>
                  <th className="py-2 px-2 text-right">Tương Quan</th>
                  <th className="py-2 px-2 text-right">Beta Dự Báo</th>
                  <th className="py-2 px-2 text-right">t-stat</th>
                  <th className="py-2 px-3 text-right">Số Nến</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)]">
                {data.lead_lag.slice(0, 30).map((ll) => (
                  <tr key={`${ll.leader}-${ll.follower}-${ll.lag}`} className="h-[36px] hover:bg-[var(--bg-hover)]">
                    <td className="py-1.5 px-3 text-left font-mono">
                      <strong className="text-[var(--accent-tangerine)]">{ll.leader}</strong>
                      <span className="mx-1 text-[var(--text-muted)]">→</span>
                      <button
                        type="button"
                        onClick={() => onSelectSymbol(ll.follower)}
                        className="font-bold hover:underline cursor-pointer text-[var(--text-primary)]"
                      >
                        {ll.follower}
                      </button>
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">k={ll.lag}</td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">{ll.correlation.toFixed(3)}</td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">{ll.predictive_beta.toFixed(3)}</td>
                    <td
                      className={`py-1.5 px-2 text-right font-mono-tabular font-bold ${
                        Math.abs(ll.t_stat) >= 2.0
                          ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                          : 'text-[var(--text-muted)]'
                      }`}
                    >
                      {ll.t_stat.toFixed(2)}
                    </td>
                    <td className="py-1.5 px-3 text-right font-mono-tabular text-[var(--text-muted)]">{ll.n_obs}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Pair Spreads Mean Reversion */}
        <div className="lg:col-span-5 workstation-pane overflow-hidden">
          <div className="p-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
            <ArrowLeftRight className="w-4 h-4 text-emerald-600" />
            Giao Dịch Cặp Ngân Hàng (Log-Ratio Z-Score)
          </div>

          <div className="max-h-[300px] overflow-auto">
            <table className="w-full text-xs border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)] text-[10px] uppercase text-[var(--text-muted)]">
                <tr>
                  <th className="py-2 px-3 text-left">Cặp A / B</th>
                  <th className="py-2 px-2 text-right">Corr</th>
                  <th className="py-2 px-2 text-right">Z-Score</th>
                  <th className="py-2 px-2 text-center">Vị Thế</th>
                  <th className="py-2 px-3 text-right">Hit 5D</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)]">
                {data.pair_spreads.map((pair) => {
                  const extreme = Math.abs(pair.current_zscore) >= 2.0
                  return (
                    <tr key={`${pair.symbol_a}-${pair.symbol_b}`} className="h-[36px] hover:bg-[var(--bg-hover)]">
                      <td className="py-1.5 px-3 text-left font-mono font-bold">
                        {pair.symbol_a} / {pair.symbol_b}
                      </td>
                      <td className="py-1.5 px-2 text-right font-mono-tabular">{pair.correlation.toFixed(2)}</td>
                      <td
                        className={`py-1.5 px-2 text-right font-mono-tabular font-bold ${
                          extreme
                            ? 'text-[var(--accent-tangerine)]'
                            : 'text-[var(--text-primary)]'
                        }`}
                      >
                        {pair.current_zscore.toFixed(2)}
                      </td>
                      <td className="py-1.5 px-2 text-center font-mono text-[10px]">
                        <span className="px-1.5 py-0.5 rounded-[6px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
                          {pair.signal_direction}
                        </span>
                      </td>
                      <td className="py-1.5 px-3 text-right font-mono-tabular">
                        {formatPct(pair.mean_reversion_hit_rate_5d)}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  )
}
