import React, { useState, useEffect } from 'react'
import { useSectorPulse } from '../queries/useMarketData'

function formatVietnamTime(): string {
  return new Date().toLocaleTimeString('vi-VN', {
    hour12: false,
    timeZone: 'Asia/Ho_Chi_Minh',
  })
}

export const SystemTelemetry: React.FC = () => {
  const { data: pulse, isFetching, isError } = useSectorPulse()
  const [timeStr, setTimeStr] = useState<string>(() => formatVietnamTime())

  useEffect(() => {
    const timer = setInterval(() => {
      setTimeStr(formatVietnamTime())
    }, 1000)
    return () => clearInterval(timer)
  }, [])

  const statusText = isError
    ? 'LAKEHOUSE: OFFLINE'
    : isFetching
    ? 'LAKEHOUSE: SYNCING'
    : 'LAKEHOUSE: SYNCED'

  const dotClass = isError
    ? 'bg-[var(--bear-coral)]'
    : isFetching
    ? 'bg-[var(--accent-gold)] kestro-breathe'
    : 'bg-[var(--bull-mint)] kestro-breathe'

  const rawPeriod = pulse?.market_period?.trim()
  const eodLabel = rawPeriod
    ? rawPeriod.toUpperCase().startsWith('EOD')
      ? rawPeriod
      : `EOD ${rawPeriod}`
    : 'EOD —'

  return (
    <div
      role="status"
      aria-label={`Trạng thái hệ thống Lakehouse (${statusText}, ${eodLabel}) và đồng hồ kỹ thuật số UTC+7`}
      className="hidden xl:flex items-center gap-1.5 px-2.5 py-1 rounded-[8px] bg-[var(--bg-surface-subtle)] border border-[var(--border-hairline)] text-[10px] font-mono text-[var(--text-secondary)] shrink-0 select-none whitespace-nowrap"
    >
      <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotClass}`} aria-hidden="true" />
      <span className="font-bold tracking-wider uppercase text-slate-800 dark:text-[var(--text-primary)]">
        <span className="hidden min-[2200px]:inline">LAKEHOUSE: </span>
        {isError ? 'OFFLINE' : isFetching ? 'SYNCING' : 'SYNCED'}
      </span>
      <span className="text-[var(--text-muted)]">•</span>
      <span className="font-mono-tabular text-slate-600 dark:text-[var(--text-secondary)]">
        {eodLabel}
      </span>
      <span className="text-[var(--text-muted)] hidden min-[2200px]:inline">•</span>
      <span className="hidden min-[2200px]:inline font-bold text-emerald-700 dark:text-[var(--bull-mint)]">
        DUCKDB GOLD
      </span>
      <span className="text-[var(--text-muted)]">•</span>
      <span className="font-mono-tabular font-bold text-[var(--accent-tangerine)]">
        {timeStr} <span className="hidden min-[1600px]:inline text-[9px] font-normal text-[var(--text-muted)]">UTC+7</span>
      </span>
    </div>
  )
}
