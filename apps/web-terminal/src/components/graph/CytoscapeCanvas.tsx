import React, { useEffect, useMemo, useRef, useState } from 'react'
import cytoscape, {
  type Core,
  type ElementDefinition,
  type LayoutOptions,
} from 'cytoscape'
import { Expand, Minimize2, RefreshCw, ScanSearch, ZoomIn, ZoomOut } from 'lucide-react'
import {
  buildCytoscapeStylesheet,
  getKestroGraphColors,
  type KestroThemeMode,
} from './graphAdapter'

export type GraphLayoutMode = 'concentric' | 'cose' | 'circle'

interface HoveredNodeTooltip {
  x: number
  y: number
  label: string
  humanLabel: string
  symbol: string
  position: string
  txCount: number
  banksCount: number
}

interface CytoscapeCanvasProps {
  elements: ElementDefinition[]
  theme: KestroThemeMode
  layoutMode: GraphLayoutMode
  onLayoutModeChange: (mode: GraphLayoutMode) => void
  selectedNodeId: string | null
  onSelectNode: (nodeId: string) => void
  onClearSelection?: () => void
  searchQuery?: string
  lastExpandedNodeId?: string | null
  isLoading?: boolean
}

function getLayoutOptions(mode: GraphLayoutMode, nodeCount: number): LayoutOptions {
  if (mode === 'concentric') {
    return {
      name: 'concentric',
      animate: true,
      animationDuration: 420,
      animationEasing: 'ease-out-cubic',
      padding: 28,
      minNodeSpacing: nodeCount > 120 ? 12 : 24,
      spacingFactor: nodeCount > 120 ? 0.68 : 0.85,
      equidistant: true,
      levelWidth: () => 1,
      concentric: (node: { data: (k: string) => unknown }) =>
        Number(node.data('concentricTier') || 1),
    } as unknown as LayoutOptions
  }

  if (mode === 'circle') {
    return {
      name: 'circle',
      animate: true,
      animationDuration: 420,
      animationEasing: 'ease-out-cubic',
      padding: 28,
      avoidOverlap: true,
    } as unknown as LayoutOptions
  }

  return {
    name: 'cose',
    animate: 'end',
    animationDuration: 420,
    animationEasing: 'ease-out-cubic',
    padding: 28,
    randomize: false,
    nodeRepulsion: () => 13500,
    idealEdgeLength: () => 95,
    nodeOverlap: 20,
    componentSpacing: 44,
    gravity: 0.52,
    numIter: 240,
  } as unknown as LayoutOptions
}

export const CytoscapeCanvas: React.FC<CytoscapeCanvasProps> = ({
  elements,
  theme,
  layoutMode,
  onLayoutModeChange,
  selectedNodeId,
  onSelectNode,
  onClearSelection,
  searchQuery = '',
  lastExpandedNodeId = null,
  isLoading = false,
}) => {
  const wrapperRef = useRef<HTMLDivElement | null>(null)
  const containerRef = useRef<HTMLDivElement | null>(null)
  const cyRef = useRef<Core | null>(null)
  const prevIdsRef = useRef<Set<string>>(new Set())
  const prevLayoutModeRef = useRef<GraphLayoutMode>(layoutMode)

  const onSelectNodeRef = useRef(onSelectNode)
  onSelectNodeRef.current = onSelectNode
  const onClearSelectionRef = useRef(onClearSelection)
  onClearSelectionRef.current = onClearSelection
  const selectedNodeIdRef = useRef(selectedNodeId)
  selectedNodeIdRef.current = selectedNodeId

  const [hoveredTip, setHoveredTip] = useState<HoveredNodeTooltip | null>(null)
  const [isExpandedHeight, setIsExpandedHeight] = useState(false)

  const palette = useMemo(() => getKestroGraphColors(theme), [theme])

  const applyEgoHighlight = (cy: Core, focusId: string | null) => {
    cy.elements().removeClass('highlighted dimmed')
    if (!focusId) return
    const target = cy.getElementById(focusId)
    if (target.empty()) return
    const hood = target.closedNeighborhood()
    cy.elements().difference(hood).addClass('dimmed')
    hood.addClass('highlighted')
  }

  useEffect(() => {
    if (!containerRef.current) return
    const cy = cytoscape({
      container: containerRef.current,
      elements: [],
      style: buildCytoscapeStylesheet(theme),
      minZoom: 0.18,
      maxZoom: 3.5,
      textureOnViewport: true,
      pixelRatio: 'auto',
      motionBlur: false,
    })

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id()
      if (id) {
        onSelectNodeRef.current(String(id))
      }
    })

    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        onClearSelectionRef.current?.()
      }
    })

    cy.on('mouseover', 'node', (evt) => {
      if (containerRef.current) {
        containerRef.current.style.cursor = 'pointer'
      }
      const n = evt.target
      const rp = n.renderedPosition()
      setHoveredTip({
        x: rp.x,
        y: rp.y,
        label: String(n.data('label') || ''),
        humanLabel: String(n.data('humanLabel') || ''),
        symbol: String(n.data('primarySymbol') || ''),
        position: String(n.data('rolePosition') || ''),
        txCount: Number(n.data('txCount') || 0),
        banksCount: Number(n.data('banksConnectedCount') || 1),
      })
      if (!selectedNodeIdRef.current) {
        applyEgoHighlight(cy, String(n.id()))
      }
    })

    cy.on('mouseout', 'node', () => {
      if (containerRef.current) {
        containerRef.current.style.cursor = 'grab'
      }
      setHoveredTip(null)
      if (!selectedNodeIdRef.current) {
        applyEgoHighlight(cy, null)
      }
    })

    cy.on('pan zoom', () => {
      setHoveredTip(null)
    })

    if (containerRef.current) {
      containerRef.current.style.cursor = 'grab'
    }

    cyRef.current = cy

    const observer =
      typeof ResizeObserver !== 'undefined' && wrapperRef.current
        ? new ResizeObserver(() => {
            cy.resize()
          })
        : null
    if (observer && wrapperRef.current) {
      observer.observe(wrapperRef.current)
    }

    return () => {
      observer?.disconnect()
      cy.destroy()
      cyRef.current = null
      prevIdsRef.current = new Set()
    }
  }, [])

  useEffect(() => {
    const cy = cyRef.current
    if (!cy) return
    cy.style(buildCytoscapeStylesheet(theme))
  }, [theme])

  useEffect(() => {
    const cy = cyRef.current
    if (!cy) return

    const nextIds = new Set(elements.map((el) => String(el.data.id)))
    const prevIds = prevIdsRef.current
    const layoutChanged = prevLayoutModeRef.current !== layoutMode
    prevLayoutModeRef.current = layoutMode

    let isIncrementalExpand = false
    if (
      lastExpandedNodeId &&
      !layoutChanged &&
      prevIds.size > 0 &&
      nextIds.size > prevIds.size &&
      cy.getElementById(lastExpandedNodeId).nonempty()
    ) {
      isIncrementalExpand = true
      for (const oldId of prevIds) {
        if (!nextIds.has(oldId)) {
          isIncrementalExpand = false
          break
        }
      }
    }

    if (isIncrementalExpand && lastExpandedNodeId) {
      const anchor = cy.getElementById(lastExpandedNodeId)
      const anchorPos = anchor.position()
      const addedNodes = elements.filter(
        (el) => el.group === 'nodes' && !prevIds.has(String(el.data.id))
      )
      const addedEdges = elements.filter(
        (el) => el.group === 'edges' && !prevIds.has(String(el.data.id))
      )

      cy.batch(() => {
        if (addedNodes.length > 0) {
          cy.add(
            addedNodes.map((n) => ({
              ...n,
              position: { x: anchorPos.x, y: anchorPos.y },
            }))
          )
        }
        if (addedEdges.length > 0) {
          cy.add(addedEdges)
        }
      })

      const total = Math.max(1, addedNodes.length)
      const radius = Math.max(90, Math.min(180, total * 14))
      addedNodes.forEach((n, idx) => {
        const angle = (2 * Math.PI * idx) / total
        const nodeEle = cy.getElementById(String(n.data.id))
        nodeEle.animate(
          {
            position: {
              x: anchorPos.x + radius * Math.cos(angle),
              y: anchorPos.y + radius * Math.sin(angle),
            },
          },
          { duration: 360, easing: 'ease-out-cubic' }
        )
      })

      prevIdsRef.current = nextIds
      applyEgoHighlight(cy, lastExpandedNodeId)
      return
    }

    cy.batch(() => {
      cy.elements().remove()
      if (elements.length > 0) {
        cy.add(elements)
      }
    })
    prevIdsRef.current = nextIds

    if (elements.length > 0) {
      const nodeCount = cy.nodes().length
      cy.layout(getLayoutOptions(layoutMode, nodeCount)).run()
    }

    if (selectedNodeIdRef.current) {
      const sel = cy.getElementById(selectedNodeIdRef.current)
      if (sel.nonempty()) {
        sel.select()
        applyEgoHighlight(cy, selectedNodeIdRef.current)
      }
    }
  }, [elements, layoutMode, lastExpandedNodeId])

  useEffect(() => {
    const cy = cyRef.current
    if (!cy) return
    cy.nodes().unselect()
    if (!selectedNodeId) {
      applyEgoHighlight(cy, null)
      return
    }
    const target = cy.getElementById(selectedNodeId)
    if (target.nonempty()) {
      target.select()
      applyEgoHighlight(cy, selectedNodeId)
    }
  }, [selectedNodeId])

  useEffect(() => {
    const cy = cyRef.current
    if (!cy) return
    const q = searchQuery.trim().toLowerCase()
    cy.nodes().removeClass('search-match')

    if (!q) {
      if (!selectedNodeIdRef.current) {
        applyEgoHighlight(cy, null)
      }
      return
    }

    const matches = cy.nodes().filter((n) => {
      const lbl = String(n.data('label') || '').toLowerCase()
      const sym = String(n.data('primarySymbol') || '').toLowerCase()
      const pos = String(n.data('rolePosition') || '').toLowerCase()
      return lbl.includes(q) || sym.includes(q) || pos.includes(q)
    })

    if (matches.nonempty()) {
      cy.elements().addClass('dimmed')
      const hood = matches.closedNeighborhood()
      hood.removeClass('dimmed').addClass('highlighted')
      matches.addClass('search-match')
      cy.animate({
        fit: { eles: matches, padding: 90 },
        duration: 320,
        easing: 'ease-out-cubic',
      })
    }
  }, [searchQuery])

  const handleZoom = (factor: number) => {
    const cy = cyRef.current
    if (!cy) return
    cy.animate({
      zoom: {
        level: Math.max(0.18, Math.min(3.5, cy.zoom() * factor)),
        renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
      },
      duration: 220,
      easing: 'ease-out-cubic',
    })
  }

  const handleFit = () => {
    const cy = cyRef.current
    if (!cy) return
    cy.animate({
      fit: { eles: cy.elements(), padding: 36 },
      duration: 300,
      easing: 'ease-out-cubic',
    })
  }

  return (
    <div
      ref={wrapperRef}
      className={`relative w-full ${
        isExpandedHeight ? 'h-[76vh] min-h-[600px]' : 'h-[600px]'
      } rounded-[4px] border border-[var(--border-hairline)] overflow-hidden transition-[height] duration-200`}
      style={{
        backgroundColor: palette.canvasBg,
        backgroundImage: `radial-gradient(${palette.dotGridColor} 1px, transparent 1px)`,
        backgroundSize: '20px 20px',
      }}
    >
      <div
        ref={containerRef}
        data-testid="cytoscape-canvas"
        className="w-full h-full"
        aria-label="Bản đồ đồ thị sở hữu và quản trị ngân hàng"
      />

      <div className="absolute top-3 left-3 flex flex-wrap items-center gap-1.5 z-10">
        {(
          [
            { id: 'concentric', label: 'Phân tầng' },
            { id: 'cose', label: 'Cụm lực' },
            { id: 'circle', label: 'Vòng tròn' },
          ] as const
        ).map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => onLayoutModeChange(item.id)}
            className={`px-2.5 py-1 rounded-[3px] text-[11px] font-mono font-semibold border cursor-pointer transition ${
              layoutMode === item.id
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent shadow-sm'
                : 'bg-[var(--bg-surface)]/92 backdrop-blur-sm text-[var(--text-secondary)] border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)]'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="absolute top-3 right-3 flex items-center gap-1 z-10">
        <button
          type="button"
          aria-label="Phóng to đồ thị"
          onClick={() => handleZoom(1.3)}
          className="p-1.5 rounded-[3px] bg-[var(--bg-surface)]/92 backdrop-blur-sm border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer transition"
        >
          <ZoomIn className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Thu nhỏ đồ thị"
          onClick={() => handleZoom(0.76)}
          className="p-1.5 rounded-[3px] bg-[var(--bg-surface)]/92 backdrop-blur-sm border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer transition"
        >
          <ZoomOut className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label="Căn vừa khung hình"
          onClick={handleFit}
          title="Căn vừa khung hình"
          className="p-1.5 rounded-[3px] bg-[var(--bg-surface)]/92 backdrop-blur-sm border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer transition"
        >
          <ScanSearch className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          aria-label={isExpandedHeight ? 'Thu gọn khung đồ thị' : 'Mở rộng khung đồ thị'}
          onClick={() => setIsExpandedHeight((p) => !p)}
          title={isExpandedHeight ? 'Thu gọn chiều cao' : 'Mở rộng chiều cao'}
          className="p-1.5 rounded-[3px] bg-[var(--bg-surface)]/92 backdrop-blur-sm border border-[var(--border-hairline)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer transition"
        >
          {isExpandedHeight ? (
            <Minimize2 className="w-3.5 h-3.5" />
          ) : (
            <Expand className="w-3.5 h-3.5" />
          )}
        </button>
      </div>

      {hoveredTip && (
        <div
          style={{
            left: `${Math.min(Math.max(hoveredTip.x + 14, 12), 520)}px`,
            top: `${Math.max(hoveredTip.y - 12, 48)}px`,
          }}
          className="pointer-events-none absolute z-30 max-w-[260px] px-3 py-2 rounded-[4px] bg-[var(--bg-surface)]/95 backdrop-blur-md border border-[var(--border-subtle)] shadow-lg text-xs"
        >
          <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--accent-tangerine)] font-bold">
            {hoveredTip.humanLabel} • {hoveredTip.symbol}
          </div>
          <div className="font-bold text-[var(--text-primary)] leading-snug mt-0.5">
            {hoveredTip.label}
          </div>
          {hoveredTip.position && (
            <div className="text-[11px] text-[var(--text-secondary)] mt-0.5">
              {hoveredTip.position}
            </div>
          )}
          <div className="flex items-center gap-2 text-[10px] font-mono text-[var(--text-muted)] mt-1">
            {hoveredTip.banksCount > 1 && (
              <span className="text-[var(--warn-amber)] font-semibold">
                Cầu nối {hoveredTip.banksCount} NH
              </span>
            )}
            {hoveredTip.txCount > 0 && (
              <span className="text-[var(--bull-mint)] font-semibold">
                {hoveredTip.txCount} GD nội bộ
              </span>
            )}
            <span>Bấm để xem chi tiết</span>
          </div>
        </div>
      )}

      <div className="absolute bottom-3 left-3 right-3 flex flex-wrap items-center justify-between gap-2 pointer-events-none z-10">
        <div className="flex flex-wrap items-center gap-3 px-2.5 py-1.5 rounded-[3px] bg-[var(--bg-surface)]/92 backdrop-blur-sm border border-[var(--border-hairline)] text-[10px] font-mono text-[var(--text-secondary)]">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: palette.bankNode }} />
            Ngân hàng
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: palette.personNode }} />
            Cá nhân
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: palette.enterpriseNode }} />
            Doanh nghiệp
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rotate-45" style={{ backgroundColor: palette.fundNode }} />
            Quỹ đầu tư
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: palette.regulatorNode }} />
            Nhà nước
          </span>
        </div>

        <div className="hidden md:block px-2 py-1 rounded-[3px] bg-[var(--bg-surface)]/85 border border-[var(--border-hairline)] text-[10px] font-mono text-[var(--text-muted)]">
          Cuộn chuột để thu phóng • Rê chuột soi liên kết • Bấm đỉnh xem hồ sơ
        </div>
      </div>

      {isLoading && (
        <div className="absolute inset-0 flex items-center justify-center bg-black/20 backdrop-blur-[2px] z-20">
          <div className="inline-flex items-center gap-2 px-3.5 py-2 rounded-[4px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] shadow-md text-xs font-mono text-[var(--text-primary)]">
            <RefreshCw className="w-3.5 h-3.5 animate-spin text-[var(--accent-tangerine)]" />
            <span>Đang dựng đồ thị quan hệ...</span>
          </div>
        </div>
      )}
    </div>
  )
}
