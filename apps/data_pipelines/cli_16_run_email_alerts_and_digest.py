"""CLI 16: Reverse-ETL Email Digest & Intraday Event Alerting Runner (SPEC_31).

Executes scheduled morning/weekly cross-pillar digests, intraday volatility/news watching,
or outbox retry draining using DuckDB (:ro) + dedicated alerts.sqlite (WAL).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import ALERTS_SQLITE_PATH, DUCKDB_LAKEHOUSE_PATH
from src.foundation.storage_io import write_json_atomic
from src.serving.alerts.digest_builder import TZ_ICT
from src.serving.alerts.dispatcher import (
    drain_outbox,
    run_intraday_watcher,
    run_scheduled_digest,
)
from src.serving.alerts.providers import MockEmailProvider, build_email_provider
from src.serving.alerts.store import AlertsStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [CLI16] %(message)s",
)
logger = logging.getLogger("cli_16_alerts")


def _parse_as_of_ict(as_of_date: Optional[str]) -> datetime:
    if not as_of_date:
        return datetime.now(TZ_ICT)
    clean = as_of_date.strip()
    if len(clean) == 10:
        return datetime.strptime(clean, "%Y-%m-%d").replace(hour=7, minute=30, tzinfo=TZ_ICT)
    dt = datetime.fromisoformat(clean)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ_ICT)
    return dt.astimezone(TZ_ICT)


def run_cli(
    *,
    mode: str,
    dry_run: bool = False,
    alerts_db: Optional[Path] = None,
    duckdb_path: Optional[Path] = None,
    as_of_date: Optional[str] = None,
    summary_json: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute one Reverse-ETL alerting mode and optionally write an atomic JSON summary."""
    store = AlertsStore(alerts_db or ALERTS_SQLITE_PATH)
    store.init_db()
    provider = MockEmailProvider() if dry_run else build_email_provider()
    now_ict = _parse_as_of_ict(as_of_date)
    db_path = duckdb_path or DUCKDB_LAKEHOUSE_PATH

    if mode in ("morning-digest", "weekly-digest"):
        result = run_scheduled_digest(
            store=store,
            provider=provider,
            mode=mode,
            duckdb_path=db_path,
            now_ict=now_ict,
        )
    elif mode == "intraday-watch":
        result = run_intraday_watcher(
            store=store,
            provider=provider,
            duckdb_path=db_path,
            now_ict=now_ict,
        )
    elif mode == "drain-outbox":
        t0 = time.monotonic()
        ref_utc = now_ict.astimezone(timezone.utc)
        run_id = store.start_dispatch_run("drain_outbox", now_utc=ref_utc)
        try:
            drain_res = drain_outbox(store, provider, now_utc=(ref_utc if as_of_date else None))
            duration = round(time.monotonic() - t0, 4)
            status = "PARTIAL_ERROR" if drain_res["failed_count"] > 0 else "OK"
            store.finish_dispatch_run(
                run_id,
                status=status,
                duration_seconds=duration,
                sent_count=drain_res["sent_count"],
                failed_count=drain_res["failed_count"],
                now_utc=ref_utc,
            )
            result = {
                "run_id": run_id,
                "job_type": "drain_outbox",
                "status": status,
                "duration_seconds": duration,
                "sent_count": drain_res["sent_count"],
                "failed_count": drain_res["failed_count"],
            }
        except Exception as exc:
            duration = round(time.monotonic() - t0, 4)
            from src.serving.alerts.tokens import sanitize_error_for_log

            store.finish_dispatch_run(
                run_id,
                status="FAILED",
                duration_seconds=duration,
                error_summary=sanitize_error_for_log(exc),
                now_utc=ref_utc,
            )
            raise
    else:
        raise ValueError(f"Unsupported mode: {mode}")

    summary = {
        "mode": mode,
        "dry_run": bool(dry_run),
        "as_of_ict": now_ict.isoformat(),
        **result,
    }
    if summary_json is not None:
        write_json_atomic(summary_json, summary)
    return summary


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="DA2 Reverse-ETL Email Digest & Intraday Alerting Runner")
    parser.add_argument(
        "--mode",
        required=True,
        choices=["morning-digest", "weekly-digest", "intraday-watch", "drain-outbox"],
    )
    parser.add_argument("--dry-run", action="store_true", help="Force MockEmailProvider (zero external emails)")
    parser.add_argument("--alerts-db", type=Path, default=None, help="Override path to alerts.sqlite")
    parser.add_argument("--duckdb-path", type=Path, default=None, help="Override path to banking_lakehouse.duckdb")
    parser.add_argument("--as-of-date", type=str, default=None, help="Optional YYYY-MM-DD or ISO datetime in ICT")
    parser.add_argument("--summary-json", type=Path, default=None, help="Optional atomic JSON output path")
    args = parser.parse_args(argv)

    summary = run_cli(
        mode=args.mode,
        dry_run=args.dry_run,
        alerts_db=args.alerts_db,
        duckdb_path=args.duckdb_path,
        as_of_date=args.as_of_date,
        summary_json=args.summary_json,
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary.get("status") in ("OK", "SKIPPED_HOLIDAY") else 1


if __name__ == "__main__":
    raise SystemExit(main())
