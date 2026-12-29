import React, { useMemo, useState } from 'react'
import ReactECharts from './EChartsCanvas'
import type { BankLeaderboardItem } from '../api'
import { useTheme } from '../context/ThemeContext'
import { useBankAuditLineage } from '../queries/useFinancials'
import { useSectorPulse } from '../queries/useMarketData'
import { resolveGovernanceAuditSummary } from '../utils/quantMath'
import { ShieldCheck, FileText, ChevronDown, ChevronUp, CheckCircle2 } from 'lucide-react'

interface CamelsRadarChartProps {
  selectedBanks: BankLeaderboardItem[]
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

const FALLBACK_COLORS = ['#ff8a3d', '#f0b541', '#35d49a', '#38bdf8', '#ff6a5c']

const roundOrNull = (val: number | null | undefined, digits: number): number | null => {
  if (typeof val !== 'number' || !Number.isFinite(val)) return null
  return Number(val.toFixed(digits))
}

export const CamelsRadarChart: React.FC<CamelsRadarChartProps> = ({ selectedBanks }) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'
  const [showAuditDrawer, setShowAuditDrawer] = useState(false)

  const primaryBank = selectedBanks[0]
  const { data: lineageData } = useBankAuditLineage(primaryBank?.symbol || 'VCB', showAuditDrawer)
  const { data: sectorPulse } = useSectorPulse()
  const governanceSummary = useMemo(() => resolveGovernanceAuditSummary(lineageData), [lineageData])

  const option = useMemo(() => {
    const indicators = [
      { name: 'C - An toàn Vốn (CAR %)', max: 20 },
      { name: 'A - Bao phủ Nợ (LLR %)', max: 250 },
      { name: 'M - Quản trị (100-CIR %)', max: 80 },
      { name: 'E - Sinh lời (ROE %)', max: 30 },
      { name: 'L - Tiền gửi rẻ (CASA %)', max: 55 },
      { name: 'S - Độ nhạy Lãi (NIM %)', max: 6.0 },
    ]

    const seriesData = selectedBanks.map((b, idx) => {
      const color = SYMBOL_PALETTE[b.symbol] || FALLBACK_COLORS[idx % FALLBACK_COLORS.length]

      const capitalVal =
        b.car ?? (b.equity && b.total_assets ? (b.equity / b.total_assets) * 100 : null)
      const assetVal =
        b.llr ?? (b.npl != null ? Math.max(0, 200 - b.npl * 50) : null)
      const mgmtVal = b.cir != null ? Math.max(0, 100 - b.cir) : null
      const earningsVal = b.roe ?? null
      const liqVal =
        b.casa ?? (b.ldr != null ? Math.max(0, 110 - b.ldr * 0.7) : null)
      const sensVal = b.nim ?? null

      return {
        name: b.symbol,
        value: [
          roundOrNull(capitalVal, 1),
          roundOrNull(assetVal, 1),
          roundOrNull(mgmtVal, 1),
          roundOrNull(earningsVal, 1),
          roundOrNull(liqVal, 1),
          roundOrNull(sensVal, 2),
        ],
        itemStyle: { color },
        lineStyle: { width: 2, color },
        areaStyle: {
          color,
          opacity: 0.15,
        },
      }
    })

    return {
      backgroundColor: 'transparent',
      tooltip: {
        backgroundColor: isLight ? 'rgba(255, 255, 255, 0.96)' : 'rgba(15, 21, 27, 0.96)',
        borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.14)',
        textStyle: {
          color: isLight ? '#0f172a' : '#e9f3f0',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
        },
      },
      legend: {
        data: selectedBanks.map((b) => b.symbol),
        bottom: 0,
        textStyle: {
          color: isLight ? '#334155' : '#8fa09d',
          fontFamily: 'Fira Code, monospace',
          fontSize: 11,
          fontWeight: 'bold',
        },
        itemGap: 16,
      },
      radar: {
        indicator: indicators,
        radius: '74%',
        center: ['50%', '46%'],
        shape: 'polygon',
        splitNumber: 4,
        axisName: {
          color: isLight ? '#27303f' : '#d0d5dd',
          fontSize: 13,
          fontFamily: 'IBM Plex Sans, sans-serif',
          fontWeight: 'bold',
        },
        splitLine: {
          lineStyle: {
            color: isLight ? 'rgba(203, 213, 225, 0.8)' : 'rgba(233, 243, 240, 0.08)',
          },
        },
        splitArea: {
          show: true,
          areaStyle: {
            color: isLight
              ? ['rgba(241, 245, 249, 0.35)', 'rgba(255, 255, 255, 0.6)']
              : ['rgba(15, 21, 27, 0.3)', 'rgba(22, 30, 38, 0.5)'],
          },
        },
        axisLine: {
          lineStyle: {
            color: isLight ? 'rgba(203, 213, 225, 0.8)' : 'rgba(233, 243, 240, 0.08)',
          },
        },
      },
      series: [
        {
          name: 'Đánh giá CAMELS đa chiều',
          type: 'radar',
          data: seriesData,
          symbolSize: 4,
        },
      ],
    }
  }, [selectedBanks, isLight])

  const carTrace = lineageData?.camels_traces?.find((t) => t.metric_code === 'CAR')
  const nplTrace = lineageData?.camels_traces?.find((t) => t.metric_code === 'NPL')
  const casaTrace = lineageData?.camels_traces?.find((t) => t.metric_code === 'CASA')

  const capitalLabel = primaryBank
    ? primaryBank.car != null
      ? `CAR (Basel II): ${primaryBank.car.toFixed(2)}%`
      : primaryBank.equity && primaryBank.total_assets
        ? `Vốn CSH / TS: ${((primaryBank.equity / primaryBank.total_assets) * 100).toFixed(1)}%`
        : carTrace?.value != null
          ? `CAR (OCR): ${carTrace.value}%`
          : 'Vốn CSH: Chưa công bố'
    : 'Vốn CSH: Chưa công bố'

  const nplValue = primaryBank?.npl ?? (typeof nplTrace?.value === 'number' ? nplTrace.value : null)
  const filingCount = lineageData?.filing_traces?.length ?? 0

  return (
    <div className="w-full flex flex-col justify-between h-full min-h-[420px]">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 mb-3 border-b border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono-tabular">
        <div className="flex items-center gap-1.5 text-slate-800 dark:text-slate-200 font-bold min-w-0">
          <ShieldCheck className="w-4 h-4 text-[var(--bull-mint)] shrink-0" />
          <span className="uppercase tracking-wider">Đánh giá sức khỏe tài chính (Mô hình CAMELS)</span>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {primaryBank && (
            <button
              type="button"
              aria-expanded={showAuditDrawer}
              onClick={() => setShowAuditDrawer(!showAuditDrawer)}
              className="flex items-center gap-1 px-2 py-0.5 min-h-[24px] rounded-[3px] bg-amber-50 dark:bg-[var(--accent-tangerine)]/15 text-amber-800 dark:text-[var(--accent-tangerine)] hover:bg-amber-100 dark:hover:bg-[var(--accent-tangerine)]/25 text-[10px] font-mono-tabular font-semibold border border-amber-200 dark:border-[var(--accent-tangerine)]/30 transition cursor-pointer whitespace-nowrap shrink-0"
            >
              <FileText className="w-3 h-3 shrink-0" />
              <span>{showAuditDrawer ? 'Đóng thuyết minh' : `Bằng chứng OCR (${primaryBank.symbol})`}</span>
              {showAuditDrawer ? <ChevronUp className="w-3 h-3 shrink-0" /> : <ChevronDown className="w-3 h-3 shrink-0" />}
            </button>
          )}
          <span className="text-[10px] text-[var(--text-muted)] whitespace-nowrap">
            {selectedBanks.length} ngân hàng so sánh
          </span>
        </div>
      </div>

      {/* CAMELS Audit & Ground Truth Evidence Drawer */}
      {showAuditDrawer && primaryBank && (
        <div className="mb-3 p-3 rounded-[2px] border border-amber-200/80 dark:border-[var(--accent-tangerine)]/30 bg-amber-50/40 dark:bg-[var(--bg-elevated)] space-y-2.5 font-mono-tabular text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-bold text-slate-800 dark:text-slate-200">
            <span className="flex items-center gap-1.5">
              <CheckCircle2 className="w-3.5 h-3.5 text-[var(--bull-mint)]" />
              Vết đối chiếu 6 trụ cột CAMELS của {primaryBank.symbol}
            </span>
            <span className="text-[10px] text-slate-600 dark:text-slate-400 font-normal">
              Kiểm toán: {governanceSummary.auditorLabel} • {filingCount} hồ sơ ({governanceSummary.totalOcrPages.toLocaleString('vi-VN')} trang OCR)
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            {/* C - Capital */}
            <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200/80 dark:border-[var(--border-hairline)]">
              <div className="text-[10px] font-bold text-amber-800 dark:text-[var(--accent-tangerine)]">C • An toàn vốn</div>
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                {capitalLabel}
              </div>
              <div className="text-[9px] text-[var(--text-muted)] mt-0.5 truncate" title={carTrace?.evidence_snippet || ''}>
                {carTrace?.evidence_snippet || (governanceSummary.totalOcrPages > 0 ? 'Theo BCTC hợp nhất đã trích xuất' : 'Chưa có trích dẫn OCR')}
              </div>
            </div>

            {/* A - Asset Quality */}
            <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200/80 dark:border-[var(--border-hairline)]">
              <div className="text-[10px] font-bold text-emerald-700 dark:text-[var(--bull-mint)]">A • Chất lượng tài sản</div>
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                NPL: {nplValue != null ? `${nplValue.toFixed(2)}%` : 'Chưa công bố'}
              </div>
              <div className="text-[9px] text-[var(--text-muted)] mt-0.5 truncate" title={nplTrace?.evidence_snippet || ''}>
                {nplTrace?.evidence_snippet || 'Chưa có thuyết minh nợ xấu OCR'}
              </div>
            </div>

            {/* M - Management */}
            <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200/80 dark:border-[var(--border-hairline)]">
              <div className="text-[10px] font-bold text-amber-800 dark:text-[var(--accent-gold)]">M • Kiểm toán & Quản trị</div>
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100 truncate mt-0.5">
                {governanceSummary.auditorLabel}
              </div>
              <div className="text-[9px] text-emerald-700 dark:text-[var(--bull-mint)] mt-0.5 truncate">
                {governanceSummary.opinionLabel}
              </div>
            </div>

            {/* E - Earnings */}
            <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200/80 dark:border-[var(--border-hairline)]">
              <div className="text-[10px] font-bold text-amber-800 dark:text-[var(--accent-gold)]">E • Hiệu quả sinh lời</div>
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                NIM: {primaryBank.nim != null ? `${primaryBank.nim.toFixed(2)}%` : '—'} • ROE: {primaryBank.roe != null ? `${primaryBank.roe.toFixed(1)}%` : '—'}
              </div>
              <div className="text-[9px] text-[var(--text-muted)] mt-0.5">
                Kỳ BCTC: {sectorPulse?.bctc_period || 'Mới nhất'}
              </div>
            </div>

            {/* L - Liquidity */}
            <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200/80 dark:border-[var(--border-hairline)]">
              <div className="text-[10px] font-bold text-sky-700 dark:text-[#38bdf8]">L • Thanh khoản</div>
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                LDR: {primaryBank.ldr != null ? `${primaryBank.ldr.toFixed(1)}%` : '—'}
              </div>
              <div className="text-[9px] text-[var(--text-muted)] mt-0.5 truncate" title={casaTrace?.evidence_snippet || ''}>
                {casaTrace?.evidence_snippet || 'Dư nợ cho vay & Tiền gửi khách hàng'}
              </div>
            </div>

            {/* S - Sensitivity */}
            <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-surface)] border border-slate-200/80 dark:border-[var(--border-hairline)]">
              <div className="text-[10px] font-bold text-rose-700 dark:text-[var(--bear-coral)]">S • Độ nhạy & Xếp hạng</div>
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                Điểm Quant: {primaryBank.quant_score != null ? `${primaryBank.quant_score.toFixed(1)}/100` : 'Chưa chấm điểm'}
              </div>
              <div className="text-[9px] text-[var(--text-muted)] mt-0.5">
                {primaryBank.quant_rating || 'Chưa phân hạng'}
              </div>
            </div>
          </div>
        </div>
      )}

      <div
        role="img"
        aria-label={`Biểu đồ Radar 6 trụ cột CAMELS cho ${selectedBanks.map((b) => b.symbol).join(', ')}`}
        className="flex-1 w-full min-h-[360px]"
      >
        {selectedBanks.length === 0 ? (
          <div className="h-[360px] flex items-center justify-center text-xs font-mono-tabular text-slate-500">
            Chọn ít nhất một ngân hàng để hiển thị biểu đồ CAMELS
          </div>
        ) : (
          <ReactECharts
            option={option}
            style={{ height: '360px', width: '100%' }}
            opts={{ renderer: 'canvas' }}
            notMerge={true}
            lazyUpdate={true}
          />
        )}
      </div>
    </div>
  )
}
