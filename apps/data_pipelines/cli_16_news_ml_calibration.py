"""CLI 16: ML News Classification & Market-Calibrated Impact Pipeline (SPEC_21).

@spec: dac-ta-ky-thuat/SPEC_21_ML_NEWS_CLASSIFICATION_AND_IMPACT_CALIBRATION.md

Reads Parquets in-memory via DuckDB (:memory:), exports the 1,200-article chronological
calibration sample, trains Funnel 1 (Article-Grain TF-IDF + LogisticRegression) and
Funnel 2 (Event-Grain L2 Ridge on Train-Winsorized CAR), writes `gold_news_ml_scores.parquet`
(ZSTD), and registers `gold.news_ml_scores` in `banking_lakehouse.duckdb`.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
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
    GOLD_FACTS_DIR,
    GOLD_NEWS_ML_SCORES_PARQUET,
    GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET,
    MDM_TRADING_CALENDAR_PARQUET,
    NEWS_ML_SAMPLE_CSV,
    SILVER_NEWS_CURATED_DIR,
)
from src.layer3_gold_analytics.news_ml_scorer import (
    MODEL_VERSION,
    export_calibration_sample,
    load_manual_calibration_labels,
    train_and_score_news_ml,
)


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
    """Execute SPEC_21 3-stage Soft-Funnel ML pipeline."""
    t0 = time.perf_counter()
    print("=" * 80)
    print("  [STAGE 3 / CLI-16] ML NEWS CLASSIFICATION & IMPACT CALIBRATION (SPEC_21)")
    print("=" * 80)

    silver_pq = str((SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet").resolve()).replace("'", "''")
    fact_pq = str((GOLD_FACTS_DIR / "gold_fact_news_signals.parquet").resolve()).replace("'", "''")
    event_pq = str((GOLD_FACTS_DIR / "gold_news_event_study_results.parquet").resolve()).replace("'", "''")
    cal_pq = str(MDM_TRADING_CALENDAR_PARQUET.resolve()).replace("'", "''")

    mem_con = duckdb.connect(":memory:")
    try:
        # Never load full `content` column into RAM (SPEC_21 Hardware Constraint)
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


def main() -> None:
    parser = argparse.ArgumentParser(description="SPEC_21 ML News Calibration CLI")
    parser.add_argument("--eval-only", action="store_true", help="Run evaluation without writing outputs")
    args = parser.parse_args()
    run_news_ml_pipeline(eval_only=args.eval_only)


if __name__ == "__main__":
    main()
