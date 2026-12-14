"""
macro_curator.py - Curation & Alignment Engine for Macroeconomic & Sovereign Yield Series.

Features:
- 4-Tier Yield Resolution for HNX VN02Y (Outright -> Spot Curve -> Capped LOCF -> Stale Circuit Breaker).
- Anti-Phantom Curve Inversion Protection.
- VNIBOR Day-Count Basis Normalization (ACT/360 -> ACT/365).
- Vietnam TED Spread Calculation.

Contracts:
- SPEC_10: Macro Factors & Monetary Policy Spec (SSOT v2.0)
- SPEC_07: contracts/02_silver_tables.sql (silver.macro_daily_aligned)
"""

from dataclasses import dataclass
from typing import Optional
import pandas as pd
import numpy as np


@dataclass
class TierResolutionResult:
    yield_value: Optional[float]
    source_tier: str
    locf_lag_days: int
    is_stale_slope: bool
    slope_confidence: str


def resolve_vn02y_tier(
    outright_yield: Optional[float],
    spot_curve_yield: Optional[float],
    prev_yield: Optional[float] = None,
    consecutive_missing_days: int = 0,
) -> TierResolutionResult:
    """
    Resolves VN02Y yield value across 4 hierarchical tiers:
    - Tier 1: Outright match from secondary market trading (HIGH confidence, lag 0).
    - Tier 2: Theoretical spot curve published by HNX (MEDIUM confidence, lag 0).
    - Tier 3: Capped Last Observation Carried Forward (LOCF) for <= 5 trading days (LOW confidence).
    - Tier 4: Stale Signal Circuit Breaker for > 5 trading days (INVALID confidence, is_stale_slope=True).
    """
    if outright_yield is not None and not np.isnan(outright_yield):
        return TierResolutionResult(
            yield_value=float(outright_yield),
            source_tier="OUTRIGHT_MATCH",
            locf_lag_days=0,
            is_stale_slope=False,
            slope_confidence="HIGH",
        )

    if spot_curve_yield is not None and not np.isnan(spot_curve_yield):
        return TierResolutionResult(
            yield_value=float(spot_curve_yield),
            source_tier="HNX_SPOT_CURVE",
            locf_lag_days=0,
            is_stale_slope=False,
            slope_confidence="MEDIUM",
        )

    if consecutive_missing_days <= 5:
        return TierResolutionResult(
            yield_value=float(prev_yield) if prev_yield is not None else None,
            source_tier="LOCF_FALLBACK",
            locf_lag_days=consecutive_missing_days,
            is_stale_slope=False,
            slope_confidence="LOW",
        )

    # Tier 4: Circuit Breaker
    return TierResolutionResult(
        yield_value=float(prev_yield) if prev_yield is not None else None,
        source_tier="LOCF_FALLBACK",
        locf_lag_days=consecutive_missing_days,
        is_stale_slope=True,
        slope_confidence="INVALID",
    )


def convert_vnibor_act360_to_act365(vnibor_act360: float) -> float:
    """
    Normalizes VNIBOR quoted on ACT/360 basis by SBV to ACT/365 basis
    for parity with Government Bond yields (ACT/365).
    Formula: VNIBOR_365 = VNIBOR_360 * (365 / 360).
    """
    if vnibor_act360 is None or np.isnan(vnibor_act360):
        return np.nan
    return float(vnibor_act360) * (365.0 / 360.0)


def calculate_vietnam_ted_spread(vnibor_3m_act360: float, vn03m_tbill_act365: float) -> float:
    """
    Calculates Vietnam TED Spread:
    TED = VNIBOR_3M (converted to ACT/365) - VN03M_TBILL (ACT/365).
    """
    vnibor_365 = convert_vnibor_act360_to_act365(vnibor_3m_act360)
    if np.isnan(vnibor_365) or vn03m_tbill_act365 is None or np.isnan(vn03m_tbill_act365):
        return np.nan
    return float(vnibor_365 - vn03m_tbill_act365)


def align_macro_daily_series(
    df: pd.DataFrame,
    prev_vn02y: Optional[float] = None,
    prev_lag: int = 0,
) -> pd.DataFrame:
    """
    Aligns raw macroeconomic and sovereign bond data, resolving the VN02Y yield curve
    and computing slope and inversion flags while locking out Phantom Inversion.
    """
    out_df = df.copy()

    resolved_yields = []
    source_tiers = []
    locf_lags = []
    is_stales = []
    confidences = []
    slopes = []
    is_inverteds = []

    current_prev_yield = prev_vn02y
    current_lag = prev_lag

    for _, row in out_df.iterrows():
        raw_outright = row.get("vn02y_raw_outright")
        raw_spot = row.get("vn02y_raw_spot")
        vn10y = row.get("vn10y")

        # Determine next lag
        if (raw_outright is not None and not pd.isna(raw_outright)) or (
            raw_spot is not None and not pd.isna(raw_spot)
        ):
            step_lag = 0
        else:
            step_lag = current_lag + 1

        res = resolve_vn02y_tier(
            outright_yield=raw_outright if not pd.isna(raw_outright) else None,
            spot_curve_yield=raw_spot if not pd.isna(raw_spot) else None,
            prev_yield=current_prev_yield,
            consecutive_missing_days=step_lag,
        )

        current_prev_yield = res.yield_value
        current_lag = res.locf_lag_days

        resolved_yields.append(res.yield_value)
        source_tiers.append(res.source_tier)
        locf_lags.append(res.locf_lag_days)
        is_stales.append(res.is_stale_slope)
        confidences.append(res.slope_confidence)

        # Calculate slope
        if vn10y is not None and not pd.isna(vn10y) and res.yield_value is not None:
            slope = float(vn10y - res.yield_value)
            # Phantom Inversion Guard:
            # If slope_confidence is INVALID, is_yield_inverted MUST be False!
            if res.slope_confidence == "INVALID":
                inverted = False
            else:
                inverted = bool(slope < 0)
        else:
            slope = np.nan
            inverted = False

        slopes.append(slope)
        is_inverteds.append(inverted)

    out_df["vn02y"] = resolved_yields
    out_df["vn02y_source_tier"] = source_tiers
    out_df["vn02y_locf_lag_days"] = locf_lags
    out_df["is_stale_slope"] = is_stales
    out_df["slope_confidence"] = confidences
    out_df["yield_slope_10_2"] = slopes
    out_df["is_yield_inverted"] = is_inverteds

    return out_df
