import type {
  BankAuditLineageResponse,
  FinancialStatementRowItem,
} from '../api'

/**
 * Quantitative Financial Math Utilities
 * Wilder's RSI, Exponential Moving Average MACD (12, 26, 9), and Zero-Fake-Data terminal calculations.
 */

/**
 * Calculates Wilder's 14-period Relative Strength Index (RSI).
 * Returns null if series length < 15.
 * Returns 100 if average loss is 0 (all gains).
 */
export function normalizeSignedZero(value: number, epsilon = 1e-9): number {
  return Math.abs(value) < epsilon ? 0 : value
}

export function formatSignedPct(value: number | null | undefined, digits = 1): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  const rounded = Number(value.toFixed(digits))
  const clean = normalizeSignedZero(rounded)
  const formatted = Math.abs(clean).toFixed(digits)
  if (clean > 0) return `+${formatted}%`
  if (clean < 0) return `-${formatted}%`
  return `${formatted}%`
}

export function calculateRSI14(closes: number[]): number | null {
  if (!closes || closes.length < 15) return null
  let gains = 0
  let losses = 0
  for (let i = 1; i <= 14; i++) {
    const diff = closes[i] - closes[i - 1]
    if (diff >= 0) gains += diff
    else losses -= diff
  }
  let avgGain = gains / 14
  let avgLoss = losses / 14
  for (let i = 15; i < closes.length; i++) {
    const diff = closes[i] - closes[i - 1]
    avgGain = (avgGain * 13 + (diff > 0 ? diff : 0)) / 14
    avgLoss = (avgLoss * 13 + (diff < 0 ? -diff : 0)) / 14
  }
  if (avgLoss === 0) return avgGain === 0 ? 50 : 100
  const rs = avgGain / avgLoss
  return 100 - (100 / (1 + rs))
}

export interface MACDResult {
  macd: number
  signal: number
  hist: number
}

/**
 * Calculates MACD (12, 26, 9) using Exponential Moving Average.
 * Returns null if series length < 26.
 */
export function calculateMACD(closes: number[]): MACDResult | null {
  if (!closes || closes.length < 26) return null
  const k12 = 2 / (12 + 1)
  const k26 = 2 / (26 + 1)
  const k9 = 2 / (9 + 1)

  // Seed EMA12 using SMA of first 12 bars (indices 0..11)
  let ema12 = closes.slice(0, 12).reduce((a, b) => a + b, 0) / 12
  // Smooth EMA12 from index 12 up to index 24
  for (let i = 12; i < 25; i++) {
    ema12 = closes[i] * k12 + ema12 * (1 - k12)
  }

  // Seed EMA26 using SMA of first 26 bars (indices 0..25)
  let ema26 = closes.slice(0, 26).reduce((a, b) => a + b, 0) / 26
  // Update EMA12 for index 25
  ema12 = closes[25] * k12 + ema12 * (1 - k12)

  // MACD line starts at bar index 25 (the 26th bar)
  const macdLine: number[] = [ema12 - ema26]

  // Smooth both EMA12 and EMA26 continuously for index 26 onwards
  for (let i = 26; i < closes.length; i++) {
    ema12 = closes[i] * k12 + ema12 * (1 - k12)
    ema26 = closes[i] * k26 + ema26 * (1 - k26)
    macdLine.push(ema12 - ema26)
  }
  if (macdLine.length === 0) return null
  if (macdLine.length < 9) {
    const lastM = macdLine[macdLine.length - 1]
    return { macd: lastM, signal: lastM, hist: 0 }
  }
  let signal = macdLine.slice(0, 9).reduce((a, b) => a + b, 0) / 9
  for (let i = 9; i < macdLine.length; i++) {
    signal = macdLine[i] * k9 + signal * (1 - k9)
  }
  const currentMacd = macdLine[macdLine.length - 1]
  return { macd: currentMacd, signal, hist: currentMacd - signal }
}

/**
 * Computes close price position within intraday/session [low, high] range as percentage [0, 100].
 * Returns null if high <= low or inputs are missing.
 */
export function computeSessionRangePosition(
  low: number | null | undefined,
  high: number | null | undefined,
  close: number | null | undefined
): number | null {
  if (
    typeof low !== 'number' ||
    typeof high !== 'number' ||
    typeof close !== 'number' ||
    !Number.isFinite(low) ||
    !Number.isFinite(high) ||
    !Number.isFinite(close) ||
    high <= low
  ) {
    return null
  }
  const pct = ((close - low) / (high - low)) * 100
  return Math.max(0, Math.min(100, pct))
}

export interface TargetPbValuationParams {
  closePrice: number | null | undefined
  currentPb: number | null | undefined
  roePct?: number | null
  targetPb: number
}

export interface TargetPbValuationResult {
  impliedBvpsThousandVnd: number
  impliedPriceThousandVnd: number
  upsidePct: number
  impliedPe: number | null
}

/**
 * Computes implied BVPS, target share price, upside %, and implied P/E from P/B multiple scenario.
 * Returns null when real close price or current P/B is missing or non-positive.
 */
export function computeTargetPbValuation({
  closePrice,
  currentPb,
  roePct,
  targetPb,
}: TargetPbValuationParams): TargetPbValuationResult | null {
  if (
    typeof closePrice !== 'number' ||
    typeof currentPb !== 'number' ||
    typeof targetPb !== 'number' ||
    !Number.isFinite(closePrice) ||
    !Number.isFinite(currentPb) ||
    !Number.isFinite(targetPb) ||
    closePrice <= 0 ||
    currentPb <= 0 ||
    targetPb <= 0
  ) {
    return null
  }

  const impliedBvpsThousandVnd = closePrice / currentPb
  const impliedPriceThousandVnd = impliedBvpsThousandVnd * targetPb
  const upsidePct = ((impliedPriceThousandVnd - closePrice) / closePrice) * 100
  const impliedPe =
    typeof roePct === 'number' && Number.isFinite(roePct) && roePct > 0
      ? targetPb / (roePct / 100)
      : null

  return {
    impliedBvpsThousandVnd,
    impliedPriceThousandVnd,
    upsidePct,
    impliedPe,
  }
}

export interface SessionVolumeFlowBar {
  open?: number | null
  close?: number | null
  volume?: number | null
}

export interface SessionVolumeFlowResult {
  sessionCount: number
  upSessions: number
  downSessions: number
  upVolume: number
  downVolume: number
  totalVolume: number
  netFlowVolume: number
  upSharePct: number
}

/**
 * Computes session up/down volume dominance from real OHLCV bars without order book fabrication.
 */
export function computeSessionVolumeFlow(
  bars: ReadonlyArray<SessionVolumeFlowBar>
): SessionVolumeFlowResult | null {
  if (!bars || bars.length === 0) return null

  let sessionCount = 0
  let upSessions = 0
  let downSessions = 0
  let upVolume = 0
  let downVolume = 0

  for (const bar of bars) {
    if (
      typeof bar.open !== 'number' ||
      typeof bar.close !== 'number' ||
      typeof bar.volume !== 'number' ||
      !Number.isFinite(bar.open) ||
      !Number.isFinite(bar.close) ||
      !Number.isFinite(bar.volume) ||
      bar.volume < 0
    ) {
      continue
    }
    sessionCount += 1
    if (bar.close >= bar.open) {
      upSessions += 1
      upVolume += bar.volume
    } else {
      downSessions += 1
      downVolume += bar.volume
    }
  }

  if (sessionCount === 0) return null

  const totalVolume = upVolume + downVolume
  const netFlowVolume = upVolume - downVolume
  const upSharePct = totalVolume > 0 ? (upVolume / totalVolume) * 100 : 0

  return {
    sessionCount,
    upSessions,
    downSessions,
    upVolume,
    downVolume,
    totalVolume,
    netFlowVolume,
    upSharePct,
  }
}

const INVALID_AUDIT_TOKENS = new Set([
  '',
  'OTHER',
  'UNKNOWN',
  'UNKNOWN_SCANNED',
  'NONE',
  'NULL',
  'N/A',
  'NA',
  'CHƯA XÁC ĐỊNH',
  'CHUA XAC DINH',
])

function isValidGovernanceToken(val: string | null | undefined): val is string {
  if (typeof val !== 'string') return false
  const normalized = val.trim().toUpperCase()
  return !INVALID_AUDIT_TOKENS.has(normalized)
}

export function formatAuditOpinionLabel(rawOpinion: string): string {
  const upper = rawOpinion.trim().toUpperCase()
  if (upper === 'UNQUALIFIED' || upper.includes('CHẤP NHẬN TOÀN PHẦN')) {
    return 'Chấp nhận toàn phần (Unqualified)'
  }
  if (upper === 'QUALIFIED' || upper.includes('NGOẠI TRỪ')) {
    return 'Chấp nhận từng phần / Ngoại trừ (Qualified)'
  }
  if (upper === 'ADVERSE') {
    return 'Ý kiến trái ngược (Adverse)'
  }
  if (upper === 'DISCLAIMER') {
    return 'Từ chối đưa ra ý kiến (Disclaimer)'
  }
  return rawOpinion.trim()
}

export interface GovernanceAuditSummary {
  auditorLabel: string
  opinionLabel: string
  fiscalYear: number | null
  totalOcrPages: number
}

/**
 * Resolves auditor and VSA opinion strictly from DB audit traces; returns 'Chưa công bố' when unavailable.
 */
export function resolveGovernanceAuditSummary(
  audit: BankAuditLineageResponse | null | undefined
): GovernanceAuditSummary {
  if (!audit) {
    return {
      auditorLabel: 'Chưa công bố',
      opinionLabel: 'Chưa công bố',
      fiscalYear: null,
      totalOcrPages: 0,
    }
  }

  let resolvedAuditor: string | null = isValidGovernanceToken(audit.latest_auditor)
    ? audit.latest_auditor.trim()
    : null

  if (!resolvedAuditor && Array.isArray(audit.filing_traces)) {
    for (const trace of audit.filing_traces) {
      if (isValidGovernanceToken(trace.auditor_name)) {
        resolvedAuditor = trace.auditor_name.trim()
        break
      }
    }
  }

  if (!resolvedAuditor && Array.isArray(audit.camels_traces)) {
    for (const trace of audit.camels_traces) {
      if (isValidGovernanceToken(trace.auditor_name)) {
        resolvedAuditor = trace.auditor_name.trim()
        break
      }
    }
  }

  let resolvedOpinion: string | null = isValidGovernanceToken(audit.latest_opinion)
    ? audit.latest_opinion.trim()
    : null

  if (!resolvedOpinion && Array.isArray(audit.filing_traces)) {
    for (const trace of audit.filing_traces) {
      if (isValidGovernanceToken(trace.audit_opinion_type)) {
        resolvedOpinion = trace.audit_opinion_type.trim()
        break
      }
    }
  }

  return {
    auditorLabel: resolvedAuditor ?? 'Chưa công bố',
    opinionLabel: resolvedOpinion ? formatAuditOpinionLabel(resolvedOpinion) : 'Chưa công bố',
    fiscalYear: audit.latest_fiscal_year ?? null,
    totalOcrPages: audit.total_ocr_pages ?? 0,
  }
}

export interface AllocationSegment {
  key: string
  label: string
  value: number
  pct: number
  color: string
}

export interface AllocationBreakdownResult {
  period: string
  mode: 'ASSETS' | 'FUNDING'
  totalValue: number
  segments: AllocationSegment[]
}

function findStatementRowValue(
  rows: ReadonlyArray<FinancialStatementRowItem>,
  period: string,
  codes: ReadonlyArray<string>,
  nameMatchers: ReadonlyArray<RegExp> = []
): number {
  for (const code of codes) {
    const byCode = rows.find((r) => r.item_code === code)
    if (byCode && typeof byCode.values?.[period] === 'number' && Number.isFinite(byCode.values[period])) {
      return Math.max(0, Math.abs(byCode.values[period] as number))
    }
  }
  for (const matcher of nameMatchers) {
    const byName = rows.find((r) => matcher.test(r.item_name))
    if (byName && typeof byName.values?.[period] === 'number' && Number.isFinite(byName.values[period])) {
      return Math.max(0, Math.abs(byName.values[period] as number))
    }
  }
  return 0
}

/**
 * Computes normalized 100% Asset Allocation or Funding Allocation segments from SBV Balance Sheet rows.
 * Only splits customer deposits into CASA vs Term when valid positive casaPct is provided.
 */
export function computeAllocationSegments(
  rows: ReadonlyArray<FinancialStatementRowItem>,
  period: string,
  mode: 'ASSETS' | 'FUNDING',
  casaPct?: number | null
): AllocationBreakdownResult | null {
  if (!rows || rows.length === 0 || !period) return null

  if (mode === 'ASSETS') {
    const totalAssets = findStatementRowValue(
      rows,
      period,
      ['BS_21c590d125'],
      [/^TỔNG TÀI SẢN CÓ$/i, /TỔNG CỘNG TÀI SẢN/i]
    )
    if (totalAssets <= 0) return null

    const loans = findStatementRowValue(
      rows,
      period,
      ['BS_71d1924f81'],
      [/^VI\.\s*Cho vay khách hàng/i]
    )
    const invSecurities = findStatementRowValue(
      rows,
      period,
      ['BS_58191240ea', 'BS_de63c964fe'],
      [/^VIII\.\s*Chứng khoán đầu tư/i, /^Chứng khoán đầu tư$/i]
    )
    const tradingSecurities = findStatementRowValue(
      rows,
      period,
      ['BS_9e9d2cb9eb', 'BS_a39274ca6a'],
      [/^IV\.\s*Chứng khoán kinh doanh/i, /^Chứng khoán kinh doanh$/i]
    )
    const securities = invSecurities + tradingSecurities

    const sbvDeposits = findStatementRowValue(
      rows,
      period,
      ['BS_0fde3876a5'],
      [/^II\.\s*Tiền gửi tại Ngân hàng Nhà nước/i]
    )
    const interbankAssets = findStatementRowValue(
      rows,
      period,
      ['BS_46c2b80e12'],
      [/^III\.\s*Tiền gửi và cho vay các tổ chức tín dụng khác/i]
    )
    const liquidityAndInterbank = sbvDeposits + interbankAssets

    const accountedSum = loans + securities + liquidityAndInterbank
    const baseTotal = Math.max(totalAssets, accountedSum)
    const otherAssets = Math.max(0, baseTotal - accountedSum)

    const rawSegments: Array<Omit<AllocationSegment, 'pct'>> = [
      { key: 'loans', label: 'Cho vay khách hàng', value: loans, color: '#ff8a3d' },
      { key: 'securities', label: 'Chứng khoán đầu tư & KD', value: securities, color: '#f0b541' },
      { key: 'interbank', label: 'NHNN & Cho vay TCTD khác', value: liquidityAndInterbank, color: '#35d49a' },
      { key: 'other_assets', label: 'Tài sản Có khác', value: otherAssets, color: '#64748b' },
    ]

    return {
      period,
      mode,
      totalValue: baseTotal,
      segments: rawSegments.map((seg) => ({
        ...seg,
        pct: baseTotal > 0 ? (seg.value / baseTotal) * 100 : 0,
      })),
    }
  }

  // FUNDING mode
  const totalSources =
    findStatementRowValue(rows, period, ['BS_6ce46a8738'], [/TỔNG NỢ PHẢI TRẢ VÀ VỐN CHỦ SỞ HỮU/i]) ||
    findStatementRowValue(rows, period, ['BS_21c590d125'], [/^TỔNG TÀI SẢN CÓ$/i])
  if (totalSources <= 0) return null

  const deposits = findStatementRowValue(
    rows,
    period,
    ['BS_44e3331dd6'],
    [/^III\.\s*Tiền gửi của khách hàng/i]
  )
  const valuablePapers = findStatementRowValue(
    rows,
    period,
    ['BS_80d4cc3e55'],
    [/^VI\.\s*Phát hành giấy tờ có giá/i]
  )
  const interbankDebt =
    findStatementRowValue(rows, period, ['BS_6d3e633b54'], [/^II\.\s*Tiền gửi và vay các tổ chức tín dụng khác/i]) +
    findStatementRowValue(rows, period, ['BS_b760f3c1c6'], [/^I\.\s*Các khoản nợ chính phủ và Ngân hàng Nhà nước/i])
  const equity = findStatementRowValue(
    rows,
    period,
    ['BS_1dd052ade7'],
    [/^VIII\.\s*Vốn chủ sở hữu/i]
  )

  const depositParts: Array<Omit<AllocationSegment, 'pct'>> = []
  if (typeof casaPct === 'number' && Number.isFinite(casaPct) && casaPct > 0) {
    const casaRatio = Math.max(0, Math.min(1, casaPct / 100))
    const casaVal = deposits * casaRatio
    const termVal = deposits * (1 - casaRatio)
    depositParts.push(
      { key: 'casa', label: 'Tiền gửi không kỳ hạn (CASA)', value: casaVal, color: '#35d49a' },
      { key: 'term_deposits', label: 'Tiền gửi có kỳ hạn', value: termVal, color: '#ff8a3d' }
    )
  } else {
    depositParts.push({
      key: 'customer_deposits',
      label: 'Tiền gửi khách hàng',
      value: deposits,
      color: '#ff8a3d',
    })
  }

  const accountedSum = deposits + valuablePapers + interbankDebt + equity
  const baseTotal = Math.max(totalSources, accountedSum)
  const otherLiabilities = Math.max(0, baseTotal - accountedSum)

  const rawSegments: Array<Omit<AllocationSegment, 'pct'>> = [
    ...depositParts,
    { key: 'valuable_papers', label: 'Giấy tờ có giá', value: valuablePapers, color: '#f0b541' },
    { key: 'interbank_debt', label: 'Nợ NHNN & TCTD khác', value: interbankDebt, color: '#38bdf8' },
    { key: 'equity', label: 'Vốn chủ sở hữu', value: equity, color: '#94a3b8' },
  ]

  if (otherLiabilities > 0) {
    rawSegments.push({
      key: 'other_liabilities',
      label: 'Công nợ & Nguồn khác',
      value: otherLiabilities,
      color: '#475569',
    })
  }

  return {
    period,
    mode,
    totalValue: baseTotal,
    segments: rawSegments.map((seg) => ({
      ...seg,
      pct: baseTotal > 0 ? (seg.value / baseTotal) * 100 : 0,
    })),
  }
}
