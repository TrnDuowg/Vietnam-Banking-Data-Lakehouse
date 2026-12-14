import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { OPS_THEME_STORAGE_KEY, ThemeProvider, useTheme } from '../context/ThemeContext'
import { ThemeToggleButton } from '../components/ThemeToggleButton'

function ThemeHarness() {
  const { theme, isDark } = useTheme()
  return (
    <div>
      <span data-testid="theme-value">{theme}</span>
      <span data-testid="is-dark-value">{String(isDark)}</span>
      <ThemeToggleButton />
    </div>
  )
}

describe('ThemeContext & ThemeToggleButton (Kestro Dark/Light)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    document.documentElement.classList.remove('dark')
    document.documentElement.removeAttribute('data-theme')
  })

  afterEach(() => {
    cleanup()
  })

  it('hydrates stored light theme from localStorage and syncs DOM attributes', () => {
    window.localStorage.setItem(OPS_THEME_STORAGE_KEY, 'light')

    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>
    )

    expect(screen.getByTestId('theme-value')).toHaveTextContent('light')
    expect(screen.getByTestId('is-dark-value')).toHaveTextContent('false')
    expect(document.documentElement.classList.contains('dark')).toBe(false)
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
  })

  it('defaults to dark mode and toggles dark <-> light on button click', () => {
    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>
    )

    expect(screen.getByTestId('theme-value')).toHaveTextContent('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

    const toggleBtn = screen.getByRole('button', { name: /Chuyển sang giao diện Sáng/i })
    fireEvent.click(toggleBtn)

    expect(screen.getByTestId('theme-value')).toHaveTextContent('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    expect(window.localStorage.getItem(OPS_THEME_STORAGE_KEY)).toBe('light')

    const toggleBackBtn = screen.getByRole('button', { name: /Chuyển sang giao diện Tối/i })
    fireEvent.click(toggleBackBtn)

    expect(screen.getByTestId('theme-value')).toHaveTextContent('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(window.localStorage.getItem(OPS_THEME_STORAGE_KEY)).toBe('dark')
  })

  it('toggles theme on Ctrl+Shift+L keyboard shortcut', () => {
    render(
      <ThemeProvider>
        <ThemeHarness />
      </ThemeProvider>
    )

    expect(screen.getByTestId('theme-value')).toHaveTextContent('dark')

    fireEvent.keyDown(window, { key: 'L', ctrlKey: true, shiftKey: true })

    expect(screen.getByTestId('theme-value')).toHaveTextContent('light')
    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    expect(window.localStorage.getItem(OPS_THEME_STORAGE_KEY)).toBe('light')
  })
})
