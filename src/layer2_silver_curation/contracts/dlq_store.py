"""Versioned Raw-Payload Dead-Letter Queue (DLQ) and append-only Replay Ledger."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import duckdb
import pandas as pd

from config.paths import SILVER_DLQ_DIR
from src.foundation.storage_io import _sql_path
from src.layer2_silver_curation.contracts.drift_router import _clean_json_value

MAX_RAW_PAYLOAD_BYTES = 65_536
LEDGER_FILENAME = "quarantine_dlq_replay_ledger.parquet"
_PILLAR_RE = re.compile(r"^[a-z0-9_]+$")


def _validate_pillar(pillar: str) -> str:
    val = str(pillar or "").strip()
    if not _PILLAR_RE.match(val):
        raise ValueError(f"Invalid pillar name: {pillar!r}")
    return val


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _version_slug(version: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", str(version))


def compute_dlq_id(pillar: str, contract_version: str, record_key: str, reason_code: str) -> str:
    payload = f"{pillar}|{contract_version}|{record_key}|{reason_code}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def serialize_bounded_payload(row_dict: Dict[str, Any]) -> Tuple[str, bool]:
    """Serialize row to valid UTF-8 JSON <= 65,536 bytes while preserving scalar PK/contract fields."""
    cleaned = {str(k): _clean_json_value(v) for k, v in row_dict.items() if k != "_reason_code"}
    encoded = json.dumps(cleaned, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) <= MAX_RAW_PAYLOAD_BYTES:
        return encoded.decode("utf-8"), False

    orig_bytes = len(encoded)
    truncated_dict = dict(cleaned)
    truncated_dict["_truncated"] = True
    truncated_dict["_original_bytes"] = orig_bytes

    # Progressively shrink only the largest string fields so PK, URL, and date survive
    for _ in range(12):
        cur_bytes = len(json.dumps(truncated_dict, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        if cur_bytes <= MAX_RAW_PAYLOAD_BYTES:
            return json.dumps(truncated_dict, ensure_ascii=False, allow_nan=False), True
        str_fields = [
            (len(str(v).encode("utf-8")), k)
            for k, v in truncated_dict.items()
            if isinstance(v, str) and not k.startswith("_") and len(v) > 64
        ]
        if not str_fields:
            break
        str_fields.sort(reverse=True)
        largest_bytes, largest_key = str_fields[0]
        excess = cur_bytes - MAX_RAW_PAYLOAD_BYTES
        target_bytes = max(32, largest_bytes - excess - 256)
        raw_val = truncated_dict[largest_key].encode("utf-8")[:target_bytes]
        truncated_dict[largest_key] = raw_val.decode("utf-8", errors="ignore")

    # Fallback wrapper if scalar fields alone still exceed 64 KB
    wrapper_prefix = json.dumps(
        {"_truncated": True, "_original_bytes": orig_bytes, "preview": ""},
        ensure_ascii=False,
    )
    budget = max(0, MAX_RAW_PAYLOAD_BYTES - len(wrapper_prefix.encode("utf-8")) - 128)
    preview_chars = encoded[:budget].decode("utf-8", errors="ignore")
    while True:
        bounded = json.dumps(
            {"_truncated": True, "_original_bytes": orig_bytes, "preview": preview_chars},
            ensure_ascii=False,
            allow_nan=False,
        )
        if len(bounded.encode("utf-8")) <= MAX_RAW_PAYLOAD_BYTES or not preview_chars:
            return bounded, True
        preview_chars = preview_chars[: max(0, len(preview_chars) - 512)]


def _duckdb_out_of_core_merge(
    target: Path,
    new_df: pd.DataFrame,
    *,
    dedup_col: Optional[str] = None,
    memory_limit: str = "512MB",
) -> None:
    """Append or deduplicate Parquet out-of-core via DuckDB without loading historical rows into Pandas."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_raw = tempfile.mkstemp(prefix=".dlq.", suffix=".parquet", dir=str(target.parent))
    os.close(fd)
    tmp_path = Path(tmp_raw)
    con = duckdb.connect(":memory:")
    try:
        duck_tmp = Path(tempfile.gettempdir()) / "duckdb_tmp"
        duck_tmp.mkdir(parents=True, exist_ok=True)
        con.execute(f"SET temp_directory = '{_sql_path(duck_tmp)}';")
        con.execute(f"SET memory_limit = '{memory_limit}';")
        con.execute("SET threads = 1;")
        con.execute("SET preserve_insertion_order = false;")
        con.register("_incoming_dlq", new_df)
        tmp_esc = _sql_path(tmp_path)
        if target.is_file():
            tgt_esc = _sql_path(target)
            if dedup_col:
                query = (
                    f"SELECT e.* FROM read_parquet('{tgt_esc}') e "
                    f"WHERE NOT EXISTS (SELECT 1 FROM _incoming_dlq n WHERE CAST(e.\"{dedup_col}\" AS VARCHAR) = CAST(n.\"{dedup_col}\" AS VARCHAR)) "
                    f"UNION ALL BY NAME SELECT * FROM _incoming_dlq"
                )
            else:
                query = (
                    f"SELECT * FROM read_parquet('{tgt_esc}') "
                    f"UNION ALL BY NAME SELECT * FROM _incoming_dlq"
                )
        else:
            query = "SELECT * FROM _incoming_dlq"
        con.execute(f"COPY ({query}) TO '{tmp_esc}' (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 5000)")
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    finally:
        con.close()


class VersionedDLQStore:
    """Self-contained Parquet DLQ under `03_silver_curated/quarantine/dlq_v2/`."""

    def __init__(self, root: Path | str = SILVER_DLQ_DIR):
        self.root = Path(root).resolve()
        self.ledger_path = self.root / LEDGER_FILENAME

    def _partition_file(self, pillar: str, contract_version: str) -> Path:
        safe_pillar = _validate_pillar(pillar)
        slug = _version_slug(contract_version)
        candidate = (
            self.root
            / f"pillar={safe_pillar}"
            / f"contract_v={contract_version}"
            / f"quarantine_dlq_{safe_pillar}_v{slug}.parquet"
        ).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("Resolved DLQ partition path escaped DLQ root")
        return candidate

    def _all_dlq_files(self, pillar: Optional[str] = None) -> List[Path]:
        if not self.root.exists():
            return []
        if pillar is not None:
            safe_pillar = _validate_pillar(pillar)
            pattern = f"pillar={safe_pillar}/**/quarantine_dlq_*.parquet"
        else:
            pattern = "pillar=*/**/quarantine_dlq_*.parquet"
        return sorted(p for p in self.root.glob(pattern) if p.is_file() and p.name != LEDGER_FILENAME)

    def enqueue_dlq_rows(
        self,
        *,
        pillar: str,
        contract_version: str,
        rows_df: pd.DataFrame,
        pk_cols: Sequence[str],
        default_reason: str = "CONTRACT_VIOLATION",
        drift_severity: str = "NONE",
        source_batch_id: str = "",
    ) -> int:
        """Persist quarantined raw JSON rows idempotently keyed by deterministic `dlq_id`."""
        safe_pillar = _validate_pillar(pillar)
        if rows_df.empty:
            return 0
        now_ts = _utc_now_naive()
        records: List[Dict[str, Any]] = []
        for idx, rec in enumerate(rows_df.to_dict(orient="records")):
            reason = str(rec.get("_reason_code") or default_reason)
            payload_json, truncated = serialize_bounded_payload(rec)
            pk_parts: List[str] = []
            missing_pk = False
            for col in pk_cols:
                val = rec.get(col)
                if val is None or (isinstance(val, float) and pd.isna(val)) or str(val).strip() == "":
                    missing_pk = True
                else:
                    pk_parts.append(str(val))
            if pk_parts and not missing_pk:
                record_key = "|".join(pk_parts)
            else:
                row_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()[:12]
                prefix = "|".join(pk_parts) if pk_parts else "MISSING_PK"
                record_key = f"{prefix}#{row_hash}"
            dlq_id = compute_dlq_id(safe_pillar, contract_version, record_key, reason)
            records.append(
                {
                    "dlq_id": dlq_id,
                    "pillar": safe_pillar,
                    "contract_version": str(contract_version),
                    "record_key": record_key,
                    "reason_code": reason,
                    "drift_severity": drift_severity,
                    "raw_payload_json": payload_json,
                    "payload_truncated": bool(truncated),
                    "source_batch_id": source_batch_id,
                    "quarantined_at": now_ts,
                    "replay_attempts": 0,
                }
            )
        new_df = pd.DataFrame(records).drop_duplicates(subset=["dlq_id"], keep="last")
        target = self._partition_file(safe_pillar, contract_version)
        _duckdb_out_of_core_merge(target, new_df, dedup_col="dlq_id")
        self._write_status_snapshot()
        return len(new_df)

    def _write_status_snapshot(self) -> None:
        """Persist lightweight stdlib-readable JSON summary for Prometheus textfile exporter."""
        try:
            snap = {
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "pillars": self.summarize_dlq(),
            }
            snap_path = self.root / "dlq_status_snapshot.json"
            snap_path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_raw = tempfile.mkstemp(prefix=".dlq_snap.", suffix=".tmp", dir=str(self.root))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(snap, fh, ensure_ascii=False)
                os.replace(tmp_raw, snap_path)
                try:
                    os.chmod(snap_path, 0o644)
                except OSError:
                    pass
            except Exception:
                try:
                    os.unlink(tmp_raw)
                except OSError:
                    pass
        except Exception:
            pass

    def read_ledger(self) -> pd.DataFrame:
        if not self.ledger_path.is_file():
            return pd.DataFrame(
                columns=[
                    "replay_run_id",
                    "dlq_id",
                    "pillar",
                    "outcome",
                    "replayed_at",
                    "target_commit_id",
                    "detail_msg",
                ]
            )
        return pd.read_parquet(self.ledger_path)

    def record_replay_outcomes(
        self,
        *,
        replay_run_id: str,
        pillar: str,
        outcomes: Sequence[Dict[str, Any]],
        target_commit_id: str = "",
    ) -> int:
        """Append replay outcomes to `quarantine_dlq_replay_ledger.parquet` out-of-core."""
        safe_pillar = _validate_pillar(pillar)
        if not outcomes:
            return 0
        now_ts = _utc_now_naive()
        new_rows = pd.DataFrame(
            [
                {
                    "replay_run_id": replay_run_id,
                    "dlq_id": str(item["dlq_id"]),
                    "pillar": safe_pillar,
                    "outcome": str(item["outcome"]),
                    "replayed_at": now_ts,
                    "target_commit_id": target_commit_id,
                    "detail_msg": str(item.get("detail_msg", "")),
                }
                for item in outcomes
            ]
        )
        _duckdb_out_of_core_merge(self.ledger_path, new_rows, dedup_col=None)
        self._write_status_snapshot()
        return len(new_rows)

    def _build_pending_sql(
        self,
        con: duckdb.DuckDBPyConnection,
        files: List[Path],
        reason_code: Optional[str],
    ) -> Tuple[str, List[Any]]:
        file_list_sql = "[" + ", ".join("'" + _sql_path(p) + "'" for p in files) + "]"
        con.execute(
            f"CREATE TEMP VIEW _dlq_all AS SELECT * FROM read_parquet({file_list_sql}, union_by_name=true)"
        )
        if self.ledger_path.is_file():
            led_esc = _sql_path(self.ledger_path)
            con.execute(f"CREATE TEMP VIEW _ledger AS SELECT * FROM read_parquet('{led_esc}')")
            attempts_sql = (
                "LEFT JOIN (SELECT dlq_id, COUNT(*) AS prior_attempts "
                "FROM _ledger WHERE outcome = 'STILL_FAILING' GROUP BY 1) a "
                "ON d.dlq_id = a.dlq_id"
            )
            resolved_sql = (
                "LEFT JOIN (SELECT dlq_id, MAX(replayed_at) AS last_resolved_at "
                "FROM _ledger WHERE outcome IN ('REPLAYED', 'PERMANENT_FAIL') GROUP BY 1) r "
                "ON d.dlq_id = r.dlq_id"
            )
            where_parts = ["(r.last_resolved_at IS NULL OR d.quarantined_at > r.last_resolved_at)"]
            attempt_expr = "CAST(COALESCE(a.prior_attempts, 0) AS INTEGER) AS replay_attempts"
        else:
            attempts_sql = ""
            resolved_sql = ""
            where_parts = ["1=1"]
            attempt_expr = "CAST(0 AS INTEGER) AS replay_attempts"

        params: List[Any] = []
        if reason_code:
            where_parts.append("d.reason_code = ?")
            params.append(reason_code)

        base_cte = (
            f"SELECT d.dlq_id, d.pillar, d.contract_version, d.record_key, d.reason_code, "
            f"d.drift_severity, d.raw_payload_json, d.payload_truncated, d.source_batch_id, "
            f"d.quarantined_at, {attempt_expr} "
            f"FROM _dlq_all d {attempts_sql} {resolved_sql} "
            f"WHERE {' AND '.join(where_parts)} "
            f"QUALIFY ROW_NUMBER() OVER (PARTITION BY d.dlq_id ORDER BY d.quarantined_at DESC) = 1"
        )
        return base_cte, params

    def read_pending_dlq(
        self,
        *,
        pillar: Optional[str] = None,
        reason_code: Optional[str] = None,
    ) -> pd.DataFrame:
        """Compute pending DLQ records via immutable anti-join against replay ledger."""
        files = self._all_dlq_files(pillar=pillar)
        if not files:
            return pd.DataFrame(
                columns=[
                    "dlq_id",
                    "pillar",
                    "contract_version",
                    "record_key",
                    "reason_code",
                    "drift_severity",
                    "raw_payload_json",
                    "payload_truncated",
                    "source_batch_id",
                    "quarantined_at",
                    "replay_attempts",
                ]
            )

        con = duckdb.connect(":memory:")
        try:
            base_sql, params = self._build_pending_sql(con, files, reason_code)
            return con.execute(base_sql, params).fetchdf()
        finally:
            con.close()

    def summarize_dlq(self, *, pillar: Optional[str] = None) -> Dict[str, Any]:
        """Aggregate pending DLQ counts in DuckDB SQL without fetching `raw_payload_json`."""
        files = self._all_dlq_files(pillar=pillar)
        summary: Dict[str, Any] = {}
        if not files:
            if pillar:
                summary[_validate_pillar(pillar)] = {"total_pending": 0, "by_reason": {}}
            return summary

        con = duckdb.connect(":memory:")
        try:
            base_sql, params = self._build_pending_sql(con, files, None)
            rows = con.execute(
                f"WITH pending AS ({base_sql}) "
                f"SELECT pillar, reason_code, COUNT(*) AS cnt FROM pending GROUP BY 1, 2 ORDER BY 1, 2",
                params,
            ).fetchall()
        finally:
            con.close()

        for pil, reason, cnt in rows:
            entry = summary.setdefault(str(pil), {"total_pending": 0, "by_reason": {}})
            entry["total_pending"] += int(cnt)
            entry["by_reason"][str(reason)] = int(cnt)
        if pillar and pillar not in summary:
            summary[_validate_pillar(pillar)] = {"total_pending": 0, "by_reason": {}}
        return summary
