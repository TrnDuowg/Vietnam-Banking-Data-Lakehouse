"""
src/layer2_silver_curation/data_profiler.py
===========================================
Automated Data Profiler, Drift Detector & PII Redaction Engine.
Provides:
1. Column-level statistical profiling (Distribution, Null Rates, Bounds).
2. Data Drift Detection (Z-score distribution shift vs baseline).
3. PII Scrubbing Gate for Vietnamese financial text (CCCD, CMND, Phone, Email).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import duckdb
import numpy as np

# Vietnamese PII Regex Patterns
_CCCD_RE = re.compile(r"\b(?:\d{12}|\d{9})\b")
_PHONE_RE = re.compile(r"\b(?:\+84|0)(?:3[2-9]|5[2689]|7[06-9]|8[1-9]|9[0-9])\d{7}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")


def scrub_pii(text: str) -> Tuple[str, List[str]]:
    """Detect and mask Vietnamese PII entities (CCCD, CMND, Phone, Email)."""
    if not text:
        return text, []

    redacted_items = []

    def replace_cccd(m):
        val = m.group(0)
        redacted_items.append(f"CCCD/CMND:{val[:3]}***")
        return "[REDACTED_ID]"

    def replace_phone(m):
        val = m.group(0)
        redacted_items.append(f"PHONE:{val[:3]}***")
        return "[REDACTED_PHONE]"

    def replace_email(m):
        val = m.group(0)
        redacted_items.append(f"EMAIL:{val[:3]}***")
        return "[REDACTED_EMAIL]"

    scrubbed = _PHONE_RE.sub(replace_phone, text)
    scrubbed = _EMAIL_RE.sub(replace_email, scrubbed)
    scrubbed = _CCCD_RE.sub(replace_cccd, scrubbed)

    return scrubbed, redacted_items


def profile_dataset(parquet_path: Path) -> Dict[str, Any]:
    """Compute statistical distribution profile of a Parquet dataset."""
    if not parquet_path.exists():
        raise FileNotFoundError(f"Parquet file {parquet_path} does not exist.")

    con = duckdb.connect()
    try:
        row_count = con.execute(f"SELECT COUNT(*) FROM read_parquet('{parquet_path.as_posix()}')").fetchone()[0]
        col_info = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{parquet_path.as_posix()}')").fetchall()

        columns_profile: Dict[str, Any] = {}
        for c in col_info:
            col_name = c[0]
            col_type = c[1].upper()

            # Null count & rate
            null_count = con.execute(f"""
                SELECT COUNT(*) FROM read_parquet('{parquet_path.as_posix()}') 
                WHERE "{col_name}" IS NULL
            """).fetchone()[0]
            null_rate = null_count / row_count if row_count > 0 else 0.0

            prof: Dict[str, Any] = {
                "data_type": col_type,
                "null_count": null_count,
                "null_rate": round(null_rate, 4),
            }

            # Numerical distribution
            if any(num_t in col_type for num_t in ("DOUBLE", "FLOAT", "BIGINT", "INTEGER", "DECIMAL")):
                stats = con.execute(f"""
                    SELECT 
                        MIN("{col_name}"),
                        MAX("{col_name}"),
                        AVG("{col_name}"),
                        STDDEV("{col_name}"),
                        APPROX_QUANTILE("{col_name}", 0.5)
                    FROM read_parquet('{parquet_path.as_posix()}')
                    WHERE "{col_name}" IS NOT NULL;
                """).fetchone()

                if stats and stats[0] is not None:
                    prof.update({
                        "min": float(stats[0]),
                        "max": float(stats[1]),
                        "mean": float(stats[2]) if stats[2] is not None else None,
                        "stddev": float(stats[3]) if stats[3] is not None else 0.0,
                        "median": float(stats[4]) if stats[4] is not None else None,
                    })

            columns_profile[col_name] = prof

        return {
            "dataset_path": str(parquet_path),
            "row_count": row_count,
            "column_count": len(col_info),
            "columns": columns_profile,
        }
    finally:
        con.close()


def detect_data_drift(
    current_profile: Dict[str, Any],
    baseline_profile: Dict[str, Any],
    z_threshold: float = 3.0,
    null_rate_tolerance: float = 0.05,
) -> List[Dict[str, Any]]:
    """Compare two dataset profiles and flag statistically significant drift."""
    drift_alerts: List[Dict[str, Any]] = []

    curr_cols = current_profile.get("columns", {})
    base_cols = baseline_profile.get("columns", {})

    for col_name, curr_stat in curr_cols.items():
        base_stat = base_cols.get(col_name)
        if not base_stat:
            continue

        # 1. Null Rate Drift
        curr_null = curr_stat.get("null_rate", 0.0)
        base_null = base_stat.get("null_rate", 0.0)
        if abs(curr_null - base_null) > null_rate_tolerance:
            drift_alerts.append({
                "column_name": col_name,
                "alert_type": "NULL_RATE_DRIFT",
                "severity": "HIGH",
                "current_value": curr_null,
                "baseline_value": base_null,
                "message": f"Null rate drifted by {abs(curr_null - base_null):.2%} (threshold: {null_rate_tolerance:.2%})",
            })

        # 2. Mean Shift Drift (Z-Score)
        if "mean" in curr_stat and "mean" in base_stat and curr_stat["mean"] is not None and base_stat["mean"] is not None:
            curr_mean = curr_stat["mean"]
            base_mean = base_stat["mean"]
            base_std = base_stat.get("stddev", 0.0)

            if base_std and base_std > 0:
                z_score = abs(curr_mean - base_mean) / base_std
                if z_score > z_threshold:
                    drift_alerts.append({
                        "column_name": col_name,
                        "alert_type": "DISTRIBUTION_MEAN_DRIFT",
                        "severity": "CRITICAL" if z_score > 5.0 else "WARNING",
                        "z_score": round(z_score, 2),
                        "current_mean": curr_mean,
                        "baseline_mean": base_mean,
                        "message": f"Distribution mean shifted by {z_score:.2f} standard deviations.",
                    })

    return drift_alerts
