"""
src/foundation/spark_session.py
===============================
SparkSession Factory for Apache Iceberg REST Catalog & MinIO S3
(Consolidated from `src/common/spark_session.py`).
"""
from __future__ import annotations

import logging
from typing import Optional

from pyspark.sql import SparkSession

from src.foundation.config_loader import settings

logger = logging.getLogger(__name__)

MAVEN_PACKAGES = [
    "org.apache.iceberg:iceberg-spark-runtime-3.5_2.12:1.5.0",
    "org.apache.hadoop:hadoop-aws:3.3.4",
    "com.amazonaws:aws-java-sdk-bundle:1.12.262",
]


def get_spark_session(
    app_name: str = "BankingLakehousePipeline",
    master: Optional[str] = None,
) -> SparkSession:
    """Initialize a SparkSession connected to Iceberg REST Catalog and MinIO S3."""
    master_url = master or settings.spark_master
    catalog_name = settings.iceberg_catalog_name
    packages_str = ",".join(MAVEN_PACKAGES)

    logger.info("Initializing SparkSession: %s (Master: %s)", app_name, master_url)

    builder = (
        SparkSession.builder.appName(app_name)
        .master(master_url)
        .config("spark.jars.packages", packages_str)
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .config(f"spark.sql.catalog.{catalog_name}", "org.apache.iceberg.spark.SparkCatalog")
        .config(f"spark.sql.catalog.{catalog_name}.type", "rest")
        .config(f"spark.sql.catalog.{catalog_name}.uri", settings.iceberg_rest_uri)
        .config(f"spark.sql.catalog.{catalog_name}.warehouse", settings.iceberg_warehouse)
        .config(f"spark.sql.catalog.{catalog_name}.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
        .config(f"spark.sql.catalog.{catalog_name}.s3.endpoint", settings.iceberg_s3_endpoint)
        .config(f"spark.sql.catalog.{catalog_name}.s3.path-style-access", "true")
        .config(f"spark.sql.catalog.{catalog_name}.s3.access-key-id", settings.iceberg_s3_access_key)
        .config(f"spark.sql.catalog.{catalog_name}.s3.secret-access-key", settings.iceberg_s3_secret_key)
        .config("spark.hadoop.fs.s3a.endpoint", settings.minio_endpoint)
        .config("spark.hadoop.fs.s3a.access.key", settings.minio_root_user)
        .config("spark.hadoop.fs.s3a.secret.key", settings.minio_root_password)
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
        .config(
            "spark.hadoop.fs.s3a.connection.ssl.enabled",
            "true" if str(settings.minio_endpoint).lower().startswith("https://") else "false",
        )
        .config(
            "spark.hadoop.fs.s3a.aws.credentials.provider",
            "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider",
        )
        .config("spark.driver.memory", settings.spark_driver_memory)
        .config("spark.sql.shuffle.partitions", str(settings.spark_sql_shuffle_partitions))
        .config("spark.default.parallelism", str(settings.spark_sql_shuffle_partitions))
        .config("spark.sql.session.timeZone", "Asia/Ho_Chi_Minh")
    )

    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark
