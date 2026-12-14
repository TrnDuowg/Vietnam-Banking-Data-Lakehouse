import React from 'react'

export interface ComputedWirePath {
  id: string
  d: string
  variant: 'pass' | 'gold' | 'quarantine' | 'quant'
  duration: string
  isHighlighted: boolean
  isDimmed: boolean
}

interface PipelineSvgOverlayProps {
  wires: ComputedWirePath[]
}

const STROKE_MAP: Record<ComputedWirePath['variant'], string> = {
  pass: 'url(#opsStreamPass)',
  gold: 'url(#opsStreamGold)',
  quarantine: 'url(#opsStreamDlq)',
  quant: 'url(#opsStreamQuant)',
}

const CLASS_MAP: Record<ComputedWirePath['variant'], string> = {
  pass: 'animate-flow-conduit',
  gold: 'animate-flow-conduit-fast',
  quarantine: 'animate-flow-conduit-amber',
  quant: 'animate-flow-conduit-fast',
}

export const PipelineSvgOverlay: React.FC<PipelineSvgOverlayProps> = React.memo(({ wires }) => (
  <svg
    className="absolute inset-0 w-full h-full pointer-events-none z-0 overflow-visible"
    aria-hidden="true"
  >
    <defs>
      <linearGradient id="opsStreamPass" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stopColor="#0ea5e9" stopOpacity="0.85" />
        <stop offset="100%" stopColor="#10b981" stopOpacity="0.95" />
      </linearGradient>
      <linearGradient id="opsStreamGold" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stopColor="#10b981" stopOpacity="0.9" />
        <stop offset="100%" stopColor="#6366f1" stopOpacity="0.95" />
      </linearGradient>
      <linearGradient id="opsStreamQuant" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stopColor="#14b8a6" stopOpacity="0.9" />
        <stop offset="100%" stopColor="#a855f7" stopOpacity="0.95" />
      </linearGradient>
      <linearGradient id="opsStreamDlq" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stopColor="#f59e0b" stopOpacity="0.85" />
        <stop offset="100%" stopColor="#f43f5e" stopOpacity="0.95" />
      </linearGradient>
    </defs>

    {wires.map((w) => (
      <g key={w.id} style={{ opacity: w.isDimmed ? 0.16 : 1 }}>
        <path
          d={w.d}
          fill="none"
          stroke={STROKE_MAP[w.variant]}
          strokeWidth={w.isHighlighted ? 3 : 2}
          strokeOpacity={0.28}
        />
        <path
          d={w.d}
          fill="none"
          stroke={STROKE_MAP[w.variant]}
          strokeWidth={w.isHighlighted ? 2.6 : 1.75}
          className={CLASS_MAP[w.variant]}
          style={{ animationDuration: w.duration }}
        />
      </g>
    ))}
  </svg>
))

PipelineSvgOverlay.displayName = 'PipelineSvgOverlay'
