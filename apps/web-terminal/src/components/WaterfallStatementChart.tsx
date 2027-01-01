import React, { useMemo, useState } from 'react'
import ReactECharts from './EChartsCanvas'
import type { FinancialStatementsPivotResponse } from '../api'
import { useTheme } from '../context/ThemeContext'
import { escapeHtml } from '../utils/textUtils'
import { BarChart3, Calendar } from 'lucide-react'

interface WaterfallStatementChartProps {
  data?: FinancialStatementsPivotResponse
  symbol: string
  isLoading?: boolean
}

export interface WaterfallStep {
  name: string
  base: number
  value: number
  isDeduction: boolean
  isSubtotal: boolean
  color: string
}

function findScaledRowValue(
  data: FinancialStatementsPivotResponse,
  period: string,
  pattern: RegExp
): number | null {
  const row = data.rows.find((r) => pattern.test(r.item_name))
  if (!row || !row.values || row.values[period] == null) return null
  const raw = row.values[period]
  if (typeof raw !== 'number' || !Number.isFinite(raw)) return null
  return Math.round(raw / 1e9)
}

export function buildWaterfallSteps(
  data: FinancialStatementsPivotResponse | undefined,
  activePeriod: string
): WaterfallStep[] {
  if (!data || !data.rows || data.rows.length === 0 || !activePeriod) return []

  const nii = findScaledRowValue(data, activePeriod, /thu nhập lãi thuần/i)
  const rawToi = findScaledRowValue(
    data,
    activePeriod,
    /tổng thu nhập (kinh doanh|hoạt động)/i
  )
  const toi = rawToi ?? nii

  if (nii === null || toi === null) return []

  const nonInterest = Math.max(0, toi - nii)
  const rawOpex = findScaledRowValue(data, activePeriod, /chi phí hoạt động/i)
  const opex = rawOpex !== null ? Math.abs(rawOpex) : 0

  const rawPpop = findScaledRowValue(
    data,
    activePeriod,
    /lợi nhuận thuần.*trước.*chi phí dự phòng/i
  )
  const ppop = rawPpop ?? Math.max(0, toi - opex)

  const rawProvision = findScaledRowValue(data, activePeriod, /chi phí dự phòng rủi ro/i)
  const provision = rawProvision !== null ? Math.abs(rawProvision) : 0

  const rawPbt = findScaledRowValue(data, activePeriod, /tổng lợi nhuận trước thuế/i)
  const pbt = rawPbt ?? Math.max(0, ppop - provision)

  const pat = findScaledRowValue(data, activePeriod, /lợi nhuận sau thuế/i)
  const explicitTax = findScaledRowValue(
    data,
    activePeriod,
    /chi phí thuế TNDN|thuế thu nhập doanh nghiệp/i
  )

  const steps: WaterfallStep[] = [
    {
      name: 'Thu Nhập Lãi (NII)',
      base: 0,
      value: nii,
      isDeduction: false,
      isSubtotal: false,
      color: '#ff8a3d',
    },
    {
      name: '(+) Thu Ngoài Lãi',
      base: nii,
      value: nonInterest,
      isDeduction: false,
      isSubtotal: false,
      color: '#f0b541',
    },
    {
      name: '(=) Tổng Thu Nhập (TOI)',
      base: 0,
      value: toi,
      isDeduction: false,
      isSubtotal: true,
      color: '#38bdf8',
    },
    {
      name: '(-) Chi Phí HĐ (OPEX)',
      base: ppop,
      value: opex,
      isDeduction: true,
      isSubtotal: false,
      color: '#ff6a5c',
    },
    {
      name: '(=) LN Trước DP (PPOP)',
      base: 0,
      value: ppop,
      isDeduction: false,
      isSubtotal: true,
      color: '#38bdf8',
    },
    {
      name: '(-) Dự Phòng Rủi Ro',
      base: pbt,
      value: provision,
      isDeduction: true,
      isSubtotal: false,
      color: '#ff6a5c',
    },
    {
      name: '(=) Lợi Nhuận Trước Thuế',
      base: 0,
      value: pbt,
      isDeduction: false,
      isSubtotal: true,
      color: '#f0b541',
    },
  ]

  // Only emit Tax and PAT steps when real PAT exists in the DB pivot response.
  if (pat !== null) {
    const tax = explicitTax !== null ? Math.abs(explicitTax) : Math.max(0, pbt - pat)
    steps.push(
      {
        name: '(-) Thuế TNDN',
        base: pat,
        value: tax,
        isDeduction: true,
        isSubtotal: false,
        color: '#ff6a5c',
      },
      {
        name: '(=) Lợi Nhuận Sau Thuế (PAT)',
        base: 0,
        value: pat,
        isDeduction: false,
        isSubtotal: true,
        color: '#35d49a',
      }
    )
  }

  return steps
}

export const WaterfallStatementChart: React.FC<WaterfallStatementChartProps> = ({
  data,
  symbol,
  isLoading,
}) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'

  const availablePeriods = useMemo(() => {
    return data?.periods || []
  }, [data])

  const [selectedPeriod, setSelectedPeriod] = useState<string>('')

  const activePeriod =
    selectedPeriod && availablePeriods.includes(selectedPeriod)
      ? selectedPeriod
      : availablePeriods[0] || ''

  const waterfallSteps = useMemo<WaterfallStep[]>(
    () => buildWaterfallSteps(data, activePeriod),
    [data, activePeriod]
  )

  const option = useMemo(() => {
    if (!waterfallSteps.length) return {}

    const categories = waterfallSteps.map((s) => s.name)
    const baseData = waterfallSteps.map((s) => s.base)
    const valueData = waterfallSteps.map((s) => ({
      value: s.value,
      itemStyle: {
        color: s.color,
        borderRadius: [2, 2, 0, 0],
      },
    }))

    const tooltipBg = isLight ? 'rgba(255, 255, 255, 0.96)' : 'rgba(15, 21, 27, 0.96)'
    const tooltipBorder = isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.14)'
    const axisBorder = isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.14)'
    const gridSplit = isLight ? '#e2e8f0' : 'rgba(233, 243, 240, 0.08)'

    return {
      backgroundColor: 'transparent',
      grid: {
        top: 36,
        left: 12,
        right: 12,
        bottom: 30,
        containLabel: true,
      },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        textStyle: {
          color: isLight ? '#090d11' : '#f2f5f4',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
        },
        formatter: (params: any) => {
          const stepIndex = params?.[0]?.dataIndex
          const step = waterfallSteps[stepIndex]
          if (!step) return ''
          const sign = step.isDeduction ? '-' : step.isSubtotal ? '=' : '+'
          return `
            <div style="font-family: IBM Plex Sans, sans-serif; line-height: 1.5;">
              <div style="font-size: 11px; color: ${isLight ? '#64748b' : '#9daeb5'}; margin-bottom: 2px;">
                ${escapeHtml(symbol)} · Kỳ ${escapeHtml(activePeriod)}
              </div>
              <div style="font-weight: 700; font-size: 12px; color: ${step.color}; margin-bottom: 4px;">
                ${step.name}
              </div>
              <div style="font-family: 'Fira Code', monospace; font-size: 13px; font-weight: 700; color: ${
                isLight ? '#090d11' : '#f2f5f4'
              };">
                ${sign} ${step.value.toLocaleString('vi-VN')} tỷ VNĐ
              </div>
            </div>
          `
        },
      },
      xAxis: {
        type: 'category',
        data: categories,
        axisLine: { lineStyle: { color: axisBorder } },
        axisLabel: {
          color: isLight ? '#475569' : '#9daeb5',
          fontFamily: 'IBM Plex Sans, sans-serif',
          fontSize: 10,
          interval: 0,
          rotate: categories.length > 7 ? 20 : 0,
          formatter: (value: string) =>
            value.replace('(=) ', '').replace('(-) ', '').replace('(+) ', ''),
        },
      },
      yAxis: {
        type: 'value',
        axisLine: { show: false },
        splitLine: {
          lineStyle: {
            color: gridSplit,
            type: 'dashed',
          },
        },
        axisLabel: {
          color: isLight ? '#64748b' : '#9daeb5',
          fontFamily: 'Fira Code, monospace',
          fontSize: 10,
          formatter: (v: number) => `${(v / 1e3).toFixed(0)}k tỷ`,
        },
      },
      series: [
        {
          name: 'Placeholder Base',
          type: 'bar',
          stack: 'Waterfall',
          silent: true,
          itemStyle: {
            borderColor: 'transparent',
            color: 'transparent',
          },
          emphasis: {
            itemStyle: {
              borderColor: 'transparent',
              color: 'transparent',
            },
          },
          data: baseData,
        },
        {
          name: 'Giá trị',
          type: 'bar',
          stack: 'Waterfall',
          barMaxWidth: 38,
          label: {
            show: true,
            position: 'top',
            color: isLight ? '#334155' : '#cbd5e1',
            fontFamily: 'Fira Code, monospace',
            fontSize: 10,
            formatter: (p: any) => {
              const step = waterfallSteps[p.dataIndex]
              if (!step) return ''
              const prefix = step.isDeduction ? '-' : ''
              return `${prefix}${step.value.toLocaleString('vi-VN')}`
            },
          },
          data: valueData,
        },
      ],
    }
  }, [waterfallSteps, isLight, activePeriod, symbol])

  if (isLoading) {
    return (
      <div className="workstation-pane p-4 animate-pulse h-80 flex items-center justify-center">
        <span className="text-xs font-mono text-slate-500">Đang tải biểu đồ phân rã lợi nhuận...</span>
      </div>
    )
  }

  if (!waterfallSteps.length) {
    return (
      <div className="workstation-pane p-4 text-center text-xs font-mono text-slate-500 h-64 flex items-center justify-center">
        Chưa có đủ số liệu KQKD để dựng biểu đồ phân rã cho {symbol}.
      </div>
    )
  }

  return (
    <div className="workstation-pane p-4">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3 border-b border-slate-100 dark:border-[var(--border-hairline)] pb-2.5">
        <div className="flex items-center space-x-2">
          <div className="p-1.5 rounded-[6px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)]">
            <BarChart3 className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-xs font-bold text-slate-900 dark:text-[var(--text-primary)] uppercase tracking-wider font-mono flex items-center gap-1.5">
              Phân rã lợi nhuận thuần (TOI → LNST)
              <span className="text-[10px] px-1.5 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--accent-tangerine)] border border-slate-200 dark:border-[var(--border-hairline)] font-semibold">
                {symbol}
              </span>
            </h3>
            <p className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)] font-mono">
              Thu nhập hoạt động, chi phí vận hành (OPEX), trích lập dự phòng và lợi nhuận sau thuế
            </p>
          </div>
        </div>

        {availablePeriods.length > 0 && (
          <div className="flex items-center space-x-2">
            <Calendar className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span className="text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)]">
              Kỳ BCTC:
            </span>
            <select
              aria-label="Chọn kỳ báo cáo tài chính phân tích Waterfall"
              value={activePeriod}
              onChange={(e) => setSelectedPeriod(e.target.value)}
              className="bg-white dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular text-xs rounded-[6px] px-2 py-1 focus:outline-none focus:border-[var(--accent-tangerine)] cursor-pointer"
            >
              {availablePeriods.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      <div
        role="img"
        aria-label={`Biểu đồ thác nước cấu trúc hình thành lợi nhuận của ${symbol} kỳ ${activePeriod}`}
        className="h-80 w-full"
      >
        <ReactECharts
          option={option}
          style={{ height: '100%', width: '100%' }}
          opts={{ renderer: 'canvas' }}
          notMerge={true}
        />
      </div>

      <div className="mt-2 pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] flex flex-wrap items-center justify-between text-[10px] font-mono text-slate-500 dark:text-[var(--text-secondary)] gap-2">
        <div className="flex items-center gap-3">
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-[var(--accent-tangerine)]" />
            Thu nhập hoạt động
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-[var(--bear-coral)]" />
            Chi phí (OPEX / Dự phòng / Thuế)
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-[var(--bull-mint)]" />
            Lợi nhuận ròng sau thuế
          </span>
        </div>
        <span>Đơn vị: Tỷ VNĐ</span>
      </div>
    </div>
  )
}
