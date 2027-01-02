"""Concise runtime Data Contract guard used by pipelines and curators."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

import pandas as pd

from config.paths import DATA_CONTRACTS_DIR, SILVER_DLQ_DIR
from src.layer2_silver_curation.contracts.contract_evaluator import (
    ContractEvaluationResult,
    evaluate_dataframe_against_contract,
)
from src.layer2_silver_curation.contracts.contract_schema import load_contract
from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore

_PILLAR_RE = re.compile(r"^[a-z0-9_]+$")


def resolve_dlq_root(
    override: Optional[Path] = None,
    *,
    fallback_dir: Optional[Path] = None,
) -> Path:
    if override is not None:
        return Path(override)
    env_dlq = (os.getenv("DA2_DLQ_ROOT") or "").strip()
    if env_dlq:
        return Path(env_dlq)
    return Path(fallback_dir) if fallback_dir is not None else SILVER_DLQ_DIR


def format_contract_block_message(pillar: str, eval_res: ContractEvaluationResult) -> str:
    """Format a clear diagnostic log line naming the exact rules that blocked a batch."""
    rules = ",".join(dict.fromkeys(eval_res.blocking_rules())) or "unknown"
    return (
        f"  [CONTRACT BLOCK] {pillar} blocked "
        f"(rules={rules}, quarantine_ratio={eval_res.quarantine_ratio:.1%}); "
        "skipping Silver/Gold overwrite."
    )


def guard_batch_before_write(
    pillar: str,
    rows_df: pd.DataFrame,
    *,
    dlq_root: Optional[Path] = None,
    batch_id: str = "",
    enqueue_invalid: bool = True,
    run_distribution_guards: bool = True,
) -> ContractEvaluationResult:
    """Validate incoming batch against YAML contract and optionally persist violations to DLQ."""
    safe_pillar = str(pillar or "").strip()
    if not _PILLAR_RE.match(safe_pillar):
        raise ValueError(f"Invalid pillar name: {pillar!r}")
    base_dir = DATA_CONTRACTS_DIR.resolve()
    contract_path = (base_dir / f"{safe_pillar}.yaml").resolve()
    if not contract_path.is_relative_to(base_dir):
        raise ValueError(f"Contract path escaped contracts directory: {pillar!r}")
    contract = load_contract(contract_path)

    work_df = rows_df.copy()
    if safe_pillar == "news_articles" and "published_date" not in work_df.columns and "published_at" in work_df.columns:
        work_df["published_date"] = pd.to_datetime(work_df["published_at"], errors="coerce", format="mixed").dt.date

    eval_res = evaluate_dataframe_against_contract(
        work_df,
        contract,
        run_distribution_guards=run_distribution_guards,
    )
    if enqueue_invalid and not eval_res.invalid_df.empty:
        store = VersionedDLQStore(resolve_dlq_root(dlq_root))
        store.enqueue_dlq_rows(
            pillar=safe_pillar,
            contract_version=contract.contract_version,
            rows_df=eval_res.invalid_df,
            pk_cols=tuple(contract.primary_key),
            drift_severity=eval_res.drift_report.severity.value,
            source_batch_id=batch_id,
        )
    return eval_res
