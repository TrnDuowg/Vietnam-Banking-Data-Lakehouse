"""
src/layer1_bronze_ingestion/__init__.py
=======================================
Layer 1 Bronze Ingestion & Raw Metadata Stamping Package (`data/02_bronze_raw/`).
Uses PEP 562 lazy export so direct submodule imports remain lightweight and VM-safe.
"""
from __future__ import annotations

__all__ = ["run_stage2_bronze_stamp"]


def __getattr__(name: str):
    if name == "run_stage2_bronze_stamp":
        try:
            from apps.data_pipelines.cli_02_bronze_ingest_and_stamp import run_stage2_bronze_stamp
        except ImportError:
            from pipelines_cli.cli_02_bronze_ingest_and_stamp import run_stage2_bronze_stamp
        return run_stage2_bronze_stamp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
