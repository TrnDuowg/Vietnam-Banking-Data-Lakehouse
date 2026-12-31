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


def curate_silver_macro_from_bronze(
    bronze_df: pd.DataFrame,
    calendar_dates: pd.Series,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Curate `silver_macro_daily_aligned` strictly from `bronze.macro_indicators` via Point-in-Time ASOF join.

    Single source of truth shared by `cli_06_curate_domain_signals.py` and downstream runners.
    """
    from datetime import datetime, timezone

    # 1. Data Quality Gate: quarantine values outside empirical macroeconomic bounds
    valid_mask = (
        bronze_df["value"].notna()
        & (
            ((bronze_df["unit"] == "VND_PER_USD") & (bronze_df["value"] >= 10000.0) & (bronze_df["value"] <= 40000.0))
            | ((bronze_df["unit"] == "PERCENT_PA") & (bronze_df["value"] >= -5.0) & (bronze_df["value"] <= 60.0))
            | ((bronze_df["unit"] == "PERCENT_GDP") & (bronze_df["value"] >= 0.0) & (bronze_df["value"] <= 300.0))
        )
    )
    quarantine_df = bronze_df.loc[~valid_mask].copy()
    if not quarantine_df.empty:
        quarantine_df["failure_gate"] = "GATE_MACRO_BOUNDARY_VIOLATION"
        quarantine_df["failure_reason"] = "Value outside empirical macroeconomic bounds"
        quarantine_df["quarantined_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        quarantine_df = pd.DataFrame(
            columns=[
                "ingestion_id",
                "indicator_code",
                "reference_date",
                "value",
                "unit",
                "failure_gate",
                "failure_reason",
                "quarantined_at",
            ]
        )

    clean_bronze = bronze_df.loc[valid_mask].copy()

    # 2. Pivot clean Bronze long-format observations by effective_date
    pivot_map = {
        "VN01Y": "vn01y",
        "VN02Y": "vn02y_raw_outright",
        "VN02Y_SPOT": "vn02y_raw_spot",
        "VN03Y": "vn03y",
        "VN05Y": "vn05y",
        "VN10Y": "vn10y",
        "SBV_REFINANCING": "refinancing_rate",
        "SBV_DISCOUNT": "discount_rate",
        "SBV_OMO": "omo_rate",
        "VNIBOR_ON": "interbank_on",
        "VNIBOR_1W": "interbank_1w",
        "VNIBOR_1M": "interbank_1m",
        "VNIBOR_3M": "interbank_3m",
        "CPI_YOY": "cpi_yoy",
        "CPI_MOM": "cpi_mom",
        "M2_GROWTH_YOY": "m2_growth_yoy",
        "CREDIT_GROWTH_YTD": "credit_growth_ytd",
        "USD_VND_CENTRAL": "usd_vnd_central",
        "USD_VND_VCB_SELL": "usd_vnd_vcb_sell",
    }

    cal_df = pd.DataFrame(
        {"date": [d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10] for d in calendar_dates]}
    )
    cal_df["_dt"] = pd.to_datetime(cal_df["date"])
    cal_df = cal_df.sort_values("_dt").reset_index(drop=True)

    for ind_code, target_col in pivot_map.items():
        sub = clean_bronze.loc[clean_bronze["indicator_code"] == ind_code, ["effective_date", "value"]].copy()
        if sub.empty:
            cal_df[target_col] = np.nan
            continue
        sub["_eff_dt"] = pd.to_datetime(sub["effective_date"])
        sub = sub.sort_values("_eff_dt").drop_duplicates(subset=["_eff_dt"], keep="last")
        sub = sub.rename(columns={"value": target_col})
        if ind_code in ("VN02Y", "VN02Y_SPOT"):
            cal_df = cal_df.merge(
                sub[["_eff_dt", target_col]], left_on="_dt", right_on="_eff_dt", how="left"
            ).drop(columns=["_eff_dt"])
        else:
            cal_df = pd.merge_asof(
                cal_df,
                sub[["_eff_dt", target_col]],
                left_on="_dt",
                right_on="_eff_dt",
                direction="backward",
            ).drop(columns=["_eff_dt"])

    cal_df["usd_vnd_spread"] = (cal_df["usd_vnd_vcb_sell"] - cal_df["usd_vnd_central"]).round(1)

    ref_r = pd.to_numeric(cal_df.get("refinancing_rate"), errors="coerce").fillna(4.5)
    cpi_r = pd.to_numeric(cal_df.get("cpi_yoy"), errors="coerce").fillna(3.5)
    yr_str = cal_df["date"].astype(str).str.slice(0, 4)
    is_contraction = (ref_r >= 9.0) | (cpi_r >= 10.0) | ((ref_r >= 5.0) & yr_str.isin(["2022", "2023"]))
    is_expansion = (ref_r <= 6.25) & (cpi_r < 6.0) & (~is_contraction)
    cal_df["macro_regime_label"] = np.select(
        [is_contraction, is_expansion],
        ["CONTRACTION", "EXPANSION"],
        default="NEUTRAL",
    )

    curated_df = align_macro_daily_series(cal_df)

    final_cols = [
        "date",
        "vn01y",
        "vn02y",
        "vn03y",
        "vn05y",
        "vn10y",
        "yield_slope_10_2",
        "is_yield_inverted",
        "vn02y_source_tier",
        "vn02y_locf_lag_days",
        "is_stale_slope",
        "slope_confidence",
        "refinancing_rate",
        "discount_rate",
        "omo_rate",
        "interbank_on",
        "interbank_1w",
        "interbank_1m",
        "interbank_3m",
        "cpi_yoy",
        "cpi_mom",
        "m2_growth_yoy",
        "credit_growth_ytd",
        "usd_vnd_central",
        "usd_vnd_vcb_sell",
        "usd_vnd_spread",
        "macro_regime_label",
    ]
    curated_df = curated_df[final_cols].copy()
    curated_df["_aligned_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return curated_df, quarantine_df


def apply_daily_macro_overlay(
    silver_df: pd.DataFrame,
    gold_df: pd.DataFrame,
    *,
    calendar_df: pd.DataFrame,
    target_end,
    fx_date: Optional[str] = None,
    fx_sell: Optional[float] = None,
    yahoo_series: Optional[list[tuple[str, float]]] = None,
    interbank_on: Optional[float] = None,
    interbank_date: Optional[str] = None,
    today_str: Optional[str] = None,
    aligned_at: Optional[str] = None,
) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """Extend macro Silver/Gold tables through `target_end` and overlay latest FX/interbank values.

    Shared by incremental daily sync runners without overwriting historical bond/CPI/credit series.
    """
    from datetime import date, datetime, timedelta, timezone

    s_out = silver_df.copy()
    g_out = gold_df.copy()
    s_out["date"] = pd.to_datetime(s_out["date"]).dt.strftime("%Y-%m-%d")
    g_out["date"] = pd.to_datetime(g_out["date"]).dt.strftime("%Y-%m-%d")
    now_str = aligned_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    max_macro_dt = pd.to_datetime(g_out["date"]).max().date()
    added_rows = 0
    if max_macro_dt < target_end:
        cal_tmp = calendar_df.copy()
        cal_tmp["date_id"] = pd.to_datetime(cal_tmp["date_id"]).dt.date
        cal_map = cal_tmp.set_index("date_id")["is_trading_day"].to_dict()

        last_s = s_out.sort_values("date").iloc[-1].to_dict()
        last_g = g_out.sort_values("date").iloc[-1].to_dict()
        ext_s, ext_g = [], []
        cur = max_macro_dt + timedelta(days=1)
        while cur <= target_end:
            d_str = cur.strftime("%Y-%m-%d")
            rs = dict(last_s)
            rs["date"] = d_str
            rs["_aligned_at"] = now_str
            ext_s.append(rs)

            rg = dict(last_g)
            rg["date"] = d_str
            rg["date_key"] = int(cur.strftime("%Y%m%d"))
            rg["year"] = cur.year
            rg["quarter"] = (cur.month - 1) // 3 + 1
            rg["month"] = cur.month
            rg["is_trading_day"] = int(cal_map.get(cur, 1 if cur.isoweekday() <= 5 else 0))
            ext_g.append(rg)
            cur += timedelta(days=1)

        s_out = pd.concat([s_out, pd.DataFrame(ext_s)[list(s_out.columns)]], ignore_index=True)
        g_out = pd.concat([g_out, pd.DataFrame(ext_g)[list(g_out.columns)]], ignore_index=True)
        added_rows = len(ext_g)

    min_fx_touch: Optional[str] = None
    if yahoo_series:
        recent_yahoo = [(d, v) for d, v in yahoo_series if d >= "2026-12-14"]
        if recent_yahoo:
            min_fx_touch = recent_yahoo[0][0]
            for d_str, val in recent_yahoo:
                for df in (s_out, g_out):
                    m = df["date"] == d_str
                    if m.any():
                        df.loc[m, "usd_vnd_central"] = val
            last_y_date, last_y_val = recent_yahoo[-1]
            for df in (s_out, g_out):
                m_fut = df["date"] >= last_y_date
                if m_fut.any():
                    df.loc[m_fut, "usd_vnd_central"] = last_y_val

    if fx_date and fx_sell is not None:
        min_fx_touch = fx_date if (min_fx_touch is None or fx_date < min_fx_touch) else min_fx_touch
        for df in (s_out, g_out):
            m = df["date"] >= fx_date
            if m.any():
                df.loc[m, "usd_vnd_vcb_sell"] = fx_sell

    if min_fx_touch is not None:
        sm = s_out["date"] >= min_fx_touch
        if sm.any():
            s_out.loc[sm, "usd_vnd_spread"] = s_out.loc[sm, "usd_vnd_vcb_sell"] - s_out.loc[sm, "usd_vnd_central"]
            s_out.loc[sm, "_aligned_at"] = now_str
        gm = g_out["date"] >= min_fx_touch
        if gm.any():
            g_out.loc[gm, "usd_vnd_spread"] = g_out.loc[gm, "usd_vnd_vcb_sell"] - g_out.loc[gm, "usd_vnd_central"]

    active_today = today_str or date.today().strftime("%Y-%m-%d")
    ib_eff_date = interbank_date or active_today
    if interbank_on is not None:
        for df in (s_out, g_out):
            m = df["date"] >= ib_eff_date
            if m.any():
                df.loc[m, "interbank_on"] = interbank_on

    s_out = s_out.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
    g_out = g_out.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
    return s_out, g_out, added_rows
