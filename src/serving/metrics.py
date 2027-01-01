"""Native Prometheus RED metrics middleware and `/metrics` exposition for FastAPI.

Uses official `prometheus-client` and reads `request.scope["route"].path` after FastAPI
dispatches the request, avoiding internal router incompatibilities across FastAPI releases
while strictly bounding label cardinality to route templates.
"""
from __future__ import annotations

import time
from typing import Callable

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests grouped by method, route template, and status class.",
    labelnames=("method", "handler", "status"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds by method, route template, and status class.",
    labelnames=("method", "handler", "status"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

HTTP_REQUESTS_INPROGRESS = Gauge(
    "http_requests_inprogress",
    "Number of HTTP requests currently being processed.",
)

_EXCLUDED_HANDLERS = frozenset({"/metrics", "/{full_path:path}"})
_ALLOWED_METHODS = frozenset({"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"})


def _normalize_method(method: str) -> str:
    upper = (method or "").upper()
    return upper if upper in _ALLOWED_METHODS else "OTHER"


def _status_group(status_code: int) -> str:
    return f"{int(status_code) // 100}xx"


def register_prometheus_metrics(app: FastAPI) -> None:
    """Attach RED metrics HTTP middleware and mount `/metrics` endpoint (excluded from OpenAPI)."""

    @app.middleware("http")
    async def prometheus_red_metrics_middleware(request: Request, call_next: Callable):
        path = request.url.path
        if path == "/metrics" or path.startswith("/metrics/"):
            return await call_next(request)

        HTTP_REQUESTS_INPROGRESS.inc()
        t0 = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - t0
            HTTP_REQUESTS_INPROGRESS.dec()
            route = request.scope.get("route")
            handler = getattr(route, "path", None)
            if handler and handler not in _EXCLUDED_HANDLERS:
                status_lbl = _status_group(status_code)
                method = _normalize_method(request.method)
                HTTP_REQUESTS_TOTAL.labels(method=method, handler=handler, status=status_lbl).inc()
                HTTP_REQUEST_DURATION_SECONDS.labels(
                    method=method, handler=handler, status=status_lbl
                ).observe(elapsed)

    @app.get("/metrics", include_in_schema=False)
    def metrics_endpoint():
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
