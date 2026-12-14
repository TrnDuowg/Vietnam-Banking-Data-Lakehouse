import React from 'react'
import { Moon, Sun } from 'lucide-react'
import { useTheme } from '../context/ThemeContext'

export const ThemeToggleButton: React.FC = () => {
  const { isDark, toggleTheme } = useTheme()

  const handleClick = (e: React.MouseEvent<HTMLButtonElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    toggleTheme({
      x: rect.left + rect.width / 2,
      y: rect.top + rect.height / 2,
    })
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      aria-label={isDark ? 'Chuyển sang giao diện Sáng (Sand Paper Light)' : 'Chuyển sang giao diện Tối (Obsidian Dark)'}
      title="Đổi giao diện Sáng / Tối (Ctrl+Shift+L)"
      className="ops-btn inline-flex items-center gap-1.5 px-2.5 py-1.5 bg-[var(--bg-elevated)] hover:bg-[var(--bg-subtle)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] text-xs font-mono cursor-pointer"
    >
      {isDark ? (
        <>
          <Sun className="w-3.5 h-3.5 text-amber-400" aria-hidden="true" />
          <span className="hidden xl:inline">Light</span>
        </>
      ) : (
        <>
          <Moon className="w-3.5 h-3.5 text-indigo-700" aria-hidden="true" />
          <span className="hidden xl:inline">Dark</span>
        </>
      )}
    </button>
  )
}
