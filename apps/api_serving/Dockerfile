# Multi-stage production Dockerfile for VietBanking Serving API
# Stage 1: Build & Dependency Wheel Cache
FROM python:3.12-slim AS builder

WORKDIR /build

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --upgrade pip && \
    python -m venv /opt/uv-tool && \
    /opt/uv-tool/bin/pip install --no-cache-dir "uv==0.12.10"

COPY pyproject.toml uv.lock ./
RUN /opt/uv-tool/bin/uv export --frozen --no-dev --no-emit-project --format requirements-txt -o /tmp/requirements.runtime.txt && \
    pip install --require-hashes --no-deps -r /tmp/requirements.runtime.txt && \
    rm -f /tmp/requirements.runtime.txt

# Stage 2: Hardened, Unprivileged Runtime Container
FROM python:3.12-slim AS runner

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app

RUN useradd -m -u 10001 -s /bin/bash lakehouseuser && \
    apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

COPY pyproject.toml /app/pyproject.toml
COPY config /app/config
COPY src /app/src
COPY apps/__init__.py /app/apps/__init__.py
COPY apps/api_serving /app/apps/api_serving
COPY apps/data_pipelines /app/apps/data_pipelines

USER lakehouseuser

EXPOSE 8000

HEALTHCHECK --interval=20s --timeout=5s --start-period=10s --retries=3 \
  CMD curl -f http://localhost:8000/api/healthz || exit 1

ENTRYPOINT ["uvicorn", "src.serving.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]

