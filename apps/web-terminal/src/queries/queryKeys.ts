/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Type-Safe Query Key Factory for TanStack Query v5
 * Follows enterprise conventions: domain -> scope -> params
 */

const normSym = (s: string) => s.trim().toUpperCase()
const normSyms = (syms: string[]) => [...new Set(syms.map(normSym))].sort()

export const queryKeys = {
  market: {
    all: ['market'] as const,
    sectorPulse: () => [...queryKeys.market.all, 'sector-pulse'] as const,
    leaderboard: (segment?: string, search?: string) =>
      [...queryKeys.market.all, 'leaderboard', { segment: (segment || 'ALL').trim().toUpperCase(), search: (search || '').trim() }] as const,
    movers: () => [...queryKeys.market.all, 'movers'] as const,
    history: (symbols: string[], startDate: string) =>
      [...queryKeys.market.all, 'history', { symbols: normSyms(symbols), startDate }] as const,
    drawdown: (symbols: string[], startDate: string) =>
      [...queryKeys.market.all, 'drawdown', { symbols: normSyms(symbols), startDate }] as const,
    correlationMatrix: (symbols: string[], startDate: string) =>
      [...queryKeys.market.all, 'correlation-matrix', { symbols: symbols.length >= 2 ? normSyms(symbols) : ['ALL'], startDate }] as const,
    technicalBars: (symbol: string, timeframe: string, limit: number) =>
      [...queryKeys.market.all, 'bars', normSym(symbol), { timeframe: timeframe.trim().toUpperCase(), limit }] as const,
    profile: (symbol: string) =>
      [...queryKeys.market.all, 'profile', normSym(symbol)] as const,
    quantFactors: (symbol: string) =>
      [...queryKeys.market.all, 'quant-factors', normSym(symbol)] as const,
    benchmarks: () =>
      [...queryKeys.market.all, 'benchmarks'] as const,
  },
  macro: {
    all: ['macro'] as const,
    kpis: () => [...queryKeys.macro.all, 'kpis'] as const,
    indicators: (limit = 30) => [...queryKeys.macro.all, 'indicators', { limit }] as const,
  },
  financials: {
    all: ['financials'] as const,
    ratios: (symbol: string, periodType: string) =>
      [...queryKeys.financials.all, 'ratios', normSym(symbol), periodType] as const,
    statements: (symbol: string, reportType: string, periodType: string, limitPeriods: number) =>
      [...queryKeys.financials.all, 'statements', normSym(symbol), { reportType, periodType, limitPeriods }] as const,
    valuationBand: (symbol: string) =>
      [...queryKeys.financials.all, 'valuation-band', normSym(symbol)] as const,
    incomeBreakdown: (symbol: string) =>
      [...queryKeys.financials.all, 'income-breakdown', normSym(symbol)] as const,
    filings: (symbol: string, limit: number) =>
      [...queryKeys.financials.all, 'filings', normSym(symbol), limit] as const,
    auditLineage: (symbol: string) =>
      [...queryKeys.financials.all, 'audit-lineage', normSym(symbol)] as const,
    dividendRanking: () =>
      [...queryKeys.financials.all, 'dividends', 'ranking'] as const,
    dividendHistory: (symbol: string) =>
      [...queryKeys.financials.all, 'dividends', normSym(symbol)] as const,
  },

  news: {
    all: ['news'] as const,
    feed: (params: {
      symbol?: string
      sentiment?: string
      search?: string
      searchMode?: string
      topic?: string
      limit?: number
      offset?: number
      includeMacro?: boolean
      dateRange?: string
    }) => [
      ...queryKeys.news.all,
      'feed',
      {
        symbol: params.symbol?.trim().toUpperCase() || 'ALL',
        sentiment: params.sentiment || 'ALL',
        search: params.search?.trim() || '',
        searchMode: params.searchMode || 'all',
        topic: params.topic || 'ALL',
        limit: params.limit ?? 24,
        offset: params.offset ?? 0,
        includeMacro: params.includeMacro ?? false,
        dateRange: params.dateRange || 'ALL',
      },
    ] as const,
    breaking: (limit?: number) =>
      [...queryKeys.news.all, 'breaking', { limit: limit ?? 10 }] as const,
    trending: (limit?: number) =>
      [...queryKeys.news.all, 'trending', { limit: limit ?? 8 }] as const,
    trendingTopics: () =>
      [...queryKeys.news.all, 'trending-topics'] as const,
    eventStudyDetail: (articleId: string, symbol?: string) =>
      [...queryKeys.news.all, 'event-study', 'detail', articleId, { symbol: symbol || 'ALL' }] as const,
    eventStudySummary: (symbol?: string) =>
      [...queryKeys.news.all, 'event-study', 'summary', { symbol: symbol || 'ALL' }] as const,
    taxonomy: (symbol?: string) =>
      [...queryKeys.news.all, 'taxonomy', { symbol: symbol || 'ALL' }] as const,
    mlCalibrationSummary: (symbol?: string) =>
      [...queryKeys.news.all, 'ml-calibration-summary', { symbol: symbol || 'ALL' }] as const,
  },
  taLab: {
    all: ['ta-lab'] as const,
    registry: () => [...queryKeys.taLab.all, 'registry'] as const,
    scorecard: (symbol: string, timeframe = '1D', horizon = 5, regime = 'ALL', schoolId?: string) =>
      [
        ...queryKeys.taLab.all,
        'scorecard',
        {
          symbol: symbol.trim().toUpperCase(),
          timeframe,
          horizon,
          regime,
          schoolId: schoolId || 'ALL',
        },
      ] as const,
    compare: (symbol: string, timeframe = '1D', horizon = 5, modelA: string, modelB: string) =>
      [
        ...queryKeys.taLab.all,
        'compare',
        {
          symbol: symbol.trim().toUpperCase(),
          timeframe,
          horizon,
          modelA,
          modelB,
        },
      ] as const,
    crossStock: (timeframe = '1D', leader?: string) =>
      [
        ...queryKeys.taLab.all,
        'cross-stock',
        {
          timeframe,
          leader: leader?.trim().toUpperCase() || 'ALL',
        },
      ] as const,
    forecast: (symbol: string, timeframe = '1D', horizon = 5, modelId = 'ENSEMBLE_QUANTILE') =>
      [
        ...queryKeys.taLab.all,
        'forecast',
        {
          symbol: symbol.trim().toUpperCase(),
          timeframe,
          horizon,
          modelId,
        },
      ] as const,
  },
} as const
