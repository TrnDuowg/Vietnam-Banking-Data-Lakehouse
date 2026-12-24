import React, { useState } from 'react'
import {
  Coins,
  FileCheck,
  TrendingUp,
  Percent,
  Search,
  CheckCircle2,
  Calendar,
  Building2,
  Landmark,
  FileText,
} from 'lucide-react'
import { useDividendRanking, useBankDividends } from '../queries/useFinancials'
import { CockpitErrorBoundary } from './CockpitErrorBoundary'

interface DividendTrackerWidgetProps {
  selectedSymbol: string
  onSelectSymbol: (symbol: string) => void
}

export const DividendTrackerWidget: React.FC<DividendTrackerWidgetProps> = ({
  selectedSymbol,
  onSelectSymbol,
}) => {
  const [searchQuery, setSearchQuery] = useState('')
  const {
    data: rankingData,
    isLoading: rankingLoading,
    isError: rankingError,
    refetch: refetchRanking,
  } = useDividendRanking()
  const {
    data: historyData,
    isLoading: historyLoading,
    isError: historyError,
    refetch: refetchHistory,
  } = useBankDividends(selectedSymbol)

  const rankings = rankingData?.ranking || []
  const history = historyData?.history || []

  // Nhóm phân loại chính sách phân phối lợi nhuận với các ngân hàng chưa có số liệu cổ tức
  const isRetainProfitCAR = ['ABB', 'BVB', 'NVB'].includes(selectedSymbol)
  const isPendingAGM = selectedSymbol === 'VBB'

  // Lọc theo tìm kiếm mã hoặc tên ngân hàng
  const filteredRankings = rankings.filter(
    (b) =>
      b.symbol.toLowerCase().includes(searchQuery.toLowerCase().trim()) ||
      b.bank_name.toLowerCase().includes(searchQuery.toLowerCase().trim())
  )

  // Thống kê nhanh toàn ngành
  const stats = React.useMemo(() => {
    if (rankings.length === 0) return null
    const topStock = [...rankings].sort((a, b) => b.latest_stock_rate - a.latest_stock_rate)[0]
    const topCash = [...rankings].sort((a, b) => b.latest_cash_rate - a.latest_cash_rate)[0]
    const avgTotal = rankings.reduce((acc, b) => acc + b.total_rate, 0) / rankings.length
    return {
      trackedCount: rankings.length,
      topStockSymbol: topStock?.symbol || '—',
      topStockRate: topStock?.latest_stock_rate || 0,
      topCashSymbol: topCash?.symbol || '—',
      topCashRate: topCash?.latest_cash_rate || 0,
      avgTotal: avgTotal.toFixed(1),
    }
  }, [rankings])

  return (
    <CockpitErrorBoundary widgetName="Theo dõi cổ tức ngân hàng" onReset={refetchRanking}>
      <div className="space-y-3.5 font-mono">
        {/* 1. TOP STATS CARDS */}
        {stats && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="workstation-pane rounded-[2px] p-3 flex items-center justify-between">
              <div>
                <div className="text-[10px] text-slate-500 uppercase tracking-wider font-semibold">
                  Ngân hàng có lịch sử cổ tức
                </div>
                <div className="text-2xl font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)] mt-0.5">
                  {stats.trackedCount} <span className="text-xs font-normal text-slate-500">/ 27 mã</span>
                </div>
                <div className="text-[10px] text-emerald-700 dark:text-[var(--bull-mint)] mt-0.5">
                  Dữ liệu NQ ĐHĐCĐ & HĐQT
                </div>
              </div>
              <div className="w-9 h-9 rounded-[2px] bg-[var(--accent-tangerine)]/10 text-[var(--accent-tangerine)] flex items-center justify-center shrink-0">
                <Building2 className="w-4 h-4" />
              </div>
            </div>

            <div className="workstation-pane rounded-[2px] p-3 flex items-center justify-between">
              <div>
                <div className="text-[10px] text-slate-500 uppercase tracking-wider font-semibold">
                  Cổ tức cổ phiếu cao nhất
                </div>
                <div className="text-2xl font-bold font-mono-tabular text-amber-800 dark:text-[var(--accent-tangerine)] mt-0.5">
                  {stats.topStockRate.toFixed(1)}%
                </div>
                <div className="text-[10px] text-slate-500 mt-0.5">
                  Mã dẫn đầu: <strong className="text-slate-800 dark:text-[var(--text-primary)]">{stats.topStockSymbol}</strong>
                </div>
              </div>
              <div className="w-9 h-9 rounded-[2px] bg-[var(--bull-mint)]/10 text-emerald-700 dark:text-[var(--bull-mint)] flex items-center justify-center shrink-0">
                <TrendingUp className="w-4 h-4" />
              </div>
            </div>

            <div className="workstation-pane rounded-[2px] p-3 flex items-center justify-between">
              <div>
                <div className="text-[10px] text-slate-500 uppercase tracking-wider font-semibold">
                  Cổ tức tiền mặt cao nhất
                </div>
                <div className="text-2xl font-bold font-mono-tabular text-emerald-700 dark:text-[var(--bull-mint)] mt-0.5">
                  {stats.topCashRate.toFixed(1)}%
                </div>
                <div className="text-[10px] text-slate-500 mt-0.5">
                  Mã dẫn đầu: <strong className="text-slate-800 dark:text-[var(--text-primary)]">{stats.topCashSymbol}</strong>
                </div>
              </div>
              <div className="w-9 h-9 rounded-[2px] bg-[var(--accent-gold)]/10 text-amber-800 dark:text-[var(--accent-gold)] flex items-center justify-center shrink-0">
                <Coins className="w-4 h-4" />
              </div>
            </div>

            <div className="workstation-pane rounded-[2px] p-3 flex items-center justify-between">
              <div>
                <div className="text-[10px] text-slate-500 uppercase tracking-wider font-semibold">
                  Tỷ lệ chi trả trung bình
                </div>
                <div className="text-2xl font-bold font-mono-tabular text-amber-800 dark:text-[var(--accent-gold)] mt-0.5">
                  {stats.avgTotal}%
                </div>
                <div className="text-[10px] text-slate-500 mt-0.5">
                  Mệnh giá chuẩn 10.000 đ
                </div>
              </div>
              <div className="w-9 h-9 rounded-[2px] bg-[var(--accent-gold)]/10 text-amber-800 dark:text-[var(--accent-gold)] flex items-center justify-center shrink-0">
                <Percent className="w-4 h-4" />
              </div>
            </div>
          </div>
        )}

        {/* 2. MAIN 2-COLUMN ASYMMETRIC GRID */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3.5 items-stretch">
          {/* CỘT TRÁI (col-span-7): BẢNG XẾP HẠNG CỔ TỨC TOÀN NGÀNH */}
          <div className="lg:col-span-7 workstation-pane rounded-[2px] p-3.5 flex flex-col justify-between min-h-[520px]">
            <div>
              {/* Header & Search */}
              <div className="flex flex-wrap items-center justify-between gap-2.5 pb-2.5 mb-2.5 border-b border-slate-100 dark:border-[var(--border-hairline)]">
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)] flex items-center gap-2">
                    <span>Bảng Xếp Hạng Chi Trả Cổ Tức Mới Nhất</span>
                    <span className="text-[10px] font-normal px-1.5 py-0.2 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-500 border border-slate-200 dark:border-[var(--border-hairline)]">
                      ĐHĐCĐ & HĐQT
                    </span>
                  </h3>
                  <p className="text-[10px] text-[var(--text-muted)] mt-0.5">
                    Xếp theo tổng tỷ lệ chi trả cổ tức phê duyệt qua nghị quyết gần nhất
                  </p>
                </div>

                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    placeholder="Lọc mã hoặc tên..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="pl-8 pr-2.5 py-1 rounded-[2px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-xs text-slate-900 dark:text-[var(--text-primary)] placeholder-slate-400 focus:outline-none focus:border-[var(--accent-tangerine)] w-36 sm:w-48 font-mono"
                  />
                </div>
              </div>

              {/* Ranking Table */}
              {rankingLoading ? (
                <div className="py-20 text-center text-xs text-slate-500">
                  Đang tải bảng xếp hạng cổ tức...
                </div>
              ) : rankingError ? (
                <div className="py-16 text-center text-xs space-y-2">
                  <div className="font-bold text-rose-700 dark:text-rose-400">
                    Không thể tải bảng xếp hạng cổ tức.
                  </div>
                  <button
                    type="button"
                    onClick={() => void refetchRanking()}
                    className="px-3 py-1 rounded-[2px] border border-rose-300 dark:border-rose-500/40 text-rose-700 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-500/15 cursor-pointer"
                  >
                    Thử lại
                  </button>
                </div>
              ) : filteredRankings.length === 0 ? (
                <div className="py-16 text-center text-xs text-slate-500">
                  Không tìm thấy ngân hàng phù hợp với từ khóa "{searchQuery}".
                </div>
              ) : (
                <div className="overflow-x-auto max-h-[460px] overflow-y-auto border border-slate-200 dark:border-[var(--border-hairline)] rounded-[2px]">
                  <table className="w-full text-xs">
                    <thead className="sticky top-0 bg-slate-50 dark:bg-[var(--bg-surface-subtle)] z-10 border-b border-slate-200 dark:border-[var(--border-hairline)] text-[10px] font-bold tracking-wider uppercase text-slate-500 select-none">
                      <tr>
                        <th className="py-2 px-2.5 text-left">MÃ CP</th>
                        <th className="py-2 px-2 text-center">NIÊN ĐỘ</th>
                        <th className="py-2 px-2.5 text-right">TIỀN MẶT</th>
                        <th className="py-2 px-2.5 text-right">CỔ PHIẾU</th>
                        <th className="py-2 px-3 text-right">TỔNG TỶ LỆ</th>
                        <th className="py-2 px-2 text-center">SỐ NĂM</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)]">
                      {filteredRankings.map((b) => {
                        const isSelected = b.symbol === selectedSymbol
                        return (
                          <tr
                            key={b.symbol}
                            onClick={() => onSelectSymbol(b.symbol)}
                            className={`cursor-pointer transition-colors ${
                              isSelected
                                ? 'bg-amber-50/80 dark:bg-[var(--accent-tangerine)]/15 border-l-2 border-[var(--accent-tangerine)] font-semibold'
                                : 'hover:bg-slate-50 dark:hover:bg-[var(--bg-hover)]'
                            }`}
                          >
                            <td className="py-2 px-2.5 text-left">
                              <div className="flex items-center space-x-1.5">
                                <span className="font-bold text-slate-900 dark:text-[var(--text-primary)] font-mono">
                                  {b.symbol}
                                </span>
                                {isSelected && (
                                  <span className="w-1.5 h-1.5 rounded-[1px] bg-[var(--accent-tangerine)]" />
                                )}
                              </div>
                              <div className="text-[10px] text-[var(--text-muted)] truncate max-w-[150px]">
                                {b.bank_name}
                              </div>
                            </td>
                            <td className="py-2 px-2 text-center text-slate-600 dark:text-slate-300 font-mono-tabular">
                              {b.latest_year}
                            </td>
                            <td className="py-2 px-2.5 text-right font-mono-tabular">
                              {b.latest_cash_rate > 0 ? (
                                <span className="text-emerald-700 dark:text-[var(--bull-mint)] font-bold">
                                  {b.latest_cash_rate.toFixed(1)}%
                                </span>
                              ) : (
                                <span className="text-[var(--text-muted)]">—</span>
                              )}
                            </td>
                            <td className="py-2 px-2.5 text-right font-mono-tabular">
                              {b.latest_stock_rate > 0 ? (
                                <span className="text-amber-800 dark:text-[var(--accent-tangerine)] font-bold">
                                  {b.latest_stock_rate.toFixed(1)}%
                                </span>
                              ) : (
                                <span className="text-[var(--text-muted)]">—</span>
                              )}
                            </td>
                            <td className="py-2 px-3 text-right font-mono-tabular">
                              <span className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-bold bg-amber-50 dark:bg-[var(--accent-gold)]/15 text-amber-800 dark:text-[var(--accent-gold)] border border-amber-200 dark:border-[var(--accent-gold)]/30">
                                {b.total_rate.toFixed(1)}%
                              </span>
                            </td>
                            <td className="py-2 px-2 text-center font-mono-tabular text-slate-500 text-[11px]">
                              {b.history_count} kỳ
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="pt-2 text-[10px] text-[var(--text-muted)] flex items-center justify-between border-t border-slate-100 dark:border-[var(--border-hairline)] mt-2">
              <span>Bấm vào một hàng để xem dòng thời gian chi tiết bên phải</span>
              <span className="font-semibold">{filteredRankings.length} ngân hàng niêm yết</span>
            </div>
          </div>

          {/* CỘT PHẢI (col-span-5): DÒNG THỜI GIAN LỊCH SỬ CỦA NGÂN HÀNG ĐANG CHỌN */}
          <div className="lg:col-span-5 workstation-pane rounded-[2px] p-3.5 flex flex-col justify-between min-h-[520px]">
            <div>
              {/* Header */}
              <div className="pb-2.5 mb-2.5 border-b border-slate-100 dark:border-[var(--border-hairline)] flex items-center justify-between">
                <div>
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)] flex items-center gap-1.5">
                    <span>Lịch Sử Cổ Tức {selectedSymbol}</span>
                    <span className="text-[10px] px-1.5 py-0.2 rounded-[2px] bg-amber-50 dark:bg-[var(--accent-tangerine)]/15 text-amber-800 dark:text-[var(--accent-tangerine)] border border-amber-200 dark:border-[var(--accent-tangerine)]/30">
                      {history.length} niên độ
                    </span>
                  </h3>
                  <p className="text-[10px] text-[var(--text-muted)] mt-0.5">
                    Nghị quyết ĐHĐCĐ & HĐQT phê duyệt phân phối lợi nhuận
                  </p>
                </div>

                <div className="p-1 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-slate-400 text-xs font-bold px-2 border border-slate-200 dark:border-[var(--border-hairline)]">
                  {selectedSymbol}
                </div>
              </div>

              {/* History Timeline */}
              {historyLoading ? (
                <div className="py-20 text-center text-xs text-slate-500">
                  Đang tải lịch sử chi trả {selectedSymbol}...
                </div>
              ) : historyError ? (
                <div className="py-16 text-center text-xs space-y-2">
                  <div className="font-bold text-rose-700 dark:text-rose-400">
                    Không thể tải lịch sử cổ tức {selectedSymbol}.
                  </div>
                  <button
                    type="button"
                    onClick={() => void refetchHistory()}
                    className="px-3 py-1 rounded-[2px] border border-rose-300 dark:border-rose-500/40 text-rose-700 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-500/15 cursor-pointer"
                  >
                    Thử lại
                  </button>
                </div>
              ) : history.length === 0 ? (
                <div className="py-14 text-center text-xs space-y-3 px-4">
                  <div className="w-10 h-10 rounded-[2px] mx-auto flex items-center justify-center bg-slate-100 dark:bg-[var(--bg-surface-subtle)] text-[var(--text-muted)] border border-slate-200 dark:border-[var(--border-hairline)]">
                    <Landmark className="w-5 h-5" />
                  </div>
                  <div className="space-y-1">
                    <div className="flex items-center justify-center gap-1.5 flex-wrap">
                      <span className="font-bold text-slate-800 dark:text-slate-200">{selectedSymbol}</span>
                      {isRetainProfitCAR ? (
                        <span className="px-2 py-0.5 rounded-[2px] text-[10px] font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-400 border border-amber-200 dark:border-amber-800/50">
                          Giữ lại 100% LN (CAR Basel II)
                        </span>
                      ) : isPendingAGM ? (
                        <span className="px-2 py-0.5 rounded-[2px] text-[10px] font-bold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-300 dark:border-slate-700">
                          Chưa công bố nghị quyết ĐHĐCĐ
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-[2px] text-[10px] font-bold bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                          Không ghi nhận chi trả cổ tức
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)] max-w-xs mx-auto leading-relaxed">
                      {isRetainProfitCAR
                        ? 'Nghị quyết ĐHĐCĐ thông qua phương án giữ lại toàn bộ lợi nhuận sau trích lập các quỹ nhằm củng cố hệ số an toàn vốn CAR chuẩn Basel II.'
                        : isPendingAGM
                        ? 'Ngân hàng đang hoàn thiện phương án phân phối lợi nhuận và chuẩn bị công bố tài liệu phiên họp ĐHĐCĐ theo quy định UBCKNN.'
                        : `Chưa ghi nhận nghị quyết công bố tỷ lệ cổ tức cho mã ${selectedSymbol} trong hồ sơ công bố thông tin.`}
                    </p>
                  </div>
                  <div className="inline-flex items-center gap-1 text-[10px] text-[var(--text-muted)] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] px-2.5 py-1 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)]">
                    <FileText className="w-3 h-3 text-[var(--text-muted)]" />
                    <span>Nguồn: Hồ sơ công bố thông tin & BCTC kiểm toán</span>
                  </div>
                </div>
              ) : (
                <div className="space-y-2.5 overflow-y-auto max-h-[440px] pr-1">
                  {history.map((h, idx) => (
                    <div
                      key={idx}
                      className="p-3 rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)] bg-slate-50/60 dark:bg-[var(--bg-surface-subtle)]/70 space-y-2"
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center space-x-1.5">
                          <Calendar className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
                          <span className="text-xs font-bold text-slate-900 dark:text-[var(--text-primary)]">
                            Niên độ tài chính {h.year}
                          </span>
                        </div>
                        {h.total_rate && (
                          <span className="px-2 py-0.5 rounded-[2px] text-[11px] font-bold font-mono-tabular bg-amber-50 dark:bg-[var(--accent-gold)]/15 text-amber-800 dark:text-[var(--accent-gold)] border border-amber-200 dark:border-[var(--accent-gold)]/30">
                            Tổng {h.total_rate}%
                          </span>
                        )}
                      </div>

                      {/* Cash vs Stock Breakdown */}
                      <div className="grid grid-cols-2 gap-2 text-xs">
                        <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-canvas)] border border-slate-200 dark:border-[var(--border-hairline)]">
                          <div className="text-[10px] text-slate-500 uppercase">Tiền mặt</div>
                          <div className="font-bold text-emerald-700 dark:text-[var(--bull-mint)] font-mono-tabular mt-0.5">
                            {h.cash_rate ? `${h.cash_rate}%` : '0%'}
                          </div>
                        </div>

                        <div className="p-2 rounded-[2px] bg-white dark:bg-[var(--bg-canvas)] border border-slate-200 dark:border-[var(--border-hairline)]">
                          <div className="text-[10px] text-slate-500 uppercase">Cổ phiếu</div>
                          <div className="font-bold text-amber-800 dark:text-[var(--accent-tangerine)] font-mono-tabular mt-0.5">
                            {h.stock_rate ? `${h.stock_rate}%` : '0%'}
                          </div>
                        </div>
                      </div>

                      {/* Filing Reference */}
                      {h.filing_name && (
                        <div className="text-[10px] text-[var(--text-muted)] flex items-center space-x-1 truncate pt-1 border-t border-slate-200/60 dark:border-[var(--border-hairline)]">
                          <FileCheck className="w-3 h-3 text-emerald-500 shrink-0" />
                          <span className="truncate" title={h.filing_name}>
                            {h.filing_name}
                          </span>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="pt-2 text-[10px] text-[var(--text-muted)] flex items-center justify-between border-t border-slate-100 dark:border-[var(--border-hairline)] mt-2">
              <span className="flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3 text-emerald-500" />
                Hồ sơ công bố thông tin ĐHĐCĐ
              </span>
              <span>ĐHĐCĐ Thường niên</span>
            </div>
          </div>
        </div>
      </div>
    </CockpitErrorBoundary>
  )
}
export default DividendTrackerWidget
