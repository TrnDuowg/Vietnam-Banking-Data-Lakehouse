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
      try {
        const parsed = JSON.parse(raw) as { watchlist?: unknown; notes?: unknown }
        if (Array.isArray(parsed.watchlist)) {
          const clean = parsed.watchlist
            .filter((x): x is string => typeof x === 'string')
            .map((s) => s.trim().toUpperCase())
            .filter(Boolean)
          persistWatchlist(Array.from(new Set(clean)))
        }
        if (parsed.notes && typeof parsed.notes === 'object' && !Array.isArray(parsed.notes)) {
          const cleanNotes: Record<string, string> = {}
          for (const [k, v] of Object.entries(parsed.notes as Record<string, unknown>)) {
            if (typeof v === 'string' && v.trim()) {
              cleanNotes[k.trim().toUpperCase()] = v
            }
          }
          persistNotes(cleanNotes)
        }
        return true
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
