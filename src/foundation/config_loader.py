"""
src/foundation/config_loader.py
===============================
Centralized Environment & Lakehouse Settings Loader (Consolidated from `src/common/config.py`).
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from config.paths import REPO_ROOT

BASE_DIR: Path = REPO_ROOT
ENV_FILE: Path = BASE_DIR / ".env"


class Settings(BaseSettings):
    """Centralized Configuration Settings for the Banking Data Lakehouse."""

    environment: str = Field(default="development", alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    all_bank_symbols: str = Field(
        default="VCB,BID,CTG,TCB,MBB,VPB,ACB,STB,HDB,SHB,LPB,TPB,VIB,MSB,OCB,SSB,EIB,BAB,NVB,BVB,ABB,NAB,VBB,KLB,PGB,SGB,VAB",
        alias="ALL_BANK_SYMBOLS",
    )
    target_bank_symbols: str = Field(
        default="VCB,BID,CTG,TCB,MBB,VPB,ACB,STB,HDB,SHB",
        alias="TARGET_BANK_SYMBOLS",
    )

    # MinIO Object Storage
    minio_endpoint: str = Field(default="http://localhost:9000", alias="MINIO_ENDPOINT")
    minio_root_user: str = Field(default="admin", alias="MINIO_ROOT_USER")
    minio_root_password: str = Field(default="password123", alias="MINIO_ROOT_PASSWORD")
    minio_region: str = Field(default="us-east-1", alias="MINIO_REGION")
    minio_bucket_bronze: str = Field(default="lakehouse-bronze", alias="MINIO_BUCKET_BRONZE")
    minio_bucket_warehouse: str = Field(default="lakehouse-warehouse", alias="MINIO_BUCKET_WAREHOUSE")

    # Apache Iceberg REST Catalog
    iceberg_rest_uri: str = Field(default="http://localhost:8181", alias="ICEBERG_REST_URI")
    iceberg_catalog_name: str = Field(default="banking_lakehouse", alias="ICEBERG_CATALOG_NAME")
    iceberg_warehouse: str = Field(default="s3://lakehouse-warehouse/", alias="ICEBERG_WAREHOUSE")
    iceberg_s3_endpoint: str = Field(default="http://localhost:9000", alias="ICEBERG_S3_ENDPOINT")
    iceberg_s3_access_key: str = Field(default="admin", alias="ICEBERG_S3_ACCESS_KEY")
    iceberg_s3_secret_key: str = Field(default="password123", alias="ICEBERG_S3_SECRET_KEY")

    # Apache Spark Engine (Local Mode & Memory Envelope)
    spark_master: str = Field(default="local[2]", alias="SPARK_MASTER")
    spark_driver_memory: str = Field(default="1500m", alias="SPARK_DRIVER_MEMORY")
    spark_sql_shuffle_partitions: int = Field(default=4, alias="SPARK_SQL_SHUFFLE_PARTITIONS")

    # Serving & Query (DuckDB & Streamlit)
    streamlit_server_port: int = Field(default=8501, alias="STREAMLIT_SERVER_PORT")
    duckdb_memory_limit: str = Field(default="256MB", alias="DUCKDB_MEMORY_LIMIT")
    duckdb_threads: int = Field(default=2, alias="DUCKDB_THREADS")

    # SRE & Monitoring
    prometheus_port: int = Field(default=9090, alias="PROMETHEUS_PORT")
    grafana_port: int = Field(default=3000, alias="GRAFANA_PORT")

    @property
    def symbols_list(self) -> List[str]:
        return [sym.strip() for sym in self.target_bank_symbols.split(",") if sym.strip()]

    @property
    def all_symbols_list(self) -> List[str]:
        return [sym.strip() for sym in self.all_bank_symbols.split(",") if sym.strip()]

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
