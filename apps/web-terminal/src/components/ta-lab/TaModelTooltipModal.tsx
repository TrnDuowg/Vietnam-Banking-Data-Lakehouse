import React, { useEffect } from 'react'
import { X, BookOpen, AlertTriangle, Code2, Cpu, ShieldCheck } from 'lucide-react'
import type { TaModelMetadataItem, TaScorecardRowItem } from '../../api'
import { formatPValue, formatPct, formatSignedBps, getVerdictStyle } from './taLabShared'

interface TaModelTooltipModalProps {
  model: TaModelMetadataItem | null
  scoreRow?: TaScorecardRowItem | null
  onClose: () => void
}

export const TaModelTooltipModal: React.FC<TaModelTooltipModalProps> = ({
  model,
  scoreRow,
  onClose,
}) => {
  useEffect(() => {
    if (!model) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [model, onClose])

  if (!model) return null

  const badge = scoreRow ? getVerdictStyle(scoreRow.verdict_badge) : null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 backdrop-blur-[1px] p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="ta-model-modal-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl workstation-pane bg-[var(--bg-surface)] text-[var(--text-primary)] rounded-[3px] shadow-2xl overflow-hidden flex flex-col max-h-[88vh]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 px-4 py-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 mb-1">
              <span className="px-1.5 py-0.5 text-[10px] font-mono-tabular font-bold rounded-[2px] bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] border border-[var(--accent-tangerine)]/30">
                {model.school_code} • {model.school_name_vi}
              </span>
              <span className="text-[10px] font-mono-tabular text-[var(--text-muted)]">
                {model.model_id}
              </span>
              {badge && (
                <span className={`px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] ${badge.className}`}>
                  {badge.labelVi}
                </span>
              )}
            </div>
            <h3 id="ta-model-modal-title" className="text-sm font-bold text-[var(--text-primary)] truncate">
              {model.name_vi} <span className="text-xs font-normal text-[var(--text-muted)]">({model.name})</span>
            </h3>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng chi tiết mô hình"
            className="p-1 rounded-[2px] text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-4 space-y-3 overflow-y-auto text-xs">
          {/* Causal & Execution Metadata Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div
              className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)]"
              title="Warmup tối thiểu trước khi bắt đầu tính tín hiệu"
            >
              <div className="text-[10px] text-[var(--text-muted)] uppercase">Số nến khởi động</div>
              <div className="font-mono-tabular font-bold text-sm">{model.warmup_bars} nến</div>
            </div>
            <div
              className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)]"
              title="Đảm bảo nhân quả (Causal — Zero Lookahead Bias)"
            >
              <div className="text-[10px] text-[var(--text-muted)] uppercase">Kiểm tra nhân quả</div>
              <div className="font-bold text-xs flex items-center gap-1 text-emerald-700 dark:text-[var(--bull-mint)] mt-0.5">
                <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                {model.is_causal ? 'Không nhìn trước tương lai' : 'Cảnh báo'}
              </div>
            </div>
            <div
              className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)]"
              title={model.requires_cross_stock ? 'Cross-Stock (tính trên 27 mã ngân hàng)' : 'Single-Asset (tính riêng từng mã)'}
            >
              <div className="text-[10px] text-[var(--text-muted)] uppercase">Phạm vi dữ liệu</div>
              <div className="font-bold text-xs mt-0.5">
                {model.requires_cross_stock ? 'Toàn ngành (27 mã)' : 'Từng mã riêng'}
              </div>
            </div>
            <div className="p-2 rounded-[2px] bg-[var(--bg-surface-subtle)]">
              <div className="text-[10px] text-[var(--text-muted)] uppercase">Nhóm tín hiệu</div>
              <div className="font-mono font-bold text-xs mt-0.5">{model.category}</div>
            </div>
          </div>

          {/* Live Scorecard Snapshot if selected from table */}
          {scoreRow && (
            <div className="p-3 rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
              <div className="text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)] mb-2">
                Kết quả kiểm chứng thực nghiệm ({scoreRow.symbol} • {scoreRow.timeframe} • H={scoreRow.horizon} • {scoreRow.regime})
              </div>
              <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 font-mono-tabular text-right">
                <div className="text-left">
                  <div className="text-[10px] text-[var(--text-muted)]">Số lệnh</div>
                  <div className="font-bold">{scoreRow.n_trades}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Win Rate</div>
                  <div className="font-bold">{formatPct(scoreRow.win_rate)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Kỳ vọng (bps)</div>
                  <div className="font-bold">{formatSignedBps(scoreRow.expectancy_bps)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">Sharpe</div>
                  <div className="font-bold">{scoreRow.sharpe_annualized.toFixed(2)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">SPA p / FDR q</div>
                  <div className="font-bold">
                    {formatPValue(scoreRow.spa_vs_bh_pvalue)} / {formatPValue(scoreRow.fdr_q_value)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-muted)]">CSCV PBO</div>
                  <div className="font-bold">{formatPct(scoreRow.cscv_pbo)}</div>
                </div>
              </div>
            </div>
          )}

          {/* Whitebox Formula */}
          <div>
            <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--text-secondary)] mb-1">
              <Code2 className="w-3.5 h-3.5 text-[var(--accent-tangerine)]" />
              Công thức toán học hộp trắng (Whitebox Formula)
            </div>
            <pre className="p-2.5 rounded-[2px] border border-[var(--border-hairline)] bg-slate-950 text-emerald-300 font-mono text-[11px] overflow-x-auto whitespace-pre-wrap break-words">
              {model.formula_summary}
            </pre>
          </div>

          {/* Description */}
          <div>
            <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-[var(--text-secondary)] mb-1">
              <Cpu className="w-3.5 h-3.5 text-sky-500" />
              Cơ chế kinh tế & Nguyên lý vận hành
            </div>
            <p className="text-[var(--text-secondary)] leading-relaxed">{model.description_vi}</p>
          </div>

          {/* Pitfalls Warning */}
          <div className="p-2.5 rounded-[2px] border border-amber-500/35 bg-amber-500/10">
            <div className="flex items-center gap-1.5 text-[11px] font-bold text-amber-800 dark:text-[var(--warn-amber)] mb-1">
              <AlertTriangle className="w-3.5 h-3.5" />
              Cạm bẫy & Giới hạn thị trường Việt Nam (Pitfalls)
            </div>
            <p className="text-[var(--text-secondary)] leading-relaxed">{model.pitfalls_vi}</p>
          </div>

          {/* Literature Citation & Params */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pt-2 border-t border-[var(--border-hairline)]">
            <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
              <BookOpen className="w-3.5 h-3.5 shrink-0" />
              <span>Nguồn học thuật: <strong className="text-[var(--text-primary)]">{model.literature_ref}</strong></span>
            </div>
            <div className="font-mono text-[10px] text-[var(--text-muted)]">
              Default: {JSON.stringify(model.default_params)}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
