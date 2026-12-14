import React, { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import {
  Briefcase,
  Building2,
  ChevronDown,
  ChevronRight,
  Expand,
  GitBranch,
  Landmark,
  Layers,
  Minimize2,
  RefreshCw,
  Shield,
  User,
} from 'lucide-react'
import type { KgEdgeItem, KgNodeItem } from '../../api'
import {
  buildSingleBankCardTree,
  type BankTreeClusterId,
  type CardTreeClusterNodeData,
  type CardTreeEntityNodeData,
  type CardTreeNodeData,
} from './cardTreeAdapter'
import { getKestroGraphColors, type KestroThemeMode } from './graphAdapter'

function EntityCardNode({ data, selected }: NodeProps<Node<CardTreeEntityNodeData>>) {
  const { node, humanLabel, pctBadge, roleBadge, isSearchMatch, isDimmed } = data
  const isBank = node.node_label === 'BANK'

  const stripeColor =
    node.node_label === 'BANK'
      ? 'bg-orange-500'
      : node.node_label === 'FUND'
      ? 'bg-amber-500'
      : node.node_label === 'REGULATOR'
      ? 'bg-slate-500'
      : node.node_label === 'ENTERPRISE'
      ? 'bg-emerald-500'
      : 'bg-sky-500'

  const Icon =
    node.node_label === 'BANK'
      ? Landmark
      : node.node_label === 'FUND'
      ? Briefcase
      : node.node_label === 'REGULATOR'
      ? Shield
      : node.node_label === 'ENTERPRISE'
      ? Building2
      : User

  return (
    <div
      className={`relative rounded-[6px] border transition-all duration-150 select-none ${
        isBank ? 'w-[260px]' : 'w-[285px]'
      } ${
        selected || isSearchMatch
          ? 'border-[var(--accent-tangerine)] ring-2 ring-[var(--accent-tangerine)]/35 shadow-lg'
          : 'border-[var(--border-subtle)] hover:border-[var(--accent-tangerine)]/70 shadow-sm hover:shadow-md'
      } ${isDimmed ? 'opacity-25' : 'opacity-100'} bg-[var(--bg-surface)] text-[var(--text-primary)] overflow-hidden`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!w-2 !h-2 !bg-[var(--accent-tangerine)] !border-none"
      />

      <div className={`absolute left-0 top-0 bottom-0 w-1 ${stripeColor}`} />

      <div className="pl-3.5 pr-3 py-2.5 space-y-1">
        <div className="flex items-center justify-between gap-1.5">
          <span className="inline-flex items-center gap-1 text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
            <Icon className="w-3 h-3 text-[var(--accent-tangerine)]" />
            <span>{isBank ? `NGÂN HÀNG ${node.primary_symbol}` : humanLabel}</span>
          </span>

          {pctBadge && (
            <span className="px-1.5 py-0.5 rounded-[3px] bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] text-[10px] font-mono font-bold font-mono-tabular">
              {pctBadge}
            </span>
          )}
        </div>

        <div
          className={`font-semibold leading-snug line-clamp-2 ${
            isBank ? 'text-sm font-bold' : 'text-xs'
          }`}
          title={node.display_name}
        >
          {node.display_name}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
          {roleBadge && !isBank && (
            <span
              className="text-[10px] text-[var(--text-secondary)] truncate max-w-[180px]"
              title={roleBadge}
            >
              {roleBadge}
            </span>
          )}
          {node.banks_connected_count > 1 && node.node_label !== 'BANK' && (
            <span className="px-1.5 py-0.5 rounded-[2px] bg-amber-500/15 text-amber-700 dark:text-amber-300 text-[9px] font-mono font-semibold">
              Cầu nối {node.banks_connected_count} NH
            </span>
          )}
          {node.tx_count > 0 && (
            <span className="px-1.5 py-0.5 rounded-[2px] bg-emerald-500/15 text-emerald-700 dark:text-[var(--bull-mint)] text-[9px] font-mono font-semibold">
              {node.tx_count} GD
            </span>
          )}
        </div>
      </div>

      <Handle
        type="source"
        position={Position.Right}
        className="!w-2 !h-2 !bg-[var(--accent-tangerine)] !border-none"
      />
    </div>
  )
}

function ClusterCardNode({ data }: NodeProps<Node<CardTreeClusterNodeData>>) {
  const { title, subtitle, memberCount, isExpanded, accentTone } = data
  const toneBorder =
    accentTone === 'emerald'
      ? 'border-emerald-500/50'
      : accentTone === 'amber'
      ? 'border-amber-500/50'
      : accentTone === 'sky'
      ? 'border-sky-500/50'
      : 'border-[var(--border-subtle)]'

  return (
    <div
      className={`w-[265px] rounded-[6px] border px-3.5 py-2.5 cursor-pointer transition-all duration-150 select-none ${
        isExpanded
          ? 'bg-[var(--accent-tangerine-soft)] border-[var(--accent-tangerine)] shadow-md'
          : `bg-[var(--bg-surface-subtle)] ${toneBorder} hover:border-[var(--accent-tangerine)] shadow-sm`
      }`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!w-2 !h-2 !bg-[var(--border-subtle)] !border-none"
      />
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {isExpanded ? (
            <ChevronDown className="w-4 h-4 text-[var(--accent-tangerine)] shrink-0" />
          ) : (
            <ChevronRight className="w-4 h-4 text-[var(--text-secondary)] shrink-0" />
          )}
          <div className="min-w-0">
            <div className="text-xs font-bold text-[var(--text-primary)] truncate">{title}</div>
            <div className="text-[10px] text-[var(--text-secondary)] truncate">{subtitle}</div>
          </div>
        </div>
        <span className="px-2 py-0.5 rounded-full bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] text-[11px] font-mono font-bold font-mono-tabular shrink-0">
          +{memberCount}
        </span>
      </div>
      <Handle
        type="source"
        position={Position.Right}
        className="!w-2 !h-2 !bg-[var(--accent-tangerine)] !border-none"
      />
    </div>
  )
}

const NODE_TYPES = {
  entityCard: EntityCardNode,
  clusterCard: ClusterCardNode,
}

interface ReactFlowBankCanvasProps {
  symbol: string
  nodes: KgNodeItem[]
  edges: KgEdgeItem[]
  theme: KestroThemeMode
  includeZeroShareRelatives: boolean
  forceIncludeIds?: Set<string>
  searchQuery?: string
  selectedNodeId: string | null
  onSelectNode: (nodeId: string) => void
  onClearSelection?: () => void
  isLoading?: boolean
}

const CLUSTER_PILL_LABELS: Array<{ id: BankTreeClusterId; label: string }> = [
  { id: 'HDQT', label: 'HĐQT' },
  { id: 'BDH_BKS', label: 'BĐH & BKS' },
  { id: 'SUBSIDIARY', label: 'Công ty con' },
  { id: 'TRANSACTED', label: 'GD nội bộ' },
  { id: 'RELATED_ENTITIES', label: 'Liên quan khác' },
]

const ReactFlowBankCanvasInner: React.FC<ReactFlowBankCanvasProps> = ({
  symbol,
  nodes,
  edges,
  theme,
  includeZeroShareRelatives,
  forceIncludeIds,
  searchQuery = '',
  selectedNodeId,
  onSelectNode,
  onClearSelection,
  isLoading = false,
}) => {
  const { fitView } = useReactFlow()
  const [expandedClusters, setExpandedClusters] = useState<Set<BankTreeClusterId>>(
    () => new Set(['SUBSIDIARY'])
  )
  const [isExpandedHeight, setIsExpandedHeight] = useState(false)

  // Reset clusters neatly when switching bank symbol
  useEffect(() => {
    setExpandedClusters(new Set(['SUBSIDIARY']))
  }, [symbol])

  const palette = useMemo(() => getKestroGraphColors(theme), [theme])

  const tree = useMemo(
    () =>
      buildSingleBankCardTree(symbol, nodes, edges, {
        expandedClusters,
        includeZeroShareRelatives,
        forceIncludeIds,
        searchQuery,
        selectedNodeId,
      }),
    [symbol, nodes, edges, expandedClusters, includeZeroShareRelatives, forceIncludeIds, searchQuery, selectedNodeId]
  )

  const toggleCluster = useCallback((cid: BankTreeClusterId) => {
    setExpandedClusters((prev) => {
      const next = new Set(prev)
      if (next.has(cid)) {
        next.delete(cid)
      } else {
        next.add(cid)
      }
      return next
    })
  }, [])

  useEffect(() => {
    const t = setTimeout(() => {
      fitView({ padding: 0.16, duration: 320 })
    }, 60)
    return () => clearTimeout(t)
  }, [symbol, expandedClusters, forceIncludeIds, fitView])

  const handleNodeClick = useCallback(
    (_evt: React.MouseEvent, node: Node<CardTreeNodeData>) => {
      if (node.data.kind === 'cluster') {
        toggleCluster(node.data.clusterId)
      } else {
        onSelectNode(node.id)
      }
    },
    [toggleCluster, onSelectNode]
  )

  return (
    <div
      style={{ backgroundColor: palette.canvasBg }}
      className={`relative w-full ${
        isExpandedHeight ? 'h-[76vh] min-h-[600px]' : 'h-[600px]'
      } rounded-[4px] border border-[var(--border-hairline)] overflow-hidden transition-[height] duration-200`}
    >
      {/* Top Cluster Quick-Expand Ribbon (PA1 Super-Nodes Controls) */}
      <div className="absolute top-3 left-3 right-14 flex flex-wrap items-center gap-1.5 z-10 pointer-events-auto">
        <span className="inline-flex items-center gap-1 px-2 py-1 rounded-[3px] bg-[var(--bg-surface)]/92 backdrop-blur-sm border border-[var(--border-hairline)] text-[10px] font-mono text-[var(--text-muted)] uppercase">
          <Layers className="w-3 h-3 text-[var(--accent-tangerine)]" />
          Nhánh gập/mở:
        </span>
        {CLUSTER_PILL_LABELS.map((item) => {
          const count = tree.clusterCounts[item.id] || 0
          if (count === 0) return null
          const active = expandedClusters.has(item.id)
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={active}
              onClick={() => toggleCluster(item.id)}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-[3px] text-[11px] font-mono font-semibold border cursor-pointer transition ${
                active
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent shadow-sm'
                  : 'bg-[var(--bg-surface)]/92 backdrop-blur-sm text-[var(--text-secondary)] border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)]'
              }`}
            >
              <span>{item.label}</span>
              <span className="opacity-85 font-mono-tabular">({count})</span>
            </button>
          )
        })}

        {expandedClusters.size > 0 && (
          <button
            type="button"
            onClick={() => setExpandedClusters(new Set())}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-[3px] text-[10px] font-mono text-[var(--text-muted)] bg-[var(--bg-surface)]/90 border border-[var(--border-hairline)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <GitBranch className="w-3 h-3" />
            Thu gọn tất cả
          </button>
        )}
      </div>

      {/* Height Toggle Button */}
      <div className="absolute top-3 right-3 z-10">
        <button
          type="button"
          aria-label={isExpandedHeight ? 'Thu gọn khung sơ đồ' : 'Mở rộng khung sơ đồ'}
          onClick={() => setIsExpandedHeight((p) => !p)}
          title={isExpandedHeight ? 'Thu gọn chiều cao' : 'Mở rộng chiều cao'}
          className="p-1.5 rounded-[3px] bg-[var(--bg-surface)]/92 backdrop-blur-sm border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer transition"
        >
          {isExpandedHeight ? <Minimize2 className="w-3.5 h-3.5" /> : <Expand className="w-3.5 h-3.5" />}
        </button>
      </div>

      <ReactFlow
        nodes={tree.nodes}
        edges={tree.edges as Edge[]}
        nodeTypes={NODE_TYPES}
        className={theme === 'dark' ? 'dark' : ''}
        onNodeClick={handleNodeClick}
        onPaneClick={() => onClearSelection?.()}
        fitView
        minZoom={0.25}
        maxZoom={1.8}
      >
        <Background
          variant={BackgroundVariant.Dots}
          gap={20}
          size={1.2}
          color={palette.dotGridColor}
        />
        <Controls showInteractive={false} />
      </ReactFlow>

      {/* Bottom Explanation Strip */}
      <div className="hidden md:block absolute bottom-3 right-3 px-2.5 py-1 rounded-[3px] bg-[var(--bg-surface)]/90 border border-[var(--border-hairline)] text-[10px] font-mono text-[var(--text-muted)] pointer-events-none z-10">
        Trái: Cổ đông &ge;1% • Giữa: Ngân hàng {symbol} • Phải: Nhóm cụm bấm để mở/đóng
      </div>

      {isLoading && (
        <div className="absolute inset-0 flex items-center justify-center bg-black/20 backdrop-blur-[2px] z-20">
          <div className="inline-flex items-center gap-2 px-3.5 py-2 rounded-[4px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] shadow-md text-xs font-mono text-[var(--text-primary)]">
            <RefreshCw className="w-3.5 h-3.5 animate-spin text-[var(--accent-tangerine)]" />
            <span>Đang dựng sơ đồ thẻ quan hệ...</span>
          </div>
        </div>
      )}
    </div>
  )
}

export const ReactFlowBankCanvas: React.FC<ReactFlowBankCanvasProps> = (props) => (
  <ReactFlowProvider>
    <ReactFlowBankCanvasInner {...props} />
  </ReactFlowProvider>
)
