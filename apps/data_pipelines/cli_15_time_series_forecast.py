"""CLI 15: Walk-Forward Time-Series Forecasting & Adaptive Volatility Pipeline (SPEC_20).

Reads real OHLCV bars from `gold_fact_market_bars.parquet` (1D & 1W) and Point-in-Time
macro series from `gold_fact_macro_daily.parquet`, applies `normalize_ohlcv_unit_scale`,
runs zero-leakage Expanding-Origin Walk-Forward forecasting across 5 models (`RW_BASELINE`,
`ARIMA_TS`, `RIDGE_MACRO`, `LGBM_QUANTILE`, `ENSEMBLE_QUANTILE`) with Log-HAR-RV volatility
and Adaptive Conformal Inference (ACI), materializes 2 Gold ZSTD Parquet tables, and
registers `gold.ta_forecast_metrics` and `gold.ta_forecast_paths` DuckDB views.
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
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACT_MACRO_PARQUET,
    GOLD_FACTS_DIR,
    GOLD_TA_FORECAST_METRICS_PARQUET,
    GOLD_TA_FORECAST_PATHS_PARQUET,
)
from src.layer3_gold_analytics.ta_verification.forecasting import run_walk_forward_forecast

FORECAST_TIMEFRAMES: tuple[str, ...] = ("1D", "1W")
FORECAST_HORIZONS: tuple[int, ...] = (3, 5, 10, 20)


def run_time_series_forecast_pipeline(
    timeframes: tuple[str, ...] = FORECAST_TIMEFRAMES,
    horizons: tuple[int, ...] = FORECAST_HORIZONS,
) -> dict[str, Any]:
    """Compute Walk-Forward forecasts for all 27 banks and register Gold views."""
    t0 = time.perf_counter()
    print("=" * 80)
    print("  [STAGE 3 / CLI-15] WALK-FORWARD TIME-SERIES FORECASTING ENGINE (SPEC_20)")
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Walk-Forward Time-Series Forecast Pipeline (CLI-15)")
    parser.add_argument("--timeframes", default=",".join(FORECAST_TIMEFRAMES))
    parser.add_argument("--horizons", default="3,5,10,20")
    args = parser.parse_args()

    tfs = tuple(x.strip() for x in args.timeframes.split(",") if x.strip())
    hzs = tuple(int(x.strip()) for x in args.horizons.split(",") if x.strip())
    summary = run_time_series_forecast_pipeline(timeframes=tfs, horizons=hzs)
    print("[CLI 15 COMPLETE]", json.dumps(summary))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
