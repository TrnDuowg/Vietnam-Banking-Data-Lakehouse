"""FastAPI Serving Router for Exhaustive TA Verification Lab (SPEC_19)."""

from __future__ import annotations

import json
import math
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Request
import numpy as np
import pandas as pd

from src.layer3_gold_analytics.ta_verification import CANONICAL_SCHOOLS, MODEL_REGISTRY
from src.layer3_gold_analytics.ta_verification.backtest_engine import (
    normalize_ohlcv_unit_scale,
    run_causal_backtest,
)
from src.layer3_gold_analytics.ta_verification.cross_stock import (
    BIG4_SYMBOLS,
    build_chain_linked_index,
)
from src.layer3_gold_analytics.ta_verification.explainer import build_whitebox_consensus
from src.layer3_gold_analytics.ta_verification.forecasting import FORECAST_MODEL_IDS
from src.layer3_gold_analytics.ta_verification.formula_dsl import (
    FormulaTimeoutError,
    FormulaValidationError,
    evaluate_formula_sandbox,
)
from src.layer3_gold_analytics.ta_verification.regime import REGIME_ALL, REGIME_SIDEWAY, REGIME_TRENDING
from src.layer3_gold_analytics.ta_verification.statistics import compute_diebold_mariano_hac
from src.serving.components.data_loader import get_duckdb_client
from src.serving.routers.dependencies import (
    RATE_LIMIT_COMPUTE,
    RATE_LIMIT_HEAVY_QUERY,
    limiter,
)
from src.serving.schemas import (
    TaCompareCurvePoint,
    TaCompareModelStats,
    TaCompareResponse,
    TaConsensusBannerModel,
    TaCrossStockResponse,
    TaForecastModelRow,
    TaForecastPathPointItem,
    TaForecastResponse,
    TaLeadLagItem,
    TaModelMetadataItem,
    TaPairSpreadItem,
    TaRegistryResponse,
    TaRrgItem,
    TaSchoolItem,
    TaScorecardResponse,
    TaScorecardRowItem,
    TaStudioEvaluateRequest,
    TaStudioEvaluateResponse,
)


router = APIRouter(tags=["TA Verification Lab"])

ALLOWED_TA_TIMEFRAMES = frozenset({"1D", "1W", "1H", "30m", "15m", "5m"})
ALLOWED_REGIMES = frozenset({REGIME_ALL, REGIME_TRENDING, REGIME_SIDEWAY})


def _safe_num(val: Any, default: float = 0.0, ndigits: int = 6) -> float:
    if val is None:
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f):
        return default
    return round(f, ndigits)


def _validate_ta_symbol(db: Any, symbol: str) -> str:
    try:
        return db._validate_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _validate_ta_timeframe(tf: str) -> str:
    clean = str(tf).strip()
    if clean == "1m":
        raise HTTPException(
            status_code=400,
            detail="Khung thời gian '1m' chỉ có 5 nến/mã (INSUFFICIENT_HISTORY). Vui lòng chọn 1D, 1W, 1H, 30m, 15m hoặc 5m.",
        )
    if clean not in ALLOWED_TA_TIMEFRAMES:
        raise HTTPException(
            status_code=400,
            detail=f"Khung thời gian '{clean}' không hợp lệ. Chỉ chấp nhận: {sorted(ALLOWED_TA_TIMEFRAMES)}.",
        )
    return clean


def _load_symbol_ohlcv(
    symbol: str, timeframe: str, include_context: bool = True
) -> tuple[str, pd.DataFrame, dict[str, pd.DataFrame]]:
    db = get_duckdb_client()
    clean_sym = _validate_ta_symbol(db, symbol)
    tf = _validate_ta_timeframe(timeframe)
    df = db.query(
        """
        SELECT bar_time, open, high, low, close, volume, daily_price_limit_pct, is_anomaly
        FROM gold.fact_market_bars
        WHERE symbol = ? AND timeframe = ?
        ORDER BY bar_time ASC
        """,
        [clean_sym, tf],
    )
    if df.empty or len(df) < 30:
        raise HTTPException(
            status_code=404,
            detail=f"Không đủ dữ liệu OHLCV sạch cho {clean_sym} trên khung {tf}.",
        )
    df["bar_time"] = pd.to_datetime(df["bar_time"])
    df = normalize_ohlcv_unit_scale(
        df.drop_duplicates(subset=["bar_time"]).set_index("bar_time", drop=False)
    )

    ctx: dict[str, pd.DataFrame] = {}
    if not include_context:
        return clean_sym, df, ctx

    # Lightweight sector/Big-4 context when intermarket model is evaluated
    bench_raw = db.query(
        """
        SELECT symbol, bar_time, close, is_anomaly
        FROM gold.fact_market_bars
        WHERE timeframe = ?
        ORDER BY bar_time ASC
        """,
        [tf],
    )
    ctx: dict[str, pd.DataFrame] = {}
    if not bench_raw.empty:
        bench_raw["bar_time"] = pd.to_datetime(bench_raw["bar_time"])
        panel_dict = {
            str(s): normalize_ohlcv_unit_scale(grp, price_cols=("close",))
            for s, grp in bench_raw.groupby("symbol", sort=False)
        }
        ctx["sector_index"] = build_chain_linked_index(panel_dict)
        ctx["big4_index"] = build_chain_linked_index(panel_dict, symbols_subset=BIG4_SYMBOLS)
    return clean_sym, df, ctx


@router.get("/api/ta-lab/registry", response_model=TaRegistryResponse)
@router.get("/api/v1/ta-lab/registry", response_model=TaRegistryResponse)
def get_ta_model_registry() -> TaRegistryResponse:
    """Trả về toàn bộ danh mục 10 trường phái và 65 mô hình TA chuẩn hóa."""
    schools = [
        TaSchoolItem(
            school_id=s.school_id,
            code=s.code,
            name_en=s.name_en,
            name_vi=s.name_vi,
            expected_count=s.expected_count,
            core_reference=s.core_reference,
        )
        for s in CANONICAL_SCHOOLS.values()
    ]
    models = [TaModelMetadataItem(**m.to_dict()) for m in MODEL_REGISTRY.list_models()]
    return TaRegistryResponse(total_models=len(models), schools=schools, models=models)


@router.get("/api/ta-lab/scorecard/{symbol}", response_model=TaScorecardResponse)
@router.get("/api/v1/ta-lab/scorecard/{symbol}", response_model=TaScorecardResponse)
@limiter.limit(RATE_LIMIT_HEAVY_QUERY)
def get_ta_scorecard(
    request: Request,
    symbol: str,
    timeframe: str = Query(default="1D"),
    horizon: int = Query(default=5, ge=1, le=60),
    regime: str = Query(default="ALL"),
    school_id: Optional[str] = Query(default=None),
) -> TaScorecardResponse:
    """Truy vấn Bảng Phong Thần 65 mô hình kèm SPA/MCS/FDR/PBO & Đồng Thuận Hộp Trắng."""
    db = get_duckdb_client()
    clean_sym = _validate_ta_symbol(db, symbol)
    tf = _validate_ta_timeframe(timeframe)
    reg = str(regime).strip().upper()
    if reg not in ALLOWED_REGIMES:
        raise HTTPException(
            status_code=400,
            detail=f"Chế độ thị trường '{regime}' không hợp lệ. Chỉ chấp nhận: ALL, TRENDING, SIDEWAY.",
        )
    if school_id is not None and school_id not in CANONICAL_SCHOOLS:
        raise HTTPException(status_code=400, detail=f"Mã trường phái '{school_id}' không hợp lệ.")

    sql = """
        SELECT *
        FROM gold.ta_model_scorecard
        WHERE symbol = ? AND timeframe = ? AND horizon = ? AND regime = ?
    """
    params: list[Any] = [clean_sym, tf, int(horizon), reg]
    df_all_schools = db.query(sql, params)
    if df_all_schools.empty:
        raise HTTPException(
            status_code=404,
            detail=f"Chưa có dữ liệu scorecard cho {clean_sym} (khung {tf}, H={horizon}, {reg}).",
        )

    banner = build_whitebox_consensus(
        symbol=clean_sym,
        timeframe=tf,
        horizon=int(horizon),
        regime_label=reg,
        scorecard_rows=df_all_schools,
    )
    df_view = df_all_schools[df_all_schools["school_id"] == school_id] if school_id else df_all_schools
    df_view = df_view.sort_values(
        by=["in_mcs_90", "fdr_q_value", "sharpe_annualized"],
        ascending=[False, True, False],
    )

    rows: list[TaScorecardRowItem] = []
    for _, r in df_view.iterrows():
        rows.append(
            TaScorecardRowItem(
                symbol=str(r["symbol"]),
                timeframe=str(r["timeframe"]),
                horizon=int(r["horizon"]),
                regime=str(r["regime"]),
                model_id=str(r["model_id"]),
                school_id=str(r["school_id"]),
                school_code=str(r["school_code"]),
                name_vi=str(r["name_vi"]),
                n_bars=int(r["n_bars"]),
                last_bar_time=str(r["last_bar_time"]) if pd.notna(r.get("last_bar_time")) else None,
                last_signal=int(r["last_signal"]),
                n_signals=int(r["n_signals"]),
                n_trades=int(r["n_trades"]),
                n_blocked_microstructure=int(r["n_blocked_microstructure"]),
                win_rate=_safe_num(r["win_rate"], 0.0, 4),
                bear_warning_accuracy=_safe_num(r["bear_warning_accuracy"], 0.0, 4),
                gross_mean_return=_safe_num(r["gross_mean_return"], 0.0, 6),
                net_mean_return=_safe_num(r["net_mean_return"], 0.0, 6),
                net_median_return=_safe_num(r["net_median_return"], 0.0, 6),
                expectancy_bps=_safe_num(r["expectancy_bps"], 0.0, 2),
                payoff_ratio=_safe_num(r["payoff_ratio"], 0.0, 3),
                profit_factor=_safe_num(r["profit_factor"], 0.0, 3),
                sharpe_annualized=_safe_num(r["sharpe_annualized"], 0.0, 3),
                max_drawdown=_safe_num(r["max_drawdown"], 0.0, 4),
                buy_hold_return=_safe_num(r["buy_hold_return"], 0.0, 4),
                excess_vs_bh=_safe_num(r["excess_vs_bh"], 0.0, 4),
                spa_vs_bh_pvalue=_safe_num(r["spa_vs_bh_pvalue"], 1.0, 4),
                spa_vs_cash_pvalue=_safe_num(r["spa_vs_cash_pvalue"], 1.0, 4),
                mcs_pvalue=_safe_num(r["mcs_pvalue"], 1.0, 4),
                in_mcs_90=bool(r["in_mcs_90"]),
                raw_hac_tstat=_safe_num(r["raw_hac_tstat"], 0.0, 3),
                raw_hac_pvalue=_safe_num(r["raw_hac_pvalue"], 1.0, 4),
                fdr_q_value=_safe_num(r["fdr_q_value"], 1.0, 4),
                pi0_estimate=_safe_num(r["pi0_estimate"], 1.0, 4),
                cscv_pbo=_safe_num(r["cscv_pbo"], 0.5, 4),
                verdict_badge=str(r["verdict_badge"]),
            )
        )

    badges = df_view["verdict_badge"].value_counts().to_dict()
    consensus_model = TaConsensusBannerModel(
        symbol=banner.symbol,
        timeframe=banner.timeframe,
        horizon=banner.horizon,
        total_models=banner.total_models,
        bullish_count=banner.bullish_count,
        bearish_count=banner.bearish_count,
        neutral_count=banner.neutral_count,
        verified_bullish_count=banner.verified_bullish_count,
        verified_bearish_count=banner.verified_bearish_count,
        verified_weighted_score=_safe_num(banner.verified_weighted_score, 0.0, 2),
        regime_label=banner.regime_label,
        consensus_label_vi=banner.consensus_label_vi,
        summary_vi=banner.summary_vi,
        school_breakdown=banner.school_breakdown,  # type: ignore[arg-type]
        top_bullish_drivers=banner.top_bullish_drivers,  # type: ignore[arg-type]
        top_bearish_drivers=banner.top_bearish_drivers,  # type: ignore[arg-type]
    )

    return TaScorecardResponse(
        symbol=clean_sym,
        timeframe=tf,
        horizon=int(horizon),
        regime=reg,
        total_rows=len(rows),
        verified_survivors=int(badges.get("VERIFIED_SURVIVOR", 0)),
        marginal_edges=int(badges.get("MARGINAL_EDGE", 0)),
        snooping_noise=int(badges.get("SNOOPING_NOISE", 0)),
        insufficient_data=int(badges.get("INSUFFICIENT_DATA", 0)),
        consensus=consensus_model,
        rows=rows,
    )


@router.get("/api/ta-lab/compare", response_model=TaCompareResponse)
@router.get("/api/v1/ta-lab/compare", response_model=TaCompareResponse)
@limiter.limit(RATE_LIMIT_HEAVY_QUERY)
def compare_ta_models_diebold_mariano(
    request: Request,
    symbol: str = Query(default="VCB"),
    timeframe: str = Query(default="1D"),
    horizon: int = Query(default=5, ge=1, le=60),
    model_a: str = Query(default="MA_SMA_CROSS"),
    model_b: str = Query(default="TREND_MACD_SIGNAL"),
) -> TaCompareResponse:
    """So sánh trực tiếp 2 mô hình TA bằng kiểm định Diebold-Mariano HAC & đường cong vốn."""
    if not MODEL_REGISTRY.has(model_a):
        raise HTTPException(status_code=400, detail=f"Không tìm thấy mô hình A: '{model_a}'.")
    if not MODEL_REGISTRY.has(model_b):
        raise HTTPException(status_code=400, detail=f"Không tìm thấy mô hình B: '{model_b}'.")

    clean_sym, df, ctx = _load_symbol_ohlcv(symbol, timeframe)
    m_a = MODEL_REGISTRY.get(model_a)
    m_b = MODEL_REGISTRY.get(model_b)

    sig_a = m_a.compute_signals(df, context=ctx)
    sig_b = m_b.compute_signals(df, context=ctx)
    bt_a = run_causal_backtest(df, sig_a, model_id=model_a, symbol=clean_sym, timeframe=timeframe, horizon=horizon, include_regime_breakdown=False)
    bt_b = run_causal_backtest(df, sig_b, model_id=model_b, symbol=clean_sym, timeframe=timeframe, horizon=horizon, include_regime_breakdown=False)

    dm = compute_diebold_mariano_hac(bt_a.dense_net_returns, bt_b.dense_net_returns, horizon=horizon)
    eq_a = 100.0 * np.cumprod(1.0 + np.clip(bt_a.dense_net_returns, -0.95, 5.0))
    eq_b = 100.0 * np.cumprod(1.0 + np.clip(bt_b.dense_net_returns, -0.95, 5.0))
    eq_bh = 100.0 * np.cumprod(1.0 + np.clip(bt_a.benchmark_returns, -0.95, 5.0))

    n = len(df)
    max_pts = 220
    if n > max_pts:
        indices = sorted(set(np.linspace(0, n - 1, num=max_pts, dtype=int).tolist()))
    else:
        indices = list(range(n))

    bar_times = df["bar_time"].tolist()
    curve = [
        TaCompareCurvePoint(
            bar_time=bar_times[i].isoformat() if hasattr(bar_times[i], "isoformat") else str(bar_times[i]),
            equity_a=_safe_num(eq_a[i], 100.0, 2),
            equity_b=_safe_num(eq_b[i], 100.0, 2),
            equity_bh=_safe_num(eq_bh[i], 100.0, 2),
        )
        for i in indices
    ]

    verdict_map = {
        "MODEL_A_BETTER": f"{m_a.metadata.name_vi} vượt trội có ý nghĩa thống kê (p <= 0.05) so với {m_b.metadata.name_vi}.",
        "MODEL_B_BETTER": f"{m_b.metadata.name_vi} vượt trội có ý nghĩa thống kê (p <= 0.05) so với {m_a.metadata.name_vi}.",
        "MODEL_A_MARGINAL": f"{m_a.metadata.name_vi} nhỉnh hơn ở mức biên (p <= 0.10).",
        "MODEL_B_MARGINAL": f"{m_b.metadata.name_vi} nhỉnh hơn ở mức biên (p <= 0.10).",
        "INDISTINGUISHABLE": "Không có sự khác biệt thống kê rõ rệt giữa hai mô hình dưới phương sai HAC.",
        "INSUFFICIENT_DATA": "Không đủ quan sát để chạy kiểm định Diebold-Mariano.",
    }

    sc_a = bt_a.scorecards[0]
    sc_b = bt_b.scorecards[0]
    return TaCompareResponse(
        symbol=clean_sym,
        timeframe=timeframe,
        horizon=horizon,
        model_a=TaCompareModelStats(
            model_id=model_a,
            name_vi=m_a.metadata.name_vi,
            n_trades=sc_a.n_trades,
            win_rate=_safe_num(sc_a.win_rate, 0.0, 4),
            expectancy_bps=_safe_num(sc_a.expectancy_bps, 0.0, 2),
            sharpe_annualized=_safe_num(sc_a.sharpe_annualized, 0.0, 3),
            max_drawdown=_safe_num(sc_a.max_drawdown, 0.0, 4),
            total_net_return=_safe_num((eq_a[-1] / 100.0) - 1.0, 0.0, 4),
        ),
        model_b=TaCompareModelStats(
            model_id=model_b,
            name_vi=m_b.metadata.name_vi,
            n_trades=sc_b.n_trades,
            win_rate=_safe_num(sc_b.win_rate, 0.0, 4),
            expectancy_bps=_safe_num(sc_b.expectancy_bps, 0.0, 2),
            sharpe_annualized=_safe_num(sc_b.sharpe_annualized, 0.0, 3),
            max_drawdown=_safe_num(sc_b.max_drawdown, 0.0, 4),
            total_net_return=_safe_num((eq_b[-1] / 100.0) - 1.0, 0.0, 4),
        ),
        buy_hold_return=_safe_num(sc_a.buy_hold_return, 0.0, 4),
        dm_stat=_safe_num(dm.dm_stat, 0.0, 3),
        p_value=_safe_num(dm.p_value, 1.0, 4),
        mean_diff_bps=_safe_num(dm.mean_diff_bps, 0.0, 2),
        hac_lag=dm.hac_lag,
        n_obs=dm.n_obs,
        verdict=dm.verdict,
        verdict_vi=verdict_map.get(dm.verdict, dm.verdict),
        equity_curve=curve,
    )


@router.get("/api/ta-lab/cross-stock", response_model=TaCrossStockResponse)
@router.get("/api/v1/ta-lab/cross-stock", response_model=TaCrossStockResponse)
@limiter.limit(RATE_LIMIT_HEAVY_QUERY)
def get_cross_stock_analytics(
    request: Request,
    timeframe: str = Query(default="1D"),
    leader: Optional[str] = Query(default=None),
) -> TaCrossStockResponse:
    """Trả về JdK RRG 27 ngân hàng, Lead-Lag nhóm Big 4 và Pair Ratio Z-score."""
    tf = _validate_ta_timeframe(timeframe)
    db = get_duckdb_client()
    rrg_df = db.query(
        "SELECT * FROM gold.ta_cross_stock_rrg WHERE timeframe = ? ORDER BY symbol ASC",
        [tf],
    )
    if leader:
        clean_leader = _validate_ta_symbol(db, leader)
        ll_df = db.query(
            "SELECT * FROM gold.ta_cross_stock_lead_lag WHERE timeframe = ? AND leader = ? ORDER BY ABS(t_stat) DESC LIMIT 60",
            [tf, clean_leader],
        )
    else:
        ll_df = db.query(
            "SELECT * FROM gold.ta_cross_stock_lead_lag WHERE timeframe = ? ORDER BY ABS(t_stat) DESC LIMIT 60",
            [tf],
        )
    pair_df = db.query(
        "SELECT * FROM gold.ta_pair_spreads WHERE timeframe = ? ORDER BY ABS(current_zscore) DESC",
        [tf],
    )

    rrg_items = [
        TaRrgItem(
            timeframe=str(r["timeframe"]),
            symbol=str(r["symbol"]),
            bar_time=str(r["bar_time"]),
            rs_ratio=_safe_num(r["rs_ratio"], 100.0, 3),
            rs_momentum=_safe_num(r["rs_momentum"], 100.0, 3),
            quadrant=str(r["quadrant"]),
            relative_return_20d=_safe_num(r["relative_return_20d"], 0.0, 5),
            trail=json.loads(str(r["trail_json"])) if pd.notna(r.get("trail_json")) else [],
        )
        for _, r in rrg_df.iterrows()
    ]
    ll_items = [
        TaLeadLagItem(
            timeframe=str(r["timeframe"]),
            leader=str(r["leader"]),
            follower=str(r["follower"]),
            lag=int(r["lag"]),
            correlation=_safe_num(r["correlation"], 0.0, 4),
            predictive_beta=_safe_num(r["predictive_beta"], 0.0, 4),
            t_stat=_safe_num(r["t_stat"], 0.0, 3),
            n_obs=int(r["n_obs"]),
        )
        for _, r in ll_df.iterrows()
    ]
    pair_items = [
        TaPairSpreadItem(
            timeframe=str(r["timeframe"]),
            symbol_a=str(r["symbol_a"]),
            symbol_b=str(r["symbol_b"]),
            correlation=_safe_num(r["correlation"], 0.0, 4),
            current_zscore=_safe_num(r["current_zscore"], 0.0, 3),
            signal_direction=str(r["signal_direction"]),
            mean_reversion_hit_rate_5d=_safe_num(r["mean_reversion_hit_rate_5d"], 0.0, 4),
            n_events=int(r["n_events"]),
        )
        for _, r in pair_df.iterrows()
    ]
    return TaCrossStockResponse(timeframe=tf, rrg=rrg_items, lead_lag=ll_items, pair_spreads=pair_items)


import threading

_STUDIO_SEMAPHORE = threading.Semaphore(2)


@router.post("/api/ta-lab/studio/evaluate", response_model=TaStudioEvaluateResponse)
@router.post("/api/v1/ta-lab/studio/evaluate", response_model=TaStudioEvaluateResponse)
@limiter.limit(RATE_LIMIT_COMPUTE)
def evaluate_custom_ta_formula(request: Request, payload: TaStudioEvaluateRequest) -> TaStudioEvaluateResponse:
    """Thực thi công thức AST tùy biến trong sandbox an toàn kèm SPA & PBO (Scenario 3)."""
    from src.layer3_gold_analytics.ta_verification.formula_dsl import validate_formula_and_grid

    try:
        validate_formula_and_grid(payload.formula_expr, payload.param_grid)
    except FormulaValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not _STUDIO_SEMAPHORE.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Hệ thống Formula Studio đang bận xử lý tác vụ khác. Vui lòng thử lại sau vài giây.",
        )
    try:
        clean_sym, df, _ = _load_symbol_ohlcv(payload.symbol, payload.timeframe, include_context=False)
        try:
            out = evaluate_formula_sandbox(
                df=df,
                formula_expr=payload.formula_expr,
                symbol=clean_sym,
                timeframe=payload.timeframe,
                horizon=payload.horizon,
                cost_bps=payload.cost_bps,
                param_grid_spec=payload.param_grid,
                timeout_sec=2.0,
            )
        except FormulaValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FormulaTimeoutError as exc:
            raise HTTPException(status_code=408, detail=str(exc)) from exc
    finally:
        _STUDIO_SEMAPHORE.release()

    return TaStudioEvaluateResponse(
        formula_expr=out.formula_expr,
        symbol=out.symbol,
        timeframe=out.timeframe,
        horizon=out.horizon,
        n_grid_evaluated=out.n_grid_evaluated,
        best_params=out.best_params,
        n_trades=out.n_trades,
        win_rate=_safe_num(out.win_rate, 0.0, 4),
        expectancy_bps=_safe_num(out.expectancy_bps, 0.0, 2),
        sharpe_annualized=_safe_num(out.sharpe_annualized, 0.0, 4),
        max_drawdown=_safe_num(out.max_drawdown, 0.0, 4),
        spa_p_value=_safe_num(out.spa_p_value, 1.0, 4),
        cscv_pbo=_safe_num(out.cscv_pbo, 0.5, 4),
        verdict=out.verdict,
        elapsed_ms=_safe_num(out.elapsed_ms, 0.0, 2),
        grid_results=out.grid_results,  # type: ignore[arg-type]
    )


@router.get("/api/ta-lab/forecast/{symbol}", response_model=TaForecastResponse)
@router.get("/api/v1/ta-lab/forecast/{symbol}", response_model=TaForecastResponse)
@limiter.limit(RATE_LIMIT_HEAVY_QUERY)
def get_ta_walk_forward_forecast(
    request: Request,
    symbol: str,
    timeframe: str = Query(default="1D"),
    horizon: int = Query(default=5, ge=1, le=60),
    model_id: str = Query(default="ENSEMBLE_QUANTILE"),
) -> TaForecastResponse:
    """Truy vấn kết quả dự báo chuỗi thời gian Walk-Forward, Fan Chart ACI & Log-HAR-RV (SPEC_20)."""
    db = get_duckdb_client()
    clean_sym = _validate_ta_symbol(db, symbol)
    tf = str(timeframe).strip()
    if tf not in {"1D", "1W"}:
        raise HTTPException(
            status_code=400,
            detail=f"Dự báo chuỗi thời gian Walk-Forward chỉ hỗ trợ khung 1D và 1W (nhận được '{timeframe}').",
        )
    selected_model = str(model_id).strip().upper()
    if selected_model not in FORECAST_MODEL_IDS:
        raise HTTPException(
            status_code=400,
            detail=f"Mã mô hình dự báo '{model_id}' không hợp lệ. Chấp nhận: {', '.join(FORECAST_MODEL_IDS)}.",
        )

    m_df = db.query(
        """
        SELECT *
        FROM gold.ta_forecast_metrics
        WHERE symbol = ? AND timeframe = ? AND horizon = ?
        """,
        [clean_sym, tf, int(horizon)],
    )
    if m_df.empty:
        raise HTTPException(
            status_code=404,
            detail=f"Chưa có dữ liệu dự báo cho {clean_sym} (khung {tf}, H={horizon}).",
        )

    p_df = db.query(
        """
        SELECT *
        FROM gold.ta_forecast_paths
        WHERE symbol = ? AND timeframe = ? AND horizon = ? AND model_id = ?
        ORDER BY step_index ASC
        """,
        [clean_sym, tf, int(horizon), selected_model],
    )

    order_rank = {mid: idx for idx, mid in enumerate(FORECAST_MODEL_IDS)}
    m_df = m_df.copy()
    m_df["_rank"] = m_df["model_id"].map(lambda x: order_rank.get(str(x), 99))
    m_df = m_df.sort_values("_rank").drop(columns=["_rank"])

    models = [
        TaForecastModelRow(
            symbol=str(r["symbol"]),
            timeframe=str(r["timeframe"]),
            horizon=int(r["horizon"]),
            model_id=str(r["model_id"]),
            model_name_vi=str(r["model_name_vi"]),
            n_oos_evals=int(r["n_oos_evals"]),
            rmse_bps=_safe_num(r["rmse_bps"], 0.0, 2),
            mae_bps=_safe_num(r["mae_bps"], 0.0, 2),
            directional_accuracy=_safe_num(r["directional_accuracy"], 0.5, 4),
            pinball_loss_bps=_safe_num(r["pinball_loss_bps"], 0.0, 2),
            coverage_80=_safe_num(r["coverage_80"], 0.8, 4),
            dm_stat_vs_rw=_safe_num(r["dm_stat_vs_rw"], 0.0, 3),
            dm_pvalue_vs_rw=_safe_num(r["dm_pvalue_vs_rw"], 1.0, 4),
            beats_random_walk=bool(r["beats_random_walk"]),
            last_close=_safe_num(r["last_close"], 0.0, 4),
            pred_return_median_bps=_safe_num(r["pred_return_median_bps"], 0.0, 2),
            pred_price_q10=_safe_num(r["pred_price_q10"], 0.0, 4),
            pred_price_q25=_safe_num(r["pred_price_q25"], 0.0, 4),
            pred_price_q50=_safe_num(r["pred_price_q50"], 0.0, 4),
            pred_price_q75=_safe_num(r["pred_price_q75"], 0.0, 4),
            pred_price_q90=_safe_num(r["pred_price_q90"], 0.0, 4),
            expected_vol_annualized=_safe_num(r["expected_vol_annualized"], 0.2, 4),
            vol_regime=str(r["vol_regime"]),
            last_bar_time=str(r["last_bar_time"]),
        )
        for _, r in m_df.iterrows()
    ]

    def _opt_float(v: Any) -> Optional[float]:
        if v is None or pd.isna(v):
            return None
        num = float(v)
        return round(num, 4) if math.isfinite(num) else None

    fan_chart = [
        TaForecastPathPointItem(
            symbol=str(r["symbol"]),
            timeframe=str(r["timeframe"]),
            horizon=int(r["horizon"]),
            model_id=str(r["model_id"]),
            step_index=int(r["step_index"]),
            bar_label=str(r["bar_label"]),
            actual_close=_opt_float(r.get("actual_close")),
            oos_pred_close=_opt_float(r.get("oos_pred_close")),
            q10=_opt_float(r.get("q10")),
            q25=_opt_float(r.get("q25")),
            q50=_opt_float(r.get("q50")),
            q75=_opt_float(r.get("q75")),
            q90=_opt_float(r.get("q90")),
        )
        for _, r in p_df.iterrows()
    ]

    return TaForecastResponse(
        symbol=clean_sym,
        timeframe=tf,
        horizon=int(horizon),
        selected_model_id=selected_model,
        models=models,
        fan_chart=fan_chart,
    )
