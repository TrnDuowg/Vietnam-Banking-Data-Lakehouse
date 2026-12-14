import React, { useState, useMemo } from 'react'
import {
  Info
} from 'lucide-react'
import {
  type BankLeaderboardItem
} from '../api'
import { useTheme } from '../context/ThemeContext'

export type QuadrantType = 'ALL' | 'Q1' | 'Q2' | 'Q3' | 'Q4'

interface SectorMacroChartProps {
  banks: BankLeaderboardItem[]
  medianPb?: number
  medianRoe?: number
  onSelectSymbol: (symbol: string) => void
  highlightedSymbol?: string | null
  selectedExchange?: string
  selectedSegment?: string
  selectedValuationBucket?: 'ALL' | 'UNDERVALUED' | 'FAIR' | 'EXPENSIVE'
  selectedRoeBucket?: 'ALL' | 'HIGH' | 'MID' | 'LOW'
  selectedQuadrant?: QuadrantType
  onSelectQuadrant?: (quadrant: QuadrantType) => void
  pbThresholds?: { p25: number; p75: number }
  onSelectSegment?: (segment: 'ALL' | 'BIG4' | 'TOP_PRIVATE' | 'MID_SMALL') => void
  onHighlightSymbol?: (symbol: string | null) => void
  showSegmentToolbar?: boolean
}

export const SectorMacroChart: React.FC<SectorMacroChartProps> = ({
  banks,
  medianPb = 1.3,
  medianRoe = 16.5,
  onSelectSymbol,
  highlightedSymbol = null,
  selectedExchange = 'ALL',
  selectedSegment = 'ALL',
  selectedValuationBucket = 'ALL',
  selectedRoeBucket = 'ALL',
  selectedQuadrant = 'ALL',
  onSelectQuadrant,
  pbThresholds = { p25: 1.15, p75: 1.6 },
  onSelectSegment,
  onHighlightSymbol,
  showSegmentToolbar = true
}) => {
  const { theme } = useTheme()
  const isLight = theme === 'light'
  const [hoveredBank, setHoveredBank] = useState<BankLeaderboardItem | null>(null)

  // Đếm số lượng động theo phân khúc từ danh sách banks thực tế (Zero Hardcoding)
  const segmentCounts = useMemo(() => {
    return {
      all: banks.length,
      big4: banks.filter((b) => b.segment === 'BIG4').length,
      topPrivate: banks.filter((b) => b.segment === 'TOP_PRIVATE').length,
      midSmall: banks.filter((b) => b.segment === 'MID_SMALL').length,
    }
  }, [banks])

  // Đếm số lượng theo 4 vùng ma trận theo quy ước chặt chẽ (Tie-Breaker Contract)
  // P/B < medianPb: Rẻ; P/B >= medianPb: Đắt/Cao
  // ROE >= medianRoe: Cao; ROE < medianRoe: Thấp
  const quadrantCounts = useMemo(() => {
    let q1 = 0, q2 = 0, q3 = 0, q4 = 0
    for (const b of banks) {
      if (typeof b.pb !== 'number' || Number.isNaN(b.pb) || typeof b.roe !== 'number' || Number.isNaN(b.roe)) {
        continue
      }
      const pb = b.pb
      const roe = b.roe
      if (pb < medianPb && roe >= medianRoe) q1++
      else if (pb >= medianPb && roe >= medianRoe) q2++
      else if (pb < medianPb && roe < medianRoe) q3++
      else if (pb >= medianPb && roe < medianRoe) q4++
    }
    return { q1, q2, q3, q4 }
  }, [banks, medianPb, medianRoe])

  // Lọc các ngân hàng có chỉ số hợp lệ cho Scatter Plot
  const scatterPoints = useMemo(() => {
    return banks
      .filter((b) => typeof b.pb === 'number' && Number.isFinite(b.pb) && typeof b.roe === 'number' && Number.isFinite(b.roe))
      .map((b) => ({
        ...b,
        pb: b.pb as number,
        roe: b.roe as number
      }))
  }, [banks])

  // Dải giá trị trục toạ độ Scatter Plot
  const minPb = 0.5
  const maxPb = 3.2
  const minRoe = 4.0
  const maxRoe = 28.0

  // Kích thước SVG
  const svgWidth = 840
  const svgHeight = 380
  const pad = { top: 30, right: 35, bottom: 45, left: 55 }
  const innerW = svgWidth - pad.left - pad.right
  const innerH = svgHeight - pad.top - pad.bottom

  // Helper chuyển đổi sang tọa độ SVG
  const getX = (pb: number) => {
    const clamped = Math.max(minPb, Math.min(maxPb, pb))
    return pad.left + ((clamped - minPb) / (maxPb - minPb)) * innerW
  }

  const getY = (roe: number) => {
    const clamped = Math.max(minRoe, Math.min(maxRoe, roe))
    return pad.top + innerH - ((clamped - minRoe) / (maxRoe - minRoe)) * innerH
  }

  const medX = getX(medianPb)
  const medY = getY(medianRoe)

  // Max total assets để chuẩn hóa kích thước bubble
  const maxAssets = useMemo(() => {
    const valid = banks.map((b) => b.total_assets).filter((v): v is number => typeof v === 'number' && Number.isFinite(v) && v > 0)
    return Math.max(...valid, 1000000)
  }, [banks])


  return (
    <div className="space-y-3">
      {/* Quick Segment Cross-Filter Pills (Power BI Linked Legend) */}
      {onSelectSegment && showSegmentToolbar && (
        <div className="flex flex-wrap items-center justify-between gap-2 pb-1 text-xs font-mono">
          <div className="flex items-center space-x-1.5">
            <span className="text-[11px] font-semibold text-slate-500 dark:text-[var(--text-secondary)] uppercase tracking-wider">
              Phân khúc:
            </span>
            <div className="flex items-center space-x-1 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)]">
              {[
                { id: 'ALL' as const, label: `Tất cả (${segmentCounts.all})` },
                { id: 'BIG4' as const, label: `Quốc doanh (${segmentCounts.big4})`, dot: 'bg-emerald-500' },
                { id: 'TOP_PRIVATE' as const, label: `TMCP Lớn (${segmentCounts.topPrivate})`, dot: 'bg-[var(--accent-tangerine)]' },
                { id: 'MID_SMALL' as const, label: `Vừa & Nhỏ (${segmentCounts.midSmall})`, dot: 'bg-sky-400' }
              ].map((seg) => (
                <button
                  type="button"
                  key={seg.id}
                  onClick={() => onSelectSegment(selectedSegment === seg.id && seg.id !== 'ALL' ? 'ALL' : seg.id)}
                  aria-pressed={selectedSegment === seg.id}
                  title={`Lọc phân khúc ${seg.label} trên toàn dashboard`}
                  className={`flex items-center space-x-1 px-2.5 py-1 rounded-[3px] text-xs font-medium transition cursor-pointer ${
                    selectedSegment === seg.id
                      ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold border border-[var(--accent-tangerine)]'
                      : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                  }`}
                >
                  {seg.dot && <span className={`w-1.5 h-1.5 rounded-[1px] ${seg.dot}`} aria-hidden="true" />}
                  <span>{seg.label}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* SCATTER PLOT (P/B vs ROE) */}
      <div className="relative">
        <div className="w-full overflow-hidden rounded-[2px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] p-2 transition-colors">
            <svg
              role="img"
              aria-label="Biểu đồ phân tán định giá P/B và hiệu quả sinh lời ROE 4 vùng của 27 ngân hàng"
              viewBox={`0 0 ${svgWidth} ${svgHeight}`}
              className="w-full h-auto select-none"
              style={{ maxHeight: '380px' }}
            >
              {/* Vùng Quadrants Tương Tác (Power BI Visual Cross-Filtering) */}
              {/* Q1: Top-Left (Undervalued Quality - Value Play) */}
              <g
                role="button"
                tabIndex={0}
                aria-pressed={selectedQuadrant === 'Q1'}
                aria-label={`Vùng Q1: Rẻ, sinh lời cao (${quadrantCounts.q1} mã)`}
                className="cursor-pointer svg-focusable"
                onClick={() => onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q1' ? 'ALL' : 'Q1')}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q1' ? 'ALL' : 'Q1')
                  }
                }}
              >
                <rect
                  x={pad.left}
                  y={pad.top}
                  width={medX - pad.left}
                  height={medY - pad.top}
                  fill={isLight ? '#059669' : '#35d49a'}
                  fillOpacity={
                    selectedQuadrant === 'Q1'
                      ? (isLight ? '0.15' : '0.12')
                      : (selectedQuadrant !== 'ALL' ? '0.015' : (isLight ? '0.06' : '0.04'))
                  }
                  stroke={selectedQuadrant === 'Q1' ? (isLight ? '#059669' : '#35d49a') : 'none'}
                  strokeWidth={selectedQuadrant === 'Q1' ? '2' : '0'}
                  strokeDasharray={selectedQuadrant === 'Q1' ? '4 2' : 'none'}
                />
                <text
                  x={pad.left + 12}
                  y={pad.top + 20}
                  fill={isLight ? '#047857' : '#35d49a'}
                  fontSize="10"
                  fontFamily="'Fira Code', monospace"
                  fontWeight="bold"
                  opacity={selectedQuadrant === 'Q1' || selectedQuadrant === 'ALL' ? '1' : '0.35'}
                >
                  Q1: RẺ · SINH LỜI CAO ({quadrantCounts.q1} MÃ){selectedQuadrant === 'Q1' ? ' [✓ ĐANG LỌC]' : ''}
                </text>
              </g>

              {/* Q2: Top-Right (Premium Leaders) */}
              <g
                role="button"
                tabIndex={0}
                aria-pressed={selectedQuadrant === 'Q2'}
                aria-label={`Vùng Q2: Đầu ngành định giá cao (${quadrantCounts.q2} mã)`}
                className="cursor-pointer svg-focusable"
                onClick={() => onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q2' ? 'ALL' : 'Q2')}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q2' ? 'ALL' : 'Q2')
                  }
                }}
              >
                <rect
                  x={medX}
                  y={pad.top}
                  width={pad.left + innerW - medX}
                  height={medY - pad.top}
                  fill={isLight ? '#ea580c' : '#ff8a3d'}
                  fillOpacity={
                    selectedQuadrant === 'Q2'
                      ? (isLight ? '0.14' : '0.12')
                      : (selectedQuadrant !== 'ALL' ? '0.015' : (isLight ? '0.05' : '0.03'))
                  }
                  stroke={selectedQuadrant === 'Q2' ? (isLight ? '#ea580c' : '#ff8a3d') : 'none'}
                  strokeWidth={selectedQuadrant === 'Q2' ? '2' : '0'}
                  strokeDasharray={selectedQuadrant === 'Q2' ? '4 2' : 'none'}
                />
                <text
                  x={pad.left + innerW - 12}
                  y={pad.top + 20}
                  fill={isLight ? '#c2410c' : '#ff8a3d'}
                  fontSize="10"
                  fontFamily="'Fira Code', monospace"
                  fontWeight="bold"
                  textAnchor="end"
                  opacity={selectedQuadrant === 'Q2' || selectedQuadrant === 'ALL' ? '1' : '0.35'}
                >
                  {selectedQuadrant === 'Q2' ? '[✓ ĐANG LỌC] ' : ''}Q2: ĐẦU NGÀNH ĐỊNH GIÁ CAO ({quadrantCounts.q2} MÃ)
                </text>
              </g>

              {/* Q3: Bottom-Left (Turnaround / Deep Value) */}
              <g
                role="button"
                tabIndex={0}
                aria-pressed={selectedQuadrant === 'Q3'}
                aria-label={`Vùng Q3: Định giá thấp, sinh lời thấp (${quadrantCounts.q3} mã)`}
                className="cursor-pointer svg-focusable"
                onClick={() => onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q3' ? 'ALL' : 'Q3')}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q3' ? 'ALL' : 'Q3')
                  }
                }}
              >
                <rect
                  x={pad.left}
                  y={medY}
                  width={medX - pad.left}
                  height={pad.top + innerH - medY}
                  fill={isLight ? '#64748b' : '#94a3b8'}
                  fillOpacity={
                    selectedQuadrant === 'Q3'
                      ? (isLight ? '0.15' : '0.10')
                      : (selectedQuadrant !== 'ALL' ? '0.015' : (isLight ? '0.04' : '0.02'))
                  }
                  stroke={selectedQuadrant === 'Q3' ? (isLight ? '#64748b' : '#94a3b8') : 'none'}
                  strokeWidth={selectedQuadrant === 'Q3' ? '2' : '0'}
                  strokeDasharray={selectedQuadrant === 'Q3' ? '4 2' : 'none'}
                />
                <text
                  x={pad.left + 12}
                  y={pad.top + innerH - 12}
                  fill={isLight ? '#475569' : '#9daeb5'}
                  fontSize="10"
                  fontFamily="'Fira Code', monospace"
                  fontWeight="bold"
                  opacity={selectedQuadrant === 'Q3' || selectedQuadrant === 'ALL' ? '1' : '0.35'}
                >
                  Q3: ĐỊNH GIÁ THẤP · SINH LỜI THẤP ({quadrantCounts.q3} MÃ){selectedQuadrant === 'Q3' ? ' [✓ ĐANG LỌC]' : ''}
                </text>
              </g>

              {/* Q4: Bottom-Right (Overvalued Risk) */}
              <g
                role="button"
                tabIndex={0}
                aria-pressed={selectedQuadrant === 'Q4'}
                aria-label={`Vùng Q4: Rủi ro định giá cao (${quadrantCounts.q4} mã)`}
                className="cursor-pointer svg-focusable"
                onClick={() => onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q4' ? 'ALL' : 'Q4')}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    onSelectQuadrant && onSelectQuadrant(selectedQuadrant === 'Q4' ? 'ALL' : 'Q4')
                  }
                }}
              >
                <rect
                  x={medX}
                  y={medY}
                  width={pad.left + innerW - medX}
                  height={pad.top + innerH - medY}
                  fill={isLight ? '#dc2626' : '#ff6a5c'}
                  fillOpacity={
                    selectedQuadrant === 'Q4'
                      ? (isLight ? '0.15' : '0.12')
                      : (selectedQuadrant !== 'ALL' ? '0.015' : (isLight ? '0.05' : '0.03'))
                  }
                  stroke={selectedQuadrant === 'Q4' ? (isLight ? '#dc2626' : '#ff6a5c') : 'none'}
                  strokeWidth={selectedQuadrant === 'Q4' ? '2' : '0'}
                  strokeDasharray={selectedQuadrant === 'Q4' ? '4 2' : 'none'}
                />
                <text
                  x={pad.left + innerW - 12}
                  y={pad.top + innerH - 12}
                  fill={isLight ? '#dc2626' : '#ff6a5c'}
                  fontSize="10"
                  fontFamily="'Fira Code', monospace"
                  fontWeight="bold"
                  textAnchor="end"
                  opacity={selectedQuadrant === 'Q4' || selectedQuadrant === 'ALL' ? '1' : '0.35'}
                >
                  {selectedQuadrant === 'Q4' ? '[✓ ĐANG LỌC] ' : ''}Q4: RỦI RO ĐỊNH GIÁ CAO ({quadrantCounts.q4} MÃ)
                </text>
              </g>

              {/* Grid Lines Trục X (P/B) */}
              {[0.5, 1.0, 1.5, 2.0, 2.5, 3.0].map((val) => {
                const x = getX(val)
                return (
                  <g key={`x-${val}`}>
                    <line
                      x1={x}
                      y1={pad.top}
                      x2={x}
                      y2={pad.top + innerH}
                      stroke={isLight ? '#e2e8f0' : '#1c2631'}
                      strokeWidth="1"
                      strokeDasharray="2 3"
                    />
                    <text
                      x={x}
                      y={pad.top + innerH + 16}
                      fill={isLight ? '#64748b' : '#9daeb5'}
                      fontSize="9"
                      fontFamily="'Fira Code', monospace"
                      textAnchor="middle"
                    >
                      {val.toFixed(1)}x
                    </text>
                  </g>
                )
              })}

              {/* Grid Lines Trục Y (ROE) */}
              {[5, 10, 15, 20, 25].map((val) => {
                const y = getY(val)
                return (
                  <g key={`y-${val}`}>
                    <line
                      x1={pad.left}
                      y1={y}
                      x2={pad.left + innerW}
                      y2={y}
                      stroke={isLight ? '#e2e8f0' : '#1c2631'}
                      strokeWidth="1"
                      strokeDasharray="2 3"
                    />
                    <text
                      x={pad.left - 8}
                      y={y + 3}
                      fill={isLight ? '#64748b' : '#9daeb5'}
                      fontSize="9"
                      fontFamily="'Fira Code', monospace"
                      textAnchor="end"
                    >
                      {val}%
                    </text>
                  </g>
                )
              })}

              {/* Đường Median Cắt Ngang/Dọc */}
              <line
                x1={medX}
                y1={pad.top}
                x2={medX}
                y2={pad.top + innerH}
                stroke={isLight ? '#ea580c' : '#ff8a3d'}
                strokeWidth="1.25"
                strokeDasharray="4 4"
                opacity="0.7"
              />
              <line
                x1={pad.left}
                y1={medY}
                x2={pad.left + innerW}
                y2={medY}
                stroke={isLight ? '#ea580c' : '#ff8a3d'}
                strokeWidth="1.25"
                strokeDasharray="4 4"
                opacity="0.7"
              />

              {/* Trục chính X và Y */}
              <line
                x1={pad.left}
                y1={pad.top + innerH}
                x2={pad.left + innerW}
                y2={pad.top + innerH}
                stroke={isLight ? '#cbd5e1' : '#334155'}
                strokeWidth="1.5"
              />
              <line
                x1={pad.left}
                y1={pad.top}
                x2={pad.left}
                y2={pad.top + innerH}
                stroke={isLight ? '#cbd5e1' : '#334155'}
                strokeWidth="1.5"
              />

              {/* Nhãn trục */}
              <text
                x={pad.left + innerW / 2}
                y={svgHeight - 10}
                fill={isLight ? '#475569' : '#9daeb5'}
                fontSize="10"
                fontFamily="'Fira Code', monospace"
                fontWeight="bold"
                textAnchor="middle"
              >
                HỆ SỐ ĐỊNH GIÁ P/B (PRICE-TO-BOOK)
              </text>
              <text
                x={15}
                y={pad.top + innerH / 2}
                fill={isLight ? '#475569' : '#9daeb5'}
                fontSize="10"
                fontFamily="'Fira Code', monospace"
                fontWeight="bold"
                textAnchor="middle"
                transform={`rotate(-90 15 ${pad.top + innerH / 2})`}
              >
                TỶ SUẤT SINH LỜI ROE (%)
              </text>

              {/* Render 27 Ngân Hàng Bubbles */}
              {scatterPoints.map((b) => {
                const cx = getX(b.pb)
                const cy = getY(b.roe)
                const isHovered = hoveredBank?.symbol === b.symbol
                const isHighlighted = highlightedSymbol === b.symbol

                // Kiểm tra điều kiện bộ lọc Slicers (Power BI Cross-Filtering 4 Chiều)
                const matchExchange = selectedExchange === 'ALL' || b.exchange === selectedExchange
                const matchSegment = selectedSegment === 'ALL' || b.segment === selectedSegment

                let matchQuadrant = true
                if (selectedQuadrant === 'Q1') matchQuadrant = (b.pb || 0) < medianPb && (b.roe || 0) >= medianRoe
                else if (selectedQuadrant === 'Q2') matchQuadrant = (b.pb || 0) >= medianPb && (b.roe || 0) >= medianRoe
                else if (selectedQuadrant === 'Q3') matchQuadrant = (b.pb || 0) < medianPb && (b.roe || 0) < medianRoe
                else if (selectedQuadrant === 'Q4') matchQuadrant = (b.pb || 0) >= medianPb && (b.roe || 0) < medianRoe

                let matchVal = true
                if (selectedValuationBucket === 'UNDERVALUED') matchVal = (b.pb || 0) < pbThresholds.p25
                else if (selectedValuationBucket === 'FAIR') matchVal = (b.pb || 0) >= pbThresholds.p25 && (b.pb || 0) <= pbThresholds.p75
                else if (selectedValuationBucket === 'EXPENSIVE') matchVal = (b.pb || 0) > pbThresholds.p75

                let matchRoe = true
                if (selectedRoeBucket === 'HIGH') matchRoe = (b.roe || 0) >= 18
                else if (selectedRoeBucket === 'MID') matchRoe = (b.roe || 0) >= 12 && (b.roe || 0) < 18
                else if (selectedRoeBucket === 'LOW') matchRoe = (b.roe || 0) < 12

                const isDimmed = !matchExchange || !matchSegment || !matchQuadrant || !matchVal || !matchRoe

                // Phân loại màu theo segment (1-4-5 Obsidian Tangerine Categorical Palette)
                let fillColor = isLight ? '#0284c7' : '#38bdf8' // mid-small
                if (b.segment === 'BIG4') fillColor = isLight ? '#059669' : '#35d49a'
                else if (b.segment === 'TOP_PRIVATE') fillColor = isLight ? '#ea580c' : '#ff8a3d'

                // Bán kính theo quy mô tài sản (6px đến 18px)
                const radius = 6 + ((b.total_assets || 0) / maxAssets) * 12

                return (
                  <g
                    key={b.symbol}
                    role="button"
                    tabIndex={0}
                    aria-pressed={isHighlighted}
                    aria-label={`Ngân hàng ${b.symbol}, P/B ${b.pb?.toFixed(2) ?? 'chưa có'}, ROE ${b.roe?.toFixed(1) ?? 'chưa có'}%`}
                    className="cursor-pointer transition-all duration-300 svg-focusable"
                    style={{ opacity: isDimmed ? 0.15 : 1 }}
                    onMouseEnter={() => setHoveredBank(b)}
                    onMouseLeave={() => setHoveredBank(null)}
                    onFocus={() => setHoveredBank(b)}
                    onBlur={() => setHoveredBank(null)}
                    onClick={() => {
                      if (onHighlightSymbol) {
                        onHighlightSymbol(highlightedSymbol === b.symbol ? null : b.symbol)
                      }
                    }}
                    onDoubleClick={() => onSelectSymbol(b.symbol)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        if (e.shiftKey) {
                          onSelectSymbol(b.symbol)
                        } else if (onHighlightSymbol) {
                          onHighlightSymbol(highlightedSymbol === b.symbol ? null : b.symbol)
                        } else {
                          onSelectSymbol(b.symbol)
                        }
                      }
                    }}
                  >
                    {/* Hào quang Pulse khi mã được chọn / highlight từ Leaderboard */}
                    {isHighlighted && (
                      <circle
                        cx={cx}
                        cy={cy}
                        r={radius + 8}
                        fill="none"
                        stroke="#ff8a3d"
                        strokeWidth="2.5"
                        strokeDasharray="4 2"
                        className="animate-pulse"
                      />
                    )}

                    {/* Vòng sáng khi hover */}
                    {isHovered && (
                      <circle
                        cx={cx}
                        cy={cy}
                        r={radius + 6}
                        fill={fillColor}
                        fillOpacity="0.25"
                        stroke={fillColor}
                        strokeWidth="1.5"
                      />
                    )}

                    {/* Bubble chính */}
                    <circle
                      cx={cx}
                      cy={cy}
                      r={radius}
                      fill={fillColor}
                      fillOpacity={isHovered || isHighlighted ? '0.95' : '0.68'}
                      stroke={isHighlighted ? '#ff8a3d' : (isHovered ? (isLight ? '#0f172a' : '#f2f5f4') : fillColor)}
                      strokeWidth={isHighlighted ? '2.5' : (isHovered ? '2' : '1')}
                    />

                    {/* Label mã ngân hàng */}
                    <text
                      x={cx}
                      y={cy - radius - 3}
                      fill={isHighlighted || isHovered ? '#ff8a3d' : (isLight ? '#334155' : '#e2e8f0')}
                      fontSize="9"
                      fontFamily="'Fira Code', monospace"
                      fontWeight="bold"
                      textAnchor="middle"
                      className="pointer-events-none"
                    >
                      {b.symbol}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>

          {/* Hover Floating Details Card (Report Tooltip Card) */}
          {hoveredBank && (
            <div className="absolute top-4 right-4 bg-white/95 dark:bg-[var(--bg-elevated)]/95 backdrop-blur-md border border-slate-200 dark:border-[var(--border-subtle)] p-3 rounded-[2px] shadow-xl font-mono text-xs z-20 min-w-[260px] text-slate-900 dark:text-[var(--text-primary)] transition-colors">
              <div className="flex items-center justify-between pb-1.5 border-b border-slate-100 dark:border-[var(--border-hairline)]">
                <div className="flex items-center space-x-1.5">
                  <span className="font-bold text-slate-900 dark:text-[var(--text-primary)] text-sm">{hoveredBank.symbol}</span>
                  <span className="text-[10px] text-[var(--text-muted)]">({hoveredBank.exchange})</span>
                </div>
                <span className="text-[10px] px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-tangerine-soft)] text-orange-700 dark:text-[var(--accent-tangerine)] font-semibold border border-[var(--accent-tangerine)]/30">
                  {hoveredBank.segment}
                </span>
              </div>

              <div className="text-[11px] text-slate-600 dark:text-[var(--text-secondary)] font-sans mt-1 truncate">
                {hoveredBank.bank_name}
              </div>

              <div className="grid grid-cols-2 gap-x-2 gap-y-1.5 mt-2.5 pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] text-[11px]">
                <div>
                  <span className="text-[var(--text-muted)]">P/B:</span>{' '}
                  <strong className="text-[var(--accent-gold)] font-mono-tabular">{hoveredBank.pb != null ? `${hoveredBank.pb.toFixed(2)}x` : '—'}</strong>
                </div>
                <div>
                  <span className="text-[var(--text-muted)]">ROE (TTM):</span>{' '}
                  <strong className="text-emerald-700 dark:text-[var(--bull-mint)] font-mono-tabular">{hoveredBank.roe != null ? `${hoveredBank.roe.toFixed(2)}%` : '—'}</strong>
                </div>
                <div>
                  <span className="text-[var(--text-muted)]">P/E:</span>{' '}
                  <span className="text-slate-800 dark:text-[var(--text-primary)] font-mono-tabular">{hoveredBank.pe != null ? `${hoveredBank.pe.toFixed(2)}x` : '—'}</span>
                </div>
                <div>
                  <span className="text-[var(--text-muted)]">NIM:</span>{' '}
                  <span className="text-slate-800 dark:text-[var(--text-primary)] font-mono-tabular">{hoveredBank.nim != null ? `${hoveredBank.nim.toFixed(2)}%` : '—'}</span>
                </div>
                <div>
                  <span className="text-[var(--text-muted)]">Giá:</span>{' '}
                  <span className="text-slate-900 dark:text-[var(--text-primary)] font-bold font-mono-tabular">{hoveredBank.close.toLocaleString('vi-VN')}</span>
                </div>
                <div>
                  <span className="text-[var(--text-muted)]">Phiên:</span>{' '}
                  <span className={`font-mono-tabular ${hoveredBank.daily_change_pct >= 0 ? 'text-emerald-700 dark:text-[var(--bull-mint)]' : 'text-rose-700 dark:text-[var(--bear-coral)]'}`}>
                    {hoveredBank.daily_change_pct >= 0 ? '+' : ''}
                    {hoveredBank.daily_change_pct.toFixed(2)}%
                  </span>
                </div>
              </div>

              <div className="mt-2.5 pt-2 border-t border-slate-100 dark:border-[var(--border-hairline)] flex items-center justify-between text-[10px]">
                <span className="text-slate-600 dark:text-[var(--text-secondary)]">Tổng TS: {hoveredBank.total_assets ? `${(hoveredBank.total_assets / 1e12).toFixed(1)}K tỷ` : '—'}</span>
                <button
                  type="button"
                  onClick={() => onSelectSymbol(hoveredBank.symbol)}
                  className="px-2 py-0.5 rounded-[3px] bg-[var(--accent-tangerine)] hover:opacity-90 text-white dark:text-[#090d11] font-bold flex items-center gap-1 transition cursor-pointer"
                >
                  <span>Khoan sâu</span>
                </button>
              </div>
            </div>
          )}

          {/* Legend Bottom Bar with Interactive Click-to-Filter */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 px-1 text-xs font-mono text-slate-600 dark:text-[var(--text-secondary)]">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] text-[var(--text-muted)] font-semibold uppercase">Lọc theo nhóm:</span>
              <button
                type="button"
                onClick={() => onSelectSegment && onSelectSegment(selectedSegment === 'BIG4' ? 'ALL' : 'BIG4')}
                className={`flex items-center space-x-1.5 px-2.5 py-1 rounded-[3px] transition cursor-pointer border ${
                  selectedSegment === 'BIG4'
                    ? 'bg-emerald-50 dark:bg-[var(--bull-mint-soft)] text-emerald-700 dark:text-emerald-300 border-emerald-300 dark:border-[var(--bull-mint)]/40 font-bold'
                    : 'border-transparent text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] hover:border-slate-300 dark:hover:border-[var(--border-hairline)]'
                }`}
              >
                <span className="w-2.5 h-2.5 rounded-[1px] bg-emerald-500 inline-block" />
                <span>Nhóm Quốc Doanh</span>
              </button>
              <button
                type="button"
                onClick={() => onSelectSegment && onSelectSegment(selectedSegment === 'TOP_PRIVATE' ? 'ALL' : 'TOP_PRIVATE')}
                className={`flex items-center space-x-1.5 px-2.5 py-1 rounded-[3px] transition cursor-pointer border ${
                  selectedSegment === 'TOP_PRIVATE'
                    ? 'bg-orange-50 dark:bg-[var(--accent-tangerine-soft)] text-orange-700 dark:text-[var(--accent-tangerine)] border-orange-300 dark:border-[var(--accent-tangerine)]/40 font-bold'
                    : 'border-transparent text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] hover:border-slate-300 dark:hover:border-[var(--border-hairline)]'
                }`}
              >
                <span className="w-2.5 h-2.5 rounded-[1px] bg-[var(--accent-tangerine)] inline-block" />
                <span>TMCP Đầu Ngành</span>
              </button>
              <button
                type="button"
                onClick={() => onSelectSegment && onSelectSegment(selectedSegment === 'MID_SMALL' ? 'ALL' : 'MID_SMALL')}
                className={`flex items-center space-x-1.5 px-2.5 py-1 rounded-[3px] transition cursor-pointer border ${
                  selectedSegment === 'MID_SMALL'
                    ? 'bg-sky-50 dark:bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-300 dark:border-sky-500/40 font-bold'
                    : 'border-transparent text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] hover:border-slate-300 dark:hover:border-[var(--border-hairline)]'
                }`}
              >
                <span className="w-2.5 h-2.5 rounded-[1px] bg-sky-400 inline-block" />
                <span>Quy mô Vừa & Nhỏ</span>
              </button>
            </div>

            <div className="flex items-center space-x-1.5 text-[var(--text-muted)] text-[11px]">
              <Info className="w-3.5 h-3.5" />
              <span>Bấm vùng Q1–Q4 để lọc chéo • Bấm điểm để đối chiếu bảng • Nhấp đúp mở trạm phân tích</span>
            </div>
          </div>
        </div>
    </div>
  )
}
export default SectorMacroChart
