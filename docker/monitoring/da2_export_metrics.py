#!/usr/bin/env python3
"""Export DA2 Lakehouse DataOps & API health metrics in Prometheus textfile format.

Zero third-party dependencies (Python stdlib only). Writes atomically so
`node_exporter --collector.textfile.directory` never observes a partial file.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SUMMARY_PATH = Path(os.getenv("DA2_SYNC_SUMMARY", "/opt/da2/logs/last_sync_summary.json"))
STATE_PATH = Path(os.getenv("DA2_SYNC_STATE", "/opt/da2/logs/last_sync_state.json"))
OUT_PATH = Path(os.getenv("DA2_METRICS_OUT", "/opt/da2/monitoring/textfile_collector/da2_lakehouse.prom"))
HEALTH_URL = os.getenv("DA2_HEALTH_URL", "http://127.0.0.1:8000/api/healthz")
GIT_ROOT = Path(os.getenv("DA2_GIT_ROOT", "/opt/da2/lake"))
DLQ_ROOT = Path(os.getenv("DA2_DLQ_ROOT", "/opt/da2/dlq_v2"))
ALERTS_DB_PATH = Path(os.getenv("DA2_ALERTS_DB", "/opt/da2/state/alerts.sqlite"))
CANONICAL_DLQ_PILLARS: tuple[str, ...] = (
    "financial_statements",
    "ir_filings",
    "macro_indicators",
    "market_bars",
    "news_articles",
)
CANONICAL_ALERT_FREQUENCIES: tuple[str, ...] = ("DAILY", "WEEKLY", "ALERTS_ONLY")
CANONICAL_OUTBOX_JOB_TYPES: tuple[str, ...] = ("confirm", "daily", "weekly", "intraday", "preview")
CANONICAL_RUN_JOB_TYPES: tuple[str, ...] = ("daily", "weekly", "intraday")


def _parse_iso_ts(val: str) -> float:
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def _escape_prom_label(value: str) -> str:
    """Escape Prometheus text exposition label value (backslash, double-quote, newline)."""
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "")


def _is_safe_health_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def build_metrics_text(
    summary_path: Path = SUMMARY_PATH,
    health_url: str = HEALTH_URL,
    state_path: Path | None = None,
    git_root: Path | None = None,
    dlq_root: Path | None = None,
    alerts_db_path: Path | None = None,
) -> str:
    lines: list[str] = []

    # 1. API healthz probe + latency
    api_up = 0
    latency_ms = 0.0
    t0 = time.monotonic()
    try:
        if not _is_safe_health_url(health_url):
            raise ValueError("Unsupported health URL scheme")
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

    # 2. Last sync summary & independent state file metrics
    effective_state_path = state_path if state_path is not None else STATE_PATH
    state_obj: dict[str, object] | None = None
    state_corrupt = False
    if effective_state_path.exists():
        try:
            loaded_st = json.loads(effective_state_path.read_text(encoding="utf-8"))
            if isinstance(loaded_st, dict):
                state_obj = loaded_st
            else:
                state_corrupt = True
        except Exception:
            state_corrupt = True

    if summary_path.exists():
        try:
            d = json.loads(summary_path.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                d = {}
        except Exception:
            d = {}
        status_ok = 1 if d.get("status") == "ok" else 0
        finished_ts = _parse_iso_ts(d.get("finished_at", ""))
        cb_tripped = int(d.get("contracts_cb_tripped", 0) or 0)
        if state_corrupt:
            status_ok = 0
        elif state_obj is not None:
            st_ts = _parse_iso_ts(state_obj.get("updated_at", ""))
            if st_ts >= finished_ts and state_obj.get("status") != "ok":
                status_ok = 0
                if state_obj.get("reason") == "contract_circuit_breaker_tripped":
                    cb_tripped = 1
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
                lines.append(f'da2_table_rows{{table="{_escape_prom_label(tbl)}"}} {int(cnt)}')

        lines.extend(
            [
                "# HELP da2_contract_circuit_breaker_tripped Whether any Data Contract Circuit Breaker tripped during last sync.",
                "# TYPE da2_contract_circuit_breaker_tripped gauge",
                f"da2_contract_circuit_breaker_tripped {cb_tripped}",
            ]
        )
    elif state_corrupt or state_obj is not None:
        status_ok = 0 if (state_corrupt or (state_obj is not None and state_obj.get("status") != "ok")) else 1
        cb_tripped = 1 if (state_obj is not None and state_obj.get("reason") == "contract_circuit_breaker_tripped") else 0
        lines.extend(
            [
                "# HELP da2_sync_status Last daily sync status (1=ok, 0=failed).",
                "# TYPE da2_sync_status gauge",
                f"da2_sync_status {status_ok}",
                "# HELP da2_contract_circuit_breaker_tripped Whether any Data Contract Circuit Breaker tripped during last sync.",
                "# TYPE da2_contract_circuit_breaker_tripped gauge",
                f"da2_contract_circuit_breaker_tripped {cb_tripped}",
            ]
        )

    # 3. Git-for-Data snapshot metrics (stdlib-only, emitted when repo exists)
    eff_git_root = git_root if git_root is not None else GIT_ROOT
    commits_dir = eff_git_root / "commits"
    if commits_dir.is_dir():
        commits_total = sum(1 for p in commits_dir.glob("*.json") if p.is_file())
        objects_dir = eff_git_root / "objects" / "sha256"
        objects_bytes = (
            sum(p.stat().st_size for p in objects_dir.rglob("*.parquet") if p.is_file())
            if objects_dir.is_dir()
            else 0
        )
        lines.extend(
            [
                "# HELP da2_gfd_commits_total Total immutable commits recorded in Git-for-Data store.",
                "# TYPE da2_gfd_commits_total gauge",
                f"da2_gfd_commits_total {commits_total}",
                "# HELP da2_gfd_objects_bytes Total physical bytes used by deduplicated Parquet blobs.",
                "# TYPE da2_gfd_objects_bytes gauge",
                f"da2_gfd_objects_bytes {objects_bytes}",
            ]
        )

    # 4. Data Contracts DLQ pending counts (stdlib JSON sidecar written by VersionedDLQStore)
    eff_dlq_root = dlq_root if dlq_root is not None else DLQ_ROOT
    snap_path = eff_dlq_root / "dlq_status_snapshot.json"
    if snap_path.is_file():
        parse_err = 0
        pillars: dict[str, object] = {}
        try:
            snap = json.loads(snap_path.read_text(encoding="utf-8"))
            if isinstance(snap, dict) and isinstance(snap.get("pillars"), dict):
                pillars = snap["pillars"]
            else:
                parse_err = 1
        except Exception:
            parse_err = 1
        lines.append("# HELP da2_dlq_snapshot_parse_error Whether dlq_status_snapshot.json failed to parse (1=error).")
        lines.append("# TYPE da2_dlq_snapshot_parse_error gauge")
        lines.append(f"da2_dlq_snapshot_parse_error {parse_err}")
        if not parse_err:
            all_pillars = sorted(set(CANONICAL_DLQ_PILLARS) | set(pillars.keys()))
            lines.append("# HELP da2_dlq_pending_rows Pending raw-payload records waiting for replay in DLQ v2.")
            lines.append("# TYPE da2_dlq_pending_rows gauge")
            for pil in all_pillars:
                info = pillars.get(pil)
                cnt = int(info.get("total_pending", 0) or 0) if isinstance(info, dict) else 0
                lines.append(f'da2_dlq_pending_rows{{pillar="{_escape_prom_label(pil)}"}} {cnt}')

    # 5. Reverse-ETL Email Digest & Intraday Alerting metrics (temp-copy read avoids root WAL -shm lockouts)
    eff_alerts_db = alerts_db_path if alerts_db_path is not None else ALERTS_DB_PATH
    if eff_alerts_db.is_file():
        sub_counts = {freq: 0 for freq in CANONICAL_ALERT_FREQUENCIES}
        dispatch_counts = {
            (jt, st): 0 for jt in CANONICAL_OUTBOX_JOB_TYPES for st in ("sent", "failed")
        }
        run_durations = {jt: 0.0 for jt in CANONICAL_RUN_JOB_TYPES}
        dlq_size = 0
        alerts_scrape_err = 0
        try:
            with tempfile.TemporaryDirectory(prefix="da2_alerts_ro_") as tmp_dir:
                tmp_db = Path(tmp_dir) / "alerts.sqlite"
                shutil.copy2(eff_alerts_db, tmp_db)
                wal_src = Path(f"{eff_alerts_db}-wal")
                if wal_src.is_file():
                    shutil.copy2(wal_src, Path(f"{tmp_db}-wal"))
                con = sqlite3.connect(str(tmp_db), timeout=5.0)
                try:
                    for freq, cnt in con.execute(
                        "SELECT frequency, COUNT(*) FROM subscriptions WHERE status = 'ACTIVE' GROUP BY frequency"
                    ).fetchall():
                        if str(freq) in sub_counts:
                            sub_counts[str(freq)] = int(cnt or 0)

                    # Monotonic counter counts terminal states only (SENT, DEAD_LETTER)
                    for jt, st, cnt in con.execute(
                        """
                        SELECT job_type,
                               CASE WHEN status = 'SENT' THEN 'sent' ELSE 'failed' END AS st_group,
                               COUNT(*)
                        FROM delivery_outbox
                        WHERE status IN ('SENT', 'DEAD_LETTER')
                        GROUP BY job_type, st_group
                        """
                    ).fetchall():
                        key = (str(jt), str(st))
                        if key in dispatch_counts:
                            dispatch_counts[key] = int(cnt or 0)

                    for jt in CANONICAL_RUN_JOB_TYPES:
                        row = con.execute(
                            """
                            SELECT duration_seconds
                            FROM dispatch_runs
                            WHERE job_type = ? AND finished_at IS NOT NULL
                            ORDER BY finished_at DESC
                            LIMIT 1
                            """,
                            (jt,),
                        ).fetchone()
                        if row is not None and row[0] is not None:
                            run_durations[jt] = round(float(row[0]), 4)

                    dlq_row = con.execute(
                        "SELECT COUNT(*) FROM delivery_outbox WHERE status = 'DEAD_LETTER'"
                    ).fetchone()
                    if dlq_row is not None:
                        dlq_size = int(dlq_row[0] or 0)
                finally:
                    con.close()
        except Exception:
            alerts_scrape_err = 1

        lines.append("# HELP da2_alerts_db_scrape_error Whether reading alerts.sqlite failed (1=error, 0=ok).")
        lines.append("# TYPE da2_alerts_db_scrape_error gauge")
        lines.append(f"da2_alerts_db_scrape_error {alerts_scrape_err}")

        if not alerts_scrape_err:
            lines.append("# HELP da2_digest_subscriptions_active Active verified email subscriptions grouped by frequency.")
            lines.append("# TYPE da2_digest_subscriptions_active gauge")
            for freq in CANONICAL_ALERT_FREQUENCIES:
                lines.append(f'da2_digest_subscriptions_active{{frequency="{freq}"}} {sub_counts[freq]}')

            lines.append("# HELP da2_email_dispatched_total Cumulative terminal emails in delivery_outbox by job_type and status.")
            lines.append("# TYPE da2_email_dispatched_total counter")
            for jt in CANONICAL_OUTBOX_JOB_TYPES:
                for st in ("sent", "failed"):
                    lines.append(
                        f'da2_email_dispatched_total{{job_type="{jt}",status="{st}"}} {dispatch_counts[(jt, st)]}'
                    )

            lines.append("# HELP da2_email_dispatch_duration_seconds Duration in seconds of most recent completed dispatch run.")
            lines.append("# TYPE da2_email_dispatch_duration_seconds gauge")
            for jt in CANONICAL_RUN_JOB_TYPES:
                lines.append(f'da2_email_dispatch_duration_seconds{{job_type="{jt}"}} {run_durations[jt]:.4f}')

            lines.append("# HELP da2_email_dlq_size Number of outbound emails currently in DEAD_LETTER status.")
            lines.append("# TYPE da2_email_dlq_size gauge")
            lines.append(f"da2_email_dlq_size {dlq_size}")

    return "\n".join(lines) + "\n"


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = build_metrics_text()
    fd, tmp_name = tempfile.mkstemp(prefix=".da2_lakehouse.", suffix=".prom.tmp", dir=str(OUT_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, OUT_PATH)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
