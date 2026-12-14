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
      {/* 1. Anti-Snooping Consensus Banner + 4 KPI Cards (Cockpit Density 8-10) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        <div className={`lg:col-span-6 workstation-pane rounded-[2px] p-3 border ${bannerAccent} flex flex-col justify-between`}>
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
            <div className="text-right font-mono-tabular shrink-0" title="Verified Score: điểm đồng thuận đã lọc nhiễu">
              <div className="text-[10px] uppercase text-[var(--text-muted)]">Điểm Tin Cậy</div>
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
              Tín hiệu thô: <strong className="text-emerald-700 dark:text-[var(--bull-mint)]">{consensus.bullish_count} Mua</strong> /{' '}
              <strong className="text-rose-700 dark:text-[var(--bear-coral)]">{consensus.bearish_count} Bán</strong> /{' '}
              <span className="text-[var(--text-muted)]">{consensus.neutral_count} Trung lập</span>
            </span>
            <span title="Tín hiệu từ các mô hình đạt cả 3 kiểm định: Hansen SPA, MCS 90% và Storey FDR">
              Đủ độ tin cậy:{' '}
              <strong className="text-[var(--text-primary)]">
                {consensus.verified_bullish_count} Mua / {consensus.verified_bearish_count} Bán
              </strong>
            </span>
          </div>
        </div>

        {/* 4-Tier Numeric KPI Cards (Right-aligned/Tabular, 1-4-5 Palette Law) */}
        <div className="lg:col-span-6 grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between">
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Tổng Chiến Lược</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)] my-1">
              {data.total_rows}
            </div>
            <div className="text-[10px] font-mono text-[var(--text-muted)]">10 nhóm phương pháp</div>
          </div>

          <div
            className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between"
            title="Mô hình vượt qua cả 3 ngưỡng: Hansen SPA < 0.1, FDR q < 0.1 và CSCV PBO < 0.5"
          >
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Đáng Tin Cậy</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)] my-1">
              {data.verified_survivors}
            </div>
            <span className="inline-flex w-fit px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] bg-emerald-500/12 text-emerald-700 dark:text-[var(--bull-mint)]">
              Đạt kiểm định
            </span>
          </div>

          <div className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between">
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Hiệu Quả Thấp</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)] my-1">
              {data.marginal_edges}
            </div>
            <span className="inline-flex w-fit px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] bg-amber-500/12 text-amber-800 dark:text-[var(--warn-amber)]">
              Cần theo dõi thêm
            </span>
          </div>

          <div className="workstation-pane rounded-[2px] p-3 flex flex-col justify-between">
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">Không Đạt / Ít Lệnh</div>
            <div className="text-2xl font-bold font-mono-tabular text-[var(--text-primary)] my-1">
              {data.snooping_noise + data.insufficient_data}
            </div>
            <span className="inline-flex w-fit px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] bg-rose-500/10 text-rose-700 dark:text-[var(--bear-coral)]">
              {data.snooping_noise} nhiễu • {data.insufficient_data} ít lệnh
            </span>
          </div>
        </div>
      </div>

      {/* 2. 10-School Breakdown & Top Verified Drivers (2:1 Balanced Cockpit Row) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        {/* 10 Schools Strip */}
        <div className="lg:col-span-7 workstation-pane rounded-[2px] p-3">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--text-primary)]">
              <Layers className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
              Tín Hiệu Theo 10 Trường Phái
            </div>
            <span className="text-[10px] font-mono text-[var(--text-muted)]">
              Mua / Đứng ngoài / Bán
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
            {consensus.school_breakdown.map((s) => (
              <div
                key={s.school_id}
                className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)]/90 hover:bg-[var(--bg-hover)] transition-colors flex flex-col justify-between"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[10px] font-mono font-bold text-[var(--accent-tangerine)]">
                    {s.school_code}
                  </span>
                  {s.verified_survivors > 0 && (
                    <span className="px-1 text-[9px] font-mono font-bold rounded-[2px] bg-emerald-500/15 text-emerald-700 dark:text-[var(--bull-mint)]">
                      {s.verified_survivors}✓
                    </span>
                  )}
                </div>
                <div className="text-[10px] text-[var(--text-secondary)] truncate mt-0.5" title={s.school_name_vi}>
                  {s.school_name_vi}
                </div>
                <div className="mt-1.5 font-mono-tabular text-[10px] flex items-center justify-between">
                  <span className="text-emerald-700 dark:text-[var(--bull-mint)]">+{s.bullish}</span>
                  <span className="text-[var(--text-muted)]">{s.neutral}</span>
                  <span className="text-rose-700 dark:text-[var(--bear-coral)]">-{s.bearish}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Top Verified/Marginal Bullish & Bearish Drivers */}
        <div className="lg:col-span-5 workstation-pane rounded-[2px] p-3 flex flex-col justify-between">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 h-full">
            <div>
              <div className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-emerald-700 dark:text-[var(--bull-mint)] mb-1.5">
                <TrendingUp className="w-3.5 h-3.5" />
                Tín Hiệu Mua Nổi Bật
              </div>
              {consensus.top_bullish_drivers.length === 0 ? (
                <div className="text-[11px] text-[var(--text-muted)] py-2">
                  Chưa có chiến lược Mua nào đủ tin cậy ở phiên hiện tại.
                </div>
              ) : (
                <ul className="space-y-1">
                  {consensus.top_bullish_drivers.slice(0, 3).map((d) => (
                    <li
                      key={d.model_id}
                      className="flex items-center justify-between gap-2 text-[11px] p-1.5 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]"
                    >
                      <span className="truncate font-medium text-[var(--text-primary)]" title={d.name_vi}>
                        {d.name_vi}
                      </span>
                      <span className="font-mono-tabular text-[10px] text-emerald-700 dark:text-[var(--bull-mint)] shrink-0">
                        {formatSignedBps(d.expectancy_bps)} bps • q={formatPValue(d.fdr_q_value)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div>
              <div className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-rose-700 dark:text-[var(--bear-coral)] mb-1.5">
                <TrendingDown className="w-3.5 h-3.5" />
                Cảnh Báo Giảm Nổi Bật
              </div>
              {consensus.top_bearish_drivers.length === 0 ? (
                <div className="text-[11px] text-[var(--text-muted)] py-2">
                  Chưa ghi nhận cảnh báo giảm nào đủ độ tin cậy.
                </div>
              ) : (
                <ul className="space-y-1">
                  {consensus.top_bearish_drivers.slice(0, 3).map((d) => (
                    <li
                      key={d.model_id}
                      className="flex items-center justify-between gap-2 text-[11px] p-1.5 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]"
                    >
                      <span className="truncate font-medium text-[var(--text-primary)]" title={d.name_vi}>
                        {d.name_vi}
                      </span>
                      <span className="font-mono-tabular text-[10px] text-rose-700 dark:text-[var(--bear-coral)] shrink-0">
                        {formatSignedBps(d.expectancy_bps)} bps • q={formatPValue(d.fdr_q_value)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
