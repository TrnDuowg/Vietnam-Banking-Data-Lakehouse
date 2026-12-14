"""
macro_feature_engine.py - Quantitative Feature Engineering & Dual-Calendar Alignment.

Features:
- Geometric Compounding Daily Risk-Free Rate calculation (ACT/252 compounding).
- Dynamic Annualized Sharpe Ratio for banking stocks.
- Point-in-Time Dual-Calendar As-Of Join (zero data loss across HOSE/HNX holiday mismatch).
- Interest Rate & FX Beta Factor Sensitivity.

Contracts:
- SPEC_10: Macro Factors & Monetary Policy Spec (SSOT v2.0)
- SPEC_07: contracts/03_gold_features.sql (gold.bank_features)
"""

from typing import Union
import pandas as pd
import numpy as np


def calculate_geometric_daily_rf(vn10y_yield: float, annual_sessions: int = 252) -> float:
    """
    Computes geometric daily risk-free rate from annualized Government Bond yield:
    r_f_daily = (1 + VN10Y / 100)^(1 / 252) - 1.
    
    Guarantees:
    (1 + r_f_daily)^252 - 1 == VN10Y / 100 exactly,
    eliminating the 27 bps compounding error of arithmetic division over 14 years.
    """
    if vn10y_yield is None or np.isnan(vn10y_yield):
        return np.nan
    return float((1.0 + vn10y_yield / 100.0) ** (1.0 / float(annual_sessions)) - 1.0)


def calculate_dynamic_sharpe_ratio(
    daily_returns: Union[np.ndarray, pd.Series],
    vn10y_series: Union[np.ndarray, pd.Series],
    annual_sessions: int = 252,
) -> float:
    """
    Calculates Annualized Dynamic Sharpe Ratio using geometric daily risk-free discounting:
    SR = (mean(log_return) - mean(r_f_daily)) / std(log_return) * sqrt(252).
    """
    ret_arr = np.asarray(daily_returns, dtype=float)
    y_arr = np.asarray(vn10y_series, dtype=float)

    if len(ret_arr) < 2:
        return np.nan

    # Vectorized geometric daily r_f
    r_f_daily_arr = (1.0 + y_arr / 100.0) ** (1.0 / float(annual_sessions)) - 1.0

    mean_ret = np.mean(ret_arr)
    mean_rf = np.mean(r_f_daily_arr)
    std_ret = np.std(ret_arr, ddof=1)

    if std_ret == 0.0 or np.isnan(std_ret):
        return 0.0

    excess_return = mean_ret - mean_rf
    return float((excess_return / std_ret) * np.sqrt(annual_sessions))


def as_of_join_dual_calendar_macro(
    equity_bars: pd.DataFrame,
    macro_daily: pd.DataFrame,
    equity_time_col: str = "timestamp",
    macro_time_col: str = "effective_date",
) -> pd.DataFrame:
    """
    Performs Point-in-Time As-Of Join between equity trading bars and macro series,
    handling calendar divergence (e.g. HOSE holiday vs HNX bond trading session).

    Condition: t_macro <= t_bar.
    Never drops equity records; seamlessly maps the most recent valid macro observation.
    """
    eq = equity_bars.copy()
    mc = macro_daily.copy()

    # Convert to datetime for monotonic as-of join
    eq["_eq_dt"] = pd.to_datetime(eq[equity_time_col])
    mc["_mc_dt"] = pd.to_datetime(mc[macro_time_col])

    eq = eq.sort_values("_eq_dt")
    mc = mc.sort_values("_mc_dt")

    # Rename macro yield column if needed
    if "vn10y" in mc.columns and "macro_vn10y_yield" not in mc.columns:
        mc["macro_vn10y_yield"] = mc["vn10y"]

    merged = pd.merge_asof(
        eq,
        mc[["_mc_dt", "macro_vn10y_yield"]],
        left_on="_eq_dt",
        right_on="_mc_dt",
        direction="backward",  # Ensures t_macro <= t_bar
    )

    merged = merged.drop(columns=["_eq_dt", "_mc_dt"])
    return merged
