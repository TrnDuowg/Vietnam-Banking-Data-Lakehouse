import { describe, expect, it } from 'vitest'
import {
  buildSingleBankCardTree,
  type BankTreeClusterId,
  type CardTreeNodeData,
} from '../cardTreeAdapter'
import type { KgEdgeItem, KgNodeItem } from '../../../api'

const sampleBankNodes: KgNodeItem[] = [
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
    pagerank_score: 0.9,
    betweenness_score: 10,
    leiden_community_id: 1,
    scc_component_id: 1,
    first_year: 2010,
    last_year: 2026,
    metrics_engine: 'PYTHON_NETWORKX',
  },
  {
    node_id: 'REGULATOR:SBV',
    node_label: 'REGULATOR',
    display_name: 'Ngân hàng Nhà nước Việt Nam (SBV)',
    normalized_name: 'sbv',
    primary_symbol: 'MULTI',
    board_group: 'NONE',
    current_position: '',
    is_current_leader: false,
    is_shareholder_1pct: true,
    is_hairball_leaf: false,
    banks_connected_count: 3,
    tx_count: 0,
    tx_net_shares: 0,
    tx_latest_date: '',
    pagerank_score: 0.55,
    betweenness_score: 8,
    leiden_community_id: 1,
    scc_component_id: 1,
    first_year: 2010,
    last_year: 2026,
    metrics_engine: 'PYTHON_NETWORKX',
  },
  {
    node_id: 'PERSON:VCB:HDQT1',
    node_label: 'PERSON',
    display_name: 'Nguyễn Thanh Tùng',
    normalized_name: 'nguyen thanh tung',
    primary_symbol: 'VCB',
    board_group: 'HDQT',
    current_position: 'Chủ tịch HĐQT',
    is_current_leader: true,
    is_shareholder_1pct: false,
    is_hairball_leaf: false,
    banks_connected_count: 1,
    tx_count: 2,
    tx_net_shares: 15000,
    tx_latest_date: '2025-08-01',
    pagerank_score: 0.4,
    betweenness_score: 3,
    leiden_community_id: 1,
    scc_component_id: 1,
    first_year: 2020,
    last_year: 2026,
    metrics_engine: 'PYTHON_NETWORKX',
  },
  {
    node_id: 'PERSON:VCB:BDH1',
    node_label: 'PERSON',
    display_name: 'Lê Quang Vinh',
    normalized_name: 'le quang vinh',
    primary_symbol: 'VCB',
    board_group: 'BDH',
    current_position: 'Tổng Giám đốc',
    is_current_leader: true,
    is_shareholder_1pct: false,
    is_hairball_leaf: false,
    banks_connected_count: 1,
    tx_count: 0,
    tx_net_shares: 0,
    tx_latest_date: '',
    pagerank_score: 0.3,
    betweenness_score: 1,
    leiden_community_id: 1,
    scc_component_id: 1,
    first_year: 2022,
    last_year: 2026,
    metrics_engine: 'PYTHON_NETWORKX',
  },
  {
    node_id: 'ORG:VCBS',
    node_label: 'ENTERPRISE',
    display_name: 'Công ty TNHH Chứng khoán Vietcombank (VCBS)',
    normalized_name: 'vcbs',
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
    pagerank_score: 0.35,
    betweenness_score: 0,
    leiden_community_id: 1,
    scc_component_id: 1,
    first_year: 2015,
    last_year: 2026,
    metrics_engine: 'PYTHON_NETWORKX',
  },
  {
    node_id: 'PERSON:VCB:REL_LEAF',
    node_label: 'PERSON',
    display_name: 'Người thân Phụ lục II (0 CP)',
    normalized_name: 'nguoi than',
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
    pagerank_score: 0.01,
    betweenness_score: 0,
    leiden_community_id: 1,
    scc_component_id: 2,
    first_year: 2025,
    last_year: 2025,
    metrics_engine: 'PYTHON_NETWORKX',
  },
]

const sampleBankEdges: KgEdgeItem[] = [
  {
    edge_id: 'E:SBV',
    source_id: 'REGULATOR:SBV',
    target_id: 'BANK:VCB',
    edge_type: 'OWNS_1PCT',
    bank_symbol: 'VCB',
    relationship_label: 'Cổ đông Nhà nước',
    shares_latest: 3500000000,
    ownership_pct_latest: 74.8,
    weight: 74.8,
    valid_from_year: 2010,
    valid_to_year: 2026,
    years_json: '[2025]',
    source_table: 'gold.ownership_1pct_disclosures',
    source_url: '',
  },
  {
    edge_id: 'E:HDQT1',
    source_id: 'PERSON:VCB:HDQT1',
    target_id: 'BANK:VCB',
    edge_type: 'INSIDER_OF',
    bank_symbol: 'VCB',
    relationship_label: 'Chủ tịch HĐQT',
    shares_latest: 15000,
    ownership_pct_latest: 0.01,
    weight: 3.5,
    valid_from_year: 2020,
    valid_to_year: 2026,
    years_json: '[2025]',
    source_table: 'gold.leadership_directory',
    source_url: '',
  },
  {
    edge_id: 'E:BDH1',
    source_id: 'PERSON:VCB:BDH1',
    target_id: 'BANK:VCB',
    edge_type: 'INSIDER_OF',
    bank_symbol: 'VCB',
    relationship_label: 'Tổng Giám đốc',
    shares_latest: null,
    ownership_pct_latest: null,
    weight: 3.5,
    valid_from_year: 2022,
    valid_to_year: 2026,
    years_json: '[2025]',
    source_table: 'gold.leadership_directory',
    source_url: '',
  },
  {
    edge_id: 'E:VCBS',
    source_id: 'BANK:VCB',
    target_id: 'ORG:VCBS',
    edge_type: 'SUBSIDIARY_OF',
    bank_symbol: 'VCB',
    relationship_label: 'Công ty con 100%',
    shares_latest: null,
    ownership_pct_latest: 100,
    weight: 10,
    valid_from_year: 2015,
    valid_to_year: 2026,
    years_json: '[2025]',
    source_table: 'gold.dim_subsidiaries',
    source_url: '',
  },
  {
    edge_id: 'E:REL',
    source_id: 'PERSON:VCB:HDQT1',
    target_id: 'PERSON:VCB:REL_LEAF',
    edge_type: 'RELATED_FAMILY',
    bank_symbol: 'VCB',
    relationship_label: 'Vợ',
    shares_latest: 0,
    ownership_pct_latest: 0,
    weight: 1,
    valid_from_year: 2025,
    valid_to_year: 2025,
    years_json: '[2025]',
    source_table: 'silver.governance_related_parties',
    source_url: '',
  },
]

describe('cardTreeAdapter (PA3 React Flow + PA1 Super-Nodes)', () => {
  it('collapses detailed groups into Super-Node cluster cards by default while keeping bank + >=1% shareholders visible', () => {
    const result = buildSingleBankCardTree('VCB', sampleBankNodes, sampleBankEdges, {
      expandedClusters: new Set<BankTreeClusterId>(),
      includeZeroShareRelatives: false,
      searchQuery: '',
    })

    const ids = result.nodes.map((n) => n.id)
    expect(ids).toContain('BANK:VCB')
    expect(ids).toContain('REGULATOR:SBV')
    expect(ids).toContain('CLUSTER:HDQT')
    expect(ids).toContain('CLUSTER:BDH_BKS')
    expect(ids).toContain('CLUSTER:SUBSIDIARY')
    // Collapsed member cards should NOT crowd initial canvas
    expect(ids).not.toContain('PERSON:VCB:HDQT1')
    expect(ids).not.toContain('PERSON:VCB:BDH1')
    expect(ids).not.toContain('ORG:VCBS')
    expect(ids).not.toContain('PERSON:VCB:REL_LEAF')

    const hdqtCluster = result.nodes.find((n) => n.id === 'CLUSTER:HDQT')?.data as CardTreeNodeData
    expect(hdqtCluster.kind).toBe('cluster')
    expect(hdqtCluster.memberCount).toBe(1)
  })

  it('reveals only expanded cluster members with non-overlapping deterministic coordinates', () => {
    const expanded = buildSingleBankCardTree('VCB', sampleBankNodes, sampleBankEdges, {
      expandedClusters: new Set<BankTreeClusterId>(['HDQT', 'SUBSIDIARY']),
      includeZeroShareRelatives: false,
      searchQuery: '',
    })

    const ids = expanded.nodes.map((n) => n.id)
    expect(ids).toContain('PERSON:VCB:HDQT1')
    expect(ids).toContain('ORG:VCBS')
    expect(ids).not.toContain('PERSON:VCB:BDH1')

    // Ensure no two nodes occupy identical (x, y) coordinates
    const coords = expanded.nodes.map((n) => `${n.position.x},${n.position.y}`)
    expect(new Set(coords).size).toBe(coords.length)
  })

  it('reveals expanded 1-hop family nodes when forceIncludeIds contains them', () => {
    const withExpanded = buildSingleBankCardTree('VCB', sampleBankNodes, sampleBankEdges, {
      expandedClusters: new Set<BankTreeClusterId>(['HDQT']),
      includeZeroShareRelatives: false,
      forceIncludeIds: new Set(['PERSON:VCB:REL_LEAF']),
      searchQuery: '',
    })
    expect(withExpanded.nodes.map((n) => n.id)).toContain('PERSON:VCB:REL_LEAF')
  })
})
