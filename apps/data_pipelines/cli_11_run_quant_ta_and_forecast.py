"""CLI 11: Exhaustive TA Machine Verification & Walk-Forward Forecasting Pipeline.

Reads real market OHLCV bars from ``gold_fact_market_bars.parquet``, excludes
corrupted/1m frames (<10 bars), runs all 65 causal TA models across 10 schools
with T+1 next-open execution + VN microstructure guards, applies Hansen SPA,
Hansen 90% MCS, Storey/BH FDR, and CSCV PBO, computes cross-stock JdK RRG /
Big-4 Lead-Lag / Pair Spreads, materializes 5 Gold ZSTD Parquet tables, and
registers ``gold.ta_*`` DuckDB views.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACT_MACRO_PARQUET,
    GOLD_FACTS_DIR,
    GOLD_TA_CROSS_STOCK_LEAD_LAG_PARQUET,
    GOLD_TA_CROSS_STOCK_RRG_PARQUET,
    GOLD_TA_MODEL_REGISTRY_PARQUET,
    GOLD_TA_FORECAST_METRICS_PARQUET,
    GOLD_TA_FORECAST_PATHS_PARQUET,
    GOLD_TA_PAIR_SPREADS_PARQUET,
    GOLD_TA_SCORECARD_PARQUET,
    GOLD_TA_VERIFICATION_DIR,
)
from src.layer3_gold_analytics.ta_verification.forecasting import run_walk_forward_forecast
from src.layer3_gold_analytics.ta_verification import CANONICAL_SCHOOLS, MODEL_REGISTRY
from src.layer3_gold_analytics.ta_verification.backtest_engine import (
    DEFAULT_ROUND_TRIP_COST_BPS,
    normalize_ohlcv_unit_scale,
    run_causal_backtest,
)
from src.layer3_gold_analytics.ta_verification.cross_stock import (
    BIG4_SYMBOLS,
    build_chain_linked_index,
    compute_big4_lead_lag_matrix,
    compute_jdk_rrg_snapshots,
    compute_pair_ratio_spreads,
)
from src.layer3_gold_analytics.ta_verification.regime import (
    REGIME_ALL,
    REGIME_SIDEWAY,
    REGIME_TRENDING,
    classify_market_regime,
)
from src.layer3_gold_analytics.ta_verification.statistics import (
    assign_verification_badge,
    compute_bh_storey_fdr,
    compute_cscv_pbo,
    compute_hac_raw_pvalues,
    compute_model_confidence_set,
    run_hansen_spa_test,
)


VALID_TIMEFRAMES: tuple[str, ...] = ("1D", "1W", "1H", "30m", "15m", "5m")
DEFAULT_HORIZONS: tuple[int, ...] = (3, 5, 10, 20)
MIN_BARS_REQUIRED = 80


def _build_registry_dataframe() -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for meta in MODEL_REGISTRY.list_models():
        spec = CANONICAL_SCHOOLS[meta.school_id]
        rows.append(
            {
                "model_id": meta.model_id,
                "school_id": meta.school_id,
                "school_code": spec.code,
                "school_name_en": spec.name_en,
                "school_name_vi": spec.name_vi,
                "name": meta.name,
                "name_vi": meta.name_vi,
                "category": meta.category,
                "formula_summary": meta.formula_summary,
                "default_params_json": json.dumps(meta.default_params, sort_keys=True),
                "param_grid_json": json.dumps(list(meta.param_grid), sort_keys=True),
                "literature_ref": meta.literature_ref,
                "warmup_bars": int(meta.warmup_bars),
                "is_causal": bool(meta.is_causal),
                "requires_cross_stock": bool(meta.requires_cross_stock),
                "description_vi": meta.description_vi,
                "pitfalls_vi": meta.pitfalls_vi,
                "tags_json": json.dumps(list(meta.tags)),
            }
        )
    return pd.DataFrame(rows)


def _evaluate_universe_stats(
    excess_bh_mat: np.ndarray,
    dense_net_mat: np.ndarray,
    horizon: int,
    n_boot: int,
) -> tuple[float, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """Compute Hansen SPA (vs BH & vs Cash), 90% MCS, and Storey/BH FDR q-values."""
    if excess_bh_mat.shape[0] < 30 or excess_bh_mat.shape[1] < 2:
        m_cnt = excess_bh_mat.shape[1]
        return (
            1.0,
            1.0,
            np.ones(m_cnt, dtype=np.float64),
            np.zeros(m_cnt, dtype=bool),
            np.zeros(m_cnt, dtype=np.float64),
            np.ones(m_cnt, dtype=np.float64),
            np.ones(m_cnt, dtype=np.float64),
            1.0,
        )

    avg_block = max(10, int(horizon))
    spa_bh = run_hansen_spa_test(excess_bh_mat, n_boot=n_boot, avg_block_len=avg_block, seed=42)
    spa_cash = run_hansen_spa_test(dense_net_mat, n_boot=n_boot, avg_block_len=avg_block, seed=42)
    mcs_pvals, in_mcs = compute_model_confidence_set(
        dense_net_mat, alpha=0.10, n_boot=n_boot, avg_block_len=avg_block, seed=42
    )
    t_stats, raw_pvals = compute_hac_raw_pvalues(dense_net_mat, one_sided_positive=True)
    fdr_qvals, pi0 = compute_bh_storey_fdr(raw_pvals, lam=0.5)
    return (
        spa_bh.p_value_consistent,
        spa_cash.p_value_consistent,
        mcs_pvals,
        in_mcs,
        t_stats,
        raw_pvals,
        fdr_qvals,
        pi0,
    )


def run_exhaustive_ta_verification(
    timeframes: tuple[str, ...] = VALID_TIMEFRAMES,
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    cost_bps: float = DEFAULT_ROUND_TRIP_COST_BPS,
    n_boot: int = 200,
) -> dict[str, Any]:
    """Execute complete multi-school, multi-timeframe TA verification pipeline."""
    t0 = time.perf_counter()
    print("=" * 80)
    print("  [STAGE 3 / CLI-11 / ta-verify] EXHAUSTIVE TA MACHINE VERIFICATION ENGINE (65 MODELS)")
    print("=" * 80)

    bars_path = GOLD_FACTS_DIR / "gold_fact_market_bars.parquet"
    if not bars_path.exists():
        raise FileNotFoundError(f"Missing gold_fact_market_bars.parquet at {bars_path}")

    df_all = pd.read_parquet(bars_path)
    df_all["bar_time"] = pd.to_datetime(df_all["bar_time"])

    GOLD_TA_VERIFICATION_DIR.mkdir(parents=True, exist_ok=True)
    evaluated_at = datetime.now(timezone.utc).isoformat()
    models = MODEL_REGISTRY.list_instances()

    registry_df = _build_registry_dataframe()
    scorecard_rows: list[dict[str, Any]] = []
    rrg_rows: list[dict[str, Any]] = []
    lead_lag_rows: list[dict[str, Any]] = []
    pair_spread_rows: list[dict[str, Any]] = []
    pbo_cache: dict[tuple[str, str, int, str], float] = {}

    for tf in timeframes:
        if tf == "1m":
            continue
        tf_df = df_all[df_all["timeframe"] == tf]
        if tf_df.empty:
            continue

        bars_by_sym: dict[str, pd.DataFrame] = {}
        for sym, grp in tf_df.groupby("symbol", sort=True):
            cleaned = normalize_ohlcv_unit_scale(
                grp.sort_values("bar_time")
                .drop_duplicates(subset=["bar_time"])
                .set_index("bar_time", drop=False)
            )
            if len(cleaned) >= MIN_BARS_REQUIRED:
                bars_by_sym[str(sym)] = cleaned

        if not bars_by_sym:
            continue

        sec_idx = build_chain_linked_index(bars_by_sym)
        big4_idx = build_chain_linked_index(bars_by_sym, symbols_subset=BIG4_SYMBOLS)
        context = {"sector_index": sec_idx, "big4_index": big4_idx}

        # Cross-stock metrics per timeframe
        for rrg_pt in compute_jdk_rrg_snapshots(bars_by_sym, sector_index_df=sec_idx):
            rrg_rows.append(
                {
                    "timeframe": tf,
                    "symbol": rrg_pt.symbol,
                    "bar_time": rrg_pt.bar_time,
                    "rs_ratio": rrg_pt.rs_ratio,
                    "rs_momentum": rrg_pt.rs_momentum,
                    "quadrant": rrg_pt.quadrant,
                    "relative_return_20d": rrg_pt.relative_return_20d,
                    "trail_json": json.dumps(rrg_pt.trail),
                }
            )
        for ll in compute_big4_lead_lag_matrix(bars_by_sym):
            lead_lag_rows.append(
                {
                    "timeframe": tf,
                    "leader": ll.leader,
                    "follower": ll.follower,
                    "lag": ll.lag,
                    "correlation": ll.correlation,
                    "predictive_beta": ll.predictive_beta,
                    "t_stat": ll.t_stat,
                    "n_obs": ll.n_obs,
                }
            )
        for ps in compute_pair_ratio_spreads(bars_by_sym):
            pair_spread_rows.append(
                {
                    "timeframe": tf,
                    "symbol_a": ps.symbol_a,
                    "symbol_b": ps.symbol_b,
                    "correlation": ps.correlation,
                    "current_zscore": ps.current_zscore,
                    "signal_direction": ps.signal_direction,
                    "mean_reversion_hit_rate_5d": ps.mean_reversion_hit_rate_5d,
                    "n_events": ps.n_events,
                }
            )

        tf_t0 = time.perf_counter()
        boot_iters = max(20, int(n_boot))

        for sym, df_sym in sorted(bars_by_sym.items()):
            last_bt = df_sym["bar_time"].iloc[-1]
            last_bt_str = last_bt.isoformat() if hasattr(last_bt, "isoformat") else str(last_bt)
            regimes_arr = classify_market_regime(df_sym).to_numpy(dtype=object)
            close_arr = df_sym["close"].to_numpy(dtype=np.float64)
            bench_ret_sym = np.zeros(len(close_arr), dtype=np.float64)
            if len(close_arr) > 1:
                valid_c = (close_arr[:-1] > 0.0) & np.isfinite(close_arr[:-1]) & np.isfinite(close_arr[1:])
                bench_ret_sym[1:] = np.where(valid_c, (close_arr[1:] / np.where(valid_c, close_arr[:-1], 1.0)) - 1.0, 0.0)

            # 1) Precompute default signals once per (sym, tf, model)
            default_signals = [model.compute_signals(df_sym, context=context) for model in models]

            # 2) Compute CSCV PBO once per school from school-grouped active returns at H=5 (cached per sym)
            pbo_by_model: list[float] = [0.5] * len(models)

            # 3) Evaluate horizons (run H=5 first so school CSCV PBO populates cleanly for all horizons)
            ordered_horizons = sorted(horizons, key=lambda hv: (hv != 5, hv))
            for h in ordered_horizons:
                bt_results = [
                    run_causal_backtest(
                        df=df_sym,
                        signals=default_signals[i],
                        model_id=models[i].metadata.model_id,
                        symbol=sym,
                        timeframe=tf,
                        horizon=h,
                        cost_bps=cost_bps,
                        include_regime_breakdown=True,
                        precomputed_regimes=regimes_arr,
                        precomputed_bench_ret=bench_ret_sym,
                    )
                    for i in range(len(models))
                ]

                dense_full = np.column_stack([r.dense_net_returns for r in bt_results])
                bench_full = bt_results[0].benchmark_returns

                # 2) Compute CSCV PBO per (sym, tf, horizon) — fallback to full universe when school has < 6 models
                pbo_by_model: list[float] = [0.5] * len(models)
                if len(df_sym) >= 90:
                    universe_pbo = float(compute_cscv_pbo(dense_full, n_blocks=8).pbo)
                    school_indices: dict[str, list[int]] = {}
                    for m_i, model in enumerate(models):
                        school_indices.setdefault(model.metadata.school_id, []).append(m_i)
                    for sid, idxs in school_indices.items():
                        s_pbo = (
                            float(compute_cscv_pbo(dense_full[:, idxs], n_blocks=8).pbo)
                            if len(idxs) >= 6
                            else universe_pbo
                        )
                        for m_i in idxs:
                            pbo_by_model[m_i] = s_pbo
                            pbo_cache[(sym, tf, h, models[m_i].metadata.model_id)] = s_pbo
                else:
                    for m_i in range(len(models)):
                        pbo_by_model[m_i] = pbo_cache.get((sym, tf, h, models[m_i].metadata.model_id), 0.5)
                (
                    all_spa_bh_p,
                    all_spa_cash_p,
                    all_mcs_pvals,
                    all_in_mcs_mask,
                    all_raw_tstats,
                    all_raw_pvals,
                    all_fdr_qvals,
                    all_pi0_est,
                ) = _evaluate_universe_stats(
                    excess_bh_mat=dense_full - bench_full[:, None],
                    dense_net_mat=dense_full,
                    horizon=h,
                    n_boot=boot_iters,
                )

                for reg_idx, reg_name in enumerate((REGIME_ALL, REGIME_TRENDING, REGIME_SIDEWAY)):
                    if reg_name == REGIME_ALL:
                        spa_bh_p = all_spa_bh_p
                        spa_cash_p = all_spa_cash_p
                        mcs_pvals = all_mcs_pvals
                        in_mcs_mask = all_in_mcs_mask
                        raw_tstats = all_raw_tstats
                        raw_pvals = all_raw_pvals
                        fdr_qvals = all_fdr_qvals
                        pi0_est = all_pi0_est
                    else:
                        mask = regimes_arr == reg_name
                        dense_slice = dense_full[mask]
                        bench_slice = bench_full[mask]
                        if len(dense_slice) >= 30:
                            (
                                spa_bh_p,
                                spa_cash_p,
                                mcs_pvals,
                                in_mcs_mask,
                                raw_tstats,
                                raw_pvals,
                                fdr_qvals,
                                pi0_est,
                            ) = _evaluate_universe_stats(
                                excess_bh_mat=dense_slice - bench_slice[:, None],
                                dense_net_mat=dense_slice,
                                horizon=h,
                                n_boot=boot_iters,
                            )
                        else:
                            m_cnt = len(models)
                            spa_bh_p = 1.0
                            spa_cash_p = 1.0
                            mcs_pvals = np.ones(m_cnt, dtype=np.float64)
                            in_mcs_mask = np.zeros(m_cnt, dtype=bool)
                            raw_tstats = np.zeros(m_cnt, dtype=np.float64)
                            raw_pvals = np.ones(m_cnt, dtype=np.float64)
                            fdr_qvals = np.ones(m_cnt, dtype=np.float64)
                            pi0_est = 1.0

                    for m_i, model in enumerate(models):
                        sc = bt_results[m_i].scorecards[reg_idx]
                        spec = CANONICAL_SCHOOLS[model.metadata.school_id]
                        last_sig = int(default_signals[m_i].iloc[-1]) if not default_signals[m_i].empty else 0
                        mcs_p = float(mcs_pvals[m_i])
                        in_mcs = bool(in_mcs_mask[m_i])
                        q_val = float(fdr_qvals[m_i])
                        pbo_v = float(pbo_by_model[m_i])
                        badge = assign_verification_badge(
                            n_trades=sc.n_trades,
                            fdr_q_value=q_val,
                            in_mcs_90=in_mcs,
                            spa_pvalue=spa_cash_p,
                            pbo=pbo_v,
                            net_mean_return=sc.net_mean_return,
                        )
                        scorecard_rows.append(
                            {
                                "symbol": sym,
                                "timeframe": tf,
                                "horizon": int(h),
                                "regime": reg_name,
                                "model_id": model.metadata.model_id,
                                "school_id": model.metadata.school_id,
                                "school_code": spec.code,
                                "name_vi": model.metadata.name_vi,
                                "n_bars": int(len(df_sym)),
                                "last_bar_time": last_bt_str,
                                "last_signal": last_sig,
                                "n_signals": int(sc.n_signals),
                                "n_trades": int(sc.n_trades),
                                "n_blocked_microstructure": int(sc.n_blocked_microstructure),
                                "win_rate": round(sc.win_rate, 6),
                                "bear_warning_accuracy": round(sc.bear_warning_accuracy, 6),
                                "gross_mean_return": round(sc.gross_mean_return, 6),
                                "net_mean_return": round(sc.net_mean_return, 6),
                                "net_median_return": round(sc.net_median_return, 6),
                                "expectancy_bps": round(sc.expectancy_bps, 2),
                                "payoff_ratio": round(sc.payoff_ratio, 4),
                                "profit_factor": round(sc.profit_factor, 4),
                                "sharpe_annualized": round(sc.sharpe_annualized, 4),
                                "max_drawdown": round(sc.max_drawdown, 6),
                                "buy_hold_return": round(sc.buy_hold_return, 6),
                                "excess_vs_bh": round(sc.excess_vs_bh, 6),
                                "spa_vs_bh_pvalue": round(spa_bh_p, 6),
                                "spa_vs_cash_pvalue": round(spa_cash_p, 6),
                                "mcs_pvalue": round(mcs_p, 6),
                                "in_mcs_90": in_mcs,
                                "raw_hac_tstat": round(float(raw_tstats[m_i]), 4),
                                "raw_hac_pvalue": round(float(raw_pvals[m_i]), 6),
                                "fdr_q_value": round(q_val, 6),
                                "pi0_estimate": round(float(pi0_est), 4),
                                "cscv_pbo": round(pbo_v, 4),
                                "verdict_badge": badge,
                                "evaluated_at": evaluated_at,
                            }
                        )

        print(
            f"  [TF={tf}] Evaluated {len(bars_by_sym)} banks x {len(models)} models in "
            f"{time.perf_counter() - tf_t0:.2f}s"
        )

    outputs: list[tuple[str, Path, pd.DataFrame]] = [
        ("gold.ta_model_registry", GOLD_TA_MODEL_REGISTRY_PARQUET, registry_df),
        ("gold.ta_model_scorecard", GOLD_TA_SCORECARD_PARQUET, pd.DataFrame(scorecard_rows)),
        ("gold.ta_cross_stock_rrg", GOLD_TA_CROSS_STOCK_RRG_PARQUET, pd.DataFrame(rrg_rows)),
        ("gold.ta_cross_stock_lead_lag", GOLD_TA_CROSS_STOCK_LEAD_LAG_PARQUET, pd.DataFrame(lead_lag_rows)),
        ("gold.ta_pair_spreads", GOLD_TA_PAIR_SPREADS_PARQUET, pd.DataFrame(pair_spread_rows)),
    ]

    for view_name, path, out_df in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        out_df.to_parquet(path, index=False, compression="zstd")
        print(f"  [PARQUET] Wrote {len(out_df):,} rows -> {path.name}")

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=False)
    try:
        dconn.execute("CREATE SCHEMA IF NOT EXISTS gold;")
        for view_name, path, _ in outputs:
            escaped = str(path.resolve()).replace("'", "''")
            dconn.execute(f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM read_parquet('{escaped}');")
        dconn.execute("CHECKPOINT;")
    finally:
        dconn.close()
    print("  [DUCKDB] Registered 5 Gold views: gold.ta_*")

    elapsed = round(time.perf_counter() - t0, 2)
    sc_df = outputs[1][2]
    survivors = int((sc_df["verdict_badge"] == "VERIFIED_SURVIVOR").sum()) if not sc_df.empty else 0
    return {
        "registry_models": len(registry_df),
        "scorecard_rows": len(sc_df),
        "verified_survivor_rows": survivors,
        "rrg_rows": len(rrg_rows),
        "lead_lag_rows": len(lead_lag_rows),
        "pair_spread_rows": len(pair_spread_rows),
        "elapsed_sec": elapsed,
    }



FORECAST_TIMEFRAMES: tuple[str, ...] = ("1D", "1W")
FORECAST_HORIZONS: tuple[int, ...] = (3, 5, 10, 20)


def run_time_series_forecast_pipeline(
    timeframes: tuple[str, ...] = FORECAST_TIMEFRAMES,
    horizons: tuple[int, ...] = FORECAST_HORIZONS,
) -> dict[str, Any]:
    """Compute Walk-Forward forecasts for all 27 banks and register Gold views."""
    t0 = time.perf_counter()
    print("=" * 80)
    print("  [STAGE 3 / CLI-11 / forecast] WALK-FORWARD TIME-SERIES FORECASTING ENGINE")
    print("=" * 80)

    bars_pq = str((GOLD_FACTS_DIR / "gold_fact_market_bars.parquet").resolve()).replace("'", "''")
    macro_pq = str(GOLD_FACT_MACRO_PARQUET.resolve()).replace("'", "''")

    mem_con = duckdb.connect(":memory:")
    try:
        df_bars = mem_con.execute(
            f"""
            SELECT symbol, timeframe, bar_time, open, high, low, close, volume
            FROM read_parquet('{bars_pq}')
            WHERE timeframe IN ('1D', '1W') AND COALESCE(is_anomaly, 0) = 0
            ORDER BY timeframe, symbol, bar_time
            """
        ).df()
        df_macro = mem_con.execute(
            f"""
            SELECT date, interbank_on, vn10y AS vn10y_yield, yield_slope_10_2
            FROM read_parquet('{macro_pq}')
            WHERE COALESCE(vn02y_locf_lag_days, 0) = 0
            ORDER BY date
            """
        ).df()
    finally:
        mem_con.close()

    df_bars["bar_time"] = pd.to_datetime(df_bars["bar_time"])
    evaluated_at = datetime.now(timezone.utc).isoformat()
    metric_rows: list[dict[str, Any]] = []
    path_rows: list[dict[str, Any]] = []

    for tf in timeframes:
        tf_df = df_bars[df_bars["timeframe"] == tf]
        if tf_df.empty:
            continue
        tf_t0 = time.perf_counter()
        n_syms = 0
        for sym, grp in tf_df.groupby("symbol", sort=True):
            cleaned = grp.sort_values("bar_time").drop_duplicates(subset=["bar_time"]).reset_index(drop=True)
            if len(cleaned) < 85:
                continue
            n_syms += 1
            for h in horizons:
                res = run_walk_forward_forecast(
                    df=cleaned,
                    symbol=str(sym),
                    timeframe=tf,
                    horizon=int(h),
                    macro_df=df_macro,
                )
                for m in res.metrics_by_model.values():
                    row = asdict(m)
                    row["evaluated_at"] = evaluated_at
                    metric_rows.append(row)
                for pt in res.fan_chart_points:
                    path_rows.append(asdict(pt))

        print(f"  [TF={tf}] Forecasted {n_syms} banks x {len(horizons)} horizons in {time.perf_counter() - tf_t0:.2f}s")

    metrics_df = pd.DataFrame(metric_rows)
    paths_df = pd.DataFrame(path_rows)

    outputs: list[tuple[str, Path, pd.DataFrame]] = [
        ("gold.ta_forecast_metrics", GOLD_TA_FORECAST_METRICS_PARQUET, metrics_df),
        ("gold.ta_forecast_paths", GOLD_TA_FORECAST_PATHS_PARQUET, paths_df),
    ]
    for _, out_path, out_df in outputs:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_df.to_parquet(out_path, index=False, compression="zstd")
        print(f"  [PARQUET] Wrote {len(out_df):,} rows -> {out_path.name}")

    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=False)
    try:
        dconn.execute("CREATE SCHEMA IF NOT EXISTS gold;")
        for view_name, out_path, _ in outputs:
            escaped = str(out_path.resolve()).replace("'", "''")
            dconn.execute(f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM read_parquet('{escaped}');")
        dconn.execute("CHECKPOINT;")
    finally:
        dconn.close()
    print("  [DUCKDB] Registered 2 Gold views: gold.ta_forecast_metrics, gold.ta_forecast_paths")

    beats_cnt = int(metrics_df["beats_random_walk"].sum()) if not metrics_df.empty else 0
    return {
        "metric_rows": len(metrics_df),
        "path_rows": len(paths_df),
        "beats_random_walk_rows": beats_cnt,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }



def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="CLI 11: Quant TA Verification & Walk-Forward Forecasting")
    parser.add_argument(
        "--task",
        choices=["ta-verify", "forecast", "all"],
        default="all",
        help="Quant task to execute: ta-verify, forecast, or all.",
    )
    parser.add_argument("--timeframes", default=",".join(VALID_TIMEFRAMES))
    parser.add_argument("--horizons", default="3,5,10,20")
    parser.add_argument("--boot", type=int, default=200)
    args = parser.parse_args()

    tfs = tuple(x.strip() for x in args.timeframes.split(",") if x.strip())
    hzs = tuple(int(x.strip()) for x in args.horizons.split(",") if x.strip())

    if args.task in ("ta-verify", "all"):
        ta_tfs = tuple(tf for tf in tfs if tf in VALID_TIMEFRAMES) or VALID_TIMEFRAMES
        summary = run_exhaustive_ta_verification(timeframes=ta_tfs, horizons=hzs, n_boot=args.boot)
        print("[CLI 11 TA-VERIFY COMPLETE]", json.dumps(summary))
    if args.task in ("forecast", "all"):
        fc_tfs = tuple(tf for tf in tfs if tf in FORECAST_TIMEFRAMES) or FORECAST_TIMEFRAMES
        summary = run_time_series_forecast_pipeline(timeframes=fc_tfs, horizons=hzs)
        print("[CLI 11 FORECAST COMPLETE]", json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
