import React, { useMemo, useState } from 'react'
import { ShieldCheck, GitFork, ExternalLink } from 'lucide-react'
import type { KgCrossBridgeItem, KgTctdComplianceItem } from '../../api'

interface TctdComplianceTableProps {
  complianceRows: KgTctdComplianceItem[]
  crossBankBridges: KgCrossBridgeItem[]
  onSelectEntity: (nodeId: string) => void
}

function getComplianceBadge(level: string): { label: string; cls: string; tip: string } {
  switch (level) {
    case 'BREACH_REVIEW':
      return {
        label: 'Cần rà soát vượt trần',
        cls: 'bg-rose-500/15 border-rose-500/40 text-rose-700 dark:text-[var(--bear-coral)]',
        tip: 'Vượt ngưỡng sở hữu 5% cá nhân / 10% tổ chức / 15% nhóm liên quan theo Luật Các TCTD 2024',
      }
    case 'BREACH_EXEMPT_STATE':
      return {
        label: 'Nhà nước / Chiến lược (Miễn trừ)',
        cls: 'bg-sky-500/15 border-sky-500/40 text-sky-700 dark:text-sky-300',
        tip: 'Tỷ lệ sở hữu lịch sử của Nhà nước hoặc đối tác chiến lược được Chính phủ/NHNN phê duyệt trước 01/07/2024',
      }
    case 'WARNING_NEAR_LIMIT':
      return {
        label: 'Cận ngưỡng trần',
        cls: 'bg-amber-500/15 border-amber-500/40 text-amber-800 dark:text-[var(--warn-amber)]',
        tip: 'Tỷ lệ sở hữu tiệm cận (>=90%) trần Luật Các TCTD 2024',
      }
    default:
      return {
        label: 'Công bố >= 1%',
        cls: 'bg-emerald-500/15 border-emerald-500/35 text-emerald-700 dark:text-[var(--bull-mint)]',
        tip: 'Thực hiện công bố minh bạch thông tin cổ đông từ 1% trở lên theo Khoản 2 Điều 49',
      }
  }
}

export const TctdComplianceTable: React.FC<TctdComplianceTableProps> = ({
  complianceRows,
  crossBankBridges,
  onSelectEntity,
}) => {
  const [activeSubTab, setActiveSubTab] = useState<'tctd' | 'bridges'>('tctd')
  const [alertFilter, setAlertFilter] = useState<string>('ALL')

  const filteredCompliance = useMemo(() => {
    if (alertFilter === 'ALL') return complianceRows
    return complianceRows.filter((r) => r.alert_level === alertFilter)
  }, [complianceRows, alertFilter])

  return (
    <section
      aria-label="Bảng giám sát Luật TCTD 2024 và cầu nối đa ngân hàng"
      className="workstation-pane rounded-[4px] overflow-hidden"
    >
      {/* Header & Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)]">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveSubTab('tctd')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-mono font-semibold cursor-pointer transition ${
              activeSubTab === 'tctd'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11]'
                : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border border-[var(--border-hairline)]'
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>Cảnh báo sở hữu (Luật TCTD 2024)</span>
            <span className="font-mono-tabular opacity-85">({complianceRows.length})</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveSubTab('bridges')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[3px] text-xs font-mono font-semibold cursor-pointer transition ${
              activeSubTab === 'bridges'
                ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11]'
                : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border border-[var(--border-hairline)]'
            }`}
          >
            <GitFork className="w-3.5 h-3.5" />
            <span>Thực thể liên thông đa ngân hàng</span>
            <span className="font-mono-tabular opacity-85">({crossBankBridges.length})</span>
          </button>
        </div>

        {activeSubTab === 'tctd' && (
          <select
            aria-label="Lọc mức độ cảnh báo TCTD 2024"
            value={alertFilter}
            onChange={(e) => setAlertFilter(e.target.value)}
            className="px-2.5 py-1 rounded-[3px] bg-[var(--bg-surface)] border border-[var(--border-hairline)] text-xs font-mono text-[var(--text-primary)]"
          >
            <option value="ALL">Tất cả trạng thái</option>
            <option value="BREACH_REVIEW">Cần rà soát vượt trần</option>
            <option value="WARNING_NEAR_LIMIT">Cận ngưỡng trần</option>
            <option value="BREACH_EXEMPT_STATE">Nhà nước / Chiến lược</option>
            <option value="DISCLOSURE_1PCT">Công bố &gt;= 1%</option>
          </select>
        )}
      </div>

      {/* Tables enforcing Data Table 3-Alignment Law */}
      <div className="overflow-x-auto max-h-[360px] overflow-y-auto">
        {activeSubTab === 'tctd' ? (
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 z-10 bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)] text-[11px] font-mono uppercase text-[var(--text-muted)]">
              <tr>
                <th className="text-left px-3 py-2">Ngân hàng / Cổ đông</th>
                <th className="text-left px-3 py-2">Loại thực thể</th>
                <th className="text-right px-3 py-2">Trực tiếp (%)</th>
                <th className="text-right px-3 py-2">Liên quan (%)</th>
                <th className="text-right px-3 py-2">Tổng nhóm (%)</th>
                <th className="text-center px-3 py-2">Trạng thái Luật TCTD 2024</th>
                <th className="text-center px-3 py-2">Nguồn</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-hairline)]">
              {filteredCompliance.slice(0, 120).map((row, idx) => {
                const badge = getComplianceBadge(row.alert_level)
                return (
                  <tr
                    key={`${row.symbol}-${row.shareholder_node_id}-${idx}`}
                    onClick={() => row.shareholder_node_id && onSelectEntity(row.shareholder_node_id)}
                    className="hover:bg-[var(--bg-hover)] cursor-pointer transition-colors h-10"
                  >
                    <td className="text-left px-3 py-2">
                      <span className="font-mono font-bold text-[var(--accent-tangerine)] mr-1.5">
                        {row.symbol}
                      </span>
                      <span className="text-[var(--text-primary)] font-medium">
                        {row.shareholder_name}
                      </span>
                    </td>
                    <td className="text-left px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                      {row.entity_type} • Trần {row.threshold_applied}
                    </td>
                    <td className="text-right px-3 py-2 font-mono font-mono-tabular text-[var(--text-primary)]">
                      {row.pct_direct != null ? `${row.pct_direct.toFixed(2)}%` : '—'}
                    </td>
                    <td className="text-right px-3 py-2 font-mono font-mono-tabular text-[var(--text-secondary)]">
                      {row.pct_related != null ? `${row.pct_related.toFixed(2)}%` : '—'}
                    </td>
                    <td className="text-right px-3 py-2 font-mono font-mono-tabular font-bold text-[var(--text-primary)]">
                      {row.pct_total_group != null ? `${row.pct_total_group.toFixed(2)}%` : '—'}
                    </td>
                    <td className="text-center px-3 py-2">
                      <span
                        title={badge.tip}
                        className={`inline-block px-2 py-0.5 rounded-[3px] border text-[10px] font-mono font-semibold ${badge.cls}`}
                      >
                        {badge.label}
                      </span>
                    </td>
                    <td className="text-center px-3 py-2" onClick={(e) => e.stopPropagation()}>
                      {row.source_url && /^https?:\/\//i.test(row.source_url) ? (
                        <a
                          href={row.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          aria-label={`Mở nguồn dữ liệu của ${row.shareholder_name}`}
                          className="inline-flex items-center justify-center text-[var(--accent-tangerine)] hover:opacity-80"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      ) : (
                        <span className="text-[var(--text-muted)]">—</span>
                      )}
                    </td>
                  </tr>
                )
              })}
              {filteredCompliance.length === 0 && (
                <tr>
                  <td colSpan={7} className="text-center py-6 text-xs text-[var(--text-muted)] font-mono">
                    Không có bản ghi công bố cổ đông phù hợp bộ lọc hiện tại.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        ) : (
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 z-10 bg-[var(--bg-surface-subtle)] border-b border-[var(--border-hairline)] text-[11px] font-mono uppercase text-[var(--text-muted)]">
              <tr>
                <th className="text-left px-3 py-2">Thực thể cầu nối</th>
                <th className="text-left px-3 py-2">Danh sách ngân hàng liên thông</th>
                <th className="text-right px-3 py-2">Số NH</th>
                <th className="text-right px-3 py-2">Tổng % cộng dồn</th>
                <th className="text-right px-3 py-2">Điểm cầu nối</th>
                <th className="text-center px-3 py-2">Độ tin cậy đối chiếu</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-hairline)]">
              {crossBankBridges.map((b) => {
                let bankList = b.banks_json
                try {
                  const parsed = JSON.parse(b.banks_json)
                  if (Array.isArray(parsed)) bankList = parsed.join(', ')
                } catch {
                  // raw string fallback
                }
                return (
                  <tr
                    key={b.entity_node_id}
                    onClick={() => onSelectEntity(b.entity_node_id)}
                    className="hover:bg-[var(--bg-hover)] cursor-pointer transition-colors h-10"
                  >
                    <td className="text-left px-3 py-2 font-medium text-[var(--text-primary)]">
                      {b.display_name}
                    </td>
                    <td className="text-left px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                      {bankList}
                    </td>
                    <td className="text-right px-3 py-2 font-mono font-mono-tabular font-bold text-[var(--accent-tangerine)]">
                      {b.banks_count}
                    </td>
                    <td className="text-right px-3 py-2 font-mono font-mono-tabular text-[var(--text-primary)]">
                      {b.total_reported_pct_sum > 0 ? `${b.total_reported_pct_sum.toFixed(2)}%` : '—'}
                    </td>
                    <td className="text-right px-3 py-2 font-mono font-mono-tabular text-[var(--text-secondary)]">
                      {b.betweenness_score.toFixed(2)}
                    </td>
                    <td className="text-center px-3 py-2">
                      <span className="inline-block px-2 py-0.5 rounded-[3px] border border-[var(--border-hairline)] bg-[var(--bg-surface-subtle)] text-[10px] font-mono text-[var(--text-secondary)]">
                        {b.confidence_tier}
                      </span>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  )
}
