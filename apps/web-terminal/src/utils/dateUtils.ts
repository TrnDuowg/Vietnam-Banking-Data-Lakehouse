/**
 * Tiện ích chuẩn hóa và định dạng mốc thời gian xuất bản tin tức tài chính.
 *
 * Xử lý chính xác:
 * - Múi giờ Việt Nam (UTC+7 / Asia/Ho_Chi_Minh), triệt tiêu lỗi lệch 1 ngày khi chuỗi có đuôi UTC 'Z'.
 * - Chuẩn hóa định dạng hiển thị báo chí tài chính: DD/MM/YYYY HH:mm.
 */

/**
 * Phân tích chuỗi ngày giờ từ API Lakehouse sang đối tượng Date an toàn.
 */
export function parsePublishDate(dateStr?: string | null): Date | null {
  if (!dateStr || typeof dateStr !== 'string') return null
  const clean = dateStr.trim()
  if (!clean) return null

  // Nếu chuỗi dạng "YYYY-MM-DD HH:mm:ss" không có múi giờ, coi mặc định là giờ Việt Nam (+07:00)
  let isoCandidate = clean
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(clean)) {
    isoCandidate = clean.replace(' ', 'T') + '+07:00'
  } else if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/.test(clean)) {
    isoCandidate = clean + '+07:00'
  }

  const d = new Date(isoCandidate)
  if (isNaN(d.getTime())) return null
  return d
}

/**
 * Định dạng mốc xuất bản bài báo tài chính theo chuẩn báo chí Việt Nam: DD/MM/YYYY HH:mm
 * Ví dụ: "2026-10-07T15:05:26+07:00" -> "07/10/2026 15:05"
 *        "2026-10-06T22:41:00Z" -> "07/10/2026 05:41" (Múi giờ VN)
 */
export function formatPublishDate(dateStr?: string | null): string {
  const d = parsePublishDate(dateStr)
  if (!d) return dateStr ? dateStr.slice(0, 10) : '-'

  const formatter = new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })

  // Định dạng vi-VN thường có dạng "15:05, 07/10/2026" hoặc "15:05 07/10/2026"
  const parts = formatter.formatToParts(d)
  const day = parts.find((p) => p.type === 'day')?.value || ''
  const month = parts.find((p) => p.type === 'month')?.value || ''
  const year = parts.find((p) => p.type === 'year')?.value || ''
  const hour = parts.find((p) => p.type === 'hour')?.value || ''
  const minute = parts.find((p) => p.type === 'minute')?.value || ''

  if (day && month && year && hour && minute) {
    return `${day}/${month}/${year} ${hour}:${minute}`
  }

  return formatter.format(d)
}

/**
 * Định dạng ngày rút gọn (chỉ ngày/tháng/năm theo múi giờ Việt Nam): DD/MM/YYYY
 */
export function formatDateOnly(dateStr?: string | null): string {
  const d = parsePublishDate(dateStr)
  if (!d) return dateStr ? dateStr.slice(0, 10) : '-'

  const parts = new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  }).formatToParts(d)

  const day = parts.find((p) => p.type === 'day')?.value || ''
  const month = parts.find((p) => p.type === 'month')?.value || ''
  const year = parts.find((p) => p.type === 'year')?.value || ''

  return `${day}/${month}/${year}`
}

/**
 * Định dạng đầy đủ chi tiết cho Modal xem tin tức: HH:mm:ss ngày DD/MM/YYYY (GMT+7)
 */
export function formatFullDateTime(dateStr?: string | null): string {
  const d = parsePublishDate(dateStr)
  if (!d) return dateStr || '-'

  const parts = new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false
  }).formatToParts(d)

  const day = parts.find((p) => p.type === 'day')?.value || ''
  const month = parts.find((p) => p.type === 'month')?.value || ''
  const year = parts.find((p) => p.type === 'year')?.value || ''
  const hour = parts.find((p) => p.type === 'hour')?.value || ''
  const minute = parts.find((p) => p.type === 'minute')?.value || ''
  const second = parts.find((p) => p.type === 'second')?.value || '00'

  return `${hour}:${minute}:${second} ngày ${day}/${month}/${year} (GMT+7)`
}

/**
 * Formats a filing period label without duplicating the year when `period`
 * already includes it (e.g. "Q3/2026" + 2026 -> "Q3/2026", "Q3" + 2026 -> "Q3 (2026)").
 */
export function formatFilingPeriodLabel(period?: string | null, year?: number | null): string {
  const cleanPeriod = (period ?? '').trim()
  const yearStr = typeof year === 'number' && Number.isFinite(year) ? String(year) : ''
  if (!cleanPeriod) return yearStr || '—'
  if (!yearStr) return cleanPeriod
  if (cleanPeriod.includes(yearStr)) return cleanPeriod
  return `${cleanPeriod} (${yearStr})`
}
