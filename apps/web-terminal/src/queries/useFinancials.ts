import { useQuery, keepPreviousData } from '@tanstack/react-query'
import { api, isBankSymbol } from '../api'
import { queryKeys } from './queryKeys'
export { useBankAuditLineage } from './useMarketData'

export function useFinancialRatiosHistory(
  symbol: string,
  periodType: 'QUARTERLY' | 'YEARLY' = 'QUARTERLY',
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.financials.ratios(symbol, periodType),
    queryFn: () => api.getFinancialRatiosHistory(symbol, periodType),
    enabled: isBankSymbol(symbol) && enabled,
    placeholderData: keepPreviousData,
  })
}

export function useFinancialStatementsPivot(
  symbol: string,
  reportType: 'BS' | 'IS' | 'CF' = 'BS',
  periodType: 'YEARLY' | 'QUARTERLY' = 'YEARLY',
  limitPeriods = 8,
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.financials.statements(symbol, reportType, periodType, limitPeriods),
    queryFn: () => api.getFinancialStatementsPivot(symbol, reportType, periodType, limitPeriods),
    enabled: isBankSymbol(symbol) && enabled,
    placeholderData: keepPreviousData,
  })
}

export function useBankFilings(symbol: string, limit = 20, enabled = true) {
  return useQuery({
    queryKey: queryKeys.financials.filings(symbol, limit),
    queryFn: () => api.getBankFilings(symbol, limit),
    enabled: isBankSymbol(symbol) && enabled,
    placeholderData: keepPreviousData,
    throwOnError: false,
  })
}

export function useDividendRanking(enabled = true) {
  return useQuery({
    queryKey: queryKeys.financials.dividendRanking(),
    queryFn: () => api.getDividendRanking(),
    staleTime: 10 * 60 * 1000,
    enabled,
    throwOnError: false,
  })
}

export function useBankDividends(symbol: string) {
  return useQuery({
    queryKey: queryKeys.financials.dividendHistory(symbol),
    queryFn: () => api.getBankDividends(symbol),
    staleTime: 10 * 60 * 1000,
    enabled: isBankSymbol(symbol),
    placeholderData: keepPreviousData,
    throwOnError: false,
  })
}

