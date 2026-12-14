import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { useDebounce } from '../useDebounce'

describe('useDebounce Hook', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('returns initial value immediately', () => {
    const { result } = renderHook(() => useDebounce('initial', 300))
    expect(result.current).toBe('initial')
  })

  it('updates value after delay using deterministic timers', () => {
    const { result, rerender } = renderHook(
      ({ val, delay }) => useDebounce(val, delay),
      { initialProps: { val: 'first', delay: 100 } }
    )

    expect(result.current).toBe('first')

    rerender({ val: 'second', delay: 100 })
    expect(result.current).toBe('first')

    act(() => {
      vi.advanceTimersByTime(150)
    })

    expect(result.current).toBe('second')
  })
})
