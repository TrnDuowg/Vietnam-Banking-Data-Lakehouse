import React, { useMemo, useState } from 'react'
import { Search, Info, GitCompare, Check, RotateCcw } from 'lucide-react'
import type { TaModelMetadataItem, TaSchoolItem, TaScorecardRowItem } from '../../api'
import { formatPValue, formatPct, formatSignedBps, getVerdictStyle } from './taLabShared'

interface TaScorecardTableProps {
  rows: TaScorecardRowItem[]
  schools: TaSchoolItem[]
  modelsById: Map<string, TaModelMetadataItem>
  selectedSchoolId: string
  onSchoolChange: (schoolId: string) => void
  onInspectModel: (modelId: string, row: TaScorecardRowItem) => void
  onSendToCompare: (modelId: string) => void
}

type SortKey =
  | 'expectancy_bps'
  | 'sharpe_annualized'
  | 'win_rate'
  | 'spa_vs_bh_pvalue'
  | 'fdr_q_value'
  | 'cscv_pbo'
  | 'n_trades'

export const TaScorecardTable: React.FC<TaScorecardTableProps> = ({
  rows,
  schools,
  modelsById,
  selectedSchoolId,
  onSchoolChange,
  onInspectModel,
  onSendToCompare,
}) => {
  const [searchTerm, setSearchTerm] = useState('')
  const [verdictFilter, setVerdictFilter] = useState<string>('ALL')
  const [signalFilter, setSignalFilter] = useState<'ALL' | 'BUY' | 'SELL'>('ALL')
  const [sortKey, setSortKey] = useState<SortKey>('fdr_q_value')
  const [sortAsc, setSortAsc] = useState<boolean>(true)

  const handleSort = (key: SortKey, defaultAsc: boolean) => {
    if (sortKey === key) {
      setSortAsc((prev) => !prev)
    } else {
      setSortKey(key)
      setSortAsc(defaultAsc)
    }
  }

  const filteredRows = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    const base = rows.filter((r) => {
      if (selectedSchoolId !== 'ALL' && r.school_id !== selectedSchoolId) return false
      if (verdictFilter !== 'ALL' && r.verdict_badge !== verdictFilter) return false
      if (signalFilter === 'BUY' && r.last_signal <= 0) return false
      if (signalFilter === 'SELL' && r.last_signal >= 0) return false
      if (q) {
        const hay = `${r.model_id} ${r.name_vi} ${r.school_code}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })

    return [...base].sort((a, b) => {
      const av = a[sortKey]
      const bv = b[sortKey]
      const diff = Number(av) - Number(bv)
      return sortAsc ? diff : -diff
    })
  }, [rows, selectedSchoolId, verdictFilter, signalFilter, searchTerm, sortKey, sortAsc])

  const resetFilters = () => {
    setSearchTerm('')
    setVerdictFilter('ALL')
    setSignalFilter('ALL')
    onSchoolChange('ALL')
  }

  return (
    <div className="workstation-pane rounded-[2px] overflow-hidden">
      {/* Toolbar */}
      <div className="p-3 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Tìm mô hình / mã ID..."
              aria-label="Tìm mô hình kỹ thuật"
              className="pl-8 pr-2.5 py-1 text-xs rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none focus:border-[var(--accent-tangerine)] w-48"
            />
          </div>

          <select
            aria-label="Lọc theo trường phái TA"
            value={selectedSchoolId}
            onChange={(e) => onSchoolChange(e.target.value)}
            className="px-2 py-1 text-xs rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent-tangerine)]"
          >
            <option value="ALL">Tất cả 10 trường phái ({rows.length})</option>
            {schools.map((s) => (
              <option key={s.school_id} value={s.school_id}>
                {s.code}: {s.name_vi}
              </option>
            ))}
          </select>

          <select
            aria-label="Lọc theo kết quả kiểm định"
            value={verdictFilter}
            onChange={(e) => setVerdictFilter(e.target.value)}
            className="px-2 py-1 text-xs rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)] focus:outline-none focus:border-[var(--accent-tangerine)]"
          >
            <option value="ALL">Mọi kết luận</option>
            <option value="VERIFIED_SURVIVOR">Đáng tin cậy (Vượt kiểm định)</option>
            <option value="MARGINAL_EDGE">Hiệu quả thấp (Cận biên)</option>
            <option value="SNOOPING_NOISE">Không đạt (Nhiễu)</option>
            <option value="INSUFFICIENT_DATA">Ít lệnh (Thiếu mẫu)</option>
          </select>

          <div className="flex items-center rounded-[2px] border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-0.5 text-[11px]">
            {(['ALL', 'BUY', 'SELL'] as const).map((sig) => (
              <button
                key={sig}
                type="button"
                onClick={() => setSignalFilter(sig)}
                className={`px-2 py-0.5 rounded-[2px] cursor-pointer transition ${
                  signalFilter === sig
                    ? 'bg-[var(--accent-tangerine-soft)] text-[var(--accent-tangerine)] font-bold'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                {sig === 'ALL' ? 'Mọi Tín Hiệu' : sig === 'BUY' ? 'Mua (+1)' : 'Bán (-1)'}
              </button>
            ))}
          </div>
        </div>

        <div className="text-[11px] font-mono-tabular text-[var(--text-muted)]">
          Hiển thị <strong className="text-[var(--text-primary)]">{filteredRows.length}</strong> / {rows.length} mô hình
        </div>
      </div>

      {/* Empty State Cure (Zero passive "No data") */}
      {filteredRows.length === 0 ? (
        <div className="p-6 text-center space-y-2">
          <div className="text-xs font-bold text-[var(--text-primary)]">
            Không có mô hình nào khớp bộ lọc hiện tại
          </div>
          <p className="text-[11px] text-[var(--text-muted)]">
            Hãy nới lỏng bộ lọc trường phái, mức tin cậy kiểm định hoặc xóa từ khóa tìm kiếm để xem lại 65 mô hình.
          </p>
          <button
            type="button"
            onClick={resetFilters}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold rounded-[2px] bg-[var(--accent-tangerine)] text-white cursor-pointer hover:opacity-90"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Khôi phục bộ lọc mặc định
          </button>
        </div>
      ) : (
        <div className="max-h-[540px] overflow-auto">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 z-10 bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)] text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
              <tr>
                <th className="py-2 px-3 text-left font-bold">Mô Hình / Nhóm</th>
                <th className="py-2 px-2 text-center font-bold">Đầu ra</th>
                <th className="py-2 px-2 text-right font-bold">
                  <button type="button" onClick={() => handleSort('n_trades', false)} className="cursor-pointer hover:text-[var(--text-primary)]">
                    Số mẫu
                  </button>
                </th>
                <th className="py-2 px-2 text-right font-bold">
                  <button type="button" onClick={() => handleSort('win_rate', false)} title="Tỷ lệ quan sát có sai phân dương sau khấu trừ ma sát" className="cursor-pointer hover:text-[var(--text-primary)]">
                    Tỷ lệ đúng
                  </button>
                </th>
                <th className="py-2 px-2 text-right font-bold">
                  <button
                    type="button"
                    onClick={() => handleSort('expectancy_bps', false)}
                    title="Giá trị kỳ vọng trung bình trên mỗi quan sát (đơn vị điểm cơ bản bps, 100 bps = 1%), đã trừ ma sát 0.35%"
                    className="cursor-pointer hover:text-[var(--text-primary)]"
                  >
                    Kỳ vọng μ (bps)
                  </button>
                </th>
                <th className="py-2 px-2 text-right font-bold">
                  <button
                    type="button"
                    onClick={() => handleSort('sharpe_annualized', false)}
                    title="Hệ số Sharpe quy năm: tỷ số kỳ vọng trên độ lệch chuẩn"
                    className="cursor-pointer hover:text-[var(--text-primary)]"
                  >
                    Sharpe
                  </button>
                </th>
                <th
                  className="py-2 px-2 text-right font-bold"
                  title="Độ sụt giảm cực đại từ đỉnh xuống đáy (Maximum Drawdown)"
                >
                  MaxDD
                </th>
                <th className="py-2 px-2 text-right font-bold">
                  <button
                    type="button"
                    onClick={() => handleSort('spa_vs_bh_pvalue', true)}
                    title="Hansen SPA p-value: xác suất mô hình vượt chuẩn cơ sở chỉ do ngẫu nhiên (p < 0.10 bác bỏ H0)"
                    className="cursor-pointer hover:text-[var(--text-primary)]"
                  >
                    SPA p
                  </button>
                </th>
                <th
                  className="py-2 px-2 text-right font-bold"
                  title="Model Confidence Set 90%: nằm trong nhóm mô hình tốt nhất không bị loại"
                >
                  MCS 90%
                </th>
                <th className="py-2 px-2 text-right font-bold">
                  <button
                    type="button"
                    onClick={() => handleSort('fdr_q_value', true)}
                    title="Storey FDR q-value: tỷ lệ dương tính giả khi kiểm tra đồng thời 65 mô hình (< 0.10 là đạt)"
                    className="cursor-pointer hover:text-[var(--text-primary)]"
                  >
                    FDR q
                  </button>
                </th>
                <th className="py-2 px-2 text-right font-bold">
                  <button
                    type="button"
                    onClick={() => handleSort('cscv_pbo', true)}
                    title="CSCV PBO: xác suất mô hình bị khớp quá mức với dữ liệu quá khứ (< 50% là đạt)"
                    className="cursor-pointer hover:text-[var(--text-primary)]"
                  >
                    PBO
                  </button>
                </th>
                <th className="py-2 px-2 text-center font-bold">Kết Luận</th>
                <th className="py-2 px-2 text-center font-bold">Tác Vụ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-hairline)]">
              {filteredRows.map((row) => {
                const badge = getVerdictStyle(row.verdict_badge)
                const hasMeta = modelsById.has(row.model_id)
                return (
                  <tr
                    key={`${row.model_id}-${row.regime}`}
                    className="h-[38px] hover:bg-[var(--bg-hover)] transition-colors"
                  >
                    <td className="py-1.5 px-3 text-left max-w-[260px]">
                      <div className="flex items-center gap-1.5">
                        <span className="px-1 py-0.2 text-[9px] font-mono font-bold rounded-[2px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[var(--accent-tangerine)] shrink-0">
                          {row.school_code}
                        </span>
                        <span className="font-semibold text-[var(--text-primary)] truncate" title={row.name_vi}>
                          {row.name_vi}
                        </span>
                      </div>
                      <div className="text-[10px] font-mono text-[var(--text-muted)] truncate">
                        {row.model_id}
                      </div>
                    </td>

                    <td className="py-1.5 px-2 text-center whitespace-nowrap">
                      {row.last_signal > 0 ? (
                        <span className="px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] bg-emerald-500/12 text-emerald-700 dark:text-[var(--bull-mint)]">
                          +1 (Tăng)
                        </span>
                      ) : row.last_signal < 0 ? (
                        <span className="px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] bg-rose-500/12 text-rose-700 dark:text-[var(--bear-coral)]">
                          -1 (Giảm)
                        </span>
                      ) : (
                        <span className="px-1.5 py-0.5 text-[10px] font-mono rounded-[2px] bg-slate-500/10 text-[var(--text-muted)]">
                          0 (Trung tính)
                        </span>
                      )}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-primary)]">
                      {row.n_trades}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-primary)]">
                      {formatPct(row.win_rate)}
                    </td>

                    <td
                      className={`py-1.5 px-2 text-right font-mono-tabular font-semibold ${
                        row.expectancy_bps > 0
                          ? 'text-emerald-700 dark:text-[var(--bull-mint)]'
                          : row.expectancy_bps < 0
                          ? 'text-rose-700 dark:text-[var(--bear-coral)]'
                          : 'text-[var(--text-muted)]'
                      }`}
                    >
                      {formatSignedBps(row.expectancy_bps)}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-primary)]">
                      {row.sharpe_annualized.toFixed(2)}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-muted)]">
                      {formatPct(row.max_drawdown)}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-primary)]">
                      {formatPValue(row.spa_vs_bh_pvalue)}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular">
                      {row.in_mcs_90 ? (
                        <span className="inline-flex items-center gap-0.5 text-emerald-700 dark:text-[var(--bull-mint)] font-bold">
                          <Check className="w-3 h-3" />
                          {formatPValue(row.mcs_pvalue)}
                        </span>
                      ) : (
                        <span className="text-[var(--text-muted)]">{formatPValue(row.mcs_pvalue)}</span>
                      )}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-primary)]">
                      {formatPValue(row.fdr_q_value)}
                    </td>

                    <td className="py-1.5 px-2 text-right font-mono-tabular text-[var(--text-primary)]">
                      {formatPct(row.cscv_pbo, 0)}
                    </td>

                    <td className="py-1.5 px-2 text-center whitespace-nowrap">
                      <span className={`px-1.5 py-0.5 text-[10px] font-mono font-bold rounded-[2px] ${badge.className}`}>
                        {badge.shortVi}
                      </span>
                    </td>

                    <td className="py-1.5 px-2 text-center whitespace-nowrap">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          disabled={!hasMeta}
                          onClick={() => onInspectModel(row.model_id, row)}
                          title="Xem công thức hộp trắng & cạm bẫy"
                          aria-label={`Chi tiết ${row.model_id}`}
                          className="p-1 rounded-[2px] border border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)] hover:text-[var(--accent-tangerine)] transition cursor-pointer disabled:opacity-40"
                        >
                          <Info className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onSendToCompare(row.model_id)}
                          title="Nạp vào So Sánh Diebold-Mariano"
                          aria-label={`So sánh ${row.model_id}`}
                          className="p-1 rounded-[2px] border border-[var(--border-hairline)] hover:border-sky-500 hover:text-sky-600 transition cursor-pointer"
                        >
                          <GitCompare className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
