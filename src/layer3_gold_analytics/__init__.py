"""
src/layer3_gold_analytics/__init__.py
=====================================
Layer 3 Gold Analytical Star Schema, Point-in-Time As-Of Feature Store,
Banking Group Benchmarks & 5-Schema DuckDB Registrar (`data/04_gold_analytical/`).
"""
try:
    from apps.data_pipelines.cli_04_gold_build_and_sync import run_stage3b_gold_build_and_sync
except ImportError:
    from pipelines_cli.cli_04_gold_build_and_sync import run_stage3b_gold_build_and_sync

__all__ = ["run_stage3b_gold_build_and_sync"]
