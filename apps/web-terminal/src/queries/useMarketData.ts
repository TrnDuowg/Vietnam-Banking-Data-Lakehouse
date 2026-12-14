import { useQuery, keepPreviousData } from '@tanstack/react-query'
import { api, isBankSymbol } from '../api'
import { queryKeys } from './queryKeys'

export function useSectorPulse() {
  return useQuery({
    queryKey: queryKeys.market.sectorPulse(),
    queryFn: () => api.getSectorPulse(),
  })
}

export function useSectorCapHistory(horizon: string) {
  return useQuery({
    queryKey: ['market', 'sector-cap-history', horizon] as const,
    queryFn: () => api.getSectorCapHistory(horizon),
    placeholderData: keepPreviousData,
  })
}

export function useLeaderboard(segment?: string, search?: string, options?: { throwOnError?: boolean }) {
  return useQuery({
    queryKey: queryKeys.market.leaderboard(segment, search),
    queryFn: () => api.getLeaderboard(segment, search),
    placeholderData: keepPreviousData,
    throwOnError: options?.throwOnError,
  })
}

export function useMovers() {
  return useQuery({
    queryKey: queryKeys.market.movers(),
    queryFn: () => api.getMovers(),
  })
}

export function useHistoricalPerformance(symbols: string[], startDate: string) {
  return useQuery({
    queryKey: queryKeys.market.history(symbols, startDate),
    queryFn: () => api.getHistoricalPerformance(symbols, startDate),
    enabled: symbols.length > 0,
    placeholderData: keepPreviousData,
  })
}

export function useTechnicalBars(symbol: string, timeframe = '1D', limit = 500) {
  return useQuery({
    queryKey: queryKeys.market.technicalBars(symbol, timeframe, limit),
    queryFn: () => api.getTechnicalBars(symbol, timeframe, limit),
    enabled: isBankSymbol(symbol),
    placeholderData: keepPreviousData,
  })
}

export function useBankProfile(symbol: string) {
  return useQuery({
    queryKey: queryKeys.market.profile(symbol),
    queryFn: () => api.getBankProfile(symbol),
    enabled: isBankSymbol(symbol),
  })
}

export function useQuantFactors(symbol: string) {
  return useQuery({
    queryKey: queryKeys.market.quantFactors(symbol),
    queryFn: () => api.getQuantFactors(symbol),
    enabled: isBankSymbol(symbol),
  })
}

export function useMarketBenchmarks() {
  return useQuery({
    queryKey: queryKeys.market.benchmarks(),
    queryFn: () => api.getMarketBenchmarks(),
    staleTime: 10 * 60 * 1000,
  })
}

export function useMacroKpis(options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: queryKeys.macro.kpis(),
    queryFn: () => api.getMacroKpis(),
    enabled: options?.enabled ?? true,
    staleTime: 5 * 60 * 1000,
  })
}

export function useMacroIndicators(limit = 30) {
  return useQuery({
    queryKey: queryKeys.macro.indicators(limit),
    queryFn: () => api.getMacroIndicators(limit),
    staleTime: 5 * 60 * 1000,
  })
}

export function useBankAuditLineage(symbol: string, enabled = true) {
  return useQuery({
    queryKey: queryKeys.financials.auditLineage(symbol),
    queryFn: ({ signal }) => api.getBankAuditLineage(symbol, signal),
    enabled: isBankSymbol(symbol) && enabled,
    staleTime: 10 * 60 * 1000,
  })
}

