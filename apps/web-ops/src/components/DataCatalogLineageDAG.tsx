import React, { useState, useEffect, useLayoutEffect, useMemo, useRef, useCallback } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  AlertOctagon,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Columns,
  Database,
  ExternalLink,
  Eye,
  FileText,
  Filter,
  GitBranch,
  HardDrive,
  Info,
  Layers,
  Move,
  Network,
  Radio,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Table,
  Zap,
  ZoomIn,
  ZoomOut,
  XCircle,
} from 'lucide-react'
import { opsApi } from '../api/opsApi'
import type { LineageNode, LineageEdge, CatalogLineageResponse } from '../api/types'

interface DataCatalogLineageDAGProps {
  onInspectTable?: (tableName: string) => void
}

interface ComputedWire {
  id: string
  source: string
  target: string
  label: string
  d: string
  isActive: boolean
  isDimmed: boolean
}

// Static Tailwind Theme Map for Medallion Stage Badges
const STAGE_THEME: Record<string, { text: string; bg: string; border: string }> = {
  sky: { text: 'text-sky-700 dark:text-sky-400', bg: 'bg-sky-500/12', border: 'border-sky-500/25' },
  amber: { text: 'text-amber-800 dark:text-amber-400', bg: 'bg-amber-500/12', border: 'border-amber-500/25' },
  rose: { text: 'text-rose-700 dark:text-rose-400', bg: 'bg-rose-500/12', border: 'border-rose-500/25' },
  teal: { text: 'text-teal-700 dark:text-teal-300', bg: 'bg-teal-500/12', border: 'border-teal-500/25' },
  purple: { text: 'text-indigo-700 dark:text-purple-400', bg: 'bg-indigo-500/12', border: 'border-indigo-500/25' },
}

export const DataCatalogLineageDAG: React.FC<DataCatalogLineageDAGProps> = ({ onInspectTable }) => {
  const [selectedLayer, setSelectedLayer] = useState<string>('ALL')
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)
  const [searchTerm, setSearchTerm] = useState('')
  const [zoomLevel, setZoomLevel] = useState<number>(1.0)
  const [isAdaptiveSubgrid, setIsAdaptiveSubgrid] = useState<boolean>(true)

  // Dragging state engine
  const [nodeOffsets, setNodeOffsets] = useState<Record<string, { x: number; y: number }>>({})
  const [activeDragNodeId, setActiveDragNodeId] = useState<string | null>(null)
  const dragStateRef = useRef<{
    nodeId: string
    startX: number
    startY: number
    initialOffset: { x: number; y: number }
    hasMoved: boolean
  } | null>(null)
  const didDragRef = useRef(false)

  const containerRef = useRef<HTMLDivElement>(null)
  const portElementsRef = useRef<Map<string, HTMLElement>>(new Map())
  const [wires, setWires] = useState<ComputedWire[]>([])

  // Query DuckDB Lakehouse Lineage with 5-minute cache to prevent DB lock contention
  const { data: lineageData, isLoading, refetch } = useQuery<CatalogLineageResponse>({
    queryKey: ['ops', 'catalog', 'lineage'],
    queryFn: opsApi.getCatalogLineage,
    staleTime: 5 * 60 * 1000, // 5 minutes cache invariant
    gcTime: 10 * 60 * 1000,
  })

  const nodes = useMemo(() => lineageData?.nodes || [], [lineageData])
  const edges = useMemo(() => lineageData?.edges || [], [lineageData])

  // Compute upstream ancestors and downstream descendants for the selected node
  const { upstreamSet, downstreamSet, activeNodeSet, activeEdgeSet } = useMemo(() => {
    if (!selectedNodeId) {
      return {
        upstreamSet: new Set<string>(),
        downstreamSet: new Set<string>(),
        activeNodeSet: new Set<string>(),
        activeEdgeSet: new Set<string>(),
      }
    }

    const up = new Set<string>()
    const down = new Set<string>()
    const activeEdges = new Set<string>()

    // BFS Upstream: Record all active wires and push unvisited ancestors
    const upQueue = [selectedNodeId]
    while (upQueue.length > 0) {
      const curr = upQueue.shift()!
      for (const e of edges) {
        if (e.target === curr) {
          activeEdges.add(`${e.source}->${e.target}`)
          if (!up.has(e.source)) {
            up.add(e.source)
            upQueue.push(e.source)
          }
        }
      }
    }

    // BFS Downstream: Record all active wires and push unvisited descendants
    const downQueue = [selectedNodeId]
    while (downQueue.length > 0) {
      const curr = downQueue.shift()!
      for (const e of edges) {
        if (e.source === curr) {
          activeEdges.add(`${e.source}->${e.target}`)
          if (!down.has(e.target)) {
            down.add(e.target)
            downQueue.push(e.target)
          }
        }
      }
    }

    const activeNodes = new Set<string>([selectedNodeId, ...up, ...down])
    return {
      upstreamSet: up,
      downstreamSet: down,
      activeNodeSet: activeNodes,
      activeEdgeSet: activeEdges,
    }
  }, [selectedNodeId, edges])

  // Group nodes into Medallion 5 stages with Adaptive Sub-Grid packing
  const stageColumns = useMemo(() => {
    const colSources = nodes.filter((n) => n.layer === 'INGESTION')
    const colBronze = nodes.filter((n) => n.layer === 'BRONZE')
    const colQuarantine = nodes.filter((n) => n.layer === 'QUARANTINE')
    const colSilver = nodes.filter((n) => n.layer === 'SILVER')
    const colGold = nodes.filter((n) => n.layer === 'GOLD')

    const rawStages = [
      { id: 'INGESTION', title: '1. NGUỒN NGOẠI SINH', tag: 'SOURCES', color: 'sky', nodes: colSources },
      { id: 'BRONZE', title: '2. BRONZE RAW', tag: 'IMMUTABLE', color: 'amber', nodes: colBronze },
      { id: 'QUARANTINE', title: '3. DEAD LETTER QUEUE', tag: 'DLQ FIREWALL', color: 'rose', nodes: colQuarantine },
      { id: 'SILVER', title: '4. SILVER CURATED', tag: 'ENRICHED', color: 'teal', nodes: colSilver },
      { id: 'GOLD', title: '5. GOLD SERVING', tag: 'ANALYTICS', color: 'purple', nodes: colGold },
    ]

    return rawStages.map((stage) => {
      // Sub-grid triggers when adaptive layout is on AND stage is Silver/Gold or has > 5 tables
      const hasSubgrid = isAdaptiveSubgrid && (stage.nodes.length > 5 || stage.id === 'SILVER' || stage.id === 'GOLD')
      return {
        ...stage,
        subgrid: hasSubgrid,
        spanCols: hasSubgrid ? 2 : 1,
      }
    })
  }, [nodes, isAdaptiveSubgrid])

  const totalGridCols = useMemo(() => {
    return stageColumns.reduce((sum, col) => sum + col.spanCols, 0)
  }, [stageColumns])

  // Selected node metadata object
  const selectedNode = useMemo(() => {
    return nodes.find((n) => n.id === selectedNodeId) || null
  }, [nodes, selectedNodeId])

  // Register physical port sockets on node borders
  const registerPort = useCallback((id: string, el: HTMLElement | null) => {
    if (el) {
      portElementsRef.current.set(id, el)
    } else {
      portElementsRef.current.delete(id)
    }
  }, [])

  // Calculate dynamic SVG wires
  const updateWires = useCallback(() => {
    if (!containerRef.current) return
    const containerRect = containerRef.current.getBoundingClientRect()
    const scale = zoomLevel || 1.0

    const getCoord = (id: string) => {
      const el = portElementsRef.current.get(id)
      if (!el) return null
      const r = el.getBoundingClientRect()
      return {
        x: (r.left + r.width / 2 - containerRect.left) / scale,
        y: (r.top + r.height / 2 - containerRect.top) / scale,
      }
    }

    const computed: ComputedWire[] = []
    for (const e of edges) {
      const p1 = getCoord(`out_${e.source}`)
      const p2 = getCoord(`in_${e.target}`)
      if (p1 && p2) {
        const dx = Math.max(30, (p2.x - p1.x) * 0.48)
        const d = `M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} C ${(p1.x + dx).toFixed(1)} ${p1.y.toFixed(1)}, ${(p2.x - dx).toFixed(1)} ${p2.y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`
        const edgeKey = `${e.source}->${e.target}`
        const isSelectedPath = activeEdgeSet.has(edgeKey)
        const hasSelection = Boolean(selectedNodeId)

        computed.push({
          id: edgeKey,
          source: e.source,
          target: e.target,
          label: e.label || '',
          d,
          isActive: isSelectedPath,
          isDimmed: hasSelection && !isSelectedPath,
        })
      }
    }

    setWires(computed)
  }, [edges, zoomLevel, activeEdgeSet, selectedNodeId])

  useLayoutEffect(() => {
    updateWires()
    if (!containerRef.current) return
    const ro = new ResizeObserver(() => updateWires())
    ro.observe(containerRef.current)
    window.addEventListener('resize', updateWires)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', updateWires)
    }
  }, [updateWires])

  useLayoutEffect(() => {
    updateWires()
  }, [nodeOffsets, updateWires])

  useEffect(() => {
    const t1 = setTimeout(updateWires, 60)
    const t2 = setTimeout(updateWires, 300)
    return () => {
      clearTimeout(t1)
      clearTimeout(t2)
    }
  }, [updateWires, lineageData, isAdaptiveSubgrid])

  // Mouse & Touch dragging listeners
  const handleNodeMouseDown = (e: React.MouseEvent, nodeId: string) => {
    if ((e.target as HTMLElement).closest('button, a, input')) return
    e.preventDefault()

    const current = nodeOffsets[nodeId] || { x: 0, y: 0 }
    dragStateRef.current = {
      nodeId,
      startX: e.clientX,
      startY: e.clientY,
      initialOffset: current,
      hasMoved: false,
    }
    setActiveDragNodeId(nodeId)
  }

  const handleNodeTouchStart = (e: React.TouchEvent, nodeId: string) => {
    if ((e.target as HTMLElement).closest('button, a, input')) return
    if (e.touches.length === 1) {
      const current = nodeOffsets[nodeId] || { x: 0, y: 0 }
      dragStateRef.current = {
        nodeId,
        startX: e.touches[0].clientX,
        startY: e.touches[0].clientY,
        initialOffset: current,
        hasMoved: false,
      }
      setActiveDragNodeId(nodeId)
    }
  }

  useEffect(() => {
    let animId: number | null = null

    const onPointerMove = (clientX: number, clientY: number) => {
      if (!dragStateRef.current) return
      const { nodeId, startX, startY, initialOffset } = dragStateRef.current
      const scale = zoomLevel || 1.0
      const dx = (clientX - startX) / scale
      const dy = (clientY - startY) / scale

      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
        dragStateRef.current.hasMoved = true
        didDragRef.current = true
      }

      if (animId) cancelAnimationFrame(animId)
      animId = requestAnimationFrame(() => {
        setNodeOffsets((prev) => ({
          ...prev,
          [nodeId]: {
            x: Math.round(initialOffset.x + dx),
            y: Math.round(initialOffset.y + dy),
          },
        }))
      })
    }

    const handleMouseMove = (e: MouseEvent) => onPointerMove(e.clientX, e.clientY)
    const handleTouchMove = (e: TouchEvent) => {
      if (e.touches.length === 1 && dragStateRef.current) {
        onPointerMove(e.touches[0].clientX, e.touches[0].clientY)
      }
    }

    const handlePointerUp = () => {
      if (dragStateRef.current) {
        if (dragStateRef.current.hasMoved) {
          didDragRef.current = true
          setTimeout(() => {
            didDragRef.current = false
          }, 120)
        }
        dragStateRef.current = null
        setActiveDragNodeId(null)
      }
    }

    window.addEventListener('mousemove', handleMouseMove)
    window.addEventListener('mouseup', handlePointerUp)
    window.addEventListener('touchmove', handleTouchMove, { passive: true })
    window.addEventListener('touchend', handlePointerUp)
    return () => {
      if (animId) cancelAnimationFrame(animId)
      window.removeEventListener('mousemove', handleMouseMove)
      window.removeEventListener('mouseup', handlePointerUp)
      window.removeEventListener('touchmove', handleTouchMove)
      window.removeEventListener('touchend', handlePointerUp)
    }
  }, [zoomLevel])

  const handleCardClick = (node: LineageNode) => {
    if (didDragRef.current) return
    setSelectedNodeId((prev) => (prev === node.id ? null : node.id))
  }

  const handleResetPositions = () => {
    setNodeOffsets({})
    setTimeout(updateWires, 60)
  }

  // Extract clean physical table name for dictionary inspection
  const getPhysicalTableName = (nodeId: string) => {
    return nodeId.replace(/^(bronze_|silver_|gold_|dlq_)/, '')
  }

  // Generate ordered breadcrumb journey for the selected node (Ingress -> Bronze -> DLQ -> Silver -> Gold)
  const breadcrumbJourney = useMemo(() => {
    if (!selectedNodeId) return []
    const layerRank: Record<string, number> = {
      INGESTION: 1,
      BRONZE: 2,
      QUARANTINE: 3,
      SILVER: 4,
      GOLD: 5,
    }
    const allIds = Array.from(new Set([...Array.from(upstreamSet), selectedNodeId, ...Array.from(downstreamSet)]))
    const list: LineageNode[] = []
    for (const id of allIds) {
      const n = nodes.find((node) => node.id === id)
      if (n) list.push(n)
    }
    return list.sort((a, b) => (layerRank[a.layer] || 0) - (layerRank[b.layer] || 0))
  }, [selectedNodeId, upstreamSet, downstreamSet, nodes])

  return (
    <div className="ops-card p-5 font-sans text-xs space-y-4">
      {/* HEADER & CONTROLS TOOLBAR */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-hairline)] pb-4">
        <div>
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-[var(--accent-emerald)]">
              <Network className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-bold text-[var(--text-primary)] text-sm tracking-tight font-mono">
                  LAKEHOUSE DATA ASSET LINEAGE &amp; PROVENANCE (DAG)
                </h3>
                <span className="px-2 py-0.5 bg-emerald-500/12 text-[var(--accent-emerald)] border border-emerald-500/25 text-[10px] rounded font-semibold font-mono">
                  DATA PROVENANCE ({nodes.length} NODES)
                </span>
                <span className="hidden md:inline-flex items-center gap-1 px-2 py-0.5 bg-[var(--bg-elevated)] text-[var(--text-secondary)] border border-[var(--border-hairline)] text-[10px] rounded font-mono">
                  <Move className="w-2.5 h-2.5 text-[var(--accent-emerald)]" /> KÉO THẢ TỰ DO
                </span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
                Sơ đồ phả hệ truy vết nguồn gốc Lakehouse (gồm `SPEC_19–22`): Nhấp bảng bất kỳ để soi cây gia phả Upstream và Downstream
              </p>
            </div>
          </div>
        </div>

        {/* TOOLBAR CONTROLS */}
        <div className="flex flex-wrap items-center gap-2">
          {/* SEARCH INPUT */}
          <div className="relative w-48 sm:w-56">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-2" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Tìm bảng phả hệ..."
              className="w-full pl-8 pr-2.5 py-1 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] focus:border-emerald-500 rounded-lg text-xs text-[var(--text-primary)] outline-hidden font-mono"
            />
          </div>

          {/* ADAPTIVE SUB-GRID TOGGLE */}
          <button
            onClick={() => setIsAdaptiveSubgrid((prev) => !prev)}
            className={`ops-btn flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono border cursor-pointer ${
              isAdaptiveSubgrid
                ? 'bg-emerald-500/12 text-[var(--accent-emerald)] border-emerald-500/35 font-semibold'
                : 'bg-[var(--bg-canvas)] text-[var(--text-secondary)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]'
            }`}
            title="Bật/Tắt chế độ Adaptive Sub-Grid"
          >
            <Columns className="w-3 h-3" />
            <span>{isAdaptiveSubgrid ? 'LƯỚI ADAPTIVE' : 'CỘT ĐƠN'}</span>
          </button>

          {/* RESET POSITIONS */}
          {Object.keys(nodeOffsets).length > 0 && (
            <button
              onClick={handleResetPositions}
              className="ops-btn flex items-center gap-1 px-2.5 py-1 text-[11px] font-mono bg-emerald-500/12 hover:bg-emerald-500/20 text-[var(--accent-emerald)] border border-emerald-500/30 cursor-pointer"
              title="Khôi phục toàn bộ các thẻ về vị trí mặc định"
            >
              <RotateCcw className="w-3 h-3" />
              <span>RESET LƯỚI</span>
            </button>
          )}

          {/* ZOOM CONTROLS */}
          <div className="flex items-center gap-1 bg-[var(--bg-canvas)] border border-[var(--border-subtle)] p-1 rounded-lg text-[var(--text-secondary)]">
            <button
              onClick={() => setZoomLevel((z) => Math.min(1.6, z + 0.15))}
              className="p-1 hover:bg-[var(--bg-elevated)] rounded text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              title="Phóng to"
            >
              <ZoomIn className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setZoomLevel((z) => Math.max(0.65, z - 0.15))}
              className="p-1 hover:bg-[var(--bg-elevated)] rounded text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              title="Thu nhỏ"
            >
              <ZoomOut className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setZoomLevel(1.0)}
              className="px-1.5 py-0.5 text-[10px] font-mono hover:bg-[var(--bg-elevated)] rounded text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              title="100%"
            >
              {Math.round(zoomLevel * 100)}%
            </button>
          </div>

          <button
            onClick={() => refetch()}
            className="ops-btn p-1.5 bg-[var(--bg-canvas)] hover:bg-[var(--bg-elevated)] border border-[var(--border-subtle)] text-[var(--text-secondary)] cursor-pointer"
            title="Tải lại từ DuckDB"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* DATA PROVENANCE BREADCRUMB BAR (ACTIVE WHEN A NODE IS SELECTED) */}
      {selectedNode && (
        <div className="bg-[var(--bg-canvas)] border border-emerald-500/35 p-3.5 rounded-xl flex flex-col md:flex-row md:items-center justify-between gap-3 shadow-sm">
          <div className="flex items-center gap-2 overflow-x-auto pb-1 md:pb-0">
            <span className="text-[10px] font-mono uppercase text-[var(--accent-emerald)] font-bold tracking-wider shrink-0 flex items-center gap-1.5">
              <GitBranch className="w-3.5 h-3.5" />
              <span>HÀNH TRÌNH PHẢ HỆ (PROVENANCE PATH):</span>
            </span>
            <div className="flex items-center gap-1.5">
              {breadcrumbJourney.map((step, idx) => (
                <React.Fragment key={step.id}>
                  {idx > 0 && <ArrowRight className="w-3 h-3 text-[var(--text-muted)] shrink-0" />}
                  <span
                    onClick={() => setSelectedNodeId(step.id)}
                    className={`cursor-pointer px-2.5 py-0.5 rounded font-mono text-[11px] shrink-0 ${
                      step.id === selectedNodeId
                        ? 'bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 font-bold border border-emerald-500/40'
                        : upstreamSet.has(step.id)
                          ? 'bg-sky-500/12 text-sky-700 dark:text-sky-300 border border-sky-500/25'
                          : 'bg-indigo-500/12 text-indigo-700 dark:text-purple-300 border border-indigo-500/25'
                    }`}
                  >
                    {step.label.split(' ')[0]}
                  </span>
                </React.Fragment>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {onInspectTable && selectedNode.type === 'table' && (
              <button
                onClick={() => onInspectTable(getPhysicalTableName(selectedNode.id))}
                className="ops-btn flex items-center gap-1 px-2.5 py-1 bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-700 dark:text-emerald-300 border border-emerald-500/35 text-[11px] font-mono font-semibold cursor-pointer"
              >
                <Table className="w-3 h-3" />
                <span>MỞ TỪ ĐIỂN CỘT</span>
              </button>
            )}
            <button
              onClick={() => setSelectedNodeId(null)}
              className="ops-btn flex items-center gap-1 px-2 py-1 bg-[var(--bg-elevated)] text-[var(--text-secondary)] border border-[var(--border-subtle)] text-[11px] font-mono cursor-pointer"
            >
              <XCircle className="w-3 h-3 text-[var(--text-muted)]" />
              <span>XEM TOÀN BỘ</span>
            </button>
          </div>
        </div>
      )}

      {/* LINEAGE CANVAS VIEWPORT */}
      <div className="relative bg-[var(--bg-canvas)] border border-[var(--border-subtle)] rounded-xl overflow-x-auto overflow-y-hidden min-h-[580px]">
        <div
          className="transition-transform duration-150 origin-top-left"
          style={{ transform: `scale(${zoomLevel})` }}
        >
          <div
            ref={containerRef}
            style={{
              minWidth: `${Math.max(1520, totalGridCols * 290)}px`,
            }}
            className="p-8 relative min-h-[640px]"
          >
            {/* SVG CONDUIT CONNECTORS */}
            <svg
              className="absolute inset-0 w-full h-full pointer-events-none z-0"
              xmlns="http://www.w3.org/2000/svg"
            >
              <defs>
                <linearGradient id="lineageGradActive" x1="0%" y1="0%" x2="100%" y2="0%">
                  <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.8" />
                  <stop offset="50%" stopColor="#10b981" stopOpacity="0.9" />
                  <stop offset="100%" stopColor="#c084fc" stopOpacity="0.95" />
                </linearGradient>

                <filter id="lineageGlow" x="-50%" y="-50%" width="200%" height="200%">
                  <feGaussianBlur stdDeviation="2.5" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              {/* RENDER DYNAMIC LINEAGE WIRES */}
              {wires.map((wire) => (
                <g key={wire.id} className="transition-opacity duration-300">
                  {/* Layer 1: Base Wire */}
                  <path
                    d={wire.d}
                    fill="none"
                    stroke={wire.isActive ? 'url(#lineageGradActive)' : 'var(--border-hover)'}
                    strokeWidth={wire.isActive ? '2.8' : '1.8'}
                    strokeDasharray={wire.isActive ? 'none' : '5 5'}
                    opacity={wire.isDimmed ? 0.1 : wire.isActive ? 1.0 : 0.35}
                  />

                  {/* Layer 2: Quantum Pulse Packet for active lineage */}
                  {wire.isActive && (
                    <circle r="3.5" fill="#34d399" filter="url(#lineageGlow)" opacity="0.95">
                      <animateMotion path={wire.d} dur="2.2s" repeatCount="indefinite" />
                    </circle>
                  )}
                </g>
              ))}
            </svg>

            {/* 5 MEDALLION STAGES WITH ADAPTIVE SUB-GRID PACKING */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: `repeat(${totalGridCols}, minmax(260px, 1fr))`,
                gap: '2rem',
              }}
              className="relative z-10"
            >
              {stageColumns.map((col) => (
                <div
                  key={col.id}
                  style={{
                    gridColumn: `span ${col.spanCols} / span ${col.spanCols}`,
                  }}
                  className="space-y-4"
                >
                  {/* Column Header on Unified Baseline */}
                  <div className="flex items-center justify-between text-[var(--text-muted)] text-[10px] font-semibold border-b border-[var(--border-hairline)] pb-2.5 font-mono">
                    <span className={`${STAGE_THEME[col.color]?.text || 'text-slate-300'} font-bold`}>
                      {col.title} ({col.nodes.length})
                    </span>
                    <div className="flex items-center gap-1.5">
                      {col.subgrid && (
                        <span className="text-[9px] px-1.5 py-0.2 bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 rounded font-mono font-medium">
                          2 CỘT
                        </span>
                      )}
                      <span
                        className={`text-[9px] px-1.5 py-0.2 ${STAGE_THEME[col.color]?.bg || 'bg-[var(--bg-elevated)]'} ${STAGE_THEME[col.color]?.text || 'text-[var(--text-secondary)]'} border ${STAGE_THEME[col.color]?.border || 'border-[var(--border-subtle)]'} rounded font-semibold`}
                      >
                        {col.tag}
                      </span>
                    </div>
                  </div>

                  {/* Column Table Cards: 2-column subgrid if col.subgrid, else 1-column stack */}
                  <div className={col.subgrid ? "grid grid-cols-2 gap-3" : "space-y-3.5"}>
                    {col.nodes.map((node) => {
                      const isSelected = selectedNodeId === node.id
                      const isUpstream = upstreamSet.has(node.id)
                      const isDownstream = downstreamSet.has(node.id)
                      const isRelated = isSelected || isUpstream || isDownstream
                      const hasSelection = Boolean(selectedNodeId)
                      const isDimmed = hasSelection && !isRelated
                      const offset = nodeOffsets[node.id] || { x: 0, y: 0 }
                      const isDragging = activeDragNodeId === node.id

                      const matchesSearch =
                        !searchTerm ||
                        node.id.toLowerCase().includes(searchTerm.toLowerCase()) ||
                        node.label.toLowerCase().includes(searchTerm.toLowerCase())

                      return (
                        <div
                          key={node.id}
                          style={{
                            transform: `translate3d(${offset.x}px, ${offset.y}px, 0)`,
                            transition: isDragging ? 'none' : 'transform 0.15s cubic-bezier(0.2, 0, 0, 1)',
                            zIndex: isDragging ? 35 : isSelected ? 30 : 10,
                          }}
                          onMouseDown={(e) => handleNodeMouseDown(e, node.id)}
                          onTouchStart={(e) => handleNodeTouchStart(e, node.id)}
                          onClick={() => handleCardClick(node)}
                          className={`relative p-3.5 rounded-xl border select-none cursor-grab active:cursor-grabbing shadow-sm ${
                            isSelected
                              ? 'bg-emerald-500/10 border-emerald-500 ring-2 ring-emerald-500/45 shadow-lg'
                              : isUpstream
                                ? 'bg-sky-500/10 border-sky-500/50 ring-1 ring-sky-500/30'
                                : isDownstream
                                  ? 'bg-indigo-500/10 border-indigo-500/50 ring-1 ring-indigo-500/30'
                                  : 'bg-[var(--bg-surface)] border-[var(--border-subtle)] hover:border-[var(--border-hover)]'
                          } ${isDimmed ? 'opacity-20 grayscale-[60%]' : 'opacity-100'} ${
                            !matchesSearch ? 'opacity-20' : ''
                          }`}
                        >
                          {/* Left Input Port Socket Pin */}
                          {node.layer !== 'INGESTION' && (
                            <div
                              ref={(el) => registerPort(`in_${node.id}`, el)}
                              className={`absolute -left-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 rounded-full bg-[var(--bg-canvas)] border flex items-center justify-center shadow-xs z-20 ${
                                isRelated ? 'border-emerald-400' : 'border-slate-500'
                              }`}
                            >
                              <div className={`w-1.5 h-1.5 rounded-full ${isRelated ? 'bg-emerald-400' : 'bg-slate-400'}`} />
                            </div>
                          )}

                          {/* Card Header */}
                          <div className="flex items-center justify-between gap-1.5">
                            <div className="flex items-center gap-1.5 truncate">
                              <span title="Kéo thả di chuyển"><Move className="w-3 h-3 text-[var(--text-muted)] shrink-0" /></span>
                              <span className="font-semibold text-[var(--text-primary)] font-mono text-[11px] truncate" title={node.label}>
                                {node.id}
                              </span>
                            </div>

                            {/* Lineage Role Badge */}
                            {isSelected ? (
                              <span className="px-1.5 py-0.2 bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 border border-emerald-500/40 rounded text-[9px] font-bold font-mono shrink-0">
                                TARGET
                              </span>
                            ) : isUpstream ? (
                              <span className="px-1.5 py-0.2 bg-sky-500/20 text-sky-700 dark:text-sky-300 border border-sky-500/30 rounded text-[9px] font-bold font-mono shrink-0">
                                UPSTREAM
                              </span>
                            ) : isDownstream ? (
                              <span className="px-1.5 py-0.2 bg-indigo-500/20 text-indigo-700 dark:text-indigo-300 border border-indigo-500/30 rounded text-[9px] font-bold font-mono shrink-0">
                                DOWNSTREAM
                              </span>
                            ) : (
                              <span className="w-2 h-2 rounded-full bg-slate-500 shrink-0" />
                            )}
                          </div>

                          {/* Node Description & Counts */}
                          <div className="text-[11px] text-[var(--text-secondary)] font-mono mt-1.5 truncate" title={node.label}>
                            {node.label}
                          </div>

                          {/* Bottom Action Strip */}
                          <div className="mt-2.5 pt-2 border-t border-[var(--border-hairline)] flex items-center justify-between text-[10px] text-[var(--text-muted)] font-mono">
                            <span className="capitalize">{node.type}</span>
                            <span className="text-[var(--accent-emerald)] hover:underline flex items-center gap-1">
                              <span>Soi gia phả</span>
                              <ArrowRight className="w-2.5 h-2.5" />
                            </span>
                          </div>

                          {/* Right Output Port Socket Pin */}
                          {node.layer !== 'GOLD' && (
                            <div
                              ref={(el) => registerPort(`out_${node.id}`, el)}
                              className={`absolute -right-2 top-1/2 -translate-y-1/2 w-3.5 h-3.5 rounded-full bg-[var(--bg-canvas)] border flex items-center justify-center shadow-xs z-20 ${
                                isRelated ? 'border-emerald-400' : 'border-slate-500'
                              }`}
                            >
                              <div className={`w-1.5 h-1.5 rounded-full ${isRelated ? 'bg-emerald-400' : 'bg-slate-400'}`} />
                            </div>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* FOOTER LEGEND HUD */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[var(--border-hairline)] text-[11px] font-mono text-[var(--text-muted)]">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
            <span>Target Đang Chọn</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-sky-400" />
            <span>Nguồn Gốc (Upstream Lineage)</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-purple-400" />
            <span>Hạ Nguồn Chịu Ảnh Hưởng (Downstream Reach)</span>
          </div>
        </div>
        <div className="text-slate-400 text-[10px]">
          DuckDB Read-Only Cache Invariant • StaleTime 5 Phút • Zero Concurrency Lock
        </div>
      </div>
    </div>
  )
}
