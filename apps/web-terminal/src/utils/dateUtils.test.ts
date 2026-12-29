import { describe, it, expect } from 'vitest'
import { parsePublishDate, formatPublishDate, formatDateOnly, formatFullDateTime, formatFilingPeriodLabel } from './dateUtils'

describe('dateUtils - Chuẩn hóa mốc thời gian xuất bản tin tức', () => {
  it('định dạng chính xác mốc thời gian có offset +07:00', () => {
    const raw = '2026-10-07T15:05:26+07:00'
    expect(formatPublishDate(raw)).toBe('07/10/2026 15:05')
    expect(formatDateOnly(raw)).toBe('07/10/2026')
    expect(formatFullDateTime(raw)).toContain('15:05:26 ngày 07/10/2026')
  })

  it('chuyển đổi chuẩn xác chuỗi UTC có đuôi Z sang múi giờ Việt Nam (+07:00), triệt tiêu lỗi lệch ngày', () => {
    // 22:41 ngày 06/10 UTC tương đương 05:41 ngày 07/10 giờ Việt Nam
    const rawUtc = '2026-10-06T22:41:00Z'
    expect(formatPublishDate(rawUtc)).toBe('07/10/2026 05:41')
    expect(formatDateOnly(rawUtc)).toBe('07/10/2026')
  })

  it('xử lý an toàn chuỗi không có múi giờ "YYYY-MM-DD HH:mm:ss"', () => {
    const rawLocal = '2026-10-07 19:39:00'
    expect(formatPublishDate(rawLocal)).toBe('07/10/2026 19:39')
    expect(formatDateOnly(rawLocal)).toBe('07/10/2026')
  })

  it('xử lý chuỗi rỗng hoặc null một cách an toàn mà không bị crash', () => {
    expect(formatPublishDate(null)).toBe('-')
    expect(formatPublishDate('')).toBe('-')
    expect(formatPublishDate(undefined)).toBe('-')
    expect(parsePublishDate('invalid-date')).toBeNull()
  })

  it('formatFilingPeriodLabel không lặp năm khi period đã chứa năm', () => {
    expect(formatFilingPeriodLabel('Q3/2026', 2026)).toBe('Q3/2026')
    expect(formatFilingPeriodLabel('Năm (2026)', 2026)).toBe('Năm (2026)')
    expect(formatFilingPeriodLabel('Q3', 2026)).toBe('Q3 (2026)')
    expect(formatFilingPeriodLabel('', 2026)).toBe('2026')
    expect(formatFilingPeriodLabel('', null)).toBe('—')
  })
})
