import { describe, it, expect, beforeEach } from 'vitest'
import { useCockpitFilterStore } from '../useCockpitFilterStore'

describe('useCockpitFilterStore - Global Slicers & Drill-through Engine', () => {
  beforeEach(() => {
    useCockpitFilterStore.getState().resetAllFilters()
    useCockpitFilterStore.getState().clearDrillThrough()
    useCockpitFilterStore.getState().setComparisonSymbols(['VCB', 'TCB', 'BID'])
  })

  it('initializes with default ALL slicers and presets', () => {
    const state = useCockpitFilterStore.getState()
    expect(state.selectedExchange).toBe('ALL')
    expect(state.selectedSegment).toBe('ALL')
    expect(state.selectedValuationBucket).toBe('ALL')
    expect(state.selectedRoeBucket).toBe('ALL')
    expect(state.selectedQuadrant).toBe('ALL')
    expect(state.comparisonSymbols).toEqual(['VCB', 'TCB', 'BID'])
    expect(state.drillThroughContext).toBeNull()
  })

  it('updates slicers and resets cleanly', () => {
    const store = useCockpitFilterStore.getState()
    store.setExchange('HOSE')
    store.setSegment('BIG4')
    store.setValuationBucket('UNDERVALUED')
    store.setRoeBucket('HIGH')
    store.setQuadrant('Q1')

    let state = useCockpitFilterStore.getState()
    expect(state.selectedExchange).toBe('HOSE')
    expect(state.selectedSegment).toBe('BIG4')
    expect(state.selectedValuationBucket).toBe('UNDERVALUED')
    expect(state.selectedRoeBucket).toBe('HIGH')
    expect(state.selectedQuadrant).toBe('Q1')

    store.resetAllFilters()
    state = useCockpitFilterStore.getState()
    expect(state.selectedExchange).toBe('ALL')
    expect(state.selectedSegment).toBe('ALL')
    expect(state.selectedQuadrant).toBe('ALL')
  })

  it('manages comparison symbols with maximum limit of 5', () => {
    const store = useCockpitFilterStore.getState()
    store.addComparisonSymbol('MBB')
    store.addComparisonSymbol('ACB')
    store.addComparisonSymbol('CTG') // Should be ignored because max is 5

    const state = useCockpitFilterStore.getState()
    expect(state.comparisonSymbols.length).toBe(5)
    expect(state.comparisonSymbols).toContain('MBB')
    expect(state.comparisonSymbols).toContain('ACB')
    expect(state.comparisonSymbols).not.toContain('CTG')

    // Toggle off ACB
    store.toggleComparisonSymbol('ACB')
    expect(useCockpitFilterStore.getState().comparisonSymbols).not.toContain('ACB')
  })

  it('handles drill-through context and clear correctly', () => {
    const store = useCockpitFilterStore.getState()
    store.triggerDrillThrough('CTG', 'overview')

    let state = useCockpitFilterStore.getState()
    expect(state.drillThroughContext).not.toBeNull()
    expect(state.drillThroughContext?.symbol).toBe('CTG')
    expect(state.drillThroughContext?.sourceTab).toBe('overview')

    store.clearDrillThrough()
    state = useCockpitFilterStore.getState()
    expect(state.drillThroughContext).toBeNull()
  })
})
