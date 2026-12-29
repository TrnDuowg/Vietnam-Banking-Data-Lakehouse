import React from 'react'
import { ShieldAlert, ShieldCheck, Layers, TrendingUp, TrendingDown } from 'lucide-react'
import type { TaScorecardResponse } from '../../api'
import { formatPValue, formatSignedBps } from './taLabShared'

interface TaConsensusBannerProps {
  data: TaScorecardResponse
}

export const TaConsensusBanner: React.FC<TaConsensusBannerProps> = ({ data }) => {
  const { consensus } = data
  const isCrowdTrap =
    consensus.consensus_label_vi.toUpperCase().includes('BẪY SỐ ĐÔNG') ||
    (consensus.verified_bullish_count === 0 &&
      consensus.verified_bearish_count === 0 &&
      consensus.bullish_count + consensus.bearish_count > 0)

  const bannerAccent = isCrowdTrap
    ? 'border-amber-500/40 bg-amber-500/8'
    : consensus.verified_weighted_score > 0
    ? 'border-emerald-500/40 bg-emerald-500/8'
    : consensus.verified_weighted_score < 0
    ? 'border-rose-500/40 bg-rose-500/8'
    : 'border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]'

  return (
    <div className="space-y-3">
      {/* 1. Anti-Snooping Consensus Banner + 4 KPI Cards (Balanced natural height, zero empty void) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-start">
        <div className={`lg:col-span-6 workstation-pane p-4 border ${bannerAccent} flex flex-col justify-between`}>
          <div className="flex items-start justify-between gap-2">
            <div>
              <div
                className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)]"
                title="Whitebox Consensus: tổng hợp tín hiệu có trọng số từ các mô hình đã vượt kiểm định"
              >
                Tổng Hợp Tín Hiệu · {data.symbol} ({data.timeframe}, giữ {data.horizon} phiên)
              </div>
              <div className="mt-1 flex items-center gap-2">
                {isCrowdTrap ? (
                  <ShieldAlert className="w-5 h-5 text-amber-700 dark:text-[var(--warn-amber)] shrink-0" />
                ) : (
                  <ShieldCheck className="w-5 h-5 text-emerald-700 dark:text-[var(--bull-mint)] shrink-0" />
                )}
                <h2 className="text-base font-bold text-[var(--text-primary)] tracking-tight">
                  {consensus.consensus_label_vi}
                </h2>
              </div>
            </div>
            <div className="text-right font-mono-tabular shrink-0" title="Verified Score: chỉ số tổng hợp đã lọc nhiễu đa giả thuyết">
              <div className="text-[10px] uppercase text-[var(--text-muted)]">Chỉ Số Tổng Hợp</div>
              <div className="text-xl font-bold text-[var(--text-primary)]">
                {consensus.verified_weighted_score >= 0 ? '+' : ''}
                {consensus.verified_weighted_score.toFixed(2)}
              </div>
            </div>
          </div>

          <p className="mt-2 text-xs text-[var(--text-secondary)] leading-relaxed">
            {consensus.summary_vi}
          </p>

          <div className="mt-2.5 pt-2 border-t border-[var(--border-hairline)] flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] font-mono-tabular">
            <span>
              Đầu ra thô: <strong className="text-emerald-700 dark:text-[var(--bull-mint)]">{consensus.bullish_count} Tăng (+1)</strong> /{' '}
              <strong className="text-rose-700 dark:text-[var(--bear-coral)]">{consensus.bearish_count} Giảm (-1)</strong> /{' '}
              <span className="text-[var(--text-muted)]">{consensus.neutral_count} Trung tính (0)</span>
            </span>
            <span title="Mô hình đạt cả 3 kiểm định: Hansen SPA, MCS 90% và Storey FDR">
              Đạt kiểm định:{' '}
              <strong className="text-[var(--text-primary)]">
                {consensus.verified_bullish_count} Tăng / {consensus.verified_bearish_count} Giảm
              </strong>
            </span>
          </div>
        </div>

        {/* 4-Tier Numeric KPI Cards — compact natural height, single outer pane with divide-x */}
        <div className="lg:col-span-6 workstation-pane grid grid-cols-2 sm:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-[var(--border-hairline)]">
          <div className="p-3.5 flex flex-col justify-between gap-1.5">
            <div className="text-xs uppercase tracking-wider text-[var(--text-muted)]">Tổng mô hình</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)]">
              {data.total_rows}
            </div>
            <div className="text-xs text-[var(--text-secondary)]">10 nhóm</div>
          </div>

          <div
            className="p-3.5 flex flex-col justify-between gap-1.5"
            title="Mô hình vượt qua cả 3 ngưỡng: Hansen SPA < 0.1, FDR q < 0.1 và CSCV PBO < 0.5"
          >
            <div className="text-xs uppercase tracking-wider text-[var(--text-muted)]">Đáng tin cậy</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)]">
              {data.verified_survivors}
            </div>
            <span className="inline-flex w-fit px-1.5 py-0.5 text-xs font-semibold rounded-[6px] bg-emerald-500/12 text-[var(--bull-mint)]">
              Đạt kiểm định
            </span>
          </div>

          <div className="p-3.5 flex flex-col justify-between gap-1.5">
            <div className="text-xs uppercase tracking-wider text-[var(--text-muted)]">Hiệu quả thấp</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)]">
              {data.marginal_edges}
            </div>
            <span className="inline-flex w-fit px-1.5 py-0.5 text-xs font-semibold rounded-[6px] bg-amber-500/12 text-[var(--warn-amber)]">
              Cần theo dõi
            </span>
          </div>

          <div className="p-3.5 flex flex-col justify-between gap-1.5">
            <div className="text-xs uppercase tracking-wider text-[var(--text-muted)]">Bác bỏ / Thiếu</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)]">
              {data.snooping_noise + data.insufficient_data}
            </div>
            <span className="inline-flex w-fit px-1.5 py-0.5 text-xs font-semibold rounded-[6px] bg-rose-500/10 text-[var(--bear-coral)]">
              {data.snooping_noise} nhiễu · {data.insufficient_data} thiếu
            </span>
          </div>
        </div>
      </div>

      {/* 2. 10-School Breakdown & Top Drivers (Natural height, clean short names, no -0) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-start">
        <div className="lg:col-span-7 workstation-pane p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
              <Layers className="w-4 h-4 text-[var(--accent-tangerine)]" aria-hidden="true" />
              Phân Bố Theo 10 Nhóm Mô Hình
            </div>
            <span className="text-xs font-mono text-[var(--text-muted)]">
              Tăng / Trung tính / Giảm
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
            {consensus.school_breakdown.map((s) => {
              const shortLabel = s.school_name_vi.replace(/^Trường phái\s+/i, '')
              return (
                <div
                  key={s.school_id}
                  className="p-2.5 rounded-[8px] bg-[var(--bg-surface-subtle)] hover:bg-[var(--bg-hover)] transition-colors flex flex-col justify-between gap-1"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-xs font-mono font-bold text-[var(--accent-tangerine)]">
                      {s.school_code}
                    </span>
                    {s.verified_survivors > 0 && (
                      <span className="px-1.5 text-xs font-mono font-bold rounded-[6px] bg-emerald-500/15 text-[var(--bull-mint)]">
                        {s.verified_survivors}✓
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-[var(--text-secondary)] line-clamp-1" title={s.school_name_vi}>
                    {shortLabel}
                  </div>
                  <div className="font-mono-tabular text-xs flex items-center justify-between pt-0.5">
                    <span className={s.bullish > 0 ? 'text-[var(--bull-mint)] font-semibold' : 'text-[var(--text-muted)]'}>
                      {s.bullish > 0 ? `+${s.bullish}` : '0'}
                    </span>
                    <span className="text-[var(--text-muted)]">{s.neutral}</span>
                    <span className={s.bearish > 0 ? 'text-[var(--bear-coral)] font-semibold' : 'text-[var(--text-muted)]'}>
                      {s.bearish > 0 ? `-${s.bearish}` : '0'}
                    </span>
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        {/* Drivers list — honest label when 0 verified survivors */}
        <div className="lg:col-span-5 workstation-pane p-4 space-y-3">
          {data.verified_survivors === 0 && (
            <div className="text-xs text-[var(--warn-amber)] font-semibold border-b border-[var(--border-hairline)] pb-2">
              Lưu ý: 0/{data.total_rows} mô hình đạt kiểm định FDR/SPA — danh sách dưới chỉ là tín hiệu đầu ra thô.
            </div>
          )}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--bull-mint)]">
              <TrendingUp className="w-3.5 h-3.5" aria-hidden="true" />
              Đầu ra Tăng
            </div>
            {consensus.top_bullish_drivers.length === 0 ? (
              <div className="text-xs text-[var(--text-muted)]">
                Chưa có mô hình dự báo tăng đạt ngưỡng tin cậy.
              </div>
            ) : (
              <ul className="divide-y divide-[var(--border-hairline)]">
                {consensus.top_bullish_drivers.slice(0, 3).map((d) => (
                  <li key={d.model_id} className="flex items-center justify-between gap-2 text-xs py-1.5">
                    <span className="truncate font-medium text-[var(--text-primary)]" title={d.name_vi}>
                      {d.name_vi}
                    </span>
                    <span className="font-mono-tabular text-xs text-[var(--text-secondary)] shrink-0">
                      {formatSignedBps(d.expectancy_bps)} bps · q={formatPValue(d.fdr_q_value)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="space-y-2 pt-2 border-t border-[var(--border-hairline)]">
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--bear-coral)]">
              <TrendingDown className="w-3.5 h-3.5" aria-hidden="true" />
              Đầu ra Giảm
            </div>
            {consensus.top_bearish_drivers.length === 0 ? (
              <div className="text-xs text-[var(--text-muted)]">
                Chưa có mô hình dự báo giảm đạt ngưỡng tin cậy.
              </div>
            ) : (
              <ul className="divide-y divide-[var(--border-hairline)]">
                {consensus.top_bearish_drivers.slice(0, 3).map((d) => (
                  <li key={d.model_id} className="flex items-center justify-between gap-2 text-xs py-1.5">
                    <span className="truncate font-medium text-[var(--text-primary)]" title={d.name_vi}>
                      {d.name_vi}
                    </span>
                    <span className="font-mono-tabular text-xs text-[var(--text-secondary)] shrink-0">
                      {formatSignedBps(d.expectancy_bps)} bps · q={formatPValue(d.fdr_q_value)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
