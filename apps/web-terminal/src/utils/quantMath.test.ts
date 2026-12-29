import { describe, it, expect } from 'vitest'
import {
  calculateRSI14,
  calculateMACD,
  computeSessionRangePosition,
  computeTargetPbValuation,
  computeSessionVolumeFlow,
  resolveGovernanceAuditSummary,
  computeAllocationSegments,
  formatSignedPct,
} from './quantMath'
import type { FinancialStatementRowItem } from '../api'

describe('quantMath - Wilder RSI 14', () => {
  it('returns null when closes array has fewer than 15 elements', () => {
    expect(calculateRSI14([])).toBeNull()
    expect(calculateRSI14([10, 11, 12])).toBeNull()
    expect(calculateRSI14(Array.from({ length: 14 }, (_, i) => 10 + i))).toBeNull()
  })

  it('returns 50 when price series is flat (both gains and losses = 0)', () => {
    const flatPrices = Array.from({ length: 30 }, () => 50)
    const rsi = calculateRSI14(flatPrices)
    expect(rsi).toBe(50)
  })

  it('returns 100 when all price movements are gains (loss = 0)', () => {
    const upwardPrices = Array.from({ length: 30 }, (_, i) => 10 + i * 2)
    const rsi = calculateRSI14(upwardPrices)
    expect(rsi).toBe(100)
  })

  it('returns a valid RSI between 0 and 100 for fluctuating prices', () => {
    const oscillating = [
      20, 22, 21, 23, 22, 24, 23, 25, 24, 26,
      25, 27, 26, 28, 27, 26, 25, 24, 23, 22,
      21, 22, 23, 24, 25, 26, 27, 28, 29, 30
    ]
    const rsi = calculateRSI14(oscillating)
    expect(rsi).not.toBeNull()
    expect(rsi!).toBeGreaterThan(0)
    expect(rsi!).toBeLessThan(100)
  })

  it('returns very low RSI for consistently falling prices', () => {
    const downwardPrices = Array.from({ length: 30 }, (_, i) => 100 - i * 2)
    const rsi = calculateRSI14(downwardPrices)
    expect(rsi).not.toBeNull()
    expect(rsi!).toBeLessThan(10)
  })
})

describe('quantMath - MACD (12, 26, 9)', () => {
  it('returns null when closes array has fewer than 26 elements', () => {
    expect(calculateMACD([])).toBeNull()
    expect(calculateMACD(Array.from({ length: 25 }, (_, i) => 50 + i))).toBeNull()
  })

  it('calculates zero MACD and signal for flat price series', () => {
    const flatPrices = Array.from({ length: 40 }, () => 50)
    const result = calculateMACD(flatPrices)
    expect(result).not.toBeNull()
    expect(result!.macd).toBeCloseTo(0, 5)
    expect(result!.signal).toBeCloseTo(0, 5)
    expect(result!.hist).toBeCloseTo(0, 5)
  })

  it('satisfies hist = macd - signal invariant for dynamic prices', () => {
    const dynamicPrices = Array.from({ length: 50 }, (_, i) => 20 + Math.sin(i) * 5 + i * 0.5)
    const result = calculateMACD(dynamicPrices)
    expect(result).not.toBeNull()
    expect(result!.hist).toBeCloseTo(result!.macd - result!.signal, 6)
  })

  it('correctly smooths intermediate bars without dropping indices 12-25', () => {
    // Monotonically increasing prices where EMA12 should be distinctly higher than EMA26
    const trendPrices = Array.from({ length: 35 }, (_, i) => 10 + i)
    const result = calculateMACD(trendPrices)
    expect(result).not.toBeNull()
    // For a linear upward trend, EMA12 > EMA26, so MACD line must be strictly positive
    expect(result!.macd).toBeGreaterThan(0)
    expect(result!.signal).toBeGreaterThan(0)
  })
})

describe('quantMath - Terminal Zero-Fake-Data Helpers', () => {
  it('computes session range position clamped between 0 and 100 or null when invalid', () => {
    expect(computeSessionRangePosition(31.0, 33.0, 32.0)).toBeCloseTo(50, 2)
    expect(computeSessionRangePosition(31.0, 33.0, 31.0)).toBe(0)
    expect(computeSessionRangePosition(31.0, 33.0, 33.0)).toBe(100)
    expect(computeSessionRangePosition(32.0, 32.0, 32.0)).toBeNull()
    expect(computeSessionRangePosition(null, 33.0, 32.0)).toBeNull()
  })

  it('computes target P/B valuation implied price, upside %, and implied P/E without fake defaults', () => {
    const res = computeTargetPbValuation({
      closePrice: 32.4,
      currentPb: 1.2,
      roePct: 18.0,
      targetPb: 1.8,
    })
    expect(res).not.toBeNull()
    expect(res!.impliedBvpsThousandVnd).toBeCloseTo(27.0, 2)
    expect(res!.impliedPriceThousandVnd).toBeCloseTo(48.6, 2)
    expect(res!.upsidePct).toBeCloseTo(50.0, 2)
    expect(res!.impliedPe).toBeCloseTo(10.0, 2)

    expect(
      computeTargetPbValuation({ closePrice: 0, currentPb: 1.2, roePct: 18, targetPb: 1.8 })
    ).toBeNull()
    expect(
      computeTargetPbValuation({ closePrice: 32.4, currentPb: null, roePct: 18, targetPb: 1.8 })
    ).toBeNull()
  })

  it('computes session volume dominance from real OHLCV bars without order book fabrication', () => {
    const flow = computeSessionVolumeFlow([
      { open: 30, close: 31, volume: 1_000_000 },
      { open: 31, close: 30.5, volume: 500_000 },
      { open: 30.5, close: 32, volume: 1_500_000 },
    ])
    expect(flow).not.toBeNull()
    expect(flow!.sessionCount).toBe(3)
    expect(flow!.upSessions).toBe(2)
    expect(flow!.downSessions).toBe(1)
    expect(flow!.upVolume).toBe(2_500_000)
    expect(flow!.downVolume).toBe(500_000)
    expect(flow!.netFlowVolume).toBe(2_000_000)
    expect(flow!.upSharePct).toBeCloseTo(83.33, 1)
    expect(computeSessionVolumeFlow([])).toBeNull()
  })

  it('resolves governance auditor and metrics honestly without fabricating Big 4 strings', () => {
    const emptySummary = resolveGovernanceAuditSummary(null)
    expect(emptySummary.auditorLabel).toBe('Chưa công bố')
    expect(emptySummary.opinionLabel).toBe('Chưa công bố')

    const unknownSummary = resolveGovernanceAuditSummary({
      symbol: 'BID',
      total_ocr_pages: 420,
      latest_auditor: 'OTHER',
      latest_opinion: 'UNQUALIFIED',
      latest_fiscal_year: 2025,
      camels_traces: [],
      filing_traces: [
        {
          file_id: 'f-bid-2025',
          fiscal_year: 2025,
          report_period: 'FY2025',
          file_name: 'bid_2025.pdf',
          auditor_name: 'OTHER',
          audit_opinion_type: 'UNQUALIFIED',
        },
      ],
    })
    expect(unknownSummary.auditorLabel).toBe('Chưa công bố')
    expect(unknownSummary.auditorLabel).not.toContain('Big 4')

    const pwcSummary = resolveGovernanceAuditSummary({
      symbol: 'VCB',
      total_ocr_pages: 1881,
      latest_auditor: 'OTHER',
      latest_opinion: 'UNQUALIFIED',
      latest_fiscal_year: 2025,
      camels_traces: [],
      filing_traces: [
        {
          file_id: 'f-vcb-2025',
          fiscal_year: 2025,
          report_period: 'FY2025',
          file_name: 'vcb_2025.pdf',
          auditor_name: 'OTHER',
          audit_opinion_type: 'UNQUALIFIED',
        },
        {
          file_id: 'f-vcb-2024',
          fiscal_year: 2024,
          report_period: 'FY2024',
          file_name: 'vcb_2024.pdf',
          auditor_name: 'PwC',
          audit_opinion_type: 'UNQUALIFIED',
        },
      ],
    })
    expect(pwcSummary.auditorLabel).toBe('PwC')
  })

  it('computes BS Asset and Funding Allocation segments cleanly to 100% using canonical SBV item codes', () => {
    const rows: FinancialStatementRowItem[] = [
      { item_code: 'BS_21c590d125', item_name: 'TỔNG TÀI SẢN CÓ', values: { 'Q2/2026': 1000e12 } },
      { item_code: 'BS_71d1924f81', item_name: 'VI.Cho vay khách hàng', values: { 'Q2/2026': 650e12 } },
      { item_code: 'BS_de63c964fe', item_name: 'VIII.Chứng khoán đầu tư', values: { 'Q2/2026': 100e12 } },
      { item_code: 'BS_a39274ca6a', item_name: 'IV.Chứng khoán kinh doanh', values: { 'Q2/2026': 50e12 } },
      { item_code: 'BS_0fde3876a5', item_name: 'II.Tiền gửi tại Ngân hàng Nhà nước', values: { 'Q2/2026': 40e12 } },
      { item_code: 'BS_46c2b80e12', item_name: 'III. Tiền gửi và cho vay các tổ chức tín dụng khác', values: { 'Q2/2026': 110e12 } },
      { item_code: 'BS_44e3331dd6', item_name: 'III.Tiền gửi của khách hàng', values: { 'Q2/2026': 700e12 } },
      { item_code: 'BS_80d4cc3e55', item_name: 'VI.Phát hành giấy tờ có giá', values: { 'Q2/2026': 80e12 } },
      { item_code: 'BS_6d3e633b54', item_name: 'II.Tiền gửi và vay các tổ chức tín dụng khác', values: { 'Q2/2026': 70e12 } },
      { item_code: 'BS_1dd052ade7', item_name: 'VIII.Vốn chủ sở hữu', values: { 'Q2/2026': 100e12 } },
    ]

    const assets = computeAllocationSegments(rows, 'Q2/2026', 'ASSETS')
    expect(assets).not.toBeNull()
    expect(assets!.segments[0].pct).toBeCloseTo(65.0, 2) // Loans
    expect(assets!.segments[1].pct).toBeCloseTo(15.0, 2) // Securities (100 + 50)
    expect(assets!.segments[2].pct).toBeCloseTo(15.0, 2) // SBV + Interbank (40 + 110)
    expect(assets!.segments[3].pct).toBeCloseTo(5.0, 2)  // Other Assets
    const assetSum = assets!.segments.reduce((s, seg) => s + seg.pct, 0)
    expect(assetSum).toBeCloseTo(100.0, 2)

    // Without CASA %, must not split customer deposits into fake 0% CASA
    const fundingNoCasa = computeAllocationSegments(rows, 'Q2/2026', 'FUNDING', null)
    expect(fundingNoCasa).not.toBeNull()
    expect(fundingNoCasa!.segments.some((s) => s.key === 'casa')).toBe(false)
    expect(fundingNoCasa!.segments[0].pct).toBeCloseTo(70.0, 2)

    // With real CASA = 40%, splits 700e12 deposits into 280e12 CASA (28%) + 420e12 Term (42%)
    const fundingWithCasa = computeAllocationSegments(rows, 'Q2/2026', 'FUNDING', 40)
    expect(fundingWithCasa!.segments.find((s) => s.key === 'casa')!.pct).toBeCloseTo(28.0, 2)
    expect(fundingWithCasa!.segments.find((s) => s.key === 'term_deposits')!.pct).toBeCloseTo(42.0, 2)
  })

  it('formatSignedPct eliminates ugly -0.0% output', () => {
    expect(formatSignedPct(-0.02, 1)).toBe('0.0%')
    expect(formatSignedPct(0.0, 1)).toBe('0.0%')
    expect(formatSignedPct(1.26, 1)).toBe('+1.3%')
    expect(formatSignedPct(-1.26, 1)).toBe('-1.3%')
    expect(formatSignedPct(null, 1)).toBe('—')
  })

  it('computeAllocationSegments maps canonical DB securities codes BS_58191240ea and BS_9e9d2cb9eb', () => {
    const dbRows: FinancialStatementRowItem[] = [
      { item_code: 'BS_21c590d125', item_name: 'TỔNG TÀI SẢN CÓ', values: { 'Q3/2026': 1318165 } },
      { item_code: 'BS_71d1924f81', item_name: 'VI.Cho vay khách hàng', values: { 'Q3/2026': 856641 } },
      { item_code: 'BS_58191240ea', item_name: 'Chứng khoán đầu tư', values: { 'Q3/2026': 178055 } },
      { item_code: 'BS_9e9d2cb9eb', item_name: 'Chứng khoán kinh doanh', values: { 'Q3/2026': 126 } },
    ]
    const assets = computeAllocationSegments(dbRows, 'Q3/2026', 'ASSETS')
    expect(assets).not.toBeNull()
    expect(assets!.segments[1].key).toBe('securities')
    expect(assets!.segments[1].pct).toBeCloseTo(13.52, 1)
  })
})
