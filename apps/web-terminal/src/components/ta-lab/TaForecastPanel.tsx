import React, { useMemo, useState } from 'react'
import ReactECharts from '../EChartsCanvas'
import { Activity, AlertTriangle, CheckCircle2, Info, RotateCcw, TrendingUp } from 'lucide-react'
import { useTheme } from '../../context/ThemeContext'
import { useTaForecast } from '../../queries/useTaLab'
import { ChartSkeleton } from '../CockpitSkeleton'
import { formatPValue, formatPct } from './taLabShared'

interface TaForecastPanelProps {
  symbol: string
  timeframe: string
  horizon: number
}

const VOL_REGIME_LABELS: Record<string, { labelVi: string; badgeClass: string }> = {
  LOW: {
    labelVi: 'Biến động thấp',
    badgeClass: 'bg-emerald-500/12 text-emerald-700 dark:text-[var(--bull-mint)] border border-emerald-500/30',
  },
  NORMAL: {
    labelVi: 'Biến động bình thường',
    badgeClass: 'bg-sky-500/12 text-sky-700 dark:text-sky-400 border border-sky-500/30',
  },
  HIGH: {
    labelVi: 'Biến động cao',
    badgeClass: 'bg-rose-500/12 text-rose-700 dark:text-[var(--bear-coral)] border border-rose-500/30',
  },
}

function formatPrice(px: number | null | undefined): string {
  if (px === null || px === undefined || !Number.isFinite(px)) return '—'
  return px.toFixed(2)
}

export const TaForecastPanel: React.FC<TaForecastPanelProps> = ({
  symbol,
  timeframe,
  horizon,
}) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'
  const [selectedModelId, setSelectedModelId] = useState<string>('ENSEMBLE_QUANTILE')
  const effectiveTf = timeframe === '1W' ? '1W' : '1D'
  const isIntradayFallback = timeframe !== '1D' && timeframe !== '1W'

  const { data, isLoading, isError, error, refetch } = useTaForecast(
    symbol,
    effectiveTf,
    horizon,
    selectedModelId,
    true,
  )

  const selectedModel = useMemo(() => {
    if (!data || data.models.length === 0) return null
    return data.models.find((m) => m.model_id === selectedModelId) ?? data.models[0]
  }, [data, selectedModelId])

  const fanChartOption = useMemo(() => {
    if (!data || data.fan_chart.length === 0) return null
    const pts = data.fan_chart
    const labels = pts.map((p) => p.bar_label)
    const actualSeries = pts.map((p) => p.actual_close)
    const oosPredSeries = pts.map((p) => p.oos_pred_close)
    const q50Series = pts.map((p) => p.q50)
    const base80 = pts.map((p) => p.q10)
    const span80 = pts.map((p) =>
      p.q10 !== null && p.q90 !== null ? Number((p.q90 - p.q10).toFixed(4)) : null,
    )
    const base50 = pts.map((p) => p.q25)
    const span50 = pts.map((p) =>
      p.q25 !== null && p.q75 !== null ? Number((p.q75 - p.q25).toFixed(4)) : null,
    )

    const allNums: number[] = []
    for (const p of pts) {
      for (const v of [p.actual_close, p.oos_pred_close, p.q10, p.q90]) {
        if (v !== null && Number.isFinite(v)) allNums.push(v)
      }
    }
    const minVal = allNums.length > 0 ? Math.min(...allNums) : 0
    const maxVal = allNums.length > 0 ? Math.max(...allNums) : 100
    const pad = Math.max((maxVal - minVal) * 0.08, 0.5)

    return {
      backgroundColor: 'transparent',
      grid: { left: 52, right: 20, top: 38, bottom: 32 },
      legend: {
        top: 4,
        right: 8,
        data: ['Giá thực tế', 'Dự báo lịch sử ngoài mẫu', 'Dự báo trung vị (q50)'],
        textStyle: { color: isLight ? '#475569' : '#94a3b8', fontSize: 11 },
      },
      tooltip: {
        trigger: 'axis',
        backgroundColor: isLight ? 'rgba(255,255,255,0.97)' : 'rgba(15, 23, 42, 0.96)',
        borderColor: isLight ? '#cbd5e1' : 'rgba(51, 65, 85, 0.9)',
        textStyle: { color: isLight ? '#0f172a' : '#e2e8f0', fontSize: 12 },
        formatter: (params: Array<{ dataIndex?: number }>) => {
          const idx = params[0]?.dataIndex ?? -1
          const pt = pts[idx]
          if (!pt) return ''
          const lines = [`<div style="font-weight:700;margin-bottom:4px">${pt.bar_label}</div>`]
          if (pt.actual_close !== null) {
            lines.push(`<div>Giá đóng cửa: <b>${formatPrice(pt.actual_close)} nghìn</b></div>`)
          }
          if (pt.oos_pred_close !== null) {
            lines.push(`<div style="color:#f59e0b">Dự báo Walk-Forward: <b>${formatPrice(pt.oos_pred_close)}</b></div>`)
          }
          if (pt.q50 !== null) {
            lines.push(`<div style="color:#38bdf8">Trung vị dự kiến (q50): <b>${formatPrice(pt.q50)}</b></div>`)
          }
          if (pt.q25 !== null && pt.q75 !== null) {
            lines.push(`<div>Vùng tin cậy 50%: <b>${formatPrice(pt.q25)} – ${formatPrice(pt.q75)}</b></div>`)
          }
          if (pt.q10 !== null && pt.q90 !== null) {
            lines.push(`<div>Dải tin cậy 80% (ACI): <b>${formatPrice(pt.q10)} – ${formatPrice(pt.q90)}</b></div>`)
          }
          return lines.join('')
        },
      },
      xAxis: {
        type: 'category',
        data: labels,
        axisLabel: { color: isLight ? '#64748b' : '#94a3b8', fontSize: 10 },
        axisLine: { lineStyle: { color: isLight ? '#cbd5e1' : 'rgba(148,163,184,0.2)' } },
      },
      yAxis: {
        type: 'value',
        name: 'Nghìn VND',
        nameTextStyle: { color: isLight ? '#64748b' : '#94a3b8', fontSize: 10 },
        min: Number((minVal - pad).toFixed(2)),
        max: Number((maxVal + pad).toFixed(2)),
        axisLabel: { color: isLight ? '#64748b' : '#94a3b8', fontSize: 10 },
        splitLine: { lineStyle: { color: isLight ? '#e2e8f0' : 'rgba(148,163,184,0.1)', type: 'dashed' } },
      },
      series: [
        {
          name: 'base80',
          type: 'line',
          stack: 'band80',
          data: base80,
          symbol: 'none',
          lineStyle: { opacity: 0 },
          silent: true,
        },
        {
          name: 'Dải tin cậy 80%',
          type: 'line',
          stack: 'band80',
          data: span80,
          symbol: 'none',
          lineStyle: { opacity: 0 },
          areaStyle: { color: 'rgba(56, 189, 248, 0.16)' },
          silent: true,
        },
        {
          name: 'base50',
          type: 'line',
          stack: 'band50',
          data: base50,
          symbol: 'none',
          lineStyle: { opacity: 0 },
          silent: true,
        },
        {
          name: 'Dải tin cậy 50%',
          type: 'line',
          stack: 'band50',
          data: span50,
          symbol: 'none',
          lineStyle: { opacity: 0 },
          areaStyle: { color: 'rgba(14, 165, 233, 0.30)' },
          silent: true,
        },
        {
          name: 'Giá thực tế',
          type: 'line',
          data: actualSeries,
          showSymbol: false,
          lineStyle: { width: 2, color: isLight ? '#0f172a' : '#e2e8f0' },
          itemStyle: { color: isLight ? '#0f172a' : '#e2e8f0' },
        },
        {
          name: 'Dự báo lịch sử ngoài mẫu',
          type: 'line',
          data: oosPredSeries,
          connectNulls: false,
          showSymbol: true,
          symbolSize: 5,
          lineStyle: { width: 1.5, type: 'dotted', color: '#f59e0b' },
          itemStyle: { color: '#f59e0b' },
        },
        {
          name: 'Dự báo trung vị (q50)',
          type: 'line',
          data: q50Series,
          showSymbol: true,
          symbolSize: 5,
          lineStyle: { width: 2.2, type: 'dashed', color: '#0ea5e9' },
          itemStyle: { color: '#0ea5e9' },
        },
      ],
    }
  }, [data, isLight])

  if (isLoading) {
    return (
      <ChartSkeleton
        heightClass="h-[460px]"
        label={`Đang tải kết quả dự báo Walk-Forward cho ${symbol} (${effectiveTf}, H=${horizon})...`}
      />
    )
  }

  if (isError || !data || !selectedModel) {
    return (
      <div className="workstation-pane rounded-[2px] p-6 text-center space-y-2">
        <div className="text-xs font-bold text-rose-700 dark:text-[var(--bear-coral)]">
          Chưa thể tải dữ liệu dự báo chuỗi thời gian cho {symbol}
        </div>
        <p className="text-[11px] text-[var(--text-muted)]">
          {error instanceof Error ? error.message : 'Vui lòng thử lại sau.'}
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
    )
  }

  const volMeta = VOL_REGIME_LABELS[selectedModel.vol_regime] ?? VOL_REGIME_LABELS.NORMAL
  const deltaMedianPct =
    selectedModel.last_close > 0
      ? ((selectedModel.pred_price_q50 / selectedModel.last_close) - 1) * 100
      : 0

  return (
    <div className="space-y-4" data-testid="ta-forecast-panel">
      {isIntradayFallback && (
        <div className="px-3 py-2 rounded-[2px] border border-sky-500/30 bg-sky-500/10 text-[11px] text-[var(--text-secondary)] flex items-center gap-2">
          <Info className="w-3.5 h-3.5 text-sky-500 shrink-0" />
          <span>
            Dự báo chuỗi thời gian Walk-Forward áp dụng cho khung Ngày (1D) và Tuần (1W); đang tự động hiển thị khung <strong>1D</strong>.
          </span>
        </div>
      )}

      {/* Row 1: Reality Check vs Random Walk + 3 Beginner KPI Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <div
          className={`lg:col-span-5 workstation-pane rounded-[2px] p-3 border ${
            selectedModel.beats_random_walk
              ? 'border-emerald-500/40 bg-emerald-500/8'
              : 'border-amber-500/40 bg-amber-500/8'
          } flex flex-col justify-between`}
        >
          <div>
            <div
              className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]"
              title="So sánh sai số ngoài mẫu với Bước đi ngẫu nhiên (Meese & Rogoff, 1983) bằng kiểm định Diebold-Mariano"
            >
              Kiểm Chứng Thực Tế vs Ngẫu Nhiên · {symbol} ({effectiveTf}, H={horizon})
            </div>
            <div className="mt-1 flex items-center gap-2">
              {selectedModel.beats_random_walk ? (
                <CheckCircle2 className="w-5 h-5 text-emerald-700 dark:text-[var(--bull-mint)] shrink-0" />
              ) : (
                <AlertTriangle className="w-5 h-5 text-amber-700 dark:text-[var(--warn-amber)] shrink-0" />
              )}
              <h2 className="text-sm font-bold text-[var(--text-primary)]">
                {selectedModel.beats_random_walk
                  ? 'Mô hình có độ chính xác nhỉnh hơn đoán ngẫu nhiên'
                  : 'Chưa đủ bằng chứng thắng Bước Đi Ngẫu Nhiên'}
              </h2>
            </div>
            <p className="mt-1.5 text-xs text-[var(--text-secondary)] leading-relaxed">
              {selectedModel.beats_random_walk
                ? `${selectedModel.model_name_vi} giảm được sai số bình phương so với Random Walk trên ${selectedModel.n_oos_evals} điểm kiểm thử ngoài mẫu (DM p = ${formatPValue(selectedModel.dm_pvalue_vs_rw)}).`
                : `Trên ${selectedModel.n_oos_evals} lần chạy thử lùi thời gian (Walk-Forward), sai số của mô hình này chưa thấp hơn rõ rệt so với giả định giá đi ngẫu nhiên (DM p = ${formatPValue(selectedModel.dm_pvalue_vs_rw)}). Chỉ nên dùng dải biên độ bên cạnh để ước lượng rủi ro.`}
            </p>
          </div>
          <div className="mt-2.5 pt-2 border-t border-[var(--border-hairline)] text-[11px] font-mono-tabular text-[var(--text-muted)]">
            Số điểm kiểm thử ngoài mẫu: <strong className="text-[var(--text-primary)]">{selectedModel.n_oos_evals}</strong> · Đúng chiều tăng/giảm: <strong className="text-[var(--text-primary)]">{formatPct(selectedModel.directional_accuracy)}</strong>
          </div>
        </div>

        <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between">
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              Dự Báo Trung Vị T+{horizon}
            </div>
            <div className="my-1">
              <span className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)]">
                {formatPrice(selectedModel.pred_price_q50)}
              </span>
              <span className="text-xs text-[var(--text-muted)] ml-1">nghìn</span>
            </div>
            <div className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">
              So với giá cuối ({formatPrice(selectedModel.last_close)}):{' '}
              <strong
                className={
                  deltaMedianPct >= 0
                    ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                    : 'text-rose-700 dark:text-[var(--bear-coral)]'
                }
              >
                {deltaMedianPct >= 0 ? '+' : ''}
                {deltaMedianPct.toFixed(2)}%
              </strong>
            </div>
          </div>

          <div
            className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between"
            title="Adaptive Conformal Inference (Gibbs & Candès, NeurIPS 2021) hiệu chuẩn độ phủ thực tế của dải 80%"
          >
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              Dải Tin Cậy 80% (q10–q90)
            </div>
            <div className="my-1 text-lg font-bold font-mono-tabular text-[var(--text-primary)]">
              {formatPrice(selectedModel.pred_price_q10)} – {formatPrice(selectedModel.pred_price_q90)}
            </div>
            {(() => {
              const q10 = selectedModel.pred_price_q10
              const q50 = selectedModel.pred_price_q50
              const q90 = selectedModel.pred_price_q90
              const cur = selectedModel.last_close
              const minVal = Math.min(q10, cur)
              const maxVal = Math.max(q90, cur)
              const span = maxVal - minVal > 0 ? maxVal - minVal : 1
              const pct = (v: number) => Math.max(0, Math.min(100, ((v - minVal) / span) * 100))
              const q10Pos = pct(q10)
              const q90Pos = pct(q90)
              const curPos = pct(cur)
              const q50Pos = pct(q50)
              return (
                <div data-testid="forecast-range-meter" className="mt-1 mb-1.5 space-y-1">
                  <div className="relative h-2 rounded-full bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] overflow-visible">
                    <div
                      className="absolute top-0 bottom-0 rounded-full bg-emerald-500/35 dark:bg-[var(--bull-mint)]/35"
                      style={{ left: `${q10Pos}%`, width: `${Math.max(4, q90Pos - q10Pos)}%` }}
                    />
                    <span
                      title={`Giá hiện tại: ${formatPrice(cur)}`}
                      className="absolute -top-0.5 w-1.5 h-3 -ml-[3px] rounded-[1px] bg-[var(--text-secondary)]"
                      style={{ left: `${curPos}%` }}
                    />
                    <span
                      title={`Trung vị dự báo (q50): ${formatPrice(q50)}`}
                      className="absolute -top-0.5 w-2 h-3 -ml-1 rounded-[1px] bg-[var(--accent-tangerine)]"
                      style={{ left: `${q50Pos}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[9.5px] font-mono-tabular text-[var(--text-muted)]">
                    <span>q10: {formatPrice(q10)}</span>
                    <span className="text-[var(--accent-tangerine)] font-semibold">q50: {formatPrice(q50)}</span>
                    <span>q90: {formatPrice(q90)}</span>
                  </div>
                </div>
              )
            })()}
            <div className="text-[11px] font-mono-tabular text-[var(--text-secondary)]">
              Độ phủ thực tế ngoài mẫu: <strong>{formatPct(selectedModel.coverage_80)}</strong>
            </div>
          </div>

          <div
            className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between"
            title="Dự báo biến động quy năm theo mô hình Log-HAR-RV (Corsi 2009; Brini 2026)"
          >
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] flex items-center gap-1">
              <Activity className="w-3 h-3 text-[var(--accent-tangerine)]" />
              Rủi Ro Biến Động (Log-HAR-RV)
            </div>
            <div className="my-1 text-2xl font-bold font-mono-tabular text-[var(--text-primary)]">
              {formatPct(selectedModel.expected_vol_annualized)}
              <span className="text-[10px] font-normal text-[var(--text-muted)] ml-1">/năm</span>
            </div>
            <span className={`inline-flex w-fit px-1.5 py-0.5 text-[10px] font-semibold rounded-[2px] ${volMeta.badgeClass}`}>
              {volMeta.labelVi}
            </span>
          </div>
        </div>
      </div>

      {/* Row 2: Model Switcher + ECharts Fan Chart */}
      <div className="workstation-pane rounded-[2px] p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-hairline)]">
          <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
            <TrendingUp className="w-4 h-4 text-sky-500" />
            Biểu Đồ Vùng Dự Báo Fan Chart 50% &amp; 80% ({selectedModel.model_name_vi})
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {data.models.map((m) => (
              <button
                key={m.model_id}
                type="button"
                onClick={() => setSelectedModelId(m.model_id)}
                className={`px-2 py-1 text-[11px] rounded-[2px] cursor-pointer transition ${
                  selectedModel.model_id === m.model_id
                    ? 'bg-[var(--accent-tangerine)] text-white font-semibold'
                    : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {m.model_id.replace('_', ' ')}
              </button>
            ))}
          </div>
        </div>

        {fanChartOption && (
          <div className="h-[310px] w-full">
            <ReactECharts
              option={fanChartOption}
              style={{ height: '100%', width: '100%' }}
              notMerge
            />
          </div>
        )}
      </div>

      {/* Row 3: Walk-Forward Out-of-Sample Benchmark Table */}
      <div className="workstation-pane rounded-[2px] overflow-hidden">
        <div className="p-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] flex items-center justify-between gap-2">
          <span className="text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
            Bảng Đối Chứng 5 Mô Hình Ngoài Mẫu (Walk-Forward)
          </span>
          <span className="text-[10px] font-mono text-[var(--text-muted)]">
            Expanding Origin · Chống rò rỉ dữ liệu tương lai
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead className="bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)] text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              <tr>
                <th className="py-2 px-3 text-left">Mô hình</th>
                <th className="py-2 px-2 text-right">Dự báo T+{horizon}</th>
                <th className="py-2 px-2 text-right">Dải 80% (q10–q90)</th>
                <th className="py-2 px-2 text-right" title="Sai số bình phương trung bình (bps) — càng thấp càng chính xác">
                  RMSE (bps)
                </th>
                <th className="py-2 px-2 text-right" title="Sai số tuyệt đối trung bình (bps) — càng thấp càng tốt">
                  MAE (bps)
                </th>
                <th className="py-2 px-2 text-right" title="Tỷ lệ dự báo đúng chiều tăng hoặc giảm">
                  Đúng hướng
                </th>
                <th className="py-2 px-2 text-right" title="Tỷ lệ giá thực tế rơi vào vùng tin cậy 80%">
                  Độ phủ 80%
                </th>
                <th className="py-2 px-2 text-right" title="Kiểm định Diebold-Mariano so với Random Walk (< 0.10 là vượt trội)">
                  DM p-value
                </th>
                <th className="py-2 px-3 text-center">So với Ngẫu nhiên</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-hairline)]">
              {data.models.map((m) => {
                const isActive = m.model_id === selectedModel.model_id
                return (
                  <tr
                    key={m.model_id}
                    onClick={() => setSelectedModelId(m.model_id)}
                    className={`kestro-table-row h-[38px] cursor-pointer ${
                      isActive ? 'bg-[var(--accent-tangerine-soft)]/50' : 'hover:bg-[var(--bg-hover)]'
                    }`}
                  >
                    <td className="py-1.5 px-3 text-left font-medium text-[var(--text-primary)]">
                      <div>{m.model_name_vi}</div>
                      <div className="text-[10px] font-mono text-[var(--text-muted)]">{m.model_id}</div>
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular font-bold">
                      {formatPrice(m.pred_price_q50)}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-secondary)]">
                      {formatPrice(m.pred_price_q10)} – {formatPrice(m.pred_price_q90)}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">{m.rmse_bps.toFixed(1)}</td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">{m.mae_bps.toFixed(1)}</td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">{formatPct(m.directional_accuracy)}</td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">{formatPct(m.coverage_80)}</td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular">
                      {m.model_id === 'RW_BASELINE' ? '—' : formatPValue(m.dm_pvalue_vs_rw)}
                    </td>
                    <td className="py-1.5 px-3 text-center whitespace-nowrap">
                      {m.model_id === 'RW_BASELINE' ? (
                        <span className="px-1.5 py-0.5 text-[10px] font-mono rounded-[2px] bg-slate-500/12 text-[var(--text-muted)]">
                          Mốc đối chứng
                        </span>
                      ) : m.beats_random_walk ? (
                        <span className="px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] bg-emerald-500/12 text-emerald-700 dark:text-[var(--bull-mint)]">
                          Vượt Random Walk
                        </span>
                      ) : (
                        <span className="px-1.5 py-0.5 text-[10px] font-mono rounded-[2px] bg-amber-500/12 text-amber-800 dark:text-[var(--warn-amber)]">
                          Chưa thắng ngẫu nhiên
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

export default TaForecastPanel
