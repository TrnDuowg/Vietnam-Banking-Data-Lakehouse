import React, { useMemo, useCallback } from 'react'
import ReactECharts from './EChartsCanvas'
import type { BankLeaderboardItem } from '../api'
import { useTheme } from '../context/ThemeContext'
import { escapeHtml } from '../utils/textUtils'
import { Layers, ArrowUpRight } from 'lucide-react'

interface SectorTreemapChartProps {
  banks: BankLeaderboardItem[]
  onSelectSymbol?: (symbol: string) => void
  onDrillThrough?: (symbol: string) => void
  colorMetric?: 'roe' | 'daily_change_pct' | 'quant_score'
}

const SEGMENT_NAMES: Record<string, string> = {
  BIG4: 'Big 4 Quốc Doanh',
  TOP_PRIVATE: 'TMCP Hàng Đầu',
  MID_SMALL: 'TMCP Vừa & Nhỏ',
}

function resolveTileColor(metric: 'roe' | 'daily_change_pct' | 'quant_score', val: number | null | undefined, isLight: boolean): string {
  if (val == null || !Number.isFinite(val)) return isLight ? '#64748b' : '#334155'
  if (metric === 'daily_change_pct') {
    if (val >= 1.5) return '#047857'
    if (val > 0.05) return '#0f766e'
    if (val <= -1.5) return '#be123c'
    if (val < -0.05) return '#b45309'
    return isLight ? '#475569' : '#334155'
  }
  if (metric === 'roe') {
    if (val >= 20) return '#047857'
    if (val >= 15) return '#0f766e'
    if (val >= 10) return '#b45309'
    return '#be123c'
  }
  if (val >= 70) return '#047857'
  if (val >= 55) return '#0f766e'
  if (val >= 40) return '#b45309'
  return '#be123c'
}

export const SectorTreemapChart: React.FC<SectorTreemapChartProps> = ({
  banks,
  onSelectSymbol,
  onDrillThrough,
  colorMetric = 'daily_change_pct',
}) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'

  const chartData = useMemo(() => {
    const groups: Record<string, any[]> = {
      BIG4: [],
      TOP_PRIVATE: [],
      MID_SMALL: [],
    }

    banks.forEach((b) => {
      const seg = b.segment || 'MID_SMALL'
      const assetsTy = b.total_assets ? Math.round(b.total_assets / 1e12) : 0
      const metricVal =
        colorMetric === 'roe'
          ? b.roe
          : colorMetric === 'daily_change_pct'
            ? b.daily_change_pct
            : b.quant_score

      const item = {
        name: b.symbol,
        value: assetsTy,
        symbol: b.symbol,
        bankName: b.bank_name,
        roe: b.roe,
        pb: b.pb,
        pe: b.pe,
        close: b.close,
        chg: b.daily_change_pct,
        metricVal,
        itemStyle: {
          color: resolveTileColor(colorMetric, metricVal, isLight),
        },
      }

      if (groups[seg]) {
        groups[seg].push(item)
      } else {
        groups['MID_SMALL'].push(item)
      }
    })

    return Object.entries(groups).map(([segKey, children]) => ({
      name: SEGMENT_NAMES[segKey] || segKey,
      children,
    }))
  }, [banks, colorMetric, isLight])

  const option = useMemo(() => {
    return {
      backgroundColor: 'transparent',
      tooltip: {
        backgroundColor: isLight ? 'rgba(255, 255, 255, 0.95)' : 'rgba(15, 21, 27, 0.95)',
        borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.14)',
        textStyle: {
          color: isLight ? '#0f172a' : '#e9f3f0',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
        },
        formatter: (info: any) => {
          const d = info.data
          if (!d || !d.symbol) return `<strong>${escapeHtml(info.name)}</strong>`
          return `
            <div style="font-family: IBM Plex Sans, sans-serif; line-height: 1.5;">
              <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; border-bottom: 1px solid ${
                isLight ? '#e2e8f0' : 'rgba(233, 243, 240, 0.08)'
              }; padding-bottom: 4px; margin-bottom: 4px;">
                <strong style="color: #ff8a3d; font-size: 13px;">${escapeHtml(d.symbol)}</strong>
                <span style="font-size: 11px; color: ${
                  (d.chg ?? 0) >= 0 ? '#35d49a' : '#ff6a5c'
                }; font-weight: bold;">
                  ${d.chg != null ? `${d.chg >= 0 ? '+' : ''}${d.chg.toFixed(2)}%` : '—'}
                </span>
              </div>
              <div style="font-size: 11px; color: ${isLight ? '#475569' : '#8fa09d'}; margin-bottom: 4px;">
                ${escapeHtml(d.bankName)}
              </div>
              <div style="font-family: Fira Code, monospace; font-size: 11px;">
                <div>Quy mô TS: <strong>${d.value > 0 ? `${d.value.toLocaleString()}K Tỷ` : 'Chưa công bố'}</strong></div>
                <div>ROE (TTM): <strong>${d.roe != null ? d.roe.toFixed(2) + '%' : '—'}</strong></div>
                <div>P/B: <strong>${d.pb != null ? d.pb.toFixed(2) + 'x' : '—'}</strong> | P/E: <strong>${d.pe != null ? d.pe.toFixed(1) + 'x' : '—'}</strong></div>
                <div style="margin-top: 4px; font-size: 10px; color: #5c6b69; font-style: italic;">
                  Nhấp đúp để khoan sâu (Drill-through)
                </div>
              </div>
            </div>
          `
        },
      },
      series: [
        {
          name: 'Quy mô tài sản ngành',
          type: 'treemap',
          visibleMin: 80,
          leafDepth: 2,
          roam: false,
          breadcrumb: { show: false },
          label: {
            show: true,
            formatter: (params: any) => (params.value > 0 ? `${params.name}\n${params.value}K` : params.name),
            fontSize: 10.5,
            lineHeight: 14,
            fontFamily: 'Fira Code, monospace',
            fontWeight: 'bold',
            color: '#ffffff',
          },
          upperLabel: {
            show: true,
            height: 24,
            fontSize: 11,
            fontWeight: 'bold',
            fontFamily: 'IBM Plex Sans, sans-serif',
            color: isLight ? '#334155' : '#cbd5e1',
            backgroundColor: isLight ? '#f1f5f9' : '#131b22',
          },
          itemStyle: {
            borderColor: isLight ? '#ffffff' : '#0f151b',
            borderWidth: 2,
            gapWidth: 2,
          },
          levels: [
            {
              itemStyle: {
                borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.14)',
                borderWidth: 3,
                gapWidth: 4,
              },
            },
            {
              itemStyle: {
                gapWidth: 2,
              },
            },
          ],
          data: chartData,
        },
      ],
    }
  }, [chartData, isLight])

  const onChartClick = useCallback((params: any) => {
    if (params.data && params.data.symbol) {
      onSelectSymbol?.(params.data.symbol)
    }
  }, [onSelectSymbol])

  const onChartDblClick = useCallback((params: any) => {
    if (params.data && params.data.symbol) {
      onDrillThrough?.(params.data.symbol)
    }
  }, [onDrillThrough])

  const onEvents = useMemo(() => ({
    click: onChartClick,
    dblclick: onChartDblClick,
  }), [onChartClick, onChartDblClick])

  return (
    <div className="w-full flex flex-col justify-between h-full min-h-[460px]">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2 pb-2 border-b border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono">
        <div className="flex items-center gap-1.5 text-slate-700 dark:text-slate-300 font-semibold">
          <Layers className="w-4 h-4 text-[var(--accent-tangerine)]" />
          <span>BẢN ĐỒ VỐN HÓA & QUY MÔ TÀI SẢN (TREEMAP 27 NGÂN HÀNG)</span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-[var(--text-muted)]">
          <span>Kích thước: Tổng tài sản</span>
          <span>•</span>
          <span className="flex items-center gap-1 text-amber-800 dark:text-[var(--accent-tangerine)]">
            <span>Nhấp đúp: Khoan sâu</span>
            <ArrowUpRight className="w-3 h-3" />
          </span>
        </div>
      </div>

      <div
        role="img"
        aria-label={`Bản đồ quy mô tài sản và vốn hóa Treemap của ${banks.length} ngân hàng`}
        className="flex-1 w-full min-h-[400px]"
      >
        <ReactECharts
          option={option}
          onEvents={onEvents}
          style={{ height: '400px', width: '100%' }}
          opts={{ renderer: 'canvas' }}
          notMerge={true}
          lazyUpdate={true}
        />
      </div>
    </div>
  )
}
