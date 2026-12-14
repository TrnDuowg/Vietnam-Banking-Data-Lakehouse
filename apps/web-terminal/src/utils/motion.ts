/**
 * @spec dac-ta-ky-thuat/SPEC_17_INSTITUTIONAL_BI_TERMINAL_UX_AND_MOTION_SPEC.md
 * Hardware-accelerated motion & prefers-reduced-motion runtime guards.
 */

export function prefersReducedMotion(): boolean {
  try {
    if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
      const mql = window.matchMedia('(prefers-reduced-motion: reduce)')
      return Boolean(mql && mql.matches)
    }
  } catch {
    // Safe fallback for JSDOM / restricted runtimes
  }
  return false
}

export function safeScrollBehavior(instant = false): ScrollBehavior {
  return instant || prefersReducedMotion() ? 'auto' : 'smooth'
}

export function safeScrollIntoView(
  element: Element | null | undefined,
  options?: ScrollIntoViewOptions
): void {
  if (!element || typeof element.scrollIntoView !== 'function') return
  element.scrollIntoView({
    ...options,
    behavior: safeScrollBehavior(options?.behavior === 'auto'),
  })
}
