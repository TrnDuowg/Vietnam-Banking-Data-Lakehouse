import React from 'react'
import {
  Activity,
  AlertOctagon,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock,
  Database,
  ExternalLink,
  FileText,
  HardDrive,
  Layers,
  Radio,
  ShieldAlert,
  ShieldCheck,
  Table,
  XCircle,
  Zap,
} from 'lucide-react'
import type { DataPipelineNodeDrawerProps } from '../api/types'

export const DataPipelineNodeDrawer: React.FC<DataPipelineNodeDrawerProps> = ({
  isOpen,
  onClose,
  selectedNode,
}) => {
  if (!isOpen || !selectedNode) return null

  const getLayerBadge = (layer: string) => {
    switch (layer) {
      case 'SOURCE':
        return 'bg-sky-500/10 text-sky-400 border-sky-500/20'
      case 'BRONZE':
        return 'bg-amber-500/10 text-amber-400 border-amber-500/20'
      case 'GATEWAY':
        return 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
      case 'SILVER':
        return 'bg-teal-500/10 text-teal-300 border-teal-500/20'
      case 'GOLD':
        return 'bg-purple-500/10 text-purple-300 border-purple-500/20'
      case 'QUARANTINE':
        return 'bg-rose-500/10 text-rose-400 border-rose-500/20'
      default:
        return 'bg-[var(--bg-elevated)] text-[var(--text-secondary)] border-[var(--border-subtle)]'
    }
  }

  const getNodeIcon = (type: string) => {
    switch (type) {
      case 'INGRESS_SOURCE':
        return <Radio className="w-5 h-5 text-sky-400" />
      case 'BRONZE_TABLE':
        return <Database className="w-5 h-5 text-amber-400" />
      case 'DQ_GATE':
        return <ShieldCheck className="w-5 h-5 text-emerald-400" />
      case 'SILVER_TABLE':
        return <Layers className="w-5 h-5 text-teal-400" />
      case 'GOLD_FEATURE':
        return <Table className="w-5 h-5 text-purple-400" />
      case 'QUARANTINE_DLQ':
        return <AlertOctagon className="w-5 h-5 text-rose-400" />
      default:
        return <Activity className="w-5 h-5 text-emerald-400" />
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs font-sans animate-in fade-in duration-150">
      {/* DRAWER CONTAINER */}
      <div className="w-full max-w-lg bg-[var(--bg-surface)] border-l border-[var(--border-subtle)] h-full flex flex-col shadow-2xl animate-in slide-in-from-right duration-200">
        {/* HEADER */}
        <div className="p-5 bg-[var(--bg-elevated)] border-b border-[var(--border-hairline)] flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
              {getNodeIcon(selectedNode.type)}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className={`px-2 py-0.5 rounded-md text-[10px] font-mono font-bold border ${getLayerBadge(selectedNode.layer)}`}>
                  {selectedNode.layer}
                </span>
                <span className="text-[10px] text-[var(--text-muted)] font-mono">NODE_ID: {selectedNode.nodeId}</span>
              </div>
              <h3 className="text-sm font-bold text-[var(--text-primary)] tracking-tight mt-1 font-mono">
                {selectedNode.name}
              </h3>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-surface-subtle)] transition-colors cursor-pointer"
            title="Đóng thanh tra node"
          >
            <XCircle className="w-5 h-5" />
          </button>
        </div>

        {/* CONTENT BODY */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
          {/* DESCRIPTION */}
          <div className="p-3.5 bg-[var(--bg-canvas)] border border-[var(--border-hairline)] rounded-xl">
            <span className="text-[10px] font-mono font-semibold uppercase text-[var(--text-muted)] block mb-1">
              CHỨC NĂNG & MÔ TẢ KỸ THUẬT:
            </span>
            <p className="text-[var(--text-secondary)] leading-relaxed text-xs">
              {selectedNode.description}
            </p>
          </div>

          {/* 4-TIER METRICS GRID */}
          <div className="grid grid-cols-2 gap-3">
            <div className="p-3 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-xl">
              <span className="text-[10px] font-mono uppercase text-[var(--text-muted)] block">SỐ BẢN GHI (VẬT LÝ)</span>
              <span className="text-lg font-bold font-mono text-[var(--text-primary)] tabular-nums mt-1 block">
                {selectedNode.recordCount.toLocaleString()}
              </span>
              <span className="text-[10px] text-[var(--text-muted)] mt-0.5 block">DuckDB / Parquet Count</span>
            </div>

            <div className="p-3 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-xl">
              <span className="text-[10px] font-mono uppercase text-[var(--text-muted)] block">THÔNG LƯỢNG TỨC THỜI</span>
              <span className="text-lg font-bold font-mono text-emerald-400 tabular-nums mt-1 block">
                {selectedNode.throughputRecordsSec ? selectedNode.throughputRecordsSec.toFixed(1) : '—'}
              </span>
              <span className="text-[10px] text-[var(--text-muted)] mt-0.5 block">bản ghi/giây (real-time)</span>
            </div>

            <div className="p-3 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-xl">
              <span className="text-[10px] font-mono uppercase text-[var(--text-muted)] block">BẢNG CSDL ĐÍCH</span>
              <span className="text-xs font-bold font-mono text-sky-400 truncate mt-1 block" title={selectedNode.targetTable || 'In-Memory Stream'}>
                {selectedNode.targetSchema ? `${selectedNode.targetSchema}.${selectedNode.targetTable}` : selectedNode.targetTable || 'Stream Pipe'}
              </span>
              <span className="text-[10px] text-[var(--text-muted)] mt-0.5 block">Format: ZSTD Columnar</span>
            </div>

            <div className="p-3 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-xl">
              <span className="text-[10px] font-mono uppercase text-[var(--text-muted)] block">TRẠNG THÁI KIỂM SOÁT</span>
              <div className="mt-1 flex items-center gap-1.5">
                <span className={`w-2 h-2 rounded-full ${
                  selectedNode.status === 'HEALTHY' ? 'bg-emerald-400' :
                  selectedNode.status === 'WARNING' ? 'bg-amber-400' : 'bg-rose-400'
                }`} />
                <span className="text-xs font-bold font-mono text-[var(--text-primary)]">{selectedNode.status}</span>
              </div>
              <span className="text-[10px] text-emerald-400 mt-0.5 block">Zero-Tautology Gate</span>
            </div>
          </div>

          {/* PASS RATE / QUALITY GAUGE (IF APPLICABLE) */}
          {selectedNode.passRatePct !== undefined && (
            <div className="p-4 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-xl space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-[var(--text-primary)]">Tỷ lệ Thông qua Cổng (Pass Rate):</span>
                <span className="font-mono font-bold text-emerald-400 tabular-nums">
                  {selectedNode.passRatePct.toFixed(2)}%
                </span>
              </div>
              <div className="w-full bg-[var(--bg-subtle)] h-2 rounded-full overflow-hidden flex">
                <div
                  className="bg-emerald-500 h-full transition-all duration-300"
                  style={{ width: `${selectedNode.passRatePct}%` }}
                />
                <div
                  className="bg-rose-500 h-full transition-all duration-300"
                  style={{ width: `${100 - selectedNode.passRatePct}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-[11px] font-mono text-[var(--text-muted)] pt-1">
                <span className="text-emerald-400">Hợp lệ: {selectedNode.recordCount.toLocaleString()}</span>
                {selectedNode.quarantinedCount !== undefined && (
                  <span className="text-rose-400">Cách ly (DLQ): {selectedNode.quarantinedCount.toLocaleString()}</span>
                )}
              </div>
            </div>
          )}

          {/* KEY SCHEMA COLUMNS (CACHE-FIRST / ZERO-REDUNDANT QUERY) */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-[var(--text-secondary)] font-semibold">
                <Table className="w-4 h-4 text-[var(--text-muted)]" />
                <span>Cấu trúc Cột Dữ Liệu Tiêu Biểu:</span>
              </div>
              <span className="text-[10px] font-mono text-[var(--text-muted)]">Cache-First</span>
            </div>

            {selectedNode.keyColumns && selectedNode.keyColumns.length > 0 ? (
              <div className="border border-[var(--border-hairline)] rounded-xl overflow-hidden bg-[var(--bg-elevated)]">
                <table className="w-full text-left border-collapse text-[11px] font-mono">
                  <thead className="bg-[var(--bg-surface-subtle)] text-[var(--text-muted)] border-b border-[var(--border-hairline)] text-[10px]">
                    <tr>
                      <th className="p-2.5">TÊN CỘT</th>
                      <th className="p-2.5">KIỂU DỮ LIỆU</th>
                      <th className="p-2.5 text-center">RÀNG BUỘC</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/5">
                    {selectedNode.keyColumns.map((col) => (
                      <tr key={col.name} className="ops-table-row">
                        <td className="p-2.5 text-[var(--text-primary)] font-semibold">{col.name}</td>
                        <td className="p-2.5 text-sky-400">{col.type}</td>
                        <td className="p-2.5 text-center">
                          {col.isNullable ? (
                            <span className="text-amber-400 text-[10px]">NULLABLE</span>
                          ) : (
                            <span className="text-emerald-400 text-[10px]">NOT NULL</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-4 bg-[var(--bg-elevated)] border border-[var(--border-hairline)] rounded-xl text-center text-[var(--text-muted)] space-y-2">
                <p className="text-[11px]">
                  Bảng dữ liệu lưu trữ trực tiếp trên DuckDB Lakehouse. Tra cứu toàn bộ từ điển bảng và schema tại Living Data Catalog.
                </p>
                <a
                  href="/catalog"
                  className="inline-flex items-center gap-1.5 text-emerald-700 dark:text-emerald-400 hover:text-emerald-600 dark:hover:text-emerald-300 font-medium text-xs transition-colors"
                >
                  <BookOpen className="w-3.5 h-3.5" />
                  <span>Mở Living Data Catalog để tra cứu cột</span>
                </a>
              </div>
            )}
          </div>
        </div>

        {/* FOOTER ACTIONS */}
        <div className="p-4 bg-[var(--bg-elevated)] border-t border-[var(--border-hairline)] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            {selectedNode.deepLinks.catalogViewHref && (
              <a
                href={selectedNode.deepLinks.catalogViewHref}
                className="ops-btn flex items-center gap-1.5 px-3 py-1.5 bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-subtle)] border border-[var(--border-subtle)] text-xs text-[var(--text-primary)] cursor-pointer"
              >
                <BookOpen className="w-3.5 h-3.5 text-emerald-400" />
                <span>Xem tại Catalog</span>
              </a>
            )}

            {selectedNode.deepLinks.quarantineViewHref && (
              <a
                href={selectedNode.deepLinks.quarantineViewHref}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/20 rounded-lg text-xs text-rose-300 transition-colors"
              >
                <AlertOctagon className="w-3.5 h-3.5 text-rose-400" />
                <span>Xem Quarantine DLQ</span>
              </a>
            )}
          </div>

          <button
            onClick={onClose}
            className="px-4 py-1.5 bg-emerald-600 hover:bg-emerald-500 text-white font-medium text-xs rounded-lg transition-colors shadow-xs"
          >
            Đóng
          </button>
        </div>
      </div>
    </div>
  )
}
