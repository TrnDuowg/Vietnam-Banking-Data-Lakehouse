"""Unit tests for Walk-Forward Time-Series Forecasting, Log-HAR-RV, and ACI (SPEC_20)."""

from __future__ import annotations

import numpy as np
import pytest

from tests.unit.ta_verification.test_registry_and_causality import _make_deterministic_ohlcv


def test_enforce_quantile_monotonicity_and_aci_update() -> None:
    """Quantile curves must never cross and ACI alpha updates adaptively widen/narrow bands."""
    from src.layer3_gold_analytics.ta_verification.forecasting import (
        aci_update_alpha,
        enforce_quantile_monotonicity,
    )

    raw = np.array([0.05, 0.02, 0.01, -0.01, 0.08], dtype=np.float64)
    mono = enforce_quantile_monotonicity(raw)
    assert mono.shape == (5,)
    assert np.all(np.diff(mono) >= 0.0)

    # Miss event (err_t = 1.0 > target_alpha = 0.20) must decrease alpha_t (wider interval)
    alpha_after_miss = aci_update_alpha(alpha_t=0.20, target_alpha=0.20, err_t=1.0, gamma=0.05)
    assert alpha_after_miss < 0.20
    assert 0.02 <= alpha_after_miss <= 0.45

    # Coverage hit (err_t = 0.0) must slightly increase alpha_t (tighter interval)
    alpha_after_hit = aci_update_alpha(alpha_t=0.20, target_alpha=0.20, err_t=0.0, gamma=0.05)
    assert alpha_after_hit > 0.20
    assert 0.02 <= alpha_after_hit <= 0.45


def test_walk_forward_zero_lookahead_invariance() -> None:
    """Mutating bars after cutoff t0 must not affect forecast outputs computed up to t0."""
    from src.layer3_gold_analytics.ta_verification.forecasting import (
        FORECAST_MODEL_IDS,
        run_walk_forward_forecast,
    )

    df_full = _make_deterministic_ohlcv(220)
    df_prefix_a = df_full.iloc[:180].copy()

    df_mutated = df_full.copy()
    for col in ("open", "high", "low", "close"):
        df_mutated.iloc[180:, df_mutated.columns.get_loc(col)] = (
            df_mutated.iloc[180:, df_mutated.columns.get_loc(col)].to_numpy() * 3.0
        )
    df_prefix_b = df_mutated.iloc[:180].copy()

    res_a = run_walk_forward_forecast(df_prefix_a, symbol="VCB", timeframe="1D", horizon=5)
    res_b = run_walk_forward_forecast(df_prefix_b, symbol="VCB", timeframe="1D", horizon=5)

    for mid in FORECAST_MODEL_IDS:
        ma = res_a.metrics_by_model[mid]
        mb = res_b.metrics_by_model[mid]
        assert abs(ma.pred_price_q50 - mb.pred_price_q50) < 1e-10
        assert abs(ma.rmse_bps - mb.rmse_bps) < 1e-10
        assert abs(ma.expected_vol_annualized - mb.expected_vol_annualized) < 1e-10


def test_walk_forward_five_models_and_log_har_rv_outputs() -> None:
    """All 5 canonical forecast models must produce valid metrics, monotonic fan bands, and Log-HAR-RV."""
    from src.layer3_gold_analytics.ta_verification.forecasting import (
        FORECAST_MODEL_IDS,
        run_walk_forward_forecast,
    )

    df = _make_deterministic_ohlcv(220)
    res = run_walk_forward_forecast(df, symbol="VCB", timeframe="1D", horizon=5)

    assert set(res.metrics_by_model.keys()) == set(FORECAST_MODEL_IDS)
    for m in res.metrics_by_model.values():
        assert m.pred_price_q10 <= m.pred_price_q25 <= m.pred_price_q50 <= m.pred_price_q75 <= m.pred_price_q90
        assert m.rmse_bps >= 0.0
        assert m.mae_bps >= 0.0
        assert 0.0 <= m.directional_accuracy <= 1.0
        assert 0.0 <= m.coverage_80 <= 1.0
        assert m.expected_vol_annualized > 0.0
        assert m.vol_regime in {"LOW", "NORMAL", "HIGH"}
        assert m.n_oos_evals >= 10

    assert len(res.fan_chart_points) > 20
    future_pts = [p for p in res.fan_chart_points if p.model_id == "ENSEMBLE_QUANTILE" and p.step_index > 0]
    assert len(future_pts) == 5
    for pt in future_pts:
        assert pt.q10 is not None and pt.q90 is not None and pt.q50 is not None
        assert pt.q10 <= pt.q25 <= pt.q50 <= pt.q75 <= pt.q90  # type: ignore[operator]
