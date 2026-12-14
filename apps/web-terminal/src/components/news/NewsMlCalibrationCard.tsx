/**
 * @spec dac-ta-ky-thuat/SPEC_21_ML_NEWS_CLASSIFICATION_AND_IMPACT_CALIBRATION.md
 * Soft-Funnel ML News Classification & Per-Topic CAR(0,+2) Uplift Audit Card.
 */
import React, { useState } from 'react'
import { BrainCircuit, ChevronDown, ChevronUp, RefreshCw } from 'lucide-react'
import type { NewsMlCalibrationSummaryResponse } from '../../api'

const TOPIC_NAME_VI: Record<string, string> = {
  ALL_EVENTS: 'Toàn bộ sự kiện (Gốc)',
  NOISE_FILTERED: 'Sau lọc tin nhiễu ML',
  ASSET_QUALITY_NPL: 'Nợ xấu & Chất lượng tài sản',
  SBV_MONETARY_POLICY: 'Chính sách Tiền tệ & NHNN',
  EARNINGS_CAPITAL_DIVIDEND: 'KQKD, Tăng vốn & Cổ tức',
  CREDIT_DEPOSIT_RATES: 'Tín dụng & Lãi suất',
  GOVERNANCE_EXECUTIVE_LEGAL: 'Quản trị & Pháp lý',
  DIGITAL_RETAIL_ECOSYSTEM: 'Ngân hàng số & Bán lẻ',
}

export interface NewsMlCalibrationCardProps {
  data?: NewsMlCalibrationSummaryResponse | null
  isLoading: boolean
  isError?: boolean
  onRetry?: () => void
  selectedSymbol?: string
}

export const NewsMlCalibrationCard: React.FC<NewsMlCalibrationCardProps> = ({
  data,
  isLoading,
  isError = false,
  onRetry,
  selectedSymbol = 'ALL',
}) => {
  const [expanded, setExpanded] = useState(true)

  if (isLoading) {
    return (
      <section
        aria-label="Đang tải kết quả phân loại tin tức ML"
        className="workstation-pane rounded-[2px] p-4 min-h-[120px] animate-pulse space-y-2"
      >
        <div className="h-4 w-64 rounded-[2px] bg-slate-200 dark:bg-[var(--bg-surface-subtle)]" />
        <div className="h-20 rounded-[2px] bg-slate-200 dark:bg-[var(--bg-surface-subtle)]" />
      </section>
    )
  }

  if (isError) {
    return (
      <section
        aria-label="Lỗi tải kết quả phân loại tin tức ML"
        className="rounded-[2px] border border-rose-500/35 bg-rose-500/5 p-3 flex items-center justify-between gap-3"
      >
        <span className="text-xs text-slate-600 dark:text-[var(--text-secondary)]">
          Không thể tải dữ liệu kiểm định phân loại tin tức ML (SPEC_21).
        </span>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-[3px] text-xs font-bold bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] hover:brightness-110 transition cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Thử lại
          </button>
        )}
      </section>
    )
  }

  if (!data || data.topics.length === 0) {
    return null
  }

  const sourceLabel =
    data.funnel1_label_source === 'manual_csv' ? 'Nhãn chuẩn tay (CSV)' : 'Nhãn tự động (Weak)'

  return (
    <section
      aria-label="Bộ lọc Tin tức ML và Kiểm định Tác động Giá theo Chủ đề"
      className="workstation-pane rounded-[2px] p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2.5">
        <div className="flex items-center gap-2">
          <BrainCircuit className="w-4 h-4 text-[var(--accent-tangerine)] shrink-0" aria-hidden="true" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-900 dark:text-[var(--text-primary)]">
            Phân loại Tin tức ML & Kiểm định theo Chủ đề (Locked Test ≥ 2025)
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono-tabular text-slate-600 dark:text-[var(--text-secondary)]">
          <span title="Độ chính xác phân loại chủ đề ngoài mẫu (TF-IDF + LogisticRegression)">
            Macro-F1:{' '}
            <strong className="text-slate-900 dark:text-[var(--text-primary)]">
              {data.funnel1_test_macro_f1.toFixed(4)}
            </strong>
          </span>
          <span>•</span>
          <span title="Hệ số tương quan Matthews trên tập kiểm thử ngoài mẫu">
            MCC:{' '}
            <strong className="text-slate-900 dark:text-[var(--text-primary)]">
              {data.funnel1_test_mcc.toFixed(4)}
            </strong>
          </span>
          <span>•</span>
          <span>
            Nguồn nhãn:{' '}
            <strong className="text-slate-900 dark:text-[var(--text-primary)]">{sourceLabel}</strong>
          </span>
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[2px] border border-slate-300 dark:border-[var(--border-hairline)] text-[11px] font-sans font-semibold text-slate-700 dark:text-[var(--text-primary)] hover:bg-slate-100 dark:hover:bg-[var(--bg-surface-subtle)] transition cursor-pointer"
          >
            {expanded ? (
              <>
                Thu gọn <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
              </>
            ) : (
              <>
                Xem chi tiết <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
              </>
            )}
          </button>
        </div>
      </div>

      {data.symbol && data.symbol_scored_count != null && (
        <div
          aria-label={`Thống kê ML riêng cho ${data.symbol}`}
          className="flex flex-wrap items-center gap-3 px-3 py-2 rounded-[2px] bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-[11px] font-mono-tabular"
        >
          <span className="font-sans font-semibold text-slate-800 dark:text-[var(--text-primary)]">
            Riêng mã {data.symbol || selectedSymbol}:
          </span>
          <span>
            Đã chấm điểm: <strong>{data.symbol_scored_count.toLocaleString('en-US')}</strong> bài
          </span>
          <span className="text-emerald-700 dark:text-[var(--bull-mint)]">
            Tích cực: <strong>{(data.symbol_pos_count ?? 0).toLocaleString('en-US')}</strong>
          </span>
          <span className="text-rose-700 dark:text-[var(--bear-coral)]">
            Rủi ro: <strong>{(data.symbol_neg_count ?? 0).toLocaleString('en-US')}</strong>
          </span>
          <span className="text-amber-700 dark:text-amber-300">
            Nhiễu cao (&gt;50%): <strong>{(data.symbol_noise_count ?? 0).toLocaleString('en-US')}</strong>
          </span>
        </div>
      )}

      {expanded && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead>
              <tr className="border-b border-slate-200 dark:border-[var(--border-hairline)] text-[11px] uppercase tracking-wider text-slate-500 dark:text-[var(--text-muted)]">
                <th className="py-2 pr-3 text-left font-semibold">Nhóm chủ đề</th>
                <th className="py-2 px-2 text-right font-semibold">Sự kiện</th>
                <th className="py-2 px-2 text-right font-semibold">Top 10% CAR</th>
                <th className="py-2 px-2 text-right font-semibold">Bottom 10% CAR</th>
                <th className="py-2 px-2 text-right font-semibold">Chênh lệch (bps)</th>
                <th className="py-2 px-2 text-right font-semibold">t-stat</th>
                <th className="py-2 px-2 text-right font-semibold">FDR q-value</th>
                <th className="py-2 pl-2 text-center font-semibold">Kết luận thống kê</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-[var(--border-hairline)]">
              {data.topics.map((row) => {
                const spreadPositive = row.spread_bps > 0
                return (
                  <tr
                    key={row.topic_code}
                    className="h-9 hover:bg-slate-50 dark:hover:bg-[var(--bg-surface-subtle)]/50 transition-colors"
                  >
                    <td className="py-1.5 pr-3 text-left font-medium text-slate-900 dark:text-[var(--text-primary)]">
                      {TOPIC_NAME_VI[row.topic_code] || row.topic_code}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                      {row.n_events.toLocaleString('en-US')}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                      {row.top10_mean_car_bps >= 0 ? '+' : ''}
                      {row.top10_mean_car_bps.toFixed(1)}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                      {row.bot10_mean_car_bps >= 0 ? '+' : ''}
                      {row.bot10_mean_car_bps.toFixed(1)}
                    </td>
                    <td
                      className={`py-1.5 px-2 text-right font-mono-tabular font-semibold ${
                        spreadPositive
                          ? 'text-emerald-700 dark:text-[var(--bull-emerald)]'
                          : 'text-rose-700 dark:text-[var(--bear-coral)]'
                      }`}
                    >
                      {spreadPositive ? '+' : ''}
                      {row.spread_bps.toFixed(1)}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                      {row.t_stat.toFixed(2)}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono-tabular text-slate-700 dark:text-[var(--text-secondary)]">
                      {row.fdr_q_value.toFixed(4)}
                    </td>
                    <td className="py-1.5 pl-2 text-center">
                      {row.is_significant_fdr ? (
                        <span className="inline-block px-2 py-0.5 rounded-[2px] text-[10px] font-bold bg-emerald-500/15 text-emerald-700 dark:text-[var(--bull-emerald)]">
                          Có ý nghĩa (FDR)
                        </span>
                      ) : row.p_value < 0.15 ? (
                        <span className="inline-block px-2 py-0.5 rounded-[2px] text-[10px] font-semibold bg-amber-500/15 text-amber-700 dark:text-amber-300">
                          Tín hiệu yếu (p={row.p_value.toFixed(2)})
                        </span>
                      ) : (
                        <span className="inline-block px-2 py-0.5 rounded-[2px] text-[10px] font-medium bg-slate-200/70 dark:bg-[var(--bg-surface-subtle)] text-slate-600 dark:text-[var(--text-muted)]">
                          Chưa đủ bằng chứng
                        </span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
