"""
test_macro_feature_engine.py - Unit test suite for Geometric Compounding Sharpe Ratio,
Point-in-Time Dual-Calendar As-Of Join, and Macro Beta Factor Sensitivity.

Contracts:
- SPEC_10: Macro Factors & Monetary Policy Spec (SSOT)
- SPEC_07: contracts/03_gold_features.sql (gold.bank_features)
- Quantitative Standards: Marcos López de Prado (Advances in Financial Machine Learning)
"""

import pytest
import pandas as pd
import numpy as np

# We import the functions and classes to be implemented in Green Phase
from src.layer3_gold_analytics.macro_feature_engine import (
    calculate_geometric_daily_rf,
    calculate_dynamic_sharpe_ratio,
    as_of_join_dual_calendar_macro,
)


def test_geometric_daily_rf_compounding():
    """
    Validates geometric daily risk-free rate:
    r_f_daily = (1 + VN10Y / 100)^(1 / 252) - 1.
    Crucial Property:
    Compounding 252 trading days must EQUAL the annualized VN10Y yield exactly (error < 1e-7).
    """
    vn10y_yields = [2.50, 4.00, 6.50, 8.20, 12.00]
    for y in vn10y_yields:
        r_f_daily = calculate_geometric_daily_rf(y, annual_sessions=252)
        
        # Verify exact mathematical inverse
        annualized_check = ((1.0 + r_f_daily) ** 252 - 1.0) * 100.0
        assert annualized_check == pytest.approx(y, abs=1e-6)

        # Contrast with arithmetic division (which inflates compounding yield)
        r_f_arithmetic = (y / 100.0) / 252.0
        assert r_f_daily < r_f_arithmetic  # Geometric must be strictly lower than arithmetic for positive y


def test_dynamic_annualized_sharpe_ratio():
    """
    Verifies Annualized Sharpe Ratio calculation:
    SR = (mean(log_return) - mean(r_f_daily)) / std(log_return) * sqrt(252).
    """
    np.random.seed(42)
    # 60 days of daily log returns for a high-quality bank (mean ~ 15% annualized, vol ~ 20%)
    daily_returns = np.random.normal(loc=0.15 / 252, scale=0.20 / np.sqrt(252), size=60)
    # VN10Y yield around 3.5%
    vn10y_series = np.full(60, 3.50)

    sr = calculate_dynamic_sharpe_ratio(daily_returns, vn10y_series, annual_sessions=252)
    
    # Calculate expected by hand
    r_f_daily = (1.0 + 3.50 / 100.0) ** (1.0 / 252.0) - 1.0
    mean_excess = np.mean(daily_returns) - r_f_daily
    std_excess = np.std(daily_returns, ddof=1)
    expected_sr = (mean_excess / std_excess) * np.sqrt(252)

    assert sr == pytest.approx(expected_sr, abs=1e-5)


def test_dual_calendar_asof_join_zero_data_loss():
    """
    Verifies that when HOSE equity market is closed (holiday), but HNX bond market is open,
    the next trading session of the bank stock receives the latest HNX yield without
    any data loss or lookahead bias (t_macro <= t_bar).
    """
    # Calendar scenario:
    # 2026-09-01 (Tue): HOSE open, HNX open
    # 2026-09-02 (Wed): National Day - HOSE closed, HNX closed
    # 2026-09-03 (Thu): HOSE closed (Holiday extension), BUT HNX open (trading session occurs)
    # 2026-09-04 (Fri): HOSE open, HNX open

    equity_bars = pd.DataFrame([
        {"symbol": "VCB", "timestamp": "2026-09-01 15:00:00", "date": "2026-09-01", "close": 90.0},
        # Notice: No equity bar on 2026-09-03 because HOSE was closed
        {"symbol": "VCB", "timestamp": "2026-09-04 15:00:00", "date": "2026-09-04", "close": 91.5},
    ])

    macro_daily = pd.DataFrame([
        {"date": "2026-09-01", "vn10y": 2.80, "effective_date": "2026-09-01 15:00:00"},
        # HNX bond traded on 2026-09-03!
        {"date": "2026-09-03", "vn10y": 2.95, "effective_date": "2026-09-03 15:00:00"},
        {"date": "2026-09-04", "vn10y": 2.92, "effective_date": "2026-09-04 15:00:00"},
    ])

    enriched_bars = as_of_join_dual_calendar_macro(equity_bars, macro_daily)

    # Assertions:
    assert len(enriched_bars) == 2  # VCB bars preserved
    # Row 0: 2026-09-01 takes 2.80
    assert enriched_bars.iloc[0]["macro_vn10y_yield"] == 2.80
    # Row 1: 2026-09-04 takes 2.92 (same-day EOD)
    assert enriched_bars.iloc[1]["macro_vn10y_yield"] == 2.92
    
    # Now simulate if 2026-09-04 HNX had no trade, it MUST seamlessly fall back to 2026-09-03 (2.95)
    macro_daily_missing_fri = pd.DataFrame([
        {"date": "2026-09-01", "vn10y": 2.80, "effective_date": "2026-09-01 15:00:00"},
        {"date": "2026-09-03", "vn10y": 2.95, "effective_date": "2026-09-03 15:00:00"},
    ])
    enriched_fallback = as_of_join_dual_calendar_macro(equity_bars, macro_daily_missing_fri)
    # Crucial assertion: Row 1 gets 2.95 from Thursday HNX session (not 2.80 from Tuesday)!
    assert enriched_fallback.iloc[1]["macro_vn10y_yield"] == 2.95
