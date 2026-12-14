import React from 'react'
import { useMarketBenchmarks } from '../queries/useMarketData'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'
import { Activity } from 'lucide-react'

interface BulletBenchmarkWidgetProps {
  symbol: string
  currentMetrics: {
    nim?: number | null
    roe?: number | null
    roa?: number | null
    ldr?: number | null
    equity_ratio?: number | null
    pb?: number | null
  }
}

interface MetricConfig {
  key: keyof BulletBenchmarkWidgetProps['currentMetrics']
  label: string
  unit: string
  higherIsBetter: boolean
  benchmarkKey: string
}

const BENCHMARK_METRICS: MetricConfig[] = [
  { key: 'nim', label: 'Tỷ lệ thu nhập lãi thuần (NIM)', unit: '%', higherIsBetter: true, benchmarkKey: 'nim' },
  { key: 'roe', label: 'Hiệu quả sử dụng vốn (ROE)', unit: '%', higherIsBetter: true, benchmarkKey: 'roe' },
  { key: 'roa', label: 'Tỷ suất sinh lời tài sản (ROA)', unit: '%', higherIsBetter: true, benchmarkKey: 'roa' },
  { key: 'ldr', label: 'Tỷ lệ dư nợ trên huy động (LDR)', unit: '%', higherIsBetter: false, benchmarkKey: 'ldr' },
  { key: 'equity_ratio', label: 'Tỷ lệ vốn chủ / Tổng TS', unit: '%', higherIsBetter: true, benchmarkKey: 'equity_ratio' },
]

export const BulletBenchmarkWidget: React.FC<BulletBenchmarkWidgetProps> = ({
  symbol,
  currentMetrics,
}) => {
  const { data, isLoading, isError, refetch } = useMarketBenchmarks()

  return (
    <CockpitErrorBoundary
      widgetName="Bullet Benchmark"
      onReset={() => refetch()}
    >
      <div className="workstation-pane rounded-[2px] p-3.5 transition-colors">
        {/* Header Widget */}
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 mb-3 border-b border-slate-100 dark:border-[var(--border-hairline)]">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <h3 className="text-xs font-bold uppercase tracking-wider font-mono text-slate-900 dark:text-[var(--text-primary)]">
                Tứ Phân Vị Vận Hành & An Toàn Vốn (Bullet Benchmark)
              </h3>
              <span className="text-[10px] font-mono font-normal px-1.5 py-0.5 rounded-[3px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-500 dark:text-[var(--text-secondary)] border border-slate-200 dark:border-[var(--border-hairline)] whitespace-nowrap shrink-0">
                27 Ngân Hàng
              </span>
            </div>
            <p className="text-[10px] font-mono text-slate-500 dark:text-[var(--text-secondary)]">
              Vị thế của {symbol} so với dải tứ phân vị Min - Q1 - Median - Q3 - Max toàn hệ thống
            </p>
          </div>
          <div className="text-[10px] font-mono text-[var(--text-muted)] whitespace-nowrap shrink-0">
            IQR QUARTILE
          </div>
        </div>

        {/* Bullet Rows */}
        {isLoading ? (
          <div className="h-48 flex items-center justify-center text-[var(--text-muted)] text-xs font-mono">
            <Activity className="w-4 h-4 animate-spin mr-2" />
            Đang tải dữ liệu phân vị ngành...
          </div>
        ) : isError || !data ? (
          <div className="py-6 text-center text-xs text-rose-500 font-mono">
            Không thể tải bản đồ phân vị ngành
          </div>
        ) : (
          <div className="space-y-4">
            {BENCHMARK_METRICS.map((m) => {
              const b = data.metrics[m.benchmarkKey]
              const rawVal = currentMetrics[m.key]
              if (
                !b ||
                rawVal === undefined ||
                rawVal === null ||
                typeof rawVal !== 'number' ||
                !Number.isFinite(rawVal)
              ) {
                return null
              }

              const val = rawVal
              const range = Math.max(0.01, b.max - b.min)
              // Percent positions
              const q1Pct = Math.max(0, Math.min(100, ((b.q1 - b.min) / range) * 100))
              const medianPct = Math.max(0, Math.min(100, ((b.median - b.min) / range) * 100))
              const q3Pct = Math.max(0, Math.min(100, ((b.q3 - b.min) / range) * 100))
              const valPct = Math.max(0, Math.min(100, ((val - b.min) / range) * 100))

              const isOutperforming = m.higherIsBetter ? val >= b.median : val <= b.median
              const isTopQuartile = m.higherIsBetter ? val >= b.q3 : val <= b.q1

              return (
                <div key={m.key} className="space-y-1">
                  <div className="flex items-center justify-between text-[11px] font-mono">
                    <span className="text-slate-700 dark:text-slate-300 font-medium">
                      {m.label}
                    </span>
                    <div className="flex items-center space-x-2">
                      <span className="font-bold text-slate-900 dark:text-slate-100 tabular-nums">
                        {val.toFixed(2)}{m.unit}
                      </span>
                      <span className={`text-[10px] px-1.5 py-0.5 rounded-[3px] font-semibold whitespace-nowrap ${
                        isTopQuartile
                          ? 'bg-emerald-500/10 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)] border border-emerald-500/20'
                          : isOutperforming
                          ? 'bg-sky-500/10 text-sky-700 dark:text-sky-400 border border-sky-500/20'
                          : 'bg-amber-500/10 dark:bg-[var(--accent-gold-soft)] text-amber-800 dark:text-[var(--accent-gold)] border border-amber-500/20'
                      }`}>
                        {m.higherIsBetter
                          ? isTopQuartile
                            ? 'Top 25% đầu ngành'
                            : isOutperforming
                            ? 'Trên trung vị ngành'
                            : 'Dưới trung vị ngành'
                          : isTopQuartile
                          ? 'Thanh khoản dồi dào (Q1)'
                          : isOutperforming
                          ? 'Thấp hơn trung vị (Tốt)'
                          : 'Cao hơn trung vị (Cần theo dõi)'}
                      </span>
                    </div>
                  </div>

                  {/* Bullet Bar Graphic */}
                  <div className="relative h-4 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-canvas)] overflow-hidden flex">
                    {/* Q1 zone */}
                    <div
                      style={{ width: `${q1Pct}%` }}
                      className="h-full bg-slate-200/80 dark:bg-[var(--bg-surface-subtle)]"
                      title={`Min - Q1: ${b.min.toFixed(2)} - ${b.q1.toFixed(2)}`}
                    />
                    {/* Q1 - Q3 zone (Interquartile Range) */}
                    <div
                      style={{ width: `${q3Pct - q1Pct}%` }}
                      className="h-full bg-slate-300/80 dark:bg-[var(--bg-elevated)]"
                      title={`Q1 - Q3: ${b.q1.toFixed(2)} - ${b.q3.toFixed(2)}`}
                    />
                    {/* Q3 - Max zone */}
                    <div
                      style={{ width: `${100 - q3Pct}%` }}
                      className="h-full bg-slate-200/50 dark:bg-[var(--bg-surface-subtle)]/70"
                      title={`Q3 - Max: ${b.q3.toFixed(2)} - ${b.max.toFixed(2)}`}
                    />

                    {/* Median target line */}
                    <div
                      style={{ left: `${medianPct}%` }}
                      className="absolute top-0 bottom-0 w-0.5 bg-slate-600 dark:bg-slate-300 z-10"
                      title={`Trung vị ngành (Median): ${b.median.toFixed(2)}${m.unit}`}
                    />

                    {/* Value Marker indicator */}
                    <div
                      style={{ left: `calc(${valPct}% - 4px)` }}
                      className="absolute top-0.5 bottom-0.5 w-2 rounded-[2px] bg-[var(--accent-tangerine)] z-20 ring-1 ring-white dark:ring-[var(--bg-canvas)]"
                      title={`${symbol}: ${val.toFixed(2)}${m.unit}`}
                    />
                  </div>

                  {/* Range footnote */}
                  <div className="flex justify-between text-[9px] font-mono text-[var(--text-muted)] pt-0.5">
                    <span>Min: {b.min.toFixed(2)}{m.unit}</span>
                    <span>Median: {b.median.toFixed(2)}{m.unit}</span>
                    <span>Max: {b.max.toFixed(2)}{m.unit}</span>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </CockpitErrorBoundary>
  )
}
export default BulletBenchmarkWidget
