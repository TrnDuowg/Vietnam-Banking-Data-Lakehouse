"""
src/layer3_gold_analytics/__init__.py
=====================================
Layer 3 Gold Analytical Star Schema, Point-in-Time As-Of Feature Store,
Banking Group Benchmarks & 5-Schema DuckDB Registrar (`data/04_gold_analytical/`).
Uses PEP 562 lazy export so direct submodule imports remain lightweight and VM-safe.
"""
from __future__ import annotations

__all__ = ["run_stage3b_gold_build_and_sync"]


def __getattr__(name: str):
    if name == "run_stage3b_gold_build_and_sync":
        try:
            from apps.data_pipelines.cli_09_build_gold_lakehouse import run_stage3b_gold_build_and_sync
        except ImportError:
            from pipelines_cli.cli_09_build_gold_lakehouse import run_stage3b_gold_build_and_sync
        return run_stage3b_gold_build_and_sync
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
