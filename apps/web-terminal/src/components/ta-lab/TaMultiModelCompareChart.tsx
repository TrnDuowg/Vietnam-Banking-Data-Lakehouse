import { useMemo, useState } from 'react'
import ReactECharts from '../EChartsCanvas'
import type { TaSchoolItem, TaScorecardRowItem } from '../../api'
import { useTheme } from '../../context/ThemeContext'
import { escapeHtml } from '../../utils/textUtils'
import { formatPct, formatSignedBps } from './taLabShared'

interface TaMultiModelCompareChartProps {
  rows: TaScorecardRowItem[]
  schools: TaSchoolItem[]
  symbol: string
  timeframe: string
  horizon: number
  onSelectModel: (modelId: string, row: TaScorecardRowItem) => void
}

type CompareViewMode = 'scatter' | 'school'

const VERDICT_SERIES_META: Array<{
  key: TaScorecardRowItem['verdict_badge']
  label: string
  color: string
  symbolSize: number
}> = [
  { key: 'VERIFIED_SURVIVOR', label: 'Đáng tin cậy', color: '#10b981', symbolSize: 12 },
  { key: 'MARGINAL_EDGE', label: 'Hiệu quả thấp', color: '#f59e0b', symbolSize: 10 },
  { key: 'SNOOPING_NOISE', label: 'Không đạt', color: '#f43f5e', symbolSize: 8 },
  { key: 'INSUFFICIENT_DATA', label: 'Ít lệnh', color: '#64748b', symbolSize: 7 },
]

export default function TaMultiModelCompareChart({
  rows,
  schools,
  symbol,
  timeframe,
  horizon,
  onSelectModel,
}: TaMultiModelCompareChartProps) {
  const [viewMode, setViewMode] = useState<CompareViewMode>('scatter')
  const { theme } = useTheme()
  const isDark = theme === 'dark'

  const chartPalette = useMemo(
    () => ({
      axisText: isDark ? '#94a3b8' : '#475569',
      gridLine: isDark ? 'rgba(148,163,184,0.12)' : 'rgba(15,23,42,0.08)',
      zeroLine: isDark ? 'rgba(148,163,184,0.45)' : 'rgba(15,23,42,0.28)',
      axisLine: isDark ? 'rgba(148,163,184,0.25)' : 'rgba(15,23,42,0.18)',
      tooltipBg: isDark ? 'rgba(15, 23, 42, 0.96)' : 'rgba(255, 255, 255, 0.98)',
      tooltipBorder: isDark ? 'rgba(51, 65, 85, 0.9)' : '#cbd5e1',
      tooltipText: isDark ? '#e2e8f0' : '#0f172a',
      tooltipMuted: isDark ? '#94a3b8' : '#64748b',
      tooltipHint: isDark ? '#38bdf8' : '#ea580c',
    }),
    [isDark],
  )

  const schoolNameMap = useMemo(() => {
    const map = new Map<string, string>()
    for (const sc of schools) {
      map.set(sc.code, sc.name_vi)
    }
    return map
  }, [schools])

  const summaryCounts = useMemo(() => {
    let survivors = 0
    let marginal = 0
    let positiveExp = 0
    for (const r of rows) {
      if (r.verdict_badge === 'VERIFIED_SURVIVOR') survivors += 1
      if (r.verdict_badge === 'MARGINAL_EDGE') marginal += 1
      if (r.expectancy_bps > 0) positiveExp += 1
    }
    return { total: rows.length, survivors, marginal, positiveExp }
  }, [rows])

  const scatterOption = useMemo(() => {
    const grouped = new Map<string, Array<{ value: [number, number]; row: TaScorecardRowItem }>>()
    for (const meta of VERDICT_SERIES_META) {
      grouped.set(meta.key, [])
    }
    for (const r of rows) {
      const bucket = grouped.get(r.verdict_badge) ?? grouped.get('SNOOPING_NOISE')!
      bucket.push({
        value: [
          Number.isFinite(r.expectancy_bps) ? Number(r.expectancy_bps.toFixed(2)) : 0,
          Number.isFinite(r.sharpe_annualized) ? Number(r.sharpe_annualized.toFixed(3)) : 0,
        ],
        row: r,
      })
    }

    return {
      backgroundColor: 'transparent',
      grid: { left: 54, right: 24, top: 36, bottom: 44 },
      legend: {
        top: 4,
        right: 8,
        textStyle: { color: chartPalette.axisText, fontSize: 11 },
        itemWidth: 10,
        itemHeight: 10,
      },
      tooltip: {
        trigger: 'item',
        backgroundColor: chartPalette.tooltipBg,
        borderColor: chartPalette.tooltipBorder,
        textStyle: { color: chartPalette.tooltipText, fontSize: 12 },
        formatter: (params: { data?: { row?: TaScorecardRowItem } }) => {
          const r = params.data?.row
          if (!r) return ''
          return [
            `<div style="font-weight:700;margin-bottom:4px">${escapeHtml(r.model_id)} · ${escapeHtml(r.name_vi)}</div>`,
            `<div style="color:${chartPalette.tooltipMuted};font-size:11px;margin-bottom:4px">Trường phái: ${escapeHtml(r.school_code)} (${escapeHtml(schoolNameMap.get(r.school_code) ?? r.school_code)})</div>`,
            `<div>Kỳ vọng: <b>${formatSignedBps(r.expectancy_bps)} bps</b> · Sharpe: <b>${r.sharpe_annualized.toFixed(2)}</b></div>`,
            `<div>Win rate: <b>${formatPct(r.win_rate)}</b> · N = <b>${r.n_trades}</b></div>`,
            `<div>FDR q: <b>${r.fdr_q_value.toFixed(4)}</b> · PBO: <b>${(r.cscv_pbo * 100).toFixed(1)}%</b></div>`,
            `<div style="color:${chartPalette.tooltipHint};font-size:11px;margin-top:4px">Click điểm để mở Whitebox công thức</div>`,
          ].join('')
        },
      },
      xAxis: {
        type: 'value',
        name: 'Expectancy (bps)',
        nameLocation: 'middle',
        nameGap: 26,
        nameTextStyle: { color: chartPalette.axisText, fontSize: 11 },
        axisLabel: { color: chartPalette.axisText, fontSize: 11 },
        splitLine: { lineStyle: { color: chartPalette.gridLine, type: 'dashed' } },
      },
      yAxis: {
        type: 'value',
        name: 'Sharpe (Ann.)',
        nameTextStyle: { color: chartPalette.axisText, fontSize: 11 },
        axisLabel: { color: chartPalette.axisText, fontSize: 11 },
        splitLine: { lineStyle: { color: chartPalette.gridLine, type: 'dashed' } },
      },
      series: VERDICT_SERIES_META.map((meta, idx) => ({
        name: meta.label,
        type: 'scatter',
        symbolSize: meta.symbolSize,
        itemStyle: { color: meta.color, opacity: 0.88 },
        emphasis: { scale: 1.4 },
        data: grouped.get(meta.key) ?? [],
        ...(idx === 0
          ? {
              markLine: {
                silent: true,
                symbol: 'none',
                label: { show: false },
                lineStyle: { color: chartPalette.zeroLine, type: 'dashed', width: 1 },
                data: [{ xAxis: 0 }, { yAxis: 0 }],
              },
            }
          : {}),
      })),
    }
  }, [rows, schoolNameMap, chartPalette])

  const schoolBarOption = useMemo(() => {
    const bySchool = new Map<
      string,
      { code: string; sumExp: number; sumSharpe: number; count: number; passCount: number }
    >()
    for (const r of rows) {
      const prev = bySchool.get(r.school_code) ?? {
        code: r.school_code,
        sumExp: 0,
        sumSharpe: 0,
        count: 0,
        passCount: 0,
      }
      prev.sumExp += Number.isFinite(r.expectancy_bps) ? r.expectancy_bps : 0
      prev.sumSharpe += Number.isFinite(r.sharpe_annualized) ? r.sharpe_annualized : 0
      prev.count += 1
      if (r.verdict_badge === 'VERIFIED_SURVIVOR' || r.verdict_badge === 'MARGINAL_EDGE') {
        prev.passCount += 1
      }
      bySchool.set(r.school_code, prev)
    }

    const sorted = Array.from(bySchool.values())
      .map((s) => ({
        code: s.code,
        nameVi: schoolNameMap.get(s.code) ?? s.code,
        avgExp: s.count > 0 ? s.sumExp / s.count : 0,
        avgSharpe: s.count > 0 ? s.sumSharpe / s.count : 0,
        count: s.count,
        passCount: s.passCount,
      }))
      .sort((a, b) => b.avgExp - a.avgExp)

    return {
      backgroundColor: 'transparent',
      grid: { left: 54, right: 24, top: 28, bottom: 52 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: chartPalette.tooltipBg,
        borderColor: chartPalette.tooltipBorder,
        textStyle: { color: chartPalette.tooltipText, fontSize: 12 },
        formatter: (params: Array<{ dataIndex?: number }>) => {
          const idx = params[0]?.dataIndex ?? -1
          const item = sorted[idx]
          if (!item) return ''
          return [
            `<div style="font-weight:700;margin-bottom:4px">${escapeHtml(item.code)} · ${escapeHtml(item.nameVi)}</div>`,
            `<div>Kỳ vọng TB: <b>${formatSignedBps(item.avgExp)} bps</b></div>`,
            `<div>Sharpe TB: <b>${item.avgSharpe.toFixed(2)}</b></div>`,
            `<div>Đạt / Tổng số mô hình: <b>${item.passCount} / ${item.count}</b></div>`,
          ].join('')
        },
      },
      xAxis: {
        type: 'category',
        data: sorted.map((s) => s.code),
        axisLabel: { color: chartPalette.axisText, fontSize: 11, rotate: 20 },
        axisLine: { lineStyle: { color: chartPalette.axisLine } },
      },
      yAxis: {
        type: 'value',
        name: 'Avg Expectancy (bps)',
        nameTextStyle: { color: chartPalette.axisText, fontSize: 11 },
        axisLabel: { color: chartPalette.axisText, fontSize: 11 },
        splitLine: { lineStyle: { color: chartPalette.gridLine, type: 'dashed' } },
      },
      series: [
        {
          name: 'Avg Expectancy (bps)',
          type: 'bar',
          barMaxWidth: 36,
          data: sorted.map((s) => ({
            value: Number(s.avgExp.toFixed(2)),
            itemStyle: {
              color: s.avgExp >= 0 ? '#10b981' : '#f43f5e',
              borderRadius: s.avgExp >= 0 ? [3, 3, 0, 0] : [0, 0, 3, 3],
            },
          })),
        },
      ],
    }
  }, [rows, schoolNameMap, chartPalette])

  const chartEvents = useMemo(
    () => ({
      click: (params: { data?: { row?: TaScorecardRowItem } }) => {
        const row = params.data?.row
        if (row) onSelectModel(row.model_id, row)
      },
    }),
    [onSelectModel],
  )

  return (
    <section
      data-testid="ta-multi-model-compare-chart"
      className="workstation-pane p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-foreground">
            So Sánh Nhanh 65 Mô Hình
          </h3>
          <p className="text-xs text-muted-foreground mt-0.5 font-mono-tabular">
            {symbol} · {timeframe} · bước dự báo H={horizon} · {summaryCounts.total} mô hình ·{' '}
            {summaryCounts.positiveExp} kỳ vọng dương · {summaryCounts.survivors} đạt kiểm định ·{' '}
            {summaryCounts.marginal} cận biên
          </p>
        </div>

        <div className="flex items-center gap-1 rounded-[8px] border border-border bg-muted/40 p-0.5">
          <button
            type="button"
            onClick={() => setViewMode('scatter')}
            className={`px-2.5 py-1 text-xs rounded transition-colors ${
              viewMode === 'scatter'
                ? 'bg-primary text-primary-foreground font-medium'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            Biểu đồ Phân tán (Rủi ro – Kỳ vọng)
          </button>
          <button
            type="button"
            onClick={() => setViewMode('school')}
            className={`px-2.5 py-1 text-xs rounded transition-colors ${
              viewMode === 'school'
                ? 'bg-primary text-primary-foreground font-medium'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            Theo 10 Nhóm Mô Hình
          </button>
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="h-[260px] flex items-center justify-center text-xs text-muted-foreground border border-dashed border-border rounded-[8px]">
          Chưa có dữ liệu cho mã và khung thời gian này.
        </div>
      ) : (
        <div className="h-[290px] w-full">
          <ReactECharts
            option={viewMode === 'scatter' ? scatterOption : schoolBarOption}
            style={{ height: '100%', width: '100%' }}
            onEvents={viewMode === 'scatter' ? chartEvents : undefined}
            notMerge
          />
        </div>
      )}
    </section>
  )
}
