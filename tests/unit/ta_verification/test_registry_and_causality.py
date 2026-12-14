"""Unit tests for the 65-model TA registry, strict causality, and VN microstructure guards."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.layer3_gold_analytics.ta_verification import (
    CANONICAL_SCHOOLS,
    MODEL_REGISTRY,
    TOTAL_EXPECTED_MODELS,
)
from src.layer3_gold_analytics.ta_verification.backtest_engine import run_causal_backtest


def _make_deterministic_ohlcv(n: int = 240) -> pd.DataFrame:
    """Create deterministic algebraic OHLCV price path (no random/trig calls)."""
    bars = np.arange(n, dtype=np.float64)
    # Piecewise wave + trend using purely algebraic/triangular sequence
    cycle = np.abs((bars % 28.0) - 14.0) - 7.0
    cycle2 = np.abs((bars % 13.0) - 6.5) - 3.25
    close = 25000.0 + bars * 28.0 + cycle * 420.0 + cycle2 * 180.0
    open_p = np.roll(close, 1) * (1.0 + ((bars % 5) - 2) * 0.002)
    open_p[0] = close[0] * 0.995
    high = np.maximum(open_p, close) + 250.0 + (bars % 4) * 70.0
    low = np.minimum(open_p, close) - 240.0 - (bars % 3) * 60.0
    volume = 1_500_000.0 + ((bars * 137) % 10) * 280_000.0
    idx = pd.date_range("2025-01-02", periods=n, freq="B")
    return pd.DataFrame(
        {
            "open": open_p,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "daily_price_limit_pct": np.full(n, 0.07, dtype=np.float64),
            "is_anomaly": np.zeros(n, dtype=np.int64),
        },
        index=idx,
    )


def test_registry_has_exact_65_models_and_10_schools() -> None:
    """Verify exact 10-school partition totaling 65 causal models."""
    assert len(CANONICAL_SCHOOLS) == 10
    assert TOTAL_EXPECTED_MODELS == 65
    assert MODEL_REGISTRY.count() == 65

    counts = MODEL_REGISTRY.school_counts()
    for school_id, spec in CANONICAL_SCHOOLS.items():
        assert counts[school_id] == spec.expected_count, (
            f"School {school_id} count mismatch: got {counts[school_id]}, expected {spec.expected_count}"
        )


def test_prefix_invariance_zero_lookahead_for_all_65_models() -> None:
    """Truncating future bars MUST NEVER alter historical causal signals ``0..T_cut-1``."""
    df_full = _make_deterministic_ohlcv(240)
    t_cut = 180
    df_prefix = df_full.iloc[:t_cut].copy()
    sector_full = pd.DataFrame({"close": df_full["close"] * 0.98}, index=df_full.index)
    ctx_full = {"sector_index": sector_full, "big4_index": sector_full}
    ctx_prefix = {
        "sector_index": sector_full.iloc[:t_cut].copy(),
        "big4_index": sector_full.iloc[:t_cut].copy(),
    }

    for model in MODEL_REGISTRY.list_instances():
        sig_full = model.compute_signals(df_full, context=ctx_full)
        sig_pref = model.compute_signals(df_prefix, context=ctx_prefix)
        assert set(sig_full.unique()).issubset({-1, 0, 1}), f"{model.metadata.model_id} invalid values"
        assert (sig_full.iloc[:t_cut].to_numpy() == sig_pref.to_numpy()).all(), (
            f"Lookahead bias detected in {model.metadata.model_id}: prefix mismatch at T<{t_cut}"
        )


def test_microstructure_guards_block_ceiling_lock_and_zero_volume() -> None:
    """Backtest engine must block ceiling-locked +7% opens, zero volume, and anomaly bars."""
    df = _make_deterministic_ohlcv(40)
    # Force bar 10 signal=+1, bar 11 ceiling locked (+7%, high==low)
    df.iloc[11, df.columns.get_loc("open")] = df.iloc[10]["close"] * 1.07
    df.iloc[11, df.columns.get_loc("high")] = df.iloc[11]["open"]
    df.iloc[11, df.columns.get_loc("low")] = df.iloc[11]["open"]
    df.iloc[11, df.columns.get_loc("close")] = df.iloc[11]["open"]

    # Force bar 20 signal=+1, bar 21 volume == 0 (halt)
    df.iloc[21, df.columns.get_loc("volume")] = 0.0

    # Force bar 30 signal=+1, bar 31 is_anomaly == 1
    df.iloc[31, df.columns.get_loc("is_anomaly")] = 1

    signals = pd.Series(0, index=df.index, dtype="int8")
    signals.iloc[10] = 1
    signals.iloc[20] = 1
    signals.iloc[30] = 1

    res = run_causal_backtest(df, signals, model_id="TEST_GUARD", symbol="VCB", timeframe="1D", horizon=5)
    all_summary = res.scorecards[0]
    assert all_summary.n_signals == 3
    assert all_summary.n_blocked_microstructure == 3
    assert all_summary.n_trades == 0


def test_zero_volume_and_flat_bar_safety_across_all_models() -> None:
    """All 65 models must execute cleanly without NaN/Inf/exceptions on flat/zero-volume data."""
    df = _make_deterministic_ohlcv(120)
    df.iloc[50:65, df.columns.get_loc("volume")] = 0.0
    df.iloc[70:80, df.columns.get_loc("high")] = df.iloc[70:80, df.columns.get_loc("low")].to_numpy()
    df.iloc[70:80, df.columns.get_loc("open")] = df.iloc[70:80, df.columns.get_loc("low")].to_numpy()
    df.iloc[70:80, df.columns.get_loc("close")] = df.iloc[70:80, df.columns.get_loc("low")].to_numpy()

    for model in MODEL_REGISTRY.list_instances():
        sig = model.compute_signals(df)
        assert len(sig) == len(df)
        assert set(sig.unique()).issubset({-1, 0, 1})


def test_normalize_ohlcv_unit_scale_fixes_1000x_vnd_tail() -> None:
    """1000x unit mismatch (VND vs thousand-VND) at tail must be normalized before backtest."""
    from src.layer3_gold_analytics.ta_verification.backtest_engine import normalize_ohlcv_unit_scale

    df = _make_deterministic_ohlcv(50)
    # Convert first 45 bars to thousand-VND (~25.0) while leaving 5 tail bars in raw VND (~25,000)
    for col in ("open", "high", "low", "close"):
        df.iloc[:45, df.columns.get_loc(col)] = df.iloc[:45, df.columns.get_loc(col)].to_numpy() / 1000.0

    clean = normalize_ohlcv_unit_scale(df)
    assert float(clean["close"].max()) < 500.0
    assert abs(float(clean["close"].iloc[-1]) / float(clean["close"].iloc[44]) - 1.0) < 0.25

    signals = pd.Series(0, index=clean.index, dtype="int8")
    signals.iloc[20] = 1
    res = run_causal_backtest(clean, signals, model_id="TEST_UNIT", symbol="VCB", timeframe="1D", horizon=5)
    assert abs(res.scorecards[0].buy_hold_return) < 2.0
    assert abs(res.scorecards[0].expectancy_bps) < 5000.0


def test_regime_breakdown_isolates_trades_blocked_and_bear_hits() -> None:
    """MED-01 & MED-02: Regime metrics must isolate trades, blocked entries, and bear warnings."""
    from src.layer3_gold_analytics.ta_verification.regime import REGIME_SIDEWAY, REGIME_TRENDING

    df = _make_deterministic_ohlcv(40)
    regimes = np.array([REGIME_TRENDING] * 20 + [REGIME_SIDEWAY] * 20, dtype=object)

    # Buy signal at bar 18 (TRENDING) holds into SIDEWAY bars (19..24)
    # Blocked buy signal (volume=0) at bar 30 (SIDEWAY)
    # Bear warning (-1) only at bar 28 (SIDEWAY)
    df.iloc[31, df.columns.get_loc("volume")] = 0.0
    signals = pd.Series(0, index=df.index, dtype="int8")
    signals.iloc[18] = 1
    signals.iloc[28] = -1
    signals.iloc[30] = 1

    res = run_causal_backtest(
        df,
        signals,
        model_id="TEST_REGIME",
        symbol="VCB",
        timeframe="1D",
        horizon=5,
        include_regime_breakdown=True,
        precomputed_regimes=regimes,
    )
    by_reg = {sc.regime: sc for sc in res.scorecards}
    trending = by_reg[REGIME_TRENDING]
    sideway = by_reg[REGIME_SIDEWAY]

    assert trending.n_trades == 1
    assert trending.n_blocked_microstructure == 0
    assert trending.bear_warning_accuracy == 0.0

    # SIDEWAY had 0 executed trades (bar 30 was blocked), so its strategy Sharpe/MaxDD must be 0.0
    assert sideway.n_trades == 0
    assert sideway.n_blocked_microstructure == 1
    assert sideway.sharpe_annualized == 0.0
    assert sideway.max_drawdown == 0.0
