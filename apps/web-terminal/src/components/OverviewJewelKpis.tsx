/**
 * @spec dac-ta-ky-thuat/SPEC_18_INSTITUTIONAL_BI_KESTRO_NEO_TERMINAL_UPGRADE_SPEC.md
 * Module 2: mod-02-jewel-kpi (4 Jewel-Tone Bento KPI Rail)
 * Implements Kestro Neo-Terminal 4-Jewel Tone architecture:
 * - Tile 1 (Warm Amber): Vốn hóa ngành & Định giá P/B (P25-P75 spread, P/E)
 * - Tile 2 (Deep Pine): Thanh khoản phiên & GTGD (Tỷ trọng ngành, Volume M)
 * - Tile 3 (Antique Ochre): Hiệu quả sinh lời ROE & NIM (TTM, tỷ lệ CSH)
 * - Tile 4 (Midnight Sapphire): Chất lượng tài sản NPL & LLR (Tỷ lệ nợ xấu, LDR)
 */
import React from 'react'
import { KpiMiniSparkline, type SparklinePoint, type SparklineBar } from './KpiMiniSparkline'

export interface OverviewJewelKpisProps {
  metrics: {
    medianPb: number | null
    medianPe: number | null
    pbDelta: number | null
    estTurnoverTy: number
    turnoverSharePct: number
    totalVolumeM: number
    medianRoe: number | null
    roeDelta: number | null
    highRoeCount: number
    count: number
    avgEquityRatio: number | null
    medianNpl?: number | null
    medianLlr?: number | null
    medianLdr?: number | null
    bctcPeriod?: string | null
    isFiltered?: boolean
    p25Pb?: number | null
    p75Pb?: number | null
    topRoeStr?: string
  }
  pbSparklineData?: {
    pathD: string
    areaD: string
    points?: SparklinePoint[]
    medianY?: number
    tooltip?: string
  } | null
  volumeSparklineData?: {
    bars: SparklineBar[]
    tooltip?: string
  } | null
}

export const OverviewJewelKpis: React.FC<OverviewJewelKpisProps> = ({
  metrics,
  pbSparklineData,
  volumeSparklineData,
}) => {
  const {
    medianPb,
    medianPe,
    pbDelta,
    estTurnoverTy,
    turnoverSharePct,
    totalVolumeM,
    medianRoe,
    roeDelta,
    highRoeCount,
    count,
    avgEquityRatio,
    medianNpl = null,
    medianLlr = null,
    medianLdr = null,
    bctcPeriod = null,
    isFiltered = false,
    p25Pb = null,
    p75Pb = null,
    topRoeStr = 'Chưa có dữ liệu',
  } = metrics

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 2xl:grid-cols-4 gap-3.5 my-3.5">
      {/* TILE 1: WARM AMBER (Định giá P/B & Vốn hóa) */}
      <section
        role="region"
        aria-label="Định giá P/B ngành ngân hàng"
        className="tile-amber relative overflow-hidden p-3.5 flex flex-col justify-between min-h-[126px] kestro-interactive select-none cursor-default"
      >
        <div className="pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-white/5 blur-xl" />

        <div className="flex items-center justify-between text-[11px] font-mono font-semibold tracking-wider opacity-90">
          <span className="uppercase tracking-wider">
            {isFiltered ? `ĐỊNH GIÁ P/B (${count} MÃ)` : 'ĐỊNH GIÁ P/B NGÀNH'}
          </span>
          <span className="rounded-[7px] bg-black/20 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono backdrop-blur-sm">
            {medianPe !== null ? `P/E ${medianPe.toFixed(1)}x` : 'P/E —'}
          </span>
        </div>

        <div className="my-1.5 flex items-baseline justify-between gap-2">
          <div className="text-2xl font-bold font-mono tracking-tight tabular-nums">
            {medianPb !== null ? `${medianPb.toFixed(2)}x` : '—'}
          </div>
          {isFiltered && pbDelta !== null ? (
            <span
              className={`rounded-[7px] px-2 py-0.5 text-[10.5px] font-bold font-mono ${
                pbDelta < 0
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'bg-amber-500/20 text-amber-200'
              }`}
            >
              {pbDelta > 0 ? `+${pbDelta.toFixed(2)}x` : `${pbDelta.toFixed(2)}x`}
            </span>
          ) : (
            <span className="rounded-[7px] bg-black/15 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono">
              Trung vị {count} mã
            </span>
          )}
        </div>

        <div className="pt-2 border-t border-black/10 dark:border-white/10 flex items-center justify-between text-[11px] font-mono opacity-90">
          <span>
            {p25Pb !== null && p75Pb !== null
              ? `P25 ${p25Pb.toFixed(2)}x • P75 ${p75Pb.toFixed(2)}x`
              : 'P25 — • P75 —'}
          </span>
          {pbSparklineData ? (
            <div className="h-5 w-20 shrink-0">
              <KpiMiniSparkline
                type="LINE"
                pathD={pbSparklineData.pathD}
                areaD={pbSparklineData.areaD}
                points={pbSparklineData.points}
                medianY={pbSparklineData.medianY}
                tooltip={pbSparklineData.tooltip}
                className="text-amber-300"
              />
            </div>
          ) : (
            <span>—</span>
          )}
        </div>
      </section>

      {/* TILE 2: DEEP PINE (Thanh khoản phiên & GTGD) */}
      <section
        role="region"
        aria-label="Thanh khoản phiên & Giá trị giao dịch"
        className="tile-pine relative overflow-hidden p-3.5 flex flex-col justify-between min-h-[126px] kestro-interactive select-none cursor-default"
      >
        <div className="pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-white/5 blur-xl" />

        <div className="flex items-center justify-between text-[11px] font-mono font-semibold tracking-wider opacity-90">
          <span className="uppercase tracking-wider">
            {isFiltered ? 'GTGD TẬP CHỌN' : 'THANH KHOẢN PHIÊN'}
          </span>
          <span className="rounded-[7px] bg-black/20 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono backdrop-blur-sm">
            {turnoverSharePct > 0 ? `${turnoverSharePct.toFixed(1)}% ngành` : 'Toàn ngành'}
          </span>
        </div>

        <div className="my-1.5 flex items-baseline justify-between gap-2">
          <div className="text-2xl font-bold font-mono tracking-tight tabular-nums">
            {estTurnoverTy > 0 ? Math.round(estTurnoverTy).toLocaleString('vi-VN') : '—'}{' '}
            <span className="text-xs font-semibold opacity-75">TỶ</span>
          </div>
          <span className="rounded-[7px] bg-black/15 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono">
            {totalVolumeM > 0 ? `${totalVolumeM.toFixed(1)}M CP` : '—'}
          </span>
        </div>

        <div className="pt-2 border-t border-black/10 dark:border-white/10 flex items-center justify-between text-[11px] font-mono opacity-90">
          <span>
            KL:{' '}
            <strong className="font-mono tabular-nums">
              {totalVolumeM > 0 ? `${totalVolumeM.toFixed(1)}M` : '—'}
            </strong>
          </span>
          {volumeSparklineData ? (
            <div className="h-5 w-20 shrink-0">
              <KpiMiniSparkline
                type="BAR"
                bars={volumeSparklineData.bars}
                tooltip={volumeSparklineData.tooltip}
                className="text-emerald-300"
              />
            </div>
          ) : (
            <span className="text-[10px]">3 Sàn</span>
          )}
        </div>
      </section>

      {/* TILE 3: ANTIQUE OCHRE (Hiệu quả sinh lời ROE & NIM) */}
      <section
        role="region"
        aria-label="Sinh lời ROE & Hiệu quả vốn"
        className="tile-ochre relative overflow-hidden p-3.5 flex flex-col justify-between min-h-[126px] kestro-interactive select-none cursor-default"
      >
        <div className="pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-white/5 blur-xl" />

        <div className="flex items-center justify-between text-[11px] font-mono font-semibold tracking-wider opacity-90">
          <span className="uppercase tracking-wider">
            {isFiltered ? `ROE (${count} MÃ)` : 'SINH LỜI ROE'}
          </span>
          <span className="rounded-[7px] bg-black/20 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono backdrop-blur-sm">
            {bctcPeriod || 'TTM'}
          </span>
        </div>

        <div className="my-1.5 flex items-baseline justify-between gap-2">
          <div className="text-2xl font-bold font-mono tracking-tight tabular-nums">
            {medianRoe !== null ? `${medianRoe.toFixed(1)}%` : '—'}
          </div>
          {isFiltered && roeDelta !== null ? (
            <span
              className={`rounded-[7px] px-2 py-0.5 text-[10.5px] font-bold font-mono ${
                roeDelta >= 0
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'bg-rose-500/20 text-rose-300'
              }`}
            >
              {roeDelta >= 0 ? `+${roeDelta.toFixed(1)}%` : `${roeDelta.toFixed(1)}%`}
            </span>
          ) : (
            <span className="rounded-[7px] bg-black/15 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono">
              {highRoeCount}/{count} ROE ≥ 18%
            </span>
          )}
        </div>

        <div className="pt-2 border-t border-black/10 dark:border-white/10 flex flex-col gap-1 text-[10.5px] font-mono opacity-90">
          <div className="flex justify-between items-center gap-1">
            <span className="truncate min-w-0 flex-1" title={topRoeStr}>
              Top: <strong className="font-mono">{topRoeStr}</strong>
            </span>
            <span className="shrink-0 font-semibold">
              CSH {avgEquityRatio !== null ? `${avgEquityRatio.toFixed(1)}%` : '—'}
            </span>
          </div>
          <div className="w-full h-1 bg-black/20 dark:bg-white/10 rounded-full overflow-hidden">
            <div
              className="h-full bg-amber-400 dark:bg-amber-300 transition-all duration-300"
              style={{
                width: `${Math.min(100, (highRoeCount / Math.max(1, count)) * 100)}%`,
              }}
            />
          </div>
        </div>
      </section>

      {/* TILE 4: MIDNIGHT SAPPHIRE (Chất lượng tài sản & Nợ xấu NPL) */}
      <section
        role="region"
        aria-label="Chất lượng tài sản & Nợ xấu NPL"
        className="tile-sapphire relative overflow-hidden p-3.5 flex flex-col justify-between min-h-[126px] kestro-interactive select-none cursor-default"
      >
        <div className="pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-white/5 blur-xl" />

        <div className="flex items-center justify-between text-[11px] font-mono font-semibold tracking-wider opacity-90">
          <span className="uppercase tracking-wider">CHẤT LƯỢNG TÀI SẢN</span>
          <span className="rounded-[7px] bg-black/20 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono backdrop-blur-sm">
            LLR {typeof medianLlr === 'number' ? `${medianLlr.toFixed(1)}%` : '—'}
          </span>
        </div>

        <div className="my-1.5 flex items-baseline justify-between gap-2">
          <div className="text-2xl font-bold font-mono tracking-tight tabular-nums">
            {typeof medianNpl === 'number' ? `${medianNpl.toFixed(2)}%` : '—'}
          </div>
          <span className="rounded-[7px] bg-black/15 dark:bg-white/10 px-2 py-0.5 text-[10px] font-mono">
            LDR {typeof medianLdr === 'number' ? `${medianLdr.toFixed(1)}%` : '—'}
          </span>
        </div>

        <div className="pt-2 border-t border-black/10 dark:border-white/10 flex items-center justify-between text-[11px] font-mono opacity-90">
          <span>Tỷ lệ Vốn CSH / Tổng TS</span>
          <span className="rounded-[7px] bg-emerald-500/20 text-emerald-300 px-2 py-0.5 text-[10px] font-bold font-mono tabular-nums">
            {avgEquityRatio !== null ? `${avgEquityRatio.toFixed(1)}%` : '—'}
          </span>
        </div>
      </section>
    </div>
  )
}
