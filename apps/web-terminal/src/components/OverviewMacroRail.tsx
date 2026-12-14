/**
 * @spec dac-ta-ky-thuat/SPEC_16_INSTITUTIONAL_BI_TERMINAL_REDESIGN_SPEC.md
 */
import React, { useMemo } from 'react'
import { Landmark, Activity, ArrowLeftRight } from 'lucide-react'
import { useMacroIndicators, useMacroKpis } from '../queries/useMarketData'
import type { SectorPulseResponse } from '../api'

interface OverviewMacroRailProps {
  pulse?: SectorPulseResponse
  bankCount?: number
  tiled?: boolean
}

function formatRate(value: number | null | undefined, suffix = '%'): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'Chưa công bố'
  return `${value.toFixed(2)}${suffix}`
}

function formatVnd(value: number | null | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'Chưa công bố'
  return Math.round(value).toLocaleString('vi-VN')
}

export const OverviewMacroRail: React.FC<OverviewMacroRailProps> = ({ tiled = false }) => {
  const { data: indicatorsData, isLoading: indicatorsLoading } = useMacroIndicators(30)

  const latest = useMemo(() => {
    const records = indicatorsData?.records ?? []
    let newest = indicatorsData?.latest ?? null
    for (const r of records) {
      if (!newest || (r.date && r.date.localeCompare(newest.date ?? '') > 0)) {
        newest = r
      }
    }
    return newest
  }, [indicatorsData])

  const needsKpiFallback = !indicatorsLoading && (!latest || latest.vn10y == null)
  const { data: kpisData, isLoading: kpisLoading } = useMacroKpis({ enabled: needsKpiFallback })

  const interbankSeries = useMemo(() => {
    const records = indicatorsData?.records ?? []
    const valid = records
      .filter((r) => typeof r.interbank_on === 'number' && Number.isFinite(r.interbank_on))
      .sort((a, b) => a.date.localeCompare(b.date))

    if (valid.length < 2) return null

    const values = valid.map((r) => r.interbank_on as number)
    const min = Math.min(...values)
    const max = Math.max(...values)
    const span = max - min || 0.1
    const width = 220
    const height = 42
    const padY = 4

    const isFlatSeries = max === min
    const pts = values.map((v, i) => {
      const x = (i / (values.length - 1)) * width
      const y = isFlatSeries ? height / 2 : padY + (1 - (v - min) / span) * (height - padY * 2)
      return { x, y, val: v, date: valid[i].date }
    })

    const lineD = pts
      .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
      .join(' ')
    const areaD = `${lineD} L ${width} ${height} L 0 ${height} Z`
    const lastPt = pts[pts.length - 1]

    return {
      lineD,
      areaD,
      lastPt,
      min,
      max,
      firstDate: valid[0].date,
      lastDate: valid[valid.length - 1].date,
      count: valid.length,
    }
  }, [indicatorsData?.records])

  const refinancingVal =
    latest?.refinancing_rate ??
    kpisData?.kpis?.find((k) => k.indicator_code === 'SBV_REFINANCING')?.current_value ??
    null
  const discountVal = latest?.discount_rate ?? null
  const omoVal = latest?.omo_rate ?? null
  const interbankOnVal =
    latest?.interbank_on ??
    kpisData?.kpis?.find((k) => k.indicator_code === 'VNIBOR_ON')?.current_value ??
    null
  const usdCentralVal =
    latest?.usd_vnd_central ??
    kpisData?.kpis?.find((k) => k.indicator_code === 'USD_VND_CENTRAL')?.current_value ??
    null
  const usdVcbSellVal = latest?.usd_vnd_vcb_sell ?? null
  const usdSpreadVal = latest?.usd_vnd_spread ?? null
  const vn10yVal =
    latest?.vn10y ??
    kpisData?.kpis?.find((k) => k.indicator_code === 'VN10Y')?.current_value ??
    null
  const creditGrowthVal = latest?.credit_growth_ytd ?? null
  const m2GrowthVal = latest?.m2_growth_yoy ?? null
  const cpiYoyVal = latest?.cpi_yoy ?? null

  const macroAsOfDate = latest?.date ?? kpisData?.as_of_date ?? null

  const railClass = tiled
    ? 'bg-[var(--bg-surface)] flex flex-col divide-y divide-slate-200 dark:divide-[var(--border-hairline)] font-mono'
    : 'space-y-3 font-mono'
  const sectionClass = tiled ? 'p-3' : 'workstation-pane rounded-[2px] p-3'

  if ((kpisLoading || indicatorsLoading) && !latest && !kpisData) {
    return (
      <div className={`${tiled ? 'bg-[var(--bg-surface)] divide-y divide-slate-200 dark:divide-[var(--border-hairline)]' : 'space-y-3'} animate-pulse`}>
        <div className={`${sectionClass} h-[150px] bg-slate-100 dark:bg-[var(--bg-surface)]`} />
        <div className={`${sectionClass} h-[195px] bg-slate-100 dark:bg-[var(--bg-surface)]`} />
        <div className={`${sectionClass} h-[115px] bg-slate-100 dark:bg-[var(--bg-surface)]`} />
      </div>
    )
  }

  return (
    <aside className={railClass} aria-label="Bảng theo dõi vĩ mô NHNN và Lakehouse">
      {/* 1. Lãi suất điều hành NHNN */}
      <section className={`${sectionClass} space-y-2.5`}>
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2">
          <div className="flex items-center gap-1.5">
            <Landmark className="w-3.5 h-3.5 text-[var(--accent-tangerine)] shrink-0" aria-hidden="true" />
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
              Điều hành NHNN
            </h2>
          </div>
          <span
            title="Ngày quan sát vĩ mô thực tế gần nhất (không tính ngày lịch LOCF tương lai)"
            className="text-[9.5px] px-1.5 py-0.5 rounded-[2px] bg-slate-100 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] text-slate-600 dark:text-[var(--text-secondary)]"
          >
            {macroAsOfDate ?? 'Chưa cập nhật'}
          </span>
        </div>

        <div className="space-y-1.5 text-xs">
          <div className="flex items-center justify-between py-1 border-b border-slate-100 dark:border-[var(--border-hairline)]">
            <span className="text-[11px] text-slate-600 dark:text-[var(--text-secondary)]">Tái cấp vốn</span>
            <span
              className={`font-mono-tabular font-bold ${
                refinancingVal !== null ? 'text-[var(--bull-mint)]' : 'text-[var(--text-muted)] font-normal text-[11px]'
              }`}
            >
              {formatRate(refinancingVal)}
            </span>
          </div>
          <div className="flex items-center justify-between py-1 border-b border-slate-100 dark:border-[var(--border-hairline)]">
            <span className="text-[11px] text-slate-600 dark:text-[var(--text-secondary)]">Tái chiết khấu</span>
            <span
              className={`font-mono-tabular font-bold ${
                discountVal !== null ? 'text-slate-900 dark:text-[var(--text-primary)]' : 'text-[var(--text-muted)] font-normal text-[11px]'
              }`}
            >
              {formatRate(discountVal)}
            </span>
          </div>
          <div className="flex items-center justify-between py-1 border-b border-slate-100 dark:border-[var(--border-hairline)]">
            <span className="text-[11px] text-slate-600 dark:text-[var(--text-secondary)]">Lãi suất OMO</span>
            <span
              className={`font-mono-tabular font-bold ${
                omoVal !== null ? 'text-slate-900 dark:text-[var(--text-primary)]' : 'text-[var(--text-muted)] font-normal text-[11px]'
              }`}
            >
              {formatRate(omoVal)}
            </span>
          </div>
          <div className="flex items-center justify-between py-1">
            <span className="text-[11px] text-slate-600 dark:text-[var(--text-secondary)]">TPCP Việt Nam 10Y</span>
            <span
              className={`font-mono-tabular font-bold ${
                vn10yVal !== null ? 'text-[var(--accent-gold)]' : 'text-[var(--text-muted)] font-normal text-[11px]'
              }`}
            >
              {formatRate(vn10yVal)}
            </span>
          </div>
        </div>
      </section>

      {/* 2. Liên ngân hàng qua đêm 30 ngày & Tiền tệ */}
      <section className={`${sectionClass} space-y-2.5`}>
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2">
          <div className="flex items-center gap-1.5">
            <Activity className="w-3.5 h-3.5 text-[var(--accent-gold)] shrink-0" aria-hidden="true" />
            <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
              Liên ngân hàng ON
            </h2>
          </div>
          <span
            className={`text-sm font-bold font-mono-tabular ${
              interbankOnVal !== null ? 'text-[var(--accent-tangerine)]' : 'text-[var(--text-muted)] text-[11px]'
            }`}
          >
            {formatRate(interbankOnVal)}
          </span>
        </div>

        {interbankSeries ? (
          <div className="bg-slate-50 dark:bg-[var(--bg-surface-subtle)] border border-slate-200 dark:border-[var(--border-hairline)] rounded-[2px] p-2 space-y-1">
            <div className="flex items-center justify-between text-[9px] text-[var(--text-muted)]">
              <span>Xu hướng 30 phiên</span>
              <span
                title="Chỉ số vĩ mô toàn hệ thống NHNN — độc lập với bộ lọc ngân hàng"
                className="font-semibold uppercase tracking-tight text-[var(--accent-tangerine)]"
              >
                Toàn hệ thống
              </span>
            </div>
            <svg viewBox="0 0 220 42" className="w-full h-11 overflow-visible" aria-label="Xu hướng lãi suất qua đêm 30 ngày">
              <defs>
                <linearGradient id="interbankGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#ff8a3d" stopOpacity="0.28" />
                  <stop offset="100%" stopColor="#ff8a3d" stopOpacity="0" />
                </linearGradient>
              </defs>
              <path d={interbankSeries.areaD} fill="url(#interbankGradient)" />
              <path
                d={interbankSeries.lineD}
                fill="none"
                stroke="#ff8a3d"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              {interbankSeries.lastPt ? (
                <circle
                  cx={interbankSeries.lastPt.x.toFixed(1)}
                  cy={interbankSeries.lastPt.y.toFixed(1)}
                  r="2.4"
                  fill="#ff8a3d"
                />
              ) : null}
            </svg>
            <div className="flex items-center justify-between text-[9.5px] text-[var(--text-muted)] font-mono-tabular">
              <span>{interbankSeries.firstDate.slice(5)}</span>
              <span>
                Biên: {interbankSeries.min.toFixed(2)}% – {interbankSeries.max.toFixed(2)}%
              </span>
              <span>{interbankSeries.lastDate.slice(5)}</span>
            </div>
          </div>
        ) : (
          <div className="py-2 text-[11px] text-[var(--text-muted)] text-center bg-slate-50 dark:bg-[var(--bg-surface-subtle)] rounded-[2px] border border-slate-200 dark:border-[var(--border-hairline)]">
            Chưa đủ chuỗi 30 ngày
          </div>
        )}

        <div className="space-y-1.5 pt-1 text-[11px]">
          <div className="flex items-center justify-between">
            <span className="text-slate-600 dark:text-[var(--text-secondary)]">Tăng trưởng tín dụng YTD</span>
            <span className={creditGrowthVal !== null ? 'font-bold font-mono-tabular text-[var(--bull-mint)]' : 'text-[var(--text-muted)]'}>
              {formatRate(creditGrowthVal)}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-600 dark:text-[var(--text-secondary)]">Cung tiền M2 YoY</span>
            <span className={m2GrowthVal !== null ? 'font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)]' : 'text-[var(--text-muted)]'}>
              {formatRate(m2GrowthVal)}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-600 dark:text-[var(--text-secondary)]">Lạm phát CPI YoY</span>
            <span className={cpiYoyVal !== null ? 'font-bold font-mono-tabular text-slate-900 dark:text-[var(--text-primary)]' : 'text-[var(--text-muted)]'}>
              {formatRate(cpiYoyVal)}
            </span>
          </div>
        </div>
      </section>

      {/* 3. Tỷ giá USD/VND */}
      <section className={`${sectionClass} space-y-2`}>
        <div className="flex items-center gap-1.5 border-b border-slate-200 dark:border-[var(--border-hairline)] pb-2">
          <ArrowLeftRight className="w-3.5 h-3.5 text-[var(--bull-mint)]" aria-hidden="true" />
          <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-800 dark:text-[var(--text-primary)]">
            Tỷ giá USD / VND
          </h2>
        </div>

        <div className="space-y-1.5 text-[11px]">
          <div className="flex items-center justify-between">
            <span className="text-slate-600 dark:text-[var(--text-secondary)]">Tỷ giá trung tâm</span>
            <span className={`font-mono-tabular font-bold ${usdCentralVal !== null ? 'text-slate-900 dark:text-[var(--text-primary)]' : 'text-[var(--text-muted)] font-normal'}`}>
              {formatVnd(usdCentralVal)}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-600 dark:text-[var(--text-secondary)]">VCB bán ra</span>
            <span className={`font-mono-tabular font-bold ${usdVcbSellVal !== null ? 'text-[var(--accent-tangerine)]' : 'text-[var(--text-muted)] font-normal'}`}>
              {formatVnd(usdVcbSellVal)}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-600 dark:text-[var(--text-secondary)]">Chênh lệch tỷ giá</span>
            <span className={`font-mono-tabular ${usdSpreadVal !== null ? 'text-slate-700 dark:text-[var(--text-secondary)]' : 'text-[var(--text-muted)]'}`}>
              {usdSpreadVal !== null ? `+${Math.round(usdSpreadVal).toLocaleString('vi-VN')} đ` : 'Chưa công bố'}
            </span>
          </div>
        </div>
      </section>
    </aside>
  )
}
