/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Smart Fallback Card for Empty Intersection Filters
 */

import React from 'react'
import { Info, RotateCcw, Building2, Layers } from 'lucide-react'

export interface NewsSmartFallbackCardProps {
  selectedCategory: string
  selectedSymbol: string
  categoryName: string
  onClearSymbol: () => void
  onClearCategory: () => void
  onResetAll: () => void
}

export const NewsSmartFallbackCard: React.FC<NewsSmartFallbackCardProps> = ({
  selectedCategory,
  selectedSymbol,
  categoryName,
  onClearSymbol,
  onClearCategory,
  onResetAll,
}) => {
  return (
    <div className="workstation-pane rounded-[2px] border-dashed border-slate-300 dark:border-[var(--border-subtle)] bg-slate-50/70 dark:bg-[var(--bg-surface-subtle)] p-8 text-center my-6">
      <div className="max-w-md mx-auto space-y-4">
        <div className="w-12 h-12 rounded-[2px] bg-[var(--accent-tangerine-soft)] border border-[var(--accent-tangerine)]/35 flex items-center justify-center text-orange-800 dark:text-[var(--accent-tangerine)] mx-auto">
          <Info className="w-6 h-6" aria-hidden="true" />
        </div>

        <div>
          <h3 className="text-base font-bold text-slate-900 dark:text-[var(--text-primary)]">
            Chưa có bài viết phù hợp
          </h3>
          <p className="text-xs text-slate-600 dark:text-[var(--text-secondary)] mt-1.5 leading-relaxed">
            Không tìm thấy bài viết nào thuộc chuyên mục{' '}
            <strong className="text-slate-800 dark:text-[var(--text-primary)] font-semibold">
              {categoryName}
            </strong>{' '}
            cho mã cổ phiếu{' '}
            <strong className="text-orange-800 dark:text-[var(--accent-tangerine)] font-mono font-bold">
              {selectedSymbol}
            </strong>{' '}
            trong khoảng thời gian đã chọn.
          </p>
        </div>

        {/* Action buttons */}
        <div className="flex flex-wrap items-center justify-center gap-2.5 pt-2">
          {selectedSymbol !== 'ALL' && (
            <button
              type="button"
              onClick={onClearCategory}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-semibold bg-white dark:bg-[var(--bg-surface)] border border-slate-200 dark:border-[var(--border-hairline)] text-slate-700 dark:text-[var(--text-primary)] hover:border-[var(--accent-tangerine)] hover:text-orange-800 dark:hover:text-[var(--accent-tangerine)] transition cursor-pointer"
            >
              <Building2 className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" aria-hidden="true" />
              <span>Xem tất cả tin của {selectedSymbol}</span>
            </button>
          )}

          {selectedCategory !== 'ALL' && (
            <button
              type="button"
              onClick={onClearSymbol}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-semibold bg-white dark:bg-[var(--bg-surface)] border border-slate-200 dark:border-[var(--border-hairline)] text-slate-700 dark:text-[var(--text-primary)] hover:border-[var(--accent-tangerine)] hover:text-orange-800 dark:hover:text-[var(--accent-tangerine)] transition cursor-pointer"
            >
              <Layers className="w-3.5 h-3.5 text-[var(--bull-mint)]" aria-hidden="true" />
              <span>Xem tin {categoryName} toàn ngành</span>
            </button>
          )}

          <button
            type="button"
            onClick={onResetAll}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-semibold text-slate-500 dark:text-[var(--text-secondary)] hover:text-slate-900 dark:hover:text-[var(--text-primary)] transition cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Đặt lại bộ lọc</span>
          </button>
        </div>
      </div>
    </div>
  )
}
