"""Idempotent Self-Healing Quarantine/DLQ Replay Engine for SPEC_33."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import duckdb
import pandas as pd

from config.paths import (
    BRONZE_NEWS_ARTICLES_DIR,
    GOLD_FACT_MACRO_PARQUET,
    GOLD_FACTS_DIR,
    SILVER_FINANCIALS_STD_DIR,
    SILVER_MACRO_PARQUET,
    SILVER_MARKET_CLEAN_DIR,
    SILVER_NEWS_CURATED_DIR,
)
from src.foundation.git_for_data.branch_manager import GitForDataRepo
from src.foundation.git_for_data.catalog_builder import build_thin_duckdb_catalog
from src.foundation.git_for_data.object_store import (
    encode_branch_name,
    infer_table_name_from_parquet,
    validate_branch_name,
)
from src.foundation.storage_io import upsert_parquet_out_of_core
from src.layer2_silver_curation.contracts.contract_evaluator import (
    evaluate_dataframe_against_contract,
)
from src.layer2_silver_curation.contracts.contract_schema import DataContract
from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore
from src.layer2_silver_curation.news_nlp.news_rules import (
    normalize_news_url,
    sanitize_news_image_url_value,
)

# Replay NEVER mutates immutable Bronze files; IR filings replay targets curated Gold only.
DEFAULT_TARGET_PATHS: Dict[str, Dict[str, Path]] = {
    "news_articles": {
        "silver": SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet",
        "gold": GOLD_FACTS_DIR / "gold_fact_news_signals.parquet",
    },
    "ir_filings": {
        "gold": GOLD_FACTS_DIR / "gold_fact_ir_filings.parquet",
    },
    "market_bars": {
        "silver": SILVER_MARKET_CLEAN_DIR / "silver_market_bars_clean.parquet",
        "gold": GOLD_FACTS_DIR / "gold_fact_market_bars.parquet",
    },
    "financial_statements": {
        "silver": SILVER_FINANCIALS_STD_DIR / "silver_financial_statements_std.parquet",
        "gold": GOLD_FACTS_DIR / "gold_fact_financial_statements.parquet",
    },
    "macro_indicators": {
        "silver": SILVER_MACRO_PARQUET,
        "gold": GOLD_FACT_MACRO_PARQUET,
    },
}

_DATE_COLS_BY_TARGET: Dict[tuple[str, str], tuple[str, ...]] = {
    ("news_articles", "silver"): ("published_date",),
    ("news_articles", "gold"): ("date_id",),
    ("ir_filings", "gold"): ("published_date",),
    ("market_bars", "silver"): ("trading_date",),
    ("market_bars", "gold"): ("date_id",),
}
_TS_COLS_BY_TARGET: Dict[tuple[str, str], tuple[str, ...]] = {
    ("news_articles", "gold"): ("published_time",),
    ("market_bars", "gold"): ("bar_time",),
}
_GOLD_PK_COLS: Dict[str, tuple[str, ...]] = {
    "news_articles": ("article_id",),
    "ir_filings": ("file_id",),
    "market_bars": ("symbol", "timeframe", "bar_time"),
    "financial_statements": ("id",),
    "macro_indicators": ("date",),
}


@dataclass(frozen=True)
class ReplayPlan:
    pillar: str
    reason_code: Optional[str]
    candidates: int
    recoverable_pass: int
    duplicates_skipped: int
    still_failing: int
    permanent_fail: int


@dataclass(frozen=True)
class ReplayResult:
    replay_run_id: str
    pillar: str
    reason_code: Optional[str]
    dry_run: bool
    candidates: int
    replayed_count: int
    skipped_duplicate_count: int
    still_failing_count: int
    permanent_fail_count: int
    target_commit_id: str


def _transform_news_articles(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        raw_url = rec.get("url") or rec.get("_source_url") or rec.get("source_url") or ""
        norm_url = normalize_news_url(str(raw_url)) if raw_url else ""
        rec["url"] = norm_url or None
        if "image_url" in rec:
            img = rec.get("image_url")
            rec["image_url"] = sanitize_news_image_url_value(img if isinstance(img, str) else None)
        if not rec.get("published_date") and rec.get("published_at"):
            ts = pd.to_datetime(rec.get("published_at"), errors="coerce")
            if not pd.isna(ts):
                rec["published_date"] = ts.date()
        out.append(rec)
    return out


def _transform_ir_filings(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        if rec.get("sha256_checksum"):
            rec["sha256_checksum"] = str(rec["sha256_checksum"]).strip().lower()
        if rec.get("published_date"):
            ts = pd.to_datetime(rec["published_date"], errors="coerce")
            if not pd.isna(ts):
                rec["published_date"] = ts.date()
        out.append(rec)
    return out


def _transform_market_bars(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        if rec.get("symbol"):
            rec["symbol"] = str(rec["symbol"]).strip().upper()
        out.append(rec)
    return out


def _transform_financial_statements(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        if rec.get("symbol"):
            rec["symbol"] = str(rec["symbol"]).strip().upper()
        if rec.get("item_code"):
            rec["item_code"] = str(rec["item_code"]).strip().upper()
        out.append(rec)
    return out


def _transform_macro_indicators(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        if rec.get("date"):
            rec["date"] = str(rec["date"]).strip()[:10]
        out.append(rec)
    return out


PILLAR_HANDLERS: Dict[str, Callable[[List[Dict[str, Any]]], List[Dict[str, Any]]]] = {
    "news_articles": _transform_news_articles,
    "ir_filings": _transform_ir_filings,
    "market_bars": _transform_market_bars,
    "financial_statements": _transform_financial_statements,
    "macro_indicators": _transform_macro_indicators,
}


def _read_existing_keys(pq_path: Optional[Path], pk_cols: tuple[str, ...]) -> set[str]:
    if pq_path is None or not pq_path.is_file() or not pk_cols:
        return set()
    con = duckdb.connect(":memory:")
    try:
        esc = pq_path.resolve().as_posix().replace("'", "''")
        cols = {str(r[0]) for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{esc}')").fetchall()}
        present_pks = [c for c in pk_cols if c in cols]
        if not present_pks:
            return set()
        expr = " || '|' || ".join(f'COALESCE(CAST("{c}" AS VARCHAR), \'\')' for c in present_pks)
        rows = con.execute(f"SELECT DISTINCT {expr} FROM read_parquet('{esc}')").fetchall()
        return {str(r[0]) for r in rows}
    finally:
        con.close()


def _hydrate_news_from_bronze(rows: List[Dict[str, Any]], bronze_news_pq: Path) -> List[Dict[str, Any]]:
    if not rows or not bronze_news_pq.is_file():
        return rows
    ids = [str(r.get("article_id") or "") for r in rows if r.get("article_id")]
    if not ids:
        return rows
    con = duckdb.connect(":memory:")
    try:
        esc = bronze_news_pq.resolve().as_posix().replace("'", "''")
        con.register("_ids", pd.DataFrame({"article_id": list(set(ids))}))
        b_df = con.execute(
            f"""
            SELECT CAST(b.ingestion_id AS VARCHAR) AS article_id,
                   CAST(b.source_url AS VARCHAR) AS source_url,
                   CAST(b.title AS VARCHAR) AS title,
                   CAST(b.published_at_raw AS VARCHAR) AS published_at
            FROM read_parquet('{esc}') b
            JOIN _ids i ON CAST(b.ingestion_id AS VARCHAR) = i.article_id
            """
        ).fetchdf()
    finally:
        con.close()
    by_id = {str(r["article_id"]): r for r in b_df.to_dict(orient="records")}
    hydrated: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        b_row = by_id.get(str(rec.get("article_id") or ""))
        if b_row:
            for k in ("source_url", "title", "published_at"):
                if not rec.get(k) and b_row.get(k):
                    rec[k] = b_row[k]
        hydrated.append(rec)
    return hydrated


def _align_gold_row(pillar: str, row: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(row)
    if pillar == "news_articles":
        if "published_date" in out and "date_id" not in out:
            out["date_id"] = out["published_date"]
        if "published_at" in out and "published_time" not in out:
            out["published_time"] = out["published_at"]
        if "symbol" not in out or not out.get("symbol"):
            out["symbol"] = out.get("primary_ticker") or "SECTOR"
    elif pillar == "market_bars":
        if "trading_date" in out and "date_id" not in out:
            out["date_id"] = out["trading_date"]
        if "timestamp" in out and "bar_time" not in out:
            out["bar_time"] = out["timestamp"]
    elif pillar == "ir_filings":
        if "ingestion_id" in out and "file_id" not in out:
            out["file_id"] = out["ingestion_id"]
    return out


def _branch_target_path(branch_dir: Path, src_path: Path) -> Path:
    posix = src_path.as_posix()
    for anchor in ("01_reference_mdm/", "02_bronze_raw/", "03_silver_curated/", "04_gold_analytical/"):
        if anchor in posix:
            rel = posix[posix.index(anchor) :]
            return branch_dir / rel
    return branch_dir / src_path.name


def _materialize_branch_base_parquet(
    git_repo: GitForDataRepo,
    branch_name: str,
    dst_pq: Path,
    src_pq: Path,
) -> None:
    """Seed branch Parquet from the branch's current commit object (preserving prior unmerged edits)."""
    if dst_pq.is_file():
        return
    dst_pq.parent.mkdir(parents=True, exist_ok=True)
    branch_cid = git_repo.store.read_ref(branch_name)
    if branch_cid is not None:
        manifest = git_repo.store.read_commit(branch_cid)
        tbl_name = infer_table_name_from_parquet(src_pq.as_posix())
        if tbl_name and tbl_name in manifest.tables:
            obj_path = git_repo.store.get_object_path(manifest.tables[tbl_name].sha256)
            if obj_path.is_file():
                dst_pq.write_bytes(obj_path.read_bytes())
                return
    dst_pq.write_bytes(src_pq.read_bytes())


class ReplayEngine:
    """Orchestrates dry-run forecasting and idempotent replay from Versioned DLQ to Silver/Gold."""

    def __init__(
        self,
        *,
        dlq_store: VersionedDLQStore,
        contracts: Dict[str, DataContract],
        target_paths: Optional[Dict[str, Dict[str, Path]]] = None,
        git_repo: Optional[GitForDataRepo] = None,
        max_replay_attempts: int = 5,
        bronze_news_path: Optional[Path] = None,
    ):
        self.dlq_store = dlq_store
        self.contracts = contracts
        self.target_paths = target_paths or DEFAULT_TARGET_PATHS
        self.git_repo = git_repo
        self.max_replay_attempts = max(1, int(max_replay_attempts))
        self.bronze_news_path = bronze_news_path or (BRONZE_NEWS_ARTICLES_DIR / "bronze_news_articles.parquet")

    def _evaluate_candidates(
        self,
        *,
        pillar: str,
        reason_code: Optional[str],
        legacy_bronze_join: bool = False,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Return (replayed_rows, duplicate_outcomes, still_failing_outcomes, permanent_fail_outcomes)."""
        if pillar not in self.contracts:
            raise ValueError(f"No Data Contract loaded for pillar: {pillar}")
        if pillar not in PILLAR_HANDLERS:
            raise ValueError(f"No replay transformer registered for pillar: {pillar}")

        pending = self.dlq_store.read_pending_dlq(pillar=pillar, reason_code=reason_code)
        if pending.empty:
            return [], [], [], []

        raw_rows: List[Dict[str, Any]] = []
        meta_list: List[Dict[str, Any]] = []
        permanent_fail_outcomes: List[Dict[str, Any]] = []

        for rec in pending.to_dict(orient="records"):
            dlq_id = str(rec["dlq_id"])
            payload = json.loads(str(rec["raw_payload_json"]))
            if not isinstance(payload, dict):
                payload = {}
            # Wrapper-truncated payloads lost original columns -> route directly to manual review
            if bool(rec.get("payload_truncated")) and "preview" in payload and len(payload) <= 3:
                permanent_fail_outcomes.append(
                    {
                        "dlq_id": dlq_id,
                        "outcome": "PERMANENT_FAIL",
                        "detail_msg": "TRUNCATED_PAYLOAD_MANUAL_REVIEW",
                    }
                )
                continue
            raw_rows.append(payload)
            meta_list.append(
                {
                    "dlq_id": dlq_id,
                    "record_key": str(rec["record_key"]),
                    "prior_attempts": int(rec.get("replay_attempts") or 0),
                }
            )

        if not raw_rows:
            return [], [], [], permanent_fail_outcomes

        if legacy_bronze_join and pillar == "news_articles":
            raw_rows = _hydrate_news_from_bronze(raw_rows, self.bronze_news_path)

        transformed = PILLAR_HANDLERS[pillar](raw_rows)
        contract = self.contracts[pillar]
        row_contract = contract.model_copy(
            update={
                "circuit_breaker": contract.circuit_breaker.model_copy(
                    update={"min_batch_size_for_ratio": 1_000_000}
                ),
                "distribution_guards": [],
            }
        )

        pk_cols = _GOLD_PK_COLS.get(pillar, tuple(contract.primary_key))
        targets = self.target_paths.get(pillar, {})
        existing_keys = _read_existing_keys(targets.get("gold") or targets.get("silver"), pk_cols)

        replayed_rows: List[Dict[str, Any]] = []
        duplicate_outcomes: List[Dict[str, Any]] = []
        still_failing_outcomes: List[Dict[str, Any]] = []
        seen_in_batch: set[str] = set()

        # Evaluate each candidate individually so one breaking-type row cannot poison healthy rows
        for meta, tr_row in zip(meta_list, transformed):
            eval_res = evaluate_dataframe_against_contract(pd.DataFrame([tr_row]), row_contract)
            if not eval_res.invalid_df.empty:
                reason = str(eval_res.invalid_df.iloc[0].get("_reason_code") or "VALIDATION_FAILED")
                next_attempt = meta["prior_attempts"] + 1
                if next_attempt >= self.max_replay_attempts:
                    permanent_fail_outcomes.append(
                        {
                            "dlq_id": meta["dlq_id"],
                            "outcome": "PERMANENT_FAIL",
                            "detail_msg": f"{reason} (attempts={next_attempt})",
                        }
                    )
                else:
                    still_failing_outcomes.append(
                        {
                            "dlq_id": meta["dlq_id"],
                            "outcome": "STILL_FAILING",
                            "detail_msg": f"{reason} (attempt={next_attempt})",
                        }
                    )
                continue

            row = eval_res.valid_df.iloc[0].to_dict()
            aligned_gold = _align_gold_row(pillar, row)
            key_val = "|".join(str(aligned_gold.get(c, "")) for c in pk_cols if c in aligned_gold)
            if (key_val and key_val in existing_keys) or (key_val and key_val in seen_in_batch):
                duplicate_outcomes.append(
                    {
                        "dlq_id": meta["dlq_id"],
                        "outcome": "REPLAYED",
                        "detail_msg": "SKIPPED_DUPLICATE",
                    }
                )
                continue
            if key_val:
                seen_in_batch.add(key_val)
            row["_dlq_id"] = meta["dlq_id"]
            replayed_rows.append(row)

        return replayed_rows, duplicate_outcomes, still_failing_outcomes, permanent_fail_outcomes

    def plan_replay(
        self,
        *,
        pillar: str,
        reason_code: Optional[str] = None,
        legacy_bronze_join: bool = False,
    ) -> ReplayPlan:
        replayed, dups, failing, perm = self._evaluate_candidates(
            pillar=pillar,
            reason_code=reason_code,
            legacy_bronze_join=legacy_bronze_join,
        )
        return ReplayPlan(
            pillar=pillar,
            reason_code=reason_code,
            candidates=len(replayed) + len(dups) + len(failing) + len(perm),
            recoverable_pass=len(replayed),
            duplicates_skipped=len(dups),
            still_failing=len(failing),
            permanent_fail=len(perm),
        )

    def execute_replay(
        self,
        *,
        pillar: str,
        reason_code: Optional[str] = None,
        dry_run: bool = True,
        legacy_bronze_join: bool = False,
        git_branch: Optional[str] = None,
    ) -> ReplayResult:
        run_id = f"replay_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
        replayed, dups, failing, perm = self._evaluate_candidates(
            pillar=pillar,
            reason_code=reason_code,
            legacy_bronze_join=legacy_bronze_join,
        )
        total_candidates = len(replayed) + len(dups) + len(failing) + len(perm)
        if dry_run:
            return ReplayResult(
                replay_run_id=run_id,
                pillar=pillar,
                reason_code=reason_code,
                dry_run=True,
                candidates=total_candidates,
                replayed_count=len(replayed),
                skipped_duplicate_count=len(dups),
                still_failing_count=len(failing),
                permanent_fail_count=len(perm),
                target_commit_id="",
            )

        target_commit_id = ""
        use_branch = bool(git_branch and self.git_repo is not None)
        if replayed:
            clean_silver_rows = [
                {k: v for k, v in r.items() if k not in ("_dlq_id", "_extra_fields_json")}
                for r in replayed
            ]
            clean_gold_rows = [_align_gold_row(pillar, r) for r in clean_silver_rows]
            targets = self.target_paths.get(pillar, {})
            contract = self.contracts[pillar]
            silver_pk = tuple(contract.primary_key)
            gold_pk = _GOLD_PK_COLS.get(pillar, silver_pk)

            branch_dir: Optional[Path] = None
            safe_branch = ""
            if use_branch and self.git_repo is not None and git_branch is not None:
                safe_branch = validate_branch_name(git_branch)
                if self.git_repo.store.read_ref(safe_branch) is None:
                    branch_dir = self.git_repo.create_branch(safe_branch, from_ref="main")
                else:
                    branch_dir = self.git_repo.store.branches_dir / encode_branch_name(safe_branch)
                    branch_dir.mkdir(parents=True, exist_ok=True)

            for role, rows_batch, pk_cols in (
                ("silver", clean_silver_rows, silver_pk),
                ("gold", clean_gold_rows, gold_pk),
            ):
                src_pq = targets.get(role)
                if src_pq is None or not src_pq.is_file():
                    continue
                if use_branch and self.git_repo is not None and branch_dir is not None:
                    dst_pq = _branch_target_path(branch_dir, src_pq)
                    _materialize_branch_base_parquet(self.git_repo, safe_branch, dst_pq, src_pq)
                    write_target = dst_pq
                else:
                    write_target = src_pq
                upsert_parquet_out_of_core(
                    write_target,
                    rows_batch,
                    pk_cols,
                    date_cols=_DATE_COLS_BY_TARGET.get((pillar, role), ()),
                    ts_cols=_TS_COLS_BY_TARGET.get((pillar, role), ()),
                )

            if use_branch and self.git_repo is not None and branch_dir is not None:
                # Branch commits stay unverified until WAP merge gate approves promotion
                manifest = self.git_repo.commit_branch(
                    safe_branch,
                    changed_dir=branch_dir,
                    author="da2-replay",
                    message=f"Replay {pillar} ({reason_code or 'ALL'}): +{len(replayed)} rows",
                    dq_gate_passed=False,
                )
                build_thin_duckdb_catalog(manifest, self.git_repo.store)
                target_commit_id = manifest.commit_id

        # When staged on an unmerged branch, record BRANCH_STAGED so discarding branch cannot hide DLQ rows
        success_outcome = "BRANCH_STAGED" if use_branch else "REPLAYED"
        outcomes: List[Dict[str, Any]] = [
            {
                "dlq_id": r["_dlq_id"],
                "outcome": success_outcome,
                "detail_msg": f"{success_outcome}:{pillar}",
            }
            for r in replayed
        ]
        outcomes.extend(dups)
        outcomes.extend(failing)
        outcomes.extend(perm)
        self.dlq_store.record_replay_outcomes(
            replay_run_id=run_id,
            pillar=pillar,
            outcomes=outcomes,
            target_commit_id=target_commit_id,
        )

        return ReplayResult(
            replay_run_id=run_id,
            pillar=pillar,
            reason_code=reason_code,
            dry_run=False,
            candidates=total_candidates,
            replayed_count=len(replayed),
            skipped_duplicate_count=len(dups),
            still_failing_count=len(failing),
            permanent_fail_count=len(perm),
            target_commit_id=target_commit_id,
        )
