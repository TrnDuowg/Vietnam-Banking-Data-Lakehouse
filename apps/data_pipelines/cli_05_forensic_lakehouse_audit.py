"""
apps/data_pipelines/cli_05_forensic_lakehouse_audit.py
======================================================
Forensic Lakehouse Audit & Pre-Gold WAP Gate CLI.
Delegates all SQL invariants to `src.layer2_silver_curation.pre_gold_dq_gate`
and combines them with AST zero-synthetic source scanning.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config.paths import DUCKDB_LAKEHOUSE_PATH
from src.foundation.catalog_manager import get_schema_inventory
from src.layer2_silver_curation.pre_gold_dq_gate import evaluate_staging_dq_gate


def scan_ast_for_synthetic_generators() -> list[str]:
    """Scan all Python files in `src/` and `apps/` for forbidden trig/random synthetic data generators."""
    forbidden_calls = {"sin", "cos", "gauss", "normalvariate", "Faker"}
    forbidden_func_re = re.compile(
        r"^(generate_.*_historical_data|generate_mock_.*|create_synthetic_.*|synthesize_.*)$"
    )
    violations: list[str] = []

    for scan_dir in (ROOT_DIR / "src", ROOT_DIR / "apps"):
        if not scan_dir.exists():
            continue
        for py_file in scan_dir.rglob("*.py"):
            if "__pycache__" in py_file.parts:
                continue
            source = py_file.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(source, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and forbidden_func_re.match(node.name):
                    violations.append(f"{py_file.relative_to(ROOT_DIR)}:{node.lineno} -> def {node.name}")
                elif isinstance(node, ast.Call):
                    fname = None
                    if isinstance(node.func, ast.Attribute):
                        fname = node.func.attr
                    elif isinstance(node.func, ast.Name):
                        fname = node.func.id
                    if fname in forbidden_calls:
                        violations.append(f"{py_file.relative_to(ROOT_DIR)}:{node.lineno} -> {fname}()")
    return violations


def run_forensic_lakehouse_audit(
    *,
    data_root: Optional[Path] = None,
    duckdb_path: Optional[Path] = None,
    prev_counts_json: Optional[Path] = None,
    check_ast: bool = True,
) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    target_db = Path(duckdb_path) if duckdb_path else (
        Path(data_root) / "banking_lakehouse.duckdb" if data_root else DUCKDB_LAKEHOUSE_PATH
    )
    prev_counts: dict[str, int] | None = None
    if prev_counts_json and Path(prev_counts_json).exists():
        prev_counts = json.loads(Path(prev_counts_json).read_text(encoding="utf-8"))

    print("=" * 88)
    print("FORENSIC BANKING DATA LAKEHOUSE AUDIT (UNIFIED PRE-GOLD DQ GATE)")
    print("=" * 88)

    if duckdb_path is None and data_root is None:
        inventory = get_schema_inventory(read_only=True)
        for item in inventory:
            print(
                f"  [{item['schema'].upper():10s}] {item['table']:35s} | "
                f"{item['type']:10s} | {item['row_count']:>10,d} rows"
            )

    ast_violations = scan_ast_for_synthetic_generators() if check_ast else []
    report = evaluate_staging_dq_gate(target_db, prev_row_counts=prev_counts)

    print("-" * 88)
    if check_ast:
        print(f"  [{'PASS' if not ast_violations else 'FAIL'}] ast_zero_synthetic_violations: {len(ast_violations)}")
    for line in report.summary_lines():
        print(f"  {line}")
    print("=" * 88)

    all_passed = (len(ast_violations) == 0) and report.passed
    return 0 if all_passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Forensic Lakehouse Audit & Blocking Pre-Gold DQ Gate")
    parser.add_argument("--data-root", type=Path, default=None, help="Optional staging data root")
    parser.add_argument("--duckdb-path", type=Path, default=None, help="Optional explicit DuckDB file path")
    parser.add_argument("--prev-counts-json", type=Path, default=None, help="Optional JSON baseline row counts")
    parser.add_argument("--skip-ast", action="store_true", help="Skip AST source scan (e.g. inside minimal staging gate)")
    args = parser.parse_args()
    return run_forensic_lakehouse_audit(
        data_root=args.data_root,
        duckdb_path=args.duckdb_path,
        prev_counts_json=args.prev_counts_json,
        check_ast=not args.skip_ast,
    )


if __name__ == "__main__":
    raise SystemExit(main())
