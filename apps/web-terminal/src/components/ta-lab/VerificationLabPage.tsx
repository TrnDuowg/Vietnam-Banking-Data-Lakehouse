import React, { Suspense, lazy, useMemo, useState } from 'react'
import {
  FlaskConical,
  GitCompare,
  Compass,
  Terminal,
  TableProperties,
  RotateCcw,
  TrendingUp,
} from 'lucide-react'
import { ALL_BANK_SYMBOLS, isBankSymbol, type TaModelMetadataItem, type TaScorecardRowItem } from '../../api'
import { useTaRegistry, useTaScorecard } from '../../queries/useTaLab'
import { ChartSkeleton } from '../CockpitSkeleton'
import { CockpitErrorBoundary } from '../CockpitErrorBoundary'
import { TA_ALLOWED_TIMEFRAMES, TA_HORIZONS, TA_REGIMES } from './taLabShared'
import { TaConsensusBanner } from './TaConsensusBanner'
import TaMultiModelCompareChart from './TaMultiModelCompareChart'
import { TaScorecardTable } from './TaScorecardTable'
import { TaModelTooltipModal } from './TaModelTooltipModal'
import { TaFormulaStudioPanel } from './TaFormulaStudioPanel'

const TaDmComparePanel = lazy(() =>
  import('./TaDmComparePanel').then((m) => ({ default: m.TaDmComparePanel }))
)
const TaIntermarketPanel = lazy(() =>
  import('./TaIntermarketPanel').then((m) => ({ default: m.TaIntermarketPanel }))
)
const TaForecastPanel = lazy(() =>
  import('./TaForecastPanel').then((m) => ({ default: m.TaForecastPanel }))
)

type LabSubTab = 'scorecard' | 'compare' | 'cross-stock' | 'studio' | 'forecast'

interface VerificationLabPageProps {
  symbol: string
  onSelectSymbol: (symbol: string) => void
}

export const VerificationLabPage: React.FC<VerificationLabPageProps> = ({
  symbol,
  onSelectSymbol,
}) => {
  const safeSymbol = isBankSymbol(symbol) ? symbol : 'VCB'

  const [subTab, setSubTab] = useState<LabSubTab>('scorecard')
  const [timeframe, setTimeframe] = useState<string>('1D')
  const [horizon, setHorizon] = useState<number>(5)
  const [regime, setRegime] = useState<string>('ALL')
  const [schoolId, setSchoolId] = useState<string>('ALL')

  const [compareModelA, setCompareModelA] = useState<string>('MA_SMA_CROSS')
  const [compareModelB, setCompareModelB] = useState<string>('TREND_MACD_SIGNAL')

  const [inspectedTarget, setInspectedTarget] = useState<{
    model: TaModelMetadataItem
    row: TaScorecardRowItem
  } | null>(null)

  const { data: registry } = useTaRegistry()
  const {
    data: scorecard,
    isLoading: isScorecardLoading,
    isError: isScorecardError,
    error: scorecardError,
    refetch: refetchScorecard,
  } = useTaScorecard(safeSymbol, timeframe, horizon, regime)

  const modelsById = useMemo(() => {
    const map = new Map<string, TaModelMetadataItem>()
    if (registry?.models) {
      for (const m of registry.models) {
        map.set(m.model_id, m)
      }
    }
    return map
  }, [registry])

  const handleInspectModel = (modelId: string, row: TaScorecardRowItem) => {
    const meta = modelsById.get(modelId)
    if (meta) {
      setInspectedTarget({ model: meta, row })
    }
  }

  const handleSendToCompare = (modelId: string) => {
    if (modelId !== compareModelA) {
      setCompareModelB(compareModelA)
      setCompareModelA(modelId)
    }
    setSubTab('compare')
  }

  const dataAsOf = useMemo(() => {
    if (!scorecard) return null
    const nBars = scorecard.rows[0]?.n_bars ?? 0
    const rawLastDate = scorecard.rows[0]?.last_bar_time ?? ''
    const lastBarDate = rawLastDate ? rawLastDate.slice(0, 10) : '—'
    const totalBlocked = scorecard.rows.reduce(
      (acc, r) => acc + (r.n_blocked_microstructure || 0),
      0,
    )
    return { nBars, lastBarDate, totalBlocked }
  }, [scorecard])

  return (
    <div className="space-y-4" data-testid="verification-lab-page">
      {/* Top Control Ribbon */}
      <div className="workstation-pane rounded-[2px] p-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-[2px] bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/30">
              <FlaskConical className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-sm font-bold text-[var(--text-primary)] tracking-tight">
                Kiểm Định Thống Kê 65 Mô Hình Chuỗi Thời Gian
              </h1>
              <p
                className="text-[11px] text-[var(--text-muted)]"
                title="Kiểm định nhân quả T+1, phí giao dịch 35 bps, và lọc nhiễu đa giả thuyết (Hansen SPA, MCS 90%, Storey FDR, CSCV PBO)"
              >
                Kiểm định giả thuyết trên chuỗi thời gian lịch sử (khấu trừ ma sát 0.35%, độ trễ mẫu t+1), loại bỏ mô hình đạt kết quả ngẫu nhiên.
              </p>
            </div>
          </div>

          {/* Bank, Timeframe, Horizon & Regime Slicers */}
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Chọn mã ngân hàng kiểm định"
              value={safeSymbol}
              onChange={(e) => onSelectSymbol(e.target.value)}
              className="px-2.5 py-1.5 text-xs font-mono font-bold rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)]"
            >
              {ALL_BANK_SYMBOLS.map((sym) => (
                <option key={sym} value={sym}>
                  {sym}
                </option>
              ))}
            </select>

            <div className="flex items-center rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] p-0.5 text-[11px] font-mono">
              {TA_ALLOWED_TIMEFRAMES.map((tf) => (
                <button
                  key={tf}
                  type="button"
                  onClick={() => setTimeframe(tf)}
                  className={`px-2 py-1 rounded-[2px] cursor-pointer transition ${
                    timeframe === tf
                      ? 'bg-[var(--accent-tangerine)] text-white font-bold'
                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {tf}
                </button>
              ))}
              <span
                title="Khung 1m hiện chỉ có 5 nến cho mỗi mã nên chưa đủ dữ liệu kiểm định"
                className="px-2 py-1 text-[10px] text-[var(--text-muted)] opacity-50 line-through cursor-not-allowed"
              >
                1m
              </span>
            </div>

            <div className="flex items-center rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] p-0.5 text-[11px] font-mono">
              {TA_HORIZONS.map((h) => (
                <button
                  key={h}
                  type="button"
                  onClick={() => setHorizon(h)}
                  className={`px-2 py-1 rounded-[2px] cursor-pointer transition ${
                    horizon === h
                      ? 'bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] font-bold'
                      : 'text-[var(--text-secondary)]'
                  }`}
                >
                  H={h}
                </button>
              ))}
            </div>

            <select
              aria-label="Chọn chế độ thị trường"
              value={regime}
              onChange={(e) => setRegime(e.target.value)}
              className="px-2.5 py-1.5 text-xs rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)]"
            >
              {TA_REGIMES.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Sub-tab Navigation Strip */}
        <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-[var(--border-hairline)]">
          <button
            type="button"
            onClick={() => setSubTab('scorecard')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[2px] text-xs font-semibold cursor-pointer transition ${
              subTab === 'scorecard'
                ? 'bg-[var(--accent-tangerine)] text-white'
                : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <TableProperties className="w-3.5 h-3.5" />
            Bảng Xếp Hạng 65 Mô Hình
          </button>

          <button
            type="button"
            title="Kiểm định giả thuyết so sánh cặp mô hình (Diebold-Mariano với phương sai Newey-West HAC)"
            onClick={() => setSubTab('compare')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[2px] text-xs font-semibold cursor-pointer transition ${
              subTab === 'compare'
                ? 'bg-[var(--accent-tangerine)] text-white'
                : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <GitCompare className="w-3.5 h-3.5" />
            So Sánh 2 Mô Hình
          </button>

          <button
            type="button"
            title="Biểu đồ xoay vòng tương đối, quan hệ nhân quả dẫn dắt (Granger Lead-Lag) và tương quan cặp chuỗi"
            onClick={() => setSubTab('cross-stock')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[2px] text-xs font-semibold cursor-pointer transition ${
              subTab === 'cross-stock'
                ? 'bg-[var(--accent-tangerine)] text-white'
                : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <Compass className="w-3.5 h-3.5" />
            Sức Mạnh Nhóm &amp; Tương Quan Cặp
          </button>

          <button
            type="button"
            title="Đánh giá biểu thức toán học tự viết bằng cây cú pháp trừu tượng an toàn (AST Formula Studio)"
            onClick={() => setSubTab('studio')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[2px] text-xs font-semibold cursor-pointer transition ${
              subTab === 'studio'
                ? 'bg-[var(--accent-tangerine)] text-white'
                : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <Terminal className="w-3.5 h-3.5" />
            Tự Viết Công Thức
          </button>

          <button
            type="button"
            title="Dự báo chuỗi thời gian Walk-Forward (ARIMA, Ridge, LightGBM Quantile, Log-HAR-RV, ACI) đối chứng với Random Walk"
            onClick={() => setSubTab('forecast')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[2px] text-xs font-semibold cursor-pointer transition ${
              subTab === 'forecast'
                ? 'bg-[var(--accent-tangerine)] text-white'
                : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <TrendingUp className="w-3.5 h-3.5" />
            Dự Báo Xu Hướng
          </button>
        </div>

        {/* Data-As-Of Verification Bar */}
        {dataAsOf && (
          <div
            data-testid="ta-data-as-of-bar"
            className="pt-2 border-t border-[var(--border-hairline)] flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[11px] text-[var(--text-secondary)]"
          >
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span>
                Dữ liệu kiểm định:{' '}
                <strong className="font-mono-tabular text-[var(--text-primary)]">
                  {dataAsOf.nBars.toLocaleString('vi-VN')} nến ({timeframe})
                </strong>{' '}
                (cập nhật đến <span className="font-mono-tabular">{dataAsOf.lastBarDate}</span>)
              </span>
              {(['1H', '30m', '15m', '5m', '1m'].includes(timeframe) || dataAsOf.nBars < 250) && (
                <>
                  <span className="text-[var(--text-muted)]">·</span>
                  <span className="px-1.5 py-0.5 rounded-[3px] bg-amber-500/15 text-amber-700 dark:text-amber-300 font-medium">
                    Mẫu intraday/ngắn ({dataAsOf.nBars} nến): độ tin cậy thống kê thấp hơn khung ngày (1D)
                  </span>
                </>
              )}
              <span className="text-[var(--text-muted)]">·</span>
              <span title="Tín hiệu tại t chỉ được đánh giá trên giá mở cửa t+1 (tránh nhìn trước tương lai), trừ 0.35% chi phí ma sát">
                Độ trễ mẫu: <strong className="text-[var(--text-primary)]">Giá mở cửa t+1</strong> · Ma sát{' '}
                <strong className="font-mono-tabular text-[var(--text-primary)]">0.35%</strong>
              </span>
            </div>
            <div
              className="text-[11px] text-[var(--text-muted)] font-mono-tabular"
              title="Số điểm mẫu bị loại do vi phạm điều kiện biên (kịch biên độ hoặc thanh khoản bằng 0)"
            >
              Lọc điều kiện biên: đã loại{' '}
              <strong className="text-[var(--text-primary)]">{dataAsOf.totalBlocked.toLocaleString('vi-VN')}</strong> mẫu không khả thi
            </div>
          </div>
        )}
      </div>

      {/* Sub-tab Body */}
      {subTab === 'scorecard' && (
        <CockpitErrorBoundary widgetName="Scorecard 65 Mô Hình TA">
          {isScorecardLoading ? (
            <ChartSkeleton
              heightClass="h-[480px]"
              label={`Đang nạp kết quả kiểm định 65 mô hình cho ${safeSymbol} (${timeframe})...`}
            />
          ) : isScorecardError || !scorecard ? (
            <div className="workstation-pane rounded-[2px] p-6 text-center space-y-2">
              <div className="text-xs font-bold text-rose-700 dark:text-[var(--bear-coral)]">
                Chưa thể tải dữ liệu Scorecard cho {safeSymbol}
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">
                {scorecardError instanceof Error ? scorecardError.message : 'Vui lòng thử lại sau.'}
              </p>
              <button
                type="button"
                onClick={() => refetchScorecard()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold rounded-[2px] bg-[var(--accent-tangerine)] text-white cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Thử lại
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              <TaConsensusBanner data={scorecard} />
              <TaMultiModelCompareChart
                rows={scorecard.rows}
                schools={registry?.schools ?? []}
                symbol={safeSymbol}
                timeframe={timeframe}
                horizon={horizon}
                onSelectModel={handleInspectModel}
              />
              <TaScorecardTable
                rows={scorecard.rows}
                schools={registry?.schools ?? []}
                modelsById={modelsById}
                selectedSchoolId={schoolId}
                onSchoolChange={setSchoolId}
                onInspectModel={handleInspectModel}
                onSendToCompare={handleSendToCompare}
              />
            </div>
          )}
        </CockpitErrorBoundary>
      )}

      {subTab === 'compare' && (
        <CockpitErrorBoundary widgetName="Đối chứng Diebold-Mariano">
          <Suspense fallback={<ChartSkeleton heightClass="h-[340px]" label="Đang nạp bảng đối chứng Diebold-Mariano..." />}>
            <TaDmComparePanel
              symbol={safeSymbol}
              timeframe={timeframe}
              horizon={horizon}
              models={registry?.models ?? []}
              modelA={compareModelA}
              modelB={compareModelB}
              onModelAChange={setCompareModelA}
              onModelBChange={setCompareModelB}
            />
          </Suspense>
        </CockpitErrorBoundary>
      )}

      {subTab === 'cross-stock' && (
        <CockpitErrorBoundary widgetName="Phân tích Liên Cổ Phiếu">
          <Suspense fallback={<ChartSkeleton heightClass="h-[340px]" label="Đang nạp phân tích liên cổ phiếu..." />}>
            <TaIntermarketPanel
              activeSymbol={safeSymbol}
              timeframe={timeframe}
              onSelectSymbol={onSelectSymbol}
            />
          </Suspense>
        </CockpitErrorBoundary>
      )}

      {subTab === 'studio' && (
        <CockpitErrorBoundary widgetName="AST Formula Studio">
          <TaFormulaStudioPanel
            symbol={safeSymbol}
            timeframe={timeframe}
            horizon={horizon}
          />
        </CockpitErrorBoundary>
      )}

      {subTab === 'forecast' && (
        <CockpitErrorBoundary widgetName="Dự Báo Chuỗi Thời Gian Walk-Forward">
          <Suspense fallback={<ChartSkeleton heightClass="h-[340px]" label="Đang nạp động cơ dự báo Walk-Forward..." />}>
            <TaForecastPanel
              symbol={safeSymbol}
              timeframe={timeframe}
              horizon={horizon}
            />
          </Suspense>
        </CockpitErrorBoundary>
      )}

      {/* Whitebox Detail Modal */}
      <TaModelTooltipModal
        model={inspectedTarget?.model ?? null}
        scoreRow={inspectedTarget?.row ?? null}
        onClose={() => setInspectedTarget(null)}
      />
    </div>
  )
}

export default VerificationLabPage
