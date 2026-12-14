"""
test_phantom_inversion_guard.py - Unit test suite for HNX Sovereign Yield 4-Tier Resolution
and VNIBOR Day Count Basis Normalization.

Contracts:
- SPEC_10: Macro Factors & Monetary Policy Spec (SSOT)
- SPEC_07: contracts/02_silver_tables.sql (silver.macro_daily_aligned)
- Doubt-Driven Traps: Trap M3 (Phantom Curve Inversion), Trap M4 (Interbank Tenors)
"""

import pytest
import pandas as pd
import numpy as np

# We import the classes and functions from the module to be implemented in Green Phase
from src.layer2_silver_curation.macro_curator import (
    resolve_vn02y_tier,
    align_macro_daily_series,
    convert_vnibor_act360_to_act365,
    calculate_vietnam_ted_spread,
    TierResolutionResult,
)


def test_tier1_outright_match():
    """Tier 1: Outright trade exists on HNX -> HIGH confidence, lag=0, tier=OUTRIGHT_MATCH"""
    res = resolve_vn02y_tier(
        outright_yield=2.15,
        spot_curve_yield=2.12,
        prev_yield=2.10,
        consecutive_missing_days=0,
    )
    assert isinstance(res, TierResolutionResult)
    assert res.yield_value == 2.15
    assert res.source_tier == "OUTRIGHT_MATCH"
    assert res.locf_lag_days == 0
    assert res.is_stale_slope is False
    assert res.slope_confidence == "HIGH"


def test_tier2_hnx_spot_curve_fallback():
    """Tier 2: No outright trade, but HNX theoretical spot curve is published -> MEDIUM confidence, lag=0"""
    res = resolve_vn02y_tier(
        outright_yield=None,
        spot_curve_yield=2.18,
        prev_yield=2.10,
        consecutive_missing_days=1,
    )
    assert res.yield_value == 2.18
    assert res.source_tier == "HNX_SPOT_CURVE"
    assert res.locf_lag_days == 0
    assert res.is_stale_slope is False
    assert res.slope_confidence == "MEDIUM"


def test_tier3_locf_within_window():
    """Tier 3: Neither outright nor spot curve, but lag <= 5 days -> LOW confidence, LOCF_FALLBACK"""
    # Test for lag = 1 to 5
    for lag in range(1, 6):
        res = resolve_vn02y_tier(
            outright_yield=None,
            spot_curve_yield=None,
            prev_yield=2.20,
            consecutive_missing_days=lag,
        )
        assert res.yield_value == 2.20
        assert res.source_tier == "LOCF_FALLBACK"
        assert res.locf_lag_days == lag
        assert res.is_stale_slope is False
        assert res.slope_confidence == "LOW"


def test_tier4_stale_circuit_breaker_phantom_inversion_lock():
    """
    Tier 4: Missing days > 5 -> Circuit Breaker trips:
    slope_confidence = 'INVALID', is_stale_slope = True,
    and yield curve inversion MUST NOT be triggered (preventing false recession alarms).
    """
    res = resolve_vn02y_tier(
        outright_yield=None,
        spot_curve_yield=None,
        prev_yield=3.10,  # Old high yield from 2 weeks ago
        consecutive_missing_days=6,  # 6 sessions lag > 5
    )
    assert res.yield_value == 3.10
    assert res.source_tier == "LOCF_FALLBACK"
    assert res.locf_lag_days == 6
    assert res.is_stale_slope is True
    assert res.slope_confidence == "INVALID"

    # Now verify with VN10Y = 2.80 (which is less than stale VN02Y of 3.10)
    # Ordinarily, 2.80 - 3.10 = -0.30 (Inverted).
    # BUT because slope_confidence is INVALID, is_yield_inverted must be FALSE!
    df = pd.DataFrame([{
        "date": "2026-10-19",
        "vn10y": 2.80,
        "vn02y_raw_outright": None,
        "vn02y_raw_spot": None,
    }])
    
    aligned_df = align_macro_daily_series(
        df,
        prev_vn02y=3.10,
        prev_lag=5,  # Adding 1 today makes it 6
    )
    row = aligned_df.iloc[0]
    assert row["yield_slope_10_2"] == pytest.approx(2.80 - 3.10, abs=1e-5)
    assert row["slope_confidence"] == "INVALID"
    assert row["is_stale_slope"] == True
    # The crucial assertion: Inversion flag MUST be False to prevent Phantom Inversion
    assert row["is_yield_inverted"] == False


def test_vnibor_act360_to_act365_normalization():
    """
    VNIBOR is quoted by SBV on ACT/360 basis.
    TPCP is quoted on ACT/365 basis.
    To compare or calculate TED spread, VNIBOR must be normalized:
    VNIBOR_ACT365 = VNIBOR_ACT360 * (365 / 360)
    """
    vnibor_360 = 5.00  # 5.00%
    vnibor_365 = convert_vnibor_act360_to_act365(vnibor_360)
    expected = 5.00 * (365.0 / 360.0)  # ~ 5.06944%
    assert vnibor_365 == pytest.approx(expected, abs=1e-6)
    assert vnibor_365 > vnibor_360


def test_vietnam_ted_spread_calculation():
    """
    Vietnam TED Spread = VNIBOR_3M (converted to ACT/365) - VN03M_TBILL (ACT/365).
    Verifies that omission of day-count conversion causes a 1.39% distortion in spread,
    and our calculation correctly applies the conversion.
    """
    vnibor_3m_act360 = 4.80  # 4.80% on ACT/360
    vn03m_tbill_act365 = 3.20  # 3.20% on ACT/365

    ted_spread = calculate_vietnam_ted_spread(vnibor_3m_act360, vn03m_tbill_act365)
    
    # Expected: 4.80 * (365 / 360) - 3.20 = 4.86667 - 3.20 = 1.66667%
    expected_ted = (4.80 * (365.0 / 360.0)) - 3.20
    assert ted_spread == pytest.approx(expected_ted, abs=1e-5)
