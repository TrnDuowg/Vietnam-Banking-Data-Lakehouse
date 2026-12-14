import React from 'react'
import { Activity, Filter, RotateCcw, ZoomIn, ZoomOut } from 'lucide-react'
import type { FlowPipelineStream } from './pipelineTopologyModel'

interface PipelineToolbarProps {
  selectedStream: FlowPipelineStream
  onSelectStream: (stream: FlowPipelineStream) => void
  zoomLevel: number
  onZoomIn: () => void
  onZoomOut: () => void
  onResetLayout: () => void
  totalThroughput: number
  writerBusy?: boolean
  liveLatencyMs?: number
  hasMovedNodes: boolean
}

const STREAM_OPTIONS: { id: FlowPipelineStream; label: string }[] = [
  { id: 'ALL', label: 'Tất cả luồng' },
  { id: 'MARKET', label: 'Thị trường & Index' },
  { id: 'NEWS', label: 'Tin tức & Vĩ mô' },
  { id: 'DOCS', label: 'BCTC, Flow & OCR' },
  { id: 'QUANT_ML', label: 'TA Lab & News ML' },
]

export const PipelineToolbar: React.FC<PipelineToolbarProps> = ({
  selectedStream,
  onSelectStream,
  zoomLevel,
  onZoomIn,
  onZoomOut,
  onResetLayout,
  totalThroughput,
  writerBusy,
  liveLatencyMs,
  hasMovedNodes,
}) => (
  <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border-hairline)]">
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="inline-flex items-center gap-1 text-[11px] font-mono text-[var(--text-muted)] mr-1">
        <Filter className="w-3.5 h-3.5" aria-hidden="true" />
        Luồng:
      </span>
      {STREAM_OPTIONS.map((opt) => (
        <button
          key={opt.id}
          type="button"
          onClick={() => onSelectStream(opt.id)}
          className={`ops-btn px-2.5 py-1 text-[11px] font-mono border cursor-pointer ${
            selectedStream === opt.id
              ? 'bg-emerald-500/15 text-[var(--accent-emerald)] border-emerald-500/35 font-bold'
              : 'bg-[var(--bg-elevated)] text-[var(--text-secondary)] border-[var(--border-hairline)] hover:border-[var(--border-subtle)]'
          }`}
        >
          {opt.label}
        </button>
      ))}
    </div>

    <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
      {writerBusy && (
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30 font-semibold">
          <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
          DuckDB Writer Active
        </span>
      )}

      <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[var(--bg-elevated)] border border-[var(--border-hairline)] text-[var(--text-secondary)] tabular-nums">
        <Activity className="w-3.5 h-3.5 text-[var(--accent-emerald)]" aria-hidden="true" />
        <span>{totalThroughput > 0 ? `${totalThroughput} rec/s` : '—'}</span>
        {liveLatencyMs !== undefined && (
          <span className="text-[var(--text-muted)] ml-1">• {liveLatencyMs.toFixed(1)} ms</span>
        )}
      </span>

      <div className="inline-flex items-center gap-1 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-lg p-0.5">
        <button
          type="button"
          onClick={onZoomOut}
          aria-label="Thu nhỏ sơ đồ"
          className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <ZoomOut className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
        <span className="px-1.5 tabular-nums text-[var(--text-primary)]">{Math.round(zoomLevel * 100)}%</span>
        <button
          type="button"
          onClick={onZoomIn}
          aria-label="Phóng to sơ đồ"
          className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <ZoomIn className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
        {hasMovedNodes && (
          <button
            type="button"
            onClick={onResetLayout}
            aria-label="Đặt lại vị trí node"
            title="Khôi phục vị trí lưới mặc định"
            className="p-1 text-[var(--accent-tangerine)] hover:opacity-80 cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  </div>
)
