# Custom Apache Airflow Image with Pre-baked Lakehouse Dependencies
# Eliminates slow and fragile dynamic _PIP_ADDITIONAL_REQUIREMENTS at container startup.
FROM apache/airflow:2.9.1-python3.10

USER root

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    curl \
    && rm -rf /var/lib/apt/lists/*

USER airflow

RUN pip install --no-cache-dir \
    duckdb>=1.0.0 \
    pyarrow>=14.0.0 \
    pydantic>=2.5.0 \
    pandas>=2.1.0 \
    polars>=0.20.0 \
    fastparquet>=2023.10.0 \
    requests>=2.31.0 \
    beautifulsoup4>=4.12.0 \
    pypdf>=3.17.0 \
    google-genai>=0.1.1

