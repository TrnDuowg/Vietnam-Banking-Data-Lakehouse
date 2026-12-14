import React, { useEffect, useMemo, useState } from 'react'
import { Play, Sparkles, ShieldAlert, Terminal, History, RotateCcw, Trash2 } from 'lucide-react'
import { ApiProblemError } from '../../api'
import { useTaFormulaEvaluate } from '../../queries/useTaLab'
import { formatPValue, formatPct, formatSignedBps, getVerdictStyle, TA_HORIZONS } from './taLabShared'

interface TaFormulaStudioPanelProps {
  symbol: string
  timeframe: string
  horizon: number
}

interface StudioRunCard {
  id: string
  symbol: string
  timeframe: string
  horizon: number
  costBps: number
  formulaExpr: string
  gridText: string
  bestParams: Record<string, number>
  nTrades: number
  winRate: number
  expectancyBps: number
  sharpe: number
  spaP: number
  pbo: number
  verdict: string
}

const RUN_CARDS_STORAGE_KEY = 'da2_ta_studio_run_cards_v1'
const MAX_RUN_CARDS = 10

const FORMULA_PRESETS = [
  {
    id: 'ema-cross',
    label: 'Xu hướng ngắn cắt lên dài',
    formula: 'cross_above(ema(close, fast), sma(close, slow))',
    gridJson: '{\n  "fast": [9, 12],\n  "slow": [26, 50]\n}',
    descriptionVi:
      'Mua khi đường trung bình ngắn hạn (fast) cắt lên đường dài hạn (slow). Phù hợp khi cổ phiếu vào sóng tăng rõ.',
    paramHintVi: 'fast: số phiên ngắn (9–12) · slow: số phiên dài (26–50)',
  },
  {
    id: 'rsi-reversion',
    label: 'Bắt đáy nhịp chỉnh',
    formula: '(rsi(close, n) < oversold) & (close > sma(close, trend))',
    gridJson: '{\n  "n": [14],\n  "oversold": [30, 35],\n  "trend": [50, 100]\n}',
    descriptionVi:
      'Mua khi cổ phiếu giảm ngắn hạn quá đà (RSI thấp) nhưng giá vẫn nằm trên đường xu hướng dài hạn.',
    paramHintVi: 'n: chu kỳ RSI · oversold: ngưỡng quá bán (30–35) · trend: xu hướng dài (50–100)',
  },
  {
    id: 'volume-breakout',
    label: 'Tiền lớn vào đột biến',
    formula: '(close > sma(close, n)) & (volume > mult * sma(volume, n))',
    gridJson: '{\n  "n": [20, 50],\n  "mult": [1.5, 2.0]\n}',
    descriptionVi:
      'Mua khi giá nằm trên trung bình và khối lượng khớp lệnh cao gấp 1.5–2 lần mức bình thường.',
    paramHintVi: 'n: số phiên tính trung bình · mult: hệ số đột biến khối lượng',
  },
  {
    id: 'high-breakout',
    label: 'Vượt đỉnh ngắn hạn',
    formula: 'close > shift(rolling_max(high, n), 1)',
    gridJson: '{\n  "n": [20, 55]\n}',
    descriptionVi:
      'Mua khi giá đóng cửa vượt đỉnh cao nhất của n phiên liền trước (mô hình bứt phá đỉnh Donchian).',
    paramHintVi: 'n: số phiên nhìn lại đỉnh cũ (20 hoặc 55 phiên)',
  },
  {
    id: 'bb-rebound',
    label: 'Bật lên từ biên dưới Bollinger',
    formula: 'cross_above(close, bb_lower(close, n, 2))',
    gridJson: '{\n  "n": [20, 30]\n}',
    descriptionVi:
      'Mua khi giá vừa chạm biên dưới dải Bollinger rồi bật tăng trở lại vào trong dải.',
    paramHintVi: 'n: chu kỳ dải Bollinger (20–30 phiên, độ lệch chuẩn 2σ)',
  },
] as const

function loadRunCards(): StudioRunCard[] {
  try {
    const raw = window.localStorage.getItem(RUN_CARDS_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.slice(0, MAX_RUN_CARDS) : []
  } catch {
    return []
  }
}

export const TaFormulaStudioPanel: React.FC<TaFormulaStudioPanelProps> = ({
  symbol,
  timeframe,
  horizon,
}) => {
  const [selectedPresetId, setSelectedPresetId] = useState<string>(FORMULA_PRESETS[0].id)
  const [formulaExpr, setFormulaExpr] = useState<string>(FORMULA_PRESETS[0].formula)
  const [gridText, setGridText] = useState<string>(FORMULA_PRESETS[0].gridJson)
  const [costBps, setCostBps] = useState<number>(35)
  const [localHorizon, setLocalHorizon] = useState<number>(horizon)
  const [parseError, setParseError] = useState<string | null>(null)
  const [runCards, setRunCards] = useState<StudioRunCard[]>(() => loadRunCards())

  useEffect(() => {
    try {
      window.localStorage.setItem(RUN_CARDS_STORAGE_KEY, JSON.stringify(runCards))
    } catch {
      // Ignore storage quota / privacy mode errors cleanly
    }
  }, [runCards])

  const activePreset = useMemo(
    () => FORMULA_PRESETS.find((p) => p.id === selectedPresetId) ?? null,
    [selectedPresetId],
  )

  const evaluateMutation = useTaFormulaEvaluate()

  const gridStats = useMemo(() => {
    try {
      const parsed = JSON.parse(gridText) as Record<string, unknown>
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return { valid: false, count: 0, grid: {} as Record<string, number[]> }
      }
      const grid: Record<string, number[]> = {}
      let count = 1
      for (const [k, v] of Object.entries(parsed)) {
        if (!Array.isArray(v) || v.length === 0 || !v.every((item) => typeof item === 'number')) {
          return { valid: false, count: 0, grid: {} as Record<string, number[]> }
        }
        grid[k] = v
        count *= v.length
      }
      return { valid: true, count: Object.keys(grid).length === 0 ? 1 : count, grid }
    } catch {
      return { valid: false, count: 0, grid: {} as Record<string, number[]> }
    }
  }, [gridText])

  const handleRun = (e: React.FormEvent) => {
    e.preventDefault()
    if (!gridStats.valid) {
      setParseError('JSON ma trận tham số không hợp lệ. Mỗi khóa phải là mảng số (e.g. {"fast": [9, 12]}).')
      return
    }
    setParseError(null)
    const submittedFormula = formulaExpr.trim()
    const submittedGrid = gridText
    const submittedHorizon = localHorizon
    const submittedCost = costBps
    evaluateMutation.mutate(
      {
        symbol,
        timeframe,
        horizon: submittedHorizon,
        cost_bps: submittedCost,
        formula_expr: submittedFormula,
        param_grid: gridStats.grid,
      },
      {
        onSuccess: (res) => {
          const newCard: StudioRunCard = {
            id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
            symbol,
            timeframe,
            horizon: submittedHorizon,
            costBps: submittedCost,
            formulaExpr: submittedFormula,
            gridText: submittedGrid,
            bestParams: res.best_params,
            nTrades: res.n_trades,
            winRate: res.win_rate,
            expectancyBps: res.expectancy_bps,
            sharpe: res.sharpe_annualized,
            spaP: res.spa_p_value,
            pbo: res.cscv_pbo,
            verdict: res.verdict,
          }
          setRunCards((prev) => [newCard, ...prev].slice(0, MAX_RUN_CARDS))
        },
      },
    )
  }

  const serverError = useMemo(() => {
    if (!evaluateMutation.error) return null
    if (evaluateMutation.error instanceof ApiProblemError) {
      return evaluateMutation.error.problem?.detail || evaluateMutation.error.message
    }
    return evaluateMutation.error instanceof Error
      ? evaluateMutation.error.message
      : 'Lỗi đánh giá công thức AST.'
  }, [evaluateMutation.error])

  const result = evaluateMutation.data
  const verdictStyle = result ? getVerdictStyle(result.verdict) : null

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
        {/* Left: AST Sandbox Form (2:1 Ratio -> 5 cols + 7 cols) */}
        <form onSubmit={handleRun} className="lg:col-span-5 workstation-pane rounded-[2px] p-3 space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-[var(--border-hairline)]">
            <div
              className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]"
              title="AST Formula Sandbox — chặn mã độc và dữ liệu tương lai"
            >
              <Terminal className="w-4 h-4 text-[var(--accent-tangerine)]" />
              Viết Công Thức Giao Dịch ({symbol} · {timeframe})
            </div>
            <span className="text-[10px] font-mono text-[var(--text-muted)]" title="Giới hạn độ sâu biểu thức ≤ 8 và tối đa 64 tổ hợp tham số">
              Tối đa 64 tổ hợp
            </span>
          </div>

          {/* Preset Pills */}
          <div>
            <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] mb-1 flex items-center gap-1">
              <Sparkles className="w-3 h-3 text-[var(--accent-tangerine)]" />
              Mẫu có sẵn (bấm để thử ngay)
            </div>
            <div className="flex flex-wrap gap-1.5">
              {FORMULA_PRESETS.map((p) => {
                const isSelected = selectedPresetId === p.id
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      setSelectedPresetId(p.id)
                      setFormulaExpr(p.formula)
                      setGridText(p.gridJson)
                      setParseError(null)
                    }}
                    className={`px-2 py-1 text-[11px] rounded-[2px] border cursor-pointer transition ${
                      isSelected
                        ? 'border-[var(--accent-tangerine)] bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] font-semibold'
                        : 'border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] hover:border-[var(--accent-tangerine)]'
                    }`}
                  >
                    {p.label}
                  </button>
                )
              })}
            </div>
            {activePreset && (
              <div className="mt-2 p-2 rounded-[2px] bg-[var(--bg-surface-subtle)] text-[11px] space-y-0.5">
                <div className="text-[var(--text-primary)]">{activePreset.descriptionVi}</div>
                <div className="text-[10px] font-mono text-[var(--text-muted)]">
                  Tham số: {activePreset.paramHintVi}
                </div>
              </div>
            )}
          </div>

          <div>
            <label htmlFor="ast-formula-input" className="block text-[10px] font-bold uppercase text-[var(--text-muted)] mb-1">
              Công thức mua (hàm hỗ trợ: sma, ema, rsi, atr, std, shift≥0, cross_above, cross_below)
            </label>
            <textarea
              id="ast-formula-input"
              rows={3}
              value={formulaExpr}
              onChange={(e) => setFormulaExpr(e.target.value)}
              className="w-full p-2 font-mono text-xs rounded-[2px] border border-[var(--border-hairline)] bg-slate-950 text-emerald-300 focus:outline-none focus:border-[var(--accent-tangerine)]"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label htmlFor="ast-grid-input" className="text-[10px] font-bold uppercase text-[var(--text-muted)]">
                Ma Trận Tham Số (JSON)
              </label>
              <span
                className={`text-[10px] font-mono font-bold ${
                  !gridStats.valid || gridStats.count > 64
                    ? 'text-rose-600 dark:text-[var(--bear-coral)]'
                    : 'text-[var(--text-muted)]'
                }`}
              >
                {gridStats.valid ? `${gridStats.count} / 64 cấu hình` : 'JSON lỗi'}
              </span>
            </div>
            <textarea
              id="ast-grid-input"
              rows={4}
              value={gridText}
              onChange={(e) => setGridText(e.target.value)}
              className="w-full p-2 font-mono text-xs rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent-tangerine)]"
            />
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="ast-horizon" className="block text-[10px] uppercase text-[var(--text-muted)] mb-1">
                Khung Nắm Giữ (H)
              </label>
              <select
                id="ast-horizon"
                value={localHorizon}
                onChange={(e) => setLocalHorizon(Number(e.target.value))}
                className="w-full px-2 py-1.5 text-xs font-mono rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)]"
              >
                {TA_HORIZONS.map((h) => (
                  <option key={h} value={h}>
                    H = {h} phiên
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="ast-cost" className="block text-[10px] uppercase text-[var(--text-muted)] mb-1">
                Phí &amp; Thuế (bps)
              </label>
              <input
                id="ast-cost"
                type="number"
                min={0}
                max={200}
                step={5}
                value={costBps}
                onChange={(e) => setCostBps(Number(e.target.value))}
                className="w-full px-2 py-1.5 text-xs font-mono-tabular rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)]"
              />
            </div>
          </div>

          {(parseError || serverError) && (
            <div
              role="alert"
              className="p-2.5 rounded-[2px] border border-rose-500/40 bg-rose-500/10 text-rose-700 dark:text-[var(--bear-coral)] text-xs flex items-start gap-2"
            >
              <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{parseError || serverError}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={evaluateMutation.isPending}
            title="Chạy backtest lịch sử và kiểm định Hansen SPA, CSCV PBO chống khớp quá mức"
            className="w-full py-2 px-3 rounded-[2px] bg-[var(--accent-tangerine)] text-white text-xs font-bold flex items-center justify-center gap-2 hover:opacity-90 cursor-pointer disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {evaluateMutation.isPending
              ? 'Đang chạy thử và kiểm tra độ tin cậy...'
              : 'Chạy Thử & Kiểm Tra Độ Tin Cậy'}
          </button>
        </form>

        {/* Right: Results Card & Grid Table */}
        <div className="lg:col-span-7 workstation-pane rounded-[2px] p-3 flex flex-col">
          {!result ? (
            <div className="flex-1 flex flex-col items-center justify-center text-center p-6 space-y-2">
              <Terminal className="w-8 h-8 text-[var(--accent-tangerine)] opacity-75" />
              <div className="text-xs font-bold text-[var(--text-primary)]">
                Nhập công thức bên trái để chạy thử
              </div>
              <p
                className="text-[11px] text-[var(--text-muted)] max-w-md"
                title="Phân tích cú pháp AST (chặn shift < 0), thử lưới tham số và chấm điểm bằng Hansen SPA, CSCV PBO"
              >
                Hệ thống tự kiểm tra cú pháp để chặn lỗi nhìn trước tương lai (shift &lt; 0), chạy thử trên các bộ tham số bạn chọn rồi đánh giá xem kết quả có đáng tin hay chỉ ăn may.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-[var(--border-hairline)]">
                <div>
                  <div className="text-[10px] font-mono uppercase text-[var(--text-muted)]">
                    Cấu Hình Tốt Nhất ({result.n_grid_evaluated} biến thể • {result.elapsed_ms.toFixed(0)} ms)
                  </div>
                  <div className="text-xs font-mono font-bold text-[var(--text-primary)] mt-0.5">
                    {JSON.stringify(result.best_params)}
                  </div>
                </div>
                {verdictStyle && (
                  <span className={`px-2 py-1 text-xs font-mono font-bold rounded-[2px] ${verdictStyle.className}`}>
                    {verdictStyle.labelVi} ({result.verdict})
                  </span>
                )}
              </div>

              {/* Metrics Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-6 gap-2 font-mono-tabular text-right">
                <div className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-left">
                  <div className="text-[10px] text-[var(--text-muted)]">Số Lệnh</div>
                  <div className="text-sm font-bold">{result.n_trades}</div>
                </div>
                <div className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                  <div className="text-[10px] text-[var(--text-muted)]">WinRate</div>
                  <div className="text-sm font-bold">{formatPct(result.win_rate)}</div>
                </div>
                <div className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                  <div className="text-[10px] text-[var(--text-muted)]">Kỳ Vọng</div>
                  <div className="text-sm font-bold">{formatSignedBps(result.expectancy_bps)} bps</div>
                </div>
                <div className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                  <div className="text-[10px] text-[var(--text-muted)]">Sharpe</div>
                  <div className="text-sm font-bold">{result.sharpe_annualized.toFixed(2)}</div>
                </div>
                <div className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                  <div className="text-[10px] text-[var(--text-muted)]">Hansen SPA</div>
                  <div className="text-sm font-bold">{formatPValue(result.spa_p_value)}</div>
                </div>
                <div className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)]">
                  <div className="text-[10px] text-[var(--text-muted)]">CSCV PBO</div>
                  <div className="text-sm font-bold">{formatPct(result.cscv_pbo, 0)}</div>
                </div>
              </div>

              {/* Grid Breakdown Table */}
              <div className="max-h-[260px] overflow-auto border border-[var(--border-hairline)] rounded-[2px]">
                <table className="w-full text-xs border-collapse">
                  <thead className="sticky top-0 bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)] text-[10px] uppercase text-[var(--text-muted)]">
                    <tr>
                      <th className="py-1.5 px-3 text-left">Tham Số</th>
                      <th className="py-1.5 px-2 text-right">Lệnh</th>
                      <th className="py-1.5 px-2 text-right">WinRate</th>
                      <th className="py-1.5 px-2 text-right">Kỳ vọng (bps)</th>
                      <th className="py-1.5 px-2 text-right">Sharpe</th>
                      <th className="py-1.5 px-3 text-right">MaxDD</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-hairline)]">
                    {result.grid_results.map((row, idx) => (
                      <tr key={idx} className="h-[34px] hover:bg-[var(--bg-hover)]">
                        <td className="py-1 px-3 text-left font-mono text-[11px]">
                          {JSON.stringify(row.params)}
                        </td>
                        <td className="py-1 px-2 text-right font-mono-tabular">{row.n_trades}</td>
                        <td className="py-1 px-2 text-right font-mono-tabular">{formatPct(row.win_rate)}</td>
                        <td className="py-1 px-2 text-right font-mono-tabular font-semibold">
                          {formatSignedBps(row.expectancy_bps)}
                        </td>
                        <td className="py-1 px-2 text-right font-mono-tabular">{row.sharpe_annualized.toFixed(2)}</td>
                        <td className="py-1 px-3 text-right font-mono-tabular text-[var(--text-muted)]">
                          {formatPct(row.max_drawdown)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Saved Run Cards History (Vibe-Trading Versioned Research Artifacts) */}
      {runCards.length > 0 && (
        <div
          data-testid="ta-studio-run-cards"
          className="workstation-pane rounded-[2px] p-3 space-y-2.5"
        >
          <div className="flex items-center justify-between gap-2 pb-2 border-b border-[var(--border-hairline)]">
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
              <History className="w-4 h-4 text-[var(--accent-tangerine)]" />
              Lịch Sử Thử Nghiệm ({runCards.length}/{MAX_RUN_CARDS} Run Cards)
            </div>
            <button
              type="button"
              onClick={() => setRunCards([])}
              className="inline-flex items-center gap-1 px-2 py-1 text-[11px] rounded-[2px] text-[var(--text-muted)] hover:text-rose-600 dark:hover:text-[var(--bear-coral)] cursor-pointer transition"
            >
              <Trash2 className="w-3 h-3" />
              Xóa lịch sử
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {runCards.map((card, idx) => {
              const cardVerdict = getVerdictStyle(card.verdict)
              return (
                <div
                  key={card.id}
                  className="p-2.5 rounded-[2px] bg-[var(--bg-surface-subtle)] flex flex-col justify-between gap-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 text-[10px] font-mono text-[var(--text-muted)]">
                        <span>#{runCards.length - idx}</span>
                        <span>·</span>
                        <span className="font-bold text-[var(--text-primary)]">
                          {card.symbol} {card.timeframe} (H={card.horizon})
                        </span>
                      </div>
                      <div
                        className="text-xs font-mono text-[var(--text-primary)] truncate mt-0.5"
                        title={card.formulaExpr}
                      >
                        {card.formulaExpr}
                      </div>
                    </div>
                    <span className={`px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] shrink-0 ${cardVerdict.className}`}>
                      {cardVerdict.labelVi}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-[var(--border-hairline)] text-[11px] font-mono-tabular">
                    <div className="flex items-center gap-3">
                      <span>Lệnh: <strong>{card.nTrades}</strong></span>
                      <span>
                        Kỳ vọng:{' '}
                        <strong
                          className={
                            card.expectancyBps > 0
                              ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                              : card.expectancyBps < 0
                              ? 'text-rose-700 dark:text-[var(--bear-coral)]'
                              : ''
                          }
                        >
                          {formatSignedBps(card.expectancyBps)} bps
                        </strong>
                      </span>
                      <span>Sharpe: <strong>{card.sharpe.toFixed(2)}</strong></span>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedPresetId('')
                        setFormulaExpr(card.formulaExpr)
                        setGridText(card.gridText)
                        setLocalHorizon(card.horizon)
                        setCostBps(card.costBps)
                        setParseError(null)
                      }}
                      className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-sans font-semibold rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)] cursor-pointer transition"
                    >
                      <RotateCcw className="w-3 h-3" />
                      Nạp lại
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}
