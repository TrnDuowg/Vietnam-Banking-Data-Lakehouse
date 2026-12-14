import React, { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { fetchInvestorFlow } from '../api'

interface SymbolInvestorFlowPanelProps {
  symbol: string
}

export const SymbolInvestorFlowPanel: React.FC<SymbolInvestorFlowPanelProps> = ({ symbol }) => {
  const { data, isLoading } = useQuery({
    queryKey: ['investor-flow', symbol],
    queryFn: ({ signal }) => fetchInvestorFlow(symbol, 15, signal),
    enabled: Boolean(symbol),
    staleTime: 180_000,
  })

  const last10 = useMemo(() => (data?.data ?? []).slice(-10), [data])

  const summary = useMemo(() => {
    if (!last10.length) return null
    const foreignNetTy = last10.reduce((s, r) => s + (r.foreign_net_val || 0), 0) / 1e9
    const propNetTy = last10.reduce((s, r) => s + (r.prop_net_val || 0), 0) / 1e9
    const latest = last10[last10.length - 1]
    const maxAbs = Math.max(
      1,
      ...last10.map((r) => Math.max(Math.abs(r.foreign_net_val || 0), Math.abs(r.prop_net_val || 0)) / 1e9)
    )
    return {
      foreignNetTy,
      propNetTy,
      ownershipPct: latest?.foreign_ownership_pct ?? 0,
      roomRemainingM: (latest?.foreign_room_remaining ?? 0) / 1e6,
      maxAbs,
    }
  }, [last10])

  if (isLoading) {
    return (
      <div className="bg-[var(--bg-surface)] border border-[var(--border-hairline)] rounded-[3px] p-3 text-xs text-[var(--text-muted)]">
        Đang tải dòng tiền Khối ngoại &amp; Tự doanh...
      </div>
    )
  }

  if (!summary || last10.length === 0) {
    return (
      <div className="bg-[var(--bg-surface)] border border-[var(--border-hairline)] rounded-[3px] p-3 text-xs text-[var(--text-muted)]">
        Chưa có dữ liệu giao dịch Khối ngoại &amp; Tự doanh cho {symbol}.
      </div>
    )
  }

  return (
    <div className="bg-[var(--bg-surface)] border border-[var(--border-hairline)] rounded-[3px] p-3 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
            Dòng tiền Khối ngoại &amp; Tự doanh (10 phiên)
          </h3>
          <p className="text-[11px] text-[var(--text-muted)]">
            Số liệu cuối phiên EOD từ HOSE/HNX qua CafeF (đơn vị: tỷ VND)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono tabular-nums">
          <span>
            Ngoại ròng 10P:{' '}
            <strong className={summary.foreignNetTy >= 0 ? 'text-[var(--bull-mint)]' : 'text-[var(--bear-coral)]'}>
              {summary.foreignNetTy >= 0 ? '+' : ''}
              {summary.foreignNetTy.toFixed(1)} tỷ
            </strong>
          </span>
          <span>
            Tự doanh 10P:{' '}
            <strong className={summary.propNetTy >= 0 ? 'text-[var(--bull-mint)]' : 'text-[var(--bear-coral)]'}>
              {summary.propNetTy >= 0 ? '+' : ''}
              {summary.propNetTy.toFixed(1)} tỷ
            </strong>
          </span>
          <span>
            Sở hữu NN:{' '}
            <strong className="text-[var(--text-primary)]">{summary.ownershipPct.toFixed(2)}%</strong>
            <span className="text-[var(--text-muted)]"> ({summary.roomRemainingM.toFixed(1)}M room)</span>
          </span>
        </div>
      </div>

      <div className="grid grid-cols-10 gap-1.5 items-end pt-2 border-t border-[var(--border-hairline)]">
        {last10.map((pt) => {
          const fTy = (pt.foreign_net_val || 0) / 1e9
          const pTy = (pt.prop_net_val || 0) / 1e9
          const fH = Math.max(4, Math.round((Math.abs(fTy) / summary.maxAbs) * 40))
          const pH = Math.max(4, Math.round((Math.abs(pTy) / summary.maxAbs) * 40))
          return (
            <div key={pt.trading_date} className="flex flex-col items-center gap-1 text-[10px] font-mono">
              <div className="w-full h-11 flex items-end justify-center gap-0.5">
                <div
                  title={`Ngoại ${pt.trading_date}: ${fTy >= 0 ? '+' : ''}${fTy.toFixed(1)} tỷ`}
                  style={{ height: `${fH}px` }}
                  className={`w-2 rounded-t-[1px] ${fTy >= 0 ? 'bg-[var(--bull-mint)]' : 'bg-[var(--bear-coral)]'}`}
                />
                <div
                  title={`Tự doanh ${pt.trading_date}: ${pTy >= 0 ? '+' : ''}${pTy.toFixed(1)} tỷ`}
                  style={{ height: `${pH}px` }}
                  className={`w-2 rounded-t-[1px] opacity-75 ${pTy >= 0 ? 'bg-sky-500' : 'bg-amber-500'}`}
                />
              </div>
              <span className="text-[9px] text-[var(--text-muted)]">{pt.trading_date.slice(5)}</span>
            </div>
          )
        })}
      </div>
      <div className="flex items-center gap-4 text-[10px] text-[var(--text-muted)]">
        <span className="inline-flex items-center gap-1">
          <span className="w-2 h-2 bg-[var(--bull-mint)] inline-block" /> Ngoại mua /{' '}
          <span className="w-2 h-2 bg-[var(--bear-coral)] inline-block" /> bán ròng
        </span>
        <span className="inline-flex items-center gap-1">
          <span className="w-2 h-2 bg-sky-500 inline-block" /> Tự doanh mua /{' '}
          <span className="w-2 h-2 bg-amber-500 inline-block" /> bán ròng
        </span>
      </div>
    </div>
  )
}
