/** @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md */
import { useQuery, keepPreviousData } from '@tanstack/react-query'
import { api } from '../api'
import { queryKeys } from './queryKeys'

export function useNewsFeed(params: {
  symbol?: string
  sentiment?: string
  search?: string
  searchMode?: string
  topic?: string
  limit?: number
  offset?: number
  includeMacro?: boolean
  dateRange?: string
}) {
  return useQuery({
    queryKey: queryKeys.news.feed(params),
    queryFn: () =>
      api.getNews(
        params.symbol,
        params.sentiment,
        params.search,
        params.topic,
        params.limit ?? 24,
        params.offset ?? 0,
        params.includeMacro ?? false,
        params.dateRange,
        params.searchMode
      ),
    placeholderData: keepPreviousData,
  })
}

export function useBreakingNews(limit = 10) {
  return useQuery({
    queryKey: queryKeys.news.breaking(limit),
    queryFn: () => api.getBreakingNews(limit),
    staleTime: 60 * 1000,
    refetchInterval: 120 * 1000,
  })
}

export function useTrendingNews(limit = 8) {
  return useQuery({
    queryKey: queryKeys.news.trending(limit),
    queryFn: () => api.getTrendingNews(limit),
    staleTime: 120 * 1000,
  })
}

export function useTrendingTopics() {
  return useQuery({
    queryKey: queryKeys.news.trendingTopics(),
    queryFn: () => api.getTrendingTopics(),
  })
}

export function useArticleEventStudy(articleId: string | null | undefined, symbol?: string) {
  return useQuery({
    queryKey: queryKeys.news.eventStudyDetail(articleId ?? '', symbol),
    queryFn: () => api.getArticleEventStudy(articleId!, symbol),
    enabled: Boolean(articleId),
    staleTime: 5 * 60 * 1000,
    gcTime: 15 * 60 * 1000,
    throwOnError: false,
  })
}

export function useNewsEventStudySummary(symbol?: string) {
  const normalizedSymbol =
    symbol && symbol !== 'ALL' && symbol !== 'SECTOR' ? symbol : undefined
  return useQuery({
    queryKey: queryKeys.news.eventStudySummary(normalizedSymbol),
    queryFn: () => api.getNewsEventStudySummary(normalizedSymbol),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60 * 1000,
    gcTime: 15 * 60 * 1000,
    throwOnError: false,
  })
}

export function useNewsTaxonomySummary(symbol?: string) {
  const normalizedSymbol =
    symbol && symbol !== 'ALL' && symbol !== 'SECTOR' ? symbol : undefined
  return useQuery({
    queryKey: queryKeys.news.taxonomy(normalizedSymbol),
    queryFn: () => api.getNewsTaxonomySummary(normalizedSymbol),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60 * 1000,
    gcTime: 15 * 60 * 1000,
    throwOnError: false,
  })
}

export function useNewsMlCalibrationSummary(symbol?: string) {
  const normalizedSymbol = symbol && symbol !== 'ALL' ? symbol.trim().toUpperCase() : undefined
  return useQuery({
    queryKey: queryKeys.news.mlCalibrationSummary(normalizedSymbol),
    queryFn: () => api.getNewsMlCalibrationSummary(normalizedSymbol),
    staleTime: 10 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
    throwOnError: false,
  })
}
