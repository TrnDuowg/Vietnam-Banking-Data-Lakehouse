import React, { useRef, useState } from 'react'
import { Download, Star, Upload } from 'lucide-react'
import { useWatchlistStore } from '../context/useWatchlistStore'

interface WatchlistBarProps {
  onlyWatchlist: boolean
  onToggleOnlyWatchlist: () => void
  onSelectSymbol?: (symbol: string) => void
}

export const WatchlistBar: React.FC<WatchlistBarProps> = ({
  onlyWatchlist,
  onToggleOnlyWatchlist,
  onSelectSymbol,
}) => {
  const { watchlist, exportJson, importJson } = useWatchlistStore()
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [importStatus, setImportStatus] = useState<string | null>(null)

  const handleExport = () => {
    const blob = new Blob([exportJson()], { type: 'application/json;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'da2_watchlist_notes.json'
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    if (file.size > 64 * 1024) {
      setImportStatus('File JSON quá lớn (> 64 KB)')
      setTimeout(() => setImportStatus(null), 2500)
      e.target.value = ''
      return
    }
    const text = await file.text()
    const ok = importJson(text)
    setImportStatus(ok ? 'Đã nhập Watchlist' : 'File JSON không hợp lệ')
    setTimeout(() => setImportStatus(null), 2500)
    e.target.value = ''
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 bg-[var(--bg-surface)] border border-[var(--border-hairline)] rounded-[8px] text-[11px]">
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          aria-pressed={onlyWatchlist}
          onClick={onToggleOnlyWatchlist}
          className={`inline-flex items-center gap-1 px-2 py-1 rounded-[8px] font-semibold border cursor-pointer transition ${
            onlyWatchlist
              ? 'bg-[var(--accent-tangerine)] text-white dark:text-[#090d11] border-transparent'
              : 'bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] border-[var(--border-hairline)] hover:text-[var(--text-primary)]'
          }`}
        >
          <Star className={`w-3 h-3 ${onlyWatchlist ? 'fill-current' : ''}`} aria-hidden="true" />
          Chỉ xem Watchlist ({watchlist.length})
        </button>

        {watchlist.slice(0, 8).map((sym) => (
          <button
            key={sym}
            type="button"
            onClick={() => onSelectSymbol?.(sym)}
            className="px-1.5 py-0.5 rounded-[6px] font-mono font-semibold bg-[var(--bg-surface-subtle)] text-[var(--text-primary)] border border-[var(--border-hairline)] hover:border-[var(--accent-tangerine)] cursor-pointer"
          >
            {sym}
          </button>
        ))}
        {watchlist.length > 8 && (
          <span className="text-[10px] text-[var(--text-muted)] font-mono">+{watchlist.length - 8}</span>
        )}
      </div>

      <div className="flex items-center gap-1.5">
        {importStatus && (
          <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-medium">
            {importStatus}
          </span>
        )}
        <button
          type="button"
          onClick={handleExport}
          title="Xuất danh sách theo dõi & ghi chú ra JSON"
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] border border-[var(--border-hairline)] cursor-pointer"
        >
          <Download className="w-3 h-3" aria-hidden="true" />
          Xuất JSON
        </button>
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          title="Nhập lại danh sách theo dõi từ file JSON"
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-[var(--bg-surface-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] border border-[var(--border-hairline)] cursor-pointer"
        >
          <Upload className="w-3 h-3" aria-hidden="true" />
          Nhập JSON
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept="application/json,.json"
          onChange={handleImportFile}
          className="hidden"
          aria-label="Nhập file JSON Watchlist"
        />
      </div>
    </div>
  )
}
