"""CLI 10: Banking News NLP & Econometric Validation Models.

Combines:
- `--task event-study`: OLS Market Model Event Study validating CMIS early warnings.
- `--task ml-calibration`: Soft-Funnel TF-IDF + L2 Ridge ML news impact calibration.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACTS_DIR,
    GOLD_NEWS_ML_SCORES_PARQUET,
    GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET,
    MDM_TRADING_CALENDAR_PARQUET,
    NEWS_ML_SAMPLE_CSV,
    SILVER_NEWS_CURATED_DIR,
)
from src.layer3_gold_analytics.event_study_analyzer import LakehouseEventStudyEngine
from src.layer3_gold_analytics.news_ml_scorer import (
    MODEL_VERSION,
    export_calibration_sample,
    load_manual_calibration_labels,
    train_and_score_news_ml,
)


def run_stage3_event_study(
    cmis_threshold: float = -60.0,
    output_parquet_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute complete Econometric Event Study pipeline and persist results."""
    print("=" * 80)
    print("  [STAGE 3 / CLI-10 / event-study] ECONOMETRIC EVENT STUDY & CMIS VALIDATION")
    print("=" * 80)

    engine = LakehouseEventStudyEngine(duckdb_path=str(DUCKDB_LAKEHOUSE_PATH))
    print(f"  [1/4] Running OLS Market Model & Event Window [-2, +2] across all banks...")
    results, test_result = engine.run_full_lakehouse_event_study(cmis_threshold=cmis_threshold)
    print(f"  [2/4] Successfully analyzed {len(results):,} news events with full estimation window.")

    # Convert results to DataFrame
    rows = []
    for r in results:
        rows.append(
            {
                "symbol": r.symbol,
                "article_id": r.article_id,
                "published_time": r.published_time,
                "trading_date_t0": r.trading_date_t0,
                "cmis_score": r.cmis_score,
                "sentiment_score": r.sentiment_score,
                "topic_code": r.topic_code,
                "source_domain": r.source_domain,
                "alpha": r.model_params.alpha,
                "beta": r.model_params.beta,
                "r_squared": r.model_params.r_squared,
                "sigma_epsilon": r.model_params.sigma_epsilon,
                "ar_minus2": r.ar_series.get(-2, 0.0),
                "ar_minus1": r.ar_series.get(-1, 0.0),
                "ar_0": r.ar_series.get(0, 0.0),
                "ar_plus1": r.ar_series.get(1, 0.0),
                "ar_plus2": r.ar_series.get(2, 0.0),
                "car_minus2_plus2": r.car_minus2_plus2,
                "car_minus1_plus1": r.car_minus1_plus1,
                "car_0_plus2": r.car_0_plus2,
                "car_variance": r.car_variance,
                "t_stat": r.t_stat,
                "is_severe_negative": bool(r.cmis_score <= cmis_threshold),
            }
        )

    df = pd.DataFrame(rows)
    target_parquet = output_parquet_path or (GOLD_FACTS_DIR / "gold_news_event_study_results.parquet")
    target_parquet.parent.mkdir(parents=True, exist_ok=True)

    # Materialize Parquet with ZSTD compression
    print(f"  [3/4] Materializing Parquet (ZSTD): {target_parquet.name} ({len(df):,} rows)...")
    df.to_parquet(target_parquet, index=False, compression="zstd")

    # Register view in DuckDB
    escaped_path = str(target_parquet).replace("\\", "/")
    dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=False)
    try:
        dconn.execute(
            f"CREATE OR REPLACE VIEW gold.news_event_study_results AS SELECT * FROM read_parquet('{escaped_path}');"
        )
        dconn.execute("CHECKPOINT;")
    finally:
        dconn.close()

    print(f"  [4/4] Registered View: gold.news_event_study_results")

    # Print Econometric Summary Report
    print("-" * 80)
    print("  ECONOMETRIC HYPOTHESIS TEST REPORT: EARLY WARNING ABILITY OF CMIS")
    print("-" * 80)
    print(f"  * Severe Negative Threshold (CMIS) : <= {test_result.cmis_threshold:.1f}")
    print(f"  * Sample Size of Severe Events (N) : {test_result.sample_size:,}")
    print(f"  * Mean CAR[0, +2] (Event Window)   : {test_result.mean_car_0_plus2 * 100:.3f}%")
    print(f"  * Mean CAR[-1, +1]                 : {test_result.mean_car_minus1_plus1 * 100:.3f}%")
    print(f"  * Mean CAR[-2, +2]                 : {test_result.mean_car_minus2_plus2 * 100:.3f}%")
    print(f"  * Cross-Sectional Std (CAR[0, +2]) : {test_result.std_car_0_plus2 * 100:.3f}%")
    print(f"  * Standard Error (SE)              : {test_result.se_car_0_plus2 * 100:.3f}%")
    print(f"  * Cross-Sectional t-Statistic      : {test_result.t_statistic:.4f}")
    print(f"  * p-value (One-tailed Student-t)   : {test_result.p_value:.6f}")
    print(f"  * Confidence Level Required        : {test_result.confidence_level * 100:.1f}%")
    print(f"  * Statistically Significant?       : {'YES' if test_result.is_statistically_significant else 'NO'}")
    print(f"  * H0 (No Abnormal Drop) Rejected?  : {'YES (EARLY WARNING CONFIRMED)' if test_result.h0_rejected else 'NO'}")
    print(f"  * Formal Conclusion                : {test_result.conclusion}")
    print("=" * 80)

    return {
        "total_events_analyzed": len(results),
        "severe_negative_events": test_result.sample_size,
        "mean_car_0_plus2_pct": round(test_result.mean_car_0_plus2 * 100, 3),
        "t_statistic": test_result.t_statistic,
        "p_value": test_result.p_value,
        "h0_rejected": test_result.h0_rejected,
        "parquet_path": str(target_parquet),
    }



class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _get_peak_rss_mb() -> float:
    counters = _PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    handle = kernel32.GetCurrentProcess()
    if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        return round(counters.PeakWorkingSetSize / (1024 * 1024), 2)
    return 0.0


def run_news_ml_pipeline(eval_only: bool = False) -> dict[str, Any]:
    """Execute 3-stage Soft-Funnel ML news calibration pipeline."""
    t0 = time.perf_counter()
    print("=" * 80)
    print("  [STAGE 3 / CLI-10 / ml-calibration] ML NEWS CLASSIFICATION & IMPACT CALIBRATION")
    print("=" * 80)

    silver_pq = str((SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet").resolve()).replace("'", "''")
    fact_pq = str((GOLD_FACTS_DIR / "gold_fact_news_signals.parquet").resolve()).replace("'", "''")
    event_pq = str((GOLD_FACTS_DIR / "gold_news_event_study_results.parquet").resolve()).replace("'", "''")
    cal_pq = str(MDM_TRADING_CALENDAR_PARQUET.resolve()).replace("'", "''")

    mem_con = duckdb.connect(":memory:")
    try:
        # Never load full `content` column into RAM (memory safety constraint)
        df_silver = mem_con.execute(
            f"""
            SELECT article_id, title, summary, published_at, simhash_64,
                   source_domain, banking_topic_code, is_quant_relevant,
                   salience_score, primary_ticker
            FROM read_parquet('{silver_pq}')
            """
        ).df()
        df_fact = mem_con.execute(
            f"SELECT article_id, symbol FROM read_parquet('{fact_pq}')"
        ).df()
        df_events = mem_con.execute(
            f"""
            SELECT article_id, symbol, car_0_plus2
            FROM read_parquet('{event_pq}')
            WHERE car_0_plus2 IS NOT NULL
            """
        ).df()
        cal_df = mem_con.execute(
            f"""
            SELECT DISTINCT CAST(date_id AS DATE) AS d
            FROM read_parquet('{cal_pq}')
            WHERE COALESCE(is_trading_day, TRUE) = TRUE
            ORDER BY d
            """
        ).df()
    finally:
        mem_con.close()

    trading_dates = [pd.Timestamp(d).date() for d in cal_df["d"].dropna()]

    manual_labels_df = load_manual_calibration_labels(NEWS_ML_SAMPLE_CSV)
    if not eval_only and manual_labels_df.empty:
        export_calibration_sample(df_silver, trading_dates, NEWS_ML_SAMPLE_CSV)
        print(f"[*] Exported 1,200-article calibration sample -> {NEWS_ML_SAMPLE_CSV}")
    elif not manual_labels_df.empty:
        print(f"[*] Loaded {len(manual_labels_df):,} manual labels from {NEWS_ML_SAMPLE_CSV}")

    scored_df, metrics = train_and_score_news_ml(
        df_silver=df_silver,
        df_events=df_events,
        df_fact=df_fact,
        trading_dates=trading_dates,
        min_df=3,
        manual_labels_df=manual_labels_df,
    )

    if not eval_only:
        GOLD_NEWS_ML_SCORES_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        scored_df.to_parquet(GOLD_NEWS_ML_SCORES_PARQUET, index=False, compression="zstd")
        print(f"[*] Wrote {len(scored_df):,} rows -> {GOLD_NEWS_ML_SCORES_PARQUET}")

        topic_df = pd.DataFrame(metrics["funnel2_topic_breakdown"])
        topic_df["model_version"] = MODEL_VERSION
        topic_df["funnel1_label_source"] = metrics["funnel1_label_source"]
        topic_df["funnel1_test_macro_f1"] = metrics["funnel1_test_macro_f1"]
        topic_df["funnel1_test_mcc"] = metrics["funnel1_test_mcc"]
        topic_df["n_articles_total"] = metrics["n_articles_total"]
        topic_df["n_fact_scored"] = metrics["n_fact_scored"]
        topic_df.to_parquet(GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET, index=False, compression="zstd")
        print(f"[*] Wrote {len(topic_df)} topic summary rows -> {GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET}")

        pq_escaped = str(GOLD_NEWS_ML_SCORES_PARQUET.resolve()).replace("'", "''")
        topic_pq_escaped = str(GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET.resolve()).replace("'", "''")
        db_con = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
        try:
            db_con.execute("CREATE SCHEMA IF NOT EXISTS gold")
            db_con.execute(
                f"CREATE OR REPLACE VIEW gold.news_ml_scores AS SELECT * FROM read_parquet('{pq_escaped}')"
            )
            db_con.execute(
                f"CREATE OR REPLACE VIEW gold.news_ml_topic_summary AS SELECT * FROM read_parquet('{topic_pq_escaped}')"
            )
            print("[*] Registered DuckDB views: gold.news_ml_scores, gold.news_ml_topic_summary")
        finally:
            db_con.close()

    metrics["elapsed_sec"] = round(time.perf_counter() - t0, 2)
    metrics["peak_rss_mb"] = _get_peak_rss_mb()
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    return metrics



def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="CLI 10: News Event Study & ML Calibration Pipeline")
    parser.add_argument(
        "--task",
        choices=["event-study", "ml-calibration", "all"],
        default="all",
        help="Analytics task to execute: event-study, ml-calibration, or all.",
    )
    parser.add_argument("--cmis-threshold", type=float, default=-60.0)
    parser.add_argument("--eval-only", action="store_true", help="Run ML calibration without writing outputs.")
    args = parser.parse_args()

    if args.task in ("event-study", "all"):
        run_stage3_event_study(cmis_threshold=args.cmis_threshold)
    if args.task in ("ml-calibration", "all"):
        run_news_ml_pipeline(eval_only=args.eval_only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
