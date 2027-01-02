"""Out-of-core idempotent Bronze Parquet appender backed by DuckDB SQL.

Avoids loading large historical Bronze Parquet files (e.g. `bronze_news_articles.parquet`
at ~92.6 MB) into Pandas memory, keeping peak RAM safe inside the 1536 MB Azure VM container.
Strictly enforces:
- Append-only raw persistence (zero business filtering in Bronze).
- Deterministic Audit Envelope (`_id`, `_source`, `_ingested_at`, `_source_url`, `_payload_hash`, `_schema_version`).
- Idempotency (`f(f(x)) = f(x)`): re-running an identical batch writes 0 rows and skips disk rewrite.
- Atomic Parquet ZSTD replacement (`.tmp.parquet` -> `.replace()`).
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import duckdb
import pandas as pd


@dataclass(frozen=True)
class BronzeAppendResult:
    target_path: Path
    existing_rows: int
    incoming_rows: int
    appended_rows: int
    total_rows: int


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_hash_cell(v: object) -> object:
    if v is None:
        return None
    if isinstance(v, (list, tuple, dict, set)):
        return v
    if hasattr(v, "tolist") and not isinstance(v, (str, bytes)):
        return v.tolist()
    try:
        return None if bool(pd.isna(v)) else str(v)
    except (TypeError, ValueError):
        return str(v)


def _row_md5(values: Sequence[object]) -> str:
    serialized = json.dumps(
        [_normalize_hash_cell(v) for v in values],
        ensure_ascii=False,
        default=str,
        separators=(",", ":"),
    )
    return hashlib.md5(serialized.encode("utf-8")).hexdigest()


def build_audit_envelope_df(
    incoming_df: pd.DataFrame,
    *,
    source_name: str,
    source_url_col: str = "_source_url",
    key_cols: tuple[str, ...] = ("_id",),
    schema_version: str = "v1.0",
) -> pd.DataFrame:
    """Attach canonical Audit Envelope columns to a small incoming raw batch."""
    if incoming_df.empty:
        return incoming_df.copy()

    out = incoming_df.copy()
    ingested_at = _utc_now_iso()
    all_cols = list(out.columns)

    # Deterministic payload hash across raw incoming columns
    payload_hashes = [_row_md5(row) for row in out[all_cols].itertuples(index=False, name=None)]

    if "_id" not in out.columns:
        valid_keys = [c for c in key_cols if c in out.columns]
        if valid_keys:
            out["_id"] = [_row_md5(row) for row in out[valid_keys].itertuples(index=False, name=None)]
        else:
            out["_id"] = payload_hashes

    if "_source" not in out.columns:
        out["_source"] = source_name
    if "_ingested_at" not in out.columns:
        out["_ingested_at"] = ingested_at
    if "_source_url" not in out.columns:
        if source_url_col in out.columns and source_url_col != "_source_url":
            out["_source_url"] = out[source_url_col].fillna("").astype(str)
        else:
            out["_source_url"] = ""
    if "_payload_hash" not in out.columns:
        out["_payload_hash"] = payload_hashes
    if "_schema_version" not in out.columns:
        out["_schema_version"] = schema_version

    # Dedupe intra-batch deterministically
    dedupe_cols = [c for c in key_cols if c in out.columns] or ["_id"]
    out = out.drop_duplicates(subset=dedupe_cols, keep="last").reset_index(drop=True)
    return out


def _escape_sql_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _escape_sql_path(path: Path) -> str:
    return path.resolve().as_posix().replace("'", "''")


def append_bronze_parquet_idempotent(
    incoming_df: pd.DataFrame,
    target_path: Path,
    *,
    source_name: str,
    source_url_col: str = "_source_url",
    key_cols: tuple[str, ...] = ("_id",),
    schema_version: str = "v1.0",
) -> BronzeAppendResult:
    """Append raw rows to Bronze Parquet ZSTD out-of-core via DuckDB SQL.

    Zero business filtering is performed on incoming records.
    """
    target_path = Path(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    enveloped = build_audit_envelope_df(
        incoming_df,
        source_name=source_name,
        source_url_col=source_url_col,
        key_cols=key_cols,
        schema_version=schema_version,
    )

    con = duckdb.connect(":memory:")
    try:
        duck_tmp = Path(tempfile.gettempdir()) / "duckdb_tmp"
        duck_tmp.mkdir(parents=True, exist_ok=True)
        con.execute(f"SET temp_directory = '{_escape_sql_path(duck_tmp)}';")
        con.execute("SET memory_limit = '768MB';")
        con.execute("SET threads = 1;")
        con.execute("SET preserve_insertion_order = false;")
        if not target_path.exists():
            if enveloped.empty:
                return BronzeAppendResult(target_path, 0, 0, 0, 0)
            tmp_path = target_path.with_suffix(".tmp.parquet")
            con.register("_incoming_df", enveloped)
            con.execute(
                f"COPY (SELECT * FROM _incoming_df) TO '{_escape_sql_path(tmp_path)}' "
                "(FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 5000)"
            )
            tmp_path.replace(target_path)
            n = len(enveloped)
            return BronzeAppendResult(target_path, 0, n, n, n)

        existing_esc = _escape_sql_path(target_path)
        existing_rows = int(
            con.execute(f"SELECT COUNT(*) FROM read_parquet('{existing_esc}')").fetchall()[0][0]
        )
        if enveloped.empty:
            return BronzeAppendResult(target_path, existing_rows, 0, 0, existing_rows)

        con.register("_incoming_df", enveloped)
        existing_cols = {
            r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{existing_esc}')").fetchall()
        }
        incoming_cols = set(enveloped.columns)

        join_keys = [c for c in key_cols if c in existing_cols and c in incoming_cols]
        if not join_keys and "_id" in existing_cols and "_id" in incoming_cols:
            join_keys = ["_id"]

        if not join_keys:
            raise ValueError(
                f"Bronze schema key mismatch for {target_path.name}: "
                f"none of key_cols={key_cols} exist in existing columns {sorted(existing_cols)}"
            )

        join_pred = " AND ".join(
            f"CAST(e.{_escape_sql_ident(k)} AS VARCHAR) IS NOT DISTINCT FROM CAST(i.{_escape_sql_ident(k)} AS VARCHAR)"
            for k in join_keys
        )
        new_rows_sql = (
            f"SELECT i.* FROM _incoming_df i "
            f"WHERE NOT EXISTS (SELECT 1 FROM read_parquet('{existing_esc}') e WHERE {join_pred})"
        )

        appended_rows = int(con.execute(f"SELECT COUNT(*) FROM ({new_rows_sql})").fetchall()[0][0])
        if appended_rows == 0:
            return BronzeAppendResult(
                target_path=target_path,
                existing_rows=existing_rows,
                incoming_rows=len(enveloped),
                appended_rows=0,
                total_rows=existing_rows,
            )

        tmp_path = target_path.with_suffix(".tmp.parquet")
        union_sql = (
            f"SELECT * FROM read_parquet('{existing_esc}') "
            f"UNION ALL BY NAME "
            f"({new_rows_sql})"
        )
        con.execute(
            f"COPY ({union_sql}) TO '{_escape_sql_path(tmp_path)}' "
            "(FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 5000)"
        )
        tmp_path.replace(target_path)
        return BronzeAppendResult(
            target_path=target_path,
            existing_rows=existing_rows,
            incoming_rows=len(enveloped),
            appended_rows=appended_rows,
            total_rows=existing_rows + appended_rows,
        )
    finally:
        con.close()
