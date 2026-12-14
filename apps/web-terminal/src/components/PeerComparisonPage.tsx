import React, { useMemo, useRef, useState } from 'react'
import { ALL_BANK_SYMBOLS, getUnifiedTimeHorizons, LAKEHOUSE_ANCHOR_DATE } from '../api'
import type { BankLeaderboardItem } from '../api'
import { useLeaderboard, useSectorPulse } from '../queries/useMarketData'
import { useCockpitFilterStore } from '../context/useCockpitFilterStore'
import { CamelsRadarChart } from './CamelsRadarChart'
import { PeerPerformanceChart } from './PeerPerformanceChart'
import { DrawdownUnderwaterChart } from './DrawdownUnderwaterChart'
import { CorrelationMatrixHeatmap } from './CorrelationMatrixHeatmap'
import {
  GitCompare,
  X,
  Sparkles,
  ArrowRight,
  CheckCircle2,
  Calendar,
  RotateCcw,
} from 'lucide-react'

interface PeerComparisonPageProps {
  onDrillThrough?: (symbol: string) => void
}

const DEFAULT_COMPARISON_SYMBOLS = ['VCB', 'TCB', 'BID']

function isSameCohort(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((sym, idx) => sym === b[idx])
}

const PRESETS = [
  {
    name: 'Big 4 Ngân hàng Nhà nước',
    symbols: ['VCB', 'BID', 'CTG'],
  },
  {
    name: 'Top CASA & Bán lẻ',
    symbols: ['TCB', 'MBB', 'ACB', 'VPB'],
  },
  {
    name: 'Tăng trưởng tín dụng bứt phá',
    symbols: ['HDB', 'LPB', 'VIB', 'STB'],
  },
]

export const PeerComparisonPage: React.FC<PeerComparisonPageProps> = ({ onDrillThrough }) => {
  const {
    comparisonSymbols,
    setComparisonSymbols,
    addComparisonSymbol,
    removeComparisonSymbol,
    triggerDrillThrough,
  } = useCockpitFilterStore()

  // Nạp toàn bộ 27 ngân hàng và kỳ BCTC hiện hành
  const { data: allBanks = [], isLoading } = useLeaderboard()
  const { data: sectorPulse } = useSectorPulse()

  // Đồng bộ khung thời gian giữa các biểu đồ (Time Slider & Slicers)
  const anchorDate = useMemo(() => {
    const match = sectorPulse?.market_period?.match(/\d{4}-\d{2}-\d{2}/)
    return match ? match[0] : LAKEHOUSE_ANCHOR_DATE
  }, [sectorPulse?.market_period])

  const timeHorizons = useMemo(() => getUnifiedTimeHorizons(anchorDate), [anchorDate])
  const [selectedHorizon, setSelectedHorizon] = useState<string>('YTD')
  const horizonContainerRef = useRef<HTMLDivElement>(null)
  const isDefaultCohort = isSameCohort(comparisonSymbols, DEFAULT_COMPARISON_SYMBOLS)

  const handleHorizonKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return
    e.preventDefault()
    const offset = e.key === 'ArrowRight' ? 1 : -1
    const nextIdx = (idx + offset + timeHorizons.length) % timeHorizons.length
    const nextHorizon = timeHorizons[nextIdx]
    setSelectedHorizon(nextHorizon.label)
    const nextBtn = horizonContainerRef.current?.querySelector<HTMLButtonElement>(
      `[data-horizon="${nextHorizon.label}"]`
    )
    nextBtn?.focus()
  }

  const startDate = useMemo(() => {
    const found = timeHorizons.find((h) => h.label === selectedHorizon)
    return found ? found.date : '2026-01-01'
  }, [timeHorizons, selectedHorizon])

  // Lọc thông tin của các ngân hàng được chọn
  const selectedBanks = useMemo(() => {
    return comparisonSymbols
      .map((sym) => allBanks.find((b) => b.symbol === sym))
      .filter((b): b is BankLeaderboardItem => Boolean(b))
  }, [comparisonSymbols, allBanks])

  // Ngân hàng chưa được chọn để thêm vào danh sách
  const availableToAdd = useMemo(() => {
    return ALL_BANK_SYMBOLS.filter((sym) => !comparisonSymbols.includes(sym))
  }, [comparisonSymbols])

  const handleSelectBankToDrill = (symbol: string) => {
    triggerDrillThrough(symbol, 'comparison')
    onDrillThrough?.(symbol)
  }

  // Định dạng hiển thị
  const formatTy = (val: number | null | undefined) =>
    val != null ? `${Math.round(val / 1e9).toLocaleString('vi-VN')} tỷ` : '—'
  const formatKTy = (val: number | null | undefined) =>
    val != null ? `${(val / 1e12).toFixed(1)}k tỷ` : '—'
  const formatPct = (val: number | null | undefined) =>
    val != null ? `${val.toFixed(2)}%` : '—'
  const formatNum = (val: number | null | undefined) =>
    val != null ? val.toFixed(2) : '—'

  // Highlight Best / Worst Performer helper
  const getHighlightClass = (
    val: number | null | undefined,
    allVals: (number | null | undefined)[],
    direction: 'higher' | 'lower' | 'neutral' = 'higher'
  ) => {
    if (direction === 'neutral' || val == null || selectedBanks.length < 2) return ''
    const validVals = allVals.filter((v): v is number => v != null && !Number.isNaN(v))
    if (validVals.length < 2) return ''
    const max = Math.max(...validVals)
    const min = Math.min(...validVals)
    if (max === min) return ''
    if (direction === 'higher') {
      if (val === max) return 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 font-bold px-1.5 py-0.5 rounded-[2px]'
      if (val === min) return 'bg-rose-500/10 text-rose-700 dark:text-rose-400 font-medium px-1.5 py-0.5 rounded-[2px]'
    } else if (direction === 'lower') {
      if (val === min) return 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 font-bold px-1.5 py-0.5 rounded-[2px]'
      if (val === max) return 'bg-rose-500/10 text-rose-700 dark:text-rose-400 font-medium px-1.5 py-0.5 rounded-[2px]'
    }
    return ''
  }

  if (isLoading) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="bg-white dark:bg-[var(--bg-surface)] rounded-[2px] p-6 border border-slate-200 dark:border-[var(--border-hairline)] h-28" />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="bg-white dark:bg-[var(--bg-surface)] rounded-[2px] p-6 border border-slate-200 dark:border-[var(--border-hairline)] h-80" />
          <div className="bg-white dark:bg-[var(--bg-surface)] rounded-[2px] p-6 border border-slate-200 dark:border-[var(--border-hairline)] h-80" />
        </div>
        <div className="bg-white dark:bg-[var(--bg-surface)] rounded-[2px] p-6 border border-slate-200 dark:border-[var(--border-hairline)] h-96" />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* 1. Header & Slicers Bar */}
      <div className="workstation-pane p-3.5 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-3 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2.5">
          <div className="flex items-center space-x-2.5">
            <div className="p-1.5 rounded-[2px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)]">
              <GitCompare className="w-4 h-4" />
            </div>
            <div>
              <h1 className="text-sm font-bold text-slate-900 dark:text-slate-100 uppercase tracking-wider font-mono-tabular">
                So sánh đối chuẩn ngân hàng
              </h1>
              <p className="text-[10px] text-[var(--text-muted)] font-mono-tabular">
                Đối chiếu đa chiều 2 đến 5 ngân hàng theo mô hình CAMELS, hiệu suất giá chuẩn hóa Base 100 và ma trận tương quan
              </p>
            </div>
          </div>

          {/* Quick Presets */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-mono-tabular text-[var(--text-muted)] mr-1 flex items-center gap-1">
              <Sparkles className="w-3 h-3 text-[var(--accent-gold)]" aria-hidden="true" /> Nhóm gợi ý:
            </span>
            {PRESETS.map((p) => {
              const isPresetActive = isSameCohort(comparisonSymbols, p.symbols)
              return (
                <button
                  key={p.name}
                  type="button"
                  aria-pressed={isPresetActive}
                  onClick={() => setComparisonSymbols(p.symbols)}
                  className={`px-2.5 py-1 rounded-[3px] text-[11px] font-mono-tabular transition cursor-pointer border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
                    isPresetActive
                      ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-[var(--accent-tangerine)] shadow-xs'
                      : 'font-medium bg-slate-100 hover:bg-slate-200 text-slate-700 border-slate-200 dark:bg-[var(--bg-elevated)] dark:hover:bg-[var(--bg-hover)] dark:text-slate-300 dark:border-[var(--border-hairline)]'
                  }`}
                >
                  {p.name}
                </button>
              )
            })}
            <button
              type="button"
              disabled={isDefaultCohort}
              onClick={() => setComparisonSymbols(DEFAULT_COMPARISON_SYMBOLS)}
              title="Khôi phục bộ 3 mã mặc định (VCB, TCB, BID)"
              className="px-2.5 py-1 rounded-[3px] text-[11px] font-mono-tabular font-semibold border border-slate-200 dark:border-[var(--border-hairline)] bg-white dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed inline-flex items-center gap-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)]"
            >
              <RotateCcw className="w-3 h-3" aria-hidden="true" />
              <span>Đặt lại mặc định</span>
            </button>
          </div>
        </div>

        {/* Selected Bank Tags & Selector */}
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-mono-tabular text-[var(--text-muted)]">
            Ngân hàng so sánh ({comparisonSymbols.length}/5):
          </span>

          {comparisonSymbols.map((sym) => (
            <div
              key={sym}
              className="flex items-center space-x-1 bg-amber-50 dark:bg-[var(--bg-elevated)] border border-amber-200 dark:border-[var(--border-hairline)] text-amber-800 dark:text-[var(--accent-tangerine)] pl-2.5 pr-1 py-0.5 rounded-[2px] text-xs font-mono-tabular font-bold shadow-xs"
            >
              <span>{sym}</span>
              {comparisonSymbols.length > 2 && (
                <button
                  type="button"
                  onClick={() => removeComparisonSymbol(sym)}
                  className="hover:text-rose-700 dark:hover:text-rose-400 transition w-6 h-6 inline-flex items-center justify-center rounded-[2px] cursor-pointer"
                  title={`Xóa ${sym}`}
                  aria-label={`Xóa ${sym}`}
                >
                  <X className="w-3 h-3" aria-hidden="true" />
                </button>
              )}
            </div>
          ))}

          {/* Add Bank Dropdown */}
          {comparisonSymbols.length < 5 && (
            <div className="relative inline-flex items-center">
              <select
                aria-label="Thêm ngân hàng vào danh sách so sánh"
                value=""
                onChange={(e) => {
                  if (e.target.value) addComparisonSymbol(e.target.value)
                }}
                className="bg-white dark:bg-[var(--bg-elevated)] border border-dashed border-slate-300 dark:border-[var(--border-hairline)] text-slate-700 dark:text-slate-300 font-mono-tabular text-xs rounded-[3px] px-2.5 py-1 min-h-[28px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] cursor-pointer hover:border-slate-400 dark:hover:border-slate-500 transition"
              >
                <option value="" disabled>
                  + Thêm ngân hàng ({availableToAdd.length})
                </option>
                {availableToAdd.map((sym) => (
                  <option key={sym} value={sym} className="bg-white dark:bg-[var(--bg-canvas)] text-slate-900 dark:text-slate-200">
                    {sym}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>

      {/* 1B. MASTER TIME SLIDER & UNIFIED HORIZON CONTROL DECK */}
      <div className="workstation-pane p-3 shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center space-x-2.5">
          <div className="p-1.5 rounded-[2px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/20">
            <Calendar className="w-3.5 h-3.5" />
          </div>
          <div>
            <div className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase font-mono-tabular tracking-wider flex items-center gap-2">
              <span>Khung thời gian phân tích</span>
              <span className="text-[10px] font-normal px-1.5 py-0.5 rounded-[2px] bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-[var(--bull-mint)] border border-emerald-200 dark:border-emerald-800/40">
                Đồng bộ DataZoom
              </span>
            </div>
            <div className="text-[10px] text-[var(--text-muted)] font-mono-tabular flex items-center gap-1.5 mt-0.5">
              <span>Mốc xuất phát:</span>
              <span className="px-1.5 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-elevated)] text-slate-700 dark:text-slate-300 font-bold border border-slate-200 dark:border-[var(--border-hairline)]">
                {startDate}
              </span>
              <span>➔</span>
              <span className="px-1.5 py-0.5 rounded-[2px] bg-sky-50 dark:bg-sky-950/30 text-sky-700 dark:text-[#38bdf8] font-bold border border-sky-200 dark:border-sky-800/40">
                {anchorDate}
              </span>
              <span className="text-[var(--text-muted)] font-semibold">({selectedHorizon})</span>
            </div>
          </div>
        </div>

        {/* Master Horizon Slicers (1T, 3T, 6T, 1N, 3N, 5N, YTD, Tất cả) */}
        <div
          ref={horizonContainerRef}
          className="flex items-center gap-1 p-1 bg-slate-100 dark:bg-[var(--bg-elevated)] rounded-[3px] border border-slate-200 dark:border-[var(--border-hairline)] overflow-x-auto"
        >
          {timeHorizons.map((h, idx) => {
            const isActive = selectedHorizon === h.label
            return (
              <button
                key={h.label}
                type="button"
                data-horizon={h.label}
                aria-pressed={isActive}
                onClick={() => setSelectedHorizon(h.label)}
                onKeyDown={(e) => handleHorizonKeyDown(e, idx)}
                className={`px-2.5 py-1 min-h-[24px] text-[11px] font-mono-tabular font-bold rounded-[3px] transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
                  isActive
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] shadow-xs font-semibold'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200 hover:bg-slate-200/60 dark:hover:bg-[var(--bg-hover)]'
                }`}
              >
                {h.label}
              </button>
            )
          })}
        </div>
      </div>

      {/* 2. Charts Grid (Radar & Performance) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Radar CAMELS */}
        <div className="workstation-pane p-4 shadow-xs flex flex-col h-full min-h-[360px]">
          <CamelsRadarChart selectedBanks={selectedBanks} />
        </div>

        {/* Normalized Base 100 Performance */}
        <div className="min-h-[360px]">
          <PeerPerformanceChart
            symbols={comparisonSymbols}
            startDate={startDate}
            selectedHorizon={selectedHorizon}
            onHorizonChange={setSelectedHorizon}
            hideHorizonSelector={true}
          />
        </div>
      </div>

      {/* 2B. ADVANCED RISK & CO-MOVEMENT CHARTS: UNDERWATER DRAWDOWN & CORRELATION HEATMAP */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <DrawdownUnderwaterChart symbols={comparisonSymbols} startDate={startDate} />
        <CorrelationMatrixHeatmap symbols={comparisonSymbols} startDate={startDate} />
      </div>

      {/* 3. Head-to-Head Comparison Matrix Table */}
      <div className="workstation-pane p-4 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2.5">
          <div className="flex items-center space-x-2">
            <div className="p-1.5 rounded-[2px] bg-emerald-500/10 text-emerald-700 dark:text-emerald-400">
              <CheckCircle2 className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-xs font-bold text-slate-900 dark:text-slate-100 uppercase tracking-wider font-mono-tabular">
                Bảng đối chiếu chỉ tiêu tài chính
              </h3>
              <p className="text-[10px] text-[var(--text-muted)] font-mono-tabular flex flex-wrap items-center gap-2">
                <span>Đối chiếu 18 chỉ tiêu tài chính và an toàn vốn định lượng</span>
                <span>•</span>
                <span className="inline-flex items-center gap-1">
                  <span className="w-2 h-2 rounded-[1px] bg-emerald-500 inline-block"></span> Tốt nhất
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="w-2 h-2 rounded-[1px] bg-rose-500 inline-block"></span> Thấp nhất
                </span>
              </p>
            </div>
          </div>
          <span className="text-[10px] font-mono-tabular text-[var(--text-muted)]">
            Dữ liệu BCTC kỳ {sectorPulse?.bctc_period || 'Mới nhất'}
          </span>
        </div>

        {/* Table Container */}
        <div className="overflow-x-auto">
          <table className="w-full text-xs font-mono-tabular border-collapse">
            <thead>
              <tr className="border-b border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50 dark:bg-[var(--bg-elevated)] text-slate-600 dark:text-slate-400">
                <th scope="col" className="py-2.5 px-3 text-left font-bold w-1/4">CHỈ TIÊU SO SÁNH</th>
                {selectedBanks.map((b) => (
                  <th scope="col" key={b.symbol} className="py-2.5 px-3 text-right font-bold">
                    <div className="flex items-center justify-end space-x-1.5">
                      <span className="text-slate-900 dark:text-slate-100 text-sm font-bold">{b.symbol}</span>
                      <button
                        type="button"
                        onClick={() => handleSelectBankToDrill(b.symbol)}
                        className="text-amber-800 dark:text-[var(--accent-tangerine)] hover:text-amber-700 min-w-[24px] min-h-[24px] inline-flex items-center justify-center rounded-[3px] transition cursor-pointer"
                        title={`Phân tích kỹ thuật ${b.symbol}`}
                        aria-label={`Phân tích kỹ thuật ${b.symbol}`}
                      >
                        <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                      </button>
                    </div>
                    <span className="text-[10px] font-normal text-[var(--text-muted)] block truncate max-w-[120px] ml-auto">
                      {b.bank_name}
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)]">
              {/* Nhóm 1: Định Giá & Thị Trường */}
              <tr className="bg-slate-50/70 dark:bg-[var(--bg-elevated)]/60">
                <td
                  colSpan={selectedBanks.length + 1}
                  className="py-1.5 px-3 text-[10px] uppercase font-bold text-amber-800 dark:text-[var(--accent-tangerine)] tracking-wider"
                >
                  1. Định Giá & Thị Trường
                </td>
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Thị giá đóng cửa (Close)</td>
                {selectedBanks.map((b) => (
                  <td key={b.symbol} className="py-2 px-3 text-right font-bold text-slate-900 dark:text-slate-100 tabular-nums">
                    {b.close != null
                      ? `${(b.close < 500 ? Math.round(b.close * 1000) : Math.round(b.close)).toLocaleString('vi-VN')} đ`
                      : '—'}
                  </td>
                ))}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Thay đổi phiên gần nhất</td>
                {selectedBanks.map((b) => (
                  <td
                    key={b.symbol}
                    className={`py-2 px-3 text-right font-bold tabular-nums ${
                      (b.daily_change_pct ?? 0) >= 0 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'
                    }`}
                  >
                    {b.daily_change_pct != null
                      ? `${b.daily_change_pct >= 0 ? '+' : ''}${b.daily_change_pct.toFixed(2)}%`
                      : '—'}
                  </td>
                ))}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Vốn hóa thị trường (Market Cap)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.market_cap)
                  const hl = getHighlightClass(b.market_cap, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>
                        {b.market_cap != null && b.market_cap > 0
                          ? `${Math.round(b.market_cap).toLocaleString('vi-VN')} tỷ`
                          : '—'}
                      </span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Định giá P/E (LTM)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => (x.pe && x.pe > 0 ? x.pe : null))
                  const hl = b.pe && b.pe > 0 ? getHighlightClass(b.pe, allVals, 'lower') : ''
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{b.pe != null ? `${formatNum(b.pe)}x` : '—'}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Định giá P/B (MRQ)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.pb)
                  const hl = getHighlightClass(b.pb, allVals, 'lower')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{b.pb != null ? `${formatNum(b.pb)}x` : '—'}</span>
                    </td>
                  )
                })}
              </tr>

              {/* Nhóm 2: Sinh Lời & Hiệu Quả */}
              <tr className="bg-slate-50/70 dark:bg-[var(--bg-surface-subtle)]/60">
                <td
                  colSpan={selectedBanks.length + 1}
                  className="py-1.5 px-3 text-[10px] uppercase font-bold text-emerald-700 dark:text-emerald-400 tracking-wider"
                >
                  2. Hiệu Quả Sinh Lời & Kinh Doanh
                </td>
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tỷ suất sinh lời ROE (% TTM)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.roe)
                  const hl = getHighlightClass(b.roe, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums font-bold">
                      <span className={hl || 'text-emerald-700 dark:text-emerald-400'}>{formatPct(b.roe)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tỷ suất sinh lời ROA (% TTM)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.roa)
                  const hl = getHighlightClass(b.roa, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.roa)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Biên lãi thuần NIM (%)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.nim)
                  const hl = getHighlightClass(b.nim, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.nim)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tỷ lệ chi phí / thu nhập (CIR %)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.cir)
                  const hl = getHighlightClass(b.cir, allVals, 'lower')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.cir)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">LNST 4 quý (TTM)</td>
                {selectedBanks.map((b) => {
                  const val = b.net_profit_ttm ?? b.net_profit
                  const allVals = selectedBanks.map((x) => x.net_profit_ttm ?? x.net_profit)
                  const hl = getHighlightClass(val, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right font-bold text-slate-900 dark:text-slate-100 tabular-nums">
                      <span className={hl || undefined}>{formatTy(val)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">LNST Quý gần nhất</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.net_profit)
                  const hl = getHighlightClass(b.net_profit, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatTy(b.net_profit)}</span>
                    </td>
                  )
                })}
              </tr>

              {/* Nhóm 3: Chất Lượng Tài Sản & An Toàn Vốn */}
              <tr className="bg-slate-50/70 dark:bg-[var(--bg-surface-subtle)]/60">
                <td
                  colSpan={selectedBanks.length + 1}
                  className="py-1.5 px-3 text-[10px] uppercase font-bold text-rose-700 dark:text-rose-400 tracking-wider"
                >
                  3. Chất Lượng Tài Sản & An Toàn Vốn
                </td>
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tỷ lệ nợ xấu nội bảng (NPL)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.npl)
                  const hl = getHighlightClass(b.npl, allVals, 'lower')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.npl)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tỷ lệ bao phủ nợ xấu (LLR)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.llr)
                  const hl = getHighlightClass(b.llr, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.llr)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Hệ số an toàn vốn (CAR Basel II)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.car)
                  const hl = getHighlightClass(b.car, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.car)}</span>
                    </td>
                  )
                })}
              </tr>

              {/* Nhóm 4: Thanh Khoản & Cơ Cấu Huy Động */}
              <tr className="bg-slate-50/70 dark:bg-[var(--bg-surface-subtle)]/60">
                <td
                  colSpan={selectedBanks.length + 1}
                  className="py-1.5 px-3 text-[10px] uppercase font-bold text-amber-800 dark:text-amber-400 tracking-wider"
                >
                  4. Thanh Khoản & Cơ Cấu Huy Động
                </td>
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tỷ lệ tiền gửi không kỳ hạn (CASA)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.casa)
                  const hl = getHighlightClass(b.casa, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.casa)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tỷ lệ dư nợ / huy động (LDR Thông tư 22)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.ldr)
                  const hl = getHighlightClass(b.ldr, allVals, 'lower')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right tabular-nums text-slate-800 dark:text-slate-200">
                      <span className={hl || undefined}>{formatPct(b.ldr)}</span>
                    </td>
                  )
                })}
              </tr>

              {/* Nhóm 5: Quy Mô Bảng Cân Đối & Đòn Bẩy */}
              <tr className="bg-slate-50/70 dark:bg-[var(--bg-elevated)]/60">
                <td
                  colSpan={selectedBanks.length + 1}
                  className="py-1.5 px-3 text-[10px] uppercase font-bold text-amber-800 dark:text-[var(--accent-tangerine)] tracking-wider"
                >
                  5. Quy Mô Bảng Cân Đối & Đòn Bẩy
                </td>
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Tổng tài sản (Total Assets)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.total_assets)
                  const hl = getHighlightClass(b.total_assets, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right font-bold text-slate-900 dark:text-slate-100 tabular-nums">
                      <span className={hl || undefined}>{formatKTy(b.total_assets)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Vốn chủ sở hữu (Equity)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.equity)
                  const hl = getHighlightClass(b.equity, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right text-slate-800 dark:text-slate-200 tabular-nums">
                      <span className={hl || undefined}>{formatTy(b.equity)}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">
                  <div className="flex items-center gap-1">
                    <span>Đệm vốn tự có (Vốn CSH / Tổng tài sản)</span>
                    <span className="text-[10px] text-[var(--text-muted)] font-normal">(Tỷ lệ đòn bẩy CSH)</span>
                  </div>
                </td>
                {selectedBanks.map((b) => {
                  const eqRatio = b.equity && b.total_assets ? (b.equity / b.total_assets) * 100 : null
                  const allVals = selectedBanks.map((x) =>
                    x.equity && x.total_assets ? (x.equity / x.total_assets) * 100 : null
                  )
                  const hl = getHighlightClass(eqRatio, allVals, 'higher')
                  return (
                    <td key={b.symbol} className="py-2 px-3 text-right font-bold text-slate-800 dark:text-slate-200 tabular-nums">
                      <span className={hl || undefined}>{eqRatio != null ? `${eqRatio.toFixed(2)}%` : '—'}</span>
                    </td>
                  )
                })}
              </tr>

              {/* Nhóm 6: Điểm Số & Xếp Hạng Định Lượng */}
              <tr className="bg-slate-50/70 dark:bg-[var(--bg-elevated)]/60">
                <td
                  colSpan={selectedBanks.length + 1}
                  className="py-1.5 px-3 text-[10px] uppercase font-bold text-amber-800 dark:text-[var(--accent-gold)] tracking-wider"
                >
                  6. Điểm Số & Xếp Hạng Định Lượng
                </td>
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Điểm Quant Đa Yếu Tố (0–100)</td>
                {selectedBanks.map((b) => {
                  const allVals = selectedBanks.map((x) => x.quant_score)
                  const hl = getHighlightClass(b.quant_score, allVals, 'higher')
                  return (
                    <td
                      key={b.symbol}
                      className="py-2 px-3 text-right font-bold text-amber-800 dark:text-[var(--accent-tangerine)] tabular-nums"
                    >
                      <span className={hl || undefined}>{b.quant_score != null ? `${b.quant_score.toFixed(1)} / 100` : '—'}</span>
                    </td>
                  )
                })}
              </tr>
              <tr>
                <td className="py-2 px-3 text-slate-700 dark:text-slate-300">Xếp hạng định lượng</td>
                {selectedBanks.map((b) => (
                  <td key={b.symbol} className="py-2 px-3 text-right font-bold">
                    <span className="px-2 py-0.5 rounded-[2px] bg-amber-50 dark:bg-[var(--accent-tangerine)]/15 text-amber-800 dark:text-[var(--accent-tangerine)] border border-amber-200 dark:border-[var(--accent-tangerine)]/30 text-[11px]">
                      {b.quant_rating || 'THEO DÕI'}
                    </span>
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
