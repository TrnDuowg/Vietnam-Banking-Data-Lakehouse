"""Unit tests for Cross-Stock analytics (RRG, Lead-Lag, Pairs), Formula DSL AST sandbox, and Explainer."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.layer3_gold_analytics.ta_verification.cross_stock import (
    build_chain_linked_index,
    compute_big4_lead_lag_matrix,
    compute_jdk_rrg_snapshots,
    compute_pair_ratio_spreads,
)
from src.layer3_gold_analytics.ta_verification.explainer import build_whitebox_consensus
from src.layer3_gold_analytics.ta_verification.formula_dsl import (
    FormulaTimeoutError,
    FormulaValidationError,
    evaluate_formula_sandbox,
    validate_formula_and_grid,
)


def _make_bank_panel(n: int = 160) -> dict[str, pd.DataFrame]:
    """Build deterministic algebraic multi-stock panel with VCB/BID/CTG/TCB/ACB."""
    idx = pd.date_range("2025-01-02", periods=n, freq="B")
    bars = np.arange(n, dtype=np.float64)
    panel: dict[str, pd.DataFrame] = {}
    specs = {
        "VCB": (88000.0, 45.0, 1.0),
        "BID": (46000.0, 28.0, 0.9),
        "CTG": (34000.0, 25.0, 1.2),
        "TCB": (24000.0, 22.0, 1.4),
        "ACB": (25000.0, 18.0, 0.8),
    }
    for sym, (base, slope, amp) in specs.items():
        wave = (np.abs((bars % 19.0) - 9.5) - 4.75) * 260.0 * amp
        close = base + bars * slope + wave
        open_p = np.roll(close, 1)
        open_p[0] = close[0] * 0.996
        panel[sym] = pd.DataFrame(
            {
                "bar_time": idx,
                "open": open_p,
                "high": np.maximum(open_p, close) + 200.0,
                "low": np.minimum(open_p, close) - 200.0,
                "close": close,
                "volume": np.full(n, 2_000_000.0),
                "is_anomaly": np.zeros(n, dtype=np.int64),
                "daily_price_limit_pct": np.full(n, 0.07),
            },
            index=idx,
        )
    return panel


def test_cross_stock_chain_linked_index_rrg_leadlag_and_pairs() -> None:
    """Verify chain-linked sector index without IPO jump, JdK RRG quadrants, Lead-Lag & Pairs."""
    panel = _make_bank_panel(160)
    # Remove first 40 bars of ACB to simulate delayed IPO listing -> no jump at bar 40
    panel["ACB"] = panel["ACB"].iloc[40:].copy()

    sec = build_chain_linked_index(panel)
    assert len(sec) == 160
    assert sec["bar_return"].iloc[40] < 0.15
    assert int(sec["n_constituents"].iloc[10]) == 4
    assert int(sec["n_constituents"].iloc[50]) == 5

    rrg = compute_jdk_rrg_snapshots(panel, sector_index_df=sec)
    assert len(rrg) == 5
    for pt in rrg:
        assert pt.quadrant in {"LEADING", "WEAKENING", "LAGGING", "IMPROVING"}
        assert len(pt.trail) >= 1

    ll = compute_big4_lead_lag_matrix(panel)
    assert len(ll) > 0
    assert all(m.leader in {"VCB", "BID", "CTG"} for m in ll)

    pairs = compute_pair_ratio_spreads(panel)
    assert len(pairs) > 0
    assert all(p.signal_direction in {"LONG_A_SHORT_B", "SHORT_A_LONG_B", "NEUTRAL"} for p in pairs)


def test_formula_dsl_blocks_unsafe_ast_and_oversized_grid() -> None:
    """Security guard must reject Pow, imports, dunders, unknown calls, negative lag, and >64 grids."""
    unsafe_exprs = [
        "__import__('os').system('calc')",
        "close ** 3",
        "df.close > 0",
        "sma(close, 1) > close",
        "sma(close, 300) > close",
        "shift(close, -2) > close",
        "open_secret > close",
    ]
    for bad in unsafe_exprs:
        with pytest.raises(FormulaValidationError):
            validate_formula_and_grid(bad)

    with pytest.raises(FormulaValidationError):
        validate_formula_and_grid(
            "cross_above(sma(close, fast), ema(close, slow))",
            {"fast": [5, 8, 10, 12, 15, 18, 20, 22, 25], "slow": [30, 35, 40, 45, 50, 55, 60, 65]},
        )


def test_formula_dsl_evaluates_valid_strategy_and_respects_timeout() -> None:
    """Valid formula evaluates bounded grid quickly; tight budget triggers FormulaTimeoutError."""
    panel = _make_bank_panel(160)
    df = panel["VCB"]
    out = evaluate_formula_sandbox(
        df=df,
        formula_expr="cross_above(ema(close, fast), sma(close, slow))",
        symbol="VCB",
        timeframe="1D",
        horizon=5,
        param_grid_spec={"fast": [8, 12], "slow": [26, 40]},
        timeout_sec=2.0,
    )
    assert out.n_grid_evaluated == 4
    assert len(out.grid_results) == 4
    assert out.elapsed_ms < 2000.0
    assert out.verdict in {"VERIFIED_SURVIVOR", "MARGINAL_EDGE", "SNOOPING_NOISE", "INSUFFICIENT_DATA"}

    # Force immediate deadline expiration test
    with pytest.raises(FormulaTimeoutError):
        evaluate_formula_sandbox(
            df=df,
            formula_expr="cross_above(ema(close, fast), sma(close, slow))",
            param_grid_spec={"fast": list(range(5, 13)), "slow": list(range(20, 28))},
            timeout_sec=0.00001,
        )

    # MED-05: Passing Series into scalar window/lag/bound args must raise FormulaValidationError (400), not TypeError (500)
    for bad_scalar_expr in (
        "sma(close, close) > close",
        "shift(close, close) > close",
        "clip(close, low, high) > close",
    ):
        with pytest.raises(FormulaValidationError):
            evaluate_formula_sandbox(df=df, formula_expr=bad_scalar_expr)


def test_whitebox_consensus_banner_weighting() -> None:
    """Anti-snooping banner must flag Crowd Trap when many noisy models buy without survivors."""
    rows = pd.DataFrame(
        [
            {"model_id": f"NOISE_{i}", "school_id": "S01_MA", "name_vi": f"Noise {i}", "verdict_badge": "SNOOPING_NOISE", "sharpe_annualized": 0.1, "fdr_q_value": 0.7, "expectancy_bps": 1.0, "last_signal": 1}
            for i in range(15)
        ]
    )
    banner = build_whitebox_consensus("VCB", "1D", 5, "TRENDING", rows)
    assert banner.bullish_count == 15
    assert banner.verified_bullish_count == 0
    assert "Nhiễu Số Đông" in banner.consensus_label_vi
