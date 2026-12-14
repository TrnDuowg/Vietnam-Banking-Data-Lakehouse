/* Lucian UX/UI Prompt #046 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#046 */
import React, { useState, useEffect, useRef, useMemo, useId } from 'react'
import {
  Search,
  Building2,
  BarChart3,
  FileSpreadsheet,
  Newspaper,
  FlaskConical,
  Moon,
  Download,
  Layers,
  ArrowRight
} from 'lucide-react'
import { useLeaderboard } from '../queries/useMarketData'
import { useTheme } from '../context/ThemeContext'
import { prefersReducedMotion, safeScrollBehavior } from '../utils/motion'
import type { BankLeaderboardItem } from '../api'

const EMPTY_LEADERBOARD: BankLeaderboardItem[] = []

interface BankCommandPaletteProps {
  currentTab?: string
  onNavigateToSymbol?: (symbol: string) => void
  onNavigateToTab?: (tab: string) => void
  onExportReport?: () => void
}

interface PaletteItem {
  id: string
  g: string
  n: string
  symbol?: string
  sub?: string
  badge?: string
  change?: number
  k?: string
  icon: React.ReactNode
  iconBg?: string
  action: () => void
}

export const BankCommandPalette: React.FC<BankCommandPaletteProps> = ({
  currentTab = 'overview',
  onNavigateToSymbol,
  onNavigateToTab,
  onExportReport,
}) => {
  const [closed, setClosed] = useState(true)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const [doneText, setDoneText] = useState('')
  const [showDone, setShowDone] = useState(false)
  const [isMac, setIsMac] = useState(false)

  const rootRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const bodyRef = useRef<HTMLDivElement>(null)
  const hlRef = useRef<HTMLSpanElement>(null)
  const doneTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const focusTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const uid = useId()

  const { data: leaderboardData } = useLeaderboard(undefined, undefined, { throwOnError: false })
  const leaderboard = leaderboardData ?? EMPTY_LEADERBOARD
  const { toggleTheme } = useTheme()

  // Danh mục 27 ngân hàng mặc định của hệ thống
  const defaultBanks = useMemo(() => [
    { symbol: 'VCB', name: 'Vietcombank (Ngoại thương)', segment: 'BIG4', exchange: 'HOSE' },
    { symbol: 'BID', name: 'BIDV (Đầu tư & Phát triển)', segment: 'BIG4', exchange: 'HOSE' },
    { symbol: 'CTG', name: 'VietinBank (Công thương)', segment: 'BIG4', exchange: 'HOSE' },
    { symbol: 'TCB', name: 'Techcombank (Kỹ thương)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'MBB', name: 'MB Bank (Quân đội)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'VPB', name: 'VPBank (Việt Nam Thịnh Vượng)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'ACB', name: 'ACB (Á Châu)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'HDB', name: 'HDBank (Phát triển TP.HCM)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'SHB', name: 'SHB (Sài Gòn - Hà Nội)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'STB', name: 'Sacombank (Sài Gòn Thương Tín)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'LPB', name: 'LPBank (Lộc Phát Việt Nam)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'VIB', name: 'VIB (Quốc tế Việt Nam)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'MSB', name: 'MSB (Hàng hải)', segment: 'TOP_PRIVATE', exchange: 'HOSE' },
    { symbol: 'ABB', name: 'An Bình Bank', segment: 'MID_SMALL', exchange: 'UPCOM' },
    { symbol: 'BAB', name: 'Bắc Á Bank', segment: 'MID_SMALL', exchange: 'HNX' },
    { symbol: 'BVB', name: 'BVBank (Bản Việt)', segment: 'MID_SMALL', exchange: 'UPCOM' },
    { symbol: 'EIB', name: 'Eximbank (Xuất Nhập Khẩu)', segment: 'MID_SMALL', exchange: 'HOSE' },
    { symbol: 'KLB', name: 'Kienlongbank (Kiên Long)', segment: 'MID_SMALL', exchange: 'UPCOM' },
    { symbol: 'NAB', name: 'Nam A Bank', segment: 'MID_SMALL', exchange: 'HOSE' },
    { symbol: 'NVB', name: 'NCB (Quốc Dân)', segment: 'MID_SMALL', exchange: 'HNX' },
    { symbol: 'OCB', name: 'OCB (Phương Đông)', segment: 'MID_SMALL', exchange: 'HOSE' },
    { symbol: 'PGB', name: 'PGBank (Thịnh vượng & Phát triển)', segment: 'MID_SMALL', exchange: 'UPCOM' },
    { symbol: 'SGB', name: 'Saigonbank (Sài Gòn Công thương)', segment: 'MID_SMALL', exchange: 'UPCOM' },
    { symbol: 'SSB', name: 'SeABank (Đông Nam Á)', segment: 'MID_SMALL', exchange: 'HOSE' },
    { symbol: 'TPB', name: 'TPBank (Tiên Phong)', segment: 'MID_SMALL', exchange: 'HOSE' },
    { symbol: 'VAB', name: 'VietABank (Việt Á)', segment: 'MID_SMALL', exchange: 'UPCOM' },
    { symbol: 'VBB', name: 'VietBank (Việt Nam Thương Tín)', segment: 'MID_SMALL', exchange: 'UPCOM' },
  ], [])

  // Detect platform (Mac vs Windows/Linux)
  useEffect(() => {
    if (typeof navigator !== 'undefined') {
      setIsMac(/Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent))
    }
  }, [])

  // Placeholder động ngắn gọn (<= 20 ký tự khi đóng, không lặp Ctrl+K vì nút Ctrl K nằm sát bên phải)
  const placeholderText = useMemo(() => {
    if (!closed) return 'Gõ mã (TCB, VCB...) hoặc lệnh'
    switch (currentTab) {
      case 'technical':
        return 'Đổi mã đồ thị...'
      case 'financials':
        return 'Đổi mã BCTC...'
      case 'ta-lab':
        return 'Đổi mã TA Lab...'
      case 'news':
        return 'Lọc tin ngân hàng...'
      case 'comparison':
        return 'Thêm mã so sánh...'
      case 'overview':
        return 'Tìm mã NH, lệnh...'
      default:
        return 'Tìm mã, lệnh...'
    }
  }, [closed, currentTab])

  // Danh mục dữ liệu thực tế 27 ngân hàng + Lệnh nhanh hệ thống
  const allItems: PaletteItem[] = useMemo(() => {
    const items: PaletteItem[] = []
    const liveMap = new Map(leaderboard.map((b) => [b.symbol, b]))

    // 1. Phân nhóm 27 ngân hàng (kết hợp dữ liệu live nếu có)
    defaultBanks.forEach((db) => {
      const live = liveMap.get(db.symbol)
      const segment = live?.segment || db.segment
      const close = live?.close || 0
      const pb = live?.pb ?? null
      const roe = live?.roe ?? null
      const exchange = live?.exchange || db.exchange
      const change = live?.daily_change_pct

      let groupName = 'Ngân hàng Vừa & Nhỏ'
      let iconBg = '#475569'
      if (segment === 'BIG4') {
        groupName = 'Ngân hàng Quốc doanh'
        iconBg = '#059669'
      } else if (segment === 'TOP_PRIVATE') {
        groupName = 'TMCP Hàng Đầu'
        iconBg = '#EA580C'
      }

      items.push({
        id: `bank-${db.symbol}`,
        g: groupName,
        n: `${db.symbol} — ${live?.bank_name || db.name}`,
        symbol: db.symbol,
        sub: `P/B: ${pb !== null && pb !== undefined ? pb.toFixed(2) + 'x' : '—'} • ROE: ${roe !== null && roe !== undefined ? roe.toFixed(1) + '%' : '—'} • ${exchange}`,
        badge: close > 0 ? (close > 500 ? `${(close / 1000).toFixed(1)}k` : `${close.toFixed(1)}k`) : undefined,
        change,
        icon: <Building2 className="w-3.5 h-3.5" />,
        iconBg,
        action: () => {
          onNavigateToSymbol?.(db.symbol)
        }
      })
    })

    // Sắp xếp các nhóm ngân hàng theo trật tự chuẩn: Quốc doanh -> TMCP Hàng Đầu -> Vừa & Nhỏ
    const groupOrder = ['Ngân hàng Quốc doanh', 'TMCP Hàng Đầu', 'Ngân hàng Vừa & Nhỏ']
    items.sort((a, b) => {
      const gDiff = groupOrder.indexOf(a.g) - groupOrder.indexOf(b.g)
      if (gDiff !== 0) return gDiff
      return (a.symbol || '').localeCompare(b.symbol || '')
    })

    // 2. Nhóm Lệnh điều hướng nhanh
    const quickCommands: PaletteItem[] = [
      {
        id: 'cmd-overview',
        g: 'Lệnh điều hướng nhanh',
        n: 'Chuyển sang Tổng quan thị trường',
        sub: 'Nhịp đập ngành, Ma trận định giá & Bảng sàng lọc',
        k: '1',
        icon: <BarChart3 className="w-3.5 h-3.5" />,
        iconBg: '#EA580C',
        action: () => onNavigateToTab?.('overview')
      },
      {
        id: 'cmd-comparison',
        g: 'Lệnh điều hướng nhanh',
        n: 'Chuyển sang So sánh tương quan',
        sub: 'Base 100, Underwater Drawdown & Ma trận tương quan',
        k: '2',
        icon: <Layers className="w-3.5 h-3.5" />,
        iconBg: '#D97706',
        action: () => onNavigateToTab?.('comparison')
      },
      {
        id: 'cmd-financials',
        g: 'Lệnh điều hướng nhanh',
        n: 'Chuyển sang BCTC & Ý kiến kiểm toán',
        sub: 'Bảng cân đối, KQKD & Hồ sơ quản trị lưu chiểu',
        k: '3',
        icon: <FileSpreadsheet className="w-3.5 h-3.5" />,
        iconBg: '#0284C7',
        action: () => onNavigateToTab?.('financials')
      },
      {
        id: 'cmd-ta-lab',
        g: 'Lệnh điều hướng nhanh',
        n: 'Chuyển sang Máy Kiểm Chứng 65 Mô Hình TA',
        sub: 'Hansen SPA, Model Confidence Set, FDR, PBO & AST Formula Studio',
        k: '5',
        icon: <FlaskConical className="w-3.5 h-3.5" />,
        iconBg: '#0D9488',
        action: () => onNavigateToTab?.('ta-lab')
      },
      {
        id: 'cmd-news',
        g: 'Lệnh điều hướng nhanh',
        n: 'Chuyển sang Tin tức & Sắc thái thị trường',
        sub: 'Luồng tin phân tích sentiment & Tin tức ngành',
        k: '4',
        icon: <Newspaper className="w-3.5 h-3.5" />,
        iconBg: '#475569',
        action: () => onNavigateToTab?.('news')
      },
      {
        id: 'cmd-theme',
        g: 'Lệnh hệ thống',
        n: 'Chuyển đổi Giao diện Sáng / Tối',
        sub: 'Chuyển đổi chế độ màu sắc hiển thị',
        k: isMac ? '⌘⇧L' : 'Ctrl ⇧L',
        icon: <Moon className="w-3.5 h-3.5" />,
        iconBg: '#334155',
        action: () => toggleTheme()
      },
      {
        id: 'cmd-export',
        g: 'Lệnh hệ thống',
        n: 'Xuất dữ liệu 27 ngân hàng (CSV)',
        sub: 'Tải tệp bảng số liệu tổng hợp định dạng CSV an toàn',
        k: isMac ? '⌘E' : 'Ctrl E',
        icon: <Download className="w-3.5 h-3.5" />,
        iconBg: '#059669',
        action: () => onExportReport?.()
      }
    ]

    return [...items, ...quickCommands]
  }, [leaderboard, isMac, onNavigateToSymbol, onNavigateToTab, onExportReport, toggleTheme])

  // Lọc kết quả tìm kiếm theo mã cổ phiếu hoặc tên
  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return allItems

    return allItems.filter((item) => {
      const matchName = item.n.toLowerCase().includes(q)
      const matchSymbol = item.symbol?.toLowerCase().includes(q)
      const matchSub = item.sub?.toLowerCase().includes(q)
      return matchName || matchSymbol || matchSub
    })
  }, [allItems, query])

  // Cập nhật vị trí thanh trượt Gliding Highlight
  const updateHighlight = (index: number, instant = false) => {
    if (!listRef.current || !hlRef.current || filteredItems.length === 0) return

    const safeIndex = Math.max(0, Math.min(index, filteredItems.length - 1))
    setActiveIndex(safeIndex)

    const listElement = listRef.current
    const itemElements = listElement.querySelectorAll<HTMLLIElement>('.u046-op')
    const targetElement = itemElements[safeIndex]

    if (targetElement) {
      const top = targetElement.offsetTop
      if (instant) {
        hlRef.current.style.transition = 'none'
      }
      hlRef.current.style.setProperty('--y', `${top}px`)
      if (instant) {
        void hlRef.current.offsetWidth // force reflow
        hlRef.current.style.transition = ''
      }

      // Cuộn êm theo phần tử chọn
      if (bodyRef.current) {
        const body = bodyRef.current
        const itemTop = targetElement.offsetTop
        const itemBottom = itemTop + targetElement.offsetHeight
        const viewTop = body.scrollTop
        const viewBottom = viewTop + body.clientHeight

        if (itemBottom > viewBottom) {
          body.scrollTo({ top: itemBottom - body.clientHeight + 6, behavior: safeScrollBehavior(instant) })
        } else if (itemTop < viewTop) {
          body.scrollTo({ top: safeIndex === 0 ? 0 : itemTop - 6, behavior: safeScrollBehavior(instant) })
        }
      }
    }
  }

  useEffect(() => {
    if (!closed) {
      updateHighlight(0, true)
    }
  }, [query, closed])

  const previousFocusRef = useRef<HTMLElement | null>(null)

  // Đóng/mở và tiêu điểm ô nhập kèm lưu/khôi phục focus
  const setOpenState = (isOpen: boolean) => {
    setClosed(!isOpen)
    if (focusTimeoutRef.current) {
      clearTimeout(focusTimeoutRef.current)
      focusTimeoutRef.current = null
    }
    if (isOpen) {
      if (typeof window !== 'undefined') {
        window.dispatchEvent(
          new CustomEvent('kestro:overlay-open', { detail: { source: 'command-palette' } })
        )
      }
      if (
        typeof document !== 'undefined' &&
        document.activeElement &&
        document.activeElement !== inputRef.current &&
        document.activeElement !== document.body
      ) {
        previousFocusRef.current = document.activeElement as HTMLElement
      }
      setShowDone(false)
      focusTimeoutRef.current = setTimeout(() => {
        inputRef.current?.focus()
      }, 50)
    } else {
      setQuery('')
      if (doneTimeoutRef.current) {
        clearTimeout(doneTimeoutRef.current)
        doneTimeoutRef.current = null
      }
      if (previousFocusRef.current && previousFocusRef.current !== document.body) {
        inputRef.current?.blur()
        previousFocusRef.current.focus()
        previousFocusRef.current = null
      } else {
        inputRef.current?.focus()
      }
    }
  }

  useEffect(() => {
    return () => {
      if (focusTimeoutRef.current) clearTimeout(focusTimeoutRef.current)
      if (doneTimeoutRef.current) clearTimeout(doneTimeoutRef.current)
    }
  }, [])

  // Chạy lệnh/chọn mã với animation co giãn và thông báo
  const executeItem = (item: PaletteItem, element?: HTMLElement | null) => {
    if (element && typeof element.animate === 'function' && !prefersReducedMotion()) {
      element.animate(
        [{ transform: 'scale(.97)' }, { transform: 'none' }],
        { duration: 180, easing: 'cubic-bezier(.34, 1.45, .64, 1)' }
      )
    }

    let actionLabel = `Đã mở ‘${item.symbol || item.n}’`
    if (item.symbol) {
      switch (currentTab) {
        case 'technical':
          actionLabel = `Đã chuyển biểu đồ sang ${item.symbol}`
          break
        case 'financials':
          actionLabel = `Đã mở BCTC & Kiểm toán ${item.symbol}`
          break
        case 'news':
          actionLabel = `Đã lọc tin tức theo ${item.symbol}`
          break
        case 'comparison':
          actionLabel = `Đã thêm ${item.symbol} vào so sánh`
          break
        case 'overview':
          actionLabel = `Đã định vị ${item.symbol} trên ma trận`
          break
        default:
          actionLabel = `Đã chọn ${item.symbol}`
      }
    } else {
      actionLabel = `Đã thực thi ‘${item.n}’`
    }

    setDoneText(actionLabel)
    setShowDone(true)

    if (doneTimeoutRef.current) clearTimeout(doneTimeoutRef.current)
    doneTimeoutRef.current = setTimeout(() => {
      item.action()
      setOpenState(false)
    }, 450)
  }

  // Lắng nghe phím tắt toàn cục Ctrl/Cmd + K, Ctrl/Cmd + Shift + L và đồng bộ đóng chéo overlay
  useEffect(() => {
    const handleGlobalKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && (e.key === 'l' || e.key === 'L')) {
        e.preventDefault()
        toggleTheme()
      } else if ((e.metaKey || e.ctrlKey) && !e.shiftKey && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault()
        setOpenState(closed)
      } else if (e.key === 'Escape' && !closed) {
        e.preventDefault()
        setOpenState(false)
      }
    }

    const handleOtherOverlayOpen = (e: Event) => {
      const customEvent = e as CustomEvent<{ source?: string }>
      if (customEvent.detail?.source !== 'command-palette' && !closed) {
        setOpenState(false)
      }
    }

    window.addEventListener('keydown', handleGlobalKeyDown)
    window.addEventListener('kestro:overlay-open', handleOtherOverlayOpen)
    return () => {
      window.removeEventListener('keydown', handleGlobalKeyDown)
      window.removeEventListener('kestro:overlay-open', handleOtherOverlayOpen)
    }
  }, [closed, toggleTheme])

  // Xử lý phím điều hướng khi focus trong ô input
  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      if (closed) {
        setOpenState(true)
      } else {
        const next = (activeIndex + 1) % Math.max(1, filteredItems.length)
        updateHighlight(next)
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      if (closed) {
        setOpenState(true)
      } else {
        const prev = (activeIndex - 1 + filteredItems.length) % Math.max(1, filteredItems.length)
        updateHighlight(prev)
      }
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (closed) {
        setOpenState(true)
      } else if (filteredItems[activeIndex]) {
        const itemElements = listRef.current?.querySelectorAll<HTMLLIElement>('.u046-op')
        const currentElem = itemElements ? itemElements[activeIndex] : null
        executeItem(filteredItems[activeIndex], currentElem)
      }
    } else if (e.key === 'Escape') {
      e.preventDefault()
      setOpenState(false)
    } else if (e.key === 'Tab') {
      if (!closed) {
        // Khóa tiêu điểm (Focus Trap) trong hộp lệnh theo chuẩn WCAG 2.1.2
        e.preventDefault()
        inputRef.current?.focus()
      }
    }
  }

  // Click ngoài vùng để đóng palette
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        if (!closed) {
          setOpenState(false)
        }
      }
    }

    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [closed])

  // Highlight các ký tự trùng khớp
  const renderHighlighted = (text: string, q: string) => {
    if (!q) return text
    const idx = text.toLowerCase().indexOf(q.toLowerCase())
    if (idx === -1) return text

    return (
      <>
        {text.slice(0, idx)}
        <mark className="bg-transparent text-[var(--accent-tangerine)] font-extrabold underline decoration-[var(--accent-tangerine)]/50">
          {text.slice(idx, idx + q.length)}
        </mark>
        {text.slice(idx + q.length)}
      </>
    )
  }

  return (
    <div className="u046-root font-sans select-none" ref={rootRef}>
      <style>{`
        .u046-root {
          width: 100%;
          min-width: 0;
          display: flex;
          justify-content: center;
          --ux-page: #F4F6F8;
          --ux-surface: #FFFFFF;
          --ux-surface-2: #F8FAFC;
          --ux-surface-3: #E2E8F0;
          --ux-ink: #090D11;
          --ux-ink-2: #334155;
          --ux-ink-3: #475569;
          --ux-line: rgba(15,23,42,.12);
          --ux-line-2: rgba(15,23,42,.18);
          --ux-accent: #a23505;
          --ux-accent-soft: rgba(234,88,12,.12);
          --ux-shadow: rgba(15,23,42,.1);
          --ux-shadow-strong: rgba(15,23,42,.24);
          --ux-spring: cubic-bezier(.34, 1.45, .64, 1);
          --ux-ease: cubic-bezier(.2, .8, .2, 1);
        }
        :root.dark .u046-root, .dark .u046-root, [data-theme="dark"] .u046-root {
          --ux-page: #090D11;
          --ux-surface: #0F151B;
          --ux-surface-2: #121921;
          --ux-surface-3: #161E26;
          --ux-ink: #F2F5F4;
          --ux-ink-2: #9DAEB5;
          --ux-ink-3: #8498A3;
          --ux-line: rgba(233,243,240,.08);
          --ux-line-2: rgba(233,243,240,.16);
          --ux-accent: #FF8A3D;
          --ux-accent-soft: rgba(255,138,61,.16);
          --ux-shadow: rgba(0,0,0,.45);
          --ux-shadow-strong: rgba(0,0,0,.75);
        }

        .u046 {
          position: relative;
          width: 100%;
          max-width: 240px;
          min-width: 0;
          height: 32px;
        }
        @media (min-width: 768px) {
          .u046 { max-width: 280px; }
        }
        @media (min-width: 1280px) {
          .u046 { max-width: 320px; }
        }

        .u046-pal {
          position: absolute;
          left: 50%;
          transform: translateX(-50%);
          top: 0;
          width: min(360px, calc(100vw - 16px));
          max-width: calc(100vw - 16px);
          height: 440px;
          display: flex;
          flex-direction: column;
          border-radius: 2px;
          background: var(--ux-surface);
          box-shadow: 0 0 0 1px var(--ux-line), 0 20px 40px -12px var(--ux-shadow-strong);
          clip-path: inset(0 0 0 0 round 2px);
          transition: clip-path .22s var(--ux-ease), box-shadow .18s;
          z-index: 80;
        }
        @media (min-width: 768px) {
          .u046-pal { width: 440px; }
        }
        @media (max-width: 767px) {
          .u046:not(.is-closed) .u046-pal {
            position: fixed;
            left: 8px;
            right: 8px;
            top: 8px;
            width: auto;
            max-width: none;
            transform: none;
            max-height: calc(100vh - 16px);
          }
        }
        @media (max-width: 479px) {
          .u046.is-closed .u046-kbd {
            display: none;
          }
        }
        .u046.is-closed .u046-pal {
          width: 100%;
          height: 32px;
          clip-path: inset(0 0 calc(100% - 32px) 0 round 2px);
          box-shadow: 0 0 0 1px var(--ux-line-2);
          transition: clip-path .18s var(--ux-ease), box-shadow .18s;
        }

        .u046-field {
          position: relative;
          display: flex;
          align-items: center;
          gap: 6px;
          height: 32px;
          flex: none;
          padding: 0 7px 0 9px;
          border-bottom: 1px solid var(--ux-line);
          cursor: text;
          transition: border-color .18s;
        }
        .u046.is-closed .u046-field {
          border-color: transparent;
          cursor: pointer;
        }
        .u046-in {
          flex: 1;
          min-width: 0;
          height: 100%;
          border: 0;
          padding: 0;
          background: none;
          font-family: inherit;
          font-size: 11.5px;
          color: var(--ux-ink);
          outline: none;
        }
        .u046-in::placeholder {
          color: var(--ux-ink-3);
          font-size: 11px;
        }
        .u046-kbd {
          display: inline-flex;
          align-items: center;
          min-height: 22px;
          padding: 0 5px;
          border-radius: 3px;
          background: var(--ux-surface-2);
          box-shadow: inset 0 -1px 0 var(--ux-line-2);
          font-size: 9.5px;
          font-weight: 700;
          font-family: var(--font-mono);
          color: var(--ux-ink-3);
          white-space: nowrap;
        }

        .u046-body {
          position: relative;
          flex: 1;
          min-height: 0;
          overflow-y: auto;
          scrollbar-width: none;
          padding: 6px;
          transition: opacity .25s;
        }
        .u046-body::-webkit-scrollbar { display: none; }
        .u046.is-closed .u046-body, .u046.is-closed .u046-foot {
          opacity: 0;
          pointer-events: none;
        }

        .u046-hl {
          position: absolute;
          left: 6px;
          right: 6px;
          top: 0;
          height: 46px;
          border-radius: 2px;
          background: var(--ux-accent-soft);
          box-shadow: inset 3px 0 0 var(--ux-accent);
          transform: translateY(var(--y, 0));
          transition: transform .35s var(--ux-spring), opacity .2s;
          pointer-events: none;
        }

        .u046-list {
          position: relative;
          margin: 0;
          padding: 0;
          list-style: none;
        }
        .u046-g {
          padding: 8px 10px 4px;
          font-size: 10px;
          font-weight: 700;
          text-transform: uppercase;
          letter-spacing: .08em;
          color: var(--ux-ink-3);
          font-family: var(--font-mono);
        }
        .u046-op {
          display: flex;
          align-items: center;
          gap: 10px;
          height: 46px;
          padding: 0 10px;
          border-radius: 2px;
          font-size: 12.5px;
          font-weight: 600;
          color: var(--ux-ink-2);
          cursor: pointer;
          transition: color .2s;
        }
        .u046-op[aria-selected="true"] {
          color: var(--ux-ink);
        }
        .u046-ic {
          width: 24px;
          height: 24px;
          flex: none;
          border-radius: 3px;
          display: grid;
          place-items: center;
          color: #ffffff;
        }

        .u046-foot {
          display: flex;
          align-items: center;
          gap: 12px;
          height: 36px;
          flex: none;
          padding: 0 12px;
          border-top: 1px solid var(--ux-line);
          font-size: 11px;
          font-weight: 600;
          color: var(--ux-ink-3);
          transition: opacity .25s;
          font-family: var(--font-mono);
        }
        .u046-done {
          margin-left: auto;
          color: var(--bull-mint, #35D49A);
          font-weight: 700;
          opacity: 0;
          transform: translateY(4px);
          transition: opacity .25s, transform .35s var(--ux-spring);
        }
        .u046-done.show {
          opacity: 1;
          transform: none;
        }
        @media (prefers-reduced-motion: reduce) {
          .u046-pal,
          .u046.is-closed .u046-pal,
          .u046-field,
          .u046-body,
          .u046-hl,
          .u046-op,
          .u046-foot,
          .u046-done {
            transition: none !important;
            animation: none !important;
          }
        }
      `}</style>

      <div
        className={`u046 ${closed ? 'is-closed' : 'kestro-palette-enter'}`}
        role={closed ? undefined : 'dialog'}
        aria-modal={closed ? undefined : 'true'}
        aria-label={closed ? undefined : 'Hộp lệnh tìm kiếm và chuyển mã ngân hàng'}
      >
        <div className="u046-pal">
          <label className="u046-field" onClick={() => closed && setOpenState(true)}>
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" aria-hidden="true" />
            <input
              ref={inputRef}
              className="u046-in font-mono"
              type="text"
              role="combobox"
              aria-expanded={!closed}
              aria-autocomplete="list"
              aria-controls={`${uid}-list`}
              aria-activedescendant={!closed && filteredItems[activeIndex] ? `${uid}-${activeIndex}` : undefined}
              autoComplete="off"
              spellCheck="false"
              placeholder={placeholderText}
              aria-label="Tìm kiếm ngân hàng hoặc thao tác nhanh"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value)
                if (closed) setClosed(false)
              }}
              onKeyDown={handleInputKeyDown}
            />
            <button
              type="button"
              className="u046-kbd cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-tangerine)]"
              aria-label={closed ? 'Mở hộp lệnh tìm kiếm nhanh' : 'Đóng hộp lệnh tìm kiếm'}
              onClick={(e) => {
                e.stopPropagation()
                setOpenState(closed)
              }}
            >
              {closed ? (isMac ? '⌘K' : 'Ctrl K') : 'esc'}
            </button>
          </label>

          {/* Danh sách kết quả và Gliding Highlight */}
          <div className="u046-body" ref={bodyRef} aria-hidden={closed} inert={closed ? true : undefined}>
            <span
              ref={hlRef}
              className="u046-hl"
              style={{ opacity: filteredItems.length > 0 ? 1 : 0 }}
              aria-hidden="true"
            />
            <ul id={`${uid}-list`} ref={listRef} className="u046-list" role="listbox" aria-label="Kết quả tìm kiếm">
              {filteredItems.length === 0 ? (
                <li className="py-8 text-center text-xs text-[var(--text-muted)] font-mono" role="presentation">
                  <div className="font-bold text-slate-700 dark:text-slate-300 text-sm mb-1">
                    Không tìm thấy ‘{query}’
                  </div>
                  Thử tìm theo mã CK (VCB, TCB, MBB) hoặc tên ngân hàng
                </li>
              ) : (
                (() => {
                  let lastGroup = ''
                  let optionIndex = 0

                  return filteredItems.map((item) => {
                    const showGroupHeader = item.g !== lastGroup
                    if (showGroupHeader) lastGroup = item.g

                    const currentIndex = optionIndex
                    const isSelected = activeIndex === currentIndex
                    optionIndex++

                    return (
                      <React.Fragment key={item.id}>
                        {showGroupHeader && (
                          <li className="u046-g" role="presentation">
                            {item.g}
                          </li>
                        )}
                        <li
                          id={`${uid}-${currentIndex}`}
                          className="u046-op"
                          role="option"
                          aria-selected={isSelected}
                          onPointerMove={() => activeIndex !== currentIndex && updateHighlight(currentIndex)}
                          onClick={(e) => executeItem(item, e.currentTarget)}
                        >
                          <span
                            className="u046-ic shadow-xs"
                            style={{ background: item.iconBg || 'var(--ux-surface-2)' }}
                            aria-hidden="true"
                          >
                            {item.icon}
                          </span>

                          <div className="flex-1 min-w-0 pr-2">
                            <div className="flex items-baseline justify-between gap-1">
                              <span className="truncate text-[12.5px] font-semibold text-slate-800 dark:text-slate-100">
                                {renderHighlighted(item.n, query)}
                              </span>
                              {item.badge && (
                                <span className="font-mono text-[11px] font-bold text-slate-700 dark:text-slate-300 shrink-0">
                                  {item.badge}
                                </span>
                              )}
                            </div>
                            {item.sub && (
                              <div className="text-[10px] font-mono text-[var(--text-muted)] truncate flex items-center justify-between">
                                <span>{item.sub}</span>
                                {item.change !== undefined && (
                                  <span className={`font-semibold shrink-0 ml-1.5 ${
                                    item.change > 0
                                      ? 'text-emerald-700 dark:text-emerald-400'
                                      : item.change < 0
                                      ? 'text-rose-700 dark:text-rose-400'
                                      : 'text-amber-500'
                                  }`}>
                                    {item.change >= 0 ? '+' : ''}{item.change.toFixed(2)}%
                                  </span>
                                )}
                              </div>
                            )}
                          </div>

                          {item.k ? (
                            <kbd className="u046-kbd shrink-0">{item.k}</kbd>
                          ) : (
                            <ArrowRight className="w-3.5 h-3.5 text-slate-300 dark:text-slate-600 shrink-0 opacity-0 group-hover:opacity-100" />
                          )}
                        </li>
                      </React.Fragment>
                    )
                  })
                })()
              )}
            </ul>
          </div>

          {/* Thanh hướng dẫn phím và thông báo thực thi */}
          <div className="u046-foot" aria-hidden="true">
            <span className="flex items-center gap-1">
              <kbd className="u046-kbd">↑↓</kbd> Di chuyển
            </span>
            <span className="flex items-center gap-1">
              <kbd className="u046-kbd">↵</kbd> Mở
            </span>
            {!showDone && currentTab && (
              <span className="ml-auto text-[10px] text-[var(--accent-tangerine)] font-mono font-medium">
                Ngữ cảnh: {
                  currentTab === 'technical' ? 'Kỹ thuật' :
                  currentTab === 'financials' ? 'BCTC & Kiểm toán' :
                  currentTab === 'news' ? 'Tin tức' :
                  currentTab === 'ta-lab' ? 'Kiểm chứng TA' :
                  currentTab === 'comparison' ? 'So sánh' : 'Tổng quan'
                }
              </span>
            )}
            <span className={`u046-done ${showDone ? 'show' : ''}`}>
              {doneText}
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
