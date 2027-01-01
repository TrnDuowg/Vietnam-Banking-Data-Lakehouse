import React, { useState, useMemo } from 'react'
import ReactECharts from './EChartsCanvas'
import { useQuery } from '@tanstack/react-query'
import { api, type IncomeBreakdownResponse, isBankSymbol } from '../api'
import { queryKeys } from '../queries/queryKeys'
import { useTheme } from '../context/ThemeContext'
import { escapeHtml } from '../utils/textUtils'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'
import { BarChart3, PieChart, Landmark, Activity } from 'lucide-react'

interface IncomeComboBreakdownChartProps {
  symbol: string
}

type VisualTab = 'combo' | 'stacked' | 'ldr'

export const IncomeComboBreakdownChart: React.FC<IncomeComboBreakdownChartProps> = ({ symbol }) => {
  const { theme } = useTheme()
  const isDark = theme === 'dark'
  const [activeTab, setActiveTab] = useState<VisualTab>('combo')

  const { data, isLoading, isError, refetch } = useQuery<IncomeBreakdownResponse>({
    queryKey: queryKeys.financials.incomeBreakdown(symbol),
    queryFn: () => api.getIncomeBreakdown(symbol),
    enabled: isBankSymbol(symbol),
    staleTime: 5 * 60 * 1000,
  })

  const chartOptions = useMemo(() => {
    if (!data || !data.data || data.data.length === 0) return {}

    const periods = data.data.map((d) => d.period)
    const textColor = isDark ? '#8fa09d' : '#475569'
    const gridBorder = isDark ? 'rgba(233, 243, 240, 0.08)' : '#e2e8f0'
    const tooltipBg = isDark ? '#0f151b' : '#ffffff'
    const tooltipBorder = isDark ? 'rgba(233, 243, 240, 0.14)' : '#cbd5e1'

    if (activeTab === 'combo') {
      // Combo Chart: NII (Bar) + Net Profit (Bar) + ROE (Line right axis)
      const niiVals = data.data.map((d) => d.nii)
      const npVals = data.data.map((d) => d.net_profit)
      const roeVals = data.data.map((d) => d.roe)

      return {
        backgroundColor: 'transparent',
        animation: false,
        tooltip: {
          trigger: 'axis',
          backgroundColor: tooltipBg,
          borderColor: tooltipBorder,
          borderWidth: 1,
          padding: [8, 12],
          textStyle: { color: isDark ? '#f2f5f4' : '#090d11', fontSize: 11, fontFamily: 'Fira Code, monospace' },
          formatter: (params: any) => {
            if (!Array.isArray(params) || params.length === 0) return ''
            const dt = params[0].name
            let html = `<div style="font-weight: 700; margin-bottom: 4px; border-bottom: 1px solid ${gridBorder}; padding-bottom: 3px; font-family: IBM Plex Sans, sans-serif;">Kỳ ${escapeHtml(dt)} · ${escapeHtml(symbol)}</div>`
            params.forEach((p: any) => {
              const isRoe = p.seriesName.includes('ROE')
              const hasVal = typeof p.value === 'number' && Number.isFinite(p.value)
              const valStr = hasVal
                ? (isRoe ? `${p.value.toFixed(2)}%` : `${p.value.toLocaleString('vi-VN')} tỷ`)
                : '—'
              html += `
                <div style="display: flex; justify-content: space-between; gap: 16px; margin: 2px 0;">
                  <span style="color: ${p.color}; font-weight: 600;">${p.seriesName}:</span>
                  <span style="font-family: Fira Code, monospace; font-weight: 700;">${valStr}</span>
                </div>
              `
            })
            return html
          },
        },
        legend: {
          show: true,
          top: 0,
          left: 'center',
          itemWidth: 12,
          itemHeight: 6,
          itemGap: 14,
          textStyle: { color: textColor, fontSize: 10, fontFamily: 'Fira Code, monospace' },
          data: ['Thu nhập lãi thuần (NII)', 'Lợi nhuận sau thuế (LNST)', 'Tỷ suất ROE (%)'],
        },
        grid: { top: 52, left: 60, right: 50, bottom: 25 },
        xAxis: {
          type: 'category',
          data: periods,
          axisLine: { lineStyle: { color: gridBorder } },
          axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
          axisTick: { show: false },
        },
        yAxis: [
          {
            type: 'value',
            name: 'Tỷ VNĐ',
            nameGap: 10,
            nameTextStyle: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
            splitLine: { lineStyle: { color: gridBorder, type: 'dashed' } },
            axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
          },
          {
            type: 'value',
            name: 'ROE (%)',
            nameGap: 10,
            nameTextStyle: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
            splitLine: { show: false },
            axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace', formatter: '{value}%' },
          },
        ],
        series: [
          {
            name: 'Thu nhập lãi thuần (NII)',
            type: 'bar',
            data: niiVals,
            itemStyle: { color: '#ff8a3d', borderRadius: [2, 2, 0, 0] },
          },
          {
            name: 'Lợi nhuận sau thuế (LNST)',
            type: 'bar',
            data: npVals,
            itemStyle: { color: '#35d49a', borderRadius: [2, 2, 0, 0] },
          },
          {
            name: 'Tỷ suất ROE (%)',
            type: 'line',
            yAxisIndex: 1,
            data: roeVals,
            symbol: 'circle',
            symbolSize: 6,
            itemStyle: { color: '#f0b541' },
            lineStyle: { width: 2, color: '#f0b541' },
          },
        ],
      }
    }

    if (activeTab === 'stacked') {
      // 100% Stacked Bar: NII vs Fee vs Other
      const niiShares: number[] = []
      const feeShares: number[] = []
      const otherShares: number[] = []

      data.data.forEach((d) => {
        const grossTotal = Math.max(1, Math.abs(d.nii) + Math.abs(d.fee_income) + Math.abs(d.other_income))
        niiShares.push(Number(((d.nii / grossTotal) * 100).toFixed(1)))
        feeShares.push(Number(((d.fee_income / grossTotal) * 100).toFixed(1)))
        otherShares.push(Number(((d.other_income / grossTotal) * 100).toFixed(1)))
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
          textStyle: { color: isDark ? '#f2f5f4' : '#090d11', fontSize: 11, fontFamily: 'Fira Code, monospace' },
        },
        legend: {
          show: true,
          top: 0,
          left: 'center',
          itemWidth: 12,
          itemHeight: 6,
          itemGap: 14,
          textStyle: { color: textColor, fontSize: 10, fontFamily: 'Fira Code, monospace' },
          data: ['Thu nhập lãi (NII)', 'Thu phí dịch vụ', 'Thu nhập khác'],
        },
        grid: { top: 48, left: 45, right: 20, bottom: 25 },
        xAxis: {
          type: 'category',
          data: periods,
          axisLine: { lineStyle: { color: gridBorder } },
          axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
          axisTick: { show: false },
        },
        yAxis: {
          type: 'value',
          name: 'Tỷ trọng %',
          nameGap: 10,
          nameTextStyle: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
          max: 100,
          splitLine: { lineStyle: { color: gridBorder, type: 'dashed' } },
          axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace', formatter: '{value}%' },
        },
        series: [
          {
            name: 'Thu nhập lãi (NII)',
            type: 'bar',
            stack: 'total',
            data: niiShares,
            itemStyle: { color: '#ff8a3d' },
          },
          {
            name: 'Thu phí dịch vụ',
            type: 'bar',
            stack: 'total',
            data: feeShares,
            itemStyle: { color: '#35d49a' },
          },
          {
            name: 'Thu nhập khác',
            type: 'bar',
            stack: 'total',
            data: otherShares,
            itemStyle: { color: '#f0b541' },
          },
        ],
      }
    }

    // Tab LDR: Loans vs Deposits + LDR % line
    const loanVals = data.data.map((d) => d.loans)
    const depVals = data.data.map((d) => d.deposits)
    const ldrVals = data.data.map((d) => d.ldr)

    return {
      backgroundColor: 'transparent',
      animation: false,
      tooltip: {
        trigger: 'axis',
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        borderWidth: 1,
        padding: [8, 12],
        textStyle: { color: isDark ? '#f2f5f4' : '#090d11', fontSize: 11, fontFamily: 'Fira Code, monospace' },
      },
      legend: {
        show: true,
        top: 0,
        left: 'center',
        itemWidth: 12,
        itemHeight: 6,
        itemGap: 14,
        textStyle: { color: textColor, fontSize: 10, fontFamily: 'Fira Code, monospace' },
        data: ['Dư nợ cho vay', 'Tiền gửi khách hàng', 'Tỷ lệ LDR (%)'],
      },
      grid: { top: 52, left: 60, right: 50, bottom: 25 },
      xAxis: {
        type: 'category',
        data: periods,
        axisLine: { lineStyle: { color: gridBorder } },
        axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
        axisTick: { show: false },
      },
      yAxis: [
        {
          type: 'value',
          name: 'Tỷ VNĐ',
          nameGap: 10,
          nameTextStyle: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
          splitLine: { lineStyle: { color: gridBorder, type: 'dashed' } },
          axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
        },
        {
          type: 'value',
          name: 'LDR (%)',
          nameGap: 10,
          nameTextStyle: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace' },
          splitLine: { show: false },
          axisLabel: { color: textColor, fontSize: 9, fontFamily: 'Fira Code, monospace', formatter: '{value}%' },
        },
      ],
      series: [
        {
          name: 'Dư nợ cho vay',
          type: 'bar',
          data: loanVals,
          itemStyle: { color: '#38bdf8', borderRadius: [2, 2, 0, 0] },
        },
        {
          name: 'Tiền gửi khách hàng',
          type: 'bar',
          data: depVals,
          itemStyle: { color: '#35d49a', borderRadius: [2, 2, 0, 0] },
        },
        {
          name: 'Tỷ lệ LDR (%)',
          type: 'line',
          yAxisIndex: 1,
          data: ldrVals,
          symbol: 'circle',
          symbolSize: 6,
          itemStyle: { color: '#ff6a5c' },
          lineStyle: { width: 2, color: '#ff6a5c' },
        },
      ],
    }
  }, [data, activeTab, isDark, symbol])

  return (
    <CockpitErrorBoundary
      widgetName="Cơ cấu BCTC"
      onReset={() => refetch()}
    >
      <div className="workstation-pane p-4">
        {/* Header Widget with 3 Tab Switchers */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 mb-2 border-b border-slate-100 dark:border-[var(--border-hairline)] gap-2">
          <div className="flex items-center space-x-2">
            <div className="p-1.5 rounded-[6px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)]">
              <BarChart3 className="w-4 h-4" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-1.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
                  Cơ cấu Thu nhập & Tăng trưởng BCTC
                </h3>
                <span className="text-[10px] font-mono-tabular font-normal px-1.5 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] border border-slate-200 dark:border-[var(--border-hairline)] whitespace-nowrap shrink-0">
                  {symbol}
                </span>
              </div>
              <p className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)]">
                Biểu đồ kết hợp doanh thu và lợi nhuận, cơ cấu tổng thu nhập hoạt động (TOI) và cân đối tín dụng
              </p>
            </div>
          </div>

          {/* Sub-tabs */}
          <div className="flex flex-wrap items-center gap-1 p-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-[11px] font-mono">
            <button
              type="button"
              aria-pressed={activeTab === 'combo'}
              onClick={() => setActiveTab('combo')}
              className={`px-2.5 py-1 rounded-[8px] transition-all flex items-center space-x-1 cursor-pointer ${
                activeTab === 'combo'
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              <BarChart3 className="w-3 h-3" aria-hidden="true" />
              <span>1. Combo NII & ROE</span>
            </button>
            <button
              type="button"
              aria-pressed={activeTab === 'stacked'}
              onClick={() => setActiveTab('stacked')}
              className={`px-2.5 py-1 rounded-[8px] transition-all flex items-center space-x-1 cursor-pointer ${
                activeTab === 'stacked'
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              <PieChart className="w-3 h-3" aria-hidden="true" />
              <span>2. Cơ cấu TOI 100%</span>
            </button>
            <button
              type="button"
              aria-pressed={activeTab === 'ldr'}
              onClick={() => setActiveTab('ldr')}
              className={`px-2.5 py-1 rounded-[8px] transition-all flex items-center space-x-1 cursor-pointer ${
                activeTab === 'ldr'
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              <Landmark className="w-3 h-3" />
              <span>3. Tín dụng & LDR</span>
            </button>
          </div>
        </div>

        {/* Chart View */}
        {isLoading ? (
          <div className="h-64 flex items-center justify-center text-[var(--text-muted)] text-xs font-mono">
            <Activity className="w-4 h-4 animate-spin mr-2" />
            Đang tải dữ liệu BCTC từ Lakehouse...
          </div>
        ) : isError || !data || !data.data || data.data.length === 0 ? (
          <div className="h-64 flex items-center justify-center text-rose-500 text-xs font-mono">
            Không có dữ liệu cơ cấu BCTC cho {symbol}
          </div>
        ) : (
          <div
            role="img"
            aria-label={`Biểu đồ cơ cấu thu nhập và hiệu quả hoạt động của ${symbol}`}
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
      </div>
    </CockpitErrorBoundary>
  )
}
export default IncomeComboBreakdownChart
