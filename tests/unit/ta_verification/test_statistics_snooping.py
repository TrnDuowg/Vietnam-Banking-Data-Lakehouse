"""Unit tests for Stationary Bootstrap SPA, Hansen MCS, Storey/BH FDR, CSCV PBO, and DM HAC."""

from __future__ import annotations

import numpy as np

from src.layer3_gold_analytics.ta_verification.statistics import (
    assign_verification_badge,
    compute_bh_storey_fdr,
    compute_cscv_pbo,
    compute_diebold_mariano_hac,
    compute_hac_raw_pvalues,
    compute_model_confidence_set,
    run_hansen_spa_test,
    stationary_bootstrap_indices,
)


def test_stationary_bootstrap_indices_valid_bounds() -> None:
    """Bootstrap index matrix must cover valid bar bounds cleanly."""
    idx = stationary_bootstrap_indices(n_obs=120, n_boot=50, avg_block_len=10, seed=7)
    assert idx.shape == (50, 120)
    assert int(idx.min()) >= 0
    assert int(idx.max()) < 120


def test_hansen_spa_and_mcs_distinguish_true_alpha_from_zero_noise() -> None:
    """Pure noise universe fails SPA rejection; genuine positive-drift model passes SPA & MCS."""
    rng = np.random.default_rng(123)
    noise_universe = rng.normal(loc=0.0, scale=0.01, size=(600, 15))
    spa_noise = run_hansen_spa_test(noise_universe, n_boot=250, avg_block_len=10, seed=11)
    assert spa_noise.p_value_consistent > 0.10

    # Inject a genuine positive alpha strategy at column 0 and inferior losers at others
    signal_universe = rng.normal(loc=-0.001, scale=0.01, size=(600, 12))
    signal_universe[:, 0] = rng.normal(loc=0.0045, scale=0.008, size=600)
    spa_true = run_hansen_spa_test(signal_universe, n_boot=300, avg_block_len=10, seed=11)
    assert spa_true.best_model_idx == 0
    assert spa_true.p_value_consistent < 0.05

    mcs_pvals, in_mcs = compute_model_confidence_set(signal_universe, alpha=0.10, n_boot=300, seed=11)
    assert bool(in_mcs[0]) is True
    assert float(mcs_pvals[0]) >= 0.90
    assert int(np.sum(in_mcs)) < 12


def test_storey_bh_fdr_monotonic_and_bounded() -> None:
    """FDR q-values stay bounded in [0, 1] and control false positives vs BH bound."""
    raw_p = np.array([0.0005, 0.004, 0.03, 0.45, 0.72, 0.88, 0.95])
    q_vals, pi0 = compute_bh_storey_fdr(raw_p)
    assert 0.1 <= pi0 <= 1.0
    assert np.all((q_vals >= 0.0) & (q_vals <= 1.0))
    order = np.argsort(raw_p)
    assert np.all(np.diff(q_vals[order]) >= -1e-12)
    assert q_vals[0] <= 0.01


def test_cscv_pbo_low_for_consistent_edge_and_high_for_overfit_noise() -> None:
    """CSCV PBO separates consistent OOS alpha from zero-mean overfitted parameter search."""
    rng = np.random.default_rng(99)
    consistent = rng.normal(loc=0.0, scale=0.01, size=(320, 8))
    consistent[:, 0] = rng.normal(loc=0.005, scale=0.006, size=320)
    res_good = compute_cscv_pbo(consistent, n_blocks=8)
    assert res_good.pbo <= 0.15
    assert res_good.n_combinations == 70

    # Zero-expectation noise across 20 parameter configs (net long-run alpha == 0)
    pure_noise = rng.normal(loc=0.0, scale=0.015, size=(320, 20))
    pure_noise = pure_noise - pure_noise.mean(axis=0, keepdims=True)
    res_noise = compute_cscv_pbo(pure_noise, n_blocks=8)
    assert res_noise.pbo >= 0.50


def test_diebold_mariano_hac_detects_real_edge_and_handles_identical() -> None:
    """DM HAC separates superior return series and returns neutral for identical series."""
    rng = np.random.default_rng(55)
    b = rng.normal(loc=0.0, scale=0.01, size=400)
    a = b + 0.003 + rng.normal(loc=0.0, scale=0.004, size=400)

    dm_diff = compute_diebold_mariano_hac(a, b, horizon=5)
    assert dm_diff.dm_stat > 2.5
    assert dm_diff.p_value < 0.05
    assert dm_diff.verdict == "MODEL_A_BETTER"

    dm_same = compute_diebold_mariano_hac(a, a, horizon=5)
    assert dm_same.dm_stat == 0.0
    assert dm_same.p_value == 1.0
    assert dm_same.verdict == "INDISTINGUISHABLE"


def test_hac_pvalues_and_badge_contract() -> None:
    """Verify HAC p-value computation and badge classification boundaries."""
    rng = np.random.default_rng(7)
    mat = rng.normal(loc=0.0, scale=0.01, size=(200, 4))
    t_stats, p_vals = compute_hac_raw_pvalues(mat)
    assert len(t_stats) == 4 and len(p_vals) == 4
    assert np.all((p_vals >= 0.0) & (p_vals <= 1.0))

    assert assign_verification_badge(5, 0.01, True, 0.01, 0.1, 0.01) == "INSUFFICIENT_DATA"
    assert assign_verification_badge(35, 0.02, True, 0.03, 0.20, 0.004) == "VERIFIED_SURVIVOR"
    assert assign_verification_badge(20, 0.18, False, 0.30, 0.55, 0.001) == "MARGINAL_EDGE"
    assert assign_verification_badge(30, 0.65, False, 0.70, 0.80, -0.002) == "SNOOPING_NOISE"
