/**
 * @spec dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
 */
import React, { useState, useMemo, useRef, useEffect, lazy, Suspense } from 'react'
import {
  ShieldCheck,
  TrendingUp,
  TrendingDown,
  LineChart,
  ChevronRight,
  ArrowLeft,
  FileText,
  Mail,
  Star,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import {
  isBankSymbol,
  ALL_BANK_SYMBOLS,
  fetchBankOwnership,
  fetchBankBeta,
} from '../api'
import {
  useLeaderboard,
  useBankProfile,
  useQuantFactors,
  useTechnicalBars,
  useMarketBenchmarks,
  useSectorPulse,
  useBankAuditLineage,
} from '../queries/useMarketData'
import { TradingViewChart } from './TradingViewChart'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'
import { ChartSkeleton } from './CockpitSkeleton'
import { BulletBenchmarkWidget } from './BulletBenchmarkWidget'
import { SymbolValuationSimulator } from './SymbolValuationSimulator'
import { SymbolVolumeFlowWidget } from './SymbolVolumeFlowWidget'
import { SymbolInvestorFlowPanel } from './SymbolInvestorFlowPanel'
import { useWatchlistStore } from '../context/useWatchlistStore'

const ValuationBandChart = lazy(() =>
  import('./ValuationBandChart').then((m) => ({ default: m.ValuationBandChart }))
)
import {
  calculateRSI14,
  calculateMACD,
  computeSessionRangePosition,
  formatAuditOpinionLabel,
  resolveGovernanceAuditSummary,
  formatSignedPct,
} from '../utils/quantMath'

interface SymbolAnalysisPageProps {
  symbol: string
  onSelectSymbol: (symbol: string) => void
  onNavigateToNews?: () => void
  onNavigateToOverview?: () => void
  onNavigateToComparison?: () => void
  onNavigateToGraph?: () => void
  onOpenEmailAlerts?: (symbols: string[]) => void
}

interface CatalogBankEntry {
  symbol: string
  bank_name: string
  exchange: string
  segment: 'BIG4' | 'TOP_PRIVATE' | 'MID_SMALL'
  close: number | null
  daily_change_pct: number | null
}

const STATIC_BANK_CATALOG: ReadonlyArray<CatalogBankEntry> = [
  { symbol: 'BID', bank_name: 'BIDV (Đầu tư & Phát triển)', exchange: 'HOSE', segment: 'BIG4', close: null, daily_change_pct: null },
  { symbol: 'CTG', bank_name: 'VietinBank (Công thương)', exchange: 'HOSE', segment: 'BIG4', close: null, daily_change_pct: null },
  { symbol: 'VCB', bank_name: 'Vietcombank (Ngoại thương)', exchange: 'HOSE', segment: 'BIG4', close: null, daily_change_pct: null },
  { symbol: 'ACB', bank_name: 'Á Châu (ACB)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'HDB', bank_name: 'HDBank (Phát triển TP.HCM)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'LPB', bank_name: 'LPBank (Lộc Phát VN)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'MBB', bank_name: 'MB Bank (Quân đội)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'SHB', bank_name: 'Sài Gòn - Hà Nội', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'STB', bank_name: 'Sacombank', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'TCB', bank_name: 'Techcombank (Kỹ thương)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'TPB', bank_name: 'TPBank (Tiên Phong)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'VIB', bank_name: 'VIB (Quốc tế)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'VPB', bank_name: 'VPBank (Thịnh Vượng)', exchange: 'HOSE', segment: 'TOP_PRIVATE', close: null, daily_change_pct: null },
  { symbol: 'ABB', bank_name: 'An Bình', exchange: 'UPCOM', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'BAB', bank_name: 'Bắc Á', exchange: 'HNX', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'BVB', bank_name: 'Bản Việt (BVBank)', exchange: 'UPCOM', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'EIB', bank_name: 'Eximbank (Xuất nhập khẩu)', exchange: 'HOSE', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'KLB', bank_name: 'Kiên Long', exchange: 'UPCOM', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'MSB', bank_name: 'Hàng Hải (MSB)', exchange: 'HOSE', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'NAB', bank_name: 'Nam Á', exchange: 'HOSE', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'NVB', bank_name: 'Quốc Dân (NCB)', exchange: 'HNX', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'OCB', bank_name: 'Phương Đông (OCB)', exchange: 'HOSE', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'PGB', bank_name: 'PGBank', exchange: 'UPCOM', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'SGB', bank_name: 'Sài Gòn Công thương', exchange: 'UPCOM', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'SSB', bank_name: 'SeABank', exchange: 'HOSE', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'VAB', bank_name: 'Việt Á', exchange: 'UPCOM', segment: 'MID_SMALL', close: null, daily_change_pct: null },
  { symbol: 'VBB', bank_name: 'VietBank', exchange: 'UPCOM', segment: 'MID_SMALL', close: null, daily_change_pct: null },
]

function isPresentLabel(value: string | null | undefined): value is string {
  if (typeof value !== 'string') return false
  const upper = value.trim().toUpperCase()
  return Boolean(upper && upper !== 'OTHER' && upper !== 'UNKNOWN' && upper !== 'N/A' && upper !== 'NONE')
}

export const SymbolAnalysisPage: React.FC<SymbolAnalysisPageProps> = ({
  symbol = 'TCB',
  onSelectSymbol,
  onNavigateToNews,
  onNavigateToOverview,
  onNavigateToComparison,
  onNavigateToGraph,
  onOpenEmailAlerts,
}) => {
  const { data: pulse } = useSectorPulse()
  const {
    data: leaderboard = [],
    isLoading: leaderboardLoading,
    refetch: refetchLeaderboard,
  } = useLeaderboard()
  const { data: benchmarksData, refetch: refetchBenchmarks } = useMarketBenchmarks()
  const bankInfo = leaderboard.find((b) => b.symbol === symbol) || null

  const sectorMetrics = useMemo(() => {
    if (!leaderboard.length) return null

    const sortedByEquity = [...leaderboard]
      .filter((b) => (b.equity ?? 0) > 0)
      .sort((a, b) => (b.equity ?? 0) - (a.equity ?? 0))
    const equityRank = sortedByEquity.findIndex((b) => b.symbol === symbol) + 1

    const metrics = benchmarksData?.metrics
    return {
      medianPe: metrics?.pe?.median ?? null,
      medianPb: metrics?.pb?.median ?? null,
      medianNim: metrics?.nim?.median ?? null,
      medianRoe: metrics?.roe?.median ?? null,
      equityRank: equityRank > 0 ? equityRank : null,
      totalBanks: benchmarksData?.total_banks ?? leaderboard.length,
    }
  }, [leaderboard, benchmarksData, symbol])

  const [priceFlash, setPriceFlash] = useState<'up' | 'down' | null>(null)
  const [chartTimeframe, setChartTimeframe] = useState<'15m' | '1H' | '1D' | '1W'>('1D')
  const [activeDetailTab, setActiveDetailTab] = useState<'TECH' | 'VALUATION_CAMELS' | 'GOVERNANCE_NEWS'>('TECH')

  const { data: profile, refetch: refetchProfile } = useBankProfile(symbol)
  const { data: quantFactors, refetch: refetchQuant } = useQuantFactors(symbol)
  const { data: barsData, refetch: refetchBars } = useTechnicalBars(symbol, chartTimeframe, 5000)
  const { data: auditLineage, refetch: refetchAuditLineage } = useBankAuditLineage(
    symbol,
    activeDetailTab === 'GOVERNANCE_NEWS'
  )
  const { watchlist, isWatched, toggleSymbol, getNote, setNote } = useWatchlistStore()
  const { data: betaData } = useQuery({
    queryKey: ['bank-beta', symbol],
    queryFn: ({ signal }) => fetchBankBeta(symbol, signal),
    enabled: Boolean(symbol) && isBankSymbol(symbol),
    staleTime: 300_000,
  })
  const { data: ownershipData } = useQuery({
    queryKey: ['bank-ownership', symbol],
    queryFn: ({ signal }) => fetchBankOwnership(symbol, signal),
    enabled: Boolean(symbol) && isBankSymbol(symbol) && activeDetailTab === 'GOVERNANCE_NEWS',
    staleTime: 300_000,
  })

  const bars = barsData?.bars || []

  const handleRefreshAll = () => {
    refetchLeaderboard()
    refetchBenchmarks()
    refetchProfile()
    refetchQuant()
    refetchBars()
    if (activeDetailTab === 'GOVERNANCE_NEWS') {
      refetchAuditLineage()
    }
  }

  const latestBar = bars.length > 0 ? bars[bars.length - 1] : null
  const prevBar = bars.length > 1 ? bars[bars.length - 2] : null

  const price = latestBar ? latestBar.close : (bankInfo?.close ?? null)
  const changePct =
    bankInfo?.daily_change_pct ??
    (price !== null && prevBar && prevBar.close > 0
      ? ((price - prevBar.close) / prevBar.close) * 100
      : null)
  const isPositive = (changePct ?? 0) >= 0

  const prevPriceRef = useRef<number | null>(price)

  useEffect(() => {
    if (price !== null && prevPriceRef.current !== null && prevPriceRef.current !== 0 && price !== prevPriceRef.current) {
      setPriceFlash(price > prevPriceRef.current ? 'up' : 'down')
      const timer = setTimeout(() => setPriceFlash(null), 250)
      prevPriceRef.current = price
      return () => clearTimeout(timer)
    }
    prevPriceRef.current = price
  }, [price])

  const openPrice = latestBar ? latestBar.open : (bankInfo?.open ?? null)
  const highPrice = latestBar ? latestBar.high : (bankInfo?.high ?? null)
  const lowPrice = latestBar ? latestBar.low : (bankInfo?.low ?? null)
  const refPrice = prevBar ? prevBar.close : (openPrice !== null && openPrice > 0 ? openPrice : null)
  const rangePct = computeSessionRangePosition(lowPrice, highPrice, price)

  const { rsi14, macdInfo, ma20, ma50 } = useMemo(() => {
    const closes = bars.map((b) => b.close)
    return {
      rsi14: calculateRSI14(closes),
      macdInfo: calculateMACD(closes),
      ma20: closes.length >= 20 ? closes.slice(-20).reduce((a, b) => a + b, 0) / 20 : null,
      ma50: closes.length >= 50 ? closes.slice(-50).reduce((a, b) => a + b, 0) / 50 : null,
    }
  }, [bars])

  const vwapVal = latestBar?.vwap ?? null
  const bbUpper = latestBar?.bb_upper ?? null
  const bbMiddle = latestBar?.bb_middle ?? null
  const bbLower = latestBar?.bb_lower ?? null
  const volatility20 = latestBar?.volatility_20 ?? null

  const compositeScore = quantFactors?.composite_score ?? bankInfo?.quant_score ?? null
  const quantRating =
    quantFactors?.rating ??
    bankInfo?.quant_rating ??
    (compositeScore !== null
      ? compositeScore >= 70
        ? 'MUA MẠNH'
        : compositeScore >= 55
        ? 'TÍCH CỰC'
        : compositeScore >= 40
        ? 'TRUNG TÍNH'
        : 'THẬN TRỌNG'
      : 'CHƯA XẾP HẠNG')
  const valueRank = quantFactors?.value_rank ?? null
  const qualityRank = quantFactors?.quality_rank ?? null
  const momentumRank = quantFactors?.momentum_rank ?? null
  const stabilityRank = quantFactors?.stability_rank ?? null

  // Dải truy cập nhanh nhóm đầu ngành
  const quickSwitchBanks = useMemo(() => {
    if (!leaderboard.length) return []
    const topByScore = [...leaderboard]
      .sort((a, b) => (b.quant_score ?? 0) - (a.quant_score ?? 0))
      .slice(0, 7)
    if (topByScore.some((b) => b.symbol === symbol)) return topByScore
    const active = leaderboard.find((b) => b.symbol === symbol)
    return active ? [active, ...topByScore.slice(0, 6)] : topByScore
  }, [leaderboard, symbol])

  const recent10Sessions = useMemo(() => {
    if (bars.length === 0) return []
    const bars52W = bars.slice(-252)
    const high52W = Math.max(...bars52W.map((b) => b.high), 1)
    const recent20Volumes = bars.slice(-20).map((b) => b.volume)
    const avgVol20 = recent20Volumes.length > 0 ? recent20Volumes.reduce((a, b) => a + b, 0) / recent20Volumes.length : 1

    const recent11 = [...bars].slice(-11).reverse()
    return recent11.slice(0, 10).map((b, idx) => {
      const prevB = idx + 1 < recent11.length ? recent11[idx + 1] : null
      const logReturn = prevB && prevB.close > 0 && b.close > 0 ? Math.log(b.close / prevB.close) * 100 : null
      const dailyChangePct = prevB && prevB.close > 0 ? ((b.close - prevB.close) / prevB.close) * 100 : 0
      const bbWidth = b.bb_upper && b.bb_lower && b.bb_middle ? ((b.bb_upper - b.bb_lower) / b.bb_middle) * 100 : null
      const volRatio = avgVol20 > 0 ? b.volume / avgVol20 : 1
      const offHighPct = ((b.close - high52W) / high52W) * 100
      return {
        ...b,
        logReturn,
        dailyChangePct,
        bbWidth,
        volRatio,
        offHighPct,
      }
    })
  }, [bars])

  const govSummary = useMemo(() => resolveGovernanceAuditSummary(auditLineage), [auditLineage])
  const resolvedAuditor = govSummary.auditorLabel
  const carValue = bankInfo?.car ?? null
  const nplValue = bankInfo?.npl ?? null
  const dataAsOfDate = latestBar?.time ? String(latestBar.time).slice(0, 10) : (bankInfo?.latest_date ?? '—')
  const bctcPeriodLabel = pulse?.bctc_period ?? null

  const isValidSymbol = isBankSymbol(symbol)

  if (!isValidSymbol) {
    const resolveGroup = (segment: CatalogBankEntry['segment']): CatalogBankEntry[] => {
      const live = leaderboard.filter((b) => b.segment === segment)
      if (live.length > 0) {
        return live.map((b) => ({
          symbol: b.symbol,
          bank_name: b.bank_name,
          exchange: b.exchange,
          segment,
          close: b.close,
          daily_change_pct: b.daily_change_pct,
        }))
      }
      return STATIC_BANK_CATALOG.filter((b) => b.segment === segment)
    }

    const groups: Array<{
      title: string
      dotClass: string
      tagClass: string
      gridClass: string
      items: CatalogBankEntry[]
    }> = [
      {
        title: 'Ngân hàng Quốc doanh',
        dotClass: 'bg-[var(--bull-mint)]',
        tagClass: 'bg-emerald-500/15 border-emerald-500/30 text-emerald-700 dark:text-[var(--bull-mint)]',
        gridClass: 'grid-cols-1 sm:grid-cols-2 md:grid-cols-3',
        items: resolveGroup('BIG4'),
      },
      {
        title: 'TMCP Hàng Đầu',
        dotClass: 'bg-[var(--accent-tangerine)]',
        tagClass: 'bg-[var(--accent-tangerine-soft)] border-[var(--accent-tangerine)]/30 text-amber-800 dark:text-[var(--accent-tangerine)]',
        gridClass: 'grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4',
        items: resolveGroup('TOP_PRIVATE'),
      },
      {
        title: 'Ngân hàng Vừa & Nhỏ',
        dotClass: 'bg-sky-500',
        tagClass: 'bg-sky-500/15 border-sky-500/30 text-sky-700 dark:text-sky-400',
        gridClass: 'grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4',
        items: resolveGroup('MID_SMALL'),
      },
    ]

    return (
      <div className="space-y-4 max-w-[1520px] mx-auto py-2">
        <div className="workstation-pane p-6 md:p-8 text-center relative overflow-hidden">
          <div className="w-12 h-12 mx-auto rounded-[6px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/30 flex items-center justify-center text-amber-800 dark:text-[var(--accent-tangerine)] mb-3">
            <LineChart className="w-6 h-6" />
          </div>
          <h1 className="text-lg md:text-xl font-bold font-mono text-slate-900 dark:text-[var(--text-primary)]">
            Chưa chọn ngân hàng để phân tích kỹ thuật
          </h1>
          <p className="text-xs md:text-sm text-slate-500 dark:text-[var(--text-secondary)] max-w-xl mx-auto mt-1.5 font-mono">
            Vui lòng chọn một trong 27 ngân hàng bên dưới hoặc nhấn{' '}
            <kbd className="px-1.5 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-300 dark:border-[var(--border-hairline)] text-[11px] font-bold text-slate-700 dark:text-[var(--text-primary)]">
              Ctrl+K
            </kbd>{' '}
            để xem biểu đồ nến OHLCV, giả lập P/B mục tiêu và bộ chỉ báo kỹ thuật.
          </p>

          <div className="mt-4 flex flex-wrap items-center justify-center gap-2.5">
            <button
              type="button"
              onClick={() => onSelectSymbol('TCB')}
              className="px-4 py-2 rounded-[8px] bg-[var(--accent-tangerine)] hover:brightness-110 text-white dark:text-[#090d11] text-xs font-mono font-bold transition flex items-center space-x-1.5 cursor-pointer"
            >
              <span>Phân tích ngay TCB (Techcombank)</span>
              <ChevronRight className="w-4 h-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => onSelectSymbol('VCB')}
              className="px-4 py-2 rounded-[8px] bg-[var(--bull-mint)] hover:brightness-110 text-white dark:text-[#090d11] text-xs font-mono font-bold transition flex items-center space-x-1.5 cursor-pointer"
            >
              <span>Phân tích ngay VCB (Vietcombank)</span>
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="space-y-4">
          {groups.map((grp) => (
            <div key={grp.title} className="workstation-pane p-4">
              <div className="flex items-center space-x-2 mb-3">
                <span className={`w-2 h-2 rounded-full ${grp.dotClass}`} />
                <h2 className="text-xs font-bold font-mono uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
                  {grp.title} ({grp.items.length} mã)
                </h2>
              </div>
              <div className={`grid ${grp.gridClass} gap-2.5`}>
                {grp.items.map((b) => (
                  <button
                    key={b.symbol}
                    type="button"
                    onClick={() => onSelectSymbol(b.symbol)}
                    className="p-2.5 rounded-[8px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)] border border-slate-200 dark:border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)]/50 text-left transition cursor-pointer group flex items-center justify-between"
                  >
                    <div className="flex items-center space-x-2.5 min-w-0">
                      <div className={`w-8 h-8 rounded-[8px] border flex items-center justify-center font-mono font-bold text-xs shrink-0 ${grp.tagClass}`}>
                        {b.symbol.slice(0, 2)}
                      </div>
                      <div className="min-w-0">
                        <div className="font-mono font-bold text-xs text-slate-900 dark:text-[var(--text-primary)] group-hover:text-[var(--accent-tangerine)] transition-colors">
                          {b.symbol} <span className="text-[10px] text-[var(--text-muted)] font-normal">• {b.exchange}</span>
                        </div>
                        <div className="text-[11px] text-slate-500 dark:text-[var(--text-secondary)] truncate max-w-[140px]">
                          {b.bank_name}
                        </div>
                      </div>
                    </div>
                    <div className="text-right font-mono font-mono-tabular shrink-0 pl-2">
                      <div className="text-xs font-bold text-slate-800 dark:text-[var(--text-primary)]">
                        {b.close !== null ? `${b.close > 500 ? (b.close / 1000).toFixed(1) : b.close.toFixed(1)}k` : '—'}
                      </div>
                      <div
                        className={`text-[10px] font-semibold ${
                          b.daily_change_pct === null
                            ? 'text-[var(--text-muted)]'
                            : b.daily_change_pct >= 0
                            ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                            : 'text-rose-700 dark:text-[var(--bear-coral)]'
                        }`}
                      >
                        {b.daily_change_pct !== null
                          ? `${b.daily_change_pct >= 0 ? '+' : ''}${b.daily_change_pct.toFixed(2)}%`
                          : '—'}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      {/* Breadcrumb & Thanh chuyển nhanh mã ngân hàng */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 py-0.5 text-xs font-mono">
          <div className="flex items-center space-x-2 min-w-0 text-slate-500 dark:text-[var(--text-secondary)]">
            {onNavigateToOverview && (
              <button
                type="button"
                onClick={onNavigateToOverview}
                className="inline-flex items-center space-x-1 text-amber-800 dark:text-[var(--accent-tangerine)] hover:underline font-semibold transition cursor-pointer shrink-0"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Bảng tổng quan ngành</span>
              </button>
            )}
            <span className="shrink-0">/</span>
            <span className="text-slate-900 dark:text-[var(--text-primary)] font-bold shrink-0">{symbol}</span>
            <span className="text-slate-500 dark:text-[var(--text-secondary)] truncate min-w-0 max-w-[260px]">
              ({profile?.bank_name || bankInfo?.bank_name || 'Ngân hàng'})
            </span>
          </div>

          <div className="flex items-center gap-2">
            {betaData?.beta_1y != null && (
              <span
                className="px-2 py-0.5 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-[11px] font-mono text-slate-700 dark:text-[var(--text-secondary)]"
                title="Hệ số nhạy cảm giá cổ phiếu 1 năm so với chỉ số VN-Index"
              >
                Beta 1Y: <strong className="text-slate-900 dark:text-[var(--text-primary)]">{betaData.beta_1y.toFixed(2)}</strong>
              </span>
            )}
            <button
              type="button"
              aria-pressed={isWatched(symbol)}
              onClick={() => toggleSymbol(symbol)}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-[8px] border text-[11px] font-mono font-semibold cursor-pointer transition ${
                isWatched(symbol)
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent'
                  : 'bg-white dark:bg-[var(--bg-surface)] text-slate-700 dark:text-[var(--text-secondary)] border-slate-200 dark:border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)]'
              }`}
            >
              <Star className={`w-3 h-3 ${isWatched(symbol) ? 'fill-current' : ''}`} aria-hidden="true" />
              <span>{isWatched(symbol) ? 'Đang theo dõi' : 'Theo dõi'}</span>
            </button>
            {onOpenEmailAlerts && (
              <button
                type="button"
                onClick={() => onOpenEmailAlerts(Array.from(new Set([symbol, ...watchlist])).slice(0, 10))}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[8px] border border-[var(--accent-tangerine)]/40 bg-[var(--accent-tangerine-soft)] text-[11px] font-mono font-semibold text-amber-800 dark:text-[var(--accent-tangerine)] hover:brightness-110 transition cursor-pointer"
                title={`Đăng ký nhận bản tin và cảnh báo qua Email cho mã ${symbol}`}
              >
                <Mail className="w-3 h-3" aria-hidden="true" />
                <span>Theo dõi Email</span>
              </button>
            )}
            {onNavigateToGraph && (
              <button
                type="button"
                onClick={onNavigateToGraph}
                className="px-2 py-0.5 rounded-[6px] border border-[var(--accent-tangerine)]/40 bg-[var(--accent-tangerine-soft)] text-[11px] font-mono font-semibold text-amber-800 dark:text-[var(--accent-tangerine)] hover:opacity-85 transition cursor-pointer"
              >
                Soi đồ thị sở hữu
              </button>
            )}
            {onNavigateToNews && (
              <button
                type="button"
                onClick={onNavigateToNews}
                className="text-[11px] text-slate-500 hover:text-[var(--accent-tangerine)] dark:text-[var(--text-secondary)] dark:hover:text-[var(--accent-tangerine)] transition cursor-pointer font-mono"
              >
                Tin tức {symbol} →
              </button>
            )}
          </div>
        </div>

        <div className="min-h-[34px] flex items-center gap-1.5 overflow-x-auto pb-0.5">
          {quickSwitchBanks.length > 0 ? (
            quickSwitchBanks.map((b) => {
              const active = b.symbol === symbol
              const pos = b.daily_change_pct >= 0
              return (
                <button
                  key={b.symbol}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onSelectSymbol(b.symbol)}
                  className={`shrink-0 flex items-center gap-2 px-2.5 py-1.5 min-h-[28px] rounded-[8px] border text-[11px] font-mono transition cursor-pointer ${
                    active
                      ? 'border-[var(--accent-tangerine)] bg-[var(--accent-tangerine-soft)] text-slate-900 dark:text-[var(--text-primary)] font-bold'
                      : 'border-slate-200 dark:border-[var(--border-hairline)] bg-white dark:bg-[var(--bg-surface)] text-slate-700 dark:text-[var(--text-secondary)] hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)]'
                  }`}
                >
                  <span className="font-bold text-slate-900 dark:text-[var(--text-primary)]">{b.symbol}</span>
                  <span className="font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                    {b.close > 0 ? b.close.toFixed(2) : '—'}
                  </span>
                  <span
                    className={`font-mono-tabular font-semibold ${
                      pos ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'
                    }`}
                  >
                    {pos ? '+' : ''}
                    {b.daily_change_pct.toFixed(2)}%
                  </span>
                </button>
              )
            })
          ) : (
            [...Array(6)].map((_, idx) => (
              <div
                key={idx}
                className="shrink-0 h-[30px] w-[124px] rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] animate-pulse"
                aria-hidden="true"
              />
            ))
          )}
        </div>
      </div>

      {/* 1. TICKER HUD & QUANTITATIVE MULTI-FACTOR DECK */}
      <CockpitErrorBoundary widgetName="Thông tin Ticker & Mô hình Đa yếu tố" onReset={handleRefreshAll}>
        <div className="border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-200 dark:bg-[var(--border-hairline)] rounded-[6px] overflow-hidden grid grid-cols-1 lg:grid-cols-12 gap-[1px] items-stretch">
          {/* Left Card (8 cols): Ticker Header, Live Price / OHLC / Session Range & Fundamental Ratios */}
          <div className="lg:col-span-8 bg-[var(--bg-surface)] p-3.5 flex flex-col justify-between transition-colors">
            <div>
              <div className="flex flex-wrap items-center justify-between gap-3 mb-3 min-w-0">
                <div className="flex items-center space-x-3 min-w-0 flex-1">
                  <div className="w-10 h-10 shrink-0 rounded-[8px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] flex items-center justify-center font-mono font-bold text-amber-800 dark:text-[var(--accent-gold)] text-sm">
                    {symbol.slice(0, 2)}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center space-x-2 min-w-0">
                      <h1 className="text-base font-bold text-slate-900 dark:text-[var(--text-primary)] tracking-tight font-mono shrink-0">
                        {symbol}
                      </h1>
                      <span className="text-sm font-semibold text-[var(--text-muted)] shrink-0">•</span>
                      <span className="text-sm font-medium text-slate-700 dark:text-[var(--text-secondary)] truncate min-w-0">
                        {profile ? profile.bank_name : (bankInfo?.bank_name || 'Ngân hàng Thương mại')}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-slate-500 dark:text-[var(--text-secondary)] font-mono mt-0.5">
                      <span className="flex items-center space-x-1.5 text-emerald-700 dark:text-[var(--bull-mint)]">
                        <span className="w-1.5 h-1.5 rounded-full bg-[var(--bull-mint)]" />
                        <span className="font-semibold">EOD Lakehouse: {dataAsOfDate}</span>
                      </span>
                      <span>•</span>
                      <span>Sàn {bankInfo?.exchange ?? profile?.exchange ?? '—'}</span>
                      <span>•</span>
                      <span>{bctcPeriodLabel ? `Kỳ BCTC: ${bctcPeriodLabel}` : 'Kỳ BCTC: Chưa cập nhật'}</span>
                    </div>
                  </div>
                </div>

                <div className="flex items-center space-x-2 bg-slate-50 dark:bg-[var(--bg-surface-subtle)] px-2.5 py-1 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)]">
                  <span className="text-[var(--text-muted)] text-xs font-mono">Chuyển mã:</span>
                  <select
                    aria-label="Chuyển mã ngân hàng phân tích"
                    value={symbol}
                    onChange={(e) => onSelectSymbol(e.target.value)}
                    className="bg-transparent text-slate-900 dark:text-[var(--text-primary)] font-mono font-bold text-xs min-h-[24px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] rounded-[6px] cursor-pointer"
                  >
                    {ALL_BANK_SYMBOLS.map((sym) => (
                      <option key={sym} value={sym} className="bg-white dark:bg-[var(--bg-canvas)] text-slate-900 dark:text-[var(--text-primary)]">
                        {sym}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Price + Intraday Range Bar & OHLC */}
              <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-start pt-3 border-t border-slate-100 dark:border-[var(--border-hairline)]">
                <div className="md:col-span-5 space-y-2">
                  <div>
                    <div className="text-[11px] font-mono font-semibold text-slate-500 dark:text-[var(--text-secondary)] uppercase tracking-wider mb-0.5">
                      Giá đóng cửa phiên gần nhất
                    </div>
                    <div className="flex items-baseline space-x-2">
                      <span
                        className={`text-3xl font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular px-1 rounded-[6px] transition-colors ${
                          priceFlash === 'up' ? 'flash-up' : priceFlash === 'down' ? 'flash-down' : ''
                        }`}
                      >
                        {price !== null && price > 0 ? price.toFixed(2) : '—'}
                      </span>
                      <span className="text-[12px] text-slate-500 dark:text-[var(--text-secondary)] font-mono">
                        nghìn VND
                      </span>
                      {changePct !== null && (
                        <span
                          className={`flex items-center gap-1 text-[12px] font-mono font-bold px-1.5 py-0.5 rounded-[8px] border ${
                            isPositive
                              ? 'bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-200 dark:border-[var(--bull-mint)]/30'
                              : 'bg-rose-50 dark:bg-[var(--bear-coral-soft)] text-rose-700 dark:text-[var(--bear-coral)] border-rose-200 dark:border-[var(--bear-coral)]/30'
                          }`}
                        >
                          {isPositive ? <TrendingUp className="w-3.5 h-3.5" /> : <TrendingDown className="w-3.5 h-3.5" />}
                          <span>
                            {isPositive ? '+' : ''}
                            {changePct.toFixed(2)}%
                          </span>
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Session Low-High Range Indicator */}
                  <div className="pt-0.5">
                    <div className="flex items-center justify-between text-[10px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mb-1">
                      <span>Thấp: {lowPrice !== null && lowPrice > 0 ? lowPrice.toFixed(2) : '—'}</span>
                      <span className="uppercase tracking-wider text-[var(--text-muted)]">Biên độ phiên</span>
                      <span>Cao: {highPrice !== null && highPrice > 0 ? highPrice.toFixed(2) : '—'}</span>
                    </div>
                    <div className="relative h-1.5 rounded-full bg-slate-100 dark:bg-[var(--bg-canvas)] border border-slate-200 dark:border-[var(--border-hairline)] overflow-visible">
                      {rangePct !== null && (
                        <>
                          <div
                            style={{ width: `${rangePct}%` }}
                            className="h-full bg-[var(--accent-tangerine)]/45 rounded-[6px]"
                          />
                          <div
                            style={{ left: `calc(${rangePct}% - 3px)` }}
                            className="absolute -top-0.5 -bottom-0.5 w-1.5 rounded-full bg-[var(--accent-tangerine)]"
                          />
                        </>
                      )}
                    </div>
                  </div>
                </div>

                {/* OHLC 4-tile grid — Flat 1-layer divider strip (zero nested 4-sided boxes) */}
                <div className="md:col-span-7 grid grid-cols-2 sm:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] rounded-[8px]">
                  <div className="p-2.5">
                    <div className="text-xs font-semibold text-[var(--text-muted)] uppercase">Mở cửa</div>
                    <div className="font-bold text-[var(--text-primary)] font-mono-tabular mt-0.5 text-sm">
                      {openPrice !== null && openPrice > 0 ? openPrice.toFixed(2) : '—'}
                    </div>
                  </div>
                  <div className="p-2.5">
                    <div className="text-xs font-semibold text-[var(--text-muted)] uppercase">Cao nhất</div>
                    <div className="font-bold text-[var(--text-primary)] font-mono-tabular mt-0.5 text-sm">
                      {highPrice !== null && highPrice > 0 ? highPrice.toFixed(2) : '—'}
                    </div>
                  </div>
                  <div className="p-2.5">
                    <div className="text-xs font-semibold text-[var(--text-muted)] uppercase">Thấp nhất</div>
                    <div className="font-bold text-[var(--text-primary)] font-mono-tabular mt-0.5 text-sm">
                      {lowPrice !== null && lowPrice > 0 ? lowPrice.toFixed(2) : '—'}
                    </div>
                  </div>
                  <div className="p-2.5">
                    <div className="text-xs font-semibold text-[var(--text-muted)] uppercase">Tham chiếu</div>
                    <div className="font-bold text-[var(--text-secondary)] font-mono-tabular mt-0.5 text-sm">
                      {refPrice !== null && refPrice > 0 ? refPrice.toFixed(2) : '—'}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Fundamental Ratios Strip */}
            <div className="mt-3 pt-2.5 border-t border-slate-100 dark:border-[var(--border-hairline)] grid grid-cols-2 sm:grid-cols-4 gap-2">
              {(() => {
                const peDiff = bankInfo?.pe && sectorMetrics?.medianPe ? bankInfo.pe - sectorMetrics.medianPe : null
                return (
                  <div className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-2.5 rounded-[6px] border border-slate-200 dark:border-[var(--border-hairline)] flex flex-col justify-between">
                    <div className="flex items-center justify-between text-[11px] font-mono font-semibold text-slate-500 dark:text-[var(--text-secondary)] uppercase">
                      <span>P/E (TTM)</span>
                      {peDiff !== null && (
                        <span
                          className={`px-1.5 py-0.5 normal-case rounded-[8px] text-[10px] font-bold border ${
                            peDiff < 0
                              ? 'bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-200 dark:border-[var(--bull-mint)]/30'
                              : peDiff > 0
                              ? 'bg-amber-50 dark:bg-[var(--accent-gold-soft)] text-amber-800 dark:text-[var(--accent-gold)] border-amber-200 dark:border-[var(--accent-gold)]/30'
                              : 'bg-slate-100 dark:bg-[var(--bg-elevated)] text-slate-500 border-slate-200 dark:border-[var(--border-hairline)]'
                          }`}
                        >
                          {peDiff < 0 ? `${peDiff.toFixed(1)}x` : peDiff > 0 ? `+${peDiff.toFixed(1)}x` : 'Ngang Med'}
                        </span>
                      )}
                    </div>
                    <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular text-[13px] mt-1">
                      {bankInfo?.pe ? `${bankInfo.pe.toFixed(2)}x` : '—'}
                      <span className="text-[11px] font-normal text-slate-500 dark:text-[var(--text-secondary)] ml-1.5">
                        P/B: {bankInfo?.pb ? `${bankInfo.pb.toFixed(2)}x` : '—'}
                      </span>
                    </div>
                  </div>
                )
              })()}

              {(() => {
                const nimDiff =
                  bankInfo?.nim !== null && bankInfo?.nim !== undefined && sectorMetrics?.medianNim !== null && sectorMetrics?.medianNim !== undefined
                    ? bankInfo.nim - sectorMetrics.medianNim
                    : null
                return (
                  <div className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-2.5 rounded-[6px] border border-slate-200 dark:border-[var(--border-hairline)] flex flex-col justify-between">
                    <div className="flex items-center justify-between text-[11px] font-mono font-semibold text-slate-500 dark:text-[var(--text-secondary)] uppercase">
                      <span>NIM (TTM)</span>
                      {nimDiff !== null && (
                        <span className={`text-xs font-bold ${nimDiff >= 0.05 ? 'text-[var(--bull-mint)]' : nimDiff <= -0.05 ? 'text-[var(--bear-coral)]' : 'text-[var(--text-muted)]'}`}>
                          {formatSignedPct(nimDiff, 1)}
                        </span>
                      )}
                    </div>
                    <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular text-[13px] mt-1">
                      {bankInfo?.nim !== null && bankInfo?.nim !== undefined ? `${bankInfo.nim.toFixed(2)}%` : '—'}
                      <span className="text-[11px] font-normal text-slate-500 dark:text-[var(--text-secondary)] ml-1.5">
                        LDR: {bankInfo?.ldr ? `${bankInfo.ldr.toFixed(0)}%` : '—'}
                      </span>
                    </div>
                  </div>
                )
              })()}

              {(() => {
                const roeDiff =
                  bankInfo?.roe !== null && bankInfo?.roe !== undefined && sectorMetrics?.medianRoe !== null && sectorMetrics?.medianRoe !== undefined
                    ? bankInfo.roe - sectorMetrics.medianRoe
                    : null
                return (
                  <div className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-2.5 rounded-[6px] border border-slate-200 dark:border-[var(--border-hairline)] flex flex-col justify-between">
                    <div className="flex items-center justify-between text-[11px] font-mono font-semibold text-slate-500 dark:text-[var(--text-secondary)] uppercase">
                      <span>ROE (TTM)</span>
                      {roeDiff !== null && (
                        <span className={`text-xs font-bold ${roeDiff >= 0.05 ? 'text-[var(--bull-mint)]' : roeDiff <= -0.05 ? 'text-[var(--bear-coral)]' : 'text-[var(--text-muted)]'}`}>
                          {formatSignedPct(roeDiff, 1)}
                        </span>
                      )}
                    </div>
                    <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular text-[13px] mt-1">
                      {bankInfo?.roe !== null && bankInfo?.roe !== undefined ? `${bankInfo.roe.toFixed(2)}%` : '—'}
                      <span className="text-[11px] font-normal text-slate-500 dark:text-[var(--text-secondary)] ml-1.5">
                        ROA: {bankInfo?.roa ? `${bankInfo.roa.toFixed(1)}%` : '—'}
                      </span>
                    </div>
                  </div>
                )
              })()}

              <div className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-2.5 rounded-[6px] border border-slate-200 dark:border-[var(--border-hairline)] flex flex-col justify-between">
                <div className="flex items-center justify-between text-[11px] font-mono font-semibold text-slate-500 dark:text-[var(--text-secondary)] uppercase">
                  <span>Vốn CSH</span>
                  {sectorMetrics?.equityRank && (
                    <span className="text-[10px] font-bold text-amber-800 dark:text-[var(--accent-gold)]">
                      #{sectorMetrics.equityRank}/{sectorMetrics.totalBanks}
                    </span>
                  )}
                </div>
                <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular text-[13px] mt-1">
                  {bankInfo?.equity ? `${(bankInfo.equity / 1e12).toFixed(1)}K Tỷ` : '—'}
                  <span className="text-[11px] font-normal text-slate-500 dark:text-[var(--text-secondary)] ml-1.5">
                    TS: {bankInfo?.total_assets ? `${(bankInfo.total_assets / 1e12).toFixed(1)}K Tỷ` : '—'}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Right Card (4 cols): Multi-Factor Score Deck */}
          <div className="lg:col-span-4 bg-[var(--bg-surface)] p-3.5 flex flex-col justify-between transition-colors">
            <div>
              <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mb-2">
                <span className="uppercase tracking-wider font-semibold">ĐÁNH GIÁ ĐA YẾU TỐ</span>
                <span className="text-amber-800 dark:text-[var(--accent-gold)] font-semibold flex items-center gap-1">
                  <ShieldCheck className="w-3.5 h-3.5" />
                  <span>TOÀN NGÀNH</span>
                </span>
              </div>

              <div className="flex items-center justify-between pb-2.5 border-b border-slate-100 dark:border-[var(--border-hairline)]">
                <div>
                  <div className="text-[15px] font-bold text-slate-900 dark:text-[var(--text-primary)] tracking-tight">
                    {quantRating}
                  </div>
                  <div className="text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mt-0.5">
                    Phân vị chéo 27 Ngân hàng
                  </div>
                </div>

                <div className="px-2.5 py-1.5 min-w-[60px] rounded-[8px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] flex flex-col items-center justify-center font-mono shrink-0">
                  <span className="text-[15px] font-bold font-mono-tabular leading-tight text-slate-900 dark:text-[var(--text-primary)] whitespace-nowrap">
                    {compositeScore !== null ? compositeScore.toFixed(1) : '—'}
                  </span>
                  <span className="text-[10px] text-[var(--text-muted)] font-semibold leading-tight whitespace-nowrap">/100</span>
                </div>
              </div>

              <div className="space-y-2 mt-2.5 text-[11px] font-mono">
                {[
                  {
                    label: 'Định giá (25%):',
                    val: valueRank,
                    extra: quantFactors?.pe ? ` • P/E ${quantFactors.pe.toFixed(1)}x` : '',
                    barClass: 'bg-[var(--accent-gold)]',
                  },
                  {
                    label: 'Chất lượng (35%):',
                    val: qualityRank,
                    extra: quantFactors?.roe ? ` • ROE ${quantFactors.roe.toFixed(1)}%` : '',
                    barClass: 'bg-[var(--bull-mint)]',
                  },
                  {
                    label: 'Động lượng (25%):',
                    val: momentumRank,
                    extra: '',
                    barClass: 'bg-[var(--accent-tangerine)]',
                  },
                  {
                    label: 'An toàn vốn (15%):',
                    val: stabilityRank,
                    extra: '',
                    barClass: 'bg-sky-500',
                  },
                ].map((factor) => (
                  <div key={factor.label}>
                    <div className="flex justify-between items-center text-[11px] mb-0.5">
                      <span className="text-slate-500 dark:text-[var(--text-secondary)]">{factor.label}</span>
                      <span className="text-slate-800 dark:text-[var(--text-primary)] font-semibold font-mono-tabular">
                        {factor.val !== null ? `Top ${factor.val.toFixed(1)}%${factor.extra}` : '—'}
                      </span>
                    </div>
                    <div className="w-full h-1.5 rounded-full bg-slate-100 dark:bg-[var(--bg-canvas)] overflow-hidden">
                      <div
                        className={`h-full rounded-[6px] ${factor.barClass} transition-all duration-300`}
                        style={{ width: factor.val !== null ? `${Math.min(100, Math.max(4, factor.val))}%` : '0%' }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-2.5 pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)]">
              <div className="flex justify-between text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mb-1">
                <span>Điểm tổng hợp</span>
                <span className="text-slate-800 dark:text-[var(--text-primary)] font-bold font-mono-tabular">
                  {compositeScore !== null ? `${compositeScore.toFixed(1)}/100` : '—'}
                </span>
              </div>
              <div className="w-full h-1.5 rounded-full bg-slate-100 dark:bg-[var(--bg-canvas)] overflow-hidden">
                <div
                  className="h-full rounded-[6px] bg-[var(--accent-tangerine)] transition-all duration-300"
                  style={{ width: compositeScore !== null ? `${Math.min(100, Math.max(4, compositeScore))}%` : '0%' }}
                />
              </div>
            </div>
          </div>
        </div>
      </CockpitErrorBoundary>

      {/* 2. HERO TERMINAL SPLIT: CANDLESTICK CHART + VALUATION SIMULATOR & VOLUME FLOW RAIL */}
      <div className="border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-200 dark:bg-[var(--border-hairline)] rounded-[6px] overflow-hidden grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_320px] gap-[1px] items-stretch">
        <CockpitErrorBoundary widgetName="Biểu đồ Nến Kỹ thuật Canvas" onReset={handleRefreshAll}>
          <TradingViewChart
            selectedSymbol={symbol}
            onSelectSymbol={onSelectSymbol}
            timeframe={chartTimeframe}
            onTimeframeChange={setChartTimeframe}
            hideSymbolSelect
            height={520}
            tiled
          />
        </CockpitErrorBoundary>

        <div className="bg-[var(--bg-surface)] flex flex-col divide-y divide-slate-200 dark:divide-[var(--border-hairline)]">
          <CockpitErrorBoundary widgetName="Giả lập định giá P/B" onReset={handleRefreshAll}>
            <SymbolValuationSimulator
              symbol={symbol}
              closePrice={price}
              currentPb={bankInfo?.pb}
              roePct={bankInfo?.roe}
              sectorMedianPb={sectorMetrics?.medianPb}
              isLoading={leaderboardLoading}
              tiled
            />
          </CockpitErrorBoundary>

          <CockpitErrorBoundary widgetName="Dòng tiền phiên gần đây" onReset={handleRefreshAll}>
            <SymbolVolumeFlowWidget symbol={symbol} bars={bars} tiled />
          </CockpitErrorBoundary>
        </div>
      </div>

      {/* 3. INSTITUTIONAL DOMAIN TABS */}
      <div className="workstation-pane p-2 flex flex-wrap items-center justify-between gap-2 text-xs font-mono">
        <div
          role="tablist"
          aria-label="Phân hệ phân tích mã cổ phiếu"
          className="flex flex-wrap items-center gap-1 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)]"
        >
          {(
            [
              { id: 'TECH', domId: 'symbol-tab-tech', label: 'Phân tích kỹ thuật & Biến động 10 phiên' },
              { id: 'VALUATION_CAMELS', domId: 'symbol-tab-val', label: 'Định giá dải P/B & Đối chuẩn ngành' },
              { id: 'GOVERNANCE_NEWS', domId: 'symbol-tab-gov', label: 'Hồ sơ quản trị & Tin tức' },
            ] as const
          ).map((tab, idx, arr) => {
            const isSelected = activeDetailTab === tab.id
            return (
              <button
                key={tab.id}
                role="tab"
                id={tab.domId}
                type="button"
                tabIndex={isSelected ? 0 : -1}
                aria-selected={isSelected}
                aria-controls="symbol-detail-tabpanel"
                onClick={() => setActiveDetailTab(tab.id)}
                onKeyDown={(e) => {
                  if (e.key === 'ArrowRight') {
                    e.preventDefault()
                    const next = arr[(idx + 1) % arr.length]
                    setActiveDetailTab(next.id)
                    document.getElementById(next.domId)?.focus()
                  } else if (e.key === 'ArrowLeft') {
                    e.preventDefault()
                    const prev = arr[(idx - 1 + arr.length) % arr.length]
                    setActiveDetailTab(prev.id)
                    document.getElementById(prev.domId)?.focus()
                  }
                }}
                className={`px-3 py-1.5 min-h-[28px] rounded-[8px] transition font-semibold text-xs cursor-pointer flex items-center gap-1.5 ${
                  isSelected
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                    : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                }`}
              >
                <span>{tab.label}</span>
              </button>
            )
          })}
        </div>
        <div className="text-[11px] font-mono text-slate-600 dark:text-[var(--text-secondary)] pr-2 hidden sm:block">
          Mã đang phân tích: <strong className="text-slate-900 dark:text-[var(--text-primary)] font-bold">{symbol}</strong>
          {bctcPeriodLabel ? ` • Kỳ BCTC ${bctcPeriodLabel}` : ''}
        </div>
      </div>

      {/* TAB 1: KỸ THUẬT & BIẾN ĐỘNG 10 PHIÊN */}
      {activeDetailTab === 'TECH' && (
        <div
          role="tabpanel"
          id="symbol-detail-tabpanel"
          aria-labelledby="symbol-tab-tech"
          className="space-y-3.5"
        >
          <CockpitErrorBoundary widgetName="Bộ 3 Thẻ Đo lường Kỹ thuật" onReset={handleRefreshAll}>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {/* Card 1: RSI 14 */}
              <div className="workstation-pane p-3.5 transition-colors">
                <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mb-2">
                  <span className="font-semibold uppercase">RSI 14 Phiên (Wilder)</span>
                  <span
                    className={`px-2 py-0.5 rounded-[8px] font-mono font-medium text-[11px] border ${
                      rsi14 !== null && rsi14 >= 50
                        ? 'bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-200 dark:border-[var(--bull-mint)]/30'
                        : 'bg-rose-50 dark:bg-[var(--bear-coral-soft)] text-rose-700 dark:text-[var(--bear-coral)] border-rose-200 dark:border-[var(--bear-coral)]/30'
                    }`}
                  >
                    {rsi14 !== null ? (rsi14 >= 70 ? 'Quá mua' : rsi14 <= 30 ? 'Quá bán' : rsi14 >= 50 ? 'Xu hướng tăng' : 'Xu hướng giảm') : 'Chưa đủ phiên'}
                  </span>
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular">
                  {rsi14 !== null ? rsi14.toFixed(1) : '—'}
                </div>
                <div className="text-[11px] text-slate-500 dark:text-[var(--text-secondary)] font-mono mt-0.5 mb-2">
                  {rsi14 !== null
                    ? rsi14 > 70
                      ? 'Vùng áp lực chốt lời (>70)'
                      : rsi14 < 30
                      ? 'Vùng hỗ trợ quá bán (<30)'
                      : 'Biên độ dao động trung tính (30-70)'
                    : 'Cần tối thiểu 15 phiên đóng cửa'}
                </div>
                <div className="relative w-full h-1.5 rounded-full bg-slate-100 dark:bg-[var(--bg-canvas)] overflow-hidden flex">
                  <div className="w-[30%] bg-emerald-500/25 border-r border-slate-200 dark:border-[var(--border-hairline)]" />
                  <div className="w-[40%] bg-amber-500/20 border-r border-slate-200 dark:border-[var(--border-hairline)]" />
                  <div className="w-[30%] bg-rose-500/25" />
                </div>
                <div className="flex justify-between text-[10px] font-mono text-[var(--text-muted)] mt-1">
                  <span>0 (Bán tháo)</span>
                  <span>30</span>
                  <span>50</span>
                  <span>70</span>
                  <span>100 (Quá nóng)</span>
                </div>
              </div>

              {/* Card 2: MACD */}
              <div className="workstation-pane p-3.5 transition-colors">
                <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mb-2">
                  <span className="font-semibold uppercase">MACD (12, 26, 9)</span>
                  <span className="text-[11px] text-[var(--text-muted)] font-mono font-semibold">Xung lượng</span>
                </div>
                <div className="text-2xl font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular">
                  {macdInfo ? `${macdInfo.hist >= 0 ? '+' : ''}${macdInfo.hist.toFixed(2)}` : '—'}
                </div>
                <div className="text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mt-0.5">
                  Tín hiệu:{' '}
                  <span className={`font-semibold ${macdInfo && macdInfo.hist >= 0 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                    {macdInfo ? (macdInfo.hist >= 0 ? 'Xung lượng tăng' : 'Xung lượng giảm') : 'Cần tối thiểu 26 phiên'}
                  </span>
                </div>
                <div className="mt-2 text-[11px] font-mono text-slate-600 dark:text-[var(--text-secondary)] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] p-2 rounded-[6px] border border-slate-200 dark:border-[var(--border-hairline)] flex justify-between">
                  <span>
                    MACD: <span className="text-slate-800 dark:text-[var(--text-primary)] font-semibold font-mono-tabular">{macdInfo ? macdInfo.macd.toFixed(2) : '—'}</span>
                  </span>
                  <span>
                    Signal: <span className="text-slate-800 dark:text-[var(--text-primary)] font-semibold font-mono-tabular">{macdInfo ? macdInfo.signal.toFixed(2) : '—'}</span>
                  </span>
                </div>
              </div>

              {/* Card 3: MA & VWAP */}
              <div className="workstation-pane p-3.5 transition-colors">
                <div className="flex justify-between items-center text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)] mb-2">
                  <span className="font-semibold uppercase">Đường Trung Bình & VWAP</span>
                  {typeof volatility20 === 'number' && Number.isFinite(volatility20) && (
                    <span className="text-[11px] text-amber-800 dark:text-[var(--accent-gold)] font-mono font-semibold">
                      HV20: {(volatility20 * 100).toFixed(1)}%
                    </span>
                  )}
                </div>
                <div className="space-y-1.5 text-[13px] font-mono-tabular">
                  <div className="flex justify-between items-center bg-slate-50 dark:bg-[var(--bg-surface-subtle)] px-2.5 py-1.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)]">
                    <span className="font-bold text-amber-800 dark:text-[var(--accent-tangerine)]">MA20:</span>
                    <span className="font-bold text-slate-800 dark:text-[var(--text-primary)]">{ma20 ? ma20.toFixed(2) : '—'}</span>
                    <span className={`text-[11px] font-bold ${ma20 && price && price >= ma20 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                      {ma20 && price ? `${price >= ma20 ? '+' : ''}${(((price - ma20) / ma20) * 100).toFixed(1)}%` : '—'}
                    </span>
                  </div>
                  <div className="flex justify-between items-center bg-slate-50 dark:bg-[var(--bg-surface-subtle)] px-2.5 py-1.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)]">
                    <span className="font-bold text-sky-700 dark:text-sky-400">MA50:</span>
                    <span className="font-bold text-slate-800 dark:text-[var(--text-primary)]">{ma50 ? ma50.toFixed(2) : '—'}</span>
                    <span className={`text-[11px] font-bold ${ma50 && price && price >= ma50 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                      {ma50 && price ? `${price >= ma50 ? '+' : ''}${(((price - ma50) / ma50) * 100).toFixed(1)}%` : '—'}
                    </span>
                  </div>
                  <div className="flex justify-between items-center bg-slate-50 dark:bg-[var(--bg-surface-subtle)] px-2.5 py-1.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)]">
                    <span className="font-bold text-amber-800 dark:text-[var(--accent-gold)]">VWAP:</span>
                    <span className="font-bold text-slate-800 dark:text-[var(--text-primary)]">{vwapVal ? vwapVal.toFixed(2) : '—'}</span>
                    <span className={`text-[11px] font-bold ${vwapVal && price && price >= vwapVal ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                      {vwapVal && price ? `${price >= vwapVal ? '+' : ''}${(((price - vwapVal) / vwapVal) * 100).toFixed(1)}%` : '—'}
                    </span>
                  </div>
                  {bbUpper !== null && bbLower !== null && bbMiddle !== null && (
                    <div className="flex justify-between items-center bg-slate-50 dark:bg-[var(--bg-surface-subtle)] px-2.5 py-1.5 rounded-[8px] border border-slate-200 dark:border-[var(--border-hairline)]">
                      <span className="font-bold text-sky-700 dark:text-sky-400">BB Band:</span>
                      <span className="font-bold text-slate-800 dark:text-[var(--text-primary)]">
                        {bbLower.toFixed(2)} – {bbUpper.toFixed(2)}
                      </span>
                      <span className="text-[11px] font-bold text-sky-700 dark:text-sky-400">
                        {(((bbUpper - bbLower) / bbMiddle) * 100).toFixed(1)}%
                      </span>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </CockpitErrorBoundary>

          {/* Dòng tiền Khối ngoại & Tự doanh 10 phiên + Ghi chú phân tích cá nhân */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            <div className="lg:col-span-8">
              <SymbolInvestorFlowPanel symbol={symbol} />
            </div>
            <div className="lg:col-span-4 bg-[var(--bg-surface)] border border-[var(--border-hairline)] rounded-[6px] p-3 flex flex-col justify-between space-y-2">
              <div className="flex items-center justify-between">
                <label htmlFor={`note-${symbol}`} className="text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
                  Ghi chú cá nhân ({symbol})
                </label>
                <span className="text-[10px] text-[var(--text-muted)] font-mono">Lưu cục bộ trình duyệt</span>
              </div>
              <textarea
                id={`note-${symbol}`}
                rows={3}
                value={getNote(symbol)}
                onChange={(e) => setNote(symbol, e.target.value)}
                placeholder={`Ghi chú luận điểm đầu tư, vùng giá mục tiêu cho ${symbol}...`}
                className="w-full text-xs p-2 rounded-[6px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none focus:border-[var(--accent-tangerine)] resize-none"
              />
            </div>
          </div>

          {/* Bảng Thống Kê 10 Phiên Gần Nhất */}
          <CockpitErrorBoundary widgetName="Bảng Thống kê Định lượng 10 Phiên Gần nhất" onReset={handleRefreshAll}>
            <div className="workstation-pane p-3.5 transition-colors">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <div>
                  <div className="text-xs font-bold uppercase tracking-wider font-mono text-slate-900 dark:text-[var(--text-primary)] flex items-center gap-2">
                    <span>Thống kê 10 phiên giao dịch gần nhất</span>
                    <span className="px-1.5 py-0.5 rounded-[6px] text-[10px] font-mono font-bold bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)] border border-emerald-200 dark:border-[var(--bull-mint)]/30">
                      DỮ LIỆU EOD
                    </span>
                  </div>
                  <div className="text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)]">
                    Biến động giá, thanh khoản và dải Bollinger thực tế theo phiên
                  </div>
                </div>
                <div className="text-[11px] font-mono text-[var(--text-muted)]">BIẾN ĐỘNG & THANH KHOẢN</div>
              </div>

              <div className="overflow-x-auto max-h-[480px] overflow-y-auto border border-slate-200 dark:border-[var(--border-hairline)] rounded-[6px]">
                <table className="w-full text-left text-[13px] font-mono">
                  <thead className="sticky top-0 bg-slate-50 dark:bg-[var(--bg-surface-subtle)] z-10 border-b border-slate-200 dark:border-[var(--border-hairline)]">
                    <tr className="text-slate-600 dark:text-[var(--text-secondary)] text-[11px] font-semibold tracking-wider uppercase select-none">
                      <th scope="col" className="py-2.5 px-3 text-left">Phiên (Ngày)</th>
                      <th scope="col" className="py-2.5 px-3 text-right">Đóng cửa</th>
                      <th scope="col" className="py-2.5 px-3 text-right">Biến động %</th>
                      <th scope="col" className="py-2.5 px-3 text-right">Khối lượng</th>
                      <th scope="col" className="py-2.5 px-3 text-right">Vol / TB 20P</th>
                      <th scope="col" className="py-2.5 px-3 text-right">Cách đỉnh 52T</th>
                      <th scope="col" className="py-2.5 px-3 text-right">VWAP</th>
                      <th scope="col" className="py-2.5 px-3 text-right">BB Width</th>
                      <th scope="col" className="py-2.5 px-3 text-right">Volatility 20</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)]">
                    {recent10Sessions.length === 0 ? (
                      <tr>
                        <td colSpan={9} className="py-8 text-center text-slate-500 dark:text-[var(--text-secondary)] text-[13px]">
                          Chưa có dữ liệu lịch sử phiên nến cho {symbol}.
                        </td>
                      </tr>
                    ) : (
                      recent10Sessions.map((b, idx) => {
                        const isPos = b.dailyChangePct >= 0
                        const isVolSurge = b.volRatio >= 1.25
                        const isVolDry = b.volRatio <= 0.75
                        return (
                          <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition-colors h-[38px]">
                            <td className="py-1.5 px-3 text-left font-bold text-slate-800 dark:text-[var(--text-primary)]">
                              {String(b.time).slice(0, 10)}
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular font-bold text-slate-900 dark:text-[var(--text-primary)]">
                              {b.close.toFixed(2)}
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular">
                              <span className={`text-[12px] font-bold ${isPos ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                                {isPos ? '+' : ''}
                                {b.dailyChangePct.toFixed(2)}%
                              </span>
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                              {(b.volume / 1e6).toFixed(2)}M
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular">
                              <span
                                className={`px-1.5 py-0.5 rounded-[8px] text-[11px] font-bold ${
                                  isVolSurge
                                    ? 'bg-[var(--accent-tangerine-soft)] text-amber-800 dark:text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/30'
                                    : isVolDry
                                    ? 'text-[var(--text-muted)]'
                                    : 'text-slate-700 dark:text-[var(--text-secondary)]'
                                }`}
                              >
                                {b.volRatio.toFixed(2)}x
                              </span>
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                              <span className={b.offHighPct >= -5 ? 'text-emerald-700 dark:text-[var(--bull-mint)] font-semibold' : 'text-slate-600 dark:text-[var(--text-secondary)]'}>
                                {b.offHighPct.toFixed(1)}%
                              </span>
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                              {b.vwap ? b.vwap.toFixed(2) : '—'}
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                              {b.bbWidth !== null ? `${b.bbWidth.toFixed(1)}%` : '—'}
                            </td>
                            <td className="py-1.5 px-3 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                              {typeof b.volatility_20 === 'number' && Number.isFinite(b.volatility_20)
                                ? `${(b.volatility_20 * 100).toFixed(1)}%`
                                : '—'}
                            </td>
                          </tr>
                        )
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </CockpitErrorBoundary>
        </div>
      )}

      {/* TAB 2: ĐỊNH GIÁ P/B BAND & CAMELS */}
      {activeDetailTab === 'VALUATION_CAMELS' && (
        <div
          role="tabpanel"
          id="symbol-detail-tabpanel"
          aria-labelledby="symbol-tab-val"
          className="space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 px-1">
            <span className="text-xs text-[var(--text-secondary)]">
              Đối chuẩn tứ phân vị riêng cho <strong>{symbol}</strong>.
            </span>
            <button
              type="button"
              onClick={() => {
                if (onNavigateToComparison) onNavigateToComparison()
                else if (typeof window !== 'undefined') window.location.assign('/dashboard/comparison')
              }}
              className="px-3 py-1.5 rounded-[8px] bg-[var(--accent-tangerine-soft)] hover:brightness-110 text-[var(--accent-tangerine)] text-xs font-bold transition cursor-pointer"
            >
              So sánh sâu đa mã →
            </button>
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          <CockpitErrorBoundary widgetName="Định giá Kỹ thuật (P/B Band)" onReset={handleRefreshAll}>
            <Suspense fallback={<ChartSkeleton heightClass="h-[340px]" label="Đang nạp dải định giá P/B..." />}>
              <ValuationBandChart symbol={symbol} />
            </Suspense>
          </CockpitErrorBoundary>
          <CockpitErrorBoundary widgetName="Đối sánh Tứ phân vị Ngành" onReset={handleRefreshAll}>
            <BulletBenchmarkWidget
              symbol={symbol}
              currentMetrics={{
                nim: bankInfo?.nim,
                roe: bankInfo?.roe,
                roa: bankInfo?.roa,
                ldr: bankInfo?.ldr,
                equity_ratio: bankInfo?.equity && bankInfo?.total_assets ? (bankInfo.equity / bankInfo.total_assets) * 100 : null,
                pb: bankInfo?.pb,
              }}
            />
          </CockpitErrorBoundary>
          </div>
        </div>
      )}

      {/* TAB 3: HỒ SƠ QUẢN TRỊ & TIN TỨC */}
      {activeDetailTab === 'GOVERNANCE_NEWS' && (
        <div
          role="tabpanel"
          id="symbol-detail-tabpanel"
          aria-labelledby="symbol-tab-gov"
          className="space-y-3"
        >
          <div className="workstation-pane p-4 transition-colors">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 mb-3 border-b border-slate-100 dark:border-[var(--border-hairline)]">
              <div>
                <h3 className="text-sm font-bold font-mono text-slate-900 dark:text-[var(--text-primary)] uppercase tracking-wider">
                  Hồ sơ doanh nghiệp & kiểm toán ngân hàng
                </h3>
                <p className="text-[11px] font-mono text-slate-500 dark:text-[var(--text-secondary)]">
                  Thông tin pháp lý, truy xuất kiểm toán BCTC và an toàn vốn thực tế từ Lakehouse
                </p>
              </div>
              {onNavigateToNews && (
                <button
                  type="button"
                  onClick={onNavigateToNews}
                  className="px-3 py-1.5 rounded-[8px] bg-[var(--accent-tangerine-soft)] hover:brightness-110 text-[var(--accent-tangerine)] text-xs font-bold transition cursor-pointer flex items-center gap-1"
                >
                  <span>Xem toàn bộ tin &amp; Event Study {symbol} →</span>
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 font-mono text-xs">
              <div className="p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                <div className="text-slate-500 dark:text-[var(--text-secondary)] text-[10px] uppercase font-semibold">
                  Tên pháp lý & trụ sở
                </div>
                <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] mt-1">
                  {profile?.bank_name || bankInfo?.bank_name || '—'}
                </div>
                <div className="text-slate-500 dark:text-[var(--text-secondary)] text-[10px] mt-2 font-mono-tabular">
                  Thành lập: {profile?.founded_year ?? 'Chưa công bố'}
                  {profile?.charter_capital_ty ? ` • VĐL: ${Math.round(profile.charter_capital_ty).toLocaleString('vi-VN')} tỷ` : ''}
                </div>
                <div className="text-slate-500 dark:text-[var(--text-secondary)] text-[10px] mt-0.5 truncate" title={profile?.headquarters || undefined}>
                  Trụ sở: {profile?.headquarters || 'Chưa công bố'}
                </div>
              </div>

              <div className="p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                <div className="text-slate-500 dark:text-[var(--text-secondary)] text-[10px] uppercase font-semibold">
                  Kiểm toán độc lập BCTC
                </div>
                <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] mt-1">
                  {resolvedAuditor}
                </div>
                <div className="text-slate-600 dark:text-[var(--text-secondary)] text-[10px] mt-2 font-semibold">
                  Ý kiến kiểm toán: {govSummary.opinionLabel}
                </div>
                <div className="text-[var(--text-muted)] text-[10px] mt-0.5">
                  {govSummary.fiscalYear ? `Năm BCTC: ${govSummary.fiscalYear} • ` : ''}
                  {govSummary.totalOcrPages > 0 ? `${govSummary.totalOcrPages} trang OCR` : 'Chưa trích xuất trang OCR'}
                </div>
              </div>

              <div className="p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                <div className="text-slate-500 dark:text-[var(--text-secondary)] text-[10px] uppercase font-semibold">
                  An toàn vốn & Chất lượng nợ
                </div>
                <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] mt-1 font-mono-tabular">
                  CAR: {carValue !== null ? `${carValue.toFixed(2)}%` : 'Chưa công bố'}
                </div>
                <div className="text-slate-500 dark:text-[var(--text-secondary)] text-[10px] mt-2 font-mono-tabular">
                  Tỷ lệ nợ xấu NPL: {nplValue !== null ? `${nplValue.toFixed(2)}%` : 'Chưa công bố'}
                </div>
              </div>
            </div>

            {profile?.description && (
              <div className="mt-3 p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono text-slate-700 dark:text-[var(--text-secondary)] leading-relaxed flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-bold text-slate-900 dark:text-[var(--text-primary)] block mb-1">
                    Hồ sơ tổ chức phát hành ({symbol}):
                  </span>
                  <span>{profile.description.replace(/^Ngân hàng\s+Ngân hàng\b/i, 'Ngân hàng')}</span>
                </div>
                {profile.website && (
                  <a
                    href={
                      /^https?:\/\//i.test(profile.website)
                        ? profile.website
                        : `https://${profile.website.replace(/^\/+/, '')}`
                    }
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[11px] font-semibold text-amber-800 dark:text-[var(--accent-tangerine)] hover:underline shrink-0"
                  >
                    Website chính thức →
                  </a>
                )}
              </div>
            )}

            {/* Cổ đông lớn, Giao dịch nội bộ & Công ty con */}
            {ownershipData && (
              <div className="mt-4 grid grid-cols-1 lg:grid-cols-3 gap-3 text-xs font-mono">
                <div className="p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                  <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] uppercase text-[11px] mb-2">
                    Cổ đông &amp; Ban lãnh đạo sở hữu ({ownershipData.major_shareholders.length})
                  </div>
                  {ownershipData.major_shareholders.length === 0 ? (
                    <div className="text-[11px] text-[var(--text-muted)]">Chưa có dữ liệu công bố</div>
                  ) : (
                    <div className="space-y-1 max-h-48 overflow-y-auto">
                      {ownershipData.major_shareholders.slice(0, 8).map((sh, i) => (
                        <div key={i} className="flex justify-between gap-2 py-0.5 border-b border-slate-200/60 dark:border-[var(--border-hairline)] text-[11px]">
                          <span className="truncate text-slate-800 dark:text-[var(--text-primary)]" title={sh.shareholder_name}>{sh.shareholder_name}</span>
                          <span className="shrink-0 font-semibold tabular-nums text-[var(--accent-tangerine)]">{sh.ownership_pct.toFixed(2)}%</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                  <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] uppercase text-[11px] mb-2">
                    Giao dịch nội bộ gần đây ({ownershipData.insider_trades.length})
                  </div>
                  {ownershipData.insider_trades.length === 0 ? (
                    <div className="text-[11px] text-[var(--text-muted)]">Chưa có giao dịch nội bộ gần đây</div>
                  ) : (
                    <div className="space-y-1 max-h-48 overflow-y-auto">
                      {ownershipData.insider_trades.slice(0, 6).map((tr, i) => (
                        <div key={i} className="py-1 border-b border-slate-200/60 dark:border-[var(--border-hairline)] text-[10.5px]">
                          <div className="flex justify-between gap-2">
                            <span className="font-semibold truncate text-slate-800 dark:text-[var(--text-primary)]">{tr.insider_name}</span>
                            <span className={tr.action === 'MUA' ? 'text-[var(--bull-mint)] font-bold' : tr.action === 'BÁN' ? 'text-[var(--bear-coral)] font-bold' : 'text-[var(--text-muted)]'}>
                              {tr.action} {Math.round(tr.executed_volume || tr.plan_volume).toLocaleString('vi-VN')}
                            </span>
                          </div>
                          <div className="text-[10px] text-[var(--text-muted)] flex justify-between">
                            <span className="truncate">{tr.position || 'Nội bộ'}</span>
                            <span>{tr.execution_date || tr.published_date}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)]">
                  <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] uppercase text-[11px] mb-2">
                    Công ty con &amp; Liên kết ({ownershipData.subsidiaries.length})
                  </div>
                  {ownershipData.subsidiaries.length === 0 ? (
                    <div className="text-[11px] text-[var(--text-muted)]">Chưa có dữ liệu công ty con</div>
                  ) : (
                    <div className="space-y-1 max-h-48 overflow-y-auto">
                      {ownershipData.subsidiaries.slice(0, 8).map((sub, i) => (
                        <div key={i} className="flex justify-between gap-2 py-0.5 border-b border-slate-200/60 dark:border-[var(--border-hairline)] text-[11px]">
                          <span className="truncate text-slate-800 dark:text-[var(--text-primary)]" title={sub.company_name}>{sub.company_name}</span>
                          <span className="shrink-0 font-semibold tabular-nums text-emerald-700 dark:text-[var(--bull-mint)]">{sub.ownership_pct.toFixed(1)}%</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Dòng công bố & Truy xuất kiểm toán IR */}
            <div className="mt-3 pt-3 border-t border-slate-100 dark:border-[var(--border-hairline)]">
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-1.5 text-xs font-mono font-bold uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
                  <FileText className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" aria-hidden="true" />
                  <span>Nhật ký tài liệu BCTC & Kiểm toán đã trích xuất</span>
                </div>
                <span className="text-[10px] font-mono text-[var(--text-muted)]">
                  {auditLineage?.filing_traces?.length ?? 0} hồ sơ
                </span>
              </div>

              {!auditLineage?.filing_traces || auditLineage.filing_traces.length === 0 ? (
                <div className="p-3 rounded-[6px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono text-slate-600 dark:text-[var(--text-secondary)]">
                  Chưa có hồ sơ kiểm toán BCTC chi tiết cho {symbol} trong bảng truy vết IR.
                </div>
              ) : (
                <div className="overflow-x-auto border border-slate-200 dark:border-[var(--border-hairline)] rounded-[6px]">
                  <table className="w-full text-left text-xs font-mono">
                    <thead className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border-b border-slate-200 dark:border-[var(--border-hairline)] text-[10px] uppercase text-slate-600 dark:text-[var(--text-secondary)]">
                      <tr>
                        <th scope="col" className="py-2 px-3">Kỳ BCTC</th>
                        <th scope="col" className="py-2 px-3">Tài liệu gốc</th>
                        <th scope="col" className="py-2 px-3">Kiểm toán</th>
                        <th scope="col" className="py-2 px-3">Ý kiến</th>
                        <th scope="col" className="py-2 px-3 text-right">Trang</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)]">
                      {auditLineage.filing_traces.slice(0, 6).map((trace) => (
                        <tr key={trace.file_id} className="hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] h-9">
                          <td className="py-1.5 px-3 font-bold text-slate-800 dark:text-[var(--text-primary)] whitespace-nowrap">
                            {trace.fiscal_year ?? '—'} • {trace.report_period ?? '—'}
                          </td>
                          <td className="py-1.5 px-3 text-slate-600 dark:text-[var(--text-secondary)] max-w-[260px] truncate" title={trace.file_name ?? undefined}>
                            {trace.file_name ?? 'Chưa công bố'}
                          </td>
                          <td className="py-1.5 px-3 text-slate-700 dark:text-[var(--text-primary)]">
                            {isPresentLabel(trace.auditor_name) ? trace.auditor_name : 'Chưa công bố'}
                          </td>
                          <td className="py-1.5 px-3 text-slate-600 dark:text-[var(--text-secondary)]">
                            {isPresentLabel(trace.audit_opinion_type)
                              ? formatAuditOpinionLabel(trace.audit_opinion_type)
                              : 'Chưa công bố'}
                          </td>
                          <td className="py-1.5 px-3 text-right font-mono-tabular text-slate-500 dark:text-[var(--text-secondary)]">
                            {trace.total_pages ?? '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
