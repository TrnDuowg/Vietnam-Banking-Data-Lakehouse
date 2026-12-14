"""
apps/data_pipelines/cli_13_event_study_cmis.py
================================================
CLI 13: Econometric Event Study Engine for News CMIS Validation.

Runs OLS Market Model event study across 27 Vietnamese banks:
- Timeline: Estimation window [-120, -21], Event window [-2, +2], Buffer [-20, -3].
- Benchmarks: Equal-Weighted Vietnamese Commercial Banking Sector Index.
- Validates Early Warning Hypothesis on severe negative news (CMIS <= -60.0).
- Materializes gold_news_event_study_results.parquet and registers `gold.news_event_study_results`.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Optional

import duckdb
import pandas as pd

# Add repo root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from config.paths import DUCKDB_LAKEHOUSE_PATH, GOLD_FACTS_DIR
from src.layer3_gold_analytics.event_study_analyzer import (
    LakehouseEventStudyEngine,
    EarlyWarningHypothesisTestResult,
)


def run_stage3_event_study(
    cmis_threshold: float = -60.0,
    output_parquet_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute complete Econometric Event Study pipeline and persist results."""
    print("=" * 80)
    print("  [STAGE 3 / CLI-13] ECONOMETRIC EVENT STUDY & CMIS VALIDATION")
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


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    summary = run_stage3_event_study()
    print("[CLI 13 COMPLETE] Summary:", summary)
