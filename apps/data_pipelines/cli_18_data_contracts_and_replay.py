"""CLI 18 (`da2-replay`): Data Contracts linter, validator, DLQ inspector, and replay runner."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import DATA_CONTRACTS_DIR, DUCKDB_LAKEHOUSE_PATH, SILVER_DLQ_DIR
from src.foundation.git_for_data.branch_manager import GitForDataRepo
from src.layer2_silver_curation.contracts.batch_guard import resolve_dlq_root
from src.layer2_silver_curation.contracts.contract_evaluator import (
    evaluate_dataframe_against_contract,
)
from src.layer2_silver_curation.contracts.contract_schema import (
    load_all_contracts,
    load_contract,
)
from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore
from src.layer2_silver_curation.contracts.replay_engine import DEFAULT_TARGET_PATHS, ReplayEngine


def _send_telegram_alert(text: str) -> bool:
    cfg_path = Path(os.getenv("TG_ENV", "/opt/da2/telegram.env"))
    if not cfg_path.is_file():
        return False
    creds: dict[str, str] = {}
    for line in cfg_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            creds[k.strip()] = v.strip().strip('"').strip("'")
    token = creds.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = creds.get("TELEGRAM_CHAT_ID", "")
    thread_id = creds.get("TG_THREAD_DAILY_SYNC", "")
    if not token or not chat_id:
        return False
    params: dict[str, str | int] = {"chat_id": chat_id, "text": text[:3900]}
    if thread_id.isdigit():
        params["message_thread_id"] = int(thread_id)
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=15) as resp:
        resp.read()
    return True


def _load_input_dataframe(
    *,
    input_path: Optional[str],
    duckdb_path: Optional[str],
    table_name: Optional[str],
    select_cols: List[str],
) -> pd.DataFrame:
    if input_path:
        return pd.read_parquet(input_path)
    db_path = Path(duckdb_path or DUCKDB_LAKEHOUSE_PATH)
    if not table_name:
        raise ValueError("Specify --table when validating from DuckDB")
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*$", table_name):
        raise ValueError(f"Invalid DuckDB table identifier: {table_name!r}")
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        desc_cols = {str(r[0]) for r in con.execute(f"DESCRIBE {table_name}").fetchall()}
        proj = [f'"{c}"' for c in select_cols if c in desc_cols]
        sql = f"SELECT {', '.join(proj)} FROM {table_name}" if proj else f"SELECT * FROM {table_name}"
        return con.execute(sql).fetchdf()
    finally:
        con.close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="da2-replay",
        description="Declarative Data Contracts validator, DLQ inspector, and idempotent replay CLI",
    )
    parser.add_argument("--contracts-dir", default=str(DATA_CONTRACTS_DIR))
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("lint", help="Validate all YAML Data Contracts against strict Pydantic v2 schema")

    p_val = sub.add_parser("validate", help="Validate Parquet file or DuckDB table against contract")
    p_val.add_argument("--pillar", required=True)
    p_val.add_argument("--input", default="")
    p_val.add_argument("--duckdb", default="")
    p_val.add_argument("--table", default="")
    p_val.add_argument("--dlq-root", default=str(resolve_dlq_root()))
    p_val.add_argument("--batch-id", default="cli18_validate")
    p_val.add_argument("--enqueue-dlq", action="store_true")
    p_val.add_argument("--send-telegram", action="store_true")

    p_stat = sub.add_parser("dlq-status", help="Inspect pending DLQ counts by pillar & reason")
    p_stat.add_argument("--pillar", default="")
    p_stat.add_argument("--dlq-root", default=str(resolve_dlq_root()))

    p_rep = sub.add_parser("replay", help="Dry-run or apply idempotent DLQ replay")
    p_rep.add_argument("--pillar", required=True)
    p_rep.add_argument("--reason", default="")
    mode = p_rep.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True)
    mode.add_argument("--apply", action="store_true")
    p_rep.add_argument("--dlq-root", default=str(resolve_dlq_root()))
    p_rep.add_argument("--legacy-bronze-join", action="store_true")
    p_rep.add_argument("--silver-target", default="")
    p_rep.add_argument("--gold-target", default="")
    p_rep.add_argument("--git-root", default="")
    p_rep.add_argument("--git-branch", default="")
    p_rep.add_argument("--max-attempts", type=int, default=5)
    p_rep.add_argument("--fail-on-permanent-fail", action="store_true")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    contracts_dir = Path(args.contracts_dir)

    if args.command == "lint":
        contracts = load_all_contracts(contracts_dir)
        print(
            json.dumps(
                {
                    "ok": True,
                    "count": len(contracts),
                    "contracts": {
                        p: {"version": c.contract_version, "columns": len(c.columns)}
                        for p, c in sorted(contracts.items())
                    },
                },
                indent=2,
            )
        )
        return 0

    if args.command == "validate":
        if not re.match(r"^[a-z0-9_]+$", str(args.pillar or "")):
            raise ValueError(f"Invalid pillar name: {args.pillar!r}")
        base_dir = contracts_dir.resolve()
        contract_path = (base_dir / f"{args.pillar}.yaml").resolve()
        if not contract_path.is_relative_to(base_dir):
            raise ValueError(f"Contract path escaped contracts directory: {args.pillar!r}")
        contract = load_contract(contract_path)
        table_ref = args.table or contract.target_silver_table
        proj_cols = list(
            {
                *(c.name for c in contract.columns),
                *contract.primary_key,
                *(g.group_by for g in contract.distribution_guards),
                *([contract.freshness.timestamp_column] if contract.freshness else []),
            }
        )
        df = _load_input_dataframe(
            input_path=args.input or None,
            duckdb_path=args.duckdb or None,
            table_name=table_ref,
            select_cols=proj_cols,
        )
        res = evaluate_dataframe_against_contract(df, contract)
        enqueued = 0
        if args.enqueue_dlq and not res.invalid_df.empty:
            store = VersionedDLQStore(args.dlq_root)
            enqueued = store.enqueue_dlq_rows(
                pillar=contract.pillar,
                contract_version=contract.contract_version,
                rows_df=res.invalid_df,
                pk_cols=tuple(contract.primary_key),
                drift_severity=res.drift_report.severity.value,
                source_batch_id=args.batch_id,
            )
        payload: Dict[str, Any] = {
            "pillar": contract.pillar,
            "contract_version": contract.contract_version,
            "total_rows": len(df),
            "valid_rows": len(res.valid_df),
            "invalid_rows": len(res.invalid_df),
            "coerced_null_count": res.coerced_null_count,
            "quarantine_ratio": res.quarantine_ratio,
            "circuit_breaker_tripped": res.circuit_breaker_tripped,
            "blocked": res.blocked,
            "drift_severity": res.drift_report.severity.value,
            "drift_reasons": list(res.drift_report.reason_codes),
            "dlq_enqueued": enqueued,
            "violations": [
                {
                    "rule": v.rule_name,
                    "severity": v.severity,
                    "observed": v.observed_value,
                    "threshold": v.threshold,
                    "message": v.message,
                }
                for v in res.violations
            ],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        if args.send_telegram and res.blocked:
            msg = (
                f"[DA2 Data Contract] 🚨 CHẶN {contract.pillar}: "
                f"invalid={len(res.invalid_df)}/{len(df)} ({res.quarantine_ratio:.1%}) | "
                f"CB={res.circuit_breaker_tripped} | DLQ=+{enqueued}"
            )
            try:
                _send_telegram_alert(msg)
            except Exception as exc:
                print(f"[WARN] Telegram send failed: {exc}", file=sys.stderr)
        return 2 if res.blocked else 0

    if args.command == "dlq-status":
        store = VersionedDLQStore(args.dlq_root)
        summary = store.summarize_dlq(pillar=args.pillar or None)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    if args.command == "replay":
        contracts = load_all_contracts(contracts_dir)
        targets = {k: dict(v) for k, v in DEFAULT_TARGET_PATHS.items()}
        if args.silver_target or args.gold_target:
            targets.setdefault(args.pillar, {})
            if args.silver_target:
                targets[args.pillar]["silver"] = Path(args.silver_target)
            if args.gold_target:
                targets[args.pillar]["gold"] = Path(args.gold_target)
        git_repo = GitForDataRepo(args.git_root) if args.git_root else None
        engine = ReplayEngine(
            dlq_store=VersionedDLQStore(args.dlq_root),
            contracts=contracts,
            target_paths=targets,
            git_repo=git_repo,
            max_replay_attempts=args.max_attempts,
        )
        result = engine.execute_replay(
            pillar=args.pillar,
            reason_code=args.reason or None,
            dry_run=not args.apply,
            legacy_bronze_join=bool(args.legacy_bronze_join),
            git_branch=args.git_branch or None,
        )
        print(
            json.dumps(
                {
                    "replay_run_id": result.replay_run_id,
                    "pillar": result.pillar,
                    "reason_code": result.reason_code,
                    "dry_run": result.dry_run,
                    "candidates": result.candidates,
                    "replayed_count": result.replayed_count,
                    "skipped_duplicate_count": result.skipped_duplicate_count,
                    "still_failing_count": result.still_failing_count,
                    "permanent_fail_count": result.permanent_fail_count,
                    "target_commit_id": result.target_commit_id,
                },
                indent=2,
            )
        )
        if args.fail_on_permanent_fail and result.permanent_fail_count > 0:
            return 2
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
