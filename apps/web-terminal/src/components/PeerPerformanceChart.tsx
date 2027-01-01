import React, { useState, useMemo } from 'react'
import ReactECharts from './EChartsCanvas'
import { useQuery } from '@tanstack/react-query'
import { fetchMarketIndices, getUnifiedTimeHorizons } from '../api'
import { useHistoricalPerformance } from '../queries/useMarketData'
import { useTheme } from '../context/ThemeContext'
import { escapeHtml } from '../utils/textUtils'
import { TrendingUp } from 'lucide-react'

interface PeerPerformanceChartProps {
  symbols: string[]
  startDate?: string
  selectedHorizon?: string
  onHorizonChange?: (horizon: string) => void
  hideHorizonSelector?: boolean
}

const SYMBOL_PALETTE: Record<string, string> = {
  VCB: '#35d49a',
  BID: '#38bdf8',
  CTG: '#f0b541',
  TCB: '#ff8a3d',
  MBB: '#ff6a5c',
  ACB: '#f0b541',
  VPB: '#35d49a',
  HDB: '#ff8a3d',
  STB: '#38bdf8',
  LPB: '#35d49a',
  VIB: '#f0b541',
  SHB: '#94a3b8',
}

const FALLBACK_COLORS = ['#ff8a3d', '#35d49a', '#f0b541', '#38bdf8', '#ff6a5c']

export const PeerPerformanceChart: React.FC<PeerPerformanceChartProps> = ({
  symbols,
  startDate: propStartDate,
  selectedHorizon: propSelectedHorizon,
  onHorizonChange,
  hideHorizonSelector = false,
}) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'

  const timeHorizons = useMemo(() => getUnifiedTimeHorizons(), [])
  const [internalHorizon, setInternalHorizon] = useState<string>('YTD')
  const [showVnIndex, setShowVnIndex] = useState<boolean>(true)

  const selectedHorizon = propSelectedHorizon || internalHorizon
  const handleHorizonClick = (h: string) => {
    if (onHorizonChange) {
      onHorizonChange(h)
    } else {
      setInternalHorizon(h)
    }
  }

  const startDate = useMemo(() => {
    if (propStartDate) return propStartDate
    const found = timeHorizons.find((h) => h.label === selectedHorizon)
    return found ? found.date : '2026-01-01'
  }, [timeHorizons, selectedHorizon, propStartDate])

  const { data: perfData, isLoading } = useHistoricalPerformance(symbols, startDate)
  const { data: idxData } = useQuery({
    queryKey: ['market-indices-vnindex', startDate],
    queryFn: ({ signal }) => fetchMarketIndices(['VNINDEX'], startDate, signal),
    enabled: showVnIndex,
    staleTime: 300_000,
  })

  const option = useMemo(() => {
    if (!perfData || !perfData.data || perfData.data.length === 0) return {}

    const dates = perfData.data.map((d) => d.time)
    const series: Record<string, unknown>[] = symbols.map((sym, idx) => {
      const color = SYMBOL_PALETTE[sym] || FALLBACK_COLORS[idx % FALLBACK_COLORS.length]
      const values = perfData.data.map((d) => {
        const val = d[sym]
        return val != null ? Number(Number(val).toFixed(2)) : null
      })

      return {
        name: sym,
        type: 'line',
        data: values,
        smooth: 0.1,
        showSymbol: false,
        sampling: 'lttb',
        lineStyle: { width: 2, color },
        itemStyle: { color },
      }
    })

    if (showVnIndex && idxData?.indices?.VNINDEX?.length) {
      const idxMap = new Map(idxData.indices.VNINDEX.map((pt) => [pt.date, pt.close]))
      let baseIdx: number | null = null
      for (const d of dates) {
        const v = idxMap.get(d)
        if (v != null && v > 0) {
          baseIdx = v
          break
        }
      }
      if (baseIdx) {
        const idxValues = dates.map((d) => {
          const v = idxMap.get(d)
          return v != null && v > 0 ? Number(((v / baseIdx!) * 100).toFixed(2)) : null
        })
        series.push({
          name: 'VN-Index',
          type: 'line',
          data: idxValues,
          smooth: 0.1,
          showSymbol: false,
          sampling: 'lttb',
          lineStyle: { width: 1.75, type: 'dashed', color: isLight ? '#475569' : '#94a3b8' },
          itemStyle: { color: isLight ? '#475569' : '#94a3b8' },
        })
      }
    }

    return {
      backgroundColor: 'transparent',
      grid: {
        top: 24,
        left: 8,
        right: 16,
        bottom: 38,
        containLabel: true,
      },
      dataZoom: [
        {
          type: 'slider',
          show: true,
          bottom: 2,
          height: 16,
          throttle: 100,
          borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.08)',
          backgroundColor: isLight ? '#f8fafc' : '#090d11',
          fillerColor: isLight ? 'rgba(255, 138, 61, 0.15)' : 'rgba(255, 138, 61, 0.25)',
          handleStyle: { color: '#ff8a3d', borderColor: '#f0b541' },
          textStyle: { color: isLight ? '#64748b' : '#8fa09d', fontSize: 9, fontFamily: 'Fira Code, monospace' },
        },
        {
          type: 'inside',
          throttle: 100,
        },
      ],
      tooltip: {
        trigger: 'axis',
        backgroundColor: isLight ? 'rgba(255, 255, 255, 0.95)' : 'rgba(15, 21, 27, 0.95)',
        borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.14)',
        textStyle: {
          color: isLight ? '#0f172a' : '#e9f3f0',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
        },
        formatter: (params: any) => {
          if (!params || !params.length) return ''
          const date = params[0].axisValue
          let html = `
            <div style="font-family: IBM Plex Sans, sans-serif; line-height: 1.5; min-width: 140px;">
              <div style="font-size: 11px; color: ${isLight ? '#64748b' : '#8fa09d'}; margin-bottom: 4px; border-bottom: 1px solid ${
                isLight ? '#e2e8f0' : 'rgba(233, 243, 240, 0.08)'
              }; padding-bottom: 3px;">
                Ngày: <strong>${escapeHtml(date)}</strong>
              </div>
          `
          params.forEach((p: any) => {
            if (p.value == null) return
            const delta = p.value - 100
            const deltaSign = delta >= 0 ? '+' : ''
            const deltaColor = delta >= 0 ? '#35d49a' : '#ff6a5c'
            html += `
              <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 2px;">
                <span style="display: flex; align-items: center; gap: 4px; font-weight: bold; color: ${p.color};">
                  <span style="display: inline-block; width: 6px; height: 6px; border-radius: 1px; background: ${p.color};"></span>
                  ${p.seriesName}
                </span>
                <span style="font-family: 'Fira Code', monospace; font-size: 11px; color: ${deltaColor}; font-weight: bold;">
                  ${deltaSign}${delta.toFixed(2)}%
                </span>
              </div>
            `
          })
          html += '</div>'
          return html
        },
      },
      legend: {
        data: symbols,
        top: 0,
        textStyle: {
          color: isLight ? '#334155' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
          fontWeight: 'bold',
        },
        itemGap: 12,
      },
      xAxis: {
        type: 'category',
        data: dates,
        axisLine: { lineStyle: { color: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.08)' } },
        axisLabel: {
          color: isLight ? '#64748b' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 10,
        },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLine: { show: false },
        splitLine: {
          lineStyle: {
            color: isLight ? '#e2e8f0' : 'rgba(233, 243, 240, 0.06)',
            type: 'dashed',
          },
        },
        axisLabel: {
          color: isLight ? '#64748b' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 10,
          formatter: (v: number) => {
            const chg = v - 100
            return `${chg >= 0 ? '+' : ''}${chg.toFixed(0)}%`
          },
        },
      },
      series,
    }
  }, [perfData, symbols, isLight, showVnIndex, idxData])

  return (
    <div className="workstation-pane p-4 flex flex-col h-full">
      {/* Title & Horizon Slicers */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2.5">
        <div className="flex items-center space-x-2">
          <div className="p-1.5 rounded-[6px] bg-amber-500/10 text-amber-800 dark:text-[var(--accent-tangerine)]">
            <TrendingUp className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-xs font-bold text-slate-900 dark:text-slate-100 uppercase tracking-wider font-mono-tabular">
              Hiệu suất giá tương quan (Base 100)
            </h3>
            <p className="text-[10px] text-[var(--text-muted)] font-mono-tabular">
              Mốc xuất phát = 100 • <strong className="text-emerald-700 dark:text-[var(--bull-mint)]">{timeHorizons.find((h) => h.label === selectedHorizon)?.title}</strong>: {timeHorizons.find((h) => h.label === selectedHorizon)?.desc}
            </p>
          </div>
        </div>

        {/* Time Horizon Buttons or Compact Badge + VN-Index Toggle */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            aria-pressed={showVnIndex}
            onClick={() => setShowVnIndex((v) => !v)}
            className={`px-2 py-1 rounded-[8px] text-[10px] font-mono font-semibold border cursor-pointer transition ${
              showVnIndex
                ? 'bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900 border-transparent'
                : 'bg-slate-100 dark:bg-[var(--bg-elevated)] text-[var(--text-secondary)] border-[var(--border-hairline)]'
            }`}
          >
            {showVnIndex ? '✓ So sánh VN-Index' : '+ So sánh VN-Index'}
          </button>
        {hideHorizonSelector ? (
          <div className="flex items-center gap-1.5 font-mono-tabular text-[10px]">
            <span className="text-[var(--text-muted)]">Khung:</span>
            <span className="px-2 py-0.5 rounded-[6px] bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-[var(--bull-mint)] font-bold border border-emerald-200 dark:border-emerald-800/40">
              {selectedHorizon} (Mốc Base 100)
            </span>
          </div>
        ) : (
          <div className="flex items-center bg-slate-100 dark:bg-[var(--bg-elevated)] p-0.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)] text-[11px] font-mono-tabular">
            {timeHorizons.map((h) => (
              <button
                key={h.label}
                type="button"
                aria-pressed={selectedHorizon === h.label}
                onClick={() => handleHorizonClick(h.label)}
                title={`${h.title}\n${h.desc}`}
                className={`px-2.5 py-1 min-h-[24px] rounded-[8px] transition-all duration-150 cursor-pointer ${
                  selectedHorizon === h.label
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-slate-200/50 dark:hover:bg-[var(--bg-hover)]'
                }`}
              >
                {h.label}
              </button>
            ))}
          </div>
        )}
        </div>
      </div>

      {/* Chart Body */}
      <div
        role="img"
        aria-label={`Biểu đồ hiệu suất giá chuẩn hóa Base 100 cho ${symbols.join(', ')}`}
        className="flex-1 min-h-[300px] w-full relative"
      >
        {isLoading ? (
          <div className="h-full w-full flex items-center justify-center text-xs font-mono text-slate-500 animate-pulse">
            Đang tải dữ liệu tương quan giá...
          </div>
        ) : !perfData || !perfData.data || perfData.data.length === 0 ? (
          <div className="h-full w-full flex items-center justify-center text-xs font-mono text-slate-500">
            Không có đủ dữ liệu lịch sử giá cho các mã đã chọn.
          </div>
        ) : (
          <ReactECharts
            option={option}
            style={{ height: '100%', width: '100%' }}
            opts={{ renderer: 'canvas' }}
            notMerge={true}
          />
        )}
      </div>
    </div>
  )
}
