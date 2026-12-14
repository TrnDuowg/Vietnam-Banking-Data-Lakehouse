import type {
  CatalogOverviewResponse,
  PipelineTelemetryResponse,
  PipelineTopologyNodeMetadata,
} from '../../api/types'

export type FlowPipelineStream = 'ALL' | 'MARKET' | 'NEWS' | 'DOCS' | 'QUANT_ML'

export interface FlowNodeSpec {
  nodeId: string
  column: 1 | 2 | 3 | 4 | 5
  stream: FlowPipelineStream | 'MULTI'
  inPortId?: string
  outPortIds: string[]
  metadata: PipelineTopologyNodeMetadata
}

export interface FlowEdgeSpec {
  id: string
  fromPort: string
  toPort: string
  fromNode: string
  toNode: string
  stream: FlowPipelineStream | 'MULTI'
  variant: 'pass' | 'gold' | 'quarantine' | 'quant'
  duration: string
}

export function buildTableCountMap(overview?: CatalogOverviewResponse): Record<string, number> {
  const map: Record<string, number> = {}
  if (!overview?.schemas) return map
  for (const s of overview.schemas) {
    for (const t of s.tables) {
      map[`${t.schema_name}.${t.table_name}`] = t.row_count
    }
  }
  return map
}

export function calcFlowDuration(throughput: number): string {
  if (!throughput || throughput <= 0) return '3.0s'
  const dur = Math.max(1.0, Math.min(4.8, 7.0 / (Math.log10(throughput + 1) + 1)))
  return `${dur.toFixed(2)}s`
}

export function buildPipelineTopology(
  telemetry?: PipelineTelemetryResponse,
  catalogOverview?: CatalogOverviewResponse
): {
  nodes: FlowNodeSpec[]
  edges: FlowEdgeSpec[]
  totalThroughput: number
  hasLiveTelemetry: boolean
} {
  const tableCounts = buildTableCountMap(catalogOverview)
  const hasLiveTelemetry = Boolean(telemetry)

  const findJob = (id: string) => telemetry?.jobs?.find((j) => j.job_id === id)
  const findGate = (id: string) => telemetry?.dq_gates?.find((g) => g.gate_id === id)

  const mktJob = findJob('job_market_bars_daily')
  const newsJob = findJob('job_news_crawler')
  const pdfJob = findJob('job_pdf_processor')
  const finJob = findJob('job_financial_extractor')
  const macroJob = findJob('job_macro_ingestion')
  const taJob = findJob('job_ta_verification_lab')
  const fcJob = findJob('job_ts_forecast_walkforward')
  const mlJob = findJob('job_news_ml_calibration')
  const gateOutlier = findGate('gate_outlier_winsorization')
  const gateBalance = findGate('gate_balance_sheet_balance')

  const dlqCounts = telemetry?.quarantine_counts ?? {}
  const totalDlq = Object.values(dlqCounts).reduce((acc, v) => acc + (Number(v) || 0), 0)

  const cnt = (fqtn: string, jobVal?: number): number =>
    jobVal ?? tableCounts[fqtn] ?? 0

  const statusOf = (jobStatus?: string): PipelineTopologyNodeMetadata['status'] => {
    if (!jobStatus) return 'IDLE'
    if (jobStatus === 'FAILED') return 'FAILED'
    if (jobStatus === 'RUNNING' || jobStatus === 'QUEUED') return 'WARNING'
    return 'HEALTHY'
  }

  const mktTp = mktJob?.throughput_records_sec ?? 0
  const newsTp = newsJob?.throughput_records_sec ?? 0
  const finTp = finJob?.throughput_records_sec ?? 0
  const taTp = taJob?.throughput_records_sec ?? 0
  const totalThroughput = Math.round(mktTp + newsTp + finTp + taTp)

  const nodes: FlowNodeSpec[] = [
    // Column 1: External Sources
    {
      nodeId: 'src_broker_api',
      column: 1,
      stream: 'MARKET',
      outPortIds: ['out_src_broker'],
      metadata: {
        nodeId: 'src_broker_api',
        name: 'Entrade, VNDirect & CafeF Flow',
        layer: 'SOURCE',
        type: 'INGRESS_SOURCE',
        recordCount: cnt('bronze.market_bars', mktJob?.records_processed),
        throughputRecordsSec: mktTp,
        status: statusOf(mktJob?.status),
        description: 'Thu thập nến OHLCV 27 ngân hàng (1D/1H/5m), VNINDEX/VN30/VNFINLEAD và dòng tiền NĐTNN/Tự doanh.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
    {
      nodeId: 'src_news_crawlers',
      column: 1,
      stream: 'NEWS',
      outPortIds: ['out_src_news'],
      metadata: {
        nodeId: 'src_news_crawlers',
        name: 'Báo chí Tài chính & SBV/WiChart',
        layer: 'SOURCE',
        type: 'INGRESS_SOURCE',
        recordCount: cnt('bronze.news_articles', newsJob?.records_processed) + cnt('bronze.macro_indicators', macroJob?.records_processed),
        throughputRecordsSec: newsTp,
        status: statusOf(newsJob?.status),
        description: 'Thu thập tin tức CafeF, Vietstock, VnEconomy cùng đường cong TPCP HNX & WiChart VNIBOR.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
    {
      nodeId: 'src_ir_pdf_vault',
      column: 1,
      stream: 'DOCS',
      outPortIds: ['out_src_ir'],
      metadata: {
        nodeId: 'src_ir_pdf_vault',
        name: 'BCTC CafeF V2 & Kho IR PDF (21 GB)',
        layer: 'SOURCE',
        type: 'INGRESS_SOURCE',
        recordCount: cnt('bronze.financial_statements') + cnt('bronze.ir_filings_metadata', pdfJob?.records_processed),
        throughputRecordsSec: finTp,
        status: statusOf(finJob?.status),
        description: 'BCTC số hóa CĐKT/KQKD/LCTT, cổ đông lớn/nội bộ và tệp PDF công bố thông tin kiểm định SHA-256.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },

    // Column 2: Bronze Immutable Layer
    {
      nodeId: 'brz_market_bars',
      column: 2,
      stream: 'MARKET',
      inPortId: 'in_brz_market',
      outPortIds: ['out_brz_market'],
      metadata: {
        nodeId: 'brz_market_bars',
        name: 'bronze.market_bars',
        layer: 'BRONZE',
        type: 'BRONZE_TABLE',
        targetSchema: 'bronze',
        targetTable: 'market_bars',
        recordCount: cnt('bronze.market_bars', mktJob?.records_processed),
        status: statusOf(mktJob?.status),
        description: 'Bảng nến gốc bất biến kèm Audit Envelope 6 trường từ Broker API.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
    {
      nodeId: 'brz_news_raw',
      column: 2,
      stream: 'NEWS',
      inPortId: 'in_brz_news',
      outPortIds: ['out_brz_news'],
      metadata: {
        nodeId: 'brz_news_raw',
        name: 'bronze.news & macro_indicators',
        layer: 'BRONZE',
        type: 'BRONZE_TABLE',
        targetSchema: 'bronze',
        targetTable: 'news_articles',
        recordCount: cnt('bronze.news_articles', newsJob?.records_processed) + cnt('bronze.macro_indicators'),
        status: statusOf(newsJob?.status),
        description: 'Tin tức báo chí đa nguồn và chuỗi vĩ mô tiền tệ thô (TPCP, VNIBOR, tỷ giá).',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
    {
      nodeId: 'brz_bctc_raw',
      column: 2,
      stream: 'DOCS',
      inPortId: 'in_brz_bctc',
      outPortIds: ['out_brz_bctc'],
      metadata: {
        nodeId: 'brz_bctc_raw',
        name: 'bronze.financial_statements & PDF',
        layer: 'BRONZE',
        type: 'BRONZE_TABLE',
        targetSchema: 'bronze',
        targetTable: 'financial_statements',
        recordCount: cnt('bronze.financial_statements') + cnt('bronze.ir_filings_metadata'),
        status: statusOf(pdfJob?.status),
        description: 'BCTC hợp nhất 2008–2026 và metadata 12.176 hồ sơ PDF gốc.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },

    // Column 3: 5-Gate DQ Firewall
    {
      nodeId: 'gate_composite_firewall',
      column: 3,
      stream: 'MULTI',
      inPortId: 'in_gate_all',
      outPortIds: ['out_gate_pass', 'out_gate_dlq'],
      metadata: {
        nodeId: 'gate_composite_firewall',
        name: '5 Cổng DQ Firewall & As-Of Guard',
        layer: 'GATEWAY',
        type: 'DQ_GATE',
        recordCount: gateOutlier?.passed_count ?? cnt('silver.market_bars_clean'),
        passRatePct: gateOutlier?.pass_rate_pct ?? 100,
        quarantinedCount: totalDlq,
        status: totalDlq > 0 ? 'HEALTHY' : 'IDLE',
        description: 'Kiểm định Null, Dedup, biên độ trần/sàn, chia tách 1000x, chống đảo ngược TPCP giả và cân bằng kế toán.',
        deepLinks: { quarantineViewHref: '/pipeline' },
      },
    },

    // Column 4: Silver Clean & Quarantine DLQ
    {
      nodeId: 'slv_market_clean',
      column: 4,
      stream: 'MARKET',
      inPortId: 'in_slv_market',
      outPortIds: ['out_slv_market'],
      metadata: {
        nodeId: 'slv_market_clean',
        name: 'silver.market_bars & macro_aligned',
        layer: 'SILVER',
        type: 'SILVER_TABLE',
        targetSchema: 'silver',
        targetTable: 'market_bars_clean',
        recordCount: cnt('silver.market_bars_clean', gateOutlier?.passed_count) + cnt('silver.macro_daily_aligned', macroJob?.records_processed),
        passRatePct: gateOutlier?.pass_rate_pct,
        status: 'HEALTHY',
        description: 'Chuỗi giá chuẩn hóa nghìn VND, chống Lookahead vĩ mô (Svensson + Capped LOCF) và nến sạch.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
    {
      nodeId: 'slv_fin_std',
      column: 4,
      stream: 'DOCS',
      inPortId: 'in_slv_bctc',
      outPortIds: ['out_slv_bctc'],
      metadata: {
        nodeId: 'slv_fin_std',
        name: 'silver.financials, CAMELS & OCR',
        layer: 'SILVER',
        type: 'SILVER_TABLE',
        targetSchema: 'silver',
        targetTable: 'financial_statements_std',
        recordCount: cnt('silver.financial_statements_std', gateBalance?.passed_count) + cnt('silver.filing_ocr_pages'),
        passRatePct: gateBalance?.pass_rate_pct,
        status: 'HEALTHY',
        description: 'BCTC CĐKT/KQKD/LCTT chuẩn SBV, CAMELS 4Q TTM, 66k trang OCR và tin tức đã lọc nhiễu.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
    {
      nodeId: 'dlq_quarantine_zone',
      column: 4,
      stream: 'MULTI',
      inPortId: 'in_dlq',
      outPortIds: [],
      metadata: {
        nodeId: 'dlq_quarantine_zone',
        name: 'Quarantine DLQ (5 Phân vùng)',
        layer: 'QUARANTINE',
        type: 'QUARANTINE_DLQ',
        targetSchema: 'quarantine',
        targetTable: 'market_bars',
        recordCount: totalDlq,
        quarantinedCount: totalDlq,
        status: totalDlq > 0 ? 'WARNING' : 'HEALTHY',
        description: 'Kho cách ly bản ghi vi phạm ở 5 bảng: market_bars, news_articles, financial_items, ir_filings, macro_indicators.',
        deepLinks: { quarantineViewHref: '/pipeline' },
      },
    },

    // Column 5: Gold Star Schema, Quant Lab & Serving
    {
      nodeId: 'gld_core_serving',
      column: 5,
      stream: 'MULTI',
      inPortId: 'in_gld_core',
      outPortIds: [],
      metadata: {
        nodeId: 'gld_core_serving',
        name: 'Gold Star Schema, Flow & Indices',
        layer: 'GOLD',
        type: 'GOLD_FEATURE',
        targetSchema: 'gold',
        targetTable: 'fact_bank_features',
        recordCount: cnt('gold.fact_bank_features') + cnt('gold.fact_investor_flow') + cnt('gold.fact_market_indices'),
        status: statusOf(finJob?.status),
        description: 'Feature Store đồng bộ Hive partition, Khối ngoại/Tự doanh (SPEC_22), VNINDEX/VN30/VNFINLEAD & BCTC/CAMELS.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
    {
      nodeId: 'gld_quant_ml',
      column: 5,
      stream: 'QUANT_ML',
      inPortId: 'in_gld_quant',
      outPortIds: [],
      metadata: {
        nodeId: 'gld_quant_ml',
        name: 'Gold Quant TA, Forecast & News ML',
        layer: 'GOLD',
        type: 'GOLD_FEATURE',
        targetSchema: 'gold',
        targetTable: 'ta_model_scorecard',
        recordCount: cnt('gold.ta_model_scorecard', taJob?.records_processed) + cnt('gold.ta_forecast_paths', fcJob?.records_processed) + cnt('gold.news_ml_scores', mlJob?.records_processed),
        status: statusOf(taJob?.status),
        description: 'Tầng định lượng SPEC_19–21: 65 mô hình TA (SPA/MCS/FDR/PBO), Walk-Forward ACI Fan Chart & News ML Calibration.',
        deepLinks: { catalogViewHref: '/catalog' },
      },
    },
  ]

  const mktDur = calcFlowDuration(mktTp)
  const newsDur = calcFlowDuration(newsTp)

  const edges: FlowEdgeSpec[] = [
    { id: 'c1', fromPort: 'out_src_broker', toPort: 'in_brz_market', fromNode: 'src_broker_api', toNode: 'brz_market_bars', stream: 'MARKET', variant: 'pass', duration: mktDur },
    { id: 'c2', fromPort: 'out_src_news', toPort: 'in_brz_news', fromNode: 'src_news_crawlers', toNode: 'brz_news_raw', stream: 'NEWS', variant: 'pass', duration: newsDur },
    { id: 'c3', fromPort: 'out_src_ir', toPort: 'in_brz_bctc', fromNode: 'src_ir_pdf_vault', toNode: 'brz_bctc_raw', stream: 'DOCS', variant: 'pass', duration: '2.8s' },
    { id: 'c4', fromPort: 'out_brz_market', toPort: 'in_gate_all', fromNode: 'brz_market_bars', toNode: 'gate_composite_firewall', stream: 'MARKET', variant: 'pass', duration: mktDur },
    { id: 'c5', fromPort: 'out_brz_news', toPort: 'in_gate_all', fromNode: 'brz_news_raw', toNode: 'gate_composite_firewall', stream: 'NEWS', variant: 'pass', duration: newsDur },
    { id: 'c6', fromPort: 'out_brz_bctc', toPort: 'in_gate_all', fromNode: 'brz_bctc_raw', toNode: 'gate_composite_firewall', stream: 'DOCS', variant: 'pass', duration: '2.9s' },
    { id: 'c7', fromPort: 'out_gate_pass', toPort: 'in_slv_market', fromNode: 'gate_composite_firewall', toNode: 'slv_market_clean', stream: 'MARKET', variant: 'pass', duration: '1.8s' },
    { id: 'c8', fromPort: 'out_gate_pass', toPort: 'in_slv_bctc', fromNode: 'gate_composite_firewall', toNode: 'slv_fin_std', stream: 'DOCS', variant: 'pass', duration: '2.0s' },
    { id: 'c9', fromPort: 'out_gate_dlq', toPort: 'in_dlq', fromNode: 'gate_composite_firewall', toNode: 'dlq_quarantine_zone', stream: 'MULTI', variant: 'quarantine', duration: '2.3s' },
    { id: 'c10', fromPort: 'out_slv_market', toPort: 'in_gld_core', fromNode: 'slv_market_clean', toNode: 'gld_core_serving', stream: 'MARKET', variant: 'gold', duration: '1.9s' },
    { id: 'c11', fromPort: 'out_slv_bctc', toPort: 'in_gld_core', fromNode: 'slv_fin_std', toNode: 'gld_core_serving', stream: 'DOCS', variant: 'gold', duration: '2.1s' },
    { id: 'c12', fromPort: 'out_slv_market', toPort: 'in_gld_quant', fromNode: 'slv_market_clean', toNode: 'gld_quant_ml', stream: 'QUANT_ML', variant: 'quant', duration: '1.7s' },
    { id: 'c13', fromPort: 'out_slv_bctc', toPort: 'in_gld_quant', fromNode: 'slv_fin_std', toNode: 'gld_quant_ml', stream: 'QUANT_ML', variant: 'quant', duration: '2.2s' },
  ]

  return { nodes, edges, totalThroughput, hasLiveTelemetry }
}
