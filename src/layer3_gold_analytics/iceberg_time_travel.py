"""
src/layer3_gold_analytics/iceberg_time_travel.py
================================================
ACID Snapshot & Time Travel Manager for the Banking Data Lakehouse Warehouse.
Supports `VERSION AS OF`, `TIMESTAMP AS OF`, Snapshot Diffing, and Atomic Rollback
backed by immutable versioned Parquet snapshots in `_catalog_and_state/warehouse/`.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import duckdb
import pandas as pd

from config.paths import CATALOG_WAREHOUSE_DIR


class LakehouseTimeTravelManager:
    """Manages immutable table snapshots and Time Travel queries (`VERSION AS OF` / `TIMESTAMP AS OF`)."""

    def __init__(self, warehouse_dir: Optional[Path] = None) -> None:
        self.warehouse_dir = Path(warehouse_dir) if warehouse_dir else CATALOG_WAREHOUSE_DIR
        self.warehouse_dir.mkdir(parents=True, exist_ok=True)
        self.catalog_parquet = self.warehouse_dir / "iceberg_snapshots_catalog.parquet"

    @staticmethod
    def _sanitize_table_name(table_name: str) -> str:
        cleaned = re.sub(r"[^a-z0-9_]", "_", table_name.strip().lower().replace(".", "__"))
        if not cleaned or cleaned.strip("_") == "":
            raise ValueError(f"Invalid table_name: {table_name!r}")
        return cleaned

    @staticmethod
    def _compute_file_sha256(path: Path) -> str:
        hasher = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                hasher.update(chunk)
        return hasher.hexdigest()

    def _load_catalog_df(self) -> pd.DataFrame:
        if not self.catalog_parquet.exists():
            return pd.DataFrame(
                columns=[
                    "snapshot_id",
                    "parent_snapshot_id",
                    "table_name",
                    "version",
                    "operation",
                    "committed_at",
                    "snapshot_path",
                    "row_count",
                    "file_size_bytes",
                    "checksum_sha256",
                ]
            )
        return pd.read_parquet(self.catalog_parquet)

    def _save_catalog_df(self, df: pd.DataFrame) -> None:
        tmp_path = self.catalog_parquet.with_suffix(".parquet.tmp")
        df.to_parquet(tmp_path, index=False, compression="zstd")
        os.replace(tmp_path, self.catalog_parquet)

    def commit_snapshot(
        self,
        table_name: str,
        source_parquet: Path,
        operation: str = "OVERWRITE",
        committed_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Commit an immutable versioned snapshot of `source_parquet` into the Iceberg warehouse."""
        src_path = Path(source_parquet)
        if not src_path.exists():
            raise FileNotFoundError(f"Source Parquet file does not exist: {src_path}")

        catalog_df = self._load_catalog_df()
        norm_table = table_name.strip().lower()
        tbl_history = catalog_df[catalog_df["table_name"] == norm_table].sort_values("version")

        if tbl_history.empty:
            next_version = 1
            parent_id = None
        else:
            next_version = int(tbl_history["version"].iloc[-1]) + 1
            parent_id = str(tbl_history["snapshot_id"].iloc[-1])

        snapshot_id = str(uuid.uuid4())
        commit_ts = committed_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        table_dir = self.warehouse_dir / self._sanitize_table_name(norm_table) / f"v{next_version:04d}"
        table_dir.mkdir(parents=True, exist_ok=True)
        snap_file = table_dir / f"snapshot_v{next_version:04d}_{snapshot_id[:8]}.parquet"
        shutil.copy2(src_path, snap_file)

        con = duckdb.connect(":memory:")
        try:
            esc = snap_file.as_posix()
            row_count = int(con.execute(f"SELECT COUNT(*) FROM read_parquet('{esc}')").fetchone()[0])
        finally:
            con.close()

        checksum = self._compute_file_sha256(snap_file)
        file_size = int(snap_file.stat().st_size)

        record: Dict[str, Any] = {
            "snapshot_id": snapshot_id,
            "parent_snapshot_id": parent_id,
            "table_name": norm_table,
            "version": next_version,
            "operation": operation.upper(),
            "committed_at": commit_ts,
            "snapshot_path": snap_file.as_posix(),
            "row_count": row_count,
            "file_size_bytes": file_size,
            "checksum_sha256": checksum,
        }

        updated_df = pd.concat([catalog_df, pd.DataFrame([record])], ignore_index=True)
        self._save_catalog_df(updated_df)
        return record

    def list_snapshots(self, table_name: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return ordered snapshot metadata history for a table (or all tables if None)."""
        catalog_df = self._load_catalog_df()
        if catalog_df.empty:
            return []
        if table_name is not None:
            norm_table = table_name.strip().lower()
            catalog_df = catalog_df[catalog_df["table_name"] == norm_table]
        catalog_df = catalog_df.sort_values(["table_name", "version"]).reset_index(drop=True)
        return catalog_df.to_dict(orient="records")

    def get_snapshot_by_version(self, table_name: str, version: int) -> Dict[str, Any]:
        """Resolve snapshot record for `table_name` at exact `version`."""
        snapshots = [s for s in self.list_snapshots(table_name) if int(s["version"]) == int(version)]
        if not snapshots:
            raise ValueError(f"No snapshot found for {table_name} at version {version}")
        return snapshots[0]

    def get_snapshot_as_of_timestamp(self, table_name: str, as_of_timestamp: str) -> Dict[str, Any]:
        """Resolve latest snapshot record for `table_name` with `committed_at <= as_of_timestamp`."""
        target_ts = pd.to_datetime(as_of_timestamp, utc=True)
        eligible = []
        for snap in self.list_snapshots(table_name):
            snap_ts = pd.to_datetime(snap["committed_at"], utc=True)
            if snap_ts <= target_ts:
                eligible.append(snap)
        if not eligible:
            raise ValueError(f"No snapshot found for {table_name} as of {as_of_timestamp}")
        return eligible[-1]

    @staticmethod
    def _validate_where_clause(where_clause: Optional[str]) -> None:
        if not where_clause:
            return
        lowered = where_clause.lower()
        forbidden = (";", "--", "/*", "*/", "union ", "select ", "read_", "getenv", "copy ", "attach ", "install ", "load ")
        if any(tok in lowered for tok in forbidden):
            raise ValueError("Unsafe SQL tokens detected in where_clause")

    def query_as_of_version(
        self,
        con: duckdb.DuckDBPyConnection,
        table_name: str,
        version: int,
        where_clause: Optional[str] = None,
        params: Optional[Sequence[Any]] = None,
    ) -> pd.DataFrame:
        """Execute a Time Travel query against `table_name` at `VERSION AS OF <version>`."""
        self._validate_where_clause(where_clause)
        snap = self.get_snapshot_by_version(table_name, version)
        esc_path = str(snap["snapshot_path"]).replace("\\", "/").replace("'", "''")
        sql = f"SELECT * FROM read_parquet('{esc_path}')"
        if where_clause:
            sql += f" WHERE {where_clause}"
        return con.execute(sql, params or []).df()

    def query_as_of_timestamp(
        self,
        con: duckdb.DuckDBPyConnection,
        table_name: str,
        as_of_timestamp: str,
        where_clause: Optional[str] = None,
        params: Optional[Sequence[Any]] = None,
    ) -> pd.DataFrame:
        """Execute a Time Travel query against `table_name` at `TIMESTAMP AS OF <as_of_timestamp>`."""
        self._validate_where_clause(where_clause)
        snap = self.get_snapshot_as_of_timestamp(table_name, as_of_timestamp)
        esc_path = str(snap["snapshot_path"]).replace("\\", "/").replace("'", "''")
        sql = f"SELECT * FROM read_parquet('{esc_path}')"
        if where_clause:
            sql += f" WHERE {where_clause}"
        return con.execute(sql, params or []).df()

    def diff_snapshots(self, table_name: str, from_version: int, to_version: int) -> Dict[str, Any]:
        """Compare row count, file size, and SHA-256 checksum between two versions."""
        s_from = self.get_snapshot_by_version(table_name, from_version)
        s_to = self.get_snapshot_by_version(table_name, to_version)
        return {
            "table_name": table_name.strip().lower(),
            "from_version": int(from_version),
            "to_version": int(to_version),
            "from_snapshot_id": s_from["snapshot_id"],
            "to_snapshot_id": s_to["snapshot_id"],
            "from_row_count": int(s_from["row_count"]),
            "to_row_count": int(s_to["row_count"]),
            "row_delta": int(s_to["row_count"]) - int(s_from["row_count"]),
            "checksum_changed": s_from["checksum_sha256"] != s_to["checksum_sha256"],
        }

    def rollback_to_version(self, table_name: str, target_parquet: Path, version: int) -> Dict[str, Any]:
        """Atomically restore `target_parquet` from an immutable historical snapshot version and record a ROLLBACK snapshot."""
        snap = self.get_snapshot_by_version(table_name, version)
        snap_path = Path(snap["snapshot_path"]).resolve()
        if not snap_path.is_relative_to(self.warehouse_dir.resolve()):
            raise ValueError(f"Snapshot path escapes warehouse directory: {snap_path}")
        if not snap_path.exists():
            raise FileNotFoundError(f"Historical snapshot file missing: {snap_path}")
        shutil.copy2(snap_path, target_parquet)
        rollback_commit = self.commit_snapshot(
            table_name=table_name,
            source_parquet=target_parquet,
            operation="ROLLBACK",
        )
        return {
            "table_name": table_name.strip().lower(),
            "restored_version": int(version),
            "restored_snapshot_id": snap["snapshot_id"],
            "new_rollback_version": int(rollback_commit["version"]),
            "target_parquet": Path(target_parquet).as_posix(),
            "row_count": int(snap["row_count"]),
        }

