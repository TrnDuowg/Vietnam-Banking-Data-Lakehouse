import { describe, it, expect } from 'vitest'
import {
  removeVietnameseTones,
  matchesVietnameseSearch,
  highlightMatches,
  escapeHtml,
} from './textUtils'

describe('textUtils - Vietnamese Search & Normalization', () => {
  describe('removeVietnameseTones', () => {
    it('normalizes common accented Vietnamese characters to ASCII', () => {
      expect(removeVietnameseTones('Ngân hàng Quân đội')).toBe('Ngan hang Quan doi')
      expect(removeVietnameseTones('Lãi suất huy động')).toBe('Lai suat huy dong')
      expect(removeVietnameseTones('Nợ xấu & Trích lập dự phòng')).toBe('No xau & Trich lap du phong')
      expect(removeVietnameseTones('Đầu tư tài chính')).toBe('Dau tu tai chinh')
      expect(removeVietnameseTones('Á Châu (ACB)')).toBe('A Chau (ACB)')
    })

    it('handles empty and whitespace strings gracefully', () => {
      expect(removeVietnameseTones('')).toBe('')
      expect(removeVietnameseTones('   ')).toBe('   ')
    })
  })

  describe('matchesVietnameseSearch', () => {
    it('matches unaccented query against accented target', () => {
      expect(matchesVietnameseSearch('Ngân hàng Quân đội', 'quan doi')).toBe(true)
      expect(matchesVietnameseSearch('Ngoại thương Việt Nam', 'ngoai thuong')).toBe(true)
      expect(matchesVietnameseSearch('Kỹ thương Việt Nam', 'ky thuong')).toBe(true)
      expect(matchesVietnameseSearch('Á Châu', 'a chau')).toBe(true)
    })

    it('matches accented query against accented target', () => {
      expect(matchesVietnameseSearch('Ngân hàng Quân đội', 'Quân đội')).toBe(true)
      expect(matchesVietnameseSearch('Lãi suất vay', 'Lãi')).toBe(true)
    })

    it('returns false when no match exists', () => {
      expect(matchesVietnameseSearch('Vietcombank', 'techcom')).toBe(false)
      expect(matchesVietnameseSearch('ACB', 'MBB')).toBe(false)
    })

    it('returns true when query is empty', () => {
      expect(matchesVietnameseSearch('Techcombank', '')).toBe(true)
      expect(matchesVietnameseSearch('Techcombank', '   ')).toBe(true)
    })
  })

  describe('highlightMatches', () => {
    it('splits text into matching and non-matching tokens', () => {
      const parts = highlightMatches('Ngân hàng Quân đội', 'Quân')
      expect(parts).toEqual([
        { text: 'Ngân hàng ', isMatch: false },
        { text: 'Quân', isMatch: true },
        { text: ' đội', isMatch: false },
      ])
    })

    it('supports unaccented query highlighting accented text', () => {
      const parts = highlightMatches('Lãi suất vay', 'lai suat')
      expect(parts).toEqual([
        { text: 'Lãi suất', isMatch: true },
        { text: ' vay', isMatch: false },
      ])
    })

    it('returns single non-matching token when query is empty or not found', () => {
      expect(highlightMatches('Ngân hàng Á Châu', '')).toEqual([
        { text: 'Ngân hàng Á Châu', isMatch: false },
      ])
      expect(highlightMatches('Ngân hàng Á Châu', 'VCB')).toEqual([
        { text: 'Ngân hàng Á Châu', isMatch: false },
      ])
    })
  })

  describe('escapeHtml', () => {
    it('escapes HTML special characters and nullish values', () => {
      expect(escapeHtml('<script>alert("x\'&y")</script>')).toBe(
        '&lt;script&gt;alert(&quot;x&#39;&amp;y&quot;)&lt;/script&gt;',
      )
      expect(escapeHtml(null)).toBe('')
      expect(escapeHtml(undefined)).toBe('')
      expect(escapeHtml(123.45)).toBe('123.45')
    })
  })
})
