"""Content-addressed Git-for-Data engine for DuckDB and Parquet Lakehouse snapshots."""

from src.foundation.git_for_data.branch_manager import GitForDataRepo
from src.foundation.git_for_data.catalog_builder import (
    build_thin_duckdb_catalog,
    render_catalog_view_sql,
)
from src.foundation.git_for_data.object_store import (
    CommitManifest,
    ContentAddressedStore,
    ParquetObjectRef,
    compute_commit_id,
    encode_branch_name,
    infer_table_name_from_parquet,
    validate_branch_name,
)

__all__ = [
    "CommitManifest",
    "ContentAddressedStore",
    "GitForDataRepo",
    "ParquetObjectRef",
    "build_thin_duckdb_catalog",
    "compute_commit_id",
    "encode_branch_name",
    "infer_table_name_from_parquet",
    "render_catalog_view_sql",
    "validate_branch_name",
]
