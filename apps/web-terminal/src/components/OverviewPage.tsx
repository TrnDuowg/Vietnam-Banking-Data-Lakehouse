/**
 * @spec dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
 */
import React, { useState, useMemo, useRef, Suspense, lazy } from 'react'
import { RotateCcw, ChevronUp, ChevronDown } from 'lucide-react'
import { useSectorPulse, useSectorCapHistory, useLeaderboard, useMovers, useMacroIndicators } from '../queries/useMarketData'
import { SectorMacroChart } from './SectorMacroChart'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'
import { KpiCardSkeleton } from './CockpitSkeleton'
import { useCockpitFilterStore } from '../context/useCockpitFilterStore'
import { matchesVietnameseSearch } from '../utils/textUtils'
import { MoversWidget } from './MoversWidget'
import { OverviewMacroRail } from './OverviewMacroRail'
import { OverviewBentoHero, type HeroHorizon } from './OverviewBentoHero'
import { OverviewJewelKpis } from './OverviewJewelKpis'
import { WatchlistBar } from './WatchlistBar'
import { useWatchlistStore } from '../context/useWatchlistStore'
import {
  LeaderboardTable,
  type ScreenerSortKey,
  type ScreenerSortOrder,
} from './LeaderboardTable'

const SectorTreemapChart = lazy(() =>
  import('./SectorTreemapChart').then((m) => ({ default: m.SectorTreemapChart }))
)

interface OverviewPageProps {
  onNavigateToSymbol: (symbol: string) => void
  onNavigateToAllBanks?: () => void
}

function calculateMedian(values: number[]): number | null {
  if (values.length === 0) return null
  const sorted = [...values].sort((a, b) => a - b)
  const mid = Math.floor(sorted.length / 2)
  return sorted.length % 2 !== 0 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  onNavigateToSymbol,
}) => {
  const { data: pulse, isLoading: pulseLoading, refetch: refetchPulse } = useSectorPulse()
  const { data: leaderboard = [], isLoading: leaderboardLoading, refetch: refetchLeaderboard } = useLeaderboard()
  const { data: movers, isLoading: moversLoading } = useMovers()
  const { data: macroIndicatorsData } = useMacroIndicators(30)

  const latestMacro = useMemo(() => {
    const records = macroIndicatorsData?.records ?? []
    let newest = macroIndicatorsData?.latest ?? null
    for (const r of records) {
      if (!newest || (r.date && r.date.localeCompare(newest.date ?? '') > 0)) {
        newest = r
      }
    }
    return newest
  }, [macroIndicatorsData])

  const handleRefreshAll = () => {
    refetchPulse()
    refetchLeaderboard()
  }

  const {
    selectedExchange,
    setExchange,
    selectedSegment,
    setSegment,
    selectedQuadrant,
    setQuadrant,
    selectedValuationBucket,
    selectedRoeBucket,
    searchQuery,
    setSearchQuery,
    resetAllFilters,
    highlightedSymbol,
    setHighlightedSymbol,
    triggerDrillThrough,
  } = useCockpitFilterStore()

  const [macroVisualMode, setMacroVisualMode] = useState<'SCATTER' | 'TREEMAP'>('SCATTER')
  const [showKpis, setShowKpis] = useState<boolean>(true)
  const [heroHorizon, setHeroHorizon] = useState<HeroHorizon>('1M')
  const [onlyWatchlist, setOnlyWatchlist] = useState<boolean>(false)
  const { watchlist } = useWatchlistStore()
  const { data: capHistoryData } = useSectorCapHistory(heroHorizon)
  const [sortKey, setSortKey] = useState<ScreenerSortKey>('quant_score')
  const [sortOrder, setSortOrder] = useState<ScreenerSortOrder>('desc')

  const segmentCounts = useMemo(() => {
    return {
      all: leaderboard.length,
      big4: leaderboard.filter((b) => b.segment === 'BIG4').length,
      topPrivate: leaderboard.filter((b) => b.segment === 'TOP_PRIVATE').length,
      midSmall: leaderboard.filter((b) => b.segment === 'MID_SMALL').length,
    }
  }, [leaderboard])

  const pbThresholds = useMemo(() => {
    const validPbs = leaderboard
      .map((b) => b.pb)
      .filter((pb): pb is number => typeof pb === 'number' && !Number.isNaN(pb) && pb > 0)
      .sort((a, b) => a - b)

    if (validPbs.length === 0) return null

    const getPercentile = (p: number) => {
      const idx = (validPbs.length - 1) * p
      const lower = Math.floor(idx)
      const upper = Math.ceil(idx)
      const weight = idx - lower
      return validPbs[lower] * (1 - weight) + validPbs[upper] * weight
    }

    return {
      p25: Number(getPercentile(0.25).toFixed(2)),
      p75: Number(getPercentile(0.75).toFixed(2)),
    }
  }, [leaderboard])

  const allMedianPb = useMemo(() => {
    const validPbs = leaderboard
      .map((b) => b.pb)
      .filter((v): v is number => typeof v === 'number' && !Number.isNaN(v) && v > 0)
    return calculateMedian(validPbs) ?? pulse?.median_pb ?? null
  }, [leaderboard, pulse])

  const allMedianRoe = useMemo(() => {
    const validRoes = leaderboard
      .map((b) => b.roe)
      .filter((v): v is number => typeof v === 'number' && !Number.isNaN(v) && v > 0)
    return calculateMedian(validRoes) ?? pulse?.median_roe ?? null
  }, [leaderboard, pulse])

  const quadrantCounts = useMemo(() => {
    if (allMedianPb === null || allMedianRoe === null) {
      return { q1: 0, q2: 0, q3: 0, q4: 0 }
    }
    let q1 = 0
    let q2 = 0
    let q3 = 0
    let q4 = 0
    for (const b of leaderboard) {
      if (b.pb == null || b.roe == null) continue
      if (b.pb < allMedianPb && b.roe >= allMedianRoe) q1++
      else if (b.pb >= allMedianPb && b.roe >= allMedianRoe) q2++
      else if (b.pb < allMedianPb && b.roe < allMedianRoe) q3++
      else if (b.pb >= allMedianPb && b.roe < allMedianRoe) q4++
    }
    return { q1, q2, q3, q4 }
  }, [leaderboard, allMedianPb, allMedianRoe])

  const filteredBanks = useMemo(() => {
    const medPb = allMedianPb ?? 0
    const medRoe = allMedianRoe ?? 0
    const p25 = pbThresholds?.p25 ?? 0
    const p75 = pbThresholds?.p75 ?? Infinity

    const list = leaderboard.filter((b) => {
      const matchSeg = selectedSegment === 'ALL' || b.segment === selectedSegment
      const matchEx = selectedExchange === 'ALL' || b.exchange === selectedExchange

      let matchQuad = true
      if (selectedQuadrant !== 'ALL') {
        if (allMedianPb === null || allMedianRoe === null || b.pb == null || b.roe == null) {
          matchQuad = false
        } else if (selectedQuadrant === 'Q1') {
          matchQuad = b.pb < medPb && b.roe >= medRoe
        } else if (selectedQuadrant === 'Q2') {
          matchQuad = b.pb >= medPb && b.roe >= medRoe
        } else if (selectedQuadrant === 'Q3') {
          matchQuad = b.pb < medPb && b.roe < medRoe
        } else if (selectedQuadrant === 'Q4') {
          matchQuad = b.pb >= medPb && b.roe < medRoe
        }
      }

      let matchVal = true
      if (selectedValuationBucket !== 'ALL') {
        if (b.pb == null || !pbThresholds) matchVal = false
        else if (selectedValuationBucket === 'UNDERVALUED') matchVal = b.pb < p25
        else if (selectedValuationBucket === 'FAIR') matchVal = b.pb >= p25 && b.pb <= p75
        else if (selectedValuationBucket === 'EXPENSIVE') matchVal = b.pb > p75
      }

      let matchRoe = true
      if (selectedRoeBucket !== 'ALL') {
        if (b.roe == null) matchRoe = false
        else if (selectedRoeBucket === 'HIGH') matchRoe = b.roe >= 18
        else if (selectedRoeBucket === 'MID') matchRoe = b.roe >= 12 && b.roe < 18
        else if (selectedRoeBucket === 'LOW') matchRoe = b.roe < 12
      }

      const matchSearch =
        !searchQuery.trim() ||
        matchesVietnameseSearch(b.symbol, searchQuery) ||
        matchesVietnameseSearch(b.bank_name, searchQuery)

      const matchWatchlist = !onlyWatchlist || watchlist.includes(b.symbol)

      return matchSeg && matchEx && matchQuad && matchVal && matchRoe && matchSearch && matchWatchlist
    })

    return [...list].sort((a, b) => {
      if (sortKey === 'symbol') {
        const sA = a.symbol || ''
        const sB = b.symbol || ''
        return sortOrder === 'asc' ? sA.localeCompare(sB) : sB.localeCompare(sA)
      }
      const rawA = a[sortKey]
      const rawB = b[sortKey]
      const numA =
        typeof rawA === 'number' && !Number.isNaN(rawA)
          ? rawA
          : sortOrder === 'asc'
          ? Infinity
          : -Infinity
      const numB =
        typeof rawB === 'number' && !Number.isNaN(rawB)
          ? rawB
          : sortOrder === 'asc'
          ? Infinity
          : -Infinity
      return sortOrder === 'asc' ? numA - numB : numB - numA
    })
  }, [
    leaderboard,
    selectedSegment,
    selectedExchange,
    selectedQuadrant,
    selectedValuationBucket,
    selectedRoeBucket,
    searchQuery,
    sortKey,
    sortOrder,
    pbThresholds,
    allMedianPb,
    allMedianRoe,
    onlyWatchlist,
    watchlist,
  ])

  const topCapBank = useMemo(() => {
    const withCap = filteredBanks.filter(
      (b) => typeof b.market_cap === 'number' && Number.isFinite(b.market_cap) && b.market_cap > 0
    )
    if (withCap.length === 0) return null
    return [...withCap].sort((a, b) => (b.market_cap ?? 0) - (a.market_cap ?? 0))[0]
  }, [filteredBanks])

  const totalMarketCap = useMemo(() => {
    return leaderboard.reduce((acc, b) => acc + (b.market_cap || 0), 0)
  }, [leaderboard])

  const slicedMetrics = useMemo(() => {
    const isFiltered =
      selectedSegment !== 'ALL' ||
      selectedExchange !== 'ALL' ||
      selectedQuadrant !== 'ALL' ||
      selectedValuationBucket !== 'ALL' ||
      selectedRoeBucket !== 'ALL' ||
      onlyWatchlist ||
      searchQuery.trim() !== ''

    const count = filteredBanks.length
    const totalCount = leaderboard.length

    const validPbs = filteredBanks
      .map((b) => b.pb)
      .filter((v): v is number => typeof v === 'number' && !Number.isNaN(v) && v > 0)
    const medianPb = calculateMedian(validPbs) ?? (isFiltered ? null : allMedianPb)
    const pbDelta =
      medianPb !== null && allMedianPb !== null ? Number((medianPb - allMedianPb).toFixed(2)) : null

    const validPes = filteredBanks
      .map((b) => b.pe)
      .filter((v): v is number => typeof v === 'number' && !Number.isNaN(v) && v > 0)
    const medianPe = calculateMedian(validPes) ?? (isFiltered ? null : pulse?.median_pe ?? null)

    const validRoes = filteredBanks
      .map((b) => b.roe)
      .filter((v): v is number => typeof v === 'number' && !Number.isNaN(v) && v > 0)
    const medianRoe = calculateMedian(validRoes) ?? (isFiltered ? null : allMedianRoe)
    const roeDelta =
      medianRoe !== null && allMedianRoe !== null
        ? Number((medianRoe - allMedianRoe).toFixed(1))
        : null

    const highRoeCount = filteredBanks.filter((b) => (b.roe ?? 0) >= 18).length

    const topRoeBanks = [...filteredBanks]
      .filter((b) => typeof b.roe === 'number' && !Number.isNaN(b.roe) && b.roe > 0)
      .sort((a, b) => (b.roe ?? 0) - (a.roe ?? 0))
      .slice(0, 2)
    const topRoeStr =
      topRoeBanks.length > 0
        ? topRoeBanks.map((b) => `${b.symbol} (${(b.roe ?? 0).toFixed(1)}%)`).join(' • ')
        : 'Chưa có dữ liệu'

    const banksWithEquity = filteredBanks.filter(
      (b) => (b.total_assets ?? 0) > 0 && (b.equity ?? 0) > 0
    )
    const avgEquityRatio =
      banksWithEquity.length > 0
        ? (banksWithEquity.reduce((sum, b) => sum + b.equity! / b.total_assets!, 0) /
            banksWithEquity.length) *
          100
        : isFiltered
        ? null
        : pulse?.avg_equity_ratio ?? null

    const banksWithLdr = filteredBanks.filter(
      (b) => typeof b.ldr === 'number' && !Number.isNaN(b.ldr) && b.ldr > 0
    )
    const avgLdr =
      banksWithLdr.length > 0
        ? banksWithLdr.reduce((sum, b) => sum + b.ldr!, 0) / banksWithLdr.length
        : isFiltered
        ? null
        : pulse?.avg_ldr ?? null

    const validNpls = filteredBanks
      .map((b) => b.npl)
      .filter((v): v is number => typeof v === 'number' && !Number.isNaN(v) && v >= 0)
    const medianNpl = calculateMedian(validNpls)

    const validLlrs = filteredBanks
      .map((b) => b.llr)
      .filter((v): v is number => typeof v === 'number' && !Number.isNaN(v) && v > 0)
    const medianLlr = calculateMedian(validLlrs) ?? (isFiltered ? null : pulse?.provision_coverage_ratio ?? null)

    const estTurnoverTy =
      filteredBanks.reduce((sum, b) => sum + (b.volume ?? 0) * (b.close ?? 0), 0) / 1e6
    const totalVolumeM = filteredBanks.reduce((sum, b) => sum + (b.volume ?? 0), 0) / 1e6

    const allTurnoverTy =
      leaderboard.reduce((sum, b) => sum + (b.volume ?? 0) * (b.close ?? 0), 0) / 1e6
    const turnoverSharePct = allTurnoverTy > 0 ? (estTurnoverTy / allTurnoverTy) * 100 : 100

    const advancers = filteredBanks.filter((b) => b.daily_change_pct > 0.05).length
    const decliners = filteredBanks.filter((b) => b.daily_change_pct < -0.05).length
    const unchanged = count - advancers - decliners
    const avgReturn =
      count > 0 ? filteredBanks.reduce((s, b) => s + b.daily_change_pct, 0) / count : 0

    let directionLabel = 'Cân bằng'
    let directionClass =
      'bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] border-slate-200 dark:border-[var(--border-hairline)]'

    if (avgReturn >= 0.05) {
      if (advancers >= decliners) {
        directionLabel = 'Tích cực'
        directionClass =
          'bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-[var(--bull-mint)] border-emerald-200 dark:border-[var(--bull-mint)]/30'
      } else {
        directionLabel = 'Phân hóa (Kéo trụ)'
        directionClass =
          'bg-amber-50 dark:bg-[var(--accent-gold-soft)] text-amber-800 dark:text-[var(--accent-gold)] border-amber-200 dark:border-[var(--accent-gold)]/30'
      }
    } else if (avgReturn <= -0.05) {
      if (decliners >= advancers) {
        directionLabel = 'Áp lực bán'
        directionClass =
          'bg-rose-50 dark:bg-[var(--bear-coral-soft)] text-rose-700 dark:text-[var(--bear-coral)] border-rose-200 dark:border-[var(--bear-coral)]/30'
      } else {
        directionLabel = 'Phân hóa (Đè trụ)'
        directionClass =
          'bg-amber-50 dark:bg-[var(--accent-gold-soft)] text-amber-800 dark:text-[var(--accent-gold)] border-amber-200 dark:border-[var(--accent-gold)]/30'
      }
    }

    const totalAssetsSum = filteredBanks.reduce((sum, b) => sum + (b.total_assets ?? 0), 0)
    const allAssetsSum = leaderboard.reduce((sum, b) => sum + (b.total_assets ?? 0), 0)
    const assetsSharePct = allAssetsSum > 0 ? (totalAssetsSum / allAssetsSum) * 100 : 100

    return {
      isFiltered,
      count,
      totalCount,
      medianPb,
      allMedianPb,
      pbDelta,
      medianPe,
      medianRoe,
      allMedianRoe,
      roeDelta,
      highRoeCount,
      topRoeStr,
      avgEquityRatio,
      avgLdr,
      medianNpl,
      medianLlr,
      estTurnoverTy: estTurnoverTy > 0 ? estTurnoverTy : isFiltered ? 0 : pulse?.est_turnover_ty ?? 0,
      totalVolumeM: totalVolumeM > 0 ? totalVolumeM : isFiltered ? 0 : pulse?.total_volume_m ?? 0,
      turnoverSharePct,
      advancers,
      decliners,
      unchanged,
      directionLabel,
      directionClass,
      assetsSharePct,
    }
  }, [
    filteredBanks,
    leaderboard,
    pulse,
    selectedSegment,
    selectedExchange,
    selectedQuadrant,
    selectedValuationBucket,
    selectedRoeBucket,
    searchQuery,
    onlyWatchlist,
    allMedianPb,
    allMedianRoe,
  ])

  const pbSparklineData = useMemo(() => {
    const list = filteredBanks
      .filter((b) => typeof b.pb === 'number' && !Number.isNaN(b.pb) && b.pb > 0)
      .sort((a, b) => (a.pb ?? 0) - (b.pb ?? 0))

    if (list.length === 0) return null

    const pbs = list.map((b) => b.pb!)
    const min = pbs[0]
    const max = pbs[pbs.length - 1]
    const w = 74
    const h = 16
    const padX = 3
    const padY = 2
    const benchmarkMin = 0.6
    const benchmarkMax = 3.2

    const points = pbs.map((val, idx) => {
      const x = list.length === 1 ? padX + w / 2 : padX + (idx / (list.length - 1)) * w
      const normY = Math.max(0, Math.min(1, (val - benchmarkMin) / (benchmarkMax - benchmarkMin)))
      const y = padY + (1 - normY) * h
      return { x, y, val, symbol: list[idx].symbol }
    })

    const pathD =
      points.length === 1
        ? `M ${padX} ${points[0].y.toFixed(1)} L ${padX + w} ${points[0].y.toFixed(1)}`
        : points.reduce(
            (acc, pt, i) => `${acc} ${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`,
            ''
          )

    const areaD =
      points.length === 1
        ? `M ${padX} ${points[0].y.toFixed(1)} L ${padX + w} ${points[0].y.toFixed(1)} L ${padX + w} ${padY + h} L ${padX} ${padY + h} Z`
        : `${pathD} L ${points[points.length - 1].x.toFixed(1)} ${padY + h} L ${points[0].x.toFixed(1)} ${padY + h} Z`

    const medianY =
      allMedianPb !== null
        ? padY +
          (1 -
            Math.max(
              0,
              Math.min(1, (allMedianPb - benchmarkMin) / (benchmarkMax - benchmarkMin))
            )) *
            h
        : undefined

    return {
      points,
      pathD,
      areaD,
      medianY,
      tooltip: `Phân bổ P/B (${list.length} mã): ${min.toFixed(2)}x – ${max.toFixed(2)}x${
        allMedianPb !== null ? ` • Trung vị: ${allMedianPb.toFixed(2)}x` : ''
      }`,
    }
  }, [filteredBanks, allMedianPb])

  const volumeSparklineData = useMemo(() => {
    const list = [...filteredBanks]
      .filter((b) => (b.volume ?? 0) > 0)
      .sort((a, b) => (b.volume ?? 0) - (a.volume ?? 0))

    if (list.length === 0) return null

    const maxVol = list[0].volume || 1
    const displayList = list.slice(0, 14)
    const n = displayList.length
    const totalW = 74
    const totalH = 16
    const padY = 2
    const gap = n > 8 ? 1 : 2
    const barW = Math.max(2, Math.floor((totalW - (n - 1) * gap) / n))

    const bars = displayList.map((b, i) => {
      const barH = Math.max(2, Math.round(((b.volume ?? 0) / maxVol) * totalH))
      const x = i * (barW + gap)
      const y = padY + totalH - barH
      return {
        symbol: b.symbol,
        x,
        y,
        width: barW,
        height: barH,
        volumeM: ((b.volume ?? 0) / 1e6).toFixed(1),
      }
    })

    return {
      bars,
      tooltip: `Thanh khoản (${list.length} mã) • Dẫn đầu: ${list[0].symbol} (${((list[0].volume ?? 0) / 1e6).toFixed(1)}M CP)`,
    }
  }, [filteredBanks])

  const handleExportFilteredCsv = () => {
    if (!filteredBanks || filteredBanks.length === 0) return

    const sanitizeCsvField = (val: string | number | null | undefined): string => {
      if (val === null || val === undefined) return '""'
      const str = String(val)
      const clean = /^[=+\-@\t\r]/.test(str) ? `'${str}` : str
      return `"${clean.replace(/"/g, '""')}"`
    }

    const headers = [
      'STT',
      'Mã CP',
      'Tên Ngân Hàng',
      'Sàn',
      'Phân Khúc',
      'Giá Khớp Lệnh (VND)',
      'Biến Động Phiên (%)',
      'Vốn Hóa (Tỷ VND)',
      'P/B (x)',
      'P/E (x)',
      'ROE (%)',
      'NIM (%)',
      'CASA (%)',
      'NPL (%)',
      'LLR (%)',
      'CAR (%)',
      'Khối Lượng Khớp (CP)',
      'Điểm Định Lượng Tổng Hợp',
    ]

    const rows = filteredBanks.map((b, idx) => [
      idx + 1,
      sanitizeCsvField(b.symbol),
      sanitizeCsvField(b.bank_name),
      sanitizeCsvField(b.exchange),
      sanitizeCsvField(
        b.segment === 'BIG4'
          ? 'Quốc doanh (Big 4)'
          : b.segment === 'TOP_PRIVATE'
          ? 'TMCP Hàng đầu'
          : 'TMCP Vừa & Nhỏ'
      ),
      sanitizeCsvField(b.close < 500 ? Math.round(b.close * 1000) : Math.round(b.close)),
      sanitizeCsvField(`${b.daily_change_pct >= 0 ? '+' : ''}${b.daily_change_pct.toFixed(2)}%`),
      sanitizeCsvField(b.market_cap ? Math.round(b.market_cap) : ''),
      sanitizeCsvField(b.pb != null ? b.pb.toFixed(2) : ''),
      sanitizeCsvField(b.pe != null ? b.pe.toFixed(1) : ''),
      sanitizeCsvField(b.roe != null ? b.roe.toFixed(1) : ''),
      sanitizeCsvField(b.nim != null ? b.nim.toFixed(2) : ''),
      sanitizeCsvField(b.casa != null ? b.casa.toFixed(1) : ''),
      sanitizeCsvField(b.npl != null ? b.npl.toFixed(2) : ''),
      sanitizeCsvField(b.llr != null ? b.llr.toFixed(0) : ''),
      sanitizeCsvField(b.car != null ? b.car.toFixed(1) : ''),
      sanitizeCsvField(b.volume ?? 0),
      sanitizeCsvField(b.quant_score != null ? b.quant_score.toFixed(1) : ''),
    ])

    const csvContent =
      '\uFEFF' + [headers.map((h) => `"${h}"`).join(','), ...rows.map((r) => r.join(','))].join('\r\n')
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.setAttribute('href', url)
    link.setAttribute('download', `bang_dinh_gia_27_ngan_hang_${new Date().toISOString().slice(0, 10)}.csv`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  const handleOpenSymbolTerminal = (sym: string) => {
    triggerDrillThrough(sym, 'overview')
    onNavigateToSymbol(sym)
  }

  const activeFilterSummary = slicedMetrics.isFiltered
    ? `Sàn: ${selectedExchange}, Nhóm: ${selectedSegment}, Vùng: ${selectedQuadrant}, Từ khóa: "${searchQuery}"`
    : undefined

  const wasEverFilteredRef = useRef(false)
  if (slicedMetrics.isFiltered) {
    wasEverFilteredRef.current = true
  }
  const liveFilterAnnouncement = slicedMetrics.isFiltered
    ? `Đang lọc: ${slicedMetrics.count} trên ${slicedMetrics.totalCount || 27} ngân hàng`
    : wasEverFilteredRef.current
    ? `Đã khôi phục hiển thị toàn bộ ${slicedMetrics.totalCount || 27} ngân hàng`
    : ''

  return (
    <div className="border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-200 dark:bg-[var(--border-hairline)] flex flex-col gap-[1px] rounded-[2px] overflow-hidden">
      <h1 className="sr-only">Tổng quan thị trường và Định giá 27 Ngân hàng Việt Nam</h1>
      <div
        role="status"
        aria-live="polite"
        aria-atomic="true"
        data-testid="cockpit-filter-live-status"
        className="sr-only"
      >
        {liveFilterAnnouncement}
      </div>
      {/* SPEC-18 Module 3: Kestro Asymmetric Bento Hero 2.8:1 */}
      <div className="bg-[var(--bg-canvas)] p-3 border-b border-slate-200 dark:border-[var(--border-hairline)]">
        <OverviewBentoHero
          pulse={pulse}
          macroLatest={latestMacro}
          totalMarketCap={totalMarketCap}
          activeHorizon={heroHorizon}
          onSelectHorizon={setHeroHorizon}
          capHistory={capHistoryData?.points}
          capHistoryMeta={capHistoryData}
        />
      </div>

      {/* Market Pulse Strip (Breadth & Top Cap — deduplicated from Jewel KPIs) */}
      <div className="bg-[var(--bg-surface)] px-3 py-2 flex flex-wrap items-center justify-between gap-2.5 text-xs font-mono">
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <span className="w-2 h-2 rounded-[1px] bg-[var(--bull-mint)] shrink-0" />
          <span className="font-bold text-slate-800 dark:text-[var(--text-primary)] uppercase tracking-wider">
            Độ rộng phiên:
          </span>
          <span className="text-slate-600 dark:text-[var(--text-secondary)]">
            <strong className="text-emerald-700 dark:text-[var(--bull-mint)] font-mono-tabular">
              {slicedMetrics.advancers}
            </strong>
            /{slicedMetrics.count} mã tăng,{' '}
            <strong className="text-rose-700 dark:text-[var(--bear-coral)] font-mono-tabular">
              {slicedMetrics.decliners}
            </strong>{' '}
            mã giảm (1D)
            {topCapBank && topCapBank.market_cap ? (
              <>
                {' · '}
                <strong className="text-[var(--accent-tangerine)]">{topCapBank.symbol}</strong> dẫn đầu vốn hóa (
                <span className="font-mono-tabular text-slate-900 dark:text-[var(--text-primary)] font-semibold">
                  {(topCapBank.market_cap / 1e3).toFixed(1)} nghìn tỷ
                </span>
                )
              </>
            ) : null}
          </span>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          <span className="text-[10px] text-[var(--text-muted)] font-mono-tabular">
            Đứng giá: <strong className="text-slate-900 dark:text-[var(--text-primary)]">{slicedMetrics.unchanged}</strong>
          </span>
          <div
            className="w-28 sm:w-36 h-[4px] bg-slate-200 dark:bg-[var(--bg-canvas)] overflow-hidden flex border border-slate-200 dark:border-[var(--border-hairline)]"
            title={`Tăng: ${slicedMetrics.advancers} | Đứng: ${slicedMetrics.unchanged} | Giảm: ${slicedMetrics.decliners}`}
          >
            <div
              className="bg-[var(--bull-mint)] h-full transition-all"
              style={{ width: `${slicedMetrics.count > 0 ? (slicedMetrics.advancers / slicedMetrics.count) * 100 : 0}%` }}
            />
            <div
              className="bg-[var(--warn-amber)] h-full transition-all"
              style={{ width: `${slicedMetrics.count > 0 ? (slicedMetrics.unchanged / slicedMetrics.count) * 100 : 0}%` }}
            />
            <div
              className="bg-[var(--bear-coral)] h-full transition-all"
              style={{ width: `${slicedMetrics.count > 0 ? (slicedMetrics.decliners / slicedMetrics.count) * 100 : 0}%` }}
            />
          </div>
        </div>
      </div>

      {/* 3-Column Tiled Workstation Grid (240px | 1fr | 280px) */}
      <div className="grid grid-cols-1 xl:grid-cols-[240px_minmax(0,1fr)_280px] gap-[1px] bg-slate-200 dark:bg-[var(--border-hairline)] items-stretch">
        {/* LEFT RAIL (240px): Segment & Exchange Slicers, Q1-Q4 Quadrants, Movers */}
        <aside className="bg-[var(--bg-surface)] flex flex-col divide-y divide-slate-200 dark:divide-[var(--border-hairline)] font-mono" aria-label="Bộ lọc ngang và biến động phiên">
          {/* Segment & Exchange Slicer Pane */}
          <section className="p-3 space-y-2.5">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
                Phân khúc & Sàn
              </span>
              <kbd className="px-1.5 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-[9.5px] font-bold text-slate-600 dark:text-[var(--text-secondary)]">
                Ctrl+K
              </kbd>
            </div>

            <div className="space-y-1 text-[11px]">
              {[
                { id: 'ALL' as const, label: 'Tất cả ngân hàng', count: segmentCounts.all, dot: '' },
                { id: 'BIG4' as const, label: 'Quốc doanh (Big 4)', count: segmentCounts.big4, dot: 'bg-[var(--bull-mint)]' },
                { id: 'TOP_PRIVATE' as const, label: 'TMCP Hàng đầu', count: segmentCounts.topPrivate, dot: 'bg-[var(--accent-tangerine)]' },
                { id: 'MID_SMALL' as const, label: 'Quy mô Vừa & Nhỏ', count: segmentCounts.midSmall, dot: 'bg-sky-400' },
              ].map((seg) => {
                const isActive = selectedSegment === seg.id
                return (
                  <button
                    key={seg.id}
                    type="button"
                    aria-pressed={isActive}
                    onClick={() => setSegment(seg.id)}
                    className={`w-full flex items-center justify-between px-2 py-1.5 rounded-[3px] transition cursor-pointer border ${
                      isActive
                        ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                        : 'bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] border-slate-200/70 dark:border-[var(--border-hairline)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <span className="flex items-center gap-1.5 truncate">
                      {seg.dot && (
                        <span
                          className={`w-1.5 h-1.5 rounded-[1px] shrink-0 ${
                            isActive ? 'bg-white dark:bg-[#090d11]' : seg.dot
                          }`}
                          aria-hidden="true"
                        />
                      )}
                      <span className="truncate">{seg.label}</span>
                    </span>
                    <span className="font-mono-tabular text-[10px] shrink-0">{seg.count}</span>
                  </button>
                )
              })}
            </div>

            <div className="grid grid-cols-4 gap-1 pt-1 border-t border-slate-200 dark:border-[var(--border-hairline)] text-[10.5px]">
              {(['ALL', 'HOSE', 'HNX', 'UPCOM'] as const).map((ex) => (
                <button
                  key={ex}
                  type="button"
                  aria-pressed={selectedExchange === ex}
                  onClick={() => setExchange(ex)}
                  className={`py-1 min-h-[24px] rounded-[3px] text-center transition cursor-pointer border ${
                    selectedExchange === ex
                      ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                      : 'bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] border-slate-200/70 dark:border-[var(--border-hairline)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                  }`}
                >
                  {ex === 'ALL' ? 'Tất cả' : ex}
                </button>
              ))}
            </div>
          </section>

          {/* 4-Quadrant Valuation Slicer */}
          <section className="p-3 space-y-2">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
                Vùng ma trận P/B · ROE
              </span>
              {selectedQuadrant !== 'ALL' && (
                <button
                  type="button"
                  onClick={() => setQuadrant('ALL')}
                  className="text-[10px] text-[var(--accent-tangerine)] hover:underline cursor-pointer"
                >
                  Tất cả
                </button>
              )}
            </div>

            <div className="space-y-1 text-[10.5px]">
              {[
                { id: 'Q1' as const, label: 'Q1 · Rẻ · ROE cao', count: quadrantCounts.q1, tone: 'text-emerald-700 dark:text-[var(--bull-mint)]' },
                { id: 'Q2' as const, label: 'Q2 · Đầu ngành', count: quadrantCounts.q2, tone: 'text-orange-700 dark:text-[var(--accent-tangerine)]' },
                { id: 'Q3' as const, label: 'Q3 · Chờ phục hồi', count: quadrantCounts.q3, tone: 'text-slate-600 dark:text-[var(--text-secondary)]' },
                { id: 'Q4' as const, label: 'Q4 · Định giá cao', count: quadrantCounts.q4, tone: 'text-rose-700 dark:text-[var(--bear-coral)]' },
              ].map((q) => {
                const active = selectedQuadrant === q.id
                return (
                  <button
                    key={q.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setQuadrant(active ? 'ALL' : q.id)}
                    className={`w-full flex items-center justify-between px-2 py-1.5 rounded-[3px] transition cursor-pointer border ${
                      active
                        ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border-transparent'
                        : 'bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border-slate-200/70 dark:border-[var(--border-hairline)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)]'
                    }`}
                  >
                    <span className={active ? 'text-white dark:text-[#090d11]' : q.tone}>{q.label}</span>
                    <span className="font-mono-tabular">{q.count} mã</span>
                  </button>
                )
              })}
            </div>

            {slicedMetrics.isFiltered && (
              <div className="pt-2 border-t border-slate-200 dark:border-[var(--border-hairline)] space-y-1.5">
                <div className="flex items-center justify-between text-[10.5px] text-slate-600 dark:text-[var(--text-secondary)]">
                  <span>
                    Khớp <strong className="text-slate-900 dark:text-[var(--text-primary)]">{slicedMetrics.count}/{slicedMetrics.totalCount || 27}</strong> mã
                  </span>
                  <span className="font-mono-tabular">{slicedMetrics.assetsSharePct.toFixed(1)}% TS</span>
                </div>
                <button
                  type="button"
                  onClick={resetAllFilters}
                  className="w-full py-1 px-2 rounded-[3px] bg-[var(--bear-coral-soft)] text-rose-700 dark:text-[var(--bear-coral)] border border-[var(--bear-coral)]/30 text-[10.5px] font-semibold flex items-center justify-center gap-1 cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3" aria-hidden="true" />
                  <span>Xóa toàn bộ bộ lọc</span>
                </button>
              </div>
            )}
          </section>

          {/* Compact Top Movers Widget */}
          <CockpitErrorBoundary widgetName="Biến động phiên" onReset={handleRefreshAll}>
            <MoversWidget
              movers={movers ?? null}
              loading={moversLoading}
              onSelectSymbol={handleOpenSymbolTerminal}
              compact
              tiled
            />
          </CockpitErrorBoundary>
        </aside>

        {/* CENTER WORKSTATION (1fr): Continuous 4-Cell HUD Strip + Visual Canvas */}
        <div className="bg-[var(--bg-surface)] flex flex-col divide-y divide-slate-200 dark:divide-[var(--border-hairline)] min-w-0">
          <CockpitErrorBoundary widgetName="Thẻ Nhịp đập KPI 4 Tầng" onReset={handleRefreshAll}>
            <section className="flex flex-col">
              <div
                className={`px-3 py-2 flex items-center justify-between bg-[var(--bg-surface-subtle)]/50 ${
                  showKpis ? 'border-b border-slate-200 dark:border-[var(--border-hairline)]' : ''
                }`}
              >
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider font-mono text-slate-800 dark:text-[var(--text-primary)]">
                    Chỉ số định lượng tập chọn
                  </span>
                  <span className="text-[10px] font-mono text-[var(--text-muted)]">
                    • {slicedMetrics.isFiltered ? `${slicedMetrics.count}/${slicedMetrics.totalCount || 27} mã đang lọc` : `${slicedMetrics.totalCount || 27} mã toàn ngành`}
                  </span>
                </div>
                <button
                  type="button"
                  aria-expanded={showKpis}
                  onClick={() => setShowKpis((prev) => !prev)}
                  className="flex items-center gap-1 px-2 py-1 min-h-[24px] rounded-[3px] text-[10.5px] font-mono text-slate-600 hover:text-slate-900 dark:text-[var(--text-secondary)] dark:hover:text-[var(--text-primary)] bg-slate-100 dark:bg-[var(--bg-surface)] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] border border-slate-200 dark:border-[var(--border-hairline)] transition cursor-pointer"
                  title={showKpis ? 'Thu gọn dải thẻ KPI' : 'Mở rộng dải thẻ KPI'}
                >
                  <span>{showKpis ? 'Thu gọn KPI' : 'Mở rộng KPI'}</span>
                  {showKpis ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                </button>
              </div>

              {showKpis &&
                (pulseLoading && leaderboardLoading ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 2xl:grid-cols-4 gap-[1px] bg-slate-200 dark:bg-[var(--border-hairline)]">
                    <KpiCardSkeleton />
                    <KpiCardSkeleton />
                    <KpiCardSkeleton />
                    <KpiCardSkeleton />
                  </div>
                ) : (
                  <div className="px-3 py-1 bg-[var(--bg-canvas)]">
                    <OverviewJewelKpis
                      metrics={{
                        medianPb: slicedMetrics.medianPb,
                        medianPe: slicedMetrics.medianPe,
                        pbDelta: slicedMetrics.pbDelta,
                        estTurnoverTy: slicedMetrics.estTurnoverTy,
                        turnoverSharePct: slicedMetrics.turnoverSharePct,
                        totalVolumeM: slicedMetrics.totalVolumeM,
                        medianRoe: slicedMetrics.medianRoe,
                        roeDelta: slicedMetrics.roeDelta,
                        highRoeCount: slicedMetrics.highRoeCount,
                        count: slicedMetrics.count,
                        avgEquityRatio: slicedMetrics.avgEquityRatio,
                        medianNpl: slicedMetrics.medianNpl,
                        medianLlr: slicedMetrics.medianLlr,
                        medianLdr: slicedMetrics.avgLdr,
                        bctcPeriod: pulse?.bctc_period,
                        isFiltered: slicedMetrics.isFiltered,
                        p25Pb: pbThresholds?.p25,
                        p75Pb: pbThresholds?.p75,
                        topRoeStr: slicedMetrics.topRoeStr,
                      }}
                      pbSparklineData={pbSparklineData}
                      volumeSparklineData={volumeSparklineData}
                    />
                  </div>
                ))}
            </section>
          </CockpitErrorBoundary>

          {/* CENTER VISUAL CANVAS: SCATTER vs TREEMAP */}
          <div className="p-3 transition-colors flex-1">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2">
              <div className="flex items-center space-x-1 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono">
                <button
                  type="button"
                  aria-pressed={macroVisualMode === 'SCATTER'}
                  onClick={() => setMacroVisualMode('SCATTER')}
                  className={`px-3 py-1 rounded-[3px] transition font-semibold text-xs cursor-pointer ${
                    macroVisualMode === 'SCATTER'
                      ? 'bg-white text-[var(--accent-tangerine)] dark:bg-[var(--accent-tangerine)] dark:text-[#090d11] dark:font-bold border border-slate-200 dark:border-transparent'
                      : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                  }`}
                >
                  Ma Trận Định Giá (P/B vs ROE)
                </button>
                <button
                  type="button"
                  aria-pressed={macroVisualMode === 'TREEMAP'}
                  onClick={() => setMacroVisualMode('TREEMAP')}
                  className={`px-3 py-1 rounded-[3px] transition font-semibold text-xs cursor-pointer ${
                    macroVisualMode === 'TREEMAP'
                      ? 'bg-white text-[var(--accent-tangerine)] dark:bg-[var(--accent-tangerine)] dark:text-[#090d11] dark:font-bold border border-slate-200 dark:border-transparent'
                      : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                  }`}
                >
                  Bản Đồ Vốn Hóa & Tài Sản (Treemap)
                </button>
              </div>
              <span className="text-[10.5px] font-mono text-[var(--text-muted)] uppercase tracking-wider font-semibold">
                {macroVisualMode === 'SCATTER'
                  ? '4 vùng định giá vĩ mô toàn ngành'
                  : '27 mã theo quy mô tài sản'}
              </span>
            </div>

            <CockpitErrorBoundary
              widgetName={
                macroVisualMode === 'SCATTER'
                  ? 'Biểu đồ Vĩ mô P/B vs ROE'
                  : 'Bản Đồ Treemap Quy Mô'
              }
              fallbackHeight="min-h-[460px]"
              onReset={handleRefreshAll}
            >
              {macroVisualMode === 'TREEMAP' ? (
                <Suspense
                  fallback={
                    <div className="h-[460px] flex items-center justify-center text-xs font-mono text-[var(--text-muted)]">
                      Đang tải bản đồ vốn hóa...
                    </div>
                  }
                >
                  <SectorTreemapChart
                    banks={filteredBanks.length > 0 ? filteredBanks : leaderboard}
                    onSelectSymbol={(sym) => setHighlightedSymbol(sym)}
                    onDrillThrough={handleOpenSymbolTerminal}
                  />
                </Suspense>
              ) : (
                <SectorMacroChart
                  banks={leaderboard}
                  medianPb={slicedMetrics.allMedianPb ?? undefined}
                  medianRoe={slicedMetrics.allMedianRoe ?? undefined}
                  showSegmentToolbar={false}
                  onSelectSymbol={handleOpenSymbolTerminal}
                  highlightedSymbol={highlightedSymbol}
                  selectedExchange={selectedExchange}
                  selectedSegment={selectedSegment}
                  selectedQuadrant={selectedQuadrant}
                  onSelectQuadrant={setQuadrant}
                  selectedValuationBucket={selectedValuationBucket}
                  selectedRoeBucket={selectedRoeBucket}
                  pbThresholds={pbThresholds ?? undefined}
                  onSelectSegment={setSegment}
                  onHighlightSymbol={setHighlightedSymbol}
                />
              )}
            </CockpitErrorBoundary>
          </div>
        </div>

        {/* RIGHT RAIL (280px): NHNN Macro Rates, Interbank ON Sparkline, FX & Lakehouse Health */}
        <OverviewMacroRail pulse={pulse} bankCount={leaderboard.length} tiled />
      </div>

      {/* Below-Fold 14-Column Screener Table */}
      <WatchlistBar
        onlyWatchlist={onlyWatchlist}
        onToggleOnlyWatchlist={() => setOnlyWatchlist((v) => !v)}
        onSelectSymbol={handleOpenSymbolTerminal}
      />
      <CockpitErrorBoundary widgetName="Bảng Screener 27 Ngân hàng" onReset={handleRefreshAll}>
        <LeaderboardTable
          items={filteredBanks}
          loading={leaderboardLoading}
          totalBankCount={leaderboard.length}
          medianPb={slicedMetrics.allMedianPb}
          medianRoe={slicedMetrics.allMedianRoe}
          bctcPeriod={pulse?.bctc_period}
          marketPeriod={pulse?.market_period}
          highlightedSymbol={highlightedSymbol}
          onHighlightSymbol={setHighlightedSymbol}
          onSelectSymbol={handleOpenSymbolTerminal}
          filterMode="external"
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          sortKey={sortKey}
          sortOrder={sortOrder}
          onSortChange={(nextKey, nextOrder) => {
            setSortKey(nextKey)
            setSortOrder(nextOrder)
          }}
          selectedQuadrant={selectedQuadrant}
          onSelectQuadrant={setQuadrant}
          q1Count={quadrantCounts.q1}
          onResetFilters={resetAllFilters}
          activeFilterDescription={activeFilterSummary}
          onExportCsv={handleExportFilteredCsv}
          tiled
        />
      </CockpitErrorBoundary>
    </div>
  )
}
