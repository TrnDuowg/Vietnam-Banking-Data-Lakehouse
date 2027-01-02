/**
 * API Client & Type Definitions for Decoupled Vietnam Banking Lakehouse
 * Direct connection to FastAPI Serving Engine (Port 8000 / Proxy 5173)
 * Exact 100% synchronization with schemas.py & api.py
 */

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '')

export interface SectorPulseResponse {
  avg_return_1d: number
  advancers: number
  decliners: number
  unchanged: number
  total_volume_m: number
  est_turnover_ty: number
  median_pb: number | null
  median_pe: number | null
  top_roe_bank: string
  top_roe_val: number | null
  top_nim_bank: string
  top_nim_val: number | null
  total_assets_k_ty: number
  lead_direction: string
  median_roe?: number | null
  high_roe_banks_count?: number | null
  provision_coverage_ratio?: number | null
  provision_to_loans?: number | null
  avg_ldr?: number | null
  avg_equity_ratio?: number | null
  bctc_period?: string | null
  market_period?: string | null
}


export const ALL_BANK_SYMBOLS = [
  'ABB', 'ACB', 'BAB', 'BID', 'BVB', 'CTG', 'EIB', 'HDB', 'KLB', 'LPB',
  'MBB', 'MSB', 'NAB', 'NVB', 'OCB', 'PGB', 'SGB', 'SHB', 'SSB', 'STB',
  'TCB', 'TPB', 'VAB', 'VBB', 'VCB', 'VIB', 'VPB'
] as const

export type BankSymbol = typeof ALL_BANK_SYMBOLS[number]

export function isBankSymbol(sym: string | null | undefined): sym is BankSymbol {
  return Boolean(sym && (ALL_BANK_SYMBOLS as readonly string[]).includes(sym))
}

/**
 * Mốc thời gian chốt dữ liệu thực tế của Lakehouse (ADR-PORTAL-006)
 * Mọi phép tính toán Time Horizon (1M, 3M, 6M, YTD, 1Y) đều neo theo ngày này
 * để triệt tiêu vĩnh viễn sai lệch Base 100 giữa các màn hình hiển thị.
 */
export const LAKEHOUSE_ANCHOR_DATE = '2026-11-13'

export function getUnifiedTimeHorizons(anchorDateStr?: string) {
  const resolvedAnchor =
    anchorDateStr && /^\d{4}-\d{2}-\d{2}$/.test(anchorDateStr)
      ? anchorDateStr
      : LAKEHOUSE_ANCHOR_DATE
  const anchor = new Date(resolvedAnchor)
  const formatDate = (d: Date) => {
    const year = d.getFullYear()
    const month = String(d.getMonth() + 1).padStart(2, '0')
    const day = String(d.getDate()).padStart(2, '0')
    return `${year}-${month}-${day}`
  }

  const ytd = `${anchor.getFullYear()}-01-01`

  const d1m = new Date(anchor)
  d1m.setDate(d1m.getDate() - 30)

  const d3m = new Date(anchor)
  d3m.setDate(d3m.getDate() - 90)

  const d6m = new Date(anchor)
  d6m.setDate(d6m.getDate() - 180)

  const d1y = new Date(anchor)
  d1y.setFullYear(d1y.getFullYear() - 1)

  const d3y = new Date(anchor)
  d3y.setFullYear(d3y.getFullYear() - 3)

  const d5y = new Date(anchor)
  d5y.setFullYear(d5y.getFullYear() - 5)

  return [
    { label: 'YTD', date: ytd, title: 'Đầu năm đến nay', desc: 'Từ 01/01/2026 • Đo lường hiệu suất năm tài chính hiện hành' },
    { label: '1M', date: formatDate(d1m), title: 'Ngắn hạn 1 Tháng', desc: '22 phiên • Dòng tiền T+, tự doanh & biến động tức thời' },
    { label: '3M', date: formatDate(d3m), title: '1 Quý tài chính', desc: '66 phiên • Chu kỳ công bố KQKD quý, tín dụng & CASA' },
    { label: '6M', date: formatDate(d6m), title: 'Bán niên (6 Tháng)', desc: '132 phiên • Biến động trích lập dự phòng & áp lực NIM' },
    { label: '1Y', date: formatDate(d1y), title: '1 Năm tài chính', desc: '252 phiên • Chu kỳ BCTC kiểm toán & ĐHĐCĐ thường niên' },
    { label: '3Y', date: formatDate(d3y), title: 'Trung hạn 3 Năm', desc: '756 phiên • Định giá P/B, P/E lịch sử qua chu kỳ lãi suất' },
    { label: '5Y', date: formatDate(d5y), title: 'Dài hạn 5 Năm', desc: 'Chu kỳ kinh tế trọn vẹn của hệ thống ngân hàng' },
    { label: 'ALL', date: '2008-01-01', title: 'Toàn bộ lịch sử', desc: 'Chuỗi dữ liệu nến giá trọn vẹn từ khi niêm yết' },
  ]
}

export interface BankLeaderboardItem {
  symbol: string
  bank_name: string
  exchange: string
  segment: string // BIG4, TOP_PRIVATE, MID_SMALL
  close: number
  open: number
  high: number | null
  low: number | null
  daily_change_pct: number
  change_1w_pct?: number | null
  change_1m_pct?: number | null
  volume: number
  pe: number | null
  pb: number | null
  roe: number | null
  roa: number | null
  nim: number | null
  ldr: number | null
  total_assets: number | null
  equity: number | null
  net_profit: number | null
  net_profit_ttm?: number | null
  quant_score?: number | null
  quant_rating?: string | null
  latest_date: string
  casa?: number | null
  casa_period?: string | null
  is_casa_carried_forward?: boolean | null
  npl?: number | null
  npl_period?: string | null
  is_npl_carried_forward?: boolean | null
  llr?: number | null
  car?: number | null
  car_period?: string | null
  is_car_carried_forward?: boolean | null
  cir?: number | null
  market_cap?: number | null
  sparkline_30d?: number[] | null
  foreign_net_10d?: number | null
}

export interface MoverItem {
  symbol: string
  bank_name: string
  close: number
  metric_val: number
  metric_str: string
}

export interface MoversResponse {
  gainers: MoverItem[]
  losers: MoverItem[]
  volume_leaders: MoverItem[]
}

export interface HistoricalPerformanceResponse {
  symbols: string[]
  start_date: string
  data: Array<{
    time: string
    [symbol: string]: number | string | null
  }>
}

export interface TechnicalBarItem {
  time: string | number
  open: number
  high: number
  low: number
  close: number
  volume: number
  vwap: number | null
  bb_upper: number | null
  bb_middle: number | null
  bb_lower: number | null
  volatility_20: number | null
}

export interface TechnicalBarsResponse {
  symbol: string
  timeframe: string
  latency_ms: number
  count: number
  bars: TechnicalBarItem[]
}

export interface NewsArticleItem {
  article_id: string
  symbol: string
  published_at: string
  title: string
  summary: string | null
  source: string
  url: string
  image_url: string | null
  sentiment_score: number
  sentiment_label: string
  entity_salience_score: number
  banking_topic_code?: string | null
  cmis_score?: number
  related_symbols?: string[]
  ml_topic_pred?: string | null
  ml_noise_prob?: number | null
  ml_impact_class?: string | null
  ml_predicted_car_bps?: number | null
}

export interface NewsTopicSummaryItem {
  topic_code: string
  topic_name_vi: string
  topic_name_en: string
  impact_weight: number
  article_count: number
  avg_sentiment: number
  top_article_id: string | null
  top_article_title: string | null
}

export interface NewsTaxonomySummaryResponse {
  total_articles: number
  symbol: string | null
  topics: NewsTopicSummaryItem[]
}

export interface NewsFeedResponse {
  total_count: number
  limit: number
  offset: number
  articles: NewsArticleItem[]
}

export interface BreakingNewsItem {
  article_id: string
  symbol: string
  title: string
  url: string
  publish_time_str: string
  published_at: string
  sentiment_score: number
  sentiment_label: string
  cmis_score?: number
}

export interface BreakingNewsResponse {
  total: number
  items: BreakingNewsItem[]
}

export interface TrendingNewsItem {
  article_id: string
  symbol: string
  title: string
  summary: string | null
  source: string
  url: string
  image_url: string | null
  published_at: string
  sentiment_score: number
  sentiment_label: string
  entity_salience_score: number
  trending_score: number
  cmis_score?: number
}

export interface TrendingNewsResponse {
  total: number
  items: TrendingNewsItem[]
}

export interface EventStudyPointItem {
  tau: number
  label: string
  ar_pct: number
  car_pct: number
}

export interface RelatedIrFilingItem {
  filing_id: string
  symbol: string
  title: string
  publish_date: string
  category_code: string
  source_url?: string | null
}

export interface ArticleEventStudyResponse {
  article_id: string
  symbol: string
  has_event_study: boolean
  unavailable_reason?: string | null
  trading_date_t0?: string | null
  cmis_score: number
  sentiment_score: number
  topic_code: string
  source_domain: string
  alpha?: number | null
  beta?: number | null
  r_squared?: number | null
  sigma_epsilon?: number | null
  car_minus2_plus2_pct?: number | null
  car_minus1_plus1_pct?: number | null
  car_0_plus2_pct?: number | null
  t_stat?: number | null
  is_severe_negative: boolean
  series: EventStudyPointItem[]
  related_filings: RelatedIrFilingItem[]
}

export interface NewsEventStudyBucketItem {
  bucket_code: string
  bucket_label: string
  event_count: number
  mean_car_0_plus2_pct: number
  mean_car_minus2_plus2_pct: number
}

export interface NewsEventStudySummaryResponse {
  total_events_analyzed: number
  severe_negative_threshold: number
  severe_negative_count: number
  mean_car_0_plus2_pct: number
  mean_car_minus1_plus1_pct: number
  mean_car_minus2_plus2_pct: number
  std_car_0_plus2_pct: number
  t_statistic: number
  p_value: number
  h0_rejected: boolean
  buckets: NewsEventStudyBucketItem[]
}

export interface NewsMlTopicUpliftItem {
  topic_code: string
  n_events: number
  top10_mean_car_bps: number
  bot10_mean_car_bps: number
  spread_bps: number
  t_stat: number
  p_value: number
  fdr_q_value: number
  is_significant_fdr: boolean
}

export interface NewsMlCalibrationSummaryResponse {
  model_version: string
  funnel1_label_source: string
  funnel1_test_macro_f1: number
  funnel1_test_mcc: number
  n_articles_total: number
  n_fact_scored: number
  symbol?: string | null
  symbol_scored_count?: number | null
  symbol_pos_count?: number | null
  symbol_neg_count?: number | null
  symbol_noise_count?: number | null
  topics: NewsMlTopicUpliftItem[]
}


export interface FinancialRatioItem {
  symbol: string
  year: number
  quarter: number
  period_str: string
  equity: number | null
  total_assets: number | null
  customer_deposits: number | null
  customer_loans: number | null
  net_profit: number | null
  net_interest_income: number | null
  roe: number | null
  roa: number | null
  nim: number | null
  ldr: number | null
  equity_ratio: number | null
  cir?: number | null
  provision_to_loans?: number | null
  pb?: number | null
  pe?: number | null
  eps?: number | null
  bvps?: number | null
  casa?: number | null
  npl?: number | null
  llr?: number | null
  car?: number | null
  is_car_carried_forward?: boolean | null
  is_npl_carried_forward?: boolean | null
  confidence_score?: number | null
  confidence_badge?: string | null
  publish_date: string | null
}

export interface FinancialRatiosHistoryResponse {
  symbol: string
  count: number
  ratios: FinancialRatioItem[]
}

export interface FinancialFilingItem {
  file_id: string
  year: number
  period: string
  file_name: string
  file_size: string
  sha256: string
  auditor: string
  opinion: string
  publish_date: string | null
  source_url: string | null
  ocr_pages_count?: number | null
  evidence_snippet?: string | null
}

export interface FinancialFilingsResponse {
  symbol: string
  count: number
  filings: FinancialFilingItem[]
}

export interface CamelsMetricTraceItem {
  metric_code: string
  metric_name: string
  value: number | null
  unit: string
  fiscal_year: number
  file_id?: string | null
  file_name?: string | null
  auditor_name?: string | null
  audit_opinion?: string | null
  source_page?: number | null
  ocr_confidence?: number | null
  evidence_snippet?: string | null
  extraction_mode?: string | null
}

export interface BankAuditLineageResponse {
  symbol: string
  total_ocr_pages: number
  latest_auditor: string | null
  latest_opinion: string | null
  latest_fiscal_year: number | null
  camels_traces: CamelsMetricTraceItem[]
  filing_traces: Array<{
    file_id: string
    fiscal_year: number | null
    report_period: string | null
    file_name: string | null
    auditor_name: string | null
    audit_opinion_type: string | null
    opinion_snippet?: string | null
    evidence_page_ref?: number | null
    total_pages?: number | null
  }>
}


export interface BankProfileResponse {
  symbol: string
  bank_name: string
  exchange: string
  segment: string
  founded_year: number | null
  headquarters: string | null
  website: string | null
  employees: string | null
  charter_capital_ty: number | null
  description: string | null
}

export interface TrendingTopicItem {
  topic: string
  tag: string
  keyword: string
  count: number
  code?: string
}

export interface QuantFactorBreakdown {
  symbol: string
  composite_score: number | null
  rating: string
  value_rank: number | null
  quality_rank: number | null
  momentum_rank: number | null
  stability_rank: number | null
  pe: number | null
  pb: number | null
  roe: number | null
  nim: number | null
}

export interface FinancialStatementRowItem {
  item_code: string
  item_name: string
  values: Record<string, number | null>
  hierarchy_level?: number | null
  parent_code?: string | null
  is_summary?: boolean | null
  display_order?: number | null
}

export interface FinancialStatementsPivotResponse {
  symbol: string
  report_type: string
  period_type: string
  periods: string[]
  rows: FinancialStatementRowItem[]
}

export interface ValuationBandItem {
  period: string
  year: number
  quarter: number
  pb: number
  equity: number
  roe: number | null
}

export interface ValuationBandResponse {
  symbol: string
  mean_pb: number
  std_pb: number
  current_pb: number
  upper_2sigma: number
  upper_1sigma: number
  lower_1sigma: number
  lower_2sigma: number
  history: ValuationBandItem[]
}

export interface BenchmarkMetric {
  min: number
  q1: number
  median: number
  q3: number
  max: number
}

export interface MarketBenchmarksResponse {
  total_banks: number
  as_of_date: string
  metrics: Record<string, BenchmarkMetric>
}

export interface DrawdownResponse {
  symbols: string[]
  start_date: string
  data: Array<Record<string, number | string | null>>
}

export interface CorrelationMatrixResponse {
  symbols: string[]
  matrix: number[][]
}

export interface IncomeBreakdownItem {
  period: string
  year: number
  quarter: number
  nii: number
  fee_income: number
  other_income: number
  toi: number
  opex: number
  provision: number
  net_profit: number
  loans: number | null
  deposits: number | null
  ldr: number | null
  roe: number | null
}

export interface IncomeBreakdownResponse {
  symbol: string
  data: IncomeBreakdownItem[]
}

export interface MacroDailyRecord {
  date: string
  date_key: number
  vn01y?: number | null
  vn02y?: number | null
  vn03y?: number | null
  vn05y?: number | null
  vn10y?: number | null
  yield_slope_10_2?: number | null
  is_yield_inverted?: boolean | null
  vn02y_source_tier?: string | null
  vn02y_locf_lag_days?: number | null
  is_stale_slope?: boolean | null
  slope_confidence?: string | null
  refinancing_rate?: number | null
  discount_rate?: number | null
  omo_rate?: number | null
  interbank_on?: number | null
  interbank_1w?: number | null
  interbank_1m?: number | null
  interbank_3m?: number | null
  cpi_yoy?: number | null
  cpi_mom?: number | null
  m2_growth_yoy?: number | null
  credit_growth_ytd?: number | null
  usd_vnd_central?: number | null
  usd_vnd_vcb_sell?: number | null
  usd_vnd_spread?: number | null
  macro_regime_label?: string | null
  year?: number | null
  quarter?: number | null
  month?: number | null
  is_trading_day?: number | null
}

export interface MacroIndicatorsResponse {
  total_records: number
  records: MacroDailyRecord[]
  latest: MacroDailyRecord | null
  selected_indicators?: string[] | null
}

export interface MacroKpiItem {
  indicator_code: string
  indicator_name: string
  current_value: number | null
  unit: string
  delta_value?: number | null
  delta_pct?: number | null
  status_badge: string
}

export interface MacroKpisResponse {
  as_of_date: string
  kpis: MacroKpiItem[]
}

export interface DividendRankingItem {
  symbol: string
  bank_name: string
  latest_year: number
  latest_cash_rate: number
  latest_stock_rate: number
  total_rate: number
  history_count: number
}

export interface DividendRankingResponse {
  count: number
  ranking: DividendRankingItem[]
}

export interface DividendHistoryItem {
  year: number
  cash_rate: number | null
  stock_rate: number | null
  total_rate: number | null
  filing_name: string | null
  filing_category: string | null
}

export interface DividendHistoryResponse {
  symbol: string
  count: number
  history: DividendHistoryItem[]
}

export interface ProblemDetails {
  type?: string
  title?: string
  status?: number
  detail?: string
  instance?: string
  [key: string]: unknown
}

export class ApiProblemError extends Error {
  status: number
  problem?: ProblemDetails

  constructor(status: number, message: string, problem?: ProblemDetails) {
    super(message)
    this.name = 'ApiProblemError'
    this.status = status
    this.problem = problem
  }
}

// Shared JSON request helper with RFC 7807 problem details & AbortSignal support
async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) {
    let problem: ProblemDetails | undefined
    let message = `API Error [${res.status}]: ${res.statusText}`
    try {
      const body = await res.json()
      if (body) {
        problem = body
        if (typeof body.detail === 'string') message = body.detail
        else if (typeof body.error === 'string') message = body.error
        else if (typeof body.title === 'string') message = body.title
      }
    } catch {
      // Body is not JSON
    }
    throw new ApiProblemError(res.status, message, problem)
  }
  return res.json()
}

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  return requestJson<T>(url, { signal })
}

async function postJson<T>(url: string, payload: unknown, signal?: AbortSignal): Promise<T> {
  return requestJson<T>(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  })
}

// ============================================================================
// SPEC_19: Exhaustive Technical Analysis Verification Lab Contracts
// ============================================================================

export interface TaSchoolItem {
  school_id: string
  code: string
  name_en: string
  name_vi: string
  expected_count: number
  core_reference: string
}

export interface TaModelMetadataItem {
  model_id: string
  school_id: string
  school_code: string
  school_name_en: string
  school_name_vi: string
  name: string
  name_vi: string
  category: string
  formula_summary: string
  default_params: Record<string, unknown>
  param_grid: Array<Record<string, unknown>>
  literature_ref: string
  warmup_bars: number
  is_causal: boolean
  requires_cross_stock: boolean
  description_vi: string
  pitfalls_vi: string
  tags: string[]
}

export interface TaRegistryResponse {
  total_models: number
  schools: TaSchoolItem[]
  models: TaModelMetadataItem[]
}

export interface TaScorecardRowItem {
  symbol: string
  timeframe: string
  horizon: number
  regime: string
  model_id: string
  school_id: string
  school_code: string
  name_vi: string
  n_bars: number
  last_bar_time: string | null
  last_signal: number
  n_signals: number
  n_trades: number
  n_blocked_microstructure: number
  win_rate: number
  bear_warning_accuracy: number
  gross_mean_return: number
  net_mean_return: number
  net_median_return: number
  expectancy_bps: number
  payoff_ratio: number
  profit_factor: number
  sharpe_annualized: number
  max_drawdown: number
  buy_hold_return: number
  excess_vs_bh: number
  spa_vs_bh_pvalue: number
  spa_vs_cash_pvalue: number
  mcs_pvalue: number
  in_mcs_90: boolean
  raw_hac_tstat: number
  raw_hac_pvalue: number
  fdr_q_value: number
  pi0_estimate: number
  cscv_pbo: number
  verdict_badge: string
}

export interface TaConsensusDriverItem {
  model_id: string
  name_vi: string
  verdict_badge: string
  sharpe: number
  fdr_q_value: number
  expectancy_bps: number
}

export interface TaConsensusSchoolItem {
  school_id: string
  school_code: string
  school_name_vi: string
  bullish: number
  bearish: number
  neutral: number
  verified_survivors: number
}

export interface TaConsensusBannerModel {
  symbol: string
  timeframe: string
  horizon: number
  total_models: number
  bullish_count: number
  bearish_count: number
  neutral_count: number
  verified_bullish_count: number
  verified_bearish_count: number
  verified_weighted_score: number
  regime_label: string
  consensus_label_vi: string
  summary_vi: string
  school_breakdown: TaConsensusSchoolItem[]
  top_bullish_drivers: TaConsensusDriverItem[]
  top_bearish_drivers: TaConsensusDriverItem[]
}

export interface TaScorecardResponse {
  symbol: string
  timeframe: string
  horizon: number
  regime: string
  total_rows: number
  verified_survivors: number
  marginal_edges: number
  snooping_noise: number
  insufficient_data: number
  consensus: TaConsensusBannerModel
  rows: TaScorecardRowItem[]
}

export interface TaCompareModelStats {
  model_id: string
  name_vi: string
  n_trades: number
  win_rate: number
  expectancy_bps: number
  sharpe_annualized: number
  max_drawdown: number
  total_net_return: number
}

export interface TaCompareCurvePoint {
  bar_time: string
  equity_a: number
  equity_b: number
  equity_bh: number
}

export interface TaCompareResponse {
  symbol: string
  timeframe: string
  horizon: number
  model_a: TaCompareModelStats
  model_b: TaCompareModelStats
  buy_hold_return: number
  dm_stat: number
  p_value: number
  mean_diff_bps: number
  hac_lag: number
  n_obs: number
  verdict: string
  verdict_vi: string
  equity_curve: TaCompareCurvePoint[]
}

export interface TaRrgTrailPoint {
  bar_time: string
  rs_ratio: number
  rs_momentum: number
}

export interface TaRrgItem {
  timeframe: string
  symbol: string
  bar_time: string
  rs_ratio: number
  rs_momentum: number
  quadrant: string
  relative_return_20d: number
  trail: TaRrgTrailPoint[]
}

export interface TaLeadLagItem {
  timeframe: string
  leader: string
  follower: string
  lag: number
  correlation: number
  predictive_beta: number
  t_stat: number
  n_obs: number
}

export interface TaPairSpreadItem {
  timeframe: string
  symbol_a: string
  symbol_b: string
  correlation: number
  current_zscore: number
  signal_direction: string
  mean_reversion_hit_rate_5d: number
  n_events: number
}

export interface TaCrossStockResponse {
  timeframe: string
  rrg: TaRrgItem[]
  lead_lag: TaLeadLagItem[]
  pair_spreads: TaPairSpreadItem[]
}

export interface TaStudioEvaluateRequest {
  symbol: string
  timeframe?: string
  horizon?: number
  cost_bps?: number
  formula_expr: string
  param_grid?: Record<string, number[]>
}

export interface TaStudioGridRow {
  params: Record<string, number>
  n_trades: number
  win_rate: number
  expectancy_bps: number
  sharpe_annualized: number
  max_drawdown: number
}

export interface TaStudioEvaluateResponse {
  formula_expr: string
  symbol: string
  timeframe: string
  horizon: number
  n_grid_evaluated: number
  best_params: Record<string, number>
  n_trades: number
  win_rate: number
  expectancy_bps: number
  sharpe_annualized: number
  max_drawdown: number
  spa_p_value: number
  cscv_pbo: number
  verdict: string
  elapsed_ms: number
  grid_results: TaStudioGridRow[]
}

export interface TaForecastModelRow {
  symbol: string
  timeframe: string
  horizon: number
  model_id: string
  model_name_vi: string
  n_oos_evals: number
  rmse_bps: number
  mae_bps: number
  directional_accuracy: number
  pinball_loss_bps: number
  coverage_80: number
  dm_stat_vs_rw: number
  dm_pvalue_vs_rw: number
  beats_random_walk: boolean
  last_close: number
  pred_return_median_bps: number
  pred_price_q10: number
  pred_price_q25: number
  pred_price_q50: number
  pred_price_q75: number
  pred_price_q90: number
  expected_vol_annualized: number
  vol_regime: string
  last_bar_time: string
}

export interface TaForecastPathPointItem {
  symbol: string
  timeframe: string
  horizon: number
  model_id: string
  step_index: number
  bar_label: string
  actual_close: number | null
  oos_pred_close: number | null
  q10: number | null
  q25: number | null
  q50: number | null
  q75: number | null
  q90: number | null
}

export interface TaForecastResponse {
  symbol: string
  timeframe: string
  horizon: number
  selected_model_id: string
  models: TaForecastModelRow[]
  fan_chart: TaForecastPathPointItem[]
}

export interface SectorCapHistoryPoint {
  date: string
  market_cap_ty: number
  bank_count: number
}

export interface SectorCapHistoryResponse {
  horizon: string
  count: number
  change_pct?: number | null
  advancers?: number
  decliners?: number
  unchanged?: number
  points: SectorCapHistoryPoint[]
}

export const api = {
  getSectorPulse: () => fetchJson<SectorPulseResponse>(`${API_BASE}/market/sector-pulse`),
  getSectorCapHistory: (horizon = '1M') =>
    fetchJson<SectorCapHistoryResponse>(
      `${API_BASE}/market/sector-cap-history?horizon=${encodeURIComponent(horizon)}`
    ),
  getLeaderboard: (segment?: string, search?: string) => {
    const params = new URLSearchParams()
    if (segment && segment !== 'ALL') params.set('segment', segment)
    if (search && search.trim()) params.set('search', search.trim())
    const qs = params.toString() ? `?${params.toString()}` : ''
    return fetchJson<BankLeaderboardItem[]>(`${API_BASE}/market/leaderboard${qs}`)
  },
  getMovers: () => fetchJson<MoversResponse>(`${API_BASE}/market/movers`),
  getHistoricalPerformance: (symbols: string[], startDate: string) =>
    fetchJson<HistoricalPerformanceResponse>(
      `${API_BASE}/market/history?symbols=${encodeURIComponent(symbols.join(','))}&start_date=${startDate}`
    ),
  getTechnicalBars: (symbol: string, timeframe = '1D', limit = 500) =>
    fetchJson<TechnicalBarsResponse>(
      `${API_BASE}/technical/bars/${symbol}?timeframe=${timeframe}&limit=${limit}`
    ),
  getNews: (
    symbol?: string,
    sentiment?: string,
    search?: string,
    topicOrLimit?: string | number,
    limitOrOffset: number = 24,
    offset = 0,
    includeMacro = false,
    dateRange?: string,
    searchMode?: string
  ) => {
    let topic: string | undefined = undefined
    let limit = 24
    let off = offset

    if (typeof topicOrLimit === 'number') {
      limit = topicOrLimit
      off = typeof limitOrOffset === 'number' ? limitOrOffset : 0
    } else {
      topic = topicOrLimit
      limit = limitOrOffset
      off = offset
    }

    const params = new URLSearchParams({ limit: limit.toString(), offset: off.toString() })
    if (symbol && symbol !== 'ALL') params.set('symbol', symbol)
    if (sentiment && sentiment !== 'ALL') params.set('sentiment', sentiment)
    if (search && search.trim()) params.set('search', search.trim())
    if (topic && topic !== 'ALL') params.set('topic', topic.trim())
    if (includeMacro) params.set('include_macro', 'true')
    if (dateRange && dateRange !== 'ALL') params.set('date_range', dateRange)
    if (searchMode && searchMode !== 'all') params.set('search_mode', searchMode)
    return fetchJson<NewsFeedResponse>(`${API_BASE}/news?${params.toString()}`)
  },
  getBreakingNews: (limit = 10) =>
    fetchJson<BreakingNewsResponse>(`${API_BASE}/news/breaking?limit=${limit}`),
  getTrendingNews: (limit = 8) =>
    fetchJson<TrendingNewsResponse>(`${API_BASE}/news/trending?limit=${limit}`),
  getTrendingTopics: () =>
    fetchJson<TrendingTopicItem[]>(`${API_BASE}/news/trending-topics`),
  getFinancialRatiosHistory: (symbol: string, periodType: 'QUARTERLY' | 'YEARLY' = 'QUARTERLY') =>
    fetchJson<FinancialRatiosHistoryResponse>(`${API_BASE}/financials/ratios-history/${symbol}?period_type=${periodType}`),
  getFinancialStatementsPivot: (
    symbol: string,
    reportType: 'BS' | 'IS' | 'CF' = 'BS',
    periodType: 'YEARLY' | 'QUARTERLY' = 'YEARLY',
    limitPeriods = 8
  ) =>
    fetchJson<FinancialStatementsPivotResponse>(
      `${API_BASE}/financials/${symbol}/statements?report_type=${reportType}&period_type=${periodType}&limit_periods=${limitPeriods}`
    ),
  getBankFilings: (symbol: string, limit = 20) =>
    fetchJson<FinancialFilingsResponse>(`${API_BASE}/financials/filings/${symbol}?limit=${limit}`),
  getBankAuditLineage: (symbol: string, signal?: AbortSignal) =>
    fetchJson<BankAuditLineageResponse>(`${API_BASE}/filings/${symbol}/audit-lineage`, signal),

  getBankProfile: (symbol: string) =>
    fetchJson<BankProfileResponse>(`${API_BASE}/market/bank/${symbol}/profile`),
  getQuantFactors: (symbol: string) =>
    fetchJson<QuantFactorBreakdown>(`${API_BASE}/market/bank/${symbol}/quant-factors`),
  getValuationBand: (symbol: string) =>
    fetchJson<ValuationBandResponse>(`${API_BASE}/financials/${symbol}/valuation-band`),
  getMarketBenchmarks: () =>
    fetchJson<MarketBenchmarksResponse>(`${API_BASE}/market/benchmarks`),
  getDrawdown: (symbols: string[], startDate = '2023-01-01') =>
    fetchJson<DrawdownResponse>(
      `${API_BASE}/market/drawdown?symbols=${encodeURIComponent(symbols.join(','))}&start_date=${startDate}`
    ),
  getCorrelationMatrix: (symbols?: string[], startDate = '2023-01-01') => {
    const qs = symbols && symbols.length > 0 ? `?symbols=${encodeURIComponent(symbols.join(','))}&start_date=${startDate}` : `?start_date=${startDate}`
    return fetchJson<CorrelationMatrixResponse>(`${API_BASE}/market/correlation-matrix${qs}`)
  },
  getIncomeBreakdown: (symbol: string) =>
    fetchJson<IncomeBreakdownResponse>(`${API_BASE}/financials/${symbol}/income-breakdown`),
  getMacroKpis: () =>
    fetchJson<MacroKpisResponse>(`${API_BASE}/macro/kpis`),
  getMacroIndicators: (limit = 30) =>
    fetchJson<MacroIndicatorsResponse>(`${API_BASE}/macro/indicators?limit=${limit}`),
  getDividendRanking: () =>
    fetchJson<DividendRankingResponse>(`${API_BASE}/v1/dividends/ranking`),
  getBankDividends: (symbol: string) =>
    fetchJson<DividendHistoryResponse>(`${API_BASE}/v1/dividends/${symbol}`),
  getArticleEventStudy: (articleId: string, symbol?: string) => {
    const params = new URLSearchParams()
    if (symbol && symbol !== 'ALL') params.set('symbol', symbol)
    const qs = params.toString() ? `?${params.toString()}` : ''
    return fetchJson<ArticleEventStudyResponse>(
      `${API_BASE}/v1/news/event-study/${encodeURIComponent(articleId)}${qs}`
    )
  },
  getNewsEventStudySummary: (symbol?: string) => {
    const params = new URLSearchParams()
    if (symbol && symbol !== 'ALL' && symbol !== 'SECTOR') {
      params.set('symbol', symbol)
    }
    const qs = params.toString() ? `?${params.toString()}` : ''
    return fetchJson<NewsEventStudySummaryResponse>(
      `${API_BASE}/v1/news/event-study/summary${qs}`
    )
  },
  getNewsMlCalibrationSummary: (symbol?: string) => {
    const params = new URLSearchParams()
    if (symbol && symbol !== 'ALL') {
      params.set('symbol', symbol)
    }
    const qs = params.toString() ? `?${params.toString()}` : ''
    return fetchJson<NewsMlCalibrationSummaryResponse>(
      `${API_BASE}/v1/news/ml-calibration-summary${qs}`
    )
  },
  getNewsTaxonomySummary: (symbol?: string) => {
    const params = new URLSearchParams()
    if (symbol && symbol !== 'ALL' && symbol !== 'SECTOR') {
      params.set('symbol', symbol)
    }
    const qs = params.toString() ? `?${params.toString()}` : ''
    return fetchJson<NewsTaxonomySummaryResponse>(
      `${API_BASE}/v1/news/taxonomy-summary${qs}`
    )
  },
  taLab: {
    getRegistry: (signal?: AbortSignal) =>
      fetchJson<TaRegistryResponse>(`${API_BASE}/ta-lab/registry`, signal),
    getScorecard: (
      symbol: string,
      opts?: { timeframe?: string; horizon?: number; regime?: string; schoolId?: string },
      signal?: AbortSignal
    ) => {
      const params = new URLSearchParams()
      if (opts?.timeframe) params.set('timeframe', opts.timeframe)
      if (opts?.horizon !== undefined) params.set('horizon', String(opts.horizon))
      if (opts?.regime) params.set('regime', opts.regime)
      if (opts?.schoolId && opts.schoolId !== 'ALL') params.set('school_id', opts.schoolId)
      const qs = params.toString() ? `?${params.toString()}` : ''
      return fetchJson<TaScorecardResponse>(
        `${API_BASE}/ta-lab/scorecard/${encodeURIComponent(symbol)}${qs}`,
        signal
      )
    },
    getCompare: (
      opts: { symbol: string; timeframe?: string; horizon?: number; modelA: string; modelB: string },
      signal?: AbortSignal
    ) => {
      const params = new URLSearchParams({
        symbol: opts.symbol,
        timeframe: opts.timeframe || '1D',
        horizon: String(opts.horizon ?? 5),
        model_a: opts.modelA,
        model_b: opts.modelB,
      })
      return fetchJson<TaCompareResponse>(`${API_BASE}/ta-lab/compare?${params.toString()}`, signal)
    },
    getCrossStock: (timeframe = '1D', leader?: string, signal?: AbortSignal) => {
      const params = new URLSearchParams({ timeframe })
      if (leader && leader !== 'ALL') params.set('leader', leader)
      return fetchJson<TaCrossStockResponse>(
        `${API_BASE}/ta-lab/cross-stock?${params.toString()}`,
        signal
      )
    },
    evaluateFormula: (payload: TaStudioEvaluateRequest, signal?: AbortSignal) =>
      postJson<TaStudioEvaluateResponse>(`${API_BASE}/ta-lab/studio/evaluate`, payload, signal),
    getForecast: (
      symbol: string,
      opts?: { timeframe?: string; horizon?: number; modelId?: string },
      signal?: AbortSignal
    ) => {
      const params = new URLSearchParams()
      if (opts?.timeframe) params.set('timeframe', opts.timeframe)
      if (opts?.horizon !== undefined) params.set('horizon', String(opts.horizon))
      if (opts?.modelId) params.set('model_id', opts.modelId)
      const qs = params.toString() ? `?${params.toString()}` : ''
      return fetchJson<TaForecastResponse>(
        `${API_BASE}/ta-lab/forecast/${encodeURIComponent(symbol)}${qs}`,
        signal
      )
    },
  },
}

export interface InvestorFlowPoint {
  symbol: string
  trading_date: string
  foreign_buy_vol: number
  foreign_sell_vol: number
  foreign_net_vol: number
  foreign_buy_val: number
  foreign_sell_val: number
  foreign_net_val: number
  foreign_room_remaining: number
  foreign_ownership_pct: number
  prop_buy_vol: number
  prop_sell_vol: number
  prop_net_vol: number
  prop_buy_val: number
  prop_sell_val: number
  prop_net_val: number
}

export interface InvestorFlowResponse {
  symbol: string
  count: number
  data: InvestorFlowPoint[]
}

export interface MajorShareholderItem {
  shareholder_name: string
  shares_held: number
  ownership_pct: number
  updated_date: string
}

export interface InsiderTradeItem {
  insider_name: string
  position: string
  action: string
  plan_volume: number
  executed_volume: number
  shares_after: number
  ownership_pct_after: number
  published_date: string
  execution_date: string
}

export interface SubsidiaryItem {
  company_name: string
  relation_type: string
  ownership_pct: number
  charter_capital_vnd: number | null
}

export interface BankOwnershipResponse {
  symbol: string
  major_shareholders: MajorShareholderItem[]
  insider_trades: InsiderTradeItem[]
  subsidiaries: SubsidiaryItem[]
}

export interface MarketIndexPoint {
  date: string
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface MarketIndicesResponse {
  start_date: string
  indices: Record<string, MarketIndexPoint[]>
}

export function fetchInvestorFlow(symbol: string, limit = 30, signal?: AbortSignal) {
  return fetchJson<InvestorFlowResponse>(
    `${API_BASE}/v1/market/bank/${encodeURIComponent(symbol)}/investor-flow?limit=${limit}`,
    signal
  )
}

export function fetchBankOwnership(symbol: string, signal?: AbortSignal) {
  return fetchJson<BankOwnershipResponse>(
    `${API_BASE}/v1/market/bank/${encodeURIComponent(symbol)}/ownership`,
    signal
  )
}

export function fetchMarketIndices(
  symbols: string[] = ['VNINDEX', 'VN30', 'VNFINLEAD'],
  startDate = '2023-01-01',
  signal?: AbortSignal
) {
  const params = new URLSearchParams({
    symbols: symbols.join(','),
    start_date: startDate,
  })
  return fetchJson<MarketIndicesResponse>(`${API_BASE}/v1/market/indices?${params.toString()}`, signal)
}

export function fetchBankBeta(symbol: string, signal?: AbortSignal) {
  return fetchJson<{ symbol: string; benchmark: string; beta_1y: number | null }>(
    `${API_BASE}/v1/market/bank/${encodeURIComponent(symbol)}/beta`,
    signal
  )
}

export function getFinancialsExportXlsxUrl(
  symbol: string,
  periodType: 'YEARLY' | 'QUARTERLY' = 'QUARTERLY',
  limitPeriods = 12
) {
  return `${API_BASE}/financials/${encodeURIComponent(symbol)}/export.xlsx?period_type=${periodType}&limit_periods=${limitPeriods}`
}

// ---------------------------------------------------------------------------
// Knowledge Graph & TCTD 2024 Compliance API (SPEC_25)
// ---------------------------------------------------------------------------

export type KgNodeLabel = 'BANK' | 'PERSON' | 'ENTERPRISE' | 'FUND' | 'REGULATOR'

export type KgEdgeType =
  | 'OWNS_1PCT'
  | 'HOLDS_SHARES'
  | 'INSIDER_OF'
  | 'RELATED_FAMILY'
  | 'RELATED_ORG'
  | 'SUBSIDIARY_OF'
  | 'TRANSACTED_IN'

export interface KgNodeItem {
  node_id: string
  node_label: KgNodeLabel | string
  display_name: string
  normalized_name: string
  primary_symbol: string
  board_group: string
  current_position: string
  is_current_leader: boolean
  is_shareholder_1pct: boolean
  is_hairball_leaf: boolean
  banks_connected_count: number
  tx_count: number
  tx_net_shares: number
  tx_latest_date: string
  pagerank_score: number
  betweenness_score: number
  leiden_community_id: number
  scc_component_id: number
  first_year: number
  last_year: number
  metrics_engine: string
}

export interface KgEdgeItem {
  edge_id: string
  source_id: string
  target_id: string
  edge_type: KgEdgeType | string
  bank_symbol: string
  relationship_label: string
  shares_latest: number | null
  ownership_pct_latest: number | null
  weight: number
  valid_from_year: number
  valid_to_year: number
  years_json: string
  source_table: string
  source_url: string
}

export interface KgCrossBridgeItem {
  entity_node_id: string
  display_name: string
  node_label: string
  bridge_type: string
  banks_count: number
  banks_json: string
  total_reported_pct_sum: number
  scc_component_id: number
  is_cycle: boolean
  cycle_path_json: string
  betweenness_score: number
  confidence_tier: string
}

export interface KgLeidenCommunitySummary {
  community_id: number
  node_count: number
  bank_symbols: string[]
  top_entity_name: string
}

export interface KgTctdComplianceItem {
  symbol: string
  as_of_date: string
  shareholder_node_id: string
  shareholder_name: string
  entity_type: string
  is_state_or_strategic_exempt: boolean
  pct_direct: number | null
  pct_related: number | null
  pct_total_group: number | null
  threshold_applied: string
  alert_level: 'OK' | 'DISCLOSURE_1PCT' | 'WARNING_NEAR_LIMIT' | 'BREACH_EXEMPT_STATE' | 'BREACH_REVIEW' | string
  source_url: string
  source_name: string
}

export interface KgGraphStats {
  visible_nodes: number
  visible_edges: number
  hidden_family_nodes: number
  total_historical_nodes: number
  total_bridges: number
  tctd_alert_count: number
  metrics_engine: string
}

export interface KgOverviewResponse {
  year: number
  min_banks: number
  include_state_orgs: boolean
  nodes: KgNodeItem[]
  edges: KgEdgeItem[]
  cross_bank_bridges: KgCrossBridgeItem[]
  leiden_communities: KgLeidenCommunitySummary[]
  stats: KgGraphStats
}

export interface KgBankGraphResponse {
  symbol: string
  year: number
  include_zero_share_relatives: boolean
  include_transactions_only: boolean
  board_group: string
  nodes: KgNodeItem[]
  edges: KgEdgeItem[]
  stats: KgGraphStats
}

export interface KgExpandResponse {
  center_node_id: string
  year: number
  nodes: KgNodeItem[]
  edges: KgEdgeItem[]
}

export interface KgComplianceResponse {
  symbol: string
  alert_level: string
  compliance_rows: KgTctdComplianceItem[]
  cross_bank_bridges: KgCrossBridgeItem[]
}

export interface KgInsiderTransactionItem {
  symbol: string
  trader_name: string
  relationship: string
  shares_before: number | null
  shares_after: number | null
  ownership_pct_after: number | null
  transaction_date: string
  reason: string
}

export interface KgNodeDetailResponse {
  node: KgNodeItem
  edges: KgEdgeItem[]
  compliance_records: KgTctdComplianceItem[]
  recent_transactions: KgInsiderTransactionItem[]
}

export function fetchGraphOverview(
  year = 2025,
  includeStateOrgs = true,
  minBanks = 2,
  signal?: AbortSignal
) {
  const params = new URLSearchParams({
    year: String(year),
    include_state_orgs: String(includeStateOrgs),
    min_banks: String(minBanks),
  })
  return fetchJson<KgOverviewResponse>(`${API_BASE}/graph/overview?${params.toString()}`, signal)
}

export function fetchBankGraph(
  symbol: string,
  options: {
    year?: number
    includeZeroShareRelatives?: boolean
    includeTransactionsOnly?: boolean
    boardGroup?: string
  } = {},
  signal?: AbortSignal
) {
  const params = new URLSearchParams({
    year: String(options.year ?? 2025),
    include_zero_share_relatives: String(Boolean(options.includeZeroShareRelatives)),
    include_transactions_only: String(Boolean(options.includeTransactionsOnly)),
    board_group: options.boardGroup || 'ALL',
  })
  return fetchJson<KgBankGraphResponse>(
    `${API_BASE}/graph/bank/${encodeURIComponent(symbol)}?${params.toString()}`,
    signal
  )
}

export function expandGraphNode(nodeId: string, year = 2025, signal?: AbortSignal) {
  return fetchJson<KgExpandResponse>(
    `${API_BASE}/graph/expand/${encodeURIComponent(nodeId)}?year=${year}`,
    signal
  )
}

export function fetchTctdCompliance(
  symbol = 'ALL',
  alertLevel = 'ALL',
  signal?: AbortSignal
) {
  const params = new URLSearchParams({ symbol, alert_level: alertLevel })
  return fetchJson<KgComplianceResponse>(`${API_BASE}/graph/compliance?${params.toString()}`, signal)
}

export function fetchGraphNodeDetail(nodeId: string, signal?: AbortSignal) {
  return fetchJson<KgNodeDetailResponse>(
    `${API_BASE}/graph/node/${encodeURIComponent(nodeId)}`,
    signal
  )
}

// ==============================================================================
// SPEC_31: REVERSE-ETL EMAIL DIGEST & INTRADAY EVENT ALERTING CLIENT
// ==============================================================================

export type AlertFrequency = 'DAILY' | 'WEEKLY' | 'ALERTS_ONLY'
export type AlertSubscriptionStatus = 'PENDING' | 'ACTIVE' | 'PAUSED' | 'UNSUBSCRIBED'

export interface AlertRulesConfig {
  price_change_pct: number
  volume_spike_ratio: number
  watch_negative_news: boolean
  watch_npl_news: boolean
  watch_ir_filings: boolean
}

export interface AlertPublicConfig {
  enabled: boolean
  max_symbols: number
  default_rules: AlertRulesConfig
  schedules_ict: {
    morning_digest: string
    weekly_digest: string
    intraday_watcher: string
  }
}

export interface AlertDeliveryHistoryItem {
  id: number
  job_type: string
  symbol: string | null
  trigger_tier: string | null
  subject: string
  status: 'PENDING' | 'SENDING' | 'SENT' | 'FAILED' | 'DEAD_LETTER'
  attempts: number
  created_at: string
  sent_at: string | null
}

export interface AlertSubscribeRequest {
  email: string
  symbols: string[]
  frequency: AlertFrequency
  intraday_enabled: boolean
  rules: AlertRulesConfig
}

export interface AlertSubscribeResponse {
  status: 'verification_sent'
  message: string
}

export interface AlertManageLinkResponse {
  status: 'manage_link_sent'
  message: string
}

export interface AlertConfirmResponse {
  status: AlertSubscriptionStatus
  email_masked: string
  symbols: string[]
  frequency: AlertFrequency
  intraday_enabled: boolean
  rules: AlertRulesConfig
  manage_token: string
}

export interface AlertManageResponse {
  status: AlertSubscriptionStatus
  email_masked: string
  symbols: string[]
  frequency: AlertFrequency
  intraday_enabled: boolean
  rules: AlertRulesConfig
  confirmed_at: string | null
  last_digest_sent_at: string | null
  preview_remaining_today: number
  delivery_history: AlertDeliveryHistoryItem[]
}

export interface AlertManagePatchRequest {
  token: string
  symbols?: string[]
  frequency?: AlertFrequency
  intraday_enabled?: boolean
  status?: 'ACTIVE' | 'PAUSED'
  rules?: Partial<AlertRulesConfig>
}

export interface AlertPreviewSendResponse {
  status: 'SENT'
  preview_remaining_today: number
  symbols_included: string[]
  snapshot_at: string
}

export interface AlertUnsubscribeResponse {
  status: 'UNSUBSCRIBED'
  message: string
}

export class AlertApiError extends Error {
  status: number
  code?: string

  constructor(message: string, status: number, code?: string) {
    super(message)
    this.name = 'AlertApiError'
    this.status = status
    this.code = code
  }
}

async function alertRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {}
  if (init?.body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  const res = await fetch(url, {
    ...init,
    headers: {
      ...headers,
      ...(init?.headers ?? {}),
    },
  })
  const text = await res.text()
  let parsed: Record<string, unknown> = {}
  if (text) {
    try {
      parsed = JSON.parse(text) as Record<string, unknown>
    } catch {
      parsed = {}
    }
  }
  if (!res.ok) {
    const detail =
      typeof parsed.detail === 'string'
        ? parsed.detail
        : typeof parsed.message === 'string'
        ? parsed.message
        : `Yêu cầu thất bại (HTTP ${res.status})`
    const code = typeof parsed.code === 'string' ? parsed.code : undefined
    throw new AlertApiError(detail, res.status, code)
  }
  return parsed as T
}

export function fetchAlertsPublicConfig(): Promise<AlertPublicConfig> {
  return alertRequest<AlertPublicConfig>(`${API_BASE}/v1/alerts/public-config`, { method: 'GET' })
}

export function subscribeEmailAlerts(payload: AlertSubscribeRequest): Promise<AlertSubscribeResponse> {
  return alertRequest<AlertSubscribeResponse>(`${API_BASE}/v1/alerts/subscriptions`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function requestManageLink(email: string): Promise<AlertManageLinkResponse> {
  return alertRequest<AlertManageLinkResponse>(`${API_BASE}/v1/alerts/manage-link`, {
    method: 'POST',
    body: JSON.stringify({ email }),
  })
}

export function confirmEmailAlert(token: string): Promise<AlertConfirmResponse> {
  return alertRequest<AlertConfirmResponse>(`${API_BASE}/v1/alerts/confirm`, {
    method: 'POST',
    body: JSON.stringify({ token }),
  })
}

export function fetchManageEmailAlert(token: string): Promise<AlertManageResponse> {
  return alertRequest<AlertManageResponse>(`${API_BASE}/v1/alerts/manage`, {
    method: 'GET',
    headers: { 'X-Alert-Token': token },
  })
}

export function patchManageEmailAlert(payload: AlertManagePatchRequest): Promise<AlertManageResponse> {
  return alertRequest<AlertManageResponse>(`${API_BASE}/v1/alerts/manage`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function unsubscribeEmailAlert(
  token: string,
  options?: { erase_email?: boolean }
): Promise<AlertUnsubscribeResponse> {
  const payload: Record<string, unknown> = { token }
  if (options?.erase_email !== undefined) {
    payload.erase_email = Boolean(options.erase_email)
  }
  return alertRequest<AlertUnsubscribeResponse>(`${API_BASE}/v1/alerts/unsubscribe`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function sendPreviewEmailAlert(token: string): Promise<AlertPreviewSendResponse> {
  return alertRequest<AlertPreviewSendResponse>(`${API_BASE}/v1/alerts/subscriptions/preview-send`, {
    method: 'POST',
    body: JSON.stringify({ token }),
  })
}





