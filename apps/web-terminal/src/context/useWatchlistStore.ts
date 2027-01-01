import { useCallback, useEffect, useState } from 'react'

const WATCHLIST_KEY = 'da2_bank_watchlist_v1'
const NOTES_KEY = 'da2_bank_notes_v1'
const SYNC_EVENT = 'da2-watchlist-sync'

function readStorage<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key)
    if (!raw) return fallback
    return JSON.parse(raw) as T
  } catch {
    return fallback
  }
}

export function useWatchlistStore() {
  const [watchlist, setWatchlist] = useState<string[]>(() =>
    readStorage<string[]>(WATCHLIST_KEY, ['VCB', 'TCB', 'MBB'])
  )
  const [notes, setNotes] = useState<Record<string, string>>(() =>
    readStorage<Record<string, string>>(NOTES_KEY, {})
  )

  useEffect(() => {
    const handler = () => {
      setWatchlist(readStorage<string[]>(WATCHLIST_KEY, ['VCB', 'TCB', 'MBB']))
      setNotes(readStorage<Record<string, string>>(NOTES_KEY, {}))
    }
    window.addEventListener(SYNC_EVENT, handler)
    window.addEventListener('storage', handler)
    return () => {
      window.removeEventListener(SYNC_EVENT, handler)
      window.removeEventListener('storage', handler)
    }
  }, [])

  const persistWatchlist = useCallback((next: string[]) => {
    setWatchlist(next)
    try {
      window.localStorage.setItem(WATCHLIST_KEY, JSON.stringify(next))
      window.dispatchEvent(new CustomEvent(SYNC_EVENT))
    } catch {
      // ignore storage quota errors
    }
  }, [])

  const persistNotes = useCallback((next: Record<string, string>) => {
    setNotes(next)
    try {
      window.localStorage.setItem(NOTES_KEY, JSON.stringify(next))
      window.dispatchEvent(new CustomEvent(SYNC_EVENT))
    } catch {
      // ignore storage quota errors
    }
  }, [])

  const toggleSymbol = useCallback(
    (symbol: string) => {
      const sym = symbol.trim().toUpperCase()
      if (!sym) return
      const current = readStorage<string[]>(WATCHLIST_KEY, ['VCB', 'TCB', 'MBB'])
      const next = current.includes(sym)
        ? current.filter((s) => s !== sym)
        : [...current, sym]
      persistWatchlist(next)
    },
    [persistWatchlist]
  )

  const setNote = useCallback(
    (symbol: string, text: string) => {
      const sym = symbol.trim().toUpperCase()
      if (!sym) return
      const current = readStorage<Record<string, string>>(NOTES_KEY, {})
      const next = { ...current, [sym]: text }
      if (!text.trim()) {
        delete next[sym]
      }
      persistNotes(next)
    },
    [persistNotes]
  )

  const exportJson = useCallback(() => {
    return JSON.stringify({ watchlist, notes, exportedAt: new Date().toISOString() }, null, 2)
  }, [watchlist, notes])

  const importJson = useCallback(
    (raw: string): boolean => {
      if (raw.length > 64 * 1024) return false
      try {
        const parsed = JSON.parse(raw) as unknown
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return false
        const obj = parsed as { watchlist?: unknown; notes?: unknown }
        let updated = false
        if (Array.isArray(obj.watchlist)) {
          const clean = obj.watchlist
            .filter((x): x is string => typeof x === 'string')
            .map((s) => s.trim().toUpperCase())
            .filter((s) => /^[A-Z0-9]{3,10}$/.test(s))
            .slice(0, 50)
          persistWatchlist(Array.from(new Set(clean)))
          updated = true
        }
        if (obj.notes && typeof obj.notes === 'object' && !Array.isArray(obj.notes)) {
          const cleanNotes: Record<string, string> = {}
          for (const [k, v] of Object.entries(obj.notes as Record<string, unknown>).slice(0, 50)) {
            const key = k.trim().toUpperCase()
            if (/^[A-Z0-9]{3,10}$/.test(key) && typeof v === 'string' && v.trim()) {
              cleanNotes[key] = v.slice(0, 2000)
            }
          }
          persistNotes(cleanNotes)
          updated = true
        }
        return updated
      } catch {
        return false
      }
    },
    [persistNotes, persistWatchlist]
  )

  return {
    watchlist,
    notes,
    isWatched: (symbol: string) => watchlist.includes(symbol.trim().toUpperCase()),
    getNote: (symbol: string) => notes[symbol.trim().toUpperCase()] || '',
    toggleSymbol,
    setNote,
    exportJson,
    importJson,
  }
}
