import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { opsApi } from '../api/opsApi'
import { useAuthStore } from '../stores/authStore'
import { DataPipelineNodeDrawer } from './DataPipelineNodeDrawer'
import {
  buildPipelineTopology,
  type FlowPipelineStream,
} from './pipeline-flow/pipelineTopologyModel'
import { PipelineNodeCard } from './pipeline-flow/PipelineNodeCard'
import { PipelineSvgOverlay, type ComputedWirePath } from './pipeline-flow/PipelineSvgOverlay'
import { PipelineToolbar } from './pipeline-flow/PipelineToolbar'
import type { CatalogDictionaryColumn, PipelineTelemetryResponse, PipelineTopologyNodeMetadata } from '../api/types'

export type { FlowPipelineStream }

interface DataPipelineFlowProps {
  telemetry?: PipelineTelemetryResponse
}

export const DataPipelineFlow: React.FC<DataPipelineFlowProps> = ({ telemetry: propTelemetry }) => {
  const queryClient = useQueryClient()
  const { hasAnyRole } = useAuthStore()
  const canViewAuditStats = hasAnyRole(['ROLE_ADMIN', 'ROLE_AUDITOR'])

  const [selectedStream, setSelectedStream] = useState<FlowPipelineStream>('ALL')
  const [tracedNodeId, setTracedNodeId] = useState<string | null>(null)
  const [activeNode, setActiveNode] = useState<PipelineTopologyNodeMetadata | null>(null)
  const [isDrawerOpen, setIsDrawerOpen] = useState(false)
  const [zoomLevel, setZoomLevel] = useState<number>(1.0)
  const [nodeOffsets, setNodeOffsets] = useState<Record<string, { x: number; y: number }>>({})
  const [activeDragNodeId, setActiveDragNodeId] = useState<string | null>(null)
  const [wires, setWires] = useState<ComputedWirePath[]>([])

  const containerRef = useRef<HTMLDivElement>(null)
  const portElementsRef = useRef<Map<string, HTMLElement>>(new Map())
  const dragStateRef = useRef<{
    nodeId: string
    startX: number
    startY: number
    initialOffset: { x: number; y: number }
    hasMoved: boolean
  } | null>(null)
  const didDragRef = useRef(false)

  const { data: fetchedTelemetry } = useQuery({
    queryKey: ['ops', 'pipeline', 'telemetry'],
    queryFn: opsApi.getPipelineTelemetry,
    refetchInterval: () =>
      typeof document !== 'undefined' && document.visibilityState === 'hidden' ? false : 15000,
    enabled: !propTelemetry,
  })

  // Guard strictly by RBAC so Data Engineer / Viewer never triggers 403 storms
  const { data: auditStats } = useQuery({
    queryKey: ['ops', 'audit', 'stats'],
    queryFn: opsApi.getAuditStats,
    enabled: canViewAuditStats,
    refetchInterval: () =>
      typeof document !== 'undefined' && document.visibilityState === 'hidden' ? false : 30000,
  })

  const { data: catalogOverview } = useQuery({
    queryKey: ['ops', 'catalog', 'overview'],
    queryFn: opsApi.getCatalogOverview,
    staleTime: 5 * 60 * 1000,
    gcTime: 10 * 60 * 1000,
  })

  const telemetry = propTelemetry || fetchedTelemetry

  const topology = useMemo(
    () => buildPipelineTopology(telemetry, catalogOverview),
    [telemetry, catalogOverview]
  )

  const activeTraceEdges = useMemo(() => {
    if (!tracedNodeId) return new Set<string>()
    return new Set(
      topology.edges
        .filter((e) => e.fromNode === tracedNodeId || e.toNode === tracedNodeId)
        .map((e) => e.id)
    )
  }, [tracedNodeId, topology.edges])

  const registerPort = useCallback((id: string, el: HTMLElement | null) => {
    if (el) {
      portElementsRef.current.set(id, el)
    } else {
      portElementsRef.current.delete(id)
    }
  }, [])

  const updatePaths = useCallback(() => {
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

    const nextWires: ComputedWirePath[] = []
    for (const edge of topology.edges) {
      const p1 = getCoord(edge.fromPort)
      const p2 = getCoord(edge.toPort)
      if (!p1 || !p2) continue

      const dx = Math.max(28, (p2.x - p1.x) * 0.48)
      const d = `M ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} C ${(p1.x + dx).toFixed(1)} ${p1.y.toFixed(1)}, ${(p2.x - dx).toFixed(1)} ${p2.y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`
      const streamMatch =
        selectedStream === 'ALL' || edge.stream === 'MULTI' || edge.stream === selectedStream
      const traceMatch = !tracedNodeId || activeTraceEdges.has(edge.id)

      nextWires.push({
        id: edge.id,
        d,
        variant: edge.variant,
        duration: edge.duration,
        isHighlighted: Boolean(tracedNodeId && activeTraceEdges.has(edge.id)),
        isDimmed: !streamMatch || !traceMatch,
      })
    }
    setWires(nextWires)
  }, [zoomLevel, topology.edges, selectedStream, tracedNodeId, activeTraceEdges])

  useLayoutEffect(() => {
    updatePaths()
  }, [updatePaths, nodeOffsets])

  useEffect(() => {
    const el = containerRef.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => updatePaths())
    ro.observe(el)
    window.addEventListener('resize', updatePaths)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', updatePaths)
    }
  }, [updatePaths])

  useEffect(() => {
    const onMove = (clientX: number, clientY: number) => {
      if (!dragStateRef.current) return
      const { nodeId, startX, startY, initialOffset } = dragStateRef.current
      const scale = zoomLevel || 1.0
      const dx = (clientX - startX) / scale
      const dy = (clientY - startY) / scale
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
        dragStateRef.current.hasMoved = true
        didDragRef.current = true
      }
      setNodeOffsets((prev) => ({
        ...prev,
        [nodeId]: { x: Math.round(initialOffset.x + dx), y: Math.round(initialOffset.y + dy) },
      }))
    }
    const handleMouseMove = (e: MouseEvent) => onMove(e.clientX, e.clientY)
    const handleTouchMove = (e: TouchEvent) => {
      if (e.touches.length === 1) onMove(e.touches[0].clientX, e.touches[0].clientY)
    }
    const handleUp = () => {
      if (dragStateRef.current) {
        if (dragStateRef.current.hasMoved) {
          setTimeout(() => {
            didDragRef.current = false
          }, 120)
        }
        dragStateRef.current = null
        setActiveDragNodeId(null)
      }
    }
    window.addEventListener('mousemove', handleMouseMove)
    window.addEventListener('mouseup', handleUp)
    window.addEventListener('touchmove', handleTouchMove, { passive: true })
    window.addEventListener('touchend', handleUp)
    return () => {
      window.removeEventListener('mousemove', handleMouseMove)
      window.removeEventListener('mouseup', handleUp)
      window.removeEventListener('touchmove', handleTouchMove)
      window.removeEventListener('touchend', handleUp)
    }
  }, [zoomLevel])

  const handleNodeHover = useCallback(
    (tableName?: string) => {
      if (!tableName) return
      queryClient.prefetchQuery({
        queryKey: ['ops', 'catalog', 'dictionary', tableName],
        queryFn: () => opsApi.getCatalogDictionary(tableName),
        staleTime: 5 * 60 * 1000,
        gcTime: 10 * 60 * 1000,
      })
    },
    [queryClient]
  )

  const handleOpenDrawer = useCallback(
    (node: PipelineTopologyNodeMetadata) => {
      const nextNode = { ...node }
      if (nextNode.targetTable) {
        const cachedDict = queryClient.getQueryData<{ columns?: CatalogDictionaryColumn[] }>([
          'ops',
          'catalog',
          'dictionary',
          nextNode.targetTable,
        ])
        if (cachedDict?.columns) {
          nextNode.keyColumns = cachedDict.columns.slice(0, 6).map((c) => ({
            name: c.column_name,
            type: c.data_type,
            isNullable: c.is_nullable,
          }))
        }
      }
      setActiveNode(nextNode)
      setIsDrawerOpen(true)
    },
    [queryClient]
  )

  const handleCardClick = useCallback((node: PipelineTopologyNodeMetadata) => {
    if (didDragRef.current) return
    setTracedNodeId((prev) => (prev === node.nodeId ? null : node.nodeId))
  }, [])

  const handleMouseDown = useCallback(
    (e: React.MouseEvent, nodeId: string) => {
      if ((e.target as HTMLElement).closest('button, a, input')) return
      e.preventDefault()
      dragStateRef.current = {
        nodeId,
        startX: e.clientX,
        startY: e.clientY,
        initialOffset: nodeOffsets[nodeId] || { x: 0, y: 0 },
        hasMoved: false,
      }
      setActiveDragNodeId(nodeId)
    },
    [nodeOffsets]
  )

  const handleTouchStart = useCallback(
    (e: React.TouchEvent, nodeId: string) => {
      if (e.touches.length !== 1 || (e.target as HTMLElement).closest('button, a, input')) return
      const touch = e.touches[0]
      dragStateRef.current = {
        nodeId,
        startX: touch.clientX,
        startY: touch.clientY,
        initialOffset: nodeOffsets[nodeId] || { x: 0, y: 0 },
        hasMoved: false,
      }
      setActiveDragNodeId(nodeId)
    },
    [nodeOffsets]
  )

  const columns: (1 | 2 | 3 | 4 | 5)[] = [1, 2, 3, 4, 5]
  const columnTitles: Record<1 | 2 | 3 | 4 | 5, string> = {
    1: '1. Nguồn Ngoại Sinh',
    2: '2. Bronze Bất Biến',
    3: '3. DQ Gates Firewall',
    4: '4. Silver & Quarantine',
    5: '5. Gold & Quant ML',
  }

  return (
    <div className="ops-card p-4 space-y-4">
      <PipelineToolbar
        selectedStream={selectedStream}
        onSelectStream={setSelectedStream}
        zoomLevel={zoomLevel}
        onZoomIn={() => setZoomLevel((z) => Math.min(1.45, +(z + 0.15).toFixed(2)))}
        onZoomOut={() => setZoomLevel((z) => Math.max(0.7, +(z - 0.15).toFixed(2)))}
        onResetLayout={() => setNodeOffsets({})}
        totalThroughput={topology.totalThroughput}
        writerBusy={telemetry?.writer_busy}
        liveLatencyMs={auditStats?.average_latency_ms}
        hasMovedNodes={Object.keys(nodeOffsets).length > 0}
      />

      <div className="overflow-x-auto pb-2">
        <div
          ref={containerRef}
          style={{
            transform: `scale(${zoomLevel})`,
            transformOrigin: 'top left',
            minWidth: '1080px',
          }}
          className="relative grid grid-cols-5 gap-6 py-2 px-1"
        >
          <PipelineSvgOverlay wires={wires} />

          {columns.map((col) => {
            const colNodes = topology.nodes.filter((n) => n.column === col)
            return (
              <div key={col} className="relative z-10 flex flex-col gap-3.5">
                <div className="text-[11px] font-mono font-bold uppercase tracking-wider text-[var(--text-muted)] px-1">
                  {columnTitles[col]}
                </div>
                {colNodes.map((spec) => {
                  const streamMatch =
                    selectedStream === 'ALL' || spec.stream === 'MULTI' || spec.stream === selectedStream
                  const traceRelated =
                    !tracedNodeId ||
                    spec.nodeId === tracedNodeId ||
                    topology.edges.some(
                      (e) =>
                        (e.fromNode === tracedNodeId && e.toNode === spec.nodeId) ||
                        (e.toNode === tracedNodeId && e.fromNode === spec.nodeId)
                    )
                  return (
                    <PipelineNodeCard
                      key={spec.nodeId}
                      spec={spec}
                      offset={nodeOffsets[spec.nodeId] || { x: 0, y: 0 }}
                      isDimmed={!streamMatch || !traceRelated}
                      isHighlighted={tracedNodeId === spec.nodeId}
                      isDragging={activeDragNodeId === spec.nodeId}
                      hasLiveTelemetry={topology.hasLiveTelemetry}
                      registerPort={registerPort}
                      onMouseDown={handleMouseDown}
                      onTouchStart={handleTouchStart}
                      onClick={handleCardClick}
                      onDoubleClick={handleOpenDrawer}
                      onHover={handleNodeHover}
                    />
                  )
                })}
              </div>
            )
          })}
        </div>
      </div>

      <DataPipelineNodeDrawer
        isOpen={isDrawerOpen}
        onClose={() => setIsDrawerOpen(false)}
        selectedNode={activeNode}
      />
    </div>
  )
}
