"""FastAPI Serving Server for Banking Lakehouse (Port 8000).

Hợp đồng kỹ thuật:
- Decoupled RESTful Architecture cho Frontend SPA (React / TradingView Lightweight Charts).
- 100% READ-ONLY Serving: Truy vấn Vectorized qua DuckDB OLAP Client (< 150ms) và Parquet Lakehouse.
- Kiến trúc Modular APIRouter: Phân tách rõ ràng giữa Market, Financials, Macro, News và DataOps.
- CORS Middleware kích hoạt cho cổng phát triển (5173, 3000) và toàn bộ nguồn gốc an toàn.
"""

import os
import sys
import re
import hmac
import asyncio
import ipaddress
import logging
from contextlib import asynccontextmanager
from typing import Optional, List

import anyio

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from src.serving.metrics import register_prometheus_metrics
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.middleware.gzip import GZipMiddleware

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from datetime import datetime, timezone
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from src.serving.schemas import HealthResponse, ProblemDetails
from src.serving.ops_control.middleware.audit_buffer import (
    AuditLoggingMiddleware,
    log_batch_flusher_task,
    flush_audit_queue_immediate,
)
from src.serving.components.data_loader import (
    load_technical_bars,
    load_leaderboard_data,
    count_total_market_bars,
    load_news_feed,
    load_breaking_news,
    load_trending_news,
)
from src.serving.routers.dependencies import (
    REQUIRE_API_KEY,
    VALID_API_KEYS,
    get_client_ip,
    limiter,
)
from src.serving.routers import (
    market_router,
    financials_router,
    macro_router,
    news_router,
    ta_lab_router,
    alerts_router,
)

ENABLE_OPS_PLANE = os.getenv("ENABLE_OPS_PLANE", "false").lower() in ("true", "1", "yes")
ENABLE_GRAPH_PLANE = os.getenv("ENABLE_GRAPH_PLANE", "false").lower() in ("true", "1", "yes")

if ENABLE_GRAPH_PLANE:
    from src.serving.routers import graph_router

if ENABLE_OPS_PLANE:
    from src.serving.ops_control.routers import (
        auth_router as ops_auth_router,
        users_router as ops_users_router,
        audit_router as ops_audit_router,
        governance_router as ops_governance_router,
        monitoring_router as ops_monitoring_router,
        execution_router as ops_execution_router,
    )
    from src.serving.ops_control.services.pipeline_executor_service import (
        ensure_ops_pipeline_runs_table,
        recover_interrupted_runs,
        start_pipeline_worker,
        stop_pipeline_worker,
    )
_HEALTH_CACHE_TTL_SEC = 30.0
_health_cache_payload: Optional[HealthResponse] = None
_health_cache_ts: float = 0.0
logger = logging.getLogger(__name__)


def _warmup_serving_engine() -> None:
    """Pre-warm DuckDB read-only connection, OS page cache, and hot serving caches on startup."""
    if os.getenv("SKIP_STARTUP_WARMUP", "false").strip().lower() in ("true", "1", "yes"):
        return
    try:
        from src.serving.components.data_loader import get_duckdb_client

        client = get_duckdb_client()
        if not os.path.exists(client.duckdb_path) and not os.path.exists(client.gold_serving_dir):
            return
        client.query_bars_with_features(symbol="VCB", timeframe="1D", limit=10)
        load_leaderboard_data()
        count_total_market_bars()
    except Exception as exc:
        logger.warning("Startup DuckDB warmup skipped: %s", exc)


def _init_alerts_store_safe() -> None:
    """Initialize dedicated SQLite WAL alerts database on API startup."""
    try:
        from src.serving.alerts.store import init_alerts_db

        init_alerts_db()
    except Exception as exc:
        logger.warning("Startup alerts.sqlite initialization skipped: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Quản lý vòng đời khởi động/tắt: Khởi chạy audit flusher, recovery run ledger, warmup DuckDB & Single-Writer worker."""
    flusher_task: Optional[asyncio.Task] = None
    worker_started = False
    try:
        if ENABLE_OPS_PLANE:
            ensure_ops_pipeline_runs_table()
            recover_interrupted_runs()
            start_pipeline_worker()
            worker_started = True
            flusher_task = asyncio.create_task(log_batch_flusher_task())
        await anyio.to_thread.run_sync(_init_alerts_store_safe)
        await anyio.to_thread.run_sync(_warmup_serving_engine)
        yield
    finally:
        if worker_started:
            stop_pipeline_worker()
        if flusher_task is not None:
            flusher_task.cancel()
            try:
                await flusher_task
            except asyncio.CancelledError:
                pass
            flush_audit_queue_immediate()


app = FastAPI(
    title="VietBanking Analytics API",
    description="Decoupled Quantitative Financial Serving Engine for Banking Lakehouse",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter


def _resolve_allowed_cors_origin(request: Request) -> Optional[str]:
    origin = (request.headers.get("origin") or "").strip()
    if not origin:
        return None
    if origin in ALLOWED_ORIGINS:
        return origin
    if _CORS_ORIGIN_REGEX and re.fullmatch(_CORS_ORIGIN_REGEX, origin):
        return origin
    return None


def _problem_response(
    request: Request,
    status_code: int,
    title: str,
    detail: str,
    code: Optional[str] = None,
    field_errors: Optional[dict] = None,
) -> JSONResponse:
    problem = ProblemDetails(
        type=f"https://httpstatuses.com/{status_code}",
        title=title,
        status=status_code,
        detail=detail,
        instance=request.url.path,
        code=code,
        timestamp=datetime.now(timezone.utc).isoformat(),
        fieldErrors=field_errors,
    )
    resp = JSONResponse(
        status_code=status_code,
        content=problem.model_dump(exclude_none=True),
        media_type="application/problem+json",
    )
    allowed_origin = _resolve_allowed_cors_origin(request)
    if allowed_origin:
        resp.headers["Access-Control-Allow-Origin"] = allowed_origin
        resp.headers["Access-Control-Allow-Credentials"] = "true"
        resp.headers["Vary"] = "Origin"
    return resp


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exception_handler(request: Request, exc: RateLimitExceeded):
    return _problem_response(
        request,
        429,
        "Too Many Requests",
        getattr(exc, "detail", "Rate limit exceeded."),
        code="RATE_LIMIT_EXCEEDED",
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    detail_msg = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    return _problem_response(request, exc.status_code, detail_msg, detail_msg)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    field_errors: dict = {}
    messages: List[str] = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", [])) or "request"
        msg = str(err.get("msg", "Invalid value"))
        field_errors.setdefault(loc, []).append(msg)
        messages.append(f"{loc}: {msg}")
    return _problem_response(
        request,
        422,
        "Unprocessable Entity / Validation Error",
        "; ".join(messages) if messages else "Invalid request parameters.",
        code="VALIDATION_ERROR",
        field_errors=field_errors or None,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled serving error on %s", request.url.path)
    return _problem_response(
        request,
        500,
        "Internal Server Error",
        "Hệ thống tạm thời gặp sự cố khi xử lý truy vấn dữ liệu.",
        code="INTERNAL_SERVER_ERROR",
    )


app.add_middleware(SlowAPIMiddleware)
if ENABLE_OPS_PLANE:
    app.add_middleware(AuditLoggingMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=1000)

_DEFAULT_DEV_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
_env_cors = [o.strip() for o in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if o.strip()]
_is_prod_env = any(
    os.getenv(k, "").strip().lower() in ("production", "prod")
    for k in ("ENVIRONMENT", "APP_ENV", "DA2_ENV")
)
ALLOWED_ORIGINS = list(dict.fromkeys(_env_cors if _is_prod_env else (_DEFAULT_DEV_ORIGINS + _env_cors)))
_CORS_ORIGIN_REGEX = os.getenv("CORS_ORIGIN_REGEX", "").strip() or None

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=_CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


_METRICS_ALLOWED_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("10.0.0.0/8"),
)


_PROXY_HEADER_NAMES = (
    "x-forwarded-for",
    "x-real-ip",
    "forwarded",
    "cf-connecting-ip",
    "true-client-ip",
    "x-client-ip",
)


def _is_internal_metrics_request(request: Request) -> bool:
    """Allow /metrics strictly from local loopback or Docker private bridge with zero proxy headers."""
    if any(hdr in request.headers for hdr in _PROXY_HEADER_NAMES):
        return False
    host = (request.client.host if request.client else "").strip()
    if host == "testclient" and not _is_prod_env:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip in net for net in _METRICS_ALLOWED_NETS if ip.version == net.version)


_PUBLIC_ALERT_PATHS = frozenset(
    {
        "/api/v1/alerts/public-config",
        "/api/v1/alerts/subscriptions",
        "/api/v1/alerts/manage-link",
        "/api/v1/alerts/confirm",
        "/api/v1/alerts/manage",
        "/api/v1/alerts/unsubscribe",
        "/api/v1/alerts/subscriptions/preview-send",
    }
)


@app.middleware("http")
async def security_and_auth_middleware(request: Request, call_next):
    """Middleware áp dụng Security Headers và xác thực API Key nếu REQUIRE_API_KEY=true."""
    def _attach_security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-XSS-Protection"] = "1; mode=block"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return resp

    path = request.url.path
    path_lower = path.lower()
    if path_lower == "/metrics" or path_lower.startswith("/metrics/"):
        if not _is_internal_metrics_request(request):
            return _attach_security_headers(
                _problem_response(
                    request,
                    403,
                    "Forbidden",
                    "Metrics endpoint is restricted to internal network.",
                    code="FORBIDDEN",
                )
            )

    if not ENABLE_OPS_PLANE and (path == "/api/ops" or path.startswith("/api/ops/")):
        return _attach_security_headers(
            _problem_response(
                request,
                404,
                "Not Found",
                "Ops Control Plane is disabled on this public demo instance.",
                code="NOT_FOUND",
            )
        )

    if not ENABLE_GRAPH_PLANE and (path == "/api/graph" or path.startswith("/api/graph/")):
        return _attach_security_headers(
            _problem_response(
                request,
                404,
                "Not Found",
                "Knowledge Graph Plane is disabled on this Đồ án 2 deployment.",
                code="NOT_FOUND",
            )
        )

    if (
        request.method != "OPTIONS"
        and REQUIRE_API_KEY
        and path.startswith("/api/")
        and not path.startswith("/api/ops/")
        and path not in _PUBLIC_ALERT_PATHS
        and path not in (
            "/api/health",
            "/api/healthz",
            "/api/ready",
            "/health",
            "/docs",
            "/openapi.json",
            "/api/macro/cache/invalidate",
            "/api/v1/macro/cache/invalidate",
        )
    ):
        api_key = request.headers.get("X-API-Key")
        api_key_bytes = api_key.encode("utf-8", errors="surrogateescape") if api_key else b""
        if not api_key_bytes or not any(
            hmac.compare_digest(api_key_bytes, k.encode("utf-8")) for k in VALID_API_KEYS
        ):
            return _attach_security_headers(
                _problem_response(
                    request,
                    401,
                    "Unauthorized",
                    "Yêu cầu API Key hợp lệ qua header 'X-API-Key'.",
                    code="UNAUTHORIZED",
                )
            )

    response = await call_next(request)
    return _attach_security_headers(response)


# ==============================================================================
# HỆ THỐNG 1: CORE BANKING ANALYTICS & MARKET HEALTH ENDPOINTS
# ==============================================================================

@app.get("/health", response_model=HealthResponse, tags=["System"])
@app.get("/api/health", response_model=HealthResponse, tags=["System"])
def health_check(request: Request):
    """Kiểm tra sức khỏe hệ thống và đo lường SLA DuckDB (có cache 30s bảo vệ quá tải)."""
    import time

    global _health_cache_payload, _health_cache_ts
    now = time.monotonic()
    if _health_cache_payload is not None and (now - _health_cache_ts) < _HEALTH_CACHE_TTL_SEC:
        return _health_cache_payload

    _, sla_ms = load_technical_bars(symbol="VCB", timeframe="1D", limit=10)
    df_board = load_leaderboard_data()
    dynamic_bars_count = count_total_market_bars()

    payload = HealthResponse(
        status="healthy",
        version="1.0.0",
        duckdb_sla_ms=sla_ms,
        total_banks=len(df_board),
        total_market_bars=dynamic_bars_count,
        data_tier="GOLD_SERVING",
    )
    _health_cache_payload = payload
    _health_cache_ts = now
    return payload


@app.get("/api/healthz", tags=["System"])
def liveness_probe():
    """Liveness probe: Phản hồi 200 OK ngay lập tức phục vụ Docker/Kubernetes container orchestration."""
    return {"status": "ok", "service": "vietbanking-api"}


@app.get("/api/ready", tags=["System"])
def readiness_probe(request: Request):
    """Readiness probe: Kiểm tra kết nối DuckDB C++ Engine và tính sẵn sàng phục vụ lưu lượng truy vấn."""
    if ENABLE_OPS_PLANE:
        try:
            from src.serving.ops_control.services.pipeline_executor_service import is_local_duckdb_writer_active

            if is_local_duckdb_writer_active():
                return _problem_response(
                    request,
                    503,
                    "Service Unavailable",
                    "DuckDB Single-Writer job đang chạy; kết nối đọc tạm hoãn.",
                    code="DUCKDB_WRITER_BUSY",
                )
        except Exception:
            pass
    conn = None
    try:
        from src.foundation.catalog_manager import get_duckdb_connection
        conn = get_duckdb_connection(read_only=True)
        conn.execute("SELECT 1;").fetchone()
        return {"status": "ready", "duckdb": "connected"}
    except Exception:
        return _problem_response(
            request,
            503,
            "Service Unavailable",
            "DuckDB OLAP engine tạm thời chưa sẵn sàng.",
            code="DUCKDB_UNAVAILABLE",
        )
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


# Đăng ký các Domain Routers chuyên biệt
app.include_router(market_router)
app.include_router(financials_router)
app.include_router(macro_router)
app.include_router(news_router)
app.include_router(ta_lab_router)
app.include_router(alerts_router)
if ENABLE_GRAPH_PLANE:
    app.include_router(graph_router)

# ==============================================================================
# HỆ THỐNG 2: DATAOPS, GOVERNANCE & SECURITY CONSOLE ROUTERS (/api/ops/*)
# ==============================================================================
if ENABLE_OPS_PLANE:
    app.include_router(ops_auth_router, prefix="/api/ops/auth")
    app.include_router(ops_users_router, prefix="/api/ops/users")
    app.include_router(ops_audit_router, prefix="/api/ops/audit-logs")
    app.include_router(ops_governance_router, prefix="/api/ops")
    app.include_router(ops_monitoring_router, prefix="/api/ops/monitoring")
    app.include_router(ops_execution_router, prefix="/api/ops/execution")


# ==============================================================================
# FRONTEND STATIC FILES & SPA FALLBACK CATCH-ALL ROUTE
# ==============================================================================
_candidate_dist_dirs = [
    os.path.join(PROJECT_ROOT, "apps", "web-terminal", "dist"),
    os.path.join(PROJECT_ROOT, "frontend", "dist"),
]
FRONTEND_DIST = next((d for d in _candidate_dist_dirs if os.path.exists(d)), _candidate_dist_dirs[0])
INDEX_HTML = os.path.join(FRONTEND_DIST, "index.html")

if os.path.exists(FRONTEND_DIST):
    assets_dir = os.path.join(FRONTEND_DIST, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="static_assets")

ALLOWED_STATIC_EXTENSIONS = {
    ".html", ".js", ".css", ".png", ".jpg", ".jpeg",
    ".svg", ".ico", ".woff", ".woff2", ".ttf", ".json",
}

# Register Prometheus RED metrics (/metrics) strictly BEFORE the SPA catch-all route.
register_prometheus_metrics(app)


@app.get("/{full_path:path}", include_in_schema=False)
def serve_spa_fallback(request: Request, full_path: str):
    clean_path = full_path.lstrip("/")

    # Không bao giờ fallback về index.html nếu đường dẫn thuộc về /api/ (bảo đảm API 404 trả về JSON)
    if clean_path.lower().startswith("api/") or clean_path.lower() == "api":
        raise HTTPException(status_code=404, detail="API endpoint not found")

    # Nếu Frontend chưa được build (INDEX_HTML chưa tồn tại trên đĩa)
    if not os.path.exists(INDEX_HTML):
        raise HTTPException(
            status_code=503,
            detail="Frontend chưa được build hoặc thiếu index.html. Vui lòng chạy 'npm run build' trong apps/web-terminal/ trước khi truy cập.",
        )

    # Phòng vệ triệt để Path Traversal: Canonicalization check & Extension Allowlist
    if clean_path:
        target_path = os.path.realpath(os.path.join(FRONTEND_DIST, clean_path))
        base_dir = os.path.realpath(FRONTEND_DIST)
        try:
            # Chặn tuyệt đối leo thư mục ra ngoài dist/ (ví dụ ../.env, data/...)
            if os.path.commonpath([base_dir, target_path]) == base_dir:
                rel_parts = os.path.relpath(target_path, base_dir).replace("\\", "/").split("/")
                if any(part.startswith(".") for part in rel_parts if part):
                    raise HTTPException(status_code=403, detail="Access denied")
                if os.path.isfile(target_path):
                    ext = os.path.splitext(target_path)[1].lower()
                    if ext in ALLOWED_STATIC_EXTENSIONS:
                        return FileResponse(target_path)
                    raise HTTPException(status_code=403, detail="File type not permitted")
                if "." in os.path.basename(clean_path):
                    raise HTTPException(status_code=404, detail="Static asset not found")
            else:
                raise HTTPException(status_code=403, detail="Access denied")
        except ValueError:
            raise HTTPException(status_code=403, detail="Access denied")

    # Toàn bộ các route SPA khác (hoặc route gốc "") fallback về index.html
    return FileResponse(INDEX_HTML)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.serving.api:app", host="0.0.0.0", port=8000, reload=True)
