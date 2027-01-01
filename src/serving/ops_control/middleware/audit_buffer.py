"""
src/serving/ops_control/middleware/audit_buffer.py
==================================================
Async In-Memory Batch Buffer, RAM Overflow Guard (Bounded Drop-Oldest),
PII/Credential Masking, and SQLite Flusher with Non-Blocking Thread Execution & Backoff Recovery.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from config.paths import CATALOG_AUDIT_REPORTS_DIR
from src.serving.ops_control.db.connection import get_sqlite_connection

logger = logging.getLogger("ops_control.audit")

# 1. Danh sách endpoint ngoại lệ kiểm toán (Health checks & Swagger/OpenAPI docs)
EXCLUDED_AUDIT_PATHS: Set[str] = {
    "/health",
    "/api/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/favicon.ico",
    "/api/ops/monitoring/sla-freshness",
    "/api/ops/monitoring/security-watch",
    "/api/ops/audit-logs/stats",
}

# 2. Các từ khóa nhạy cảm cần bôi đen trong request payload
SENSITIVE_KEY_SUBSTRINGS = (
    "password",
    "secret",
    "token",
    "api_key",
    "authorization",
    "credential",
    "private_key",
)

# 3. Proxies tin cậy được phép chuyển tiếp header X-Forwarded-For
TRUSTED_PROXIES: Set[str] = {"127.0.0.1", "::1", "localhost", "testclient"}
_TRUSTED_PROXY_NETS = []
for _p in os.getenv("TRUSTED_PROXIES", "").split(","):
    _pc = _p.strip()
    if not _pc:
        continue
    if "/" in _pc:
        try:
            _TRUSTED_PROXY_NETS.append(ipaddress.ip_network(_pc, strict=False))
        except ValueError:
            TRUSTED_PROXIES.add(_pc)
    else:
        TRUSTED_PROXIES.add(_pc)

MAX_AUDIT_BODY_BYTES = 65536

# 4. Hàng đợi kiểm toán bộ đệm giới hạn (Default maxsize = 10.000)
audit_queue: asyncio.Queue = asyncio.Queue(maxsize=10000)

_dropped_logs_count: int = 0
_flusher_backoff_seconds: float = 0.0

EMERGENCY_LOG_DIR = CATALOG_AUDIT_REPORTS_DIR


def _is_trusted_audit_proxy(remote_ip: str) -> bool:
    if remote_ip in TRUSTED_PROXIES:
        return True
    try:
        addr = ipaddress.ip_address(remote_ip)
        return any(addr in net for net in _TRUSTED_PROXY_NETS)
    except ValueError:
        return False


def get_dropped_logs_count() -> int:
    """Trả về tổng số log bị drop do hàng đợi đầy (RAM Protection)."""
    global _dropped_logs_count
    return _dropped_logs_count


def get_flusher_backoff_seconds() -> float:
    """Trả về thời gian lùi bước hiện tại của Flusher khi SQLite bị khóa."""
    global _flusher_backoff_seconds
    return _flusher_backoff_seconds


def set_queue_maxsize_for_test(new_maxsize: int) -> None:
    """Cập nhật maxsize của audit_queue phục vụ kiểm thử đơn vị cục bộ."""
    global audit_queue
    audit_queue._maxsize = new_maxsize


def mask_sensitive_payload(payload_str: Optional[str]) -> Optional[str]:
    """
    Bôi đen các thông tin nhạy cảm (mật khẩu, khóa bảo mật, JWT token) trong chuỗi JSON/text.
    Thay thế giá trị nhạy cảm thành '******'.
    """
    if not payload_str or not isinstance(payload_str, str):
        return payload_str

    try:
        data = json.loads(payload_str)

        def _mask_node(node: Any) -> Any:
            if isinstance(node, dict):
                masked_dict = {}
                for k, v in node.items():
                    k_lower = str(k).lower()
                    if any(sub in k_lower for sub in SENSITIVE_KEY_SUBSTRINGS):
                        masked_dict[k] = "******"
                    else:
                        masked_dict[k] = _mask_node(v)
                return masked_dict
            elif isinstance(node, list):
                return [_mask_node(item) for item in node]
            return node

        return json.dumps(_mask_node(data), ensure_ascii=False)
    except Exception:
        # Regex fallback hỗ trợ bắt cả chuỗi có dấu cách và các từ khóa mở rộng
        pattern = re.compile(
            r'("?(?:password|token|secret|api_key|authorization|credential|private_key)"?\s*[:=]\s*)'
            r'("(?:\\.|[^"\\])*"|[^,\s}]+)',
            re.IGNORECASE,
        )
        return pattern.sub(r'\1"******"', payload_str)


def _spill_logs_to_emergency_file(items: List[Dict[str, Any]]) -> None:
    """Ghi tràn khẩn cấp các bản ghi log ra đĩa khi SQLite gặp lỗi không thể phục hồi."""
    try:
        EMERGENCY_LOG_DIR.mkdir(parents=True, exist_ok=True)
        target_file = EMERGENCY_LOG_DIR / "emergency_audit_spillover.jsonl"
        with open(target_file, "a", encoding="utf-8") as f:
            for item in items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
    except Exception as err:
        logger.error("Failed to spill emergency audit logs to disk: %s", err)


def enqueue_audit_log(entry: Dict[str, Any]) -> None:
    """
    Đẩy bản ghi kiểm toán vào hàng đợi bộ nhớ bất đồng bộ.
    Áp dụng chính sách Drop-Oldest nếu hàng đợi đã chạm trần (chống cạn kiệt RAM).
    """
    global _dropped_logs_count, audit_queue

    if audit_queue.full():
        try:
            audit_queue.get_nowait()
            _dropped_logs_count += 1
            logger.warning(
                "Audit queue full! Dropped oldest log to prevent RAM exhaustion. Total dropped: %d",
                _dropped_logs_count,
            )
        except (asyncio.QueueEmpty, ValueError):
            pass

    try:
        audit_queue.put_nowait(entry)
    except asyncio.QueueFull:
        try:
            audit_queue.get_nowait()
            _dropped_logs_count += 1
        except (asyncio.QueueEmpty, ValueError):
            pass
        try:
            audit_queue.put_nowait(entry)
        except asyncio.QueueFull:
            pass


def _flush_batch_to_sqlite_sync(items: List[Dict[str, Any]]) -> Tuple[int, Optional[Exception]]:
    """Ghi mẻ log xuống SQLite một cách đồng bộ (chạy an toàn trong worker thread)."""
    if not items:
        return 0, None
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.executemany(
            """
            INSERT INTO sys_access_logs (
                user_id, username, role_code, endpoint, http_method,
                status_code, client_ip, execution_time_ms, request_payload_snippet,
                error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            [
                (
                    it.get("user_id"),
                    it.get("username"),
                    it.get("role_code"),
                    it.get("endpoint", ""),
                    it.get("http_method", ""),
                    int(it.get("status_code", 200)),
                    it.get("client_ip"),
                    float(it.get("execution_time_ms", 0.0)),
                    it.get("request_payload_snippet"),
                    it.get("error_message"),
                )
                for it in items
            ],
        )
        conn.commit()
        return len(items), None
    except Exception as e:
        return 0, e
    finally:
        conn.close()


def flush_audit_queue_immediate() -> int:
    """
    Xả ngay lập tức toàn bộ bản ghi còn trong hàng đợi vào SQLite (đồng bộ).
    Được gọi khi ứng dụng tắt, trong unit tests, hoặc khi cần kiểm tra tức thì.
    """
    global audit_queue

    items: List[Dict[str, Any]] = []
    while not audit_queue.empty():
        try:
            items.append(audit_queue.get_nowait())
        except (asyncio.QueueEmpty, ValueError):
            break

    if not items:
        return 0

    written, err = _flush_batch_to_sqlite_sync(items)
    if err is not None:
        logger.error("Failed to flush audit logs to SQLite immediately: %s", err)
        # Đẩy ra file khẩn cấp nếu là lỗi nghiêm trọng khi tắt máy
        _spill_logs_to_emergency_file(items)
        return 0
    return written


async def log_batch_flusher_task(batch_size: int = 50, interval_seconds: float = 2.0) -> None:
    """
    Tác vụ chạy nền định kỳ (Background Worker) xả log từ hàng đợi vào SQLite.
    Sử dụng asyncio.to_thread để triệt tiêu hoàn toàn nghẽn luồng Event Loop chính.
    Tự động áp dụng Exponential Backoff (1s -> 2s -> 4s -> ... tối đa 10s) khi SQLite bị khóa.
    """
    global _flusher_backoff_seconds, audit_queue

    while True:
        try:
            if not audit_queue.empty():
                items: List[Dict[str, Any]] = []
                while not audit_queue.empty() and len(items) < batch_size:
                    try:
                        items.append(audit_queue.get_nowait())
                    except (asyncio.QueueEmpty, ValueError):
                        break

                if items:
                    written, db_err = await asyncio.to_thread(_flush_batch_to_sqlite_sync, items)
                    if db_err is None:
                        _flusher_backoff_seconds = 0.0
                    else:
                        if isinstance(db_err, sqlite3.OperationalError):
                            logger.warning(
                                "SQLite busy/locked during audit flush. Engaging exponential backoff: %s",
                                db_err,
                            )
                            # Hoàn lại các log chưa ghi vào hàng đợi
                            for it in reversed(items):
                                try:
                                    audit_queue.put_nowait(it)
                                except asyncio.QueueFull:
                                    break

                            _flusher_backoff_seconds = min(
                                (_flusher_backoff_seconds * 2.0 if _flusher_backoff_seconds > 0 else 1.0),
                                10.0,
                            )
                            await asyncio.sleep(_flusher_backoff_seconds)
                            continue
                        else:
                            logger.error("Non-recoverable DB error during audit flush: %s", db_err)
                            _spill_logs_to_emergency_file(items)

            await asyncio.sleep(interval_seconds)

        except asyncio.CancelledError:
            flush_audit_queue_immediate()
            break
        except Exception as e:
            logger.error("Unexpected error in audit flusher task: %s", e)
            await asyncio.sleep(interval_seconds)


class AuditLoggingMiddleware(BaseHTTPMiddleware):
    """
    Starlette HTTP Middleware chặn bắt mọi request/response HTTP
    để trích xuất thông tin kiểm toán và đẩy vào hàng đợi bất đồng bộ.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path

        # 1. Bỏ qua các endpoint probe hoặc static files
        if path in EXCLUDED_AUDIT_PATHS or path.startswith(("/static", "/assets", "/favicon")):
            return await call_next(request)

        start_time = time.perf_counter()

        # 2. Trích xuất danh tính người dùng nếu có Authorization Bearer token
        username: Optional[str] = None
        role_code: Optional[str] = None
        user_id: Optional[str] = None

        auth_header = request.headers.get("Authorization")
        if auth_header:
            parts = auth_header.split(None, 1)
            if len(parts) == 2 and parts[0].lower() == "bearer":
                token = parts[1].strip()
                try:
                    from src.serving.ops_control.auth.jwt_handler import decode_access_token

                    claims = decode_access_token(token)
                    if claims:
                        username = claims.get("sub")
                        roles = claims.get("roles", [])
                        role_code = roles[0] if roles else None
                        user_id = claims.get("uid") or claims.get("user_id")
                except Exception:
                    pass

        # 3. Trích xuất snippet tham số / payload (Bôi đen trước khi cắt ngắn chuỗi)
        snippet: Optional[str] = None
        content_type = request.headers.get("content-type", "")
        transfer_encoding = request.headers.get("transfer-encoding", "").lower()
        if request.method in ("POST", "PUT", "PATCH"):
            raw_cl = request.headers.get("content-length")
            if not content_type.startswith("multipart/") and "chunked" not in transfer_encoding and raw_cl is not None:
                try:
                    content_len = int(raw_cl)
                except ValueError:
                    content_len = -1
                if 0 < content_len <= MAX_AUDIT_BODY_BYTES:
                    try:
                        body_bytes = await request.body()
                        if body_bytes:
                            raw_body = body_bytes[:MAX_AUDIT_BODY_BYTES].decode("utf-8", errors="replace")
                            masked_body = mask_sensitive_payload(raw_body)
                            snippet = masked_body[:1024] if masked_body else None
                    except Exception:
                        pass
        elif request.query_params:
            snippet = mask_sensitive_payload(str(request.query_params))[:512]

        # 4. Trích xuất Client IP với cơ chế kiểm tra Reverse Proxy tin cậy (duyệt phải->trái, xác thực IP)
        remote_ip = request.client.host if request.client else "unknown"
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded and _is_trusted_audit_proxy(remote_ip):
            import ipaddress as _ipaddr
            hops = [h.strip() for h in forwarded.split(",") if h.strip()]
            client_ip = remote_ip
            for hop in reversed(hops):
                try:
                    parsed_hop = _ipaddr.ip_address(hop)
                    norm_hop = str(parsed_hop.ipv4_mapped) if isinstance(parsed_hop, _ipaddr.IPv6Address) and parsed_hop.ipv4_mapped else str(parsed_hop)
                except ValueError:
                    client_ip = remote_ip
                    break
                if not _is_trusted_audit_proxy(norm_hop):
                    client_ip = norm_hop
                    break
        else:
            client_ip = remote_ip

        status_code = 500
        error_msg: Optional[str] = None

        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        except Exception as exc:
            error_msg = mask_sensitive_payload(str(exc))[:512]
            raise exc
        finally:
            exec_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
            try:
                enqueue_audit_log(
                    {
                        "user_id": user_id,
                        "username": username,
                        "role_code": role_code,
                        "endpoint": path,
                        "http_method": request.method,
                        "status_code": status_code,
                        "client_ip": client_ip,
                        "execution_time_ms": exec_time_ms,
                        "request_payload_snippet": snippet,
                        "error_message": error_msg,
                    }
                )
            except Exception as log_err:
                logger.error("Failed to enqueue audit log: %s", log_err)
