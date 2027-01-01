/**
 * Text processing utilities for Vietnamese banking search & highlighting
 * Zero external dependencies • Client-side unaccented matching
 */

const VIETNAMESE_CHAR_MAP: Record<string, string> = {
  a: '[aAàÀáÁảẢãÃạẠăĂằẰắẮẳẲẵẴặẶâÂầẦấẤẩẨẫẪậẬ]',
  d: '[dDđĐ]',
  e: '[eEèÈéÉẻẺẽẼẹẸêÊềỀếẾểỂễỄệỆ]',
  i: '[iIìÌíÍỉỈĩĨịỊ]',
  o: '[oOòÒóÓỏỎõÕọỌôÔồỒốỐổỔỗỖộỘơƠờỜớỚởỞỡỠợỢ]',
  u: '[uUùÙúÚủỦũŨụỤưƯừỪứỨửỬữỮựỰ]',
  y: '[yYỳỲýÝỷỶỹỸỵỴ]',
}

/**
 * Chuyển đổi chuỗi tiếng Việt có dấu sang không dấu
 */
export function removeVietnameseTones(str: string): string {
  if (!str) return ''
  return str
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[đĐ]/g, (m) => (m === 'đ' ? 'd' : 'D'))
}

/**
 * Xây dựng biểu thức chính quy matching từ khóa tiếng Việt không dấu và có dấu
 */
export function buildVietnameseRegex(query: string): RegExp | null {
  const clean = query.trim()
  if (!clean) return null

  // Escape special regex characters
  const escaped = clean.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const unaccented = removeVietnameseTones(escaped)

  let pattern = ''
  for (const ch of unaccented) {
    const lower = ch.toLowerCase()
    if (VIETNAMESE_CHAR_MAP[lower]) {
      pattern += VIETNAMESE_CHAR_MAP[lower]
    } else {
      pattern += ch
    }
  }

  try {
    return new RegExp(pattern, 'gi')
  } catch {
    return null
  }
}

/**
 * Kiểm tra target có chứa query tiếng Việt hay không (hỗ trợ cả có dấu và không dấu)
 */
export function matchesVietnameseSearch(target: string, query: string): boolean {
  if (!query || !query.trim()) return true
  if (!target) return false

  const cleanQ = query.trim().toLowerCase()
  const cleanTarget = target.toLowerCase()
  if (cleanTarget.includes(cleanQ)) return true

  const unaccentedTarget = removeVietnameseTones(cleanTarget)
  const unaccentedQuery = removeVietnameseTones(cleanQ)
  if (unaccentedTarget.includes(unaccentedQuery)) return true

  const regex = buildVietnameseRegex(query)
  return regex ? regex.test(target) : false
}

export interface HighlightChunk {
  text: string
  isMatch: boolean
}

/**
 * Tách văn bản thành các đoạn khớp và không khớp để hiển thị highlight trên giao diện
 */
export function highlightMatches(text: string, query: string): HighlightChunk[] {
  if (!text) return []
  if (!query || !query.trim()) return [{ text, isMatch: false }]

  const regex = buildVietnameseRegex(query)
  if (!regex) return [{ text, isMatch: false }]

  const chunks: HighlightChunk[] = []
  let lastIndex = 0
  let match: RegExpExecArray | null

  // Reset regex state
  regex.lastIndex = 0

  while ((match = regex.exec(text)) !== null) {
    // Đoạn trước match
    if (match.index > lastIndex) {
      chunks.push({
        text: text.slice(lastIndex, match.index),
        isMatch: false,
      })
    }

    // Đoạn match
    chunks.push({
      text: match[0],
      isMatch: true,
    })

    lastIndex = match.index + match[0].length

    // Tránh vòng lặp vô hạn nếu match độ dài 0
    if (match[0].length === 0) {
      regex.lastIndex++
    }
  }

  // Đoạn còn lại sau match cuối cùng
  if (lastIndex < text.length) {
    chunks.push({
      text: text.slice(lastIndex),
      isMatch: false,
    })
  }

  return chunks.length > 0 ? chunks : [{ text, isMatch: false }]
}

const HTML_ESCAPE_MAP: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

/**
 * Escapes untrusted text before interpolation into HTML tooltip formatters.
 */
export function escapeHtml(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch] ?? ch)
}
