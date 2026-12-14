/**
 * @spec dac-ta-ky-thuat/SPEC_17_INSTITUTIONAL_BI_TERMINAL_UX_AND_MOTION_SPEC.md
 * Comprehensive TDD Suite for SPEC-17 (feat-015):
 * - Module 1: ux-motion-guard (Reduced Motion CSS & JS guards, concise placeholders)
 * - Module 2: ux-header-telemetry (LakehouseStatusPopover, lazy useMacroKpis, MicroTickerRibbon 4+4 pager)
 * - Module 3: ux-cockpit-feedback (36px Screener row leading, live filter status announcement, Simulator baseline guard & ARIA)
 * - Module 4: ux-theme-parity (System-first prefers-color-scheme safe hydration + Ctrl+Shift+L global shortcut)
 */
import React from 'react'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import indexCssRaw from '../../index.css?raw'
import dayNightCssRaw from '../DayNightSwitch.css?raw'
import sidebarCssRaw from '../Sidebar.css?raw'
import { prefersReducedMotion, safeScrollBehavior, safeScrollIntoView } from '../../utils/motion'
import { Header } from '../Header'
import { MicroTickerRibbon } from '../MicroTickerRibbon'
import { OverviewMacroRail } from '../OverviewMacroRail'
import { BankCommandPalette } from '../BankCommandPalette'
import { LeaderboardTable } from '../LeaderboardTable'
import { OverviewPage } from '../OverviewPage'
import { SymbolValuationSimulator } from '../SymbolValuationSimulator'
import { ThemeProvider, useTheme } from '../../context/ThemeContext'
import { useCockpitFilterStore } from '../../context/useCockpitFilterStore'
import { api, type BankLeaderboardItem, type SectorPulseResponse, type MacroKpisResponse } from '../../api'

const MOCK_8_BANKS: BankLeaderboardItem[] = [
  {
    symbol: 'VCB',
    bank_name: 'Vietcombank',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 91.5,
    open: 90.2,
    high: 92.0,
    low: 90.0,
    daily_change_pct: 1.44,
    volume: 2100000,
    pe: 15.2,
    pb: 2.65,
    roe: 21.4,
    roa: 1.8,
    nim: 3.2,
    ldr: 81.0,
    total_assets: 1850000,
    equity: 170000,
    net_profit: 33000,
    quant_score: 88,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'BID',
    bank_name: 'BIDV',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 48.2,
    open: 48.0,
    high: 48.6,
    low: 47.8,
    daily_change_pct: 0.42,
    volume: 1950000,
    pe: 12.8,
    pb: 2.1,
    roe: 19.1,
    roa: 1.2,
    nim: 2.7,
    ldr: 83.5,
    total_assets: 2300000,
    equity: 125000,
    net_profit: 22000,
    quant_score: 82,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'CTG',
    bank_name: 'VietinBank',
    exchange: 'HOSE',
    segment: 'BIG4',
    close: 35.8,
    open: 36.1,
    high: 36.2,
    low: 35.5,
    daily_change_pct: -0.83,
    volume: 4200000,
    pe: 9.8,
    pb: 1.48,
    roe: 17.6,
    roa: 1.3,
    nim: 2.9,
    ldr: 84.0,
    total_assets: 2050000,
    equity: 130000,
    net_profit: 20500,
    quant_score: 80,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'TCB',
    bank_name: 'Techcombank',
    exchange: 'HOSE',
    segment: 'TOP_PRIVATE',
    close: 24.35,
    open: 24.0,
    high: 24.6,
    low: 23.9,
    daily_change_pct: 1.46,
    volume: 14500000,
    pe: 7.9,
    pb: 1.18,
    roe: 16.8,
    roa: 2.4,
    nim: 4.1,
    ldr: 78.2,
    total_assets: 880000,
    equity: 138000,
    net_profit: 21500,
    quant_score: 86,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'MBB',
    bank_name: 'MBBank',
    exchange: 'HOSE',
    segment: 'TOP_PRIVATE',
    close: 25.1,
    open: 24.8,
    high: 25.3,
    low: 24.7,
    daily_change_pct: 1.21,
    volume: 11200000,
    pe: 6.8,
    pb: 1.32,
    roe: 22.1,
    roa: 2.3,
    nim: 4.6,
    ldr: 79.0,
    total_assets: 940000,
    equity: 102000,
    net_profit: 21000,
    quant_score: 87,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'VPB',
    bank_name: 'VPBank',
    exchange: 'HOSE',
    segment: 'TOP_PRIVATE',
    close: 19.8,
    open: 20.0,
    high: 20.1,
    low: 19.7,
    daily_change_pct: -1.0,
    volume: 16800000,
    pe: 11.4,
    pb: 1.12,
    roe: 11.5,
    roa: 1.6,
    nim: 5.5,
    ldr: 81.2,
    total_assets: 820000,
    equity: 140000,
    net_profit: 13000,
    quant_score: 74,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'ACB',
    bank_name: 'Ngân hàng Á Châu',
    exchange: 'HOSE',
    segment: 'TOP_PRIVATE',
    close: 25.9,
    open: 25.7,
    high: 26.0,
    low: 25.6,
    daily_change_pct: 0.78,
    volume: 8500000,
    pe: 6.9,
    pb: 1.42,
    roe: 22.8,
    roa: 2.4,
    nim: 3.9,
    ldr: 79.5,
    total_assets: 720000,
    equity: 75000,
    net_profit: 16500,
    quant_score: 85,
    latest_date: '2026-10-09',
  },
  {
    symbol: 'HDB',
    bank_name: 'HDBank',
    exchange: 'HOSE',
    segment: 'MID_SMALL',
    close: 26.8,
    open: 26.4,
    high: 27.0,
    low: 26.3,
    daily_change_pct: 1.52,
    volume: 6400000,
    pe: 7.4,
    pb: 1.62,
    roe: 24.2,
    roa: 2.1,
    nim: 5.0,
    ldr: 76.8,
    total_assets: 600000,
    equity: 52000,
    net_profit: 11500,
    quant_score: 84,
    latest_date: '2026-10-09',
  },
]

const MOCK_PULSE: SectorPulseResponse = {
  avg_return_1d: 0.62,
  advancers: 6,
  decliners: 2,
  unchanged: 0,
  total_volume_m: 65.65,
  est_turnover_ty: 1850.4,
  median_pb: 1.45,
  median_pe: 9.8,
  top_roe_bank: 'HDB',
  top_roe_val: 24.2,
  top_nim_bank: 'VPB',
  top_nim_val: 5.5,
  total_assets_k_ty: 10180,
  lead_direction: 'TÍCH CỰC',
  median_roe: 20.2,
  high_roe_banks_count: 5,
  provision_coverage_ratio: 125.4,
  provision_to_loans: 1.62,
  avg_ldr: 80.4,
  avg_equity_ratio: 9.8,
  bctc_period: 'TTM Q2/2026',
  market_period: 'EOD 2026-10-09',
}

const MOCK_MACRO_KPIS: MacroKpisResponse = {
  as_of_date: '2026-10-09',
  kpis: [
    {
      indicator_code: 'SBV_REFI',
      indicator_name: 'Lãi suất tái cấp vốn NHNN',
      current_value: 4.5,
      unit: '%',
      status_badge: 'ỔN ĐỊNH',
    },
  ],
}

function createTestQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  })
}

describe('SPEC_17 Institutional BI Terminal UX & Motion TDD Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    useCockpitFilterStore.getState().resetAllFilters()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  describe('Module 1: ux-motion-guard (Reduced Motion & Concise Placeholders)', () => {
    it('Test 1.1: tất cả các tệp CSS cốt lõi đều có block @media (prefers-reduced-motion: reduce)', () => {
      expect(indexCssRaw).toContain('@media (prefers-reduced-motion: reduce)')
      expect(dayNightCssRaw).toContain('@media (prefers-reduced-motion: reduce)')
      expect(sidebarCssRaw).toContain('@media (prefers-reduced-motion: reduce)')
    })

    it('Test 1.2: utils/motion.ts tôn trọng prefers-reduced-motion và an toàn khi matchMedia undefined', () => {
      const originalMatchMedia = window.matchMedia

      // 1. Khi matchMedia undefined (JSDOM mặc định)
      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: undefined,
      })
      expect(prefersReducedMotion()).toBe(false)
      expect(safeScrollBehavior()).toBe('smooth')

      // 2. Khi prefers-reduced-motion: reduce bật
      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: vi.fn().mockImplementation((query: string) => ({
          matches: query.includes('prefers-reduced-motion: reduce'),
          media: query,
          onchange: null,
          addListener: vi.fn(),
          removeListener: vi.fn(),
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
          dispatchEvent: vi.fn(),
        })),
      })

      expect(prefersReducedMotion()).toBe(true)
      expect(safeScrollBehavior(false)).toBe('auto')

      const fakeElem = { scrollIntoView: vi.fn() } as unknown as Element
      safeScrollIntoView(fakeElem, { block: 'center' })
      expect(fakeElem.scrollIntoView).toHaveBeenCalledWith({
        block: 'center',
        behavior: 'auto',
      })

      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: originalMatchMedia,
      })
    })

    it('Test 1.3: BankCommandPalette có tất cả placeholder <= 20 ký tự khi đóng và không lặp (Ctrl+K)', () => {
      const client = createTestQueryClient()
      const tabs = ['overview', 'technical', 'financials', 'news', 'comparison', 'unknown']

      for (const tab of tabs) {
        const { unmount } = render(
          <QueryClientProvider client={client}>
            <BankCommandPalette currentTab={tab} />
          </QueryClientProvider>
        )
        const input = screen.getByRole('combobox') as HTMLInputElement
        expect(input.placeholder.length).toBeLessThanOrEqual(20)
        expect(input.placeholder).not.toMatch(/Ctrl\+K/i)
        unmount()
      }
    })
  })

  describe('Module 2: ux-header-telemetry (LakehouseStatusPopover & MicroTickerRibbon Pager)', () => {
    it('Test 2.1: bấm nút Chuông mở/đóng LakehouseStatusPopover, không lặp tiền tố EOD/TTM và không dính lỗi click-outside trên nút trigger', async () => {
      vi.spyOn(api, 'getSectorPulse').mockResolvedValue(MOCK_PULSE)
      vi.spyOn(api, 'getLeaderboard').mockResolvedValue(MOCK_8_BANKS)
      vi.spyOn(api, 'getMacroKpis').mockResolvedValue(MOCK_MACRO_KPIS)

      const client = createTestQueryClient()
      render(
        <QueryClientProvider client={client}>
          <ThemeProvider>
            <Header currentTab="overview" />
          </ThemeProvider>
        </QueryClientProvider>
      )

      const bellBtn = screen.getByRole('button', {
        name: /Trạng thái kết nối Lakehouse và thông báo/i,
      })
      expect(bellBtn).toHaveAttribute('aria-expanded', 'false')

      // Mở Popover
      fireEvent.click(bellBtn)
      expect(bellBtn).toHaveAttribute('aria-expanded', 'true')

      const dialog = await screen.findByRole('dialog', {
        name: /Trạng thái đồng bộ dữ liệu Lakehouse/i,
      })
      expect(dialog).toBeInTheDocument()

      await waitFor(() => {
        expect(within(dialog).getByText(/EOD 2026-10-09/i)).toBeInTheDocument()
        expect(within(dialog).getByText(/TTM Q2\/2026/i)).toBeInTheDocument()
        expect(within(dialog).getByText(/DuckDB Read-Only/i)).toBeInTheDocument()
      })

      // Đảm bảo không bị lặp chữ "EOD EOD" hoặc "TTM TTM"
      expect(dialog.textContent).not.toMatch(/EOD\s+EOD/i)
      expect(dialog.textContent).not.toMatch(/TTM\s+TTM/i)

      // Bấm lại vào chính nút Chuông (mô phỏng pointerdown + click) phải đóng sạch Popover
      fireEvent.pointerDown(bellBtn)
      fireEvent.click(bellBtn)
      expect(bellBtn).toHaveAttribute('aria-expanded', 'false')
      expect(
        screen.queryByRole('dialog', { name: /Trạng thái đồng bộ dữ liệu Lakehouse/i })
      ).not.toBeInTheDocument()
    })

    it('Test 2.2: nhấn Escape đóng Popover và trả focus về nút Chuông; mở Ctrl+K tự đóng Popover', async () => {
      vi.spyOn(api, 'getSectorPulse').mockResolvedValue(MOCK_PULSE)
      vi.spyOn(api, 'getLeaderboard').mockResolvedValue(MOCK_8_BANKS)
      vi.spyOn(api, 'getMacroKpis').mockResolvedValue(MOCK_MACRO_KPIS)

      const client = createTestQueryClient()
      render(
        <QueryClientProvider client={client}>
          <ThemeProvider>
            <Header currentTab="overview" />
          </ThemeProvider>
        </QueryClientProvider>
      )

      const bellBtn = screen.getByRole('button', {
        name: /Trạng thái kết nối Lakehouse và thông báo/i,
      })
      bellBtn.focus()
      fireEvent.click(bellBtn)
      expect(bellBtn).toHaveAttribute('aria-expanded', 'true')

      // Nhấn Escape đóng Popover và trả focus về nút Chuông
      fireEvent.keyDown(document, { key: 'Escape' })
      expect(bellBtn).toHaveAttribute('aria-expanded', 'false')
      expect(document.activeElement).toBe(bellBtn)

      // Mở lại Popover rồi nhấn Ctrl+K mở Command Palette -> Popover phải tự đóng
      fireEvent.click(bellBtn)
      expect(bellBtn).toHaveAttribute('aria-expanded', 'true')

      fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
      await waitFor(() => {
        expect(bellBtn).toHaveAttribute('aria-expanded', 'false')
      })
    })

    it('Test 2.3: useMacroKpis chỉ được gọi lười (lazy) khi mở Popover, không gọi lúc Header vừa mount', async () => {
      vi.spyOn(api, 'getSectorPulse').mockResolvedValue(MOCK_PULSE)
      vi.spyOn(api, 'getLeaderboard').mockResolvedValue(MOCK_8_BANKS)
      const macroSpy = vi.spyOn(api, 'getMacroKpis').mockResolvedValue(MOCK_MACRO_KPIS)

      const client = createTestQueryClient()
      render(
        <QueryClientProvider client={client}>
          <ThemeProvider>
            <Header currentTab="technical" />
          </ThemeProvider>
        </QueryClientProvider>
      )

      expect(macroSpy).not.toHaveBeenCalled()

      const bellBtn = screen.getByRole('button', {
        name: /Trạng thái kết nối Lakehouse và thông báo/i,
      })
      fireEvent.click(bellBtn)

      await waitFor(() => {
        expect(macroSpy).toHaveBeenCalledTimes(1)
      })
    })

    it('Test 2.4: MicroTickerRibbon phân trang 4+4 cho phép truy cập đủ 8 mã ngân hàng và ẩn pager khi <= 4 mã', async () => {
      const leaderboardSpy = vi.spyOn(api, 'getLeaderboard').mockResolvedValue(MOCK_8_BANKS)
      const onSelectSymbol = vi.fn()

      const client = createTestQueryClient()
      const { unmount } = render(
        <QueryClientProvider client={client}>
          <MicroTickerRibbon onSelectSymbol={onSelectSymbol} />
        </QueryClientProvider>
      )

      // Trang 1 hiển thị VCB, BID, CTG, TCB
      await waitFor(() => {
        expect(screen.getByRole('button', { name: /Mở mã VCB/i })).toBeInTheDocument()
      })
      expect(screen.getByRole('button', { name: /Mở mã TCB/i })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Mở mã HDB/i })).not.toBeInTheDocument()

      // Bấm nút chuyển sang trang 2 (MBB, VPB, ACB, HDB)
      const nextBtn = screen.getByRole('button', {
        name: /Xem nhóm mã ngân hàng tiếp theo/i,
      })
      fireEvent.click(nextBtn)

      const hdbBtn = await screen.findByRole('button', { name: /Mở mã HDB/i })
      expect(hdbBtn).toBeInTheDocument()
      fireEvent.click(hdbBtn)
      expect(onSelectSymbol).toHaveBeenCalledWith('HDB')

      // Bấm nút quay lại trang 1
      const prevBtn = screen.getByRole('button', {
        name: /Xem nhóm mã ngân hàng trước đó/i,
      })
      fireEvent.click(prevBtn)
      expect(await screen.findByRole('button', { name: /Mở mã VCB/i })).toBeInTheDocument()
      unmount()

      // Khi dữ liệu chỉ có <= 4 mã -> ẩn nút pager
      leaderboardSpy.mockResolvedValueOnce(MOCK_8_BANKS.slice(0, 3))
      const clientSmall = createTestQueryClient()
      render(
        <QueryClientProvider client={clientSmall}>
          <MicroTickerRibbon onSelectSymbol={onSelectSymbol} />
        </QueryClientProvider>
      )
      await waitFor(() => {
        expect(screen.getByRole('button', { name: /Mở mã VCB/i })).toBeInTheDocument()
      })
      expect(
        screen.queryByRole('button', { name: /Xem nhóm mã ngân hàng tiếp theo/i })
      ).not.toBeInTheDocument()
    })
  })

  describe('Module 3: ux-cockpit-feedback (36px Row Lock, Live Filter Status, Simulator Baseline Guard)', () => {
    it('Test 3.1: LeaderboardTable dùng padding py-0.5 và line-height cố định leading-[14px]/leading-[10px] không cắt dấu tiếng Việt', () => {
      render(
        <LeaderboardTable
          items={MOCK_8_BANKS.slice(0, 2)}
          totalBankCount={MOCK_8_BANKS.length}
          medianPb={1.45}
          medianRoe={20.2}
          sortKey="quant_score"
          sortOrder="desc"
          onSortChange={vi.fn()}
          searchQuery=""
          onSearchChange={vi.fn()}
        />
      )

      const vcbBtn = screen.getByRole('button', {
        name: /Mở phân tích ngân hàng VCB/i,
      })
      expect(vcbBtn.className).toContain('leading-[14px]')
      const bankCell = vcbBtn.closest('td')
      expect(bankCell?.className).toContain('py-0.5')
      expect(bankCell?.className).not.toContain('overflow-hidden')
    })

    it('Test 3.2: OverviewPage chỉ phát thông báo aria-live="polite" sau khi người dùng tương tác lọc chéo', async () => {
      vi.spyOn(api, 'getSectorPulse').mockResolvedValue(MOCK_PULSE)
      vi.spyOn(api, 'getLeaderboard').mockResolvedValue(MOCK_8_BANKS)
      vi.spyOn(api, 'getMovers').mockResolvedValue({
        gainers: [],
        losers: [],
        volume_leaders: [],
      })
      vi.spyOn(api, 'getMacroKpis').mockResolvedValue(MOCK_MACRO_KPIS)

      const client = createTestQueryClient()
      render(
        <QueryClientProvider client={client}>
          <ThemeProvider>
            <OverviewPage onNavigateToSymbol={vi.fn()} />
          </ThemeProvider>
        </QueryClientProvider>
      )

      await waitFor(() => {
        expect(screen.getByText(/Quốc doanh \(Big 4\)/i)).toBeInTheDocument()
      })

      const liveRegion = screen.getByTestId('cockpit-filter-live-status')
      expect(liveRegion).toHaveAttribute('aria-live', 'polite')
      // Lúc mới nạp trang xong chưa lọc, vùng thông báo phải trống
      expect(liveRegion.textContent).toBe('')

      // Người dùng bấm lọc "Quốc doanh (Big 4)" (3 mã VCB, BID, CTG trên tổng 8 mã mock)
      const big4Btn = screen.getByRole('button', { name: /Quốc doanh \(Big 4\)/i })
      fireEvent.click(big4Btn)

      await waitFor(() => {
        expect(liveRegion.textContent).toContain('Đang lọc: 3 trên 8 ngân hàng')
      })

      // Người dùng bấm "Xóa toàn bộ bộ lọc"
      const resetBtn = screen.getByRole('button', { name: /Xóa toàn bộ bộ lọc/i })
      fireEvent.click(resetBtn)

      await waitFor(() => {
        expect(liveRegion.textContent).toContain('Đã khôi phục hiển thị toàn bộ 8 ngân hàng')
      })
    })

    it('Test 3.3: SymbolValuationSimulator khóa nút Đặt lại P/B thực khi ở mức gốc (< 0.015) và gắn đầy đủ ARIA cho slider', () => {
      render(
        <SymbolValuationSimulator
          symbol="TCB"
          closePrice={24.35}
          currentPb={1.18}
          roePct={16.8}
          sectorMedianPb={1.45}
        />
      )

      const slider = screen.getByRole('slider', { name: /Giả lập P\/B mục tiêu/i })
      expect(slider).toHaveAttribute('aria-valuemin', '0.4')
      expect(slider).toHaveAttribute('aria-valuemax', '3.5')
      expect(slider).toHaveAttribute('aria-valuenow', '1.18')
      expect(slider.getAttribute('aria-valuetext')).toContain('1.18x P/B')
      expect(slider.getAttribute('aria-valuetext')).toContain('nghìn VND')

      const resetBtn = screen.getByRole('button', { name: /Đặt lại P\/B thực/i })
      expect(resetBtn).toBeDisabled()

      // Kéo slider lên 1.85x
      fireEvent.change(slider, { target: { value: '1.85' } })
      expect(resetBtn).not.toBeDisabled()
      expect(slider).toHaveAttribute('aria-valuenow', '1.85')

      // Bấm nút Đặt lại P/B thực -> quay về 1.18x và disabled trở lại
      fireEvent.click(resetBtn)
      expect(resetBtn).toBeDisabled()
    })
  })

  describe('Module 4: ux-theme-parity (System-first Theme Hydration & Ctrl+Shift+L Shortcut)', () => {
    const ThemeProbe: React.FC = () => {
      const { theme } = useTheme()
      return <span data-testid="active-theme">{theme}</span>
    }

    it('Test 4.1: ThemeProvider fallback an toàn về light khi localStorage rỗng và window.matchMedia là undefined', () => {
      const originalMatchMedia = window.matchMedia
      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: undefined,
      })

      render(
        <ThemeProvider>
          <ThemeProbe />
        </ThemeProvider>
      )

      expect(screen.getByTestId('active-theme').textContent).toBe('light')

      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: originalMatchMedia,
      })
    })

    it('Test 4.2: ThemeProvider khởi tạo theo prefers-color-scheme: dark khi localStorage chưa lưu', () => {
      const originalMatchMedia = window.matchMedia
      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: vi.fn().mockImplementation((query: string) => ({
          matches: query.includes('prefers-color-scheme: dark'),
          media: query,
          onchange: null,
          addListener: vi.fn(),
          removeListener: vi.fn(),
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
          dispatchEvent: vi.fn(),
        })),
      })

      render(
        <ThemeProvider>
          <ThemeProbe />
        </ThemeProvider>
      )

      expect(screen.getByTestId('active-theme').textContent).toBe('dark')
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

      Object.defineProperty(window, 'matchMedia', {
        writable: true,
        configurable: true,
        value: originalMatchMedia,
      })
    })

    it('Test 4.3: nhấn phím tắt Ctrl+Shift+L chuyển đổi qua lại giữa giao diện Sáng và Tối', () => {
      const client = createTestQueryClient()
      render(
        <QueryClientProvider client={client}>
          <ThemeProvider>
            <ThemeProbe />
            <BankCommandPalette currentTab="overview" />
          </ThemeProvider>
        </QueryClientProvider>
      )

      expect(screen.getByTestId('active-theme').textContent).toBe('light')

      fireEvent.keyDown(window, { key: 'L', ctrlKey: true, shiftKey: true })
      expect(screen.getByTestId('active-theme').textContent).toBe('dark')

      fireEvent.keyDown(window, { key: 'l', ctrlKey: true, shiftKey: true })
      expect(screen.getByTestId('active-theme').textContent).toBe('light')
    })

    it('Test 4.4: OverviewMacroRail hiển thị nhãn phạm vi Toàn hệ thống và vẽ đường cong Liên ngân hàng ON 30 ngày biến thiên thực tế (không bị phẳng do LOCF)', async () => {
      vi.spyOn(api, 'getMacroKpis').mockResolvedValue({
        as_of_date: '2026-10-29',
        kpis: [
          {
            indicator_code: 'SBV_REFINANCING',
            indicator_name: 'Lãi suất Tái cấp vốn NHNN',
            current_value: 4.5,
            unit: '%',
            status_badge: 'Ổn định',
          },
          {
            indicator_code: 'VNIBOR_ON',
            indicator_name: 'Lãi suất Liên ngân hàng Qua đêm',
            current_value: 7.7,
            unit: '%',
            status_badge: 'Căng thẳng thanh khoản',
          },
        ],
      })
      vi.spyOn(api, 'getMacroIndicators').mockResolvedValue({
        total_records: 4,
        selected_indicators: null,
        latest: {
          date: '2026-10-29',
          date_key: 20261029,
          refinancing_rate: 4.5,
          discount_rate: null,
          omo_rate: null,
          interbank_on: 7.7,
          vn10y: 4.577,
          usd_vnd_central: 25152,
          usd_vnd_vcb_sell: 25465,
          usd_vnd_spread: 313,
          credit_growth_ytd: null,
          m2_growth_yoy: 5.68,
          cpi_yoy: 5.08,
        },
        records: [
          { date: '2026-09-30', date_key: 20260930, interbank_on: 6.31 },
          { date: '2026-10-15', date_key: 20261015, interbank_on: 6.53 },
          { date: '2026-10-27', date_key: 20261027, interbank_on: 7.43 },
          { date: '2026-10-29', date_key: 20261029, interbank_on: 7.7 },
        ],
      })

      const client = createTestQueryClient()
      render(
        <QueryClientProvider client={client}>
          <OverviewMacroRail pulse={MOCK_PULSE} bankCount={3} tiled />
        </QueryClientProvider>
      )

      expect(await screen.findByText('2026-10-29')).toBeInTheDocument()
      expect(screen.getByText(/Toàn hệ thống/i)).toBeInTheDocument()
      expect(screen.getByText(/Biên:\s*6\.31%\s*–\s*7\.70%/i)).toBeInTheDocument()

      const svg = screen.getByLabelText('Xu hướng lãi suất qua đêm 30 ngày')
      const paths = svg.querySelectorAll('path')
      expect(paths.length).toBeGreaterThanOrEqual(2)
      const strokePathD = paths[1].getAttribute('d') ?? ''
      // Không được là đường ngang phẳng y=21.0 cho mọi điểm
      expect(strokePathD).not.toBe('M 0.0 21.0 L 73.3 21.0 L 146.7 21.0 L 220.0 21.0')
      expect(strokePathD).toContain('M 0.0 38.0')
      expect(strokePathD).toContain('220.0 4.0')
    })
  })
})
