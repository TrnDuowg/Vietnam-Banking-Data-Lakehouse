/**
 * Hybrid PA3 (React Flow Card Tree) + PA1 (Palantir Expandable Super-Nodes) Adapter.
 * Biến hàng trăm đỉnh của 1 ngân hàng thành sơ đồ thẻ 3–4 cột cực sạch, không đè chữ.
 */
import type { Edge, Node } from '@xyflow/react'
import type { KgEdgeItem, KgNodeItem } from '../../api'
import { HUMANIZER_NODE_LABELS } from './graphAdapter'

export type BankTreeClusterId =
  | 'HDQT'
  | 'BDH_BKS'
  | 'SUBSIDIARY'
  | 'TRANSACTED'
  | 'RELATED_ENTITIES'

export interface CardTreeEntityNodeData extends Record<string, unknown> {
  kind: 'entity'
  node: KgNodeItem
  humanLabel: string
  pctBadge: string | null
  roleBadge: string
  isSearchMatch: boolean
  isDimmed: boolean
}

export interface CardTreeClusterNodeData extends Record<string, unknown> {
  kind: 'cluster'
  clusterId: BankTreeClusterId
  title: string
  subtitle: string
  memberCount: number
  isExpanded: boolean
  accentTone: 'sky' | 'emerald' | 'amber' | 'slate'
}

export type CardTreeNodeData = CardTreeEntityNodeData | CardTreeClusterNodeData

export interface BuildSingleBankCardTreeOptions {
  expandedClusters: Set<BankTreeClusterId>
  includeZeroShareRelatives: boolean
  forceIncludeIds?: Set<string>
  searchQuery?: string
  selectedNodeId?: string | null
}

export interface SingleBankCardTreeResult {
  nodes: Array<Node<CardTreeNodeData>>
  edges: Edge[]
  clusterCounts: Record<BankTreeClusterId, number>
}

const CLUSTER_META: Array<{
  id: BankTreeClusterId
  title: string
  subtitle: string
  accentTone: CardTreeClusterNodeData['accentTone']
}> = [
  {
    id: 'HDQT',
    title: 'Hội đồng Quản trị',
    subtitle: 'Chủ tịch, Thành viên HĐQT đương nhiệm',
    accentTone: 'sky',
  },
  {
    id: 'BDH_BKS',
    title: 'Ban Điều hành & BKS',
    subtitle: 'Tổng Giám đốc, Phó TGĐ & Kiểm soát',
    accentTone: 'slate',
  },
  {
    id: 'SUBSIDIARY',
    title: 'Công ty con & Liên kết',
    subtitle: 'Pháp nhân trực thuộc & đại diện vốn',
    accentTone: 'emerald',
  },
  {
    id: 'TRANSACTED',
    title: 'Giao dịch cổ phiếu nội bộ',
    subtitle: 'Nhân sự / người liên quan có phát sinh GD',
    accentTone: 'amber',
  },
  {
    id: 'RELATED_ENTITIES',
    title: 'Tổ chức & Người liên quan khác',
    subtitle: 'Phụ lục II nắm cổ phần lẻ / chức vụ ngoài',
    accentTone: 'slate',
  },
]

function matchesQuery(n: KgNodeItem, q: string): boolean {
  if (!q) return false
  return (
    n.display_name.toLowerCase().includes(q) ||
    n.current_position.toLowerCase().includes(q) ||
    n.primary_symbol.toLowerCase().includes(q)
  )
}

export function buildSingleBankCardTree(
  symbol: string,
  rawNodes: KgNodeItem[],
  rawEdges: KgEdgeItem[],
  options: BuildSingleBankCardTreeOptions
): SingleBankCardTreeResult {
  const bankId = `BANK:${symbol}`
  const q = (options.searchQuery || '').trim().toLowerCase()
  const forced = options.forceIncludeIds || new Set<string>()
  const visibleNodes = rawNodes.filter(
    (n) => options.includeZeroShareRelatives || !n.is_hairball_leaf || forced.has(n.node_id)
  )

  const nodeById = new Map(visibleNodes.map((n) => [n.node_id, n]))
  const bankNode = nodeById.get(bankId) || visibleNodes.find((n) => n.node_label === 'BANK')

  // Index edges connected to the bank + direct pct badges
  const ownershipPctByNode = new Map<string, number>()
  const relLabelByNode = new Map<string, string>()
  const subsidiaryIds = new Set<string>()
  const neighborSet = new Map<string, Set<string>>()

  for (const e of rawEdges) {
    neighborSet.set(e.source_id, (neighborSet.get(e.source_id) || new Set()).add(e.target_id))
    neighborSet.set(e.target_id, (neighborSet.get(e.target_id) || new Set()).add(e.source_id))

    if (e.target_id === bankId && e.source_id !== bankId) {
      if (e.ownership_pct_latest != null) {
        const prev = ownershipPctByNode.get(e.source_id) ?? -1
        if (e.ownership_pct_latest > prev) {
          ownershipPctByNode.set(e.source_id, e.ownership_pct_latest)
        }
      }
      if (!relLabelByNode.has(e.source_id) && e.relationship_label) {
        relLabelByNode.set(e.source_id, e.relationship_label)
      }
    }
    if (e.source_id === bankId && e.edge_type === 'SUBSIDIARY_OF') {
      subsidiaryIds.add(e.target_id)
      if (e.ownership_pct_latest != null) {
        ownershipPctByNode.set(e.target_id, e.ownership_pct_latest)
      }
      relLabelByNode.set(e.target_id, e.relationship_label || 'Công ty con')
    }
  }

  // Classify nodes deterministically across Left (Shareholders >=1%) and Right Expandable Super-Nodes
  const majorShareholders: KgNodeItem[] = []
  const clusters: Record<BankTreeClusterId, KgNodeItem[]> = {
    HDQT: [],
    BDH_BKS: [],
    SUBSIDIARY: [],
    TRANSACTED: [],
    RELATED_ENTITIES: [],
  }
  const expandedHopNodes: KgNodeItem[] = []

  for (const n of visibleNodes) {
    if (n.node_id === bankId || n.node_label === 'BANK') continue

    if (forced.has(n.node_id) && !n.is_shareholder_1pct && !n.is_current_leader && !subsidiaryIds.has(n.node_id)) {
      expandedHopNodes.push(n)
      continue
    }

    if (n.is_shareholder_1pct) {
      majorShareholders.push(n)
      continue
    }

    if (subsidiaryIds.has(n.node_id)) {
      clusters.SUBSIDIARY.push(n)
    } else if (n.is_current_leader && n.board_group === 'HDQT') {
      clusters.HDQT.push(n)
    } else if (n.is_current_leader) {
      clusters.BDH_BKS.push(n)
    } else if (n.tx_count > 0) {
      clusters.TRANSACTED.push(n)
    } else {
      clusters.RELATED_ENTITIES.push(n)
    }
  }

  majorShareholders.sort(
    (a, b) =>
      (ownershipPctByNode.get(b.node_id) ?? 0) - (ownershipPctByNode.get(a.node_id) ?? 0) ||
      b.pagerank_score - a.pagerank_score
  )
  for (const k of Object.keys(clusters) as BankTreeClusterId[]) {
    clusters[k].sort((a, b) => b.pagerank_score - a.pagerank_score)
  }

  const clusterCounts: Record<BankTreeClusterId, number> = {
    HDQT: clusters.HDQT.length,
    BDH_BKS: clusters.BDH_BKS.length,
    SUBSIDIARY: clusters.SUBSIDIARY.length,
    TRANSACTED: clusters.TRANSACTED.length,
    RELATED_ENTITIES: clusters.RELATED_ENTITIES.length,
  }

  // Search/selection dimming awareness
  const activeSel = options.selectedNodeId || null
  const selNeighbors = activeSel ? neighborSet.get(activeSel) || new Set<string>() : null
  const hasSearch = q.length > 0

  const makeEntityNode = (
    n: KgNodeItem,
    x: number,
    y: number,
    sourcePos: 'right' | 'left' = 'right',
    targetPos: 'left' | 'right' = 'left'
  ): Node<CardTreeNodeData> => {
    const pct = ownershipPctByNode.get(n.node_id)
    const isMatched = matchesQuery(n, q)
    let isDimmed = false
    if (hasSearch) {
      isDimmed = !isMatched && n.node_id !== bankId
    } else if (activeSel && activeSel !== n.node_id && selNeighbors && !selNeighbors.has(n.node_id)) {
      isDimmed = true
    }

    return {
      id: n.node_id,
      type: 'entityCard',
      position: { x, y },
      sourcePosition: sourcePos as Node['sourcePosition'],
      targetPosition: targetPos as Node['targetPosition'],
      data: {
        kind: 'entity',
        node: n,
        humanLabel: HUMANIZER_NODE_LABELS[n.node_label] || n.node_label,
        pctBadge: pct != null ? `${pct.toFixed(2)}%` : null,
        roleBadge: n.current_position || relLabelByNode.get(n.node_id) || HUMANIZER_NODE_LABELS[n.node_label] || '',
        isSearchMatch: isMatched,
        isDimmed,
      },
    }
  }

  const outNodes: Array<Node<CardTreeNodeData>> = []
  const outEdges: Edge[] = []

  const LEFT_X = 20
  const CENTER_X = 410
  const CLUSTER_X = 760
  const MEMBER_X = 1110
  const EXPAND_X = 1480
  const ROW_PITCH = 104

  // 1. Left Column: >= 1% Major Shareholders -> Bank
  const shareholdersCapped = majorShareholders.slice(0, 24)
  shareholdersCapped.forEach((sh, idx) => {
    const y = 30 + idx * ROW_PITCH
    outNodes.push(makeEntityNode(sh, LEFT_X, y, 'right', 'left'))
    if (bankNode) {
      const pct = ownershipPctByNode.get(sh.node_id)
      outEdges.push({
        id: `EDGE:${sh.node_id}->${bankNode.node_id}`,
        source: sh.node_id,
        target: bankNode.node_id,
        label: pct != null ? `${pct.toFixed(2)}%` : 'Cổ đông >=1%',
        animated: pct != null && pct >= 5.0,
        style: {
          strokeWidth: pct != null && pct >= 5.0 ? 2.4 : 1.7,
          stroke: 'var(--accent-tangerine)',
        },
        labelStyle: { fontSize: 11, fontWeight: 700, fill: 'var(--text-primary)' },
        labelBgStyle: { fill: 'var(--bg-surface)', fillOpacity: 0.92 },
      })
    }
  })

  // 2. Center Column: Bank Anchor Node
  const leftHeight = Math.max(1, shareholdersCapped.length) * ROW_PITCH
  const centerY = Math.max(110, Math.round(leftHeight / 2) - 48)
  if (bankNode) {
    outNodes.push(makeEntityNode(bankNode, CENTER_X, centerY, 'right', 'left'))
  }

  // 3. Column 3: Super-Node Clusters + Column 4: Expanded Members (only for active expanded clusters or matching search!)
  let clusterRowIdx = 0
  let memberY = 30

  for (const meta of CLUSTER_META) {
    const members = clusters[meta.id]
    if (members.length === 0) continue

    const hasMatchInCluster = hasSearch && members.some((m) => matchesQuery(m, q))
    const isExpanded = options.expandedClusters.has(meta.id) || hasMatchInCluster
    const clusterId = `CLUSTER:${meta.id}`
    const clusterY = 40 + clusterRowIdx * 118
    clusterRowIdx += 1

    outNodes.push({
      id: clusterId,
      type: 'clusterCard',
      position: { x: CLUSTER_X, y: clusterY },
      sourcePosition: 'right' as Node['sourcePosition'],
      targetPosition: 'left' as Node['targetPosition'],
      data: {
        kind: 'cluster',
        clusterId: meta.id,
        title: meta.title,
        subtitle: meta.subtitle,
        memberCount: members.length,
        isExpanded,
        accentTone: meta.accentTone,
      },
    })

    if (bankNode) {
      outEdges.push({
        id: `EDGE:${bankNode.node_id}->${clusterId}`,
        source: bankNode.node_id,
        target: clusterId,
        style: {
          strokeWidth: isExpanded ? 2.2 : 1.4,
          stroke: isExpanded ? 'var(--accent-tangerine)' : 'var(--border-subtle)',
          strokeDasharray: isExpanded ? undefined : '4 4',
        },
      })
    }

    if (isExpanded) {
      const capped = members.slice(0, 36)
      for (const member of capped) {
        outNodes.push(makeEntityNode(member, MEMBER_X, memberY, 'right', 'left'))
        const pct = ownershipPctByNode.get(member.node_id)
        outEdges.push({
          id: `EDGE:${clusterId}->${member.node_id}`,
          source: clusterId,
          target: member.node_id,
          label: pct != null ? `${pct.toFixed(2)}%` : undefined,
          style: {
            strokeWidth: member.tx_count > 0 ? 2 : 1.4,
            stroke: member.tx_count > 0 ? 'var(--bull-mint)' : 'var(--border-subtle)',
          },
          labelStyle: { fontSize: 10, fontWeight: 600, fill: 'var(--text-primary)' },
          labelBgStyle: { fill: 'var(--bg-surface)', fillOpacity: 0.9 },
        })
        memberY += ROW_PITCH
      }
      memberY += 24
    }
  }

  // 4. Column 5: 1-hop expanded Appendix II relatives/companies (from clicking "Mở rộng 1 bước")
  const visibleNodeIdSet = new Set(outNodes.map((n) => n.id))
  expandedHopNodes.slice(0, 30).forEach((hopNode, idx) => {
    const y = 30 + idx * ROW_PITCH
    outNodes.push(makeEntityNode(hopNode, EXPAND_X, y, 'right', 'left'))
    visibleNodeIdSet.add(hopNode.node_id)

    for (const e of rawEdges) {
      if (e.target_id === hopNode.node_id && visibleNodeIdSet.has(e.source_id)) {
        outEdges.push({
          id: `EDGE:${e.edge_id}`,
          source: e.source_id,
          target: hopNode.node_id,
          label: e.relationship_label || undefined,
          style: { strokeWidth: 1.5, strokeDasharray: '3 3', stroke: 'var(--accent-blue)' },
          labelStyle: { fontSize: 10, fill: 'var(--text-secondary)' },
          labelBgStyle: { fill: 'var(--bg-surface)', fillOpacity: 0.9 },
        })
      } else if (e.source_id === hopNode.node_id && visibleNodeIdSet.has(e.target_id)) {
        outEdges.push({
          id: `EDGE:${e.edge_id}`,
          source: e.target_id,
          target: hopNode.node_id,
          label: e.relationship_label || undefined,
          style: { strokeWidth: 1.5, strokeDasharray: '3 3', stroke: 'var(--accent-blue)' },
          labelStyle: { fontSize: 10, fill: 'var(--text-secondary)' },
          labelBgStyle: { fill: 'var(--bg-surface)', fillOpacity: 0.9 },
        })
      }
    }
  })

  return { nodes: outNodes, edges: outEdges, clusterCounts }
}
