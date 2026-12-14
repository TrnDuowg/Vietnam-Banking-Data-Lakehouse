import { useQuery, useMutation, keepPreviousData } from '@tanstack/react-query'
import { api, isBankSymbol, type TaStudioEvaluateRequest } from '../api'
import { queryKeys } from './queryKeys'

export function useTaRegistry() {
  return useQuery({
    queryKey: queryKeys.taLab.registry(),
    queryFn: ({ signal }) => api.taLab.getRegistry(signal),
    staleTime: 60 * 60 * 1000,
  })
}

export function useTaScorecard(
  symbol: string,
  timeframe = '1D',
  horizon = 5,
  regime = 'ALL',
  schoolId?: string
) {
  const cleanSchool = schoolId && schoolId !== 'ALL' ? schoolId : undefined
  return useQuery({
    queryKey: queryKeys.taLab.scorecard(symbol, timeframe, horizon, regime, cleanSchool),
    queryFn: ({ signal }) =>
      api.taLab.getScorecard(
        symbol,
        { timeframe, horizon, regime, schoolId: cleanSchool },
        signal
      ),
    enabled: isBankSymbol(symbol),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60 * 1000,
  })
}

export function useTaCompare(
  symbol: string,
  timeframe = '1D',
  horizon = 5,
  modelA = 'MA_SMA_CROSS',
  modelB = 'TREND_MACD_SIGNAL',
  enabled = true
) {
  return useQuery({
    queryKey: queryKeys.taLab.compare(symbol, timeframe, horizon, modelA, modelB),
    queryFn: ({ signal }) =>
      api.taLab.getCompare({ symbol, timeframe, horizon, modelA, modelB }, signal),
    enabled: enabled && isBankSymbol(symbol) && Boolean(modelA) && Boolean(modelB),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60 * 1000,
  })
}

export function useTaCrossStock(timeframe = '1D', leader?: string, enabled = true) {
  const cleanLeader = leader && leader !== 'ALL' ? leader : undefined
  return useQuery({
    queryKey: queryKeys.taLab.crossStock(timeframe, cleanLeader),
    queryFn: ({ signal }) => api.taLab.getCrossStock(timeframe, cleanLeader, signal),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60 * 1000,
  })
}

export function useTaFormulaEvaluate() {
  return useMutation({
    mutationFn: (payload: TaStudioEvaluateRequest) => api.taLab.evaluateFormula(payload),
  })
}

export function useTaForecast(
  symbol: string,
  timeframe = '1D',
  horizon = 5,
  modelId = 'ENSEMBLE_QUANTILE',
  enabled = true
) {
  const effectiveTf = timeframe === '1W' ? '1W' : '1D'
  return useQuery({
    queryKey: queryKeys.taLab.forecast(symbol, effectiveTf, horizon, modelId),
    queryFn: ({ signal }) =>
      api.taLab.getForecast(symbol, { timeframe: effectiveTf, horizon, modelId }, signal),
    enabled: enabled && isBankSymbol(symbol),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60 * 1000,
  })
}
