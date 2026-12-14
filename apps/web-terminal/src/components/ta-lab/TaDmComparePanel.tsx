import React, { useMemo } from 'react'
import ReactECharts from '../EChartsCanvas'
import { ArrowLeftRight, GitCompare, RotateCcw, Scale } from 'lucide-react'
import type { TaModelMetadataItem } from '../../api'
import { useTaCompare } from '../../queries/useTaLab'
import { useTheme } from '../../context/ThemeContext'
import { ChartSkeleton } from '../CockpitSkeleton'
import { formatPValue, formatPct, formatSignedBps } from './taLabShared'

interface TaDmComparePanelProps {
  symbol: string
  timeframe: string
  horizon: number
  models: TaModelMetadataItem[]
  modelA: string
  modelB: string
  onModelAChange: (modelId: string) => void
  onModelBChange: (modelId: string) => void
}

export const TaDmComparePanel: React.FC<TaDmComparePanelProps> = ({
  symbol,
  timeframe,
  horizon,
  models,
  modelA,
  modelB,
  onModelAChange,
  onModelBChange,
}) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'
  const { data, isLoading, isError, error, refetch } = useTaCompare(
    symbol,
    timeframe,
    horizon,
    modelA,
    modelB
  )

  const handleSwap = () => {
    const prevA = modelA
    onModelAChange(modelB)
    onModelBChange(prevA)
  }

  const chartOption = useMemo(() => {
    if (!data || data.equity_curve.length === 0) return null
    const dates = data.equity_curve.map((p) => p.bar_time.slice(0, 16))
    const eqA = data.equity_curve.map((p) => Number(p.equity_a.toFixed(2)))
    const eqB = data.equity_curve.map((p) => Number(p.equity_b.toFixed(2)))
    const eqBh = data.equity_curve.map((p) => Number(p.equity_bh.toFixed(2)))

    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        backgroundColor: isLight ? 'rgba(255,255,255,0.97)' : 'rgba(15,21,27,0.97)',
        borderColor: isLight ? '#cbd5e1' : 'rgba(233,243,240,0.12)',
        textStyle: {
          color: isLight ? '#0f172a' : '#e2e8f0',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
        },
      },
      legend: {
        top: 2,
        data: [data.model_a.name_vi, data.model_b.name_vi, 'Buy & Hold'],
        textStyle: {
          color: isLight ? '#334155' : '#94a3b8',
          fontSize: 11,
        },
      },
      grid: { left: 52, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: 'category',
        data: dates,
        axisLabel: {
          color: isLight ? '#64748b' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 10,
        },
        axisLine: { lineStyle: { color: isLight ? '#cbd5e1' : 'rgba(233,243,240,0.12)' } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: {
          color: isLight ? '#64748b' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 10,
          formatter: (v: number) => v.toFixed(0),
        },
        splitLine: {
          lineStyle: {
            color: isLight ? '#e2e8f0' : 'rgba(233,243,240,0.08)',
            type: 'dashed',
          },
        },
      },
      series: [
        {
          name: data.model_a.name_vi,
          type: 'line',
          data: eqA,
          showSymbol: false,
          lineStyle: { width: 2.2, color: '#059669' },
          itemStyle: { color: '#059669' },
        },
        {
          name: data.model_b.name_vi,
          type: 'line',
          data: eqB,
          showSymbol: false,
          lineStyle: { width: 2.2, color: '#ea580c' },
          itemStyle: { color: '#ea580c' },
        },
        {
          name: 'Buy & Hold',
          type: 'line',
          data: eqBh,
          showSymbol: false,
          lineStyle: { width: 1.6, type: 'dashed', color: '#64748b' },
          itemStyle: { color: '#64748b' },
        },
      ],
    }
  }, [data, isLight])

  return (
    <div className="space-y-3">
      {/* Selector Bar */}
      <div className="workstation-pane rounded-[2px] p-3 flex flex-wrap items-end justify-between gap-3 bg-[var(--bg-surface-subtle)]">
        <div className="flex flex-wrap items-end gap-2 flex-1 min-w-[280px]">
          <div className="flex-1 min-w-[200px]">
            <label
              htmlFor="dm-model-a"
              className="block text-[10px] font-bold uppercase tracking-wider text-emerald-700 dark:text-[var(--bull-mint)] mb-1"
            >
              Mô Hình A (Ứng Viên Chính)
            </label>
            <select
              id="dm-model-a"
              value={modelA}
              onChange={(e) => onModelAChange(e.target.value)}
              className="w-full px-2.5 py-1.5 text-xs rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)]"
            >
              {models.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  [{m.school_code}] {m.name_vi}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            onClick={handleSwap}
            title="Hoán đổi mô hình A và B"
            aria-label="Hoán đổi mô hình A và B"
            className="px-2.5 py-1.5 rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] hover:border-[var(--accent-tangerine)] cursor-pointer text-[var(--text-secondary)]"
          >
            <ArrowLeftRight className="w-4 h-4" />
          </button>

          <div className="flex-1 min-w-[200px]">
            <label
              htmlFor="dm-model-b"
              className="block text-[10px] font-bold uppercase tracking-wider text-[var(--accent-tangerine)] mb-1"
            >
              Mô Hình B (Đối Chứng)
            </label>
            <select
              id="dm-model-b"
              value={modelB}
              onChange={(e) => onModelBChange(e.target.value)}
              className="w-full px-2.5 py-1.5 text-xs rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)]"
            >
              {models.map((m) => (
                <option key={m.model_id} value={m.model_id}>
                  [{m.school_code}] {m.name_vi}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="text-[11px] font-mono text-[var(--text-muted)]">
          Diebold-Mariano HAC ({symbol} • {timeframe} • H={horizon})
        </div>
      </div>

      {isLoading ? (
        <ChartSkeleton heightClass="h-[380px]" label="Đang chạy kiểm định Diebold-Mariano HAC trực tiếp..." />
      ) : isError || !data ? (
        <div className="workstation-pane rounded-[2px] p-6 text-center space-y-2">
          <div className="text-xs font-bold text-rose-700 dark:text-[var(--bear-coral)]">
            Không thể chạy đối chứng cặp mô hình
          </div>
          <p className="text-[11px] text-[var(--text-muted)]">
            {error instanceof Error ? error.message : 'Vui lòng chọn hai mô hình hợp lệ.'}
          </p>
          <button
            type="button"
            onClick={() => refetch()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold rounded-[2px] bg-[var(--accent-tangerine)] text-white cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Thử lại
          </button>
        </div>
      ) : (
        <>
          {/* DM Stats & Side-by-Side KPI Comparison */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            {/* DM HAC Verdict Card */}
            <div className="lg:col-span-4 workstation-pane rounded-[2px] p-3 flex flex-col justify-between">
              <div>
                <div
                  className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]"
                  title="Kiểm định Diebold-Mariano với phương sai Newey-West HAC"
                >
                  <Scale className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
                  Kết Quả So Sánh (Diebold-Mariano)
                </div>
                <div className="mt-1.5 text-sm font-bold text-[var(--text-primary)]">
                  {data.verdict_vi}
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 mt-3 pt-2.5 border-t border-[var(--border-hairline)] font-mono-tabular">
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">DM Stat</div>
                  <div className="text-sm font-bold">{data.dm_stat.toFixed(2)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">p-value</div>
                  <div className="text-sm font-bold">{formatPValue(data.p_value)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Chênh lệch (bps)</div>
                  <div className="text-sm font-bold">{formatSignedBps(data.mean_diff_bps)}</div>
                </div>
              </div>

              <div className="mt-2 text-[10px] font-mono text-[var(--text-muted)]">
                Số phiên: {data.n_obs} · HAC lag: {data.hac_lag} · Mua &amp; Giữ: {formatPct(data.buy_hold_return)}
              </div>
            </div>

            {/* Model A KPIs */}
            <div className="lg:col-span-4 workstation-pane rounded-[2px] p-3 border-l-2 border-l-emerald-500">
              <div className="flex items-center justify-between gap-2 mb-2">
                <div className="text-xs font-bold text-emerald-700 dark:text-[var(--bull-mint)] truncate">
                  A: {data.model_a.name_vi}
                </div>
                <span className="text-[10px] font-mono text-[var(--text-muted)]">{data.model_a.n_trades} lệnh</span>
              </div>
              <div className="grid grid-cols-4 gap-2 font-mono-tabular text-right">
                <div className="text-left">
                  <div className="text-[10px] text-[var(--text-muted)]">WinRate</div>
                  <div className="text-xs font-bold">{formatPct(data.model_a.win_rate)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Kỳ vọng</div>
                  <div className="text-xs font-bold">{formatSignedBps(data.model_a.expectancy_bps)} bps</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Sharpe</div>
                  <div className="text-xs font-bold">{data.model_a.sharpe_annualized.toFixed(2)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Tổng Lãi</div>
                  <div className="text-xs font-bold">{formatPct(data.model_a.total_net_return)}</div>
                </div>
              </div>
            </div>

            {/* Model B KPIs */}
            <div className="lg:col-span-4 workstation-pane rounded-[2px] p-3 border-l-2 border-l-orange-500">
              <div className="flex items-center justify-between gap-2 mb-2">
                <div className="text-xs font-bold text-[var(--accent-tangerine)] truncate">
                  B: {data.model_b.name_vi}
                </div>
                <span className="text-[10px] font-mono text-[var(--text-muted)]">{data.model_b.n_trades} lệnh</span>
              </div>
              <div className="grid grid-cols-4 gap-2 font-mono-tabular text-right">
                <div className="text-left">
                  <div className="text-[10px] text-[var(--text-muted)]">WinRate</div>
                  <div className="text-xs font-bold">{formatPct(data.model_b.win_rate)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Kỳ vọng</div>
                  <div className="text-xs font-bold">{formatSignedBps(data.model_b.expectancy_bps)} bps</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Sharpe</div>
                  <div className="text-xs font-bold">{data.model_b.sharpe_annualized.toFixed(2)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Tổng Lãi</div>
                  <div className="text-xs font-bold">{formatPct(data.model_b.total_net_return)}</div>
                </div>
              </div>
            </div>
          </div>

          {/* Equity Curve Chart */}
          <div className="workstation-pane rounded-[2px] p-3">
            <div className="flex items-center justify-between mb-2 pb-2 border-b border-[var(--border-hairline)]">
              <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
                <GitCompare className="w-4 h-4 text-[var(--accent-tangerine)]" />
                Đường Cong Vốn Chuẩn Hóa (Base 100 • Đã Trừ Phí 35 bps &amp; Khớp T+1)
              </div>
              <span className="text-[10px] font-mono text-[var(--text-muted)]">
                {data.equity_curve.length} điểm lấy mẫu
              </span>
            </div>
            {chartOption && (
              <ReactECharts option={chartOption} style={{ height: '320px', width: '100%' }} notMerge />
            )}
          </div>
        </>
      )}
    </div>
  )
}
