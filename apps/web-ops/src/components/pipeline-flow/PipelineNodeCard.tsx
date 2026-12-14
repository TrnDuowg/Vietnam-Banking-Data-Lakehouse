import React from 'react'
import { Activity, AlertOctagon, Database, Layers, Radio, ShieldCheck, Table } from 'lucide-react'
import type { PipelineTopologyNodeMetadata } from '../../api/types'
import type { FlowNodeSpec } from './pipelineTopologyModel'

interface PipelineNodeCardProps {
  spec: FlowNodeSpec
  offset: { x: number; y: number }
  isDimmed: boolean
  isHighlighted: boolean
  isDragging: boolean
  hasLiveTelemetry: boolean
  registerPort: (id: string, el: HTMLElement | null) => void
  onMouseDown: (e: React.MouseEvent, nodeId: string) => void
  onTouchStart: (e: React.TouchEvent, nodeId: string) => void
  onClick: (meta: PipelineTopologyNodeMetadata) => void
  onDoubleClick: (meta: PipelineTopologyNodeMetadata) => void
  onHover: (tableName?: string) => void
}

const LAYER_STYLES: Record<
  PipelineTopologyNodeMetadata['layer'],
  { pill: string; iconBg: string; borderHover: string }
> = {
  SOURCE: {
    pill: 'bg-sky-500/12 text-sky-700 dark:text-sky-400 border-sky-500/25',
    iconBg: 'text-sky-600 dark:text-sky-400',
    borderHover: 'hover:border-sky-500/45',
  },
  BRONZE: {
    pill: 'bg-amber-500/12 text-amber-800 dark:text-amber-400 border-amber-500/25',
    iconBg: 'text-amber-700 dark:text-amber-400',
    borderHover: 'hover:border-amber-500/45',
  },
  GATEWAY: {
    pill: 'bg-emerald-500/12 text-emerald-700 dark:text-emerald-400 border-emerald-500/30',
    iconBg: 'text-emerald-600 dark:text-emerald-400',
    borderHover: 'hover:border-emerald-500/50',
  },
  SILVER: {
    pill: 'bg-teal-500/12 text-teal-700 dark:text-teal-300 border-teal-500/25',
    iconBg: 'text-teal-600 dark:text-teal-400',
    borderHover: 'hover:border-teal-500/45',
  },
  QUARANTINE: {
    pill: 'bg-rose-500/12 text-rose-700 dark:text-rose-400 border-rose-500/30',
    iconBg: 'text-rose-600 dark:text-rose-400',
    borderHover: 'hover:border-rose-500/50',
  },
  GOLD: {
    pill: 'bg-indigo-500/12 text-indigo-700 dark:text-indigo-300 border-indigo-500/25',
    iconBg: 'text-indigo-600 dark:text-indigo-400',
    borderHover: 'hover:border-indigo-500/45',
  },
}

function NodeIcon({ type, cls }: { type: PipelineTopologyNodeMetadata['type']; cls: string }) {
  switch (type) {
    case 'INGRESS_SOURCE':
      return <Radio className={`w-3.5 h-3.5 ${cls}`} aria-hidden="true" />
    case 'BRONZE_TABLE':
      return <Database className={`w-3.5 h-3.5 ${cls}`} aria-hidden="true" />
    case 'DQ_GATE':
      return <ShieldCheck className={`w-3.5 h-3.5 ${cls}`} aria-hidden="true" />
    case 'SILVER_TABLE':
      return <Layers className={`w-3.5 h-3.5 ${cls}`} aria-hidden="true" />
    case 'QUARANTINE_DLQ':
      return <AlertOctagon className={`w-3.5 h-3.5 ${cls}`} aria-hidden="true" />
    case 'GOLD_FEATURE':
      return <Table className={`w-3.5 h-3.5 ${cls}`} aria-hidden="true" />
    default:
      return <Activity className={`w-3.5 h-3.5 ${cls}`} aria-hidden="true" />
  }
}

export const PipelineNodeCard: React.FC<PipelineNodeCardProps> = React.memo(
  ({
    spec,
    offset,
    isDimmed,
    isHighlighted,
    isDragging,
    hasLiveTelemetry,
    registerPort,
    onMouseDown,
    onTouchStart,
    onClick,
    onDoubleClick,
    onHover,
  }) => {
    const meta = spec.metadata
    const theme = LAYER_STYLES[meta.layer]

    return (
      <div
        role="button"
        tabIndex={0}
        aria-label={`${meta.name} (${meta.layer})`}
        onMouseDown={(e) => onMouseDown(e, spec.nodeId)}
        onTouchStart={(e) => onTouchStart(e, spec.nodeId)}
        onMouseEnter={() => onHover(meta.targetTable)}
        onClick={() => onClick(meta)}
        onDoubleClick={() => onDoubleClick(meta)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onDoubleClick(meta)
          }
        }}
        style={{
          transform: `translate(${offset.x}px, ${offset.y}px)`,
        }}
        className={`relative select-none rounded-xl border p-3 cursor-grab active:cursor-grabbing bg-[var(--bg-surface)] text-[var(--text-primary)] ${
          isHighlighted
            ? 'border-emerald-500 ring-2 ring-emerald-500/25 shadow-md'
            : `border-[var(--border-subtle)] ${theme.borderHover}`
        } ${isDimmed ? 'opacity-30' : 'opacity-100'} ${isDragging ? 'z-30 shadow-xl' : 'z-10 shadow-xs'}`}
      >
        {spec.inPortId && (
          <span
            ref={(el) => registerPort(spec.inPortId!, el)}
            aria-hidden="true"
            className="absolute -left-1.5 top-1/2 -translate-y-1/2 w-3 h-3 rounded-full bg-[var(--bg-elevated)] border-2 border-[var(--border-hover)]"
          />
        )}

        {spec.outPortIds.map((pid, idx) => (
          <span
            key={pid}
            ref={(el) => registerPort(pid, el)}
            aria-hidden="true"
            style={{
              top: spec.outPortIds.length === 1 ? '50%' : idx === 0 ? '35%' : '68%',
            }}
            className="absolute -right-1.5 -translate-y-1/2 w-3 h-3 rounded-full bg-[var(--bg-elevated)] border-2 border-emerald-500/70"
          />
        ))}

        <div className="flex items-center justify-between gap-2 mb-1.5">
          <div className="flex items-center gap-1.5 min-w-0">
            <NodeIcon type={meta.type} cls={theme.iconBg} />
            <span className={`px-1.5 py-0.5 text-[9px] font-mono font-bold rounded border ${theme.pill}`}>
              {meta.layer}
            </span>
          </div>
          {meta.passRatePct !== undefined && (
            <span className="text-[10px] font-mono font-semibold tabular-nums text-[var(--accent-emerald)]">
              {meta.passRatePct.toFixed(1)}%
            </span>
          )}
        </div>

        <div className="text-xs font-mono font-bold text-[var(--text-primary)] truncate" title={meta.name}>
          {meta.name}
        </div>

        <div className="mt-1.5 flex items-center justify-between text-[11px] font-mono tabular-nums text-[var(--text-muted)]">
          <span>Bản ghi</span>
          <strong className="text-[var(--text-secondary)]">
            {hasLiveTelemetry ? meta.recordCount.toLocaleString() : '—'}
          </strong>
        </div>

        <div className="mt-2 pt-1.5 border-t border-[var(--border-hairline)] flex items-center justify-between text-[10px] font-mono">
          <span className="text-[var(--text-muted)]">Click: Trace</span>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              onDoubleClick(meta)
            }}
            className="text-[var(--accent-emerald)] hover:underline font-semibold cursor-pointer"
          >
            Soi schema →
          </button>
        </div>
      </div>
    )
  }
)

PipelineNodeCard.displayName = 'PipelineNodeCard'
