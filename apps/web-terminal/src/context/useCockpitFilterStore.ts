import { create } from 'zustand'

export type ExchangeFilter = 'ALL' | 'HOSE' | 'HNX' | 'UPCOM'
export type SegmentFilter = 'ALL' | 'BIG4' | 'TOP_PRIVATE' | 'MID_SMALL'
export type ValuationFilter = 'ALL' | 'UNDERVALUED' | 'FAIR' | 'EXPENSIVE'
export type RoeFilter = 'ALL' | 'HIGH' | 'MID' | 'LOW'
export type QuadrantFilter = 'ALL' | 'Q1' | 'Q2' | 'Q3' | 'Q4'

export interface DrillThroughContext {
  sourceTab: string
  symbol: string
  timestamp: number
}

function getInitialParams() {
  if (typeof window === 'undefined') return {}
  try {
    const params = new URLSearchParams(window.location.search)
    return {
      exchange: (params.get('exchange') as ExchangeFilter) || undefined,
      segment: (params.get('segment') as SegmentFilter) || undefined,
      valuation: (params.get('val') as ValuationFilter) || undefined,
      roe: (params.get('roe') as RoeFilter) || undefined,
      quadrant: (params.get('quadrant') as QuadrantFilter) || undefined,
      search: params.get('q') || undefined,
      sym: params.get('sym') || undefined,
    }
  } catch {
    return {}
  }
}

function syncUrl(paramKey: string, val: string | null) {
  if (typeof window === 'undefined') return
  try {
    const url = new URL(window.location.href)
    if (!val || val === 'ALL' || val === '') {
      url.searchParams.delete(paramKey)
    } else {
      url.searchParams.set(paramKey, val)
    }
    window.history.replaceState({}, '', url.toString())
  } catch {
    // Non-browser or sandbox environment safety
  }
}

interface CockpitFilterState {
  // Slicers
  selectedExchange: ExchangeFilter
  selectedSegment: SegmentFilter
  selectedValuationBucket: ValuationFilter
  selectedRoeBucket: RoeFilter
  selectedQuadrant: QuadrantFilter
  searchQuery: string

  // Selection & Peer Comparison
  highlightedSymbol: string | null
  comparisonSymbols: string[]

  // Drill-through & Navigation History
  drillThroughContext: DrillThroughContext | null

  // Slicer Actions
  setExchange: (ex: ExchangeFilter) => void
  setSegment: (seg: SegmentFilter) => void
  setValuationBucket: (val: ValuationFilter) => void
  setRoeBucket: (roe: RoeFilter) => void
  setQuadrant: (quadrant: QuadrantFilter) => void
  setSearchQuery: (q: string) => void
  resetAllFilters: () => void

  // Comparison Actions
  setHighlightedSymbol: (sym: string | null) => void
  setComparisonSymbols: (symbols: string[]) => void
  addComparisonSymbol: (sym: string) => void
  removeComparisonSymbol: (sym: string) => void
  toggleComparisonSymbol: (sym: string) => void

  // Drill-through Actions
  triggerDrillThrough: (symbol: string, sourceTab: string) => void
  clearDrillThrough: () => void
}

const initialUrl = getInitialParams()

export const useCockpitFilterStore = create<CockpitFilterState>((set) => ({
  selectedExchange: initialUrl.exchange || 'ALL',
  selectedSegment: initialUrl.segment || 'ALL',
  selectedValuationBucket: initialUrl.valuation || 'ALL',
  selectedRoeBucket: initialUrl.roe || 'ALL',
  selectedQuadrant: initialUrl.quadrant || 'ALL',
  searchQuery: initialUrl.search || '',

  highlightedSymbol: initialUrl.sym || null,
  comparisonSymbols: ['VCB', 'TCB', 'BID'],

  drillThroughContext: null,

  setExchange: (selectedExchange) => {
    syncUrl('exchange', selectedExchange)
    set({ selectedExchange })
  },
  setSegment: (selectedSegment) => {
    syncUrl('segment', selectedSegment)
    set({ selectedSegment })
  },
  setValuationBucket: (selectedValuationBucket) => {
    syncUrl('val', selectedValuationBucket)
    set({ selectedValuationBucket })
  },
  setRoeBucket: (selectedRoeBucket) => {
    syncUrl('roe', selectedRoeBucket)
    set({ selectedRoeBucket })
  },
  setQuadrant: (selectedQuadrant) => {
    syncUrl('quadrant', selectedQuadrant)
    set({ selectedQuadrant })
  },
  setSearchQuery: (searchQuery) => {
    syncUrl('q', searchQuery)
    set({ searchQuery })
  },

  resetAllFilters: () => {
    syncUrl('exchange', null)
    syncUrl('segment', null)
    syncUrl('val', null)
    syncUrl('roe', null)
    syncUrl('quadrant', null)
    syncUrl('q', null)
    syncUrl('sym', null)
    set({
      selectedExchange: 'ALL',
      selectedSegment: 'ALL',
      selectedValuationBucket: 'ALL',
      selectedRoeBucket: 'ALL',
      selectedQuadrant: 'ALL',
      searchQuery: '',
      highlightedSymbol: null,
    })
  },

  // Transient cross-visual hover highlight (isolated from URL query history)
  setHighlightedSymbol: (highlightedSymbol) => {
    set({ highlightedSymbol })
  },
  setComparisonSymbols: (comparisonSymbols) =>
    set({ comparisonSymbols: comparisonSymbols.slice(0, 5) }),

  addComparisonSymbol: (sym) =>
    set((state) => {
      const upper = sym.toUpperCase()
      if (state.comparisonSymbols.includes(upper) || state.comparisonSymbols.length >= 5) {
        return state
      }
      return { comparisonSymbols: [...state.comparisonSymbols, upper] }
    }),

  removeComparisonSymbol: (sym) =>
    set((state) => ({
      comparisonSymbols: state.comparisonSymbols.filter((s) => s !== sym.toUpperCase()),
    })),

  toggleComparisonSymbol: (sym) =>
    set((state) => {
      const upper = sym.toUpperCase()
      if (state.comparisonSymbols.includes(upper)) {
        if (state.comparisonSymbols.length <= 1) return state
        return { comparisonSymbols: state.comparisonSymbols.filter((s) => s !== upper) }
      }
      if (state.comparisonSymbols.length >= 5) return state
      return { comparisonSymbols: [...state.comparisonSymbols, upper] }
    }),

  triggerDrillThrough: (symbol, sourceTab) => {
    const symUpper = symbol.toUpperCase()
    syncUrl('sym', symUpper)
    set({
      drillThroughContext: {
        sourceTab,
        symbol: symUpper,
        timestamp: Date.now(),
      },
      highlightedSymbol: symUpper,
    })
  },

  clearDrillThrough: () => set({ drillThroughContext: null }),
}))

// Synchronize store with browser Back / Forward buttons
if (typeof window !== 'undefined') {
  window.addEventListener('popstate', () => {
    const params = getInitialParams()
    useCockpitFilterStore.setState({
      selectedExchange: params.exchange || 'ALL',
      selectedSegment: params.segment || 'ALL',
      selectedValuationBucket: params.valuation || 'ALL',
      selectedRoeBucket: params.roe || 'ALL',
      selectedQuadrant: params.quadrant || 'ALL',
      searchQuery: params.search || '',
      highlightedSymbol: params.sym || null,
    })
  })
}
