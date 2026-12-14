import React, { createContext, useContext, useEffect, useState, useCallback } from 'react'

export type OpsTheme = 'dark' | 'light'

export const OPS_THEME_STORAGE_KEY = 'da2_ops_console_theme'

interface ThemeContextValue {
  theme: OpsTheme
  isDark: boolean
  setTheme: (next: OpsTheme) => void
  toggleTheme: (origin?: { x: number; y: number }) => void
}

const ThemeContext = createContext<ThemeContextValue | null>(null)

function readInitialTheme(): OpsTheme {
  if (typeof window === 'undefined') return 'dark'
  try {
    const saved = window.localStorage.getItem(OPS_THEME_STORAGE_KEY)
    if (saved === 'light' || saved === 'dark') return saved
    if (typeof window.matchMedia === 'function') {
      return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
    }
  } catch {
    // Ignore storage access restriction
  }
  return 'dark'
}

function applyThemeToDom(next: OpsTheme): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  root.classList.toggle('dark', next === 'dark')
  root.setAttribute('data-theme', next)
}

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setThemeState] = useState<OpsTheme>(readInitialTheme)

  useEffect(() => {
    applyThemeToDom(theme)
    try {
      window.localStorage.setItem(OPS_THEME_STORAGE_KEY, theme)
    } catch {
      // Ignore storage access restriction
    }
  }, [theme])

  const setTheme = useCallback((next: OpsTheme) => {
    setThemeState(next)
  }, [])

  const toggleTheme = useCallback(
    (origin?: { x: number; y: number }) => {
      const next: OpsTheme = theme === 'dark' ? 'light' : 'dark'
      const prefersReduced =
        typeof window !== 'undefined' &&
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches

      const docWithTransition = document as Document & {
        startViewTransition?: (cb: () => void) => { ready: Promise<void> }
      }

      if (prefersReduced || typeof docWithTransition.startViewTransition !== 'function') {
        setThemeState(next)
        return
      }

      const x = origin?.x ?? window.innerWidth - 48
      const y = origin?.y ?? 32
      const maxRadius = Math.hypot(
        Math.max(x, window.innerWidth - x),
        Math.max(y, window.innerHeight - y)
      )

      const transition = docWithTransition.startViewTransition(() => {
        applyThemeToDom(next)
        setThemeState(next)
      })

      transition.ready
        .then(() => {
          if (typeof document.documentElement.animate === 'function') {
            document.documentElement.animate(
              {
                clipPath: [
                  `circle(0px at ${x}px ${y}px)`,
                  `circle(${maxRadius}px at ${x}px ${y}px)`,
                ],
              },
              {
                duration: 450,
                easing: 'cubic-bezier(0.65, 0, 0.35, 1)',
                pseudoElement: '::view-transition-new(root)',
              }
            )
          }
        })
        .catch(() => {
          // Safe noop if view transition aborted
        })
    },
    [theme]
  )

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'l') {
        e.preventDefault()
        toggleTheme()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [toggleTheme])

  return (
    <ThemeContext.Provider value={{ theme, isDark: theme === 'dark', setTheme, toggleTheme }}>
      {children}
    </ThemeContext.Provider>
  )
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) {
    throw new Error('useTheme must be used inside ThemeProvider')
  }
  return ctx
}
