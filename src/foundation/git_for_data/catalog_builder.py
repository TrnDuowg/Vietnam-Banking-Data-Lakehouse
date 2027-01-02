"""Build thin immutable view-only DuckDB catalogs over content-addressed Parquet blobs."""
from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

import duckdb

from src.foundation.git_for_data.object_store import (
    CommitManifest,
    ContentAddressedStore,
    validate_sha256,
)
from src.foundation.storage_io import _sql_ident as _sql_quote_ident

CANONICAL_SCHEMAS: tuple[str, ...] = ("mdm", "bronze", "silver", "quarantine", "gold")


def _sql_quote_literal(val: str) -> str:
    return "'" + str(val).replace("'", "''") + "'"


def resolve_catalog_parquet_path(
    sha256: str,
    object_store: ContentAddressedStore,
    *,
    container_mount_prefix: Optional[str] = None,
) -> str:
    """Return canonical POSIX Parquet path for DuckDB VIEW DDL."""
    digest = validate_sha256(sha256)
    if container_mount_prefix:
        prefix = container_mount_prefix.rstrip("/")
        return f"{prefix}/objects/sha256/{digest[:2]}/{digest}.parquet"
    return object_store.get_object_path(digest).as_posix()


def render_catalog_view_sql(
    commit_manifest: CommitManifest,
    object_store: ContentAddressedStore,
    *,
    container_mount_prefix: Optional[str] = None,
) -> List[str]:
    """Generate deterministic DuckDB DDL creating 5 schemas and read_parquet VIEWs."""
    statements: List[str] = [
        f"CREATE SCHEMA IF NOT EXISTS {_sql_quote_ident(s)};" for s in CANONICAL_SCHEMAS
    ]
    for fqn in sorted(commit_manifest.tables):
        if "." not in fqn:
            continue
        schema_name, table_name = fqn.split(".", 1)
        if schema_name not in CANONICAL_SCHEMAS:
            statements.append(f"CREATE SCHEMA IF NOT EXISTS {_sql_quote_ident(schema_name)};")
        obj_ref = commit_manifest.tables[fqn]
        pq_path = resolve_catalog_parquet_path(
            obj_ref.sha256,
            object_store,
            container_mount_prefix=container_mount_prefix,
        )
        statements.append(
            f"CREATE OR REPLACE VIEW {_sql_quote_ident(schema_name)}.{_sql_quote_ident(table_name)} "
            f"AS SELECT * FROM read_parquet({_sql_quote_literal(pq_path)});"
        )
    return statements


def build_thin_duckdb_catalog(
    commit_manifest: CommitManifest,
    object_store: ContentAddressedStore,
    *,
    out_duckdb_path: Optional[Path | str] = None,
    container_mount_prefix: Optional[str] = None,
    verify_exists: bool = True,
) -> Path:
    """Materialize a thin (< 5 MB) immutable DuckDB view catalog for a commit manifest."""
    object_store.ensure_layout()
    target = (
        Path(out_duckdb_path).resolve()
        if out_duckdb_path is not None
        else (object_store.catalogs_dir / f"{commit_manifest.commit_id}.duckdb").resolve()
    )
    target.parent.mkdir(parents=True, exist_ok=True)

    if verify_exists:
        for fqn, obj_ref in commit_manifest.tables.items():
            local_blob = object_store.get_object_path(obj_ref.sha256)
            if not local_blob.is_file():
                raise FileNotFoundError(
                    f"Missing object blob {obj_ref.sha256} for table {fqn}: {local_blob}"
                )
            if container_mount_prefix:
                mounted = Path(
                    resolve_catalog_parquet_path(
                        obj_ref.sha256,
                        object_store,
                        container_mount_prefix=container_mount_prefix,
                    )
                )
                if not mounted.is_file():
                    raise FileNotFoundError(
                        f"Container mount path {mounted} not visible on this host; "
                        "run catalog build inside the mounted container or use render_catalog_view_sql()."
                    )

    ddl_statements = render_catalog_view_sql(
        commit_manifest,
        object_store,
        container_mount_prefix=container_mount_prefix,
    )

    with tempfile.TemporaryDirectory(prefix=".catalog_build_", dir=str(target.parent)) as tmp_dir:
        tmp_path = Path(tmp_dir) / f"{commit_manifest.commit_id}.duckdb"
        con: Optional[duckdb.DuckDBPyConnection] = None
        try:
            con = duckdb.connect(str(tmp_path))
            for stmt in ddl_statements:
                con.execute(stmt)
            con.close()
            con = None
            os.replace(tmp_path, target)
            try:
                os.chmod(target, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            except OSError:
                pass
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass

    return target


def read_catalog_view_lineage(catalog_path: Path | str) -> Dict[str, str]:
    """Return mapping of `<schema>.<view>` -> view SQL for audit & DQ verification."""
    con = duckdb.connect(str(catalog_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT schema_name || '.' || view_name, sql FROM duckdb_views() "
            "WHERE internal = false"
        ).fetchall()
        return {str(fqn): str(sql) for fqn, sql in rows}
    finally:
        con.close()
