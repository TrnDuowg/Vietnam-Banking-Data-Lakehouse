import React from 'react'

export interface SparklinePoint {
  x: number
  y: number
  val: number
  symbol?: string
}

export interface SparklineBar {
  symbol?: string
  x: number
  y: number
  width: number
  height: number
  volumeM?: string
}

interface LineSparklineProps {
  type: 'LINE'
  pathD: string
  areaD: string
  points?: SparklinePoint[]
  medianY?: number
  tooltip?: string
  className?: string
}

interface BarSparklineProps {
  type: 'BAR'
  bars: SparklineBar[]
  tooltip?: string
  className?: string
}

export type KpiMiniSparklineProps = LineSparklineProps | BarSparklineProps

export const KpiMiniSparkline: React.FC<KpiMiniSparklineProps> = (props) => {
  if (props.type === 'LINE') {
    const { pathD, areaD, points = [], medianY, tooltip, className = 'text-[var(--text-muted)] dark:text-slate-400' } = props
    return (
      <svg
        className={`w-20 h-5 overflow-visible transition-all duration-300 ${className}`}
        viewBox="0 0 80 20"
        fill="none"
        aria-hidden="true"
      >
        {tooltip && <title>{tooltip}</title>}
        {typeof medianY === 'number' && !isNaN(medianY) && (
          <line
            x1="2"
            y1={medianY}
            x2="78"
            y2={medianY}
            stroke="currentColor"
            strokeWidth="0.8"
            strokeDasharray="2 2"
            className="opacity-40"
          />
        )}
        <path
          d={areaD}
          fill="currentColor"
          className="text-slate-500/10 dark:text-slate-400/10"
        />
        <path
          d={pathD}
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {points.length > 0 && points.length <= 7 &&
          points.map((pt, idx) => (
            <circle
              key={idx}
              cx={pt.x}
              cy={pt.y}
              r="2"
              fill="currentColor"
              className="text-[var(--accent-tangerine)]"
            >
              {pt.symbol && <title>{`${pt.symbol}: ${pt.val.toFixed(2)}x`}</title>}
            </circle>
          ))}
      </svg>
    )
  }

  const { bars, tooltip, className = 'text-[var(--accent-tangerine)]' } = props
  return (
    <svg
      className={`w-20 h-5 overflow-visible transition-all duration-300 ${className}`}
      viewBox="0 0 80 20"
      fill="none"
      aria-hidden="true"
    >
      {tooltip && <title>{tooltip}</title>}
      {bars.map((bar, idx) => (
        <rect
          key={idx}
          x={bar.x}
          y={bar.y}
          width={bar.width}
          height={bar.height}
          rx="1"
          fill="currentColor"
          className={idx === 0 ? 'opacity-95' : idx < 3 ? 'opacity-75' : 'opacity-40'}
        >
          {bar.symbol && <title>{`${bar.symbol}: ${bar.volumeM ?? ''}M CP`}</title>}
        </rect>
      ))}
    </svg>
  )
}

interface InCellSparklineProps {
  data?: number[] | null
  width?: number
  height?: number
  title?: string
}

export const InCellSparkline: React.FC<InCellSparklineProps> = ({
  data,
  width = 64,
  height = 16,
  title,
}) => {
  const valid = Array.isArray(data) ? data.filter((v) => typeof v === 'number' && Number.isFinite(v)) : []
  if (valid.length < 2) {
    return <span className="text-[10px] text-[var(--text-muted)] font-mono tracking-tight">—</span>
  }

  const min = Math.min(...valid)
  const max = Math.max(...valid)
  const isFlat = max - min === 0
  const range = isFlat ? 1 : max - min
  const padY = 2

  const points = valid.map((val, idx) => {
    const x = (idx / (valid.length - 1)) * width
    const y = isFlat ? height / 2 : padY + (1 - (val - min) / range) * (height - padY * 2)
    return { x, y }
  })

  const pathD = points.reduce(
    (acc, pt, i) => `${acc} ${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`,
    ''
  )

  const isUp = valid[valid.length - 1] >= valid[0]
  const strokeColor = isUp ? 'stroke-[var(--bull-mint)]' : 'stroke-[var(--bear-coral)]'

  return (
    <svg
      className="overflow-visible inline-block align-middle"
      style={{ width: `${width}px`, height: `${height}px` }}
      viewBox={`0 0 ${width} ${height}`}
      fill="none"
      aria-hidden="true"
    >
      {title && <title>{title}</title>}
      <path
        d={pathD}
        fill="none"
        strokeWidth="1.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        className={strokeColor}
      />
    </svg>
  )
}
