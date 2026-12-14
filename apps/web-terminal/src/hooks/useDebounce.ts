import { useState, useEffect } from 'react'

/**
 * Custom hook để debounce một giá trị (ví dụ từ khóa tìm kiếm)
 * Giúp giảm tải request API liên tục khi người dùng đang gõ phím
 */
export function useDebounce<T>(value: T, delay: number = 300): T {
  const [debouncedValue, setDebouncedValue] = useState<T>(value)

  useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedValue(value)
    }, delay)

    return () => {
      clearTimeout(handler)
    }
  }, [value, delay])

  return debouncedValue
}
