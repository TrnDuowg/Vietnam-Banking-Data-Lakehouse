import React, { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Network, Cpu, GitFork, ShieldAlert } from 'lucide-react'
import {
  expandGraphNode,
  fetchBankGraph,
  fetchGraphNodeDetail,
  fetchGraphOverview,
  fetchTctdCompliance,
  isBankSymbol,
  type KgEdgeItem,
  type KgNodeItem,
} from '../../api'
import { useTheme } from '../../context/ThemeContext'
import { CockpitErrorBoundary } from '../CockpitErrorBoundary'
import { CytoscapeCanvas, type GraphLayoutMode } from './CytoscapeCanvas'
import { GraphFilterBar } from './GraphFilterBar'
import { GraphNodeInspectorDrawer } from './GraphNodeInspectorDrawer'
import { TctdComplianceTable } from './TctdComplianceTable'
import { buildCytoscapeElements } from './graphAdapter'

const ReactFlowBankCanvas = lazy(() =>
  import('./ReactFlowBankCanvas').then((m) => ({ default: m.ReactFlowBankCanvas }))
)

interface GraphExplorerPageProps {
  selectedSymbol?: string
  onSelectSymbol?: (symbol: string) => void
}

export const GraphExplorerPage: React.FC<GraphExplorerPageProps> = ({
  selectedSymbol,
  onSelectSymbol,
}) => {
  const { theme } = useTheme()

  const [scopeSymbol, setScopeSymbol] = useState<string>(() => {
    if (typeof window !== 'undefined') {
      const qs = new URLSearchParams(window.location.search)
      const qSym = qs.get('symbol')?.trim().toUpperCase()
      if (qSym && isBankSymbol(qSym)) return qSym
    }
    return 'SYSTEM'
  })

  const [year, setYear] = useState<number>(() => {
    if (typeof window !== 'undefined') {
      const qs = new URLSearchParams(window.location.search)
      const rawYear = qs.get('year')
      if (rawYear !== null && rawYear !== '') {
        const qYear = Number(rawYear)
        if (!Number.isNaN(qYear) && (qYear === 0 || (qYear >= 2010 && qYear <= 2026))) {
          return qYear
        }
      }
    }
    return 2025
  })

  const [includeZeroShareRelatives, setIncludeZeroShareRelatives] = useState(false)
  const [includeTransactionsOnly, setIncludeTransactionsOnly] = useState(false)
  const [boardGroup, setBoardGroup] = useState('ALL')
  const [searchQuery, setSearchQuery] = useState('')
  const [layoutMode, setLayoutMode] = useState<GraphLayoutMode>('cose')
  const [bankRenderer, setBankRenderer] = useState<'card-tree' | 'cytoscape'>('card-tree')
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
  const [lastExpandedNodeId, setLastExpandedNodeId] = useState<string | null>(null)
  const [expandedNodes, setExpandedNodes] = useState<KgNodeItem[]>([])
  const [expandedEdges, setExpandedEdges] = useState<KgEdgeItem[]>([])
  const [isExpanding, setIsExpanding] = useState(false)

  // Sync URL query params cleanly without full page reload
  useEffect(() => {
    if (typeof window === 'undefined') return
    const qs = new URLSearchParams(window.location.search)
    if (scopeSymbol === 'SYSTEM') {
      qs.delete('symbol')
    } else {
      qs.set('symbol', scopeSymbol)
    }
    qs.set('year', String(year))
    const queryStr = qs.toString()
    const target = queryStr ? `${window.location.pathname}?${queryStr}` : window.location.pathname
    if (`${window.location.pathname}${window.location.search}` !== target) {
      window.history.replaceState(null, '', target)
    }
  }, [scopeSymbol, year])

  // Sync external symbol selection (e.g., from SymbolAnalysisPage button) if URL updated
  useEffect(() => {
    if (selectedSymbol && isBankSymbol(selectedSymbol) && typeof window !== 'undefined') {
      const qSym = new URLSearchParams(window.location.search).get('symbol')?.toUpperCase()
      if (qSym === selectedSymbol && scopeSymbol !== selectedSymbol) {
        setScopeSymbol(selectedSymbol)
      }
    }
  }, [selectedSymbol])

  const isOverview = scopeSymbol === 'SYSTEM'

  const overviewQuery = useQuery({
    queryKey: ['kg-overview', year],
    queryFn: ({ signal }) => fetchGraphOverview(year, true, 2, signal),
    enabled: isOverview,
    staleTime: 120_000,
  })

  const bankQuery = useQuery({
    queryKey: [
      'kg-bank',
      scopeSymbol,
      year,
      includeZeroShareRelatives,
      includeTransactionsOnly,
      boardGroup,
    ],
    queryFn: ({ signal }) =>
      fetchBankGraph(
        scopeSymbol,
        {
          year,
          includeZeroShareRelatives,
          includeTransactionsOnly,
          boardGroup,
        },
        signal
      ),
    enabled: !isOverview && isBankSymbol(scopeSymbol),
    staleTime: 120_000,
  })

  const complianceQuery = useQuery({
    queryKey: ['kg-compliance', isOverview ? 'ALL' : scopeSymbol],
    queryFn: ({ signal }) => fetchTctdCompliance(isOverview ? 'ALL' : scopeSymbol, 'ALL', signal),
    staleTime: 120_000,
  })

  const nodeDetailQuery = useQuery({
    queryKey: ['kg-node-detail', selectedNodeId],
    queryFn: ({ signal }) => fetchGraphNodeDetail(selectedNodeId as string, signal),
    enabled: Boolean(selectedNodeId),
    staleTime: 120_000,
  })

  const handleScopeChange = (nextScope: string) => {
    setScopeSymbol(nextScope)
    setLastExpandedNodeId(null)
    setExpandedNodes([])
    setExpandedEdges([])
    setSelectedNodeId(nextScope === 'SYSTEM' ? null : `BANK:${nextScope}`)
    if (nextScope !== 'SYSTEM' && isBankSymbol(nextScope)) {
      onSelectSymbol?.(nextScope)
    }
  }

  const handleExpandOneHop = async (nodeId: string) => {
    setIsExpanding(true)
    try {
      const res = await expandGraphNode(nodeId, year)
      setExpandedNodes((prev) => {
        const map = new Map(prev.map((n) => [n.node_id, n]))
        for (const n of res.nodes) map.set(n.node_id, n)
        return Array.from(map.values())
      })
      setExpandedEdges((prev) => {
        const map = new Map(prev.map((e) => [e.edge_id, e]))
        for (const e of res.edges) map.set(e.edge_id, e)
        return Array.from(map.values())
      })
      setLastExpandedNodeId(nodeId)
    } finally {
      setIsExpanding(false)
    }
  }

  const mergedNodes = useMemo(() => {
    const base = isOverview ? overviewQuery.data?.nodes || [] : bankQuery.data?.nodes || []
    if (expandedNodes.length === 0) return base
    const map = new Map(base.map((n) => [n.node_id, n]))
    for (const n of expandedNodes) map.set(n.node_id, n)
    return Array.from(map.values())
  }, [isOverview, overviewQuery.data, bankQuery.data, expandedNodes])

  const mergedEdges = useMemo(() => {
    const base = isOverview ? overviewQuery.data?.edges || [] : bankQuery.data?.edges || []
    if (expandedEdges.length === 0) return base
    const map = new Map(base.map((e) => [e.edge_id, e]))
    for (const e of expandedEdges) map.set(e.edge_id, e)
    return Array.from(map.values())
  }, [isOverview, overviewQuery.data, bankQuery.data, expandedEdges])

  const forceIncludeIds = useMemo(
    () => new Set(expandedNodes.map((n) => n.node_id)),
    [expandedNodes]
  )

  const elements = useMemo(
    () =>
      buildCytoscapeElements(mergedNodes, mergedEdges, {
        includeZeroShareRelatives: isOverview ? true : includeZeroShareRelatives,
        forceIncludeIds,
      }),
    [mergedNodes, mergedEdges, isOverview, includeZeroShareRelatives, forceIncludeIds]
  )

  const stats = isOverview ? overviewQuery.data?.stats : bankQuery.data?.stats
  const isLoadingGraph = isOverview ? overviewQuery.isLoading : bankQuery.isLoading
  const engineLabel = stats?.metrics_engine === 'NEO4J_GDS' ? 'Neo4j GDS (RAM)' : 'Python NetworkX'

  return (
    <div className="space-y-4 max-w-[1600px] mx-auto pb-8">
      {/* Title Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold tracking-tight text-[var(--text-primary)] flex items-center gap-2">
            <Network className="w-5 h-5 text-[var(--accent-tangerine)]" />
            <span>Đồ thị sở hữu &amp; quản trị 27 ngân hàng</span>
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Theo dõi cổ đông lớn từ 1%, ban lãnh đạo, người có liên quan Phụ lục II, giao dịch nội bộ và cảnh báo Luật Các TCTD 2024.
          </p>
        </div>
      </div>

      {/* 4-Card KPI Ribbon */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
        <div className="workstation-pane rounded-[4px] p-3.5">
          <div className="text-[11px] font-mono uppercase tracking-wider text-[var(--text-muted)]">
            Thực thể hiển thị
          </div>
          <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)] mt-1">
            {mergedNodes.length.toLocaleString('en-US')}
          </div>
          <div className="text-[11px] font-mono text-[var(--text-secondary)] mt-1">
            Lịch sử: {(stats?.total_historical_nodes ?? 0).toLocaleString('en-US')} đỉnh •{' '}
            {mergedEdges.length.toLocaleString('en-US')} quan hệ
          </div>
        </div>

        <div className="workstation-pane rounded-[4px] p-3.5">
          <div className="text-[11px] font-mono uppercase tracking-wider text-[var(--text-muted)] flex items-center gap-1">
            <GitFork className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
            <span>Cầu nối đa ngân hàng</span>
          </div>
          <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)] mt-1">
            {(stats?.total_bridges ?? 0).toLocaleString('en-US')}
          </div>
          <div className="text-[11px] font-mono text-[var(--text-secondary)] mt-1">
            Xuất hiện ở từ 2 ngân hàng trở lên (đã lọc trùng tên)
          </div>
        </div>

        <div className="workstation-pane rounded-[4px] p-3.5">
          <div className="text-[11px] font-mono uppercase tracking-wider text-[var(--text-muted)] flex items-center gap-1">
            <ShieldAlert className="w-3.5 h-3.5 text-[var(--warn-amber)]" />
            <span>Cảnh báo Luật TCTD 2024</span>
          </div>
          <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)] mt-1">
            {(stats?.tctd_alert_count ?? 0).toLocaleString('en-US')}
          </div>
          <div className="text-[11px] font-mono text-[var(--text-secondary)] mt-1">
            Soát trần 5% cá nhân • 10% tổ chức • 15% nhóm liên quan
          </div>
        </div>

        <div className="workstation-pane rounded-[4px] p-3.5">
          <div className="text-[11px] font-mono uppercase tracking-wider text-[var(--text-muted)] flex items-center gap-1">
            <Cpu className="w-3.5 h-3.5 text-[var(--bull-mint)]" />
            <span>Nguồn tính đồ thị</span>
          </div>
          <div className="text-xl font-bold font-mono text-[var(--text-primary)] mt-1">
            {engineLabel}
          </div>
          <div
            className="text-[11px] font-mono text-[var(--text-secondary)] mt-1"
            title="Hỗ trợ Neo4j 5 + Graph Data Science (PageRank, Betweenness, Leiden, SCC) và DuckDB serving <150ms"
          >
            DuckDB Gold + {stats?.metrics_engine || 'PYTHON_NETWORKX'}
          </div>
        </div>
      </div>

      {/* Filter & Time-Slider Bar */}
      <GraphFilterBar
        scopeSymbol={scopeSymbol}
        onScopeSymbolChange={handleScopeChange}
        year={year}
        onYearChange={setYear}
        includeZeroShareRelatives={includeZeroShareRelatives}
        onToggleZeroShareRelatives={setIncludeZeroShareRelatives}
        hiddenFamilyCount={stats?.hidden_family_nodes ?? 0}
        includeTransactionsOnly={includeTransactionsOnly}
        onToggleTransactionsOnly={setIncludeTransactionsOnly}
        boardGroup={boardGroup}
        onBoardGroupChange={setBoardGroup}
        searchQuery={searchQuery}
        onSearchQueryChange={setSearchQuery}
      />

      {/* Main 2:1 Cockpit Area (Hybrid PA1 Cytoscape for 27-Bank System + PA3 React Flow Card Tree for Single Bank) */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4 items-stretch">
        <div className="xl:col-span-2 space-y-2">
          {!isOverview && (
            <div className="flex items-center justify-between px-1 text-[11px] font-mono">
              <span className="text-[var(--text-muted)]">
                Chế độ hiển thị <strong className="text-[var(--text-primary)]">{scopeSymbol}</strong>:
              </span>
              <div className="inline-flex rounded-[3px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] overflow-hidden">
                <button
                  type="button"
                  onClick={() => setBankRenderer('card-tree')}
                  className={`px-2.5 py-1 cursor-pointer transition ${
                    bankRenderer === 'card-tree'
                      ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                      : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                  }`}
                >
                  Sơ đồ Thẻ &amp; Cụm (PA3)
                </button>
                <button
                  type="button"
                  onClick={() => setBankRenderer('cytoscape')}
                  className={`px-2.5 py-1 cursor-pointer transition ${
                    bankRenderer === 'cytoscape'
                      ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                      : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                  }`}
                >
                  Mạng Cytoscape (PA1)
                </button>
              </div>
            </div>
          )}

          {isOverview || bankRenderer === 'cytoscape' ? (
            <CockpitErrorBoundary widgetName="Bản đồ đồ thị Cytoscape">
              <CytoscapeCanvas
                elements={elements}
                theme={theme}
                layoutMode={layoutMode}
                onLayoutModeChange={setLayoutMode}
                selectedNodeId={selectedNodeId}
                onSelectNode={(nid) => setSelectedNodeId(nid)}
                onClearSelection={() => setSelectedNodeId(null)}
                searchQuery={searchQuery}
                lastExpandedNodeId={lastExpandedNodeId}
                isLoading={isLoadingGraph}
              />
            </CockpitErrorBoundary>
          ) : (
            <CockpitErrorBoundary widgetName="Sơ đồ Thẻ & Cụm Sở hữu">
              <Suspense
                fallback={
                  <div className="workstation-pane rounded-[4px] h-[600px] flex items-center justify-center text-xs font-mono text-[var(--text-secondary)]">
                    Đang nạp Sơ đồ Thẻ &amp; Cụm (React Flow)...
                  </div>
                }
              >
                <ReactFlowBankCanvas
                  symbol={scopeSymbol}
                  nodes={mergedNodes}
                  edges={mergedEdges}
                  theme={theme}
                  includeZeroShareRelatives={includeZeroShareRelatives}
                  forceIncludeIds={forceIncludeIds}
                  searchQuery={searchQuery}
                  selectedNodeId={selectedNodeId}
                  onSelectNode={(nid) => setSelectedNodeId(nid)}
                  onClearSelection={() => setSelectedNodeId(null)}
                  isLoading={isLoadingGraph}
                />
              </Suspense>
            </CockpitErrorBoundary>
          )}
        </div>

        <div className="xl:col-span-1">
          <CockpitErrorBoundary widgetName="Hồ sơ thực thể">
            <GraphNodeInspectorDrawer
              selectedNodeId={selectedNodeId}
              detail={nodeDetailQuery.data ?? null}
              isLoading={nodeDetailQuery.isLoading}
              isExpanding={isExpanding}
              onExpandOneHop={handleExpandOneHop}
              onSelectNode={(nid) => setSelectedNodeId(nid)}
            />
          </CockpitErrorBoundary>
        </div>
      </div>

      {/* Bottom Compliance & Cross-Bank Table */}
      <CockpitErrorBoundary widgetName="Bảng Luật TCTD 2024 và cầu nối">
        <TctdComplianceTable
          complianceRows={complianceQuery.data?.compliance_rows || []}
          crossBankBridges={complianceQuery.data?.cross_bank_bridges || []}
          onSelectEntity={(nid) => setSelectedNodeId(nid)}
        />
      </CockpitErrorBoundary>
    </div>
  )
}
