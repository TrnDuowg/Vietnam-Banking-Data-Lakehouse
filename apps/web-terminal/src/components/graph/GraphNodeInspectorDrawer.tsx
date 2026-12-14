import React from 'react'
import {
  Building2,
  ExternalLink,
  GitBranch,
  History,
  Network,
  ShieldAlert,
  User,
  Landmark,
  Briefcase,
} from 'lucide-react'
import { HUMANIZER_EDGE_LABELS, HUMANIZER_NODE_LABELS } from './graphAdapter'
import type { KgNodeDetailResponse } from '../../api'

interface GraphNodeInspectorDrawerProps {
  selectedNodeId: string | null
  detail: KgNodeDetailResponse | null
  isLoading: boolean
  isExpanding: boolean
  onExpandOneHop: (nodeId: string) => void
  onSelectNode: (nodeId: string) => void
}

function getAlertBadgeStyle(level: string): string {
  if (level === 'BREACH_REVIEW') {
    return 'bg-rose-500/15 border-rose-500/40 text-rose-700 dark:text-[var(--bear-coral)]'
  }
  if (level === 'WARNING_NEAR_LIMIT') {
    return 'bg-amber-500/15 border-amber-500/40 text-amber-800 dark:text-[var(--warn-amber)]'
  }
  if (level === 'BREACH_EXEMPT_STATE') {
    return 'bg-sky-500/15 border-sky-500/40 text-sky-700 dark:text-sky-300'
  }
  return 'bg-emerald-500/15 border-emerald-500/35 text-emerald-700 dark:text-[var(--bull-mint)]'
}

export const GraphNodeInspectorDrawer: React.FC<GraphNodeInspectorDrawerProps> = ({
  selectedNodeId,
  detail,
  isLoading,
  isExpanding,
  onExpandOneHop,
  onSelectNode,
}) => {
  if (!selectedNodeId) {
    return (
      <div className="workstation-pane rounded-[4px] p-4 h-[600px] flex flex-col justify-center items-center text-center space-y-2.5">
        <div className="w-10 h-10 rounded-[4px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/30 flex items-center justify-center text-[var(--accent-tangerine)]">
          <Network className="w-5 h-5" />
        </div>
        <h3 className="text-sm font-bold text-[var(--text-primary)]">
          Chưa chọn thực thể trên bản đồ
        </h3>
        <p className="text-xs text-[var(--text-secondary)] max-w-xs leading-relaxed">
          Bấm vào một ngân hàng, lãnh đạo, doanh nghiệp hoặc quỹ đầu tư bên trái để xem hồ sơ chức vụ,
          tỷ lệ nắm giữ cổ phần và giao dịch nội bộ.
        </p>
      </div>
    )
  }

  if (isLoading || !detail) {
    return (
      <div className="workstation-pane rounded-[4px] p-4 h-[600px] space-y-3 animate-pulse">
        <div className="h-5 w-2/3 bg-[var(--bg-hover)] rounded" />
        <div className="h-4 w-1/2 bg-[var(--bg-hover)] rounded" />
        <div className="h-24 w-full bg-[var(--bg-hover)] rounded" />
        <div className="h-32 w-full bg-[var(--bg-hover)] rounded" />
      </div>
    )
  }

  const { node, edges, compliance_records, recent_transactions } = detail
  const Icon =
    node.node_label === 'BANK'
      ? Landmark
      : node.node_label === 'PERSON'
      ? User
      : node.node_label === 'FUND'
      ? Briefcase
      : Building2

  return (
    <aside
      aria-label="Hồ sơ thực thể đồ thị"
      className="workstation-pane rounded-[4px] p-4 h-[600px] overflow-y-auto flex flex-col gap-3"
    >
      {/* Header */}
      <div className="flex items-start justify-between gap-2 pb-2.5 border-b border-[var(--border-hairline)]">
        <div className="flex items-start gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-[3px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/35 flex items-center justify-center text-[var(--accent-tangerine)] shrink-0 mt-0.5">
            <Icon className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
              {HUMANIZER_NODE_LABELS[node.node_label] || node.node_label} •{' '}
              <span className="text-[var(--accent-tangerine)] font-bold">{node.primary_symbol}</span>
            </div>
            <h3 className="text-sm font-bold text-[var(--text-primary)] leading-snug break-words">
              {node.display_name}
            </h3>
            {node.current_position && (
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">{node.current_position}</p>
            )}
          </div>
        </div>
      </div>

      {/* Expand 1-hop Action Button */}
      <button
        type="button"
        disabled={isExpanding}
        onClick={() => onExpandOneHop(node.node_id)}
        className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-[3px] bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] text-xs font-mono font-bold hover:opacity-90 disabled:opacity-60 cursor-pointer transition"
      >
        <GitBranch className="w-3.5 h-3.5" />
        <span>
          {isExpanding
            ? 'Đang mở rộng láng giềng 1 bước...'
            : 'Mở rộng toàn bộ quan hệ (1 bước)'}
        </span>
      </button>

      {/* 2-Tier Graph Metrics Strip */}
      <div className="grid grid-cols-2 gap-2 text-xs font-mono">
        <div
          className="p-2 rounded-[3px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]"
          title="PageRank: Độ ảnh hưởng của thực thể trong mạng lưới sở hữu và điều hành (tính bởi Neo4j GDS / NetworkX)"
        >
          <div className="text-[10px] text-[var(--text-muted)] uppercase">Độ ảnh hưởng (PageRank)</div>
          <div className="text-sm font-bold text-[var(--text-primary)] font-mono-tabular mt-0.5">
            {node.pagerank_score.toFixed(4)}
          </div>
        </div>
        <div
          className="p-2 rounded-[3px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]"
          title="Betweenness Centrality: Mức độ đóng vai trò cầu nối thông tin hoặc sở hữu giữa nhiều ngân hàng"
        >
          <div className="text-[10px] text-[var(--text-muted)] uppercase">Độ cầu nối (Betweenness)</div>
          <div className="text-sm font-bold text-[var(--text-primary)] font-mono-tabular mt-0.5">
            {node.betweenness_score.toFixed(2)}
          </div>
        </div>
        <div
          className="p-2 rounded-[3px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]"
          title="Thuật toán phân cụm cộng đồng Leiden và thành phần liên thông mạnh SCC"
        >
          <div className="text-[10px] text-[var(--text-muted)] uppercase">Cụm Leiden / Nhóm SCC</div>
          <div className="text-xs font-bold text-[var(--text-primary)] font-mono-tabular mt-0.5">
            #{node.leiden_community_id} / SCC #{node.scc_component_id}
          </div>
        </div>
        <div className="p-2 rounded-[3px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
          <div className="text-[10px] text-[var(--text-muted)] uppercase flex items-center gap-1">
            <History className="w-3 h-3" /> Giai đoạn hoạt động
          </div>
          <div className="text-xs font-bold text-[var(--text-primary)] font-mono-tabular mt-0.5">
            {node.first_year}–{node.last_year} ({node.banks_connected_count} NH)
          </div>
        </div>
      </div>

      {/* TCTD 2024 Compliance Records if any */}
      {compliance_records.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-mono font-bold text-[var(--text-primary)] flex items-center gap-1.5">
            <ShieldAlert className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
            <span>Kiểm tra ngưỡng Luật TCTD 2024</span>
          </div>
          <div className="space-y-1">
            {compliance_records.map((rec, idx) => (
              <div
                key={`${rec.symbol}-${rec.as_of_date}-${idx}`}
                className="p-2 rounded-[3px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[11px] font-mono space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-[var(--text-primary)]">
                    Ngân hàng {rec.symbol} • Trần {rec.threshold_applied}
                  </span>
                  <span className={`px-1.5 py-0.5 rounded-[2px] border text-[10px] font-bold ${getAlertBadgeStyle(rec.alert_level)}`}>
                    {rec.alert_level}
                  </span>
                </div>
                <div className="flex items-center justify-between text-[var(--text-secondary)]">
                  <span>Trực tiếp: {rec.pct_direct != null ? `${rec.pct_direct.toFixed(2)}%` : '—'}</span>
                  <span>Cả nhóm: {rec.pct_total_group != null ? `${rec.pct_total_group.toFixed(2)}%` : '—'}</span>
                </div>
                {rec.source_url && /^https?:\/\//i.test(rec.source_url) && (
                  <a
                    href={rec.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[10px] text-[var(--accent-tangerine)] hover:underline"
                  >
                    <ExternalLink className="w-3 h-3" /> Nguồn công bố ({rec.source_name || 'Link'})
                  </a>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Connected Relationships */}
      <div className="space-y-1.5">
        <div className="text-[11px] font-mono font-bold text-[var(--text-primary)]">
          Quan hệ kết nối ({edges.length})
        </div>
        <div className="space-y-1 max-h-40 overflow-y-auto pr-1">
          {edges.slice(0, 20).map((e) => {
            const otherId = e.source_id === node.node_id ? e.target_id : e.source_id
            return (
              <button
                key={e.edge_id}
                type="button"
                onClick={() => onSelectNode(otherId)}
                className="w-full text-left p-1.5 rounded-[3px] bg-[var(--bg-surface-subtle)] hover:bg-[var(--bg-hover)] border border-[var(--border-hairline)] text-[11px] font-mono cursor-pointer transition"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[var(--text-primary)] truncate">
                    {e.relationship_label || HUMANIZER_EDGE_LABELS[e.edge_type] || e.edge_type}
                  </span>
                  <span className="text-[10px] font-mono-tabular text-[var(--accent-tangerine)] shrink-0">
                    {e.ownership_pct_latest != null
                      ? `${e.ownership_pct_latest.toFixed(2)}%`
                      : `${e.valid_from_year}–${e.valid_to_year}`}
                  </span>
                </div>
                <div className="text-[10px] text-[var(--text-muted)] truncate">
                  {otherId} • {e.bank_symbol}
                </div>
              </button>
            )
          })}
        </div>
      </div>

      {/* Recent Insider Transactions */}
      {recent_transactions.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-mono font-bold text-[var(--text-primary)]">
            Giao dịch cổ phiếu nội bộ gần đây ({recent_transactions.length})
          </div>
          <div className="space-y-1 max-h-36 overflow-y-auto pr-1">
            {recent_transactions.slice(0, 10).map((tx, idx) => (
              <div
                key={`${tx.symbol}-${tx.transaction_date}-${idx}`}
                className="p-1.5 rounded-[3px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[11px] font-mono"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-[var(--text-primary)]">{tx.trader_name}</span>
                  <span className="text-[10px] text-[var(--text-muted)] font-mono-tabular">
                    {tx.transaction_date || '—'}
                  </span>
                </div>
                <div className="text-[10px] text-[var(--text-secondary)] mt-0.5">
                  {tx.reason || tx.relationship || 'Giao dịch nội bộ'}{' '}
                  {tx.shares_after != null && (
                    <span className="font-mono-tabular text-[var(--bull-mint)]">
                      • Sau GD: {Math.round(tx.shares_after).toLocaleString('en-US')} CP
                    </span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </aside>
  )
}
