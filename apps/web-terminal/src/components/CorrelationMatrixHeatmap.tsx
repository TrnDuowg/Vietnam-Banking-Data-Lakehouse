import React, { useMemo } from 'react'
import ReactECharts from './EChartsCanvas'
import { useQuery } from '@tanstack/react-query'
import { api, type CorrelationMatrixResponse } from '../api'
import { queryKeys } from '../queries/queryKeys'
import { useTheme } from '../context/ThemeContext'
import { escapeHtml } from '../utils/textUtils'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'
import { Grid, Activity } from 'lucide-react'

interface CorrelationMatrixHeatmapProps {
  symbols: string[]
  startDate?: string
}

export const CorrelationMatrixHeatmap: React.FC<CorrelationMatrixHeatmapProps> = ({
  symbols,
  startDate = '2023-01-01',
}) => {
  const { theme } = useTheme()
  const isDark = theme === 'dark'

  const { data, isLoading, isError, refetch } = useQuery<CorrelationMatrixResponse>({
    queryKey: queryKeys.market.correlationMatrix(symbols, startDate),
    queryFn: () => api.getCorrelationMatrix(symbols.length >= 2 ? symbols : undefined, startDate),
    staleTime: 10 * 60 * 1000,
  })

  const chartOptions = useMemo(() => {
    if (!data || !data.symbols || data.symbols.length === 0 || !data.matrix) return {}

    const syms = data.symbols
    const matrix = data.matrix

    // Transform into [x, y, value] format for ECharts heatmap
    const heatmapData: [number, number, number][] = []
    matrix.forEach((row, i) => {
      row.forEach((val, j) => {
        heatmapData.push([j, i, val])
      })
    })

    const textColor = isDark ? '#8fa09d' : '#475569'
    const gridBorder = isDark ? 'rgba(233, 243, 240, 0.08)' : '#e2e8f0'
    const tooltipBg = isDark ? '#0f151b' : '#ffffff'
    const tooltipBorder = isDark ? 'rgba(233, 243, 240, 0.14)' : '#cbd5e1'

    return {
      backgroundColor: 'transparent',
      animation: false,
      tooltip: {
        position: 'top',
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        borderWidth: 1,
        padding: [6, 10],
        textStyle: { color: isDark ? '#e9f3f0' : '#0f172a', fontSize: 11, fontFamily: 'Fira Code, monospace' },
        formatter: (params: any) => {
          const [x, y, val] = params.data
          const s1 = syms[y]
          const s2 = syms[x]
          return `
            <div style="font-weight: 700; margin-bottom: 2px;">Tương quan: ${escapeHtml(s1)} × ${escapeHtml(s2)}</div>
            <div style="font-family: 'Fira Code', monospace; font-size: 13px; font-weight: 700; color: #ff8a3d;">
              r = ${Number(val).toFixed(2)}
            </div>
          `
        },
      },
      grid: {
        top: 25,
        bottom: 25,
        left: 45,
        right: 45,
      },
      xAxis: {
        type: 'category',
        data: syms,
        splitArea: { show: true },
        axisLabel: { color: textColor, fontSize: 10, fontFamily: 'Fira Code, monospace', fontWeight: 600 },
        axisLine: { lineStyle: { color: gridBorder } },
        axisTick: { show: false },
      },
      yAxis: {
        type: 'category',
        data: syms,
        splitArea: { show: true },
        axisLabel: { color: textColor, fontSize: 10, fontFamily: 'Fira Code, monospace', fontWeight: 600 },
        axisLine: { lineStyle: { color: gridBorder } },
        axisTick: { show: false },
      },
      visualMap: {
        min: -0.2,
        max: 1.0,
        calculable: false,
        orient: 'horizontal',
        left: 'center',
        bottom: 'bottom',
        show: false,
        inRange: {
          color: isDark
            ? ['#131b22', '#1d2d35', '#2a5a68', '#9e5321', '#ff8a3d']
            : ['#fee2e2', '#f1f5f9', '#fed7aa', '#fb923c', '#ea580c'],
        },
      },
      series: [
        {
          name: 'Hệ số tương quan',
          type: 'heatmap',
          data: heatmapData,
          label: {
            show: true,
            fontSize: 10,
            fontFamily: 'Fira Code, monospace',
            fontWeight: 600,
            color: isDark ? '#e9f3f0' : '#0f172a',
            formatter: (p: any) => Number(p.data[2]).toFixed(2),
          },
          emphasis: {
            itemStyle: {
              shadowBlur: 10,
              shadowColor: 'rgba(0, 0, 0, 0.5)',
            },
          },
        },
      ],
    }
  }, [data, isDark])

  return (
    <CockpitErrorBoundary
      widgetName="Correlation Heatmap"
      onReset={() => refetch()}
    >
      <div className="workstation-pane p-4">
        {/* Header Widget */}
        <div className="flex items-center justify-between pb-3 mb-2 border-b border-slate-200 dark:border-[var(--border-hairline)]">
          <div className="flex items-center space-x-2">
            <div className="p-1.5 rounded-[6px] bg-amber-500/10 text-amber-800 dark:text-[var(--accent-tangerine)]">
              <Grid className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                <span>Ma trận tương quan biến động giá (Pearson r)</span>
                <span className="text-[10px] font-mono-tabular font-normal px-1.5 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-elevated)] text-slate-600 dark:text-slate-400 border border-slate-200 dark:border-[var(--border-hairline)]">
                  Pearson r
                </span>
              </h3>
              <p className="text-[10px] text-[var(--text-muted)]">
                Hệ số tương quan lợi suất ngày thể hiện mức độ biến động đồng pha giữa các cổ phiếu ngân hàng
              </p>
            </div>
          </div>
        </div>

        {/* Heatmap Container */}
        {isLoading ? (
          <div className="h-60 flex items-center justify-center text-slate-500 text-xs font-mono-tabular">
            <Activity className="w-4 h-4 animate-spin mr-2" />
            Đang tính toán ma trận tương quan Pearson...
          </div>
        ) : isError || !data || data.symbols.length === 0 ? (
          <div className="h-60 flex items-center justify-center text-rose-500 text-xs font-mono-tabular">
            Chưa có dữ liệu ma trận tương quan
          </div>
        ) : (
          <div
            role="img"
            aria-label={`Ma trận tương quan lợi suất Pearson r giữa ${data.symbols.join(', ')}`}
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
export default CorrelationMatrixHeatmap
