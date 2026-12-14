import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { ThemeProvider } from '../../context/ThemeContext'
import { DayNightSwitch } from '../DayNightSwitch'
import { Sidebar } from '../Sidebar'
import { KeyboardShortcutsModal } from '../KeyboardShortcutsModal'
import { LeaderboardTable } from '../LeaderboardTable'
import TaForecastPanel from '../ta-lab/TaForecastPanel'
import type { BankLeaderboardItem, TaForecastResponse } from '../../api'

vi.mock('echarts-for-react/lib/core', () => ({
  default: () => <div data-testid="echarts-mock" />,
}))

vi.mock('../../queries/useTaLab', () => ({
  useTaForecast: () => ({
    data: sampleForecast,
    isLoading: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
}))

const sampleBanks = [
  {
    symbol: 'VCB',
    bank_name: 'Ngân hàng TMCP Ngoại thương Việt Nam',
    exchange: 'HOSE',
    close: 92500,
    daily_change_pct: 1.42,
    market_cap: 517000000000000,
    pb: 2.85,
    pe: 14.2,
    roe: 20.4,
    nim: 3.15,
    casa: 34.8,
    npl: 0.98,
    quant_score: 88.4,
    volume: 1850000,
    sparkline_prices: [90100, 90800, 91200, 92500],
  },
] as unknown as BankLeaderboardItem[]

const sampleForecast = {
  symbol: 'TCB',
  timeframe: '1D',
  as_of_date: '2026-11-13',
  horizon_days: 5,
  n_eval_windows: 20,
  target_date: '2026-11-20',
  alpha_target: 0.2,
  selected_model_id: 'RIDGE_MACRO',
  models: [
    {
      model_id: 'RIDGE_MACRO',
      model_name_vi: 'Hồi quy Ridge (Giá + Vĩ mô)',
      family: 'LINEAR_MACRO',
      description_vi: 'Kết hợp biến giá và vĩ mô',
      horizon_days: 5,
      n_windows: 20,
      rmse_bps: 185.4,
      mae_bps: 142.1,
      directional_accuracy: 0.65,
      dm_stat_vs_rw: 2.15,
      dm_p_value_vs_rw: 0.031,
      coverage_80: 0.82,
      interval_width_bps: 420.5,
      predicted_return_bps: 112.0,
      last_close: 24500,
      pred_price_q10: 24250,
      pred_price_q50: 24775,
      pred_price_q90: 25300,
      expected_vol_annualized: 0.24,
      vol_regime: 'NORMAL',
      is_best_rmse: true,
      feature_importances: [{ feature: 'ret_5d', weight: 0.42 }],
    },
  ],
  fan_chart: [
    {
      date: '2026-11-16',
      actual_close: 24500,
      oos_pred_close: 24560,
      q10: 24380,
      q25: 24450,
      q50: 24560,
      q75: 24680,
      q90: 24790,
      is_future: false,
    },
  ],
  caveat_vi: 'Dữ liệu thử nghiệm',
} as unknown as TaForecastResponse

describe('Kestro Motion & Interactive UX Upgrade (TDD)', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('DayNightSwitch uses document.startViewTransition when supported and reduced-motion is off', () => {
    const animateMock = vi.fn()
    const readyPromise = Promise.resolve()
    const startViewTransitionMock = vi.fn((cb: () => void) => {
      cb()
      return { ready: readyPromise }
    })
    Object.defineProperty(document, 'startViewTransition', {
      configurable: true,
      value: startViewTransitionMock,
    })
    Object.defineProperty(document.documentElement, 'animate', {
      configurable: true,
      value: animateMock,
    })
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }))

    render(
      <ThemeProvider>
        <DayNightSwitch compact={true} />
      </ThemeProvider>
    )

    const sw = screen.getByRole('switch')
    fireEvent.click(sw, { clientX: 900, clientY: 24 })
    expect(startViewTransitionMock).toHaveBeenCalledTimes(1)

    delete (document as unknown as Record<string, unknown>).startViewTransition
  })

  it('Sidebar toggles expand/collapse on "[" key outside inputs and ignores "[" inside inputs', () => {
    const onTabChange = vi.fn()
    render(
      <div>
        <input aria-label="Tìm kiếm thử" />
        <Sidebar activeTab="overview" onTabChange={onTabChange} selectedSymbol="TCB" initialExpanded={true} />
      </div>
    )

    const rail = document.querySelector('.u040-rail')
    expect(rail).toHaveClass('is-wide')

    const input = screen.getByLabelText('Tìm kiếm thử')
    fireEvent.keyDown(input, { key: '[' })
    expect(rail).toHaveClass('is-wide')

    fireEvent.keyDown(window, { key: '[' })
    expect(rail).not.toHaveClass('is-wide')
  })

  it('KeyboardShortcutsModal renders all Kestro & Terminal shortcuts and closes on Escape', () => {
    const onClose = vi.fn()
    render(<KeyboardShortcutsModal isOpen={true} onClose={onClose} />)

    const dialog = screen.getByRole('dialog')
    expect(dialog).toBeInTheDocument()
    expect(screen.getByText('[')).toBeInTheDocument()
    expect(screen.getByText('?')).toBeInTheDocument()

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('TaForecastPanel renders Visual Range Meter with q10, last_close, q50, and q90 markers', () => {
    render(
      <ThemeProvider>
        <TaForecastPanel symbol="TCB" timeframe="1D" horizon={5} />
      </ThemeProvider>
    )
    const meter = screen.getByTestId('forecast-range-meter')
    expect(meter).toBeInTheDocument()
    expect(meter).toHaveTextContent('q10')
    expect(meter).toHaveTextContent('q50')
    expect(meter).toHaveTextContent('q90')
  })

  it('LeaderboardTable opens Quick Look Modal without firing row navigation', () => {
    const onSelectSymbol = vi.fn()
    render(
      <LeaderboardTable
        items={sampleBanks}
        onSelectSymbol={onSelectSymbol}
        totalBankCount={27}
      />
    )

    const quickLookBtn = screen.getByRole('button', { name: /Xem nhanh VCB/i })
    fireEvent.click(quickLookBtn)

    expect(onSelectSymbol).not.toHaveBeenCalled()
    const modal = screen.getByRole('dialog', { name: /Xem nhanh VCB/i })
    expect(modal).toBeInTheDocument()
    expect(modal).toHaveTextContent('2.85')
  })
})
