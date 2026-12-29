import { useEffect, useRef, useState } from 'react'
import {
  createChart,
  ColorType,
  CrosshairMode,
  LineSeries,
  CandlestickSeries,
  HistogramSeries,
  type IChartApi,
  type ISeriesApi,
} from 'lightweight-charts'
import { BarChart3, RefreshCw } from 'lucide-react'
import { ALL_BANK_SYMBOLS } from '../api'
import { useTechnicalBars } from '../queries/useMarketData'
import { useTheme } from '../context/ThemeContext'

interface Props {
  selectedSymbol?: string
  onSelectSymbol?: (symbol: string) => void
  timeframe?: '15m' | '1H' | '1D' | '1W'
  onTimeframeChange?: (tf: '15m' | '1H' | '1D' | '1W') => void
  hideSymbolSelect?: boolean
  height?: number
  tiled?: boolean
}

interface RangeOption {
  key: string
  label: string
  tooltip?: string
}

// Bảng phạm vi thời gian chuẩn sàn giao dịch, dùng nhãn tiếng Việt rõ ràng tránh nhầm lẫn với nến ngày
const RANGE_OPTIONS: RangeOption[] = [
  { key: 'DEFAULT', label: '140 Nến', tooltip: '140 phiên gần nhất (Chuẩn độ rộng)' },
  { key: '3M', label: '3T', tooltip: '3 Tháng (~65 phiên)' },
  { key: '6M', label: '6T', tooltip: '6 Tháng (~130 phiên)' },
  { key: 'YTD', label: 'YTD', tooltip: 'Từ đầu năm hiện tại đến nay' },
  { key: '1Y', label: '1 Năm', tooltip: '1 Năm (~250 phiên)' },
  { key: '3Y', label: '3 Năm', tooltip: '3 Năm (~750 phiên)' },
  { key: '5Y', label: '5 Năm', tooltip: '5 Năm (~1.250 phiên)' },
  { key: 'ALL', label: 'TẤT CẢ', tooltip: 'Toàn bộ lịch sử niêm yết' },
]

export const TradingViewChart = ({
  selectedSymbol = 'VCB',
  onSelectSymbol,
  timeframe: controlledTimeframe,
  onTimeframeChange,
  hideSymbolSelect = false,
  height = 520,
  tiled = false,
}: Props) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'
  const chartContainerRef = useRef<HTMLDivElement>(null)
  const chartInstanceRef = useRef<IChartApi | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const vwapSeriesRef = useRef<ISeriesApi<'Line'> | null>(null)
  const upperBandsRef = useRef<ISeriesApi<'Line'> | null>(null)
  const lowerBandsRef = useRef<ISeriesApi<'Line'> | null>(null)

  // Candlestick timeframe state (15m, 1H, 1D, 1W)
  const [internalTimeframe, setInternalTimeframe] = useState<'15m' | '1H' | '1D' | '1W'>('1D')
  const timeframe = controlledTimeframe ?? internalTimeframe
  const setTimeframe = (nextTf: '15m' | '1H' | '1D' | '1W') => {
    setInternalTimeframe(nextTf)
    onTimeframeChange?.(nextTf)
  }
  const [currentSymbol, setCurrentSymbol] = useState<string>(selectedSymbol)
  const [showVwap, setShowVwap] = useState(true)
  const [showBands, setShowBands] = useState(true)
  const [activeRange, setActiveRange] = useState<string>('DEFAULT')
  const [liveAnnouncement, setLiveAnnouncement] = useState<string>('')

  // Hovered bar tracking for real-time OHLCV legend
  const [hoveredBar, setHoveredBar] = useState<{
    open: number
    high: number
    low: number
    close: number
    time: string
  } | null>(null)

  // Dynamic visible range tracking (Cập nhật tức thì số nến và ngày thực tế đang hiển thị trên màn hình)
  const [visibleInfo, setVisibleInfo] = useState<{
    count: number
    fromDate: string
    toDate: string
  } | null>(null)

  // Track symbol changes to anchor viewport
  const lastLoadedKeyRef = useRef<string>('')
  const barsRef = useRef<any[]>([])

  // Sync external symbol selection
  useEffect(() => {
    if (selectedSymbol && selectedSymbol !== currentSymbol) {
      setCurrentSymbol(selectedSymbol)
    }
  }, [selectedSymbol, currentSymbol])

  // Lấy tới 5.000 nến Daily để hỗ trợ lùi sâu về quá khứ tới 20 năm (DuckDB query < 15ms)
  const timeframeLimit = 5000

  const { data: candlestickData, isLoading: loadingCandles } = useTechnicalBars(
    currentSymbol,
    timeframe,
    timeframeLimit
  )

  // Sync bars into ref for event callbacks
  useEffect(() => {
    barsRef.current = candlestickData?.bars || []
  }, [candlestickData])

  // Keyboard Shortcuts: Alt+1..4 (15m/1H/1D/1W), Alt+V (VWAP), Alt+B (Bollinger Bands)
  useEffect(() => {
    const handleShortcutKeyDown = (e: KeyboardEvent) => {
      if (!e.altKey || e.ctrlKey || e.metaKey) return
      const target = e.target as HTMLElement | null
      if (target) {
        const tag = target.tagName
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) {
          return
        }
      }

      const key = e.key.toLowerCase()
      if (key === '1') {
        e.preventDefault()
        setTimeframe('15m')
        setActiveRange('DEFAULT')
        setLiveAnnouncement('Đã chuyển khung nến sang 15m')
      } else if (key === '2') {
        e.preventDefault()
        setTimeframe('1H')
        setActiveRange('DEFAULT')
        setLiveAnnouncement('Đã chuyển khung nến sang 1H')
      } else if (key === '3') {
        e.preventDefault()
        setTimeframe('1D')
        setActiveRange('DEFAULT')
        setLiveAnnouncement('Đã chuyển khung nến sang 1D')
      } else if (key === '4') {
        e.preventDefault()
        setTimeframe('1W')
        setActiveRange('DEFAULT')
        setLiveAnnouncement('Đã chuyển khung nến sang 1W')
      } else if (key === 'v') {
        e.preventDefault()
        setShowVwap((prev) => {
          const next = !prev
          setLiveAnnouncement(`Chỉ báo VWAP đã ${next ? 'bật' : 'tắt'}`)
          return next
        })
      } else if (key === 'b') {
        e.preventDefault()
        setShowBands((prev) => {
          const next = !prev
          setLiveAnnouncement(`Dải Bollinger Bands đã ${next ? 'bật' : 'tắt'}`)
          return next
        })
      }
    }

    window.addEventListener('keydown', handleShortcutKeyDown)
    return () => window.removeEventListener('keydown', handleShortcutKeyDown)
  }, [])

  // 1. Mount Chart Canvas (Chỉ khởi tạo duy nhất 1 lần khi mount)
  useEffect(() => {
    let isDisposed = false
    if (!chartContainerRef.current) return

    const container = chartContainerRef.current
    const chart = createChart(container, {
      width: container.clientWidth || 600,
      height: height,
      layout: {
        background: { type: ColorType.Solid, color: isLight ? '#ffffff' : '#0f151b' },
        textColor: isLight ? '#475569' : '#8fa09d',
        fontSize: 10,
        fontFamily: 'Fira Code, monospace, system-ui',
      },
      grid: {
        vertLines: { color: isLight ? 'rgba(226, 232, 240, 0.7)' : 'rgba(233, 243, 240, 0.05)' },
        horzLines: { color: isLight ? 'rgba(226, 232, 240, 0.7)' : 'rgba(233, 243, 240, 0.05)' },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: isLight ? 'rgba(100, 116, 139, 0.4)' : 'rgba(233, 243, 240, 0.3)',
          width: 1,
          style: 3,
        },
        horzLine: {
          color: isLight ? 'rgba(100, 116, 139, 0.4)' : 'rgba(233, 243, 240, 0.3)',
          width: 1,
          style: 3,
        },
      },
      rightPriceScale: {
        borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.08)',
        scaleMargins: {
          top: 0.08,
          bottom: 0.2,
        },
      },
      timeScale: {
        borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.08)',
        timeVisible: false,
        secondsVisible: false,
      },
    })
    chartInstanceRef.current = chart

    // Tạo nến Candlestick series (Chuẩn sàn: Bull Mint #35d49a & Bear Coral #ff6a5c)
    candleSeriesRef.current = chart.addSeries(CandlestickSeries, {
      upColor: '#35d49a',
      downColor: '#ff6a5c',
      borderVisible: false,
      wickUpColor: '#35d49a',
      wickDownColor: '#ff6a5c',
    })

    // Tạo Volume Histogram series
    const volSeries = chart.addSeries(HistogramSeries, {
      color: '#35d49a',
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    })
    chart.priceScale('volume').applyOptions({
      scaleMargins: {
        top: 0.8,
        bottom: 0,
      },
    })
    volumeSeriesRef.current = volSeries

    // Crosshair hover listener for real-time OHLC inspection
    chart.subscribeCrosshairMove((param) => {
      if (isDisposed) return
      if (!param || !param.time || !param.seriesData || !candleSeriesRef.current) {
        setHoveredBar(null)
        return
      }
      const data = param.seriesData.get(candleSeriesRef.current) as any
      if (data && typeof data.close === 'number') {
        setHoveredBar({
          open: data.open,
          high: data.high,
          low: data.low,
          close: data.close,
          time: String(param.time),
        })
      } else {
        setHoveredBar(null)
      }
    })

    // Real-time visible logical range listener (Tự động cập nhật số nến và khoảng ngày khi zoom hoặc cuộn chuột)
    const handleRangeChange = (logicalRange: any) => {
      if (isDisposed || !logicalRange) return
      const bars = barsRef.current
      if (!bars || bars.length === 0) return
      const n = bars.length
      const fromIdx = Math.max(0, Math.min(n - 1, Math.floor(logicalRange.from)))
      const toIdx = Math.max(0, Math.min(n - 1, Math.ceil(logicalRange.to)))
      const count = Math.max(1, toIdx - fromIdx + 1)
      const fromDate = bars[fromIdx]?.time ? String(bars[fromIdx].time) : ''
      const toDate = bars[toIdx]?.time ? String(bars[toIdx].time) : ''

      setVisibleInfo({
        count,
        fromDate,
        toDate,
      })
    }
    chart.timeScale().subscribeVisibleLogicalRangeChange(handleRangeChange)

    // Auto resize with isDisposed guard
    const resizeObserver = new ResizeObserver((entries) => {
      if (isDisposed || !chartInstanceRef.current || !entries || entries.length === 0 || !entries[0].contentRect) return
      const { width, height: rectHeight } = entries[0].contentRect
      if (width > 0) {
        chartInstanceRef.current.applyOptions(
          rectHeight > 0 ? { width, height: Math.floor(rectHeight) } : { width }
        )
      }
    })
    resizeObserver.observe(container)

    return () => {
      isDisposed = true
      resizeObserver.disconnect()
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(handleRangeChange)
      vwapSeriesRef.current = null
      upperBandsRef.current = null
      lowerBandsRef.current = null
      candleSeriesRef.current = null
      volumeSeriesRef.current = null
      if (chartInstanceRef.current) {
        chartInstanceRef.current.remove()
        chartInstanceRef.current = null
      }
    }
  }, [])

  // 2. Cập nhật dữ liệu nến và volume (Không re-create Canvas)
  useEffect(() => {
    if (!candleSeriesRef.current || !volumeSeriesRef.current || !candlestickData?.bars) return
    const bars = candlestickData.bars
    const candlePoints = bars.map((b) => ({
      time: b.time as any,
      open: b.open,
      high: b.high,
      low: b.low,
      close: b.close,
    }))
    candleSeriesRef.current.setData(candlePoints)

    const volumePoints = bars.map((b) => ({
      time: b.time as any,
      value: b.volume,
      color: b.close >= b.open ? 'rgba(53, 212, 154, 0.35)' : 'rgba(255, 106, 92, 0.35)',
    }))
    volumeSeriesRef.current.setData(volumePoints)

    // Cập nhật chế độ hiển thị giờ (timeVisible) theo khung thời gian
    const isIntraday = timeframe === '15m' || timeframe === '1H'
    chartInstanceRef.current?.applyOptions({
      timeScale: {
        timeVisible: isIntraday,
        secondsVisible: false,
      },
    })

    const loadKey = `${currentSymbol}-${timeframe}`
    // Nếu vừa đổi symbol: neo góc nhìn mặc định chuẩn 140 nến (độ dày 6-8px)
    if (lastLoadedKeyRef.current !== loadKey) {
      lastLoadedKeyRef.current = loadKey
      setActiveRange('DEFAULT')
      const n = bars.length
      if (n > 0 && chartInstanceRef.current) {
        const fromIdx = Math.max(0, n - 140)
        chartInstanceRef.current.timeScale().setVisibleLogicalRange({
          from: fromIdx,
          to: n + 4,
        })
        setVisibleInfo({
          count: Math.min(n, 140),
          fromDate: String(bars[fromIdx]?.time || ''),
          toDate: String(bars[n - 1]?.time || ''),
        })
      }
    }
  }, [candlestickData, currentSymbol, timeframe])

  // 3. Dynamic Theme Reconfiguration (Zero-Boundary Canvas đồng bộ Obsidian Tangerine #0f151b)
  useEffect(() => {
    if (!chartInstanceRef.current) return
    chartInstanceRef.current.applyOptions({
      layout: {
        background: { type: ColorType.Solid, color: isLight ? '#ffffff' : '#0f151b' },
        textColor: isLight ? '#475569' : '#8fa09d',
      },
      grid: {
        vertLines: { color: isLight ? 'rgba(226, 232, 240, 0.7)' : 'rgba(233, 243, 240, 0.05)' },
        horzLines: { color: isLight ? 'rgba(226, 232, 240, 0.7)' : 'rgba(233, 243, 240, 0.05)' },
      },
      crosshair: {
        vertLine: {
          color: isLight ? 'rgba(100, 116, 139, 0.4)' : 'rgba(233, 243, 240, 0.3)',
        },
        horzLine: {
          color: isLight ? 'rgba(100, 116, 139, 0.4)' : 'rgba(233, 243, 240, 0.3)',
        },
      },
      rightPriceScale: {
        borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.08)',
      },
      timeScale: {
        borderColor: isLight ? '#cbd5e1' : 'rgba(233, 243, 240, 0.08)',
      },
    })
  }, [isLight])

  // 4. Dynamic VWAP Indicator Toggle
  useEffect(() => {
    const chart = chartInstanceRef.current
    if (!chart || !candlestickData?.bars) return

    if (showVwap) {
      const vwapPoints = candlestickData.bars
        .filter((b) => b.vwap !== null)
        .map((b) => ({
          time: b.time as any,
          value: b.vwap as number,
        }))
      if (!vwapSeriesRef.current) {
        const vwapSeries = chart.addSeries(LineSeries, {
          color: '#f0b541',
          lineWidth: 1,
          title: 'VWAP',
        })
        vwapSeries.setData(vwapPoints)
        vwapSeriesRef.current = vwapSeries
      } else {
        vwapSeriesRef.current.setData(vwapPoints)
      }
    } else if (vwapSeriesRef.current) {
      chart.removeSeries(vwapSeriesRef.current)
      vwapSeriesRef.current = null
    }
  }, [showVwap, candlestickData])

  // 5. Dynamic Bollinger Bands Indicator Toggle
  useEffect(() => {
    const chart = chartInstanceRef.current
    if (!chart || !candlestickData?.bars) return

    if (showBands) {
      const upperPoints = candlestickData.bars
        .filter((b) => b.bb_upper !== null)
        .map((b) => ({
          time: b.time as any,
          value: b.bb_upper as number,
        }))
      const lowerPoints = candlestickData.bars
        .filter((b) => b.bb_lower !== null)
        .map((b) => ({
          time: b.time as any,
          value: b.bb_lower as number,
        }))

      if (!upperBandsRef.current || !lowerBandsRef.current) {
        const upperSeries = chart.addSeries(LineSeries, {
          color: 'rgba(56, 189, 248, 0.65)',
          lineWidth: 1,
          lineStyle: 2,
          title: 'Upper BB',
        })
        const lowerSeries = chart.addSeries(LineSeries, {
          color: 'rgba(56, 189, 248, 0.65)',
          lineWidth: 1,
          lineStyle: 2,
          title: 'Lower BB',
        })
        upperSeries.setData(upperPoints)
        lowerSeries.setData(lowerPoints)
        upperBandsRef.current = upperSeries
        lowerBandsRef.current = lowerSeries
      } else {
        upperBandsRef.current.setData(upperPoints)
        lowerBandsRef.current.setData(lowerPoints)
      }
    } else if (upperBandsRef.current && lowerBandsRef.current) {
      chart.removeSeries(upperBandsRef.current)
      chart.removeSeries(lowerBandsRef.current)
      upperBandsRef.current = null
      lowerBandsRef.current = null
    }
  }, [showBands, candlestickData])

  // 6. Bottom Range Selector Handler (Chuẩn sàn giao dịch, cập nhật tức thì thống kê hiển thị)
  const handleSelectRange = (rangeKey: string) => {
    const chart = chartInstanceRef.current
    if (!chart || !candlestickData?.bars || candlestickData.bars.length === 0) return
    const bars = candlestickData.bars
    const n = bars.length
    setActiveRange(rangeKey)

    if (rangeKey === 'ALL') {
      chart.timeScale().fitContent()
      setVisibleInfo({
        count: n,
        fromDate: String(bars[0]?.time || ''),
        toDate: String(bars[n - 1]?.time || ''),
      })
      return
    }

    let barCount = 140
    let fromIdx = Math.max(0, n - 140)

    if (rangeKey === 'DEFAULT') {
      barCount = 140
      fromIdx = Math.max(0, n - 140)
    } else if (rangeKey === '3M') {
      barCount = 65
      fromIdx = Math.max(0, n - 65)
    } else if (rangeKey === '6M') {
      barCount = 130
      fromIdx = Math.max(0, n - 130)
    } else if (rangeKey === '1Y') {
      barCount = 250
      fromIdx = Math.max(0, n - 250)
    } else if (rangeKey === '3Y') {
      barCount = 750
      fromIdx = Math.max(0, n - 750)
    } else if (rangeKey === '5Y') {
      barCount = 1250
      fromIdx = Math.max(0, n - 1250)
    } else if (rangeKey === 'YTD') {
      const currentYear = new Date().getFullYear().toString()
      const ytdIndex = bars.findIndex((b) => String(b.time).startsWith(currentYear))
      if (ytdIndex !== -1) {
        chart.timeScale().setVisibleLogicalRange({
          from: ytdIndex,
          to: n + 3,
        })
        setVisibleInfo({
          count: n - ytdIndex,
          fromDate: String(bars[ytdIndex]?.time || ''),
          toDate: String(bars[n - 1]?.time || ''),
        })
        return
      }
      barCount = 180
      fromIdx = Math.max(0, n - 180)
    }

    chart.timeScale().setVisibleLogicalRange({
      from: fromIdx,
      to: n + 3,
    })

    setVisibleInfo({
      count: Math.min(n, barCount),
      fromDate: String(bars[fromIdx]?.time || ''),
      toDate: String(bars[n - 1]?.time || ''),
    })
  }

  // Active bar display (compute change vs previous close / reference price to match Header HUD)
  const barsList = candlestickData?.bars ?? []
  const latestBar = barsList.length > 0 ? barsList[barsList.length - 1] : null
  const activeBar = hoveredBar || latestBar
  const activeIdx = activeBar ? barsList.findIndex((b) => b.time === activeBar.time) : -1
  const prevClose = activeIdx > 0 ? barsList[activeIdx - 1]?.close : null
  const refBaseline = prevClose && prevClose > 0 ? prevClose : activeBar?.open ?? 0
  const barDiff = activeBar && refBaseline > 0 ? activeBar.close - refBaseline : 0
  const barDiffPct = activeBar && refBaseline > 0 ? (barDiff / refBaseline) * 100 : 0
  const isUp = barDiff >= 0

  return (
    <div
      className={
        tiled
          ? 'bg-[var(--bg-surface)] h-full overflow-hidden text-slate-800 dark:text-[var(--text-primary)] transition-colors flex flex-col'
          : 'workstation-pane rounded-[2px] overflow-hidden text-slate-800 dark:text-[var(--text-primary)] transition-colors flex flex-col'
      }
    >
      {/* Cockpit Top Toolbar (Flush with chart canvas) */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 dark:border-[var(--border-hairline)] px-3 py-2 bg-[var(--bg-surface-subtle)]/60">
        {/* Title, Badge & Live OHLC Legend */}
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1.5 px-2 py-0.5 rounded-[2px] text-xs font-semibold bg-amber-50 dark:bg-[var(--accent-tangerine-soft)] text-amber-800 dark:text-[var(--accent-tangerine)] border border-amber-200 dark:border-[var(--accent-tangerine)]/30">
            <BarChart3 className="w-3.5 h-3.5 text-amber-800 dark:text-[var(--accent-tangerine)]" />
            <span>Biểu đồ nến OHLCV</span>
          </div>

          {/* Real-time OHLC Legend */}
          {activeBar && (
            <div className="flex items-center gap-2 text-[11px] font-mono">
              <span className="text-[var(--text-muted)]">{activeBar.time}</span>
              <span className="text-slate-500 dark:text-[var(--text-secondary)]">
                O <strong className="text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular">{activeBar.open.toFixed(2)}</strong>
              </span>
              <span className="text-slate-500 dark:text-[var(--text-secondary)]">
                H <strong className="text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular">{activeBar.high.toFixed(2)}</strong>
              </span>
              <span className="text-slate-500 dark:text-[var(--text-secondary)]">
                L <strong className="text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular">{activeBar.low.toFixed(2)}</strong>
              </span>
              <span className="text-slate-500 dark:text-[var(--text-secondary)]">
                C <strong className={`font-mono-tabular ${isUp ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                  {activeBar.close.toFixed(2)}
                </strong>
              </span>
              <span className={`font-bold font-mono-tabular ${isUp ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                {isUp ? '+' : ''}{barDiffPct.toFixed(2)}%
              </span>
            </div>
          )}
        </div>

        {/* Controls Toolbar */}
        <div className="flex flex-wrap items-center gap-2 font-mono">
          {!hideSymbolSelect && (
            <select
              aria-label="Chọn mã ngân hàng trên biểu đồ nến"
              value={currentSymbol}
              onChange={(e) => {
                setCurrentSymbol(e.target.value)
                onSelectSymbol?.(e.target.value)
              }}
              className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] rounded-[3px] px-2 py-0.5 text-xs text-slate-800 dark:text-[var(--text-primary)] font-mono-tabular font-semibold focus:outline-none focus:border-[var(--accent-tangerine)] cursor-pointer"
            >
              {ALL_BANK_SYMBOLS.map((sym) => (
                <option key={sym} value={sym}>
                  {sym}
                </option>
              ))}
            </select>
          )}

          {/* Multi-Timeframe Switcher (15m, 1H, 1D, 1W) */}
          <div className="flex items-center bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[3px] border border-slate-200 dark:border-[var(--border-hairline)] text-[10px] font-bold">
            {[
              { tf: '15m' as const, label: '15m', desc: 'Khung nến 15 phút (Intraday) — Alt+1' },
              { tf: '1H' as const, label: '1H', desc: 'Khung nến 1 giờ — Alt+2' },
              { tf: '1D' as const, label: '1D', desc: 'Khung nến ngày (Chuẩn) — Alt+3' },
              { tf: '1W' as const, label: '1W', desc: 'Khung nến tuần — Alt+4' },
            ].map(({ tf, label, desc }) => (
              <button
                key={tf}
                type="button"
                aria-pressed={timeframe === tf}
                onClick={() => {
                  setTimeframe(tf)
                  setActiveRange('DEFAULT')
                  setLiveAnnouncement(`Đã chuyển khung nến sang ${label}`)
                }}
                className={`px-2 py-0.5 min-h-[24px] rounded-[3px] transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
                  timeframe === tf
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                    : 'text-slate-600 hover:text-slate-900 dark:text-[var(--text-secondary)] dark:hover:text-[var(--text-primary)]'
                }`}
                title={desc}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Indicators Toggles */}
          <button
            type="button"
            aria-pressed={showVwap}
            title="Bật/tắt đường giá trung bình khối lượng VWAP (Alt+V)"
            onClick={() =>
              setShowVwap((prev) => {
                const next = !prev
                setLiveAnnouncement(`Chỉ báo VWAP đã ${next ? 'bật' : 'tắt'}`)
                return next
              })
            }
            className={`px-2 py-0.5 min-h-[24px] rounded-[3px] border text-[10px] font-semibold transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
              showVwap
                ? 'border-[var(--accent-tangerine)]/40 bg-[var(--accent-tangerine-soft)] text-amber-800 dark:text-[var(--accent-tangerine)] font-bold'
                : 'border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            VWAP
          </button>
          <button
            type="button"
            aria-pressed={showBands}
            title="Bật/tắt dải Bollinger Bands 20 phiên (Alt+B)"
            onClick={() =>
              setShowBands((prev) => {
                const next = !prev
                setLiveAnnouncement(`Dải Bollinger Bands đã ${next ? 'bật' : 'tắt'}`)
                return next
              })
            }
            className={`px-2 py-0.5 min-h-[24px] rounded-[3px] border text-[10px] font-semibold transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)] ${
              showBands
                ? 'border-sky-500/40 bg-sky-500/15 text-sky-700 dark:text-sky-400 font-bold'
                : 'border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Bollinger Bands
          </button>

          {/* Reset Zoom */}
          <button
            type="button"
            onClick={() => handleSelectRange('DEFAULT')}
            title="Khôi phục vùng hiển thị 140 phiên chuẩn"
            className="px-2 py-0.5 min-h-[24px] rounded-[3px] border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-[10px] text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] transition cursor-pointer flex items-center gap-1"
          >
            <RefreshCw className="w-2.5 h-2.5" />
            <span>Khôi phục</span>
          </button>

          {/* Query Status */}
          <div className="text-[10px] font-mono-tabular shrink-0 ml-1">
            {loadingCandles ? (
              <span className="flex items-center gap-1 text-[var(--accent-tangerine)] font-medium">
                <RefreshCw className="w-3 h-3 animate-spin" /> Đang nạp...
              </span>
            ) : (
              <span className="font-medium text-emerald-700 dark:text-[var(--bull-mint)]">
                {typeof candlestickData?.latency_ms === 'number'
                  ? `${Math.round(candlestickData.latency_ms)}ms`
                  : 'DuckDB Gold'}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Canvas Mount Container (Edge-to-Edge, zero margin, zero padding) */}
      <div
        ref={chartContainerRef}
        role="img"
        aria-label={`Biểu đồ kỹ thuật nến OHLCV và khối lượng giao dịch của ${currentSymbol} khung ${timeframe}`}
        style={tiled ? { minHeight: `${height}px` } : { height: `${height}px` }}
        className={`${tiled ? 'flex-1 ' : ''}w-full overflow-hidden relative cursor-crosshair bg-white dark:bg-[var(--bg-surface)]`}
      />

      {/* Bottom Range Selector Bar (Flush with chart canvas bottom) */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-t border-slate-100 dark:border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]/60 text-xs font-mono">
        <div className="flex flex-wrap items-center gap-1">
          <span className="text-[10px] text-[var(--text-muted)] uppercase font-semibold mr-1">
            Phạm vi:
          </span>
          {RANGE_OPTIONS.map((opt) => (
            <button
              key={opt.key}
              type="button"
              aria-pressed={activeRange === opt.key}
              onClick={() => handleSelectRange(opt.key)}
              title={opt.tooltip}
              className={`px-2 py-0.5 min-h-[24px] rounded-[3px] text-[11px] font-semibold transition cursor-pointer ${
                activeRange === opt.key
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border border-transparent font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 sm:gap-3 text-[11px] font-mono">
          <span>
            Đang hiển thị:{' '}
            <strong className="text-amber-800 dark:text-[var(--accent-tangerine)] font-bold font-mono-tabular">
              {visibleInfo?.count ? visibleInfo.count.toLocaleString() : (candlestickData?.bars?.length || 0)}
            </strong>{' '}
            nến (
            <span className="text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular font-medium">
              {visibleInfo?.fromDate || candlestickData?.bars?.[0]?.time || '—'}
            </span>{' '}
            →{' '}
            <span className="text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular font-medium">
              {visibleInfo?.toDate || candlestickData?.bars?.[candlestickData.bars.length - 1]?.time || '—'}
            </span>
            )
          </span>
          <span className="text-slate-300 dark:text-slate-700 hidden sm:inline">|</span>
          <span className="text-slate-500 dark:text-[var(--text-secondary)] hidden sm:inline">
            Tổng kho:{' '}
            <strong className="text-slate-700 dark:text-[var(--text-primary)] font-mono-tabular font-semibold">
              {candlestickData?.bars?.length ? candlestickData.bars.length.toLocaleString() : 0}
            </strong>{' '}
            nến
          </span>
        </div>
      </div>

      <div role="status" aria-live="polite" className="sr-only">
        {liveAnnouncement}
      </div>
    </div>
  )
}
