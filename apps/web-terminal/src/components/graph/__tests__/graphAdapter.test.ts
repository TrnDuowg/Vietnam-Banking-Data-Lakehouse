import { describe, expect, it } from 'vitest'
import {
  buildCytoscapeElements,
  buildCytoscapeStylesheet,
  getKestroGraphColors,
  HUMANIZER_EDGE_LABELS,
  HUMANIZER_NODE_LABELS,
} from '../graphAdapter'
import type { KgEdgeItem, KgNodeItem } from '../../../api'

const sampleNodes: KgNodeItem[] = [
  {
    node_id: 'BANK:VCB',
    node_label: 'BANK',
    display_name: 'VCB — Vietcombank',
    normalized_name: 'vcb',
    primary_symbol: 'VCB',
    board_group: 'NONE',
    current_position: '',
    is_current_leader: false,
    is_shareholder_1pct: false,
    is_hairball_leaf: false,
    banks_connected_count: 1,
    tx_count: 0,
    tx_net_shares: 0,
    tx_latest_date: '',
    pagerank_score: 0.85,
    betweenness_score: 12.4,
    leiden_community_id: 1,
    scc_component_id: 1,
    first_year: 2010,
    last_year: 2026,
    metrics_engine: 'PYTHON_NETWORKX',
  },
  {
    node_id: 'PERSON:VCB:001',
    node_label: 'PERSON',
    display_name: 'Nguyễn Văn A',
    normalized_name: 'nguyen van a',
    primary_symbol: 'VCB',
    board_group: 'HDQT',
    current_position: 'Chủ tịch HĐQT',
    is_current_leader: true,
    is_shareholder_1pct: false,
    is_hairball_leaf: false,
    banks_connected_count: 1,
    tx_count: 3,
    tx_net_shares: 50000,
    tx_latest_date: '2025-11-10',
    pagerank_score: 0.42,
    betweenness_score: 4.0,
    leiden_community_id: 1,
    scc_component_id: 2,
    first_year: 2018,
    last_year: 2026,
    metrics_engine: 'PYTHON_NETWORKX',
  },
  {
    node_id: 'PERSON:VCB:002',
    node_label: 'PERSON',
    display_name: 'Trần Thị B (Người thân 0 CP)',
    normalized_name: 'tran thi b',
    primary_symbol: 'VCB',
    board_group: 'NONE',
    current_position: '',
    is_current_leader: false,
    is_shareholder_1pct: false,
    is_hairball_leaf: true,
    banks_connected_count: 1,
    tx_count: 0,
    tx_net_shares: 0,
    tx_latest_date: '',
    pagerank_score: 0.02,
    betweenness_score: 0,
    leiden_community_id: 1,
    scc_component_id: 3,
    first_year: 2024,
    last_year: 2025,
    metrics_engine: 'PYTHON_NETWORKX',
  },
]

const sampleEdges: KgEdgeItem[] = [
  {
    edge_id: 'E:1',
    source_id: 'PERSON:VCB:001',
    target_id: 'BANK:VCB',
    edge_type: 'INSIDER_OF',
    bank_symbol: 'VCB',
    relationship_label: 'Chủ tịch HĐQT',
    shares_latest: 120000,
    ownership_pct_latest: 0.02,
    weight: 3.5,
    valid_from_year: 2018,
    valid_to_year: 2026,
    years_json: '[2025]',
    source_table: 'silver.governance_insiders',
    source_url: '',
  },
  {
    edge_id: 'E:2',
    source_id: 'PERSON:VCB:001',
    target_id: 'PERSON:VCB:002',
    edge_type: 'RELATED_FAMILY',
    bank_symbol: 'VCB',
    relationship_label: 'Vợ',
    shares_latest: 0,
    ownership_pct_latest: 0,
    weight: 1.0,
    valid_from_year: 2024,
    valid_to_year: 2025,
    years_json: '[2025]',
    source_table: 'silver.governance_related_parties',
    source_url: '',
  },
]

describe('graphAdapter (SPEC_25)', () => {
  it('hides is_hairball_leaf nodes and dangling edges by default unless includeZeroShareRelatives is true', () => {
    const core = buildCytoscapeElements(sampleNodes, sampleEdges, {
      includeZeroShareRelatives: false,
      searchQuery: '',
    })
    const coreNodeIds = core.filter((el) => el.group === 'nodes').map((el) => el.data.id)
    const coreEdgeIds = core.filter((el) => el.group === 'edges').map((el) => el.data.id)
    expect(coreNodeIds).toEqual(['BANK:VCB', 'PERSON:VCB:001'])
    expect(coreEdgeIds).toEqual(['E:1'])

    const full = buildCytoscapeElements(sampleNodes, sampleEdges, {
      includeZeroShareRelatives: true,
      searchQuery: '',
    })
    const fullNodeIds = full.filter((el) => el.group === 'nodes').map((el) => el.data.id)
    expect(fullNodeIds).toContain('PERSON:VCB:002')
    expect(full.filter((el) => el.group === 'edges')).toHaveLength(2)
  })

  it('assigns semantic concentricTier and centered shortLabel for BANK nodes', () => {
    const els = buildCytoscapeElements(sampleNodes, sampleEdges, {
      includeZeroShareRelatives: true,
    })
    const nodeData = els.filter((el) => el.group === 'nodes').map((el) => el.data)
    const bank = nodeData.find((d) => d.id === 'BANK:VCB')
    const leader = nodeData.find((d) => d.id === 'PERSON:VCB:001')
    const leaf = nodeData.find((d) => d.id === 'PERSON:VCB:002')
    expect(bank?.shortLabel).toBe('VCB')
    expect(bank?.concentricTier).toBe(5)
    expect(leader?.concentricTier).toBe(3)
    expect(leaf?.concentricTier).toBe(1)
  })

  it('builds distinct Kestro Dark and Light palette stylesheets with LOD & ego-highlight rules', () => {
    const darkPalette = getKestroGraphColors('dark')
    const lightPalette = getKestroGraphColors('light')
    expect(darkPalette.canvasBg).not.toBe(lightPalette.canvasBg)
    expect(darkPalette.nodeLabel).not.toBe(lightPalette.nodeLabel)

    const darkSheet = buildCytoscapeStylesheet('dark')
    const lightSheet = buildCytoscapeStylesheet('light')
    expect(Array.isArray(darkSheet)).toBe(true)
    expect(darkSheet.length).toBeGreaterThan(8)
    expect(lightSheet.length).toBe(darkSheet.length)
    expect(darkSheet.some((r) => r.selector === 'node.dimmed')).toBe(true)
    expect(darkSheet.some((r) => r.selector === 'edge.highlighted')).toBe(true)
  })

  it('exposes plain Vietnamese 2-tier humanizer labels for nodes and edges', () => {
    expect(HUMANIZER_NODE_LABELS.BANK).toBe('Ngân hàng')
    expect(HUMANIZER_NODE_LABELS.REGULATOR).toBe('Cơ quan Nhà nước')
    expect(HUMANIZER_EDGE_LABELS.OWNS_1PCT).toContain('Cổ đông')
  })
})
