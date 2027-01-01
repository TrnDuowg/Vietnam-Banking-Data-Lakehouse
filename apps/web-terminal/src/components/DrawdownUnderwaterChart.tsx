import React, { useMemo } from 'react'
import ReactECharts from './EChartsCanvas'
import { useQuery } from '@tanstack/react-query'
import { api, type DrawdownResponse } from '../api'
import { queryKeys } from '../queries/queryKeys'
import { useTheme } from '../context/ThemeContext'
import { escapeHtml } from '../utils/textUtils'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'
import { ArrowDownRight, Activity } from 'lucide-react'

interface DrawdownUnderwaterChartProps {
  symbols: string[]
  startDate?: string
}

const PEER_COLORS = ['#ff8a3d', '#35d49a', '#f0b541', '#38bdf8', '#ff6a5c']

export const DrawdownUnderwaterChart: React.FC<DrawdownUnderwaterChartProps> = ({
  symbols,
  startDate = '2023-01-01',
}) => {
  const { theme } = useTheme()
  const isDark = theme === 'dark'

  const { data, isLoading, isError, refetch } = useQuery<DrawdownResponse>({
    queryKey: queryKeys.market.drawdown(symbols, startDate),
    queryFn: () => api.getDrawdown(symbols, startDate),
    staleTime: 5 * 60 * 1000,
    enabled: symbols.length > 0,
  })

  const chartOptions = useMemo(() => {
    if (!data || !data.data || data.data.length === 0) return {}

    const dates = data.data.map((d) => String(d.date))
    const textColor = isDark ? '#8fa09d' : '#475569'
    const gridBorder = isDark ? 'rgba(233, 243, 240, 0.08)' : '#e2e8f0'
    const tooltipBg = isDark ? '#0f151b' : '#ffffff'
    const tooltipBorder = isDark ? 'rgba(233, 243, 240, 0.14)' : '#cbd5e1'

    const series = data.symbols.map((sym, idx) => {
      const color = PEER_COLORS[idx % PEER_COLORS.length]
      const ddValues = data.data.map((d) => {
        const val = d[`${sym}_drawdown`]
        return val !== null && val !== undefined ? Number(val) : null
      })

      return {
        name: sym,
        type: 'line',
        data: ddValues,
        symbol: 'none',
        sampling: 'lttb',
        lineStyle: { width: 1.8, color },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: `${color}33` },
              { offset: 1, color: `${color}05` },
            ],
          },
        },
      }
    })

    return {
      backgroundColor: 'transparent',
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        borderWidth: 1,
        padding: [8, 12],
        textStyle: { color: isDark ? '#f8fafc' : '#0f172a', fontSize: 11, fontFamily: 'Fira Code, monospace' },
        formatter: (params: any) => {
          if (!Array.isArray(params) || params.length === 0) return ''
          const dt = params[0].name
          let html = `<div style="font-weight: 700; margin-bottom: 4px; border-bottom: 1px solid ${gridBorder}; padding-bottom: 3px;">Ngày ${escapeHtml(dt)}</div>`
          params.forEach((p: any) => {
            const val = p.value !== null && p.value !== undefined ? Number(p.value).toFixed(2) + '%' : '—'
            html += `
              <div style="display: flex; justify-content: space-between; gap: 16px; margin: 2px 0;">
                <span style="color: ${escapeHtml(p.color)}; font-weight: 600;">${escapeHtml(p.seriesName)}:</span>
                <span style="font-family: Fira Code, monospace; font-weight: 700;">${val}</span>
              </div>
            `
          })
          return html
        },
      },
      legend: {
        show: true,
        top: 0,
        right: 0,
        itemWidth: 12,
        itemHeight: 6,
        textStyle: { color: textColor, fontSize: 10, fontFamily: 'Fira Code, monospace' },
        data: data.symbols,
      },
      grid: {
        top: 32,
        left: 45,
        right: 20,
        bottom: 38,
      },
      dataZoom: [
        {
          type: 'slider',
          show: true,
          bottom: 2,
          height: 16,
          throttle: 100,
          borderColor: isDark ? 'rgba(233, 243, 240, 0.08)' : '#cbd5e1',
          backgroundColor: isDark ? '#090d11' : '#f8fafc',
          fillerColor: isDark ? 'rgba(255, 106, 92, 0.2)' : 'rgba(239, 68, 68, 0.12)',
          handleStyle: { color: '#ff6a5c', borderColor: '#dc2626' },
          textStyle: { color: isDark ? '#8fa09d' : '#64748b', fontSize: 9, fontFamily: 'Fira Code, monospace' },
        },
        {
          type: 'inside',
          throttle: 100,
        },
      ],
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: gridBorder } },
        axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'value',
        max: 0,
        splitLine: { lineStyle: { color: gridBorder, type: 'dashed' } },
        axisLabel: {
          color: textColor,
          fontSize: 9,
          fontFamily: 'Fira Code, monospace',
          formatter: '{value}%',
        },
      },
      series,
    }
  }, [data, isDark])

  return (
    <CockpitErrorBoundary
      widgetName="Underwater Drawdown"
      onReset={() => refetch()}
    >
      <div className="workstation-pane p-4">
        {/* Header Widget */}
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3 mb-2 border-b border-slate-200 dark:border-[var(--border-hairline)]">
          <div className="flex items-center space-x-2 min-w-0">
            <div className="p-1.5 rounded-[6px] bg-rose-500/10 text-rose-700 dark:text-[var(--bear-coral)] shrink-0">
              <ArrowDownRight className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">
                  Đo lường mức sụt giảm từ đỉnh (Maximum Drawdown - MDD)
                </h3>
                <span className="text-[10px] font-mono-tabular font-normal px-1.5 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-elevated)] text-slate-600 dark:text-slate-400 border border-slate-200 dark:border-[var(--border-hairline)] whitespace-nowrap shrink-0">
                  Peak-to-Trough % (Từ {startDate})
                </span>
              </div>
              <p className="text-[10px] text-[var(--text-muted)]">
                Mức giảm giá tối đa từ đỉnh gần nhất giúp đánh giá rủi ro nắm giữ cổ phiếu của từng ngân hàng
              </p>
            </div>
          </div>
        </div>

        {/* Chart Container */}
        {isLoading ? (
          <div className="h-60 flex items-center justify-center text-slate-500 text-xs font-mono-tabular">
            <Activity className="w-4 h-4 animate-spin mr-2" />
            Đang tính toán mức sụt giảm đỉnh lũy kế...
          </div>
        ) : isError || !data || data.data.length === 0 ? (
          <div className="h-60 flex items-center justify-center text-rose-500 text-xs font-mono-tabular">
            Chưa có dữ liệu sụt giảm từ đỉnh cho các mã đã chọn
          </div>
        ) : (
          <div
            role="img"
            aria-label={`Biểu đồ sụt giảm từ đỉnh Maximum Drawdown cho ${data.symbols.join(', ')}`}
            className="h-60"
          >
            <ReactECharts
              option={chartOptions}
              style={{ height: '100%', width: '100%' }}
              opts={{ renderer: 'canvas' }}
              notMerge={true}
            />
          </div>
        )}
      </div>
    </CockpitErrorBoundary>
  )
}
export default DrawdownUnderwaterChart
