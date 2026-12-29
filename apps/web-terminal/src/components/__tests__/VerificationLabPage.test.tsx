import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { resolveRouteFromLocation } from '../../App'
import { ThemeProvider } from '../../context/ThemeContext'
import { VerificationLabPage } from '../ta-lab/VerificationLabPage'

vi.mock('echarts-for-react/lib/core', () => ({
  default: () => <div data-testid="echarts-mock" />,
}))

const {
  mockRegistry,
  mockScorecard,
  mockCompare,
  mockCrossStock,
  mockStudioResult,
} = vi.hoisted(() => ({
  mockRegistry: {
    total_models: 2,
    schools: [
      {
        school_id: 'S01_MA',
        code: 'MA',
        name_en: 'Moving Averages',
        name_vi: 'Trung bình động',
        expected_count: 9,
        core_reference: 'Murphy (1999)',
      },
      {
        school_id: 'S02_TREND',
        code: 'TREND',
        name_en: 'Trend Following',
        name_vi: 'Theo xu hướng',
        expected_count: 8,
        core_reference: 'Murphy (1999)',
      },
    ],
    models: [
      {
        model_id: 'MA_SMA_CROSS',
        school_id: 'S01_MA',
        school_code: 'MA',
        school_name_en: 'Moving Averages',
        school_name_vi: 'Trung bình động',
        name: 'Golden Cross SMA',
        name_vi: 'Giao cắt Vàng SMA 20/50',
        category: 'TREND_SIGNAL',
        formula_summary: 'SMA(close, 20) > SMA(close, 50)',
        default_params: { fast: 20, slow: 50 },
        param_grid: [{ fast: 20, slow: 50 }],
        literature_ref: 'Murphy (1999), Ch. 9',
        warmup_bars: 50,
        is_causal: true,
        requires_cross_stock: false,
        description_vi: 'Xác định xu hướng trung hạn bằng giao cắt SMA 20 và SMA 50.',
        pitfalls_vi: 'Dễ bị nhiễu whipsaw trong thị trường đi ngang.',
        tags: ['SMA', 'Crossover'],
      },
      {
        model_id: 'TREND_MACD_SIGNAL',
        school_id: 'S02_TREND',
        school_code: 'TREND',
        school_name_en: 'Trend Following',
        school_name_vi: 'Theo xu hướng',
        name: 'MACD Signal',
        name_vi: 'MACD (12, 26, 9)',
        category: 'TREND_SIGNAL',
        formula_summary: 'EMA(close, 12) - EMA(close, 26) > EMA(diff, 9)',
        default_params: { fast: 12, slow: 26, signal: 9 },
        param_grid: [{ fast: 12, slow: 26, signal: 9 }],
        literature_ref: 'Murphy (1999), Ch. 9',
        warmup_bars: 35,
        is_causal: true,
        requires_cross_stock: false,
        description_vi: 'Hội tụ phân kỳ trung bình động MACD.',
        pitfalls_vi: 'Độ trễ cố hữu khi đảo chiều đột ngột.',
        tags: ['MACD'],
      },
    ],
  },
  mockScorecard: {
    symbol: 'VCB',
    timeframe: '1D',
    horizon: 5,
    regime: 'ALL',
    total_rows: 2,
    verified_survivors: 1,
    marginal_edges: 0,
    snooping_noise: 1,
    insufficient_data: 0,
    consensus: {
      symbol: 'VCB',
      timeframe: '1D',
      horizon: 5,
      total_models: 2,
      bullish_count: 1,
      bearish_count: 1,
      neutral_count: 0,
      verified_bullish_count: 1,
      verified_bearish_count: 0,
      verified_weighted_score: 0.72,
      regime_label: 'ALL',
      consensus_label_vi: 'Đồng Thuận Mua Có Kiểm Chứng',
      summary_vi: '1 mô hình vượt chuẩn Hansen SPA + MCS 90% + FDR < 0.10 đang báo Mua.',
      school_breakdown: [
        {
          school_id: 'S01_MA',
          school_code: 'MA',
          school_name_vi: 'Trung bình động',
          bullish: 1,
          bearish: 0,
          neutral: 0,
          verified_survivors: 1,
        },
      ],
      top_bullish_drivers: [
        {
          model_id: 'MA_SMA_CROSS',
          name_vi: 'Giao cắt Vàng SMA 20/50',
          verdict_badge: 'VERIFIED_SURVIVOR',
          sharpe: 1.45,
          fdr_q_value: 0.032,
          expectancy_bps: 42.5,
        },
      ],
      top_bearish_drivers: [],
    },
    rows: [
      {
        symbol: 'VCB',
        timeframe: '1D',
        horizon: 5,
        regime: 'ALL',
        model_id: 'MA_SMA_CROSS',
        school_id: 'S01_MA',
        school_code: 'MA',
        name_vi: 'Giao cắt Vàng SMA 20/50',
        n_bars: 500,
        last_bar_time: '2026-10-09T00:00:00',
        last_signal: 1,
        n_signals: 25,
        n_trades: 24,
        n_blocked_microstructure: 1,
        win_rate: 0.625,
        bear_warning_accuracy: 0.55,
        gross_mean_return: 0.0078,
        net_mean_return: 0.0043,
        net_median_return: 0.0039,
        expectancy_bps: 42.5,
        payoff_ratio: 1.65,
        profit_factor: 2.1,
        sharpe_annualized: 1.45,
        max_drawdown: 0.082,
        buy_hold_return: 0.14,
        excess_vs_bh: 0.05,
        spa_vs_bh_pvalue: 0.041,
        spa_vs_cash_pvalue: 0.018,
        mcs_pvalue: 0.85,
        in_mcs_90: true,
        raw_hac_tstat: 2.65,
        raw_hac_pvalue: 0.008,
        fdr_q_value: 0.032,
        pi0_estimate: 0.72,
        cscv_pbo: 0.18,
        verdict_badge: 'VERIFIED_SURVIVOR',
      },
      {
        symbol: 'VCB',
        timeframe: '1D',
        horizon: 5,
        regime: 'ALL',
        model_id: 'TREND_MACD_SIGNAL',
        school_id: 'S02_TREND',
        school_code: 'TREND',
        name_vi: 'MACD (12, 26, 9)',
        n_bars: 500,
        last_bar_time: '2026-10-09T00:00:00',
        last_signal: -1,
        n_signals: 38,
        n_trades: 36,
        n_blocked_microstructure: 0,
        win_rate: 0.44,
        bear_warning_accuracy: 0.45,
        gross_mean_return: 0.001,
        net_mean_return: -0.0025,
        net_median_return: -0.002,
        expectancy_bps: -25.0,
        payoff_ratio: 0.85,
        profit_factor: 0.78,
        sharpe_annualized: -0.45,
        max_drawdown: 0.19,
        buy_hold_return: 0.14,
        excess_vs_bh: -0.09,
        spa_vs_bh_pvalue: 0.72,
        spa_vs_cash_pvalue: 0.81,
        mcs_pvalue: 0.04,
        in_mcs_90: false,
        raw_hac_tstat: -0.9,
        raw_hac_pvalue: 0.36,
        fdr_q_value: 0.68,
        pi0_estimate: 0.72,
        cscv_pbo: 0.65,
        verdict_badge: 'SNOOPING_NOISE',
      },
    ],
  },
  mockCompare: {
    symbol: 'VCB',
    timeframe: '1D',
    horizon: 5,
    model_a: {
      model_id: 'MA_SMA_CROSS',
      name_vi: 'Giao cắt Vàng SMA 20/50',
      n_trades: 24,
      win_rate: 0.625,
      expectancy_bps: 42.5,
      sharpe_annualized: 1.45,
      max_drawdown: 0.082,
      total_net_return: 0.19,
    },
    model_b: {
      model_id: 'TREND_MACD_SIGNAL',
      name_vi: 'MACD (12, 26, 9)',
      n_trades: 36,
      win_rate: 0.44,
      expectancy_bps: -25.0,
      sharpe_annualized: -0.45,
      max_drawdown: 0.19,
      total_net_return: -0.05,
    },
    buy_hold_return: 0.14,
    dm_stat: 2.34,
    p_value: 0.019,
    mean_diff_bps: 67.5,
    hac_lag: 4,
    n_obs: 500,
    verdict: 'A_OUTPERFORMS_B',
    verdict_vi: 'Mô hình A vượt trội B có ý nghĩa thống kê (p < 0.05)',
    equity_curve: [
      { bar_time: '2026-10-01', equity_a: 100.0, equity_b: 100.0, equity_bh: 100.0 },
      { bar_time: '2026-10-09', equity_a: 119.0, equity_b: 95.0, equity_bh: 114.0 },
    ],
  },
  mockCrossStock: {
    timeframe: '1D',
    rrg: [
      {
        timeframe: '1D',
        symbol: 'VCB',
        bar_time: '2026-10-09',
        rs_ratio: 102.4,
        rs_momentum: 101.8,
        quadrant: 'LEADING',
        relative_return_20d: 0.042,
        trail: [{ bar_time: '2026-10-09', rs_ratio: 102.4, rs_momentum: 101.8 }],
      },
    ],
    lead_lag: [
      {
        timeframe: '1D',
        leader: 'VCB',
        follower: 'ACB',
        lag: 1,
        correlation: 0.342,
        predictive_beta: 0.415,
        t_stat: 3.12,
        n_obs: 480,
      },
    ],
    pair_spreads: [
      {
        timeframe: '1D',
        symbol_a: 'VCB',
        symbol_b: 'BID',
        correlation: 0.84,
        current_zscore: 2.15,
        signal_direction: 'SHORT_VCB_LONG_BID',
        mean_reversion_hit_rate_5d: 0.68,
        n_events: 19,
      },
    ],
  },
  mockStudioResult: {
    formula_expr: 'cross_above(ema(close, fast), sma(close, slow))',
    symbol: 'VCB',
    timeframe: '1D',
    horizon: 5,
    n_grid_evaluated: 4,
    best_params: { fast: 12, slow: 26 },
    n_trades: 21,
    win_rate: 0.57,
    expectancy_bps: 28.4,
    sharpe_annualized: 1.12,
    max_drawdown: 0.09,
    spa_p_value: 0.062,
    cscv_pbo: 0.24,
    verdict: 'MARGINAL_EDGE',
    elapsed_ms: 48.2,
    grid_results: [
      {
        params: { fast: 12, slow: 26 },
        n_trades: 21,
        win_rate: 0.57,
        expectancy_bps: 28.4,
        sharpe_annualized: 1.12,
        max_drawdown: 0.09,
      },
    ],
  },
}))

vi.mock('../../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../../api')>()
  return {
    ...actual,
    api: {
      ...actual.api,
      taLab: {
        getRegistry: vi.fn().mockResolvedValue(mockRegistry),
        getScorecard: vi.fn().mockResolvedValue(mockScorecard),
        getCompare: vi.fn().mockResolvedValue(mockCompare),
        getCrossStock: vi.fn().mockResolvedValue(mockCrossStock),
        evaluateFormula: vi.fn().mockResolvedValue(mockStudioResult),
        getForecast: vi.fn().mockResolvedValue({
          symbol: 'VCB',
          timeframe: '1D',
          horizon: 5,
          selected_model_id: 'ENSEMBLE_QUANTILE',
          models: [
            {
              symbol: 'VCB',
              timeframe: '1D',
              horizon: 5,
              model_id: 'ENSEMBLE_QUANTILE',
              model_name_vi: 'Tổ Hợp Thích Nghi (Ensemble + ACI)',
              n_oos_evals: 32,
              rmse_bps: 245.1,
              mae_bps: 188.4,
              directional_accuracy: 0.5625,
              pinball_loss_bps: 74.2,
              coverage_80: 0.8125,
              dm_stat_vs_rw: 1.85,
              dm_pvalue_vs_rw: 0.0643,
              beats_random_walk: true,
              last_close: 56.7,
              pred_return_median_bps: 42.0,
              pred_price_q10: 54.2,
              pred_price_q25: 55.6,
              pred_price_q50: 56.94,
              pred_price_q75: 58.1,
              pred_price_q90: 59.5,
              expected_vol_annualized: 0.215,
              vol_regime: 'NORMAL',
              last_bar_time: '2026-11-13',
            },
            {
              symbol: 'VCB',
              timeframe: '1D',
              horizon: 5,
              model_id: 'RW_BASELINE',
              model_name_vi: 'Bước Đi Ngẫu Nhiên (Random Walk Chuẩn)',
              n_oos_evals: 32,
              rmse_bps: 270.0,
              mae_bps: 210.0,
              directional_accuracy: 0.5,
              pinball_loss_bps: 81.0,
              coverage_80: 0.7812,
              dm_stat_vs_rw: 0.0,
              dm_pvalue_vs_rw: 1.0,
              beats_random_walk: false,
              last_close: 56.7,
              pred_return_median_bps: 0.0,
              pred_price_q10: 54.0,
              pred_price_q25: 55.4,
              pred_price_q50: 56.7,
              pred_price_q75: 58.0,
              pred_price_q90: 59.4,
              expected_vol_annualized: 0.215,
              vol_regime: 'NORMAL',
              last_bar_time: '2026-11-13',
            },
          ],
          fan_chart: [
            {
              symbol: 'VCB',
              timeframe: '1D',
              horizon: 5,
              model_id: 'ENSEMBLE_QUANTILE',
              step_index: 0,
              bar_label: '2026-11-13',
              actual_close: 56.7,
              oos_pred_close: null,
              q10: 56.7,
              q25: 56.7,
              q50: 56.7,
              q75: 56.7,
              q90: 56.7,
            },
            {
              symbol: 'VCB',
              timeframe: '1D',
              horizon: 5,
              model_id: 'ENSEMBLE_QUANTILE',
              step_index: 5,
              bar_label: 'T+5',
              actual_close: null,
              oos_pred_close: null,
              q10: 54.2,
              q25: 55.6,
              q50: 56.94,
              q75: 58.1,
              q90: 59.5,
            },
          ],
        }),
      },
    },
  }
})

function renderLab(symbol = 'VCB') {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })
  const onSelectSymbol = vi.fn()
  const utils = render(
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <VerificationLabPage symbol={symbol} onSelectSymbol={onSelectSymbol} />
      </QueryClientProvider>
    </ThemeProvider>
  )
  return { ...utils, onSelectSymbol }
}

describe('SPEC_19 VerificationLabPage & Deep-Link Routing', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('resolves /ta-lab and /dashboard/ta-lab/:symbol routes cleanly', () => {
    expect(resolveRouteFromLocation('/ta-lab', '')).toEqual({
      isLanding: false,
      activeTab: 'ta-lab',
      selectedSymbol: undefined,
    })
    expect(resolveRouteFromLocation('/dashboard/ta-lab/VCB', '')).toEqual({
      isLanding: false,
      activeTab: 'ta-lab',
      selectedSymbol: 'VCB',
    })
  })

  it('renders scorecard consensus, opens whitebox formula modal, and switches all 4 lab sub-tabs', async () => {
    renderLab('VCB')

    await waitFor(() => {
      expect(screen.getByText('Đồng Thuận Mua Có Kiểm Chứng')).toBeInTheDocument()
    })
    expect(screen.getByTestId('ta-data-as-of-bar')).toBeInTheDocument()
    expect(screen.getByText(/Giá mở cửa t\+1/i)).toBeInTheDocument()

    // Scorecard rows displayed & Multi-Model comparison visualization rendered
    expect(screen.getByTestId('ta-multi-model-compare-chart')).toBeInTheDocument()
    expect(screen.getByText(/So Sánh Nhanh 65 Mô Hình/i)).toBeInTheDocument()
    fireEvent.click(screen.getByText('Theo 10 Nhóm Mô Hình'))
    fireEvent.click(screen.getByText('Biểu đồ Phân tán (Rủi ro – Kỳ vọng)'))
    expect(screen.getAllByText('Giao cắt Vàng SMA 20/50').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Đạt kiểm định').length).toBeGreaterThan(0)

    // Open Whitebox detail modal
    fireEvent.click(screen.getByLabelText('Chi tiết MA_SMA_CROSS'))
    await waitFor(() => {
      expect(screen.getByRole('dialog')).toBeInTheDocument()
    })
    expect(screen.getByText('SMA(close, 20) > SMA(close, 50)')).toBeInTheDocument()
    expect(screen.getByText('Murphy (1999), Ch. 9')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Đóng chi tiết mô hình'))

    // Switch to Diebold-Mariano Compare sub-tab
    fireEvent.click(screen.getByText('So Sánh 2 Mô Hình'))
    await waitFor(() => {
      expect(screen.getByText(/Mô hình A vượt trội B có ý nghĩa thống kê/i)).toBeInTheDocument()
    })
    expect(screen.getByTestId('echarts-mock')).toBeInTheDocument()

    // Switch to Cross-Stock Intermarket sub-tab
    fireEvent.click(screen.getByText(/Sức Mạnh Nhóm & Tương Quan Cặp/i))
    await waitFor(() => {
      expect(screen.getByText('VCB / BID')).toBeInTheDocument()
    })
    expect(screen.getAllByTestId('echarts-mock').length).toBeGreaterThan(0)

    expect(screen.queryByText('Tự Viết Công Thức')).not.toBeInTheDocument()

    // Switch to Tab 5: Walk-Forward Time-Series Forecast
    fireEvent.click(screen.getByText('Dự Báo Xu Hướng'))
    await waitFor(() => {
      expect(screen.getByTestId('ta-forecast-panel')).toBeInTheDocument()
    })
    expect(screen.getAllByText(/Tổ Hợp Thích Nghi/i).length).toBeGreaterThan(0)
    expect(screen.getByText(/Vượt Random Walk/i)).toBeInTheDocument()
  })

  it('removes disabled 1m timeframe placeholder and keeps h1 at base+ hierarchy', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <ThemeProvider>
        <QueryClientProvider client={qc}>
          <VerificationLabPage symbol="VCB" onSelectSymbol={vi.fn()} />
        </QueryClientProvider>
      </ThemeProvider>
    )

    expect(screen.queryByText(/^1m$/)).not.toBeInTheDocument()
    expect(screen.queryByTitle(/Khung 1m hiện chỉ có 5 nến/i)).not.toBeInTheDocument()
    const heading = screen.getByRole('heading', { level: 1 })
    expect(heading.className).toMatch(/text-(?:base|lg|xl|2xl)/)
  })
})
