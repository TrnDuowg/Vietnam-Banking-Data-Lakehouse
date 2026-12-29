/**
 * @spec dac-ta-ky-thuat/SPEC_18_INSTITUTIONAL_BI_KESTRO_NEO_TERMINAL_UPGRADE_SPEC.md
 * Module 3: mod-03-bento-hero (Asymmetric Bento Hero 2.8:1 with Catmull-Rom SVG Spline Area Chart)
 * Recreates Kestro Desk Value Area Chart + Right Telemetry Rail
 * - Left column (2.8fr): Bank Sector Market Cap, Breadth Indicator, Catmull-Rom Bézier spline
 * - Right column (1fr): SBV Macro Pulse, EOD SLA Health & Turnover Share
 */
import React, { useMemo, useState } from 'react'
import { TrendingUp, TrendingDown, Activity, ShieldCheck, Database, Calendar } from 'lucide-react'
import type { MacroDailyRecord, SectorCapHistoryPoint, SectorCapHistoryResponse, SectorPulseResponse } from '../api'

export type HeroHorizon = '1W' | '1M' | '3M' | '1Y' | 'ALL'

export interface OverviewBentoHeroProps {
  pulse?: SectorPulseResponse
  macroLatest?: MacroDailyRecord | null
  totalMarketCap?: number
  activeHorizon?: HeroHorizon
  onSelectHorizon?: (horizon: HeroHorizon) => void
  capHistory?: SectorCapHistoryPoint[]
  capHistoryMeta?: Pick<SectorCapHistoryResponse, 'change_pct' | 'advancers' | 'decliners' | 'unchanged'>
}

// Generate smooth Catmull-Rom to Cubic Bézier spline path string
function buildCatmullRomSpline(points: Array<{ x: number; y: number }>): string {
  if (points.length < 2) return ''
  let d = `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`

  for (let i = 0; i < points.length - 1; i++) {
    const p0 = i > 0 ? points[i - 1] : points[i]
    const p1 = points[i]
    const p2 = points[i + 1]
    const p3 = i < points.length - 2 ? points[i + 2] : p2

    const cp1x = p1.x + (p2.x - p0.x) / 6
    const cp1y = p1.y + (p2.y - p0.y) / 6
    const cp2x = p2.x - (p3.x - p1.x) / 6
    const cp2y = p2.y - (p3.y - p1.y) / 6

    d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`
  }
  return d
}

export const OverviewBentoHero: React.FC<OverviewBentoHeroProps> = ({
  pulse,
  macroLatest,
  totalMarketCap,
  activeHorizon = '1M',
  onSelectHorizon,
  capHistory,
  capHistoryMeta,
}) => {
  const horizons: HeroHorizon[] = ['1W', '1M', '3M', '1Y', 'ALL']
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)

  // Plot strictly real historical sector market-cap points from DuckDB (Zero synthetic waves)
  const splineData = useMemo(() => {
    const w = 700
    const h = 140
    const padY = 16
    const realPts = capHistory && capHistory.length >= 2 ? capHistory : []

    if (realPts.length < 2) {
      return {
        pts: [] as Array<{ x: number; y: number; val: number; date: string }>,
        linePath: '',
        areaPath: '',
        lastPt: null as { x: number; y: number; val: number; date: string } | null,
        w,
        h,
      }
    }

    const vals = realPts.map((p) => p.market_cap_ty)
    const minVal = Math.min(...vals)
    const maxVal = Math.max(...vals)
    const span = maxVal - minVal || 1

    const pts = realPts.map((p, i) => ({
      x: (i / (realPts.length - 1)) * w,
      y: padY + (1 - (p.market_cap_ty - minVal) / span) * (h - padY * 2),
      val: p.market_cap_ty,
      date: p.date,
    }))

    const linePath = buildCatmullRomSpline(pts)
    const lastPt = pts[pts.length - 1]
    const firstPt = pts[0]
    const areaPath = `${linePath} L ${lastPt.x.toFixed(1)} ${h} L ${firstPt.x.toFixed(1)} ${h} Z`

    return { pts, linePath, areaPath, lastPt, w, h }
  }, [capHistory])

  const totalMarketCapFormatted = useMemo(() => {
    const latestFromHistory =
      capHistory && capHistory.length > 0
        ? capHistory[capHistory.length - 1].market_cap_ty
        : undefined
    const val =
      totalMarketCap && totalMarketCap > 0
        ? totalMarketCap
        : latestFromHistory && latestFromHistory > 0
        ? latestFromHistory
        : null
    return val !== null ? Math.round(val).toLocaleString('vi-VN') : '—'
  }, [totalMarketCap, capHistory])

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[2.8fr_1fr] gap-3.5 mb-2">
      {/* LEFT COLUMN: HERO AREA CHART (2.8fr) */}
      <section
        role="region"
        aria-label="Tổng quan vốn hóa & thanh khoản ngành"
        className="kestro-card relative overflow-hidden p-5 flex flex-col justify-between min-h-[260px] select-none"
      >
        {/* Top Header: Title + Time Horizon Slicers */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--kestro-line)] pb-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-[var(--accent-tangerine)] animate-pulse" />
              <h2 className="text-xs font-mono uppercase tracking-widest text-[var(--kestro-ink-secondary)]">
                THỊ TRƯỜNG NGÂN HÀNG VIỆT NAM • TOÀN HỆ THỐNG
              </h2>
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="text-3xl font-extrabold font-mono tracking-tight text-[var(--kestro-ink-primary)] tabular-nums">
                {totalMarketCapFormatted}
              </span>
              <span className="text-sm font-semibold font-mono text-[var(--kestro-ink-muted)]">
                TỶ VNĐ
              </span>
              {(() => {
                const hasMeta = typeof capHistoryMeta?.advancers === 'number'
                const adv = hasMeta ? capHistoryMeta!.advancers! : pulse?.advancers
                const dec = hasMeta ? capHistoryMeta!.decliners! : pulse?.decliners
                const unc = hasMeta ? capHistoryMeta!.unchanged! : pulse?.unchanged
                const chg = capHistoryMeta?.change_pct
                if (typeof adv !== 'number') return null
                const isNeg = typeof chg === 'number' && chg < 0
                return (
                  <span
                    className="ml-2 inline-flex items-center gap-1.5 text-xs font-mono font-bold px-2 py-0.5 rounded-[7px] border border-[var(--kestro-line)] bg-[var(--kestro-card-elevated)]"
                    title={`Biến động toàn ngành theo khung ${activeHorizon}`}
                  >
                    {typeof chg === 'number' && (
                      <span
                        className={`inline-flex items-center gap-1 ${
                          isNeg
                            ? 'text-rose-600 dark:text-[var(--bear-coral)]'
                            : 'text-emerald-600 dark:text-[var(--bull-mint)]'
                        }`}
                      >
                        {isNeg ? (
                          <TrendingDown className="w-3.5 h-3.5" />
                        ) : (
                          <TrendingUp className="w-3.5 h-3.5" />
                        )}
                        {activeHorizon} {chg >= 0 ? '+' : ''}
                        {chg.toFixed(2)}%
                        <span className="text-[var(--kestro-ink-muted)]">•</span>
                      </span>
                    )}
                    <span className="text-emerald-600 dark:text-[var(--bull-mint)]">{adv} TĂNG</span>
                    <span className="text-[var(--kestro-ink-muted)]">•</span>
                    <span className="text-rose-600 dark:text-[var(--bear-coral)]">{dec} GIẢM</span>
                    <span className="text-[var(--kestro-ink-muted)]">•</span>
                    <span className="text-[var(--kestro-ink-secondary)]">{unc} TC</span>
                  </span>
                )
              })()}
            </div>
          </div>

          {/* 7px Pill Slicers */}
          <div className="flex items-center gap-1 bg-[var(--kestro-card-elevated)] p-1 rounded-[9px] shadow-[inset_0_0_0_1px_var(--kestro-line)]">
            {horizons.map((h) => {
              const isActive = activeHorizon === h
              return (
                <button
                  key={h}
                  type="button"
                  aria-pressed={isActive}
                  onClick={() => onSelectHorizon?.(h)}
                  className={`px-2.5 py-1 text-xs font-mono font-semibold rounded-[7px] transition-all duration-140 cursor-pointer ${
                    isActive
                      ? 'bg-[var(--accent-tangerine)] text-slate-950 font-bold shadow-[0_4px_12px_-4px_var(--accent-tangerine)]'
                      : 'text-[var(--kestro-ink-secondary)] hover:text-[var(--kestro-ink-primary)] hover:bg-[var(--kestro-card-hover)]'
                  }`}
                >
                  {h}
                </button>
              )
            })}
          </div>
        </div>

        {/* Middle: Catmull-Rom SVG Area Spline (Real DuckDB Sector Market Cap Series) */}
        <div
          className="relative w-full h-[140px] my-2"
          onMouseLeave={() => setHoverIdx(null)}
          onMouseMove={(e) => {
            if (splineData.pts.length < 2) return
            const rect = e.currentTarget.getBoundingClientRect()
            const relX = Math.max(0, Math.min(1, (e.clientX - rect.left) / (rect.width || 1)))
            const idx = Math.round(relX * (splineData.pts.length - 1))
            setHoverIdx(idx)
          }}
        >
          {splineData.pts.length >= 2 && splineData.lastPt ? (
            <>
              <svg
                className="kestro-hero-spline w-full h-full overflow-visible"
                viewBox={`0 0 ${splineData.w} ${splineData.h}`}
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                <defs>
                  <linearGradient id="kestro-hero-gradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--accent-tangerine)" stopOpacity="0.26" />
                    <stop offset="100%" stopColor="var(--accent-tangerine)" stopOpacity="0.0" />
                  </linearGradient>
                </defs>

                <path d={splineData.areaPath} fill="url(#kestro-hero-gradient)" />
                <path
                  d={splineData.linePath}
                  fill="none"
                  stroke="var(--accent-tangerine)"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                {hoverIdx !== null && splineData.pts[hoverIdx] ? (
                  <>
                    <line
                      x1={splineData.pts[hoverIdx].x}
                      y1={0}
                      x2={splineData.pts[hoverIdx].x}
                      y2={splineData.h}
                      stroke="var(--kestro-line-strong)"
                      strokeDasharray="3 3"
                    />
                    <circle
                      cx={splineData.pts[hoverIdx].x}
                      cy={splineData.pts[hoverIdx].y}
                      r="4.5"
                      fill="var(--accent-tangerine)"
                      stroke="var(--kestro-card)"
                      strokeWidth="2"
                    />
                  </>
                ) : (
                  <circle
                    cx={splineData.lastPt.x}
                    cy={splineData.lastPt.y}
                    r="4.5"
                    fill="var(--accent-tangerine)"
                    stroke="var(--kestro-card)"
                    strokeWidth="2"
                  />
                )}
              </svg>
              {hoverIdx !== null && splineData.pts[hoverIdx] && (
                <div className="pointer-events-none absolute top-1 right-2 px-2 py-1 rounded-[4px] bg-[var(--bg-surface)]/95 border border-[var(--border-hairline)] text-[11px] font-mono shadow-sm">
                  <span className="text-[var(--text-muted)] mr-1.5">{splineData.pts[hoverIdx].date}</span>
                  <strong className="text-[var(--accent-tangerine)]">
                    {Math.round(splineData.pts[hoverIdx].val).toLocaleString('vi-VN')} tỷ
                  </strong>
                </div>
              )}
            </>
          ) : (
            <div className="w-full h-full flex items-center justify-center text-xs font-mono text-[var(--text-muted)] border border-dashed border-[var(--kestro-line)] rounded-[4px]">
              Đang tải chuỗi vốn hóa thực tế từ Lakehouse...
            </div>
          )}
        </div>

        {/* Bottom Metadata Footer */}
        <div className="flex items-center justify-between pt-2 border-t border-[var(--kestro-line)] text-xs font-mono text-[var(--kestro-ink-muted)]">
          <span className="flex items-center gap-1.5">
            <Calendar className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
            Phiên giao dịch: <strong className="text-[var(--kestro-ink-primary)]">{pulse?.market_period || 'EOD —'}</strong>
          </span>
          <span>
            Khối lượng: <strong className="text-[var(--kestro-ink-primary)] font-mono-tabular">{pulse?.total_volume_m ? `${pulse.total_volume_m.toFixed(1)}M` : '—'}</strong> CP
          </span>
        </div>
      </section>

      {/* RIGHT COLUMN: SNAPSHOT HIGHLIGHTS & LAKEHOUSE SLA (deduplicated from Right Macro Rail) */}
      <section
        role="region"
        aria-label="Nhịp đập vĩ mô & SLA Lakehouse"
        className="kestro-card relative overflow-hidden p-5 flex flex-col justify-between min-h-[260px] select-none"
      >
        <div>
          <div className="flex items-center justify-between border-b border-[var(--kestro-line)] pb-3">
            <div className="flex items-center gap-1.5">
              <Activity className="w-4 h-4 text-[var(--accent-tangerine)]" aria-hidden="true" />
              <h3 className="text-xs font-bold uppercase tracking-wider text-[var(--kestro-ink-primary)]">
                Tóm tắt phiên ngành
              </h3>
            </div>
            <span className="px-2 py-0.5 rounded-[6px] text-xs font-bold bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)]">
              27 ngân hàng
            </span>
          </div>

          <div className="divide-y divide-[var(--kestro-line)] mt-2">
            <div className="flex items-center justify-between py-2.5 text-xs">
              <span className="text-[var(--kestro-ink-secondary)]">P/B trung vị ngành</span>
              <span className="font-bold text-[var(--kestro-ink-primary)] font-mono-tabular">
                {typeof pulse?.median_pb === 'number' ? `${pulse.median_pb.toFixed(2)}x` : '—'}
              </span>
            </div>
            <div className="flex items-center justify-between py-2.5 text-xs">
              <span className="text-[var(--kestro-ink-secondary)]">P/E trung vị ngành</span>
              <span className="font-bold text-[var(--kestro-ink-primary)] font-mono-tabular">
                {typeof pulse?.median_pe === 'number' ? `${pulse.median_pe.toFixed(1)}x` : '—'}
              </span>
            </div>
            <div className="flex items-center justify-between py-2.5 text-xs">
              <span className="text-[var(--kestro-ink-secondary)]">ROE dẫn đầu</span>
              <span className="font-bold text-[var(--bull-mint)] font-mono-tabular">
                {pulse?.top_roe_bank && typeof pulse?.top_roe_val === 'number'
                  ? `${pulse.top_roe_bank} · ${pulse.top_roe_val.toFixed(1)}%`
                  : '—'}
              </span>
            </div>
            <div className="flex items-center justify-between py-2.5 text-xs">
              <span className="text-[var(--kestro-ink-secondary)]">NIM dẫn đầu</span>
              <span className="font-bold text-[var(--accent-tangerine)] font-mono-tabular">
                {pulse?.top_nim_bank && typeof pulse?.top_nim_val === 'number'
                  ? `${pulse.top_nim_bank} · ${pulse.top_nim_val.toFixed(2)}%`
                  : '—'}
              </span>
            </div>
            {typeof macroLatest?.refinancing_rate === 'number' && (
              <div className="flex items-center justify-between py-2.5 text-xs">
                <span className="text-[var(--kestro-ink-secondary)]">Tái cấp vốn NHNN</span>
                <span className="font-bold text-[var(--kestro-ink-primary)] font-mono-tabular">
                  {macroLatest.refinancing_rate.toFixed(2)}%
                </span>
              </div>
            )}
          </div>
        </div>

        {/* Lakehouse Health Seal */}
        <div className="mt-3 pt-3 border-t border-[var(--kestro-line)] flex items-center justify-between text-xs font-mono text-[var(--kestro-ink-secondary)]">
          <span className="flex items-center gap-1.5">
            <Database className="w-3.5 h-3.5 text-[var(--bull-mint)]" aria-hidden="true" />
            <strong className="text-[var(--kestro-ink-primary)]">{pulse?.market_period || 'EOD —'}</strong>
          </span>
          <span className="flex items-center gap-1 text-[var(--bull-mint)] font-semibold">
            <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
            {pulse?.bctc_period ? `BCTC ${pulse.bctc_period}` : 'DuckDB Read-Only'}
          </span>
        </div>
      </section>
    </div>
  )
}
