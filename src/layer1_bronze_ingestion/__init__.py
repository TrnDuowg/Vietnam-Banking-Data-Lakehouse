"""
src/layer1_bronze_ingestion/__init__.py
=======================================
Layer 1 Bronze Ingestion & Raw Metadata Stamping Package (`data/02_bronze_raw/`).
"""
try:
    from apps.data_pipelines.cli_02_bronze_ingest_and_stamp import run_stage2_bronze_stamp
except ImportError:
    from pipelines_cli.cli_02_bronze_ingest_and_stamp import run_stage2_bronze_stamp

__all__ = ["run_stage2_bronze_stamp"]
