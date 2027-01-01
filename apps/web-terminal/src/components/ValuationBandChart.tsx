import React, { useMemo } from 'react'
import ReactECharts from './EChartsCanvas'
import { useQuery } from '@tanstack/react-query'
import { api, type ValuationBandResponse, isBankSymbol } from '../api'
import { queryKeys } from '../queries/queryKeys'
import { useTheme } from '../context/ThemeContext'
import { escapeHtml } from '../utils/textUtils'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'
import { ShieldAlert, Activity } from 'lucide-react'

interface ValuationBandChartProps {
  symbol: string
}

export const ValuationBandChart: React.FC<ValuationBandChartProps> = ({ symbol }) => {
  const { theme } = useTheme()
  const isDark = theme === 'dark'

  const { data, isLoading, isError, refetch } = useQuery<ValuationBandResponse>({
    queryKey: queryKeys.financials.valuationBand(symbol),
    queryFn: () => api.getValuationBand(symbol),
    enabled: isBankSymbol(symbol),
    staleTime: 5 * 60 * 1000,
  })

  const chartOptions = useMemo(() => {
    if (!data || !data.history || data.history.length === 0) return {}

    const periods = data.history.map((h) => h.period)
    const pbValues = data.history.map((h) => h.pb)
    const meanVal = data.mean_pb
    const upper1 = data.upper_1sigma
    const upper2 = data.upper_2sigma
    const lower1 = data.lower_1sigma
    const lower2 = data.lower_2sigma

    const textColor = isDark ? '#8fa09d' : '#475569'
    const gridBorder = isDark ? 'rgba(233, 243, 240, 0.08)' : '#e2e8f0'
    const tooltipBg = isDark ? '#0f151b' : '#ffffff'
    const tooltipBorder = isDark ? 'rgba(233, 243, 240, 0.14)' : '#cbd5e1'

    return {
      backgroundColor: 'transparent',
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        borderWidth: 1,
        padding: [8, 12],
        textStyle: { color: isDark ? '#e9f3f0' : '#0f172a', fontSize: 11, fontFamily: 'Fira Code, monospace' },
        formatter: (params: any) => {
          if (!Array.isArray(params) || params.length === 0) return ''
          const p = params[0]
          const idx = p.dataIndex
          const item = data.history[idx]
          return `
            <div style="font-weight: 700; margin-bottom: 4px; border-bottom: 1px solid ${gridBorder}; padding-bottom: 3px;">
              ${escapeHtml(symbol)} · Kỳ ${escapeHtml(item.period)}
            </div>
            <div style="display: flex; justify-content: space-between; gap: 16px; margin: 2px 0;">
              <span>P/B thực tế:</span>
              <span style="font-weight: 700; color: #ff8a3d;">${item.pb.toFixed(2)}x</span>
            </div>
            <div style="display: flex; justify-content: space-between; gap: 16px; margin: 2px 0;">
              <span>P/B Trung bình 5N:</span>
              <span style="color: ${textColor};">${meanVal.toFixed(2)}x</span>
            </div>
            <div style="display: flex; justify-content: space-between; gap: 16px; margin: 2px 0;">
              <span>Độ lệch vs Mean:</span>
              <span style="font-weight: 600; color: ${item.pb > meanVal ? '#ff6a5c' : '#35d49a'};">
                ${meanVal > 0 ? `${item.pb > meanVal ? '+' : ''}${(((item.pb - meanVal) / meanVal) * 100).toFixed(1)}%` : '—'}
              </span>
            </div>
            ${item.roe !== null ? `
            <div style="display: flex; justify-content: space-between; gap: 16px; margin: 2px 0;">
              <span>ROE kỳ này:</span>
              <span style="font-family: Fira Code, monospace;">${item.roe.toFixed(2)}%</span>
            </div>` : ''}
          `
        },
      },
      legend: {
        show: true,
        top: 0,
        right: 0,
        itemWidth: 12,
        itemHeight: 6,
        textStyle: { color: textColor, fontSize: 10, fontFamily: 'Fira Code, monospace' },
        data: ['P/B Thực tế', 'Mean (5N)', '+1σ', '+2σ', '-1σ', '-2σ'],
      },
      grid: {
        top: 36,
        left: 45,
        right: 25,
        bottom: 25,
      },
      xAxis: {
        type: 'category',
        data: periods,
        axisLine: { lineStyle: { color: gridBorder } },
        axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        scale: true,
        splitLine: { lineStyle: { color: gridBorder, type: 'dashed' } },
        axisLabel: {
          color: textColor,
          fontSize: 9,
          fontFamily: 'Fira Code, monospace',
          formatter: '{value}x',
        },
      },
      series: [
        {
          name: 'P/B Thực tế',
          type: 'line',
          data: pbValues,
          symbol: 'circle',
          symbolSize: 6,
          itemStyle: { color: '#ff8a3d' },
          lineStyle: { width: 2.5, color: '#ff8a3d' },
          z: 10,
        },
        {
          name: 'Mean (5N)',
          type: 'line',
          data: periods.map(() => meanVal),
          symbol: 'none',
          lineStyle: { color: isDark ? '#cbd5e1' : '#64748b', type: 'dashed', width: 1.5 },
          z: 5,
        },
        {
          name: '+1σ',
          type: 'line',
          data: periods.map(() => upper1),
          symbol: 'none',
          lineStyle: { color: '#f0b541', type: 'dotted', width: 1 },
          z: 4,
        },
        {
          name: '+2σ',
          type: 'line',
          data: periods.map(() => upper2),
          symbol: 'none',
          lineStyle: { color: '#ff6a5c', type: 'dotted', width: 1 },
          z: 3,
        },
        {
          name: '-1σ',
          type: 'line',
          data: periods.map(() => lower1),
          symbol: 'none',
          lineStyle: { color: '#35d49a', type: 'dotted', width: 1 },
          z: 4,
        },
        {
          name: '-2σ',
          type: 'line',
          data: periods.map(() => lower2),
          symbol: 'none',
          lineStyle: { color: '#38bdf8', type: 'dotted', width: 1 },
          z: 3,
        },
      ],
    }
  }, [data, isDark, symbol])

  return (
    <CockpitErrorBoundary
      widgetName="Valuation Band P/B"
      onReset={() => refetch()}
    >
      <div className="workstation-pane p-3.5 transition-colors">
        {/* Header Widget */}
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 mb-2 border-b border-slate-100 dark:border-[var(--border-hairline)]">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <h3 className="text-xs font-bold uppercase tracking-wider font-mono text-slate-900 dark:text-[var(--text-primary)]">
                Valuation Band P/B Lịch Sử 5 Năm
              </h3>
              <span className="text-[10px] font-mono font-normal px-1.5 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-500 dark:text-[var(--text-secondary)] border border-slate-200 dark:border-[var(--border-hairline)] whitespace-nowrap shrink-0">
                ±1σ / ±2σ Bands
              </span>
            </div>
            <p className="text-[10px] font-mono text-slate-500 dark:text-[var(--text-secondary)]">
              Theo dõi biên an toàn định giá P/B của {symbol} so với độ lệch chuẩn lịch sử
            </p>
          </div>

          {data && (
            <div className="flex items-center space-x-3 text-[11px] font-mono">
              <div className="text-right">
                <span className="text-[var(--text-muted)] text-[10px]">P/B Hiện tại: </span>
                <span className="font-bold text-amber-800 dark:text-[var(--accent-tangerine)] tabular-nums">
                  {data.current_pb.toFixed(2)}x
                </span>
              </div>
              <div className="text-right border-l border-slate-200 dark:border-[var(--border-hairline)] pl-3">
                <span className="text-[var(--text-muted)] text-[10px]">Vùng định giá: </span>
                <span className={`font-semibold ${
                  data.current_pb < data.lower_1sigma
                    ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                    : data.current_pb > data.upper_1sigma
                    ? 'text-rose-700 dark:text-[var(--bear-coral)]'
                    : 'text-amber-800 dark:text-[var(--accent-gold)]'
                }`}>
                  {data.current_pb < data.lower_1sigma
                    ? 'Định giá hấp dẫn (< -1σ)'
                    : data.current_pb > data.upper_1sigma
                    ? 'Định giá cao (> +1σ)'
                    : 'Hợp lý quanh Mean'}
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Chart Container */}
        {isLoading ? (
          <div className="h-64 flex items-center justify-center text-[var(--text-muted)] text-xs font-mono">
            <Activity className="w-4 h-4 animate-spin mr-2" />
            Đang nạp dải định giá từ Lakehouse...
          </div>
        ) : isError ? (
          <div className="h-64 flex flex-col items-center justify-center text-rose-500 dark:text-[var(--bear-coral)] text-xs font-mono">
            <ShieldAlert className="w-6 h-6 mb-2" />
            <span>Không thể tải dữ liệu Valuation Band</span>
            <button
              type="button"
              onClick={() => refetch()}
              className="mt-2 px-3 py-1 bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] rounded-[8px] text-xs font-bold cursor-pointer"
            >
              Thử lại
            </button>
          </div>
        ) : !data?.history || data.history.length === 0 ? (
          <div className="h-64 flex items-center justify-center text-slate-600 dark:text-[var(--text-secondary)] text-xs font-mono">
            Chưa có chuỗi P/B lịch sử cho {symbol} trong Lakehouse.
          </div>
        ) : (
          <div
            role="img"
            aria-label={`Biểu đồ dải định giá P/B lịch sử 5 năm kèm độ lệch chuẩn ±1σ và ±2σ của ${symbol}`}
            className="h-64"
          >
            <ReactECharts
              option={chartOptions}
              style={{ height: '100%', width: '100%' }}
              opts={{ renderer: 'canvas' }}
              notMerge={true}
              lazyUpdate={true}
            />
          </div>
        )}

        {/* Legend Footnote */}
        {data && (
          <div className="mt-2 pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] flex items-center justify-between text-[10px] font-mono text-[var(--text-muted)]">
            <span>Mean: {data.mean_pb.toFixed(2)}x · StdDev (σ): {data.std_pb.toFixed(2)}x</span>
            <span>+2σ: {data.upper_2sigma.toFixed(2)}x · -2σ: {data.lower_2sigma.toFixed(2)}x</span>
          </div>
        )}
      </div>
    </CockpitErrorBoundary>
  )
}
export default ValuationBandChart
