"""CLI 17 (`da2-data`): Git-for-Data operations for DuckDB and Parquet Lakehouse snapshots."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import List, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import LAKEHOUSE_GIT_ROOT
from src.foundation.git_for_data.branch_manager import GitForDataRepo
from src.foundation.git_for_data.catalog_builder import build_thin_duckdb_catalog
from src.foundation.git_for_data.data_diff import (
    compute_data_diff,
    format_diff_markdown,
    format_diff_telegram,
)
from src.layer2_silver_curation.pre_gold_dq_gate import evaluate_staging_dq_gate


def _send_telegram_text(text: str, *, env_path: Optional[Path] = None) -> bool:
    cfg_path = env_path or Path(os.getenv("TG_ENV", "/opt/da2/telegram.env"))
    if not cfg_path.is_file():
        print(f"[WARN] Telegram env file not found at {cfg_path}; skipping send.", file=sys.stderr)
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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="da2-data",
        description="Git-for-Data CLI for zero-copy DuckDB/Parquet branching, diff, and rollback",
    )
    parser.add_argument(
        "--git-root",
        type=str,
        default=str(LAKEHOUSE_GIT_ROOT),
        help="Path to content-addressed Lakehouse Git root",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize repository from existing data directory")
    p_init.add_argument("--from-data-dir", required=True)
    p_init.add_argument("--mount-prefix", default="")
    p_init.add_argument("--author", default="da2-init")
    p_init.add_argument("-m", "--message", default="Initial Lakehouse snapshot")
    p_init.add_argument("--skip-catalog", action="store_true")

    p_branch = sub.add_parser("branch", help="Create isolated zero-copy branch")
    p_branch.add_argument("name")
    p_branch.add_argument("--from", dest="from_ref", default="main")

    p_commit = sub.add_parser("commit", help="Commit modified Parquet files from branch dir")
    p_commit.add_argument("branch")
    p_commit.add_argument("-m", "--message", required=True)
    p_commit.add_argument("--changed-dir", required=True)
    p_commit.add_argument("--author", default="da2-data")
    p_commit.add_argument("--dq-passed", action="store_true")
    p_commit.add_argument("--mount-prefix", default="")
    p_commit.add_argument("--skip-catalog", action="store_true")

    p_diff = sub.add_parser("diff", help="Compute vectorized Data Diff between two refs/commits")
    p_diff.add_argument("ref_a")
    p_diff.add_argument("ref_b")
    p_diff.add_argument("--format", choices=("markdown", "json", "telegram"), default="markdown")
    p_diff.add_argument("--send-telegram", action="store_true")

    p_merge = sub.add_parser("merge", help="Promote branch into target ref after WAP gate")
    p_merge.add_argument("source_branch")
    p_merge.add_argument("target_ref", nargs="?", default="main")
    p_merge.add_argument("--run-wap-gate", action="store_true")
    p_merge.add_argument("--force-with-reason", default="")
    p_merge.add_argument("--author", default="da2-data")
    p_merge.add_argument("--mount-prefix", default="")

    p_rb = sub.add_parser("rollback", help="Atomically switch ref back to commit or HEAD~N")
    p_rb.add_argument("target")
    p_rb.add_argument("--ref", default="main")
    p_rb.add_argument("--author", default="operator")
    p_rb.add_argument("--reason", default="")

    p_log = sub.add_parser("log", help="Display commit history for a ref")
    p_log.add_argument("--ref", default="main")
    p_log.add_argument("-n", "--limit", type=int, default=20)

    sub.add_parser("status", help="Show repository refs, commits, objects, and disk usage")

    p_gc = sub.add_parser("gc", help="Inspect unreferenced objects (dry-run by default)")
    gc_mode = p_gc.add_mutually_exclusive_group()
    gc_mode.add_argument("--dry-run", action="store_true", default=True)
    gc_mode.add_argument("--apply", action="store_true")
    p_gc.add_argument("--keep-last", type=int, default=14)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    repo = GitForDataRepo(args.git_root)

    if args.command == "init":
        manifest = repo.init_from_directory(
            args.from_data_dir,
            author=args.author,
            message=args.message,
        )
        cat_path = None
        if not args.skip_catalog:
            cat_path = str(
                build_thin_duckdb_catalog(
                    manifest,
                    repo.store,
                    container_mount_prefix=args.mount_prefix or None,
                )
            )
        print(
            json.dumps(
                {
                    "commit_id": manifest.commit_id,
                    "tables": len(manifest.tables),
                    "catalog_path": cat_path,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "branch":
        branch_dir = repo.create_branch(args.name, from_ref=args.from_ref)
        print(json.dumps({"branch": args.name, "working_dir": str(branch_dir)}, indent=2))
        return 0

    if args.command == "commit":
        manifest = repo.commit_branch(
            args.branch,
            changed_dir=args.changed_dir,
            author=args.author,
            message=args.message,
            dq_gate_passed=bool(args.dq_passed),
        )
        cat_path = None
        if not args.skip_catalog:
            cat_path = str(
                build_thin_duckdb_catalog(
                    manifest,
                    repo.store,
                    container_mount_prefix=args.mount_prefix or None,
                )
            )
        print(
            json.dumps(
                {
                    "branch": args.branch,
                    "commit_id": manifest.commit_id,
                    "parent_id": manifest.parent_id,
                    "tables": len(manifest.tables),
                    "catalog_path": cat_path,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "diff":
        report = compute_data_diff(repo, args.ref_a, args.ref_b)
        if args.format == "json":
            print(report.to_json())
        elif args.format == "telegram":
            print(format_diff_telegram(report))
        else:
            print(format_diff_markdown(report))
        if args.send_telegram:
            try:
                _send_telegram_text(format_diff_telegram(report))
            except Exception as exc:
                print(f"[WARN] Telegram send failed: {exc}", file=sys.stderr)
        return report.exit_code

    if args.command == "merge":
        src_cid = repo.resolve_ref(args.source_branch)
        src_manifest = repo.store.read_commit(src_cid)
        force_reason = str(args.force_with_reason or "").strip()

        if args.run_wap_gate:
            cat_path = repo.store.catalogs_dir / f"{src_cid}.duckdb"
            if not cat_path.is_file():
                cat_path = build_thin_duckdb_catalog(
                    src_manifest,
                    repo.store,
                    container_mount_prefix=args.mount_prefix or None,
                )
            has_fin = "silver.financial_statements_std" in src_manifest.tables
            gate = evaluate_staging_dq_gate(
                cat_path,
                require_base_tables=tuple(sorted(src_manifest.tables.keys())),
                allow_view_catalog=True,
                check_main_bloat=False,
                check_coa=has_fin,
                check_financial_leakage=has_fin,
            )
            if not gate.passed and not force_reason:
                print(
                    json.dumps(
                        {
                            "merged": False,
                            "reason": "wap_dq_gate_failed",
                            "failed_checks": [c.name for c in gate.failed_blocking()],
                        },
                        indent=2,
                    )
                )
                return 2

            target_exists = repo.store.read_ref(args.target_ref) is not None
            if target_exists:
                diff_report = compute_data_diff(repo, args.target_ref, args.source_branch)
                if diff_report.has_anomalies and not force_reason:
                    print(
                        json.dumps(
                            {
                                "merged": False,
                                "reason": "data_diff_anomalies",
                                "diff_exit_code": diff_report.exit_code,
                                "summary": format_diff_telegram(diff_report),
                            },
                            indent=2,
                            ensure_ascii=False,
                        )
                    )
                    return 2

            promoted = repo.merge_branch(
                args.source_branch,
                args.target_ref,
                author=args.author,
                message=(
                    f"Force merge ({force_reason})"
                    if force_reason
                    else f"WAP-verified merge {args.source_branch} -> {args.target_ref}"
                ),
                allow_unverified=True,
            )
            print(json.dumps({"merged": True, "target_ref": args.target_ref, "commit_id": promoted.commit_id}, indent=2))
            return 0

        try:
            promoted = repo.merge_branch(
                args.source_branch,
                args.target_ref,
                author=args.author,
                allow_unverified=bool(force_reason),
                message=f"Force merge ({force_reason})" if force_reason else "",
            )
        except RuntimeError as exc:
            print(json.dumps({"merged": False, "reason": str(exc)}, indent=2))
            return 2
        print(json.dumps({"merged": True, "target_ref": args.target_ref, "commit_id": promoted.commit_id}, indent=2))
        return 0

    if args.command == "rollback":
        target_cid = repo.rollback_ref(
            args.target,
            ref=args.ref,
            author=args.author,
            reason=args.reason,
        )
        print(json.dumps({"ref": args.ref, "commit_id": target_cid}, indent=2))
        return 0

    if args.command == "log":
        entries = repo.list_log(args.ref, limit=args.limit)
        print(
            json.dumps(
                [
                    {
                        "commit_id": e.commit_id,
                        "parent_id": e.parent_id,
                        "branch": e.branch,
                        "created_at": e.created_at,
                        "dq_gate_passed": e.dq_gate_passed,
                        "message": e.message,
                    }
                    for e in entries
                ],
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "status":
        print(json.dumps(repo.status(), indent=2, ensure_ascii=False))
        return 0

    if args.command == "gc":
        plan = repo.plan_gc(keep_last=args.keep_last)
        if args.apply:
            plan["notice"] = (
                "Destructive GC deletion is blocked pending explicit human DELETION PLAN approval."
            )
            print(json.dumps(plan, indent=2))
            return 2
        print(json.dumps(plan, indent=2))
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
