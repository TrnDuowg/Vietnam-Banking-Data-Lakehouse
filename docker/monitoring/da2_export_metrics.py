#!/usr/bin/env python3
"""Export DA2 Lakehouse DataOps & API health metrics in Prometheus textfile format.

Zero third-party dependencies (Python stdlib only). Writes atomically so
`node_exporter --collector.textfile.directory` never observes a partial file.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SUMMARY_PATH = Path(os.getenv("DA2_SYNC_SUMMARY", "/opt/da2/logs/last_sync_summary.json"))
OUT_PATH = Path(os.getenv("DA2_METRICS_OUT", "/opt/da2/monitoring/textfile_collector/da2_lakehouse.prom"))
HEALTH_URL = os.getenv("DA2_HEALTH_URL", "http://127.0.0.1:8000/api/healthz")


def _parse_iso_ts(val: str) -> float:
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def build_metrics_text(summary_path: Path = SUMMARY_PATH, health_url: str = HEALTH_URL) -> str:
    lines: list[str] = []

    # 1. API healthz probe + latency
    api_up = 0
    latency_ms = 0.0
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(health_url, timeout=5) as resp:
            if resp.status == 200:
                api_up = 1
        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
    except Exception:
        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)

    lines.extend(
        [
            "# HELP da2_api_up Whether da2-api /api/healthz returned HTTP 200 (1=UP, 0=DOWN).",
            "# TYPE da2_api_up gauge",
            f"da2_api_up {api_up}",
            "# HELP da2_api_healthz_latency_ms Response latency of /api/healthz in milliseconds.",
            "# TYPE da2_api_healthz_latency_ms gauge",
            f"da2_api_healthz_latency_ms {latency_ms}",
        ]
    )

    # 2. Last sync summary & Data Quality gate metrics
    if summary_path.exists():
        try:
            d = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception:
            d = {}
        status_ok = 1 if d.get("status") == "ok" else 0
        finished_ts = _parse_iso_ts(d.get("finished_at", ""))
        duration_sec = float(d.get("duration_sec", 0.0) or 0.0)
        total_new = int(d.get("total_new_rows", 0) or 0)
        news_quar = int((d.get("stage3_news") or {}).get("news_quarantined", 0) or 0)
        news_added = int((d.get("stage3_news") or {}).get("news_added", 0) or 0)
        bars_added = int((d.get("stage1_market") or {}).get("bars_added", 0) or 0)
        flow_added = int((d.get("stage2_flow") or {}).get("flow_added", 0) or 0)

        gate = d.get("integrity_gate") or {}
        gate_ok = 1 if gate.get("ok") else 0
        db_size = int(gate.get("db_size_bytes", 0) or 0)
        counts = gate.get("counts") or {}

        lines.extend(
            [
                "# HELP da2_sync_status Last daily sync status (1=ok, 0=failed).",
                "# TYPE da2_sync_status gauge",
                f"da2_sync_status {status_ok}",
                "# HELP da2_sync_last_finished_timestamp_seconds Unix epoch of last sync completion.",
                "# TYPE da2_sync_last_finished_timestamp_seconds gauge",
                f"da2_sync_last_finished_timestamp_seconds {finished_ts:.0f}",
                "# HELP da2_sync_duration_seconds Duration of last daily sync in seconds.",
                "# TYPE da2_sync_duration_seconds gauge",
                f"da2_sync_duration_seconds {duration_sec:.2f}",
                "# HELP da2_sync_total_new_rows Total net new rows added during last sync.",
                "# TYPE da2_sync_total_new_rows gauge",
                f"da2_sync_total_new_rows {total_new}",
                "# HELP da2_sync_bars_added Market bars added during last sync.",
                "# TYPE da2_sync_bars_added gauge",
                f"da2_sync_bars_added {bars_added}",
                "# HELP da2_sync_flow_added Investor flow rows added during last sync.",
                "# TYPE da2_sync_flow_added gauge",
                f"da2_sync_flow_added {flow_added}",
                "# HELP da2_sync_news_added News rows added during last sync.",
                "# TYPE da2_sync_news_added gauge",
                f"da2_sync_news_added {news_added}",
                "# HELP da2_sync_news_quarantined Noise articles quarantined during last sync.",
                "# TYPE da2_sync_news_quarantined gauge",
                f"da2_sync_news_quarantined {news_quar}",
                "# HELP da2_dq_gate_ok Pre-Gold integrity gate status (1=PASS, 0=FAIL).",
                "# TYPE da2_dq_gate_ok gauge",
                f"da2_dq_gate_ok {gate_ok}",
                "# HELP da2_duckdb_size_bytes Active DuckDB file size in bytes.",
                "# TYPE da2_duckdb_size_bytes gauge",
                f"da2_duckdb_size_bytes {db_size}",
            ]
        )

        if counts:
            lines.append("# HELP da2_table_rows Row count of materialized Gold/MDM serving tables.")
            lines.append("# TYPE da2_table_rows gauge")
            for tbl, cnt in sorted(counts.items()):
                lines.append(f'da2_table_rows{{table="{tbl}"}} {int(cnt)}')

    return "\n".join(lines) + "\n"


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = build_metrics_text()
    tmp = OUT_PATH.with_suffix(".prom.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(OUT_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
