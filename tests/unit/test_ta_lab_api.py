"""Unit & Integration Tests for SPEC_19 Exhaustive TA Verification Lab FastAPI Endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.serving.api import app


client = TestClient(app)


def test_ta_lab_registry_returns_65_models_across_10_schools() -> None:
    """GET /api/ta-lab/registry must expose all 10 schools and 65 causal models."""
    res = client.get("/api/ta-lab/registry")
    assert res.status_code == 200
    data = res.json()
    assert data["total_models"] == 65
    assert len(data["schools"]) == 10
    assert len(data["models"]) == 65

    res_v1 = client.get("/api/v1/ta-lab/registry")
    assert res_v1.status_code == 200
    assert res_v1.json()["total_models"] == 65


def test_ta_lab_scorecard_vcb_1d_and_error_guards() -> None:
    """Scorecard endpoint returns 65 models + consensus banner and enforces 1m/symbol guards."""
    res = client.get("/api/ta-lab/scorecard/VCB?timeframe=1D&horizon=5&regime=ALL")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["timeframe"] == "1D"
    assert data["horizon"] == 5
    assert data["total_rows"] == 65
    assert len(data["rows"]) == 65
    assert data["consensus"]["total_models"] == 65
    assert len(data["consensus"]["school_breakdown"]) == 10

    # Reject 1m timeframe cleanly as RFC 7807 ProblemDetails (400)
    res_1m = client.get("/api/ta-lab/scorecard/VCB?timeframe=1m")
    assert res_1m.status_code == 400
    assert res_1m.headers.get("content-type", "").startswith("application/problem+json")

    # Reject invalid symbol cleanly (400)
    res_bad = client.get("/api/ta-lab/scorecard/NOTABANK999")
    assert res_bad.status_code == 400


def test_ta_lab_compare_diebold_mariano_vcb() -> None:
    """GET /api/ta-lab/compare runs live DM HAC test and returns downsampled equity curve."""
    res = client.get(
        "/api/ta-lab/compare?symbol=VCB&timeframe=1D&horizon=5&model_a=MA_SMA_CROSS&model_b=TREND_MACD_SIGNAL"
    )
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["model_a"]["model_id"] == "MA_SMA_CROSS"
    assert data["model_b"]["model_id"] == "TREND_MACD_SIGNAL"
    assert 0.0 <= data["p_value"] <= 1.0
    assert len(data["equity_curve"]) >= 30


def test_ta_lab_cross_stock_returns_27_banks_rrg_and_pairs() -> None:
    """GET /api/ta-lab/cross-stock returns RRG points, Big-4 lead-lag metrics, and pair spreads."""
    res = client.get("/api/ta-lab/cross-stock?timeframe=1D")
    assert res.status_code == 200
    data = res.json()
    assert data["timeframe"] == "1D"
    assert len(data["rrg"]) == 27
    assert len(data["lead_lag"]) > 0
    assert len(data["pair_spreads"]) > 0


def test_ta_lab_studio_evaluate_valid_and_security_rejection() -> None:
    """POST /api/ta-lab/studio/evaluate runs safe AST grid and rejects unsafe formulas/grids."""
    res = client.post(
        "/api/ta-lab/studio/evaluate",
        json={
            "symbol": "VCB",
            "timeframe": "1D",
            "horizon": 5,
            "cost_bps": 35.0,
            "formula_expr": "cross_above(ema(close, fast), sma(close, slow))",
            "param_grid": {"fast": [9, 12], "slow": [26, 50]},
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["n_grid_evaluated"] == 4
    assert len(data["grid_results"]) == 4
    assert data["verdict"] in {"VERIFIED_SURVIVOR", "MARGINAL_EDGE", "SNOOPING_NOISE", "INSUFFICIENT_DATA"}

    # Unsafe Python injection must return 400 RFC 7807 ProblemDetails
    res_bad = client.post(
        "/api/ta-lab/studio/evaluate",
        json={
            "symbol": "VCB",
            "timeframe": "1D",
            "horizon": 5,
            "formula_expr": "__import__('os').system('echo pwn')",
            "param_grid": {},
        },
    )
    assert res_bad.status_code == 400

    # Oversized grid (> 64) must return 400
    res_big = client.post(
        "/api/ta-lab/studio/evaluate",
        json={
            "symbol": "VCB",
            "timeframe": "1D",
            "horizon": 5,
            "formula_expr": "cross_above(ema(close, fast), sma(close, slow))",
            "param_grid": {"fast": list(range(5, 15)), "slow": list(range(20, 30))},
        },
    )
    assert res_big.status_code == 400


def test_ta_lab_forecast_vcb_1d_and_validation() -> None:
    """GET /api/ta-lab/forecast/{symbol} returns 5 Walk-Forward models, Fan Chart, and guards invalid inputs."""
    res = client.get("/api/ta-lab/forecast/VCB?timeframe=1D&horizon=5&model_id=ENSEMBLE_QUANTILE")
    assert res.status_code == 200
    data = res.json()
    assert data["symbol"] == "VCB"
    assert data["timeframe"] == "1D"
    assert data["horizon"] == 5
    assert data["selected_model_id"] == "ENSEMBLE_QUANTILE"
    assert len(data["models"]) == 5
    for m in data["models"]:
        assert m["pred_price_q10"] <= m["pred_price_q25"] <= m["pred_price_q50"] <= m["pred_price_q75"] <= m["pred_price_q90"]
        assert m["expected_vol_annualized"] > 0.0
    assert len(data["fan_chart"]) >= 25

    res_bad_sym = client.get("/api/ta-lab/forecast/NOTABANK999")
    assert res_bad_sym.status_code == 400

    res_bad_tf = client.get("/api/ta-lab/forecast/VCB?timeframe=1H")
    assert res_bad_tf.status_code == 400
