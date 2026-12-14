/**
 * Cytoscape.js Data Adapter & Kestro 5-Category Palette Mapper (SPEC_25).
 * Tối ưu LOD (Level of Detail) chống rối chữ, màu Kestro High-Contrast, và chuyển cảnh mượt.
 */
import type { ElementDefinition, StylesheetJsonBlock } from 'cytoscape'
import type { KgEdgeItem, KgNodeItem } from '../../api'

export type KestroThemeMode = 'dark' | 'light'

export interface KestroGraphPalette {
  canvasBg: string
  dotGridColor: string
  nodeLabel: string
  nodeTextOutline: string
  edgeLabelBg: string
  edgeColor: string
  edgeOwns: string
  edgeTx: string
  edgeFamily: string
  borderDefault: string
  borderAlert: string
  selectedBorder: string
  bankNode: string
  personNode: string
  enterpriseNode: string
  fundNode: string
  regulatorNode: string
}

export const HUMANIZER_NODE_LABELS: Record<string, string> = {
  BANK: 'Ngân hàng',
  PERSON: 'Cá nhân / Lãnh đạo',
  ENTERPRISE: 'Doanh nghiệp liên quan',
  FUND: 'Quỹ đầu tư',
  REGULATOR: 'Cơ quan Nhà nước',
}

export const HUMANIZER_EDGE_LABELS: Record<string, string> = {
  OWNS_1PCT: 'Cổ đông công bố từ 1% trở lên',
  HOLDS_SHARES: 'Nắm giữ cổ phần',
  INSIDER_OF: 'Lãnh đạo / Người nội bộ',
  RELATED_FAMILY: 'Người thân theo Phụ lục II',
  RELATED_ORG: 'Tổ chức có người liên quan điều hành',
  SUBSIDIARY_OF: 'Công ty con / Công ty liên kết',
  TRANSACTED_IN: 'Giao dịch cổ phiếu nội bộ',
}

export function getKestroGraphColors(theme: KestroThemeMode): KestroGraphPalette {
  if (theme === 'dark') {
    return {
      canvasBg: '#0c0f14',
      dotGridColor: 'rgba(148, 163, 184, 0.14)',
      nodeLabel: '#e2e8f0',
      nodeTextOutline: '#0c0f14',
      edgeLabelBg: '#161e26',
      edgeColor: 'rgba(148, 163, 184, 0.44)',
      edgeOwns: '#ff8a3d',
      edgeTx: '#35d49a',
      edgeFamily: 'rgba(148, 163, 184, 0.28)',
      borderDefault: 'rgba(233, 243, 240, 0.32)',
      borderAlert: '#ff6a5c',
      selectedBorder: '#fbbf24',
      bankNode: '#f97316',
      personNode: '#38bdf8',
      enterpriseNode: '#10b981',
      fundNode: '#eab308',
      regulatorNode: '#94a3b8',
    }
  }
  return {
    canvasBg: '#f7f6f2',
    dotGridColor: 'rgba(71, 85, 105, 0.16)',
    nodeLabel: '#1e293b',
    nodeTextOutline: '#f7f6f2',
    edgeLabelBg: '#ffffff',
    edgeColor: 'rgba(71, 85, 105, 0.40)',
    edgeOwns: '#c2410c',
    edgeTx: '#047857',
    edgeFamily: 'rgba(100, 116, 139, 0.24)',
    borderDefault: 'rgba(15, 23, 42, 0.25)',
    borderAlert: '#dc2626',
    selectedBorder: '#d97706',
    bankNode: '#c2410c',
    personNode: '#0284c7',
    enterpriseNode: '#059669',
    fundNode: '#b45309',
    regulatorNode: '#475569',
  }
}

export interface BuildCytoscapeOptions {
  includeZeroShareRelatives: boolean
  searchQuery?: string
  forceIncludeIds?: Set<string>
}

function truncateText(raw: string, maxLen = 26): string {
  const s = (raw || '').trim()
  if (s.length <= maxLen) return s
  return `${s.slice(0, maxLen - 1).trimEnd()}…`
}

export function buildCytoscapeElements(
  nodes: KgNodeItem[],
  edges: KgEdgeItem[],
  options: BuildCytoscapeOptions
): ElementDefinition[] {
  const q = (options.searchQuery || '').trim().toLowerCase()
  const forced = options.forceIncludeIds
  const filteredNodes = nodes.filter((n) => {
    if (
      !options.includeZeroShareRelatives &&
      n.is_hairball_leaf &&
      !(forced && forced.has(n.node_id))
    ) {
      return false
    }
    return true
  })

  const visibleIdSet = new Set(filteredNodes.map((n) => n.node_id))
  const elements: ElementDefinition[] = filteredNodes.map((n): ElementDefinition => {
    const isBank = n.node_label === 'BANK'
    const isHub =
      isBank ||
      n.node_label === 'FUND' ||
      n.node_label === 'REGULATOR' ||
      n.is_shareholder_1pct ||
      n.banks_connected_count >= 2

    const concentricTier = isBank
      ? 5
      : n.is_shareholder_1pct ||
        n.node_label === 'FUND' ||
        n.node_label === 'REGULATOR' ||
        n.banks_connected_count >= 2
      ? 4
      : n.is_current_leader
      ? 3
      : n.is_hairball_leaf
      ? 1
      : 2

    const baseSize = isBank
      ? 56
      : n.is_shareholder_1pct || n.banks_connected_count >= 2
      ? 36 + Math.min(12, n.pagerank_score * 16)
      : n.is_current_leader
      ? 26 + Math.min(8, n.pagerank_score * 12)
      : n.is_hairball_leaf
      ? 16
      : 22

    const isAlertHighlight = n.tx_count > 0 || n.banks_connected_count >= 2
    const isMatched = Boolean(
      q &&
        (n.display_name.toLowerCase().includes(q) ||
          n.primary_symbol.toLowerCase().includes(q) ||
          n.current_position.toLowerCase().includes(q))
    )

    const shortLabel = isBank
      ? n.primary_symbol || truncateText(n.display_name, 8)
      : truncateText(n.display_name, 26)

    return {
      group: 'nodes',
      data: {
        id: n.node_id,
        label: n.display_name,
        shortLabel,
        nodeLabel: n.node_label,
        humanLabel: HUMANIZER_NODE_LABELS[n.node_label] || n.node_label,
        primarySymbol: n.primary_symbol,
        boardGroup: n.board_group,
        rolePosition: n.current_position,
        isCurrentLeader: n.is_current_leader,
        isShareholder1pct: n.is_shareholder_1pct,
        isHairballLeaf: n.is_hairball_leaf,
        banksConnectedCount: n.banks_connected_count,
        txCount: n.tx_count,
        pagerankScore: n.pagerank_score,
        leidenCommunityId: n.leiden_community_id,
        concentricTier,
        isHub: isHub ? 1 : 0,
        nodeSize: Math.round(baseSize),
        hasAlertBorder: isAlertHighlight ? 1 : 0,
        searchMatch: isMatched ? 1 : 0,
      },
    }
  })

  for (const e of edges) {
    if (!visibleIdSet.has(e.source_id) || !visibleIdSet.has(e.target_id)) {
      continue
    }
    elements.push({
      group: 'edges',
      data: {
        id: e.edge_id,
        source: e.source_id,
        target: e.target_id,
        edgeType: e.edge_type,
        label:
          e.ownership_pct_latest != null
            ? `${e.ownership_pct_latest.toFixed(2)}%`
            : truncateText(e.relationship_label, 24),
        relationshipLabel: e.relationship_label,
        humanEdgeType: HUMANIZER_EDGE_LABELS[e.edge_type] || e.edge_type,
        ownershipPct: e.ownership_pct_latest,
        weight: e.weight,
      },
    })
  }

  return elements
}

export function buildCytoscapeStylesheet(theme: KestroThemeMode): StylesheetJsonBlock[] {
  const c = getKestroGraphColors(theme)
  return [
    {
      selector: 'node',
      style: {
        label: 'data(shortLabel)',
        width: 'data(nodeSize)',
        height: 'data(nodeSize)',
        'font-size': 10,
        'font-weight': 500,
        'font-family': 'IBM Plex Sans, sans-serif',
        color: c.nodeLabel,
        'text-outline-color': c.nodeTextOutline,
        'text-outline-width': 2.5,
        'text-valign': 'bottom',
        'text-margin-y': 5,
        'text-max-width': '115px',
        'text-wrap': 'ellipsis',
        'min-zoomed-font-size': 9,
        'border-width': 2,
        'border-color': c.borderDefault,
        'background-color': c.personNode,
        'transition-property': 'opacity, border-width, border-color, underlay-opacity',
        'transition-duration': 160,
      },
    },
    {
      selector: 'node[isHub = 1]',
      style: {
        'min-zoomed-font-size': 0,
        'font-size': 11,
        'font-weight': 600,
      },
    },
    {
      selector: 'node[nodeLabel = "BANK"]',
      style: {
        'background-color': c.bankNode,
        shape: 'ellipse',
        color: '#ffffff',
        'text-outline-width': 0,
        'text-valign': 'center',
        'text-halign': 'center',
        'text-margin-y': 0,
        'font-weight': 700,
        'font-size': 12,
        'font-family': 'Fira Code, Geist Mono, monospace',
        'border-width': 3,
        'border-color': '#ffffff',
        'border-opacity': 0.8,
        'underlay-color': c.bankNode,
        'underlay-padding': 6,
        'underlay-opacity': 0.22,
        'z-index': 15,
      },
    },
    {
      selector: 'node[nodeLabel = "ENTERPRISE"]',
      style: {
        'background-color': c.enterpriseNode,
        shape: 'round-rectangle',
      },
    },
    {
      selector: 'node[nodeLabel = "FUND"]',
      style: {
        'background-color': c.fundNode,
        shape: 'diamond',
      },
    },
    {
      selector: 'node[nodeLabel = "REGULATOR"]',
      style: {
        'background-color': c.regulatorNode,
        shape: 'pentagon',
      },
    },
    {
      selector: 'node[hasAlertBorder = 1]',
      style: {
        'border-width': 2.5,
        'border-color': c.borderAlert,
      },
    },
    {
      selector: 'edge',
      style: {
        width: 1.1,
        opacity: 0.34,
        'line-color': c.edgeColor,
        'target-arrow-color': c.edgeColor,
        'target-arrow-shape': 'triangle',
        'arrow-scale': 0.55,
        'curve-style': 'bezier',
        'font-size': 9,
        'font-family': 'Fira Code, Geist Mono, monospace',
        color: c.nodeLabel,
        'transition-property': 'opacity, width, line-color',
        'transition-duration': 160,
      },
    },
    {
      selector: 'edge[edgeType = "OWNS_1PCT"], edge[edgeType = "HOLDS_SHARES"]',
      style: {
        width: 1.9,
        opacity: 0.62,
        'line-color': c.edgeOwns,
        'target-arrow-color': c.edgeOwns,
      },
    },
    {
      selector: 'edge[edgeType = "TRANSACTED_IN"]',
      style: {
        width: 1.5,
        opacity: 0.52,
        'line-style': 'dashed',
        'line-color': c.edgeTx,
        'target-arrow-color': c.edgeTx,
      },
    },
    {
      selector: 'edge[edgeType = "RELATED_FAMILY"]',
      style: {
        width: 1,
        opacity: 0.25,
        'line-style': 'dotted',
        'line-color': c.edgeFamily,
        'target-arrow-color': c.edgeFamily,
      },
    },
    {
      selector: 'node.dimmed',
      style: {
        opacity: 0.14,
        'text-opacity': 0.08,
        'underlay-opacity': 0,
      },
    },
    {
      selector: 'edge.dimmed',
      style: {
        opacity: 0.05,
      },
    },
    {
      selector: 'node.highlighted',
      style: {
        opacity: 1,
        'text-opacity': 1,
        'min-zoomed-font-size': 0,
        'border-width': 3,
        'border-color': c.selectedBorder,
        'underlay-color': c.selectedBorder,
        'underlay-padding': 5,
        'underlay-opacity': 0.2,
        'z-index': 25,
      },
    },
    {
      selector: 'edge.highlighted',
      style: {
        opacity: 0.96,
        width: 2.4,
        label: 'data(label)',
        'text-background-color': c.edgeLabelBg,
        'text-background-opacity': 0.92,
        'text-background-padding': '3px',
        'text-rotation': 'autorotate',
        'z-index': 20,
      },
    },
    {
      selector: 'node.search-match, node[searchMatch = 1]',
      style: {
        opacity: 1,
        'text-opacity': 1,
        'min-zoomed-font-size': 0,
        'border-width': 4,
        'border-color': c.selectedBorder,
        'underlay-color': c.selectedBorder,
        'underlay-padding': 7,
        'underlay-opacity': 0.28,
        'z-index': 30,
      },
    },
    {
      selector: 'node:selected',
      style: {
        opacity: 1,
        'text-opacity': 1,
        'min-zoomed-font-size': 0,
        'border-width': 4,
        'border-color': c.selectedBorder,
        'underlay-color': c.selectedBorder,
        'underlay-padding': 8,
        'underlay-opacity': 0.34,
        'z-index': 35,
      },
    },
  ]
}
