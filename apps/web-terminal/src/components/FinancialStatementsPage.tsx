import React, { useState, useEffect, useMemo } from 'react'
import {
  FileText,
  ShieldCheck,
  Download,
  ChevronDown,
  ChevronUp,
  ChevronRight,
  CheckCircle2
} from 'lucide-react'

import {
  ALL_BANK_SYMBOLS,
  getFinancialsExportXlsxUrl,
  isBankSymbol,
} from '../api'
import type { FinancialStatementRowItem } from '../api'
import {
  useFinancialRatiosHistory,
  useFinancialStatementsPivot,
  useBankFilings,
  useBankAuditLineage,
  useDividendRanking,
} from '../queries/useFinancials'
import { useLeaderboard } from '../queries/useMarketData'
import { resolveGovernanceAuditSummary } from '../utils/quantMath'
import { formatFilingPeriodLabel } from '../utils/dateUtils'
import { AllocationBreakdownBar } from './AllocationBreakdownBar'
import { WaterfallStatementChart } from './WaterfallStatementChart'
import { IncomeComboBreakdownChart } from './IncomeComboBreakdownChart'
import { DividendTrackerWidget } from './DividendTrackerWidget'

interface FinancialStatementsPageProps {
  initialSymbol?: string
  onSelectSymbol?: (symbol: string) => void
}

export const FinancialStatementsPage: React.FC<FinancialStatementsPageProps> = ({
  initialSymbol = 'VCB',
  onSelectSymbol
}) => {
  const [selectedSymbol, setSelectedSymbol] = useState(initialSymbol)
  const [activeTab, setActiveTab] = useState<'RATIOS' | 'BALANCE_SHEET' | 'INCOME' | 'CASH_FLOW' | 'PDF_VAULT' | 'DIVIDENDS'>('RATIOS')
  const [periodType, setPeriodType] = useState<'QUARTERLY' | 'YEARLY'>('QUARTERLY')
  const [showLineageDrawer, setShowLineageDrawer] = useState(false)
  const [isCommonSize, setIsCommonSize] = useState<boolean>(false)
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({})

  const toggleGroup = (groupCode: string) => {
    setCollapsedGroups((prev) => ({
      ...prev,
      [groupCode]: !prev[groupCode]
    }))
  }

  // Đồng bộ selectedSymbol khi initialSymbol truyền từ ngoài thay đổi (drill-through)
  useEffect(() => {
    setSelectedSymbol(initialSymbol)
  }, [initialSymbol])

  const isStatementScope =
    activeTab === 'RATIOS' || activeTab === 'BALANCE_SHEET' || activeTab === 'INCOME'

  // 1. Nạp chuỗi tỷ số tài chính (Point-in-Time)
  const { data: ratiosData, isLoading: ratiosLoading } = useFinancialRatiosHistory(
    selectedSymbol,
    periodType,
    isStatementScope
  )
  const ratiosList = ratiosData?.ratios || []

  // 2. Nạp Bảng Cân đối Kế toán thực tế từ DuckDB
  const { data: bsData, isLoading: bsLoading } = useFinancialStatementsPivot(
    selectedSymbol,
    'BS',
    periodType,
    8,
    isStatementScope
  )

  // 3. Nạp Bảng Kết quả Kinh doanh thực tế từ DuckDB
  const { data: isData, isLoading: isDataLoading } = useFinancialStatementsPivot(
    selectedSymbol,
    'IS',
    periodType,
    8,
    isStatementScope
  )

  // 3b. Nạp Bảng Lưu chuyển Tiền tệ thực tế từ DuckDB
  const { data: cfData, isLoading: cfDataLoading } = useFinancialStatementsPivot(
    selectedSymbol,
    'CF',
    periodType,
    8,
    activeTab === 'CASH_FLOW'
  )

  // 4. Nạp hồ sơ PDF kiểm toán thực tế từ Lakehouse - Lazy fetch theo tab Hồ sơ PDF
  const {
    data: filingsData,
    isLoading: filingsLoading,
    isError: filingsError,
    refetch: refetchFilings,
  } = useBankFilings(
    selectedSymbol,
    20,
    activeTab === 'PDF_VAULT'
  )
  const filings = filingsData?.filings || []

  // 5. Nạp hồ sơ truy xuất kiểm toán OCR và danh mục cổ tức động từ DB
  const { data: lineageData } = useBankAuditLineage(
    selectedSymbol,
    isBankSymbol(selectedSymbol)
  )
  const { data: leaderboardData } = useLeaderboard()
  const { data: dividendRankingData } = useDividendRanking(activeTab === 'DIVIDENDS')

  const selectedBank = useMemo(
    () => leaderboardData?.find((b) => b.symbol === selectedSymbol),
    [leaderboardData, selectedSymbol]
  )

  const auditSummary = useMemo(
    () => resolveGovernanceAuditSummary(lineageData),
    [lineageData]
  )

  // Tổng tài sản theo kỳ (Dùng cho Phân tích quy mô Common-Size % Cân đối kế toán)
  const totalAssetsByPeriod = useMemo(() => {
    if (!bsData || !bsData.rows) return {}
    const res: Record<string, number> = {}
    const totalRow =
      bsData.rows.find((r) => r.item_code === 'BS_21c590d125') ||
      bsData.rows.find((r) => r.item_name.toUpperCase().includes('TỔNG TÀI SẢN'))
    if (totalRow) {
      for (const p of bsData.periods) {
        if (totalRow.values[p] != null) {
          res[p] = Math.abs(totalRow.values[p]!)
        }
      }
    }
    return res
  }, [bsData])

  // Tổng thu nhập hoạt động TOI theo kỳ (Dùng cho Phân tích quy mô Common-Size % Kết quả kinh doanh)
  const toiByPeriod = useMemo(() => {
    if (!isData || !isData.rows) return {}
    const res: Record<string, number> = {}
    const toiRow =
      isData.rows.find((r) => r.item_code === 'IS_02') ||
      isData.rows.find((r) =>
        r.item_name.toUpperCase().includes('TỔNG THU NHẬP HOẠT ĐỘNG') ||
        r.item_name.toUpperCase().includes('TỔNG THU NHẬP KINH DOANH')
      )
    if (toiRow) {
      for (const p of isData.periods) {
        if (toiRow.values[p] != null) {
          res[p] = Math.abs(toiRow.values[p]!)
        }
      }
    }
    return res
  }, [isData])

  // Dải 4 KPI tài chính tổng quan (Executive Financial KPIs Strip) từ dữ liệu thật DuckDB
  const executiveKpis = useMemo(() => {
    const latestBsPeriod = bsData?.periods?.[0]
    const latestIsPeriod = isData?.periods?.[0]

    const findLatestBs = (code: string, matcher: RegExp): number | null => {
      if (!bsData?.rows || !latestBsPeriod) return null
      const row =
        bsData.rows.find((r) => r.item_code === code) ||
        bsData.rows.find((r) => matcher.test(r.item_name))
      const val = row?.values?.[latestBsPeriod]
      return typeof val === 'number' && Number.isFinite(val) ? val : null
    }

    const findLatestIs = (matcher: RegExp): number | null => {
      if (!isData?.rows || !latestIsPeriod) return null
      const row = isData.rows.find((r) => matcher.test(r.item_name))
      const val = row?.values?.[latestIsPeriod]
      return typeof val === 'number' && Number.isFinite(val) ? val : null
    }

    const totalAssets =
      findLatestBs('BS_21c590d125', /^TỔNG TÀI SẢN/i) ??
      ratiosList[0]?.total_assets ??
      selectedBank?.total_assets ??
      null

    const customerLoans =
      findLatestBs('BS_71d1924f81', /^VI\.\s*Cho vay khách hàng/i) ??
      ratiosList[0]?.customer_loans ??
      null

    const customerDeposits =
      findLatestBs('BS_44e3331dd6', /^III\.\s*Tiền gửi của khách hàng/i) ??
      ratiosList[0]?.customer_deposits ??
      null

    const netProfit =
      findLatestIs(/lợi nhuận sau thuế/i) ??
      ratiosList[0]?.net_profit ??
      selectedBank?.net_profit ??
      null

    const formatKTy = (val: number | null) => {
      if (val === null) return '—'
      if (Math.abs(val) >= 1e12) {
        return `${(val / 1e12).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} nghìn tỷ`
      }
      return `${Math.round(val / 1e9).toLocaleString('vi-VN')} tỷ`
    }

    const formatTy = (val: number | null) => {
      if (val === null) return '—'
      return `${Math.round(val / 1e9).toLocaleString('vi-VN')} tỷ`
    }

    const loanSharePct =
      totalAssets && totalAssets > 0 && customerLoans !== null
        ? ((customerLoans / totalAssets) * 100).toFixed(1)
        : null

    return {
      periodLabel: latestBsPeriod || latestIsPeriod || ratiosList[0]?.period_str || 'Chưa cập nhật',
      totalAssetsStr: formatKTy(totalAssets),
      customerLoansStr: formatKTy(customerLoans),
      loanShareStr: loanSharePct ? `${loanSharePct}% Tổng TS` : 'Cho vay khách hàng',
      customerDepositsStr: formatKTy(customerDeposits),
      casaStr:
        selectedBank?.casa != null && Number.isFinite(selectedBank.casa)
          ? `CASA ${selectedBank.casa.toFixed(1)}%`
          : 'Tiền gửi khách hàng',
      netProfitStr: formatTy(netProfit),
      roeStr:
        ratiosList[0]?.roe != null
          ? `ROE ${ratiosList[0].roe.toFixed(1)}%`
          : selectedBank?.roe != null
          ? `ROE ${selectedBank.roe.toFixed(1)}%`
          : 'Lợi nhuận sau thuế',
    }
  }, [bsData, isData, ratiosList, selectedBank])

  const handleBankChange = (sym: string) => {
    setSelectedSymbol(sym)
    onSelectSymbol?.(sym)
  }

  // Lọc danh sách dòng hiển thị theo trạng thái đóng/mở của Tree Grid
  const getVisibleStatementRows = (rows: FinancialStatementRowItem[]) => {
    let activeParentCode: string | null = null
    const visible: FinancialStatementRowItem[] = []
    for (const r of rows) {
      const lvl = r.hierarchy_level ?? 2
      if (lvl === 1) {
        activeParentCode = r.item_code
        visible.push(r)
      } else {
        if (activeParentCode && collapsedGroups[activeParentCode]) {
          continue
        }
        visible.push(r)
      }
    }
    return visible
  }

  const visibleBsRows = useMemo(
    () => (bsData?.rows ? getVisibleStatementRows(bsData.rows) : []),
    [bsData, collapsedGroups]
  )
  const visibleIsRows = useMemo(
    () => (isData?.rows ? getVisibleStatementRows(isData.rows) : []),
    [isData, collapsedGroups]
  )
  const visibleCfRows = useMemo(
    () => (cfData?.rows ? getVisibleStatementRows(cfData.rows) : []),
    [cfData, collapsedGroups]
  )

  const allParentCodes = useMemo(() => {
    const rows =
      activeTab === 'BALANCE_SHEET'
        ? bsData?.rows
        : activeTab === 'INCOME'
        ? isData?.rows
        : activeTab === 'CASH_FLOW'
        ? cfData?.rows
        : []
    if (!rows) return []
    return rows.filter((r) => (r.hierarchy_level ?? 2) === 1).map((r) => r.item_code)
  }, [activeTab, bsData, isData, cfData])

  const isAllCollapsed = useMemo(
    () => allParentCodes.length > 0 && allParentCodes.every((code) => Boolean(collapsedGroups[code])),
    [allParentCodes, collapsedGroups]
  )

  const handleToggleAllGroups = () => {
    if (allParentCodes.length === 0) return
    setCollapsedGroups((prev) => {
      const next = { ...prev }
      const targetState = !isAllCollapsed
      for (const code of allParentCodes) {
        next[code] = targetState
      }
      return next
    })
  }

  const handleTreeGroupKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, itemCode: string) => {
    if (e.key === 'ArrowLeft') {
      e.preventDefault()
      setCollapsedGroups((prev) => ({ ...prev, [itemCode]: true }))
    } else if (e.key === 'ArrowRight') {
      e.preventDefault()
      setCollapsedGroups((prev) => ({ ...prev, [itemCode]: false }))
    }
  }

  const financialTabItems = [
    { id: 'RATIOS', domId: 'financial-tab-ratios', label: 'Tỷ số Tài chính' },
    { id: 'BALANCE_SHEET', domId: 'financial-tab-bs', label: 'Cân đối Kế toán' },
    { id: 'INCOME', domId: 'financial-tab-is', label: 'Kết quả Kinh doanh' },
    { id: 'CASH_FLOW', domId: 'financial-tab-cf', label: 'Lưu chuyển Tiền tệ' },
    { id: 'PDF_VAULT', domId: 'financial-tab-pdf', label: 'Hồ sơ PDF & Kiểm toán' },
    { id: 'DIVIDENDS', domId: 'financial-tab-dividends', label: 'Lịch sử Cổ tức' },
  ] as const

  const handleFinancialTabKeyDown = (e: React.KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault()
      const next = financialTabItems[(idx + 1) % financialTabItems.length]
      setActiveTab(next.id)
      document.getElementById(next.domId)?.focus()
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault()
      const prev = financialTabItems[(idx - 1 + financialTabItems.length) % financialTabItems.length]
      setActiveTab(prev.id)
      document.getElementById(prev.domId)?.focus()
    }
  }

  return (
    <div className="space-y-5">
      {/* Page Title */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-slate-900 dark:text-slate-100 tracking-tight font-mono">
            Báo cáo tài chính & Hồ sơ công bố
          </h1>
          <p className="text-[11px] font-mono text-[var(--text-muted)] mt-0.5">
            Chuỗi số liệu chuẩn Thông tư 49/SBV · Kỳ công bố: {executiveKpis.periodLabel}
          </p>
        </div>

        {/* Bank Switcher */}
        <div className="flex items-center space-x-2">
          <label htmlFor="bank-switcher-select" className="text-xs font-mono text-[var(--text-muted)]">
            Chọn ngân hàng:
          </label>
          <select
            id="bank-switcher-select"
            aria-label="Chọn ngân hàng phân tích báo cáo tài chính"
            value={selectedSymbol}
            onChange={(e) => handleBankChange(e.target.value)}
            className="bg-white dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-slate-900 dark:text-[var(--text-primary)] font-mono-tabular font-bold rounded-[3px] px-2.5 py-1 text-xs focus:outline-none focus:border-[var(--accent-tangerine)] cursor-pointer"
          >
            {ALL_BANK_SYMBOLS.map((sym) => (
              <option key={sym} value={sym} className="bg-white dark:bg-[var(--bg-canvas)] text-slate-900 dark:text-[var(--text-primary)]">
                {sym}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* OCR AUDIT LINEAGE BADGE & COLLAPSIBLE DRAWER */}
      <div className="workstation-pane rounded-[2px] p-3.5 font-mono">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center space-x-2.5">
            <div className="w-8 h-8 rounded-[2px] bg-[var(--accent-tangerine)]/10 border border-[var(--accent-tangerine)]/30 flex items-center justify-center text-[var(--accent-tangerine)] shrink-0">
              <ShieldCheck className="w-4 h-4" />
            </div>
            <div>
              <div className="text-xs font-bold text-slate-900 dark:text-[var(--text-primary)] flex flex-wrap items-center gap-2">
                <span>Đối chiếu kiểm toán BCTC &amp; trích xuất OCR ({selectedSymbol})</span>
                <span className="px-1.5 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--accent-tangerine)] text-[10px] font-mono-tabular font-semibold border border-slate-200 dark:border-[var(--border-hairline)]">
                  {auditSummary.totalOcrPages > 0
                    ? `${auditSummary.totalOcrPages.toLocaleString('vi-VN')} trang OCR (${selectedSymbol})`
                    : 'Chưa có trang OCR riêng'}
                </span>
              </div>
              <div className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)] mt-0.5 flex flex-wrap items-center gap-2">
                <span>
                  Đơn vị kiểm toán:{' '}
                  <strong className="text-slate-800 dark:text-[var(--text-primary)] font-semibold">
                    {auditSummary.auditorLabel}
                  </strong>
                </span>
                <span>•</span>
                <span>
                  Ý kiến kiểm toán:{' '}
                  <strong className="text-emerald-700 dark:text-[var(--bull-mint)] font-medium">
                    {auditSummary.opinionLabel}
                  </strong>
                </span>
                <span>•</span>
                <span>
                  Hồ sơ BCTC: {lineageData?.filing_traces?.length ?? 0} tệp ({selectedSymbol})
                </span>
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setShowLineageDrawer(!showLineageDrawer)}
            className="flex items-center space-x-1.5 px-3 py-1.5 rounded-[3px] bg-white dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-[var(--accent-tangerine)] text-xs font-semibold hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition cursor-pointer"
          >
            <span>{showLineageDrawer ? 'Thu gọn đối chiếu BCTC' : 'Xem đối chiếu BCTC & OCR'}</span>
            {showLineageDrawer ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
        </div>

        {/* Collapsible Lineage Drawer */}
        {showLineageDrawer && (
          <div className="mt-3.5 pt-3.5 border-t border-slate-200/50 dark:border-[var(--border-hairline)] space-y-3">
            <div className="text-[11px] font-bold text-slate-700 dark:text-[var(--text-secondary)] tracking-wide">
              ĐỐI CHIẾU CHỈ TIÊU CAMELS TỪ BẢN GỐC BCTC ({selectedSymbol}):
            </div>
            {(lineageData?.camels_traces || []).length === 0 ? (
              <div className="text-xs text-[var(--text-muted)] py-2">
                Chưa ghi nhận trích đoạn CAMELS từ OCR cho mã {selectedSymbol}.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {(lineageData?.camels_traces || []).map((t, idx) => (
                  <div
                    key={idx}
                    className="p-2.5 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] bg-white/80 dark:bg-[var(--bg-surface-subtle)] space-y-1.5"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold text-slate-900 dark:text-[var(--text-primary)] flex items-center gap-1.5 font-mono-tabular">
                        <span className="w-2 h-2 rounded-[1px] bg-[var(--accent-tangerine)]" />
                        {t.metric_code}: {t.value !== null && t.value !== undefined ? `${t.value}${t.unit}` : '—'}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface)] text-slate-600 dark:text-[var(--text-secondary)] font-semibold border border-slate-200 dark:border-[var(--border-hairline)] font-mono-tabular">
                        {t.source_page != null ? `Trang ${t.source_page}` : 'Chưa gắn số trang'}
                      </span>
                    </div>
                    <div className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)]">
                      {t.metric_name} ({t.fiscal_year})
                    </div>
                    {t.evidence_snippet && (
                      <div
                        className="p-1.5 rounded-[2px] bg-slate-50 dark:bg-[var(--bg-canvas)] border border-slate-100 dark:border-[var(--border-hairline)] text-[10px] text-slate-700 dark:text-[var(--text-secondary)] italic truncate"
                        title={t.evidence_snippet}
                      >
                        &ldquo;{t.evidence_snippet}&rdquo;
                      </div>
                    )}
                    <div className="text-[9px] text-[var(--text-muted)] truncate">
                      Tệp: {t.file_name || 'Chưa công bố'} · KTV: {t.auditor_name || 'Chưa công bố'}
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between text-[10px] text-slate-500 dark:text-[var(--text-secondary)] pt-1">
              <span className="flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5 text-[var(--bull-mint)]" />
                Chuỗi kiểm chứng: {lineageData?.filing_traces?.length ?? 0} hồ sơ công bố →{' '}
                {auditSummary.totalOcrPages.toLocaleString('vi-VN')} trang OCR → Chỉ tiêu CAMELS ({selectedSymbol})
              </span>
              <span className="font-semibold text-slate-700 dark:text-[var(--text-primary)]">
                Số liệu lấy trực tiếp từ DuckDB
              </span>
            </div>
          </div>
        )}
      </div>

      {/* 1A. EXECUTIVE FINANCIAL KPI STRIP (SPEC_16 SECTION 4.4) */}
      {isStatementScope && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" aria-label="Chỉ tiêu tổng quan BCTC">
          <div className="workstation-pane rounded-[2px] p-3">
            <div className="text-[10px] font-mono font-semibold uppercase tracking-wider text-slate-500 dark:text-[var(--text-secondary)]">
              Tổng tài sản ({executiveKpis.periodLabel})
            </div>
            <div className="text-xl font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)] mt-1">
              {executiveKpis.totalAssetsStr}
            </div>
            <div className="text-[10px] font-mono text-[var(--text-muted)] mt-0.5">
              Bảng cân đối kế toán ({selectedSymbol})
            </div>
          </div>

          <div className="workstation-pane rounded-[2px] p-3">
            <div className="text-[10px] font-mono font-semibold uppercase tracking-wider text-slate-500 dark:text-[var(--text-secondary)]">
              Cho vay khách hàng
            </div>
            <div className="text-xl font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)] mt-1">
              {executiveKpis.customerLoansStr}
            </div>
            <div className="text-[10px] font-mono text-[var(--accent-tangerine)] mt-0.5">
              {executiveKpis.loanShareStr}
            </div>
          </div>

          <div className="workstation-pane p-3.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Tiền gửi khách hàng
            </div>
            <div className="text-xl font-bold font-mono-tabular text-[var(--text-primary)] mt-1">
              {executiveKpis.customerDepositsStr}
            </div>
            {executiveKpis.casaStr && executiveKpis.casaStr !== 'Tiền gửi khách hàng' && (
              <div className="text-xs font-mono text-[var(--bull-mint)] mt-0.5">
                {executiveKpis.casaStr}
              </div>
            )}
          </div>

          <div className="workstation-pane rounded-[2px] p-3">
            <div className="text-[10px] font-mono font-semibold uppercase tracking-wider text-slate-500 dark:text-[var(--text-secondary)]">
              Lợi nhuận sau thuế
            </div>
            <div className="text-xl font-bold font-mono-tabular text-emerald-700 dark:text-[var(--bull-mint)] mt-1">
              {executiveKpis.netProfitStr}
            </div>
            <div className="text-[10px] font-mono text-[var(--text-muted)] mt-0.5">
              {executiveKpis.roeStr}
            </div>
          </div>
        </div>
      )}

      {/* 1B. ASSET & FUNDING ALLOCATION BREAKDOWN BAR (SPEC_16 SECTION 4.4) */}
      {isStatementScope && (
        <AllocationBreakdownBar
          bsData={bsData}
          casaPct={selectedBank?.casa}
          isLoading={bsLoading}
        />
      )}

      {/* 1. REPORT TABS & CONTROLS */}
      <div className="workstation-pane rounded-[2px] p-3 flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Phân hệ Báo cáo tài chính"
          className="flex flex-wrap items-center gap-1 bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono"
        >
          <button
            role="tab"
            type="button"
            id="financial-tab-ratios"
            tabIndex={activeTab === 'RATIOS' ? 0 : -1}
            aria-selected={activeTab === 'RATIOS'}
            aria-controls="financial-tabpanel-main"
            onClick={() => setActiveTab('RATIOS')}
            onKeyDown={(e) => handleFinancialTabKeyDown(e, 0)}
            className={`px-2.5 py-1 min-h-[28px] rounded-[3px] transition cursor-pointer ${
              activeTab === 'RATIOS'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Tỷ số Tài chính
          </button>

          <button
            role="tab"
            type="button"
            id="financial-tab-bs"
            tabIndex={activeTab === 'BALANCE_SHEET' ? 0 : -1}
            aria-selected={activeTab === 'BALANCE_SHEET'}
            aria-controls="financial-tabpanel-main"
            onClick={() => setActiveTab('BALANCE_SHEET')}
            onKeyDown={(e) => handleFinancialTabKeyDown(e, 1)}
            className={`px-2.5 py-1 min-h-[28px] rounded-[3px] transition cursor-pointer ${
              activeTab === 'BALANCE_SHEET'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Cân đối Kế toán
          </button>

          <button
            role="tab"
            type="button"
            id="financial-tab-is"
            tabIndex={activeTab === 'INCOME' ? 0 : -1}
            aria-selected={activeTab === 'INCOME'}
            aria-controls="financial-tabpanel-main"
            onClick={() => setActiveTab('INCOME')}
            onKeyDown={(e) => handleFinancialTabKeyDown(e, 2)}
            className={`px-2.5 py-1 min-h-[28px] rounded-[3px] transition cursor-pointer ${
              activeTab === 'INCOME'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Kết quả Kinh doanh
          </button>

          <button
            role="tab"
            type="button"
            id="financial-tab-cf"
            tabIndex={activeTab === 'CASH_FLOW' ? 0 : -1}
            aria-selected={activeTab === 'CASH_FLOW'}
            aria-controls="financial-tabpanel-main"
            onClick={() => setActiveTab('CASH_FLOW')}
            onKeyDown={(e) => handleFinancialTabKeyDown(e, 3)}
            className={`px-2.5 py-1 min-h-[28px] rounded-[3px] transition cursor-pointer ${
              activeTab === 'CASH_FLOW'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Lưu chuyển Tiền tệ
          </button>

          <button
            role="tab"
            type="button"
            id="financial-tab-pdf"
            tabIndex={activeTab === 'PDF_VAULT' ? 0 : -1}
            aria-selected={activeTab === 'PDF_VAULT'}
            aria-controls="financial-tabpanel-main"
            onClick={() => setActiveTab('PDF_VAULT')}
            onKeyDown={(e) => handleFinancialTabKeyDown(e, 4)}
            className={`px-2.5 py-1 min-h-[28px] rounded-[3px] transition cursor-pointer ${
              activeTab === 'PDF_VAULT'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            Hồ sơ PDF &amp; Kiểm toán
          </button>

          <button
            role="tab"
            type="button"
            id="financial-tab-dividends"
            tabIndex={activeTab === 'DIVIDENDS' ? 0 : -1}
            aria-selected={activeTab === 'DIVIDENDS'}
            aria-controls="financial-tabpanel-main"
            onClick={() => setActiveTab('DIVIDENDS')}
            onKeyDown={(e) => handleFinancialTabKeyDown(e, 5)}
            className={`px-2.5 py-1 min-h-[28px] rounded-[3px] transition cursor-pointer flex items-center gap-1.5 ${
              activeTab === 'DIVIDENDS'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-semibold'
                : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
            }`}
          >
            <span>Lịch sử Cổ tức</span>
            <span className="text-[9px] font-bold font-mono-tabular px-1 py-0.2 rounded-[2px] bg-slate-200/80 dark:bg-[var(--bg-canvas)] text-slate-800 dark:text-[var(--accent-gold)] border border-slate-300 dark:border-[var(--border-hairline)]">
              {dividendRankingData?.count != null ? `${dividendRankingData.count} mã` : 'ĐHĐCĐ'}
            </span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Toggle Phân tích Common-Size vs Số tuyệt đối (Chỉ hiện khi ở tab BCTC) */}
          {(activeTab === 'BALANCE_SHEET' || activeTab === 'INCOME') && (
            <div className="flex items-center bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono">
              <button
                type="button"
                aria-pressed={!isCommonSize}
                onClick={() => setIsCommonSize(false)}
                className={`px-2.5 py-1 min-h-[26px] rounded-[3px] transition cursor-pointer ${
                  !isCommonSize
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                    : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                }`}
              >
                Tuyệt đối (Tỷ)
              </button>
              <button
                type="button"
                aria-pressed={isCommonSize}
                onClick={() => setIsCommonSize(true)}
                className={`px-2.5 py-1 min-h-[26px] rounded-[3px] transition cursor-pointer ${
                  isCommonSize
                    ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                    : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
                }`}
                title={
                  activeTab === 'BALANCE_SHEET'
                    ? 'Common-Size: Tỷ trọng phần trăm trên Tổng tài sản (%)'
                    : 'Common-Size: Tỷ trọng phần trăm trên Tổng thu nhập hoạt động TOI (%)'
                }
              >
                Common-Size (%)
              </button>
            </div>
          )}

          {/* Toggle Chu kỳ: Quý vs Năm */}
          <div className="flex items-center bg-slate-100 dark:bg-[var(--bg-surface-subtle)] p-0.5 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] text-xs font-mono">
            <button
              type="button"
              aria-pressed={periodType === 'QUARTERLY'}
              onClick={() => setPeriodType('QUARTERLY')}
              className={`px-2.5 py-1 min-h-[26px] rounded-[3px] transition cursor-pointer ${
                periodType === 'QUARTERLY'
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              Theo Quý
            </button>
            <button
              type="button"
              aria-pressed={periodType === 'YEARLY'}
              onClick={() => setPeriodType('YEARLY')}
              className={`px-2.5 py-1 min-h-[26px] rounded-[3px] transition cursor-pointer ${
                periodType === 'YEARLY'
                  ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] font-bold'
                  : 'text-slate-600 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)]'
              }`}
            >
              Theo Năm
            </button>
          </div>

          <a
            href={getFinancialsExportXlsxUrl(selectedSymbol, periodType, 12)}
            download={`${selectedSymbol}_BCTC_${periodType}.xlsx`}
            className="inline-flex items-center gap-1 px-2.5 py-1 min-h-[26px] rounded-[3px] border border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 hover:bg-emerald-500/20 text-xs font-mono font-semibold transition"
            title="Xuất toàn bộ 4 sheet (CAMELS, CĐKT, KQKD, LCTT) ra file Excel .xlsx"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Xuất Excel (.xlsx)</span>
          </a>

          <div className="text-[11px] text-slate-500 dark:text-[var(--text-secondary)] font-mono-tabular hidden sm:block">
            Tổng cộng: <span className="font-semibold text-slate-800 dark:text-[var(--text-primary)]">{ratiosList.length} kỳ</span>
          </div>
        </div>
      </div>

      {/* 2. MAIN CONTENT TABLE / VAULT */}
      {activeTab === 'PDF_VAULT' ? (
        /* PDF Filings & Audit Opinions Section */
        <div
          role="tabpanel"
          id="financial-tabpanel-main"
          aria-labelledby="financial-tab-pdf"
          className="workstation-pane rounded-[2px] p-5 space-y-4"
        >
          <div className="flex items-center justify-between pb-2.5 border-b border-slate-100 dark:border-[var(--border-hairline)]">
            <div>
              <div className="text-sm font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono">
                Hồ sơ công bố thông tin ({selectedSymbol})
              </div>
              <div className="text-[11px] text-slate-500 dark:text-[var(--text-secondary)] font-mono">
                Tệp PDF báo cáo tài chính và ý kiến kiểm toán ({filings.length} tệp)
              </div>
            </div>
            <span className="px-2 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] text-[10px] font-mono font-semibold border border-slate-200 dark:border-[var(--border-hairline)]">
              Công bố &amp; Kiểm toán
            </span>
          </div>

          {filingsLoading ? (
            <div className="py-12 text-center text-slate-500 dark:text-[var(--text-secondary)] text-xs font-mono">
              Đang tải danh sách hồ sơ...
            </div>
          ) : filingsError ? (
            <div className="py-10 px-4 text-center space-y-2.5 font-mono">
              <div className="text-xs font-bold text-rose-700 dark:text-rose-400">
                Không thể tải danh mục hồ sơ PDF &amp; kiểm toán cho mã {selectedSymbol}.
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">
                Kết nối tới dịch vụ dữ liệu hồ sơ tạm thời gặp sự cố. Các phân hệ khác vẫn hoạt động bình thường.
              </p>
              <button
                type="button"
                onClick={() => void refetchFilings()}
                className="inline-flex items-center px-3 py-1.5 rounded-[3px] bg-rose-50 dark:bg-rose-500/15 border border-rose-200 dark:border-rose-500/35 text-rose-700 dark:text-rose-300 text-xs font-semibold hover:bg-rose-100 dark:hover:bg-rose-500/25 cursor-pointer"
              >
                Thử lại
              </button>
            </div>
          ) : filings.length === 0 ? (
            <div className="py-12 text-center text-slate-500 dark:text-[var(--text-secondary)] text-xs font-mono">
              Chưa có tệp PDF nào cho mã {selectedSymbol}.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)] font-mono">
              {filings.map((f, idx) => (
                <div key={f.file_id || idx} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center space-x-3">
                    <div className="w-8 h-8 rounded-[2px] bg-[var(--accent-tangerine)]/10 border border-[var(--accent-tangerine)]/30 flex items-center justify-center text-[var(--accent-tangerine)] shrink-0">
                      <FileText className="w-4 h-4" />
                    </div>
                    <div>
                      <div className="font-bold text-slate-900 dark:text-[var(--text-primary)] text-xs flex flex-wrap items-center gap-2">
                        <span>{formatFilingPeriodLabel(f.period, f.year)}</span>
                        <span className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)] font-normal font-sans truncate max-w-xs">{f.file_name}</span>
                        {f.ocr_pages_count && f.ocr_pages_count > 0 && (
                          <span className="px-1.5 py-0.2 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-secondary)] text-[9px] font-mono-tabular font-semibold border border-slate-200 dark:border-[var(--border-hairline)]">
                            {f.ocr_pages_count} trang OCR
                          </span>
                        )}
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)] flex items-center space-x-2 mt-0.5">
                        <span>Đơn vị kiểm toán: <strong className="text-slate-700 dark:text-[var(--text-primary)] font-medium">{f.auditor || 'Chưa công bố'}</strong></span>
                        <span>•</span>
                        <span>Ngày công bố: {f.publish_date || '—'}</span>
                      </div>
                      {f.evidence_snippet && (
                        <div className="mt-1.5 p-2 rounded-[2px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200/60 dark:border-[var(--border-hairline)] text-[10px] text-slate-600 dark:text-[var(--text-secondary)] italic max-w-2xl">
                          <span className="font-semibold text-[var(--accent-tangerine)] not-italic mr-1 font-mono">Trích đoạn OCR:</span>
                          &ldquo;{f.evidence_snippet}&rdquo;
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center space-x-3">
                    <div className="text-right text-xs">
                      <div
                        className={`font-medium flex items-center justify-end space-x-1 text-[11px] ${
                          (f.opinion || '').includes('Chấp nhận toàn phần')
                            ? 'text-[var(--bull-mint)]'
                            : (f.opinion || '').includes('ngoại trừ') ||
                              (f.opinion || '').includes('Từ chối') ||
                              (f.opinion || '').includes('trái ngược')
                            ? 'text-rose-700 dark:text-rose-400'
                            : (f.opinion || '').includes('Chưa xác minh') ||
                              (f.opinion || '').includes('Chưa công bố')
                            ? 'text-amber-700 dark:text-amber-400'
                            : 'text-slate-500 dark:text-[var(--text-muted)]'
                        }`}
                      >
                        {(f.opinion || '').includes('Chấp nhận toàn phần') && (
                          <ShieldCheck className="w-3 h-3" />
                        )}
                        <span>{f.opinion || 'Chưa công bố'}</span>
                      </div>
                      <div className="text-[10px] text-slate-500 dark:text-[var(--text-secondary)] font-mono-tabular mt-0.5">
                        Dung lượng: {f.file_size}
                      </div>
                    </div>

                    {f.source_url && (f.source_url.startsWith('http://') || f.source_url.startsWith('https://')) ? (
                      <a
                        href={f.source_url}
                        target="_blank"
                        rel="noreferrer noopener"
                        className="p-1.5 rounded-[3px] bg-slate-100 hover:bg-slate-200 text-slate-600 hover:text-slate-900 transition border border-slate-200 dark:bg-[var(--bg-surface-subtle)] dark:hover:bg-[var(--bg-hover)] dark:text-[var(--text-secondary)] dark:hover:text-[var(--text-primary)] dark:border-[var(--border-hairline)] inline-block"
                        title="Mở tệp PDF nguồn"
                      >
                        <Download className="w-3.5 h-3.5" />
                      </a>
                    ) : (
                      <button
                        type="button"
                        className="p-1.5 rounded-[3px] bg-slate-100 hover:bg-slate-200 text-slate-600 hover:text-slate-900 transition border border-slate-200 dark:bg-[var(--bg-surface-subtle)] dark:hover:bg-[var(--bg-hover)] dark:text-[var(--text-secondary)] dark:hover:text-[var(--text-primary)] dark:border-[var(--border-hairline)]"
                        title="Tệp lưu trữ nội bộ"
                      >
                        <Download className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : activeTab === 'DIVIDENDS' ? (
        <div
          role="tabpanel"
          id="financial-tabpanel-main"
          aria-labelledby="financial-tab-dividends"
        >
          <DividendTrackerWidget
            selectedSymbol={selectedSymbol}
            onSelectSymbol={handleBankChange}
          />
        </div>
      ) : (
        <div className="space-y-4">
          {/* Combo & Stacked Financial Visuals (only on Kết quả Kinh doanh tab) */}
          {activeTab === 'INCOME' && (
            <>
              <IncomeComboBreakdownChart symbol={selectedSymbol} />
              <WaterfallStatementChart
                data={isData}
                symbol={selectedSymbol}
                isLoading={isDataLoading}
              />
            </>
          )}

          {/* Financial Pivot Table */}
          <div
            role="tabpanel"
            id="financial-tabpanel-main"
            aria-labelledby={`financial-tab-${
              activeTab === 'BALANCE_SHEET'
                ? 'bs'
                : activeTab === 'INCOME'
                ? 'is'
                : activeTab === 'CASH_FLOW'
                ? 'cf'
                : 'ratios'
            }`}
            className="workstation-pane rounded-[2px] p-5 overflow-x-auto"
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono">
                  Bảng số liệu tài chính qua các kỳ ({selectedSymbol})
                </div>
                <div className="text-[11px] text-slate-500 dark:text-[var(--text-secondary)] font-mono">
                  Thứ tự: Kỳ gần nhất bên trái · Đơn vị:{' '}
                  <span className="font-semibold text-slate-700 dark:text-[var(--text-primary)]">
                    {activeTab === 'RATIOS'
                      ? '%'
                      : isCommonSize
                      ? activeTab === 'BALANCE_SHEET'
                        ? '% Tổng tài sản (Common-Size)'
                        : '% Tổng thu nhập hoạt động TOI (Common-Size)'
                      : 'Tỷ VNĐ'}
                  </span>
                </div>
              </div>
              {(activeTab === 'BALANCE_SHEET' || activeTab === 'INCOME') && (
                <div className="flex flex-wrap items-center gap-2.5 text-[10px] font-mono text-[var(--text-muted)]">
                  <span>Bấm mũi tên hoặc ←/→ đầu mục để thu gọn/mở rộng</span>
                  {allParentCodes.length > 0 && (
                    <button
                      type="button"
                      onClick={handleToggleAllGroups}
                      className="px-2.5 py-1 min-h-[26px] rounded-[3px] border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] text-slate-700 dark:text-[var(--text-primary)] font-semibold hover:bg-slate-100 dark:hover:bg-[var(--bg-hover)] transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)]"
                    >
                      {isAllCollapsed ? 'Mở rộng tất cả' : 'Thu gọn tất cả'}
                    </button>
                  )}
                </div>
              )}
            </div>

            {isCommonSize && (activeTab === 'BALANCE_SHEET' || activeTab === 'INCOME') && (
              <div
                role="status"
                aria-live="polite"
                className="mb-3 px-3 py-2 rounded-[2px] border border-[var(--accent-tangerine)]/35 bg-amber-50/80 dark:bg-[var(--accent-tangerine-soft)] text-[11px] font-mono text-amber-900 dark:text-[var(--accent-tangerine)] flex flex-wrap items-center justify-between gap-2"
              >
                <span>
                  {activeTab === 'BALANCE_SHEET'
                    ? 'Chế độ Common-Size (%): Chuẩn hóa theo tỷ trọng % trên Tổng Tài Sản từng kỳ'
                    : 'Chế độ Common-Size (%): Chuẩn hóa theo tỷ trọng % trên Tổng Thu Nhập Hoạt Động (TOI) từng kỳ'}
                </span>
                <span className="font-mono-tabular font-bold uppercase text-[10px] tracking-wider">
                  Mốc 100% = {activeTab === 'BALANCE_SHEET' ? 'Tổng Tài Sản' : 'TOI'}
                </span>
              </div>
            )}

          <table className="w-full text-left text-xs font-mono">
            <thead>
              <tr className="border-b border-slate-200 dark:border-[var(--border-hairline)] text-slate-600 dark:text-[var(--text-secondary)] font-bold uppercase text-[10px] tracking-wider">
                <th scope="col" className="py-2.5 px-3 min-w-[240px]">
                  {activeTab === 'RATIOS'
                    ? 'CHỈ TIÊU TÀI CHÍNH'
                    : activeTab === 'BALANCE_SHEET'
                    ? 'CHỈ TIÊU CÂN ĐỐI KẾ TOÁN'
                    : 'CHỈ TIÊU KẾT QUẢ KINH DOANH'}
                </th>
                {activeTab === 'RATIOS' &&
                  ratiosList.slice(0, 8).map((r, i) => (
                    <th scope="col" key={i} className="py-2.5 px-3 text-right font-mono-tabular min-w-[85px]">
                      {r.period_str}
                    </th>
                  ))}
                {activeTab === 'BALANCE_SHEET' &&
                  (bsData?.periods || []).map((p, i) => (
                    <th scope="col" key={i} className="py-2.5 px-3 text-right font-mono-tabular min-w-[85px]">
                      {p}
                    </th>
                  ))}
                {activeTab === 'INCOME' &&
                  (isData?.periods || []).map((p, i) => (
                    <th scope="col" key={i} className="py-2.5 px-3 text-right font-mono-tabular min-w-[85px]">
                      {p}
                    </th>
                  ))}
                {activeTab === 'CASH_FLOW' &&
                  (cfData?.periods || []).map((p, i) => (
                    <th scope="col" key={i} className="py-2.5 px-3 text-right font-mono-tabular min-w-[85px]">
                      {p}
                    </th>
                  ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)] font-mono-tabular">
              {activeTab === 'RATIOS' && (
                ratiosLoading ? (
                  <tr><td colSpan={10} className="py-8 text-center text-slate-500 dark:text-[var(--text-secondary)]">Đang nạp chuỗi tỷ số tài chính...</td></tr>
                ) : (
                  <>
                    <tr className="hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition-colors">
                      <td className="py-2.5 px-3 font-semibold text-slate-700 dark:text-[var(--text-secondary)]">Biên lãi thuần NIM (%)</td>
                      {ratiosList.slice(0, 8).map((r, i) => (
                        <td key={i} className="py-2.5 px-3 text-right font-semibold text-[var(--bull-mint)]">
                          {r.nim !== null && r.nim !== undefined ? `${r.nim.toFixed(2)}%` : '—'}
                        </td>
                      ))}
                    </tr>
                    <tr className="hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition-colors">
                      <td className="py-2.5 px-3 font-semibold text-slate-700 dark:text-[var(--text-secondary)]">Lợi nhuận trên VCSH ROE (%)</td>
                      {ratiosList.slice(0, 8).map((r, i) => (
                        <td key={i} className="py-2.5 px-3 text-right font-semibold text-[var(--accent-gold)]">
                          {r.roe !== null && r.roe !== undefined ? `${r.roe.toFixed(2)}%` : '—'}
                        </td>
                      ))}
                    </tr>
                    <tr className="hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition-colors">
                      <td className="py-2.5 px-3 font-semibold text-slate-700 dark:text-[var(--text-secondary)]">Lợi nhuận trên TS ROA (%)</td>
                      {ratiosList.slice(0, 8).map((r, i) => (
                        <td key={i} className="py-2.5 px-3 text-right text-slate-800 dark:text-[var(--text-primary)]">
                          {r.roa !== null && r.roa !== undefined ? `${r.roa.toFixed(2)}%` : '—'}
                        </td>
                      ))}
                    </tr>
                    <tr className="hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition-colors">
                      <td className="py-2.5 px-3 font-semibold text-slate-700 dark:text-[var(--text-secondary)]">Tỷ lệ dư nợ / huy động LDR (%)</td>
                      {ratiosList.slice(0, 8).map((r, i) => (
                        <td key={i} className="py-2.5 px-3 text-right text-slate-800 dark:text-[var(--text-primary)]">
                          {r.ldr !== null && r.ldr !== undefined ? `${r.ldr.toFixed(1)}%` : '—'}
                        </td>
                      ))}
                    </tr>
                    <tr className="hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] transition-colors">
                      <td className="py-2.5 px-3 font-semibold text-slate-700 dark:text-[var(--text-secondary)]">Tỷ lệ Vốn CSH / Tổng TS (%)</td>
                      {ratiosList.slice(0, 8).map((r, i) => (
                        <td key={i} className="py-2.5 px-3 text-right text-slate-800 dark:text-[var(--text-primary)]">
                          {r.equity_ratio !== null && r.equity_ratio !== undefined ? `${r.equity_ratio.toFixed(2)}%` : '—'}
                        </td>
                      ))}
                    </tr>
                  </>
                )
              )}

              {activeTab === 'BALANCE_SHEET' && (
                bsLoading ? (
                  <tr><td colSpan={10} className="py-8 text-center text-[var(--text-muted)]">Đang nạp bảng Cân đối Kế toán...</td></tr>
                ) : !bsData || bsData.rows.length === 0 ? (
                  <tr><td colSpan={10} className="py-8 text-center text-[var(--text-muted)]">Chưa có dữ liệu CĐKT cho mã {selectedSymbol}</td></tr>
                ) : (
                  visibleBsRows.map((row) => {
                    const level = row.hierarchy_level ?? 2
                    const isSummary = row.is_summary || level === 1
                    return (
                      <tr
                        key={row.item_code}
                        className={`transition-colors ${
                          level === 1
                            ? 'bg-slate-100/70 dark:bg-[var(--bg-surface-subtle)] font-bold border-t border-b border-slate-200 dark:border-[var(--border-hairline)]'
                            : level === 3
                            ? 'hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] text-slate-600 dark:text-[var(--text-secondary)]'
                            : 'hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] text-slate-800 dark:text-slate-200'
                        }`}
                      >
                        <td className={`py-2 px-3 ${level === 1 ? 'text-slate-900 dark:text-slate-100 font-bold' : ''}`}>
                          <div
                            className="flex items-center gap-1.5"
                            style={{ paddingLeft: `${(level - 1) * 16}px` }}
                          >
                            {level === 1 && (
                              <button
                                type="button"
                                aria-expanded={!collapsedGroups[row.item_code]}
                                aria-label={`${collapsedGroups[row.item_code] ? 'Mở rộng' : 'Thu gọn'} mục ${row.item_name}`}
                                onClick={() => toggleGroup(row.item_code)}
                                onKeyDown={(e) => handleTreeGroupKeyDown(e, row.item_code)}
                                className="p-0.5 min-w-[24px] min-h-[24px] rounded-[2px] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] cursor-pointer inline-flex items-center justify-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)]"
                                title={collapsedGroups[row.item_code] ? 'Mở rộng mục con (→)' : 'Thu gọn mục con (←)'}
                              >
                                {collapsedGroups[row.item_code] ? (
                                  <ChevronRight className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                                ) : (
                                  <ChevronDown className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                                )}
                              </button>
                            )}
                            <span className="text-[10px] text-[var(--text-muted)] font-mono select-all">
                              [{row.item_code}]
                            </span>
                            <span className={level === 1 ? 'font-bold uppercase tracking-tight text-[11px]' : level === 3 ? 'text-[11px]' : 'font-medium text-xs'}>
                              {row.item_name}
                            </span>
                          </div>
                        </td>
                        {bsData.periods.map((p) => {
                          const val = row.values[p]
                          if (val == null) {
                            return (
                              <td key={p} className="py-2 px-3 text-right text-[var(--text-muted)]">
                                —
                              </td>
                            )
                          }

                          if (isCommonSize) {
                            const denom = totalAssetsByPeriod[p]
                            const pct = denom && denom > 0 ? (val / denom) * 100 : null
                            return (
                              <td
                                key={p}
                                className={`py-2 px-3 text-right tabular-nums ${
                                  isSummary
                                    ? 'font-bold text-slate-900 dark:text-slate-100'
                                    : 'text-slate-700 dark:text-slate-300'
                                }`}
                              >
                                {pct != null ? `${pct.toFixed(2)}%` : '—'}
                              </td>
                            )
                          }

                          const formatted =
                            Math.abs(val) >= 1e9
                              ? (val / 1e9).toLocaleString('vi-VN', { maximumFractionDigits: 0 })
                              : val.toLocaleString('vi-VN')

                          return (
                            <td
                              key={p}
                              className={`py-2 px-3 text-right tabular-nums ${
                                isSummary
                                  ? 'font-bold text-slate-900 dark:text-slate-100'
                                  : 'text-slate-800 dark:text-slate-200'
                              }`}
                            >
                              {formatted}
                            </td>
                          )
                        })}
                      </tr>
                    )
                  })
                )
              )}

              {activeTab === 'INCOME' && (
                isDataLoading ? (
                  <tr><td colSpan={10} className="py-8 text-center text-[var(--text-muted)]">Đang nạp bảng Kết quả Kinh doanh...</td></tr>
                ) : !isData || isData.rows.length === 0 ? (
                  <tr><td colSpan={10} className="py-8 text-center text-[var(--text-muted)]">Chưa có dữ liệu KQKD cho mã {selectedSymbol}</td></tr>
                ) : (
                  visibleIsRows.map((row) => {
                    const level = row.hierarchy_level ?? 2
                    const isSummary = row.is_summary || level === 1
                    return (
                      <tr
                        key={row.item_code}
                        className={`transition-colors ${
                          level === 1
                            ? 'bg-slate-100/70 dark:bg-[var(--bg-surface-subtle)] font-bold border-t border-b border-slate-200 dark:border-[var(--border-hairline)]'
                            : level === 3
                            ? 'hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] text-slate-600 dark:text-[var(--text-secondary)]'
                            : 'hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] text-slate-800 dark:text-slate-200'
                        }`}
                      >
                        <td className={`py-2 px-3 ${level === 1 ? 'text-slate-900 dark:text-slate-100 font-bold' : ''}`}>
                          <div
                            className="flex items-center gap-1.5"
                            style={{ paddingLeft: `${(level - 1) * 16}px` }}
                          >
                            {level === 1 && (
                              <button
                                type="button"
                                aria-expanded={!collapsedGroups[row.item_code]}
                                aria-label={`${collapsedGroups[row.item_code] ? 'Mở rộng' : 'Thu gọn'} mục ${row.item_name}`}
                                onClick={() => toggleGroup(row.item_code)}
                                onKeyDown={(e) => handleTreeGroupKeyDown(e, row.item_code)}
                                className="p-0.5 min-w-[24px] min-h-[24px] rounded-[2px] hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] cursor-pointer inline-flex items-center justify-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)]"
                                title={collapsedGroups[row.item_code] ? 'Mở rộng mục con (→)' : 'Thu gọn mục con (←)'}
                              >
                                {collapsedGroups[row.item_code] ? (
                                  <ChevronRight className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                                ) : (
                                  <ChevronDown className="w-3.5 h-3.5 text-[var(--text-muted)]" aria-hidden="true" />
                                )}
                              </button>
                            )}
                            <span className="text-[10px] text-[var(--text-muted)] font-mono select-all">
                              [{row.item_code}]
                            </span>
                            <span className={level === 1 ? 'font-bold uppercase tracking-tight text-[11px]' : level === 3 ? 'text-[11px]' : 'font-medium text-xs'}>
                              {row.item_name}
                            </span>
                          </div>
                        </td>
                        {isData.periods.map((p) => {
                          const val = row.values[p]
                          if (val == null) {
                            return (
                              <td key={p} className="py-2 px-3 text-right text-[var(--text-muted)]">
                                —
                              </td>
                            )
                          }

                          if (isCommonSize) {
                            const denom = toiByPeriod[p]
                            const pct = denom && denom > 0 ? (val / denom) * 100 : null
                            return (
                              <td
                                key={p}
                                className={`py-2 px-3 text-right tabular-nums ${
                                  isSummary
                                    ? 'font-bold text-slate-900 dark:text-slate-100'
                                    : 'text-slate-700 dark:text-slate-300'
                                }`}
                              >
                                {pct != null ? `${pct.toFixed(2)}%` : '—'}
                              </td>
                            )
                          }

                          const formatted =
                            Math.abs(val) >= 1e9
                              ? (val / 1e9).toLocaleString('vi-VN', { maximumFractionDigits: 0 })
                              : val.toLocaleString('vi-VN')

                          return (
                            <td
                              key={p}
                              className={`py-2 px-3 text-right tabular-nums ${
                                isSummary
                                  ? 'font-bold text-slate-900 dark:text-slate-100'
                                  : 'text-slate-800 dark:text-slate-200'
                              }`}
                            >
                              {formatted}
                            </td>
                          )
                        })}
                      </tr>
                    )
                  })
                )
              )}

              {activeTab === 'CASH_FLOW' && (
                cfDataLoading ? (
                  <tr><td colSpan={10} className="py-8 text-center text-[var(--text-muted)]">Đang nạp bảng Lưu chuyển Tiền tệ...</td></tr>
                ) : !cfData || cfData.rows.length === 0 ? (
                  <tr><td colSpan={10} className="py-8 text-center text-[var(--text-muted)]">Chưa có dữ liệu LCTT cho mã {selectedSymbol}</td></tr>
                ) : (
                  visibleCfRows.map((row) => {
                    const level = row.hierarchy_level ?? 2
                    const isSummary = row.is_summary || level === 1
                    return (
                      <tr
                        key={row.item_code}
                        className={`transition-colors ${
                          level === 1
                            ? 'bg-slate-100/70 dark:bg-[var(--bg-surface-subtle)] font-bold border-t border-b border-slate-200 dark:border-[var(--border-hairline)]'
                            : 'hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)] text-slate-800 dark:text-slate-200'
                        }`}
                      >
                        <td className={`py-2 px-3 ${level === 1 ? 'text-slate-900 dark:text-slate-100 font-bold' : ''}`}>
                          <div className="flex items-center gap-1.5" style={{ paddingLeft: `${(level - 1) * 16}px` }}>
                            {level === 1 && (
                              <button
                                type="button"
                                onClick={() => toggleGroup(row.item_code)}
                                onKeyDown={(e) => handleTreeGroupKeyDown(e, row.item_code)}
                                className="p-0.5 hover:bg-slate-200 dark:hover:bg-[var(--bg-hover)] rounded-[2px] cursor-pointer"
                                aria-label={collapsedGroups[row.item_code] ? `Mở rộng ${row.item_name}` : `Thu gọn ${row.item_name}`}
                              >
                                {collapsedGroups[row.item_code] ? <ChevronRight className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                              </button>
                            )}
                            <span>{row.item_name}</span>
                          </div>
                        </td>
                        {cfData.periods.map((p) => {
                          const val = row.values[p]
                          if (val == null) {
                            return <td key={p} className="py-2 px-3 text-right text-slate-400">—</td>
                          }
                          const formatted =
                            Math.abs(val) >= 1e9
                              ? (val / 1e9).toLocaleString('vi-VN', { maximumFractionDigits: 0 })
                              : val.toLocaleString('vi-VN')
                          return (
                            <td
                              key={p}
                              className={`py-2 px-3 text-right tabular-nums ${
                                isSummary ? 'font-bold text-slate-900 dark:text-slate-100' : 'text-slate-800 dark:text-slate-200'
                              }`}
                            >
                              {formatted}
                            </td>
                          )
                        })}
                      </tr>
                    )
                  })
                )
              )}
            </tbody>
          </table>
        </div>
      </div>
    )}
  </div>
  )
}
