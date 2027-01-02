"""Shared Dependencies and Authentication Guardrails for Serving Routers."""


import hmac
import ipaddress
import logging
import os
import re
import secrets
from typing import Optional, Set
from fastapi import Request, Header, HTTPException
from slowapi import Limiter
from slowapi.util import get_remote_address

logger = logging.getLogger("lakehouse.dependencies")

_IS_PROD_ENV = any(
    os.getenv(k, "").strip().lower() in ("production", "prod")
    for k in ("ENVIRONMENT", "APP_ENV", "DA2_ENV")
)
_TRUST_CLOUDFLARE_HEADERS = os.getenv("TRUST_CLOUDFLARE_HEADERS", "false").strip().lower() in ("true", "1", "yes")
_TRUSTED_PROXY_IPS = {"127.0.0.1", "::1", "localhost"} if _IS_PROD_ENV else {"127.0.0.1", "::1", "localhost", "testclient"}
_TRUSTED_PROXY_NETS = []
for _entry in os.getenv("TRUSTED_PROXIES", "").split(","):
    _clean = _entry.strip()
    if not _clean:
        continue
    if "/" in _clean:
        try:
            _TRUSTED_PROXY_NETS.append(ipaddress.ip_network(_clean, strict=False))
        except ValueError:
            _TRUSTED_PROXY_IPS.add(_clean)
    else:
        _TRUSTED_PROXY_IPS.add(_clean)


def _is_trusted_proxy(peer_ip: str) -> bool:
    if peer_ip in _TRUSTED_PROXY_IPS:
        return True
    try:
        addr = ipaddress.ip_address(peer_ip)
        return any(addr in net for net in _TRUSTED_PROXY_NETS)
    except ValueError:
        return False


def _normalize_ip_literal(value: str) -> Optional[str]:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return str(ip)


def _extract_rightmost_untrusted_xff(xff: str, trusted_checker) -> str:
    """Walk X-Forwarded-For right-to-left skipping trusted proxies to resist leftmost spoofing."""
    hops = [h.strip() for h in xff.split(",") if h.strip()]
    if not hops:
        return ""
    for hop in reversed(hops):
        normalized = _normalize_ip_literal(hop)
        if normalized is None:
            return ""
        if not trusted_checker(normalized):
            return normalized
    return ""


def get_client_ip(request: Request) -> str:
    """Extract end-user IP behind Cloudflare/Nginx proxy only when peer is a trusted proxy."""
    peer_ip = request.client.host if request.client else ""
    if _is_trusted_proxy(peer_ip):
        if _TRUST_CLOUDFLARE_HEADERS:
            cf_ip = request.headers.get("CF-Connecting-IP")
            if cf_ip:
                normalized_cf = _normalize_ip_literal(cf_ip)
                if normalized_cf:
                    return normalized_cf
        xff = request.headers.get("X-Forwarded-For")
        if xff and xff.strip():
            resolved = _extract_rightmost_untrusted_xff(xff, _is_trusted_proxy)
            if resolved:
                return resolved
    return get_remote_address(request)


RATE_LIMIT_DEFAULT = os.getenv("RATE_LIMIT_DEFAULT", "120/minute")
RATE_LIMIT_HEAVY_QUERY = os.getenv("RATE_LIMIT_HEAVY_QUERY", "30/minute")
RATE_LIMIT_EXPORT = os.getenv("RATE_LIMIT_EXPORT", "15/minute")
RATE_LIMIT_COMPUTE = os.getenv("RATE_LIMIT_COMPUTE", "10/minute")

limiter = Limiter(key_func=get_client_ip, default_limits=[RATE_LIMIT_DEFAULT])

VALID_TICKER_REGEX = re.compile(r"^[A-Z0-9]{3,10}$")

BIG4_SYMBOLS = ["VCB", "BID", "CTG"]
TOP_PRIVATE_SYMBOLS = ["TCB", "MBB", "VPB", "ACB", "HDB", "SHB", "STB", "LPB", "VIB", "MSB"]

REQUIRE_API_KEY = os.getenv("REQUIRE_API_KEY", "false").lower() in ("true", "1", "yes")

_env_api_keys = (os.getenv("API_KEYS") or os.getenv("API_KEY") or "").strip()
VALID_API_KEYS: Set[str] = set(k.strip() for k in _env_api_keys.split(",") if k.strip())

# Do NOT fall back ADMIN_API_KEY to regular API_KEY so regular and admin scopes stay strictly separated.
ADMIN_API_KEY: Optional[str] = (os.getenv("ADMIN_API_KEY") or "").strip() or None
if not ADMIN_API_KEY:
    if REQUIRE_API_KEY:
        ADMIN_API_KEY = secrets.token_urlsafe(32)
        logger.warning(
            "REQUIRE_API_KEY is enabled but ADMIN_API_KEY was not set! Generated ephemeral admin key (redacted)."
        )
    else:
        ADMIN_API_KEY = secrets.token_urlsafe(24)


def verify_admin_key(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
) -> str:
    """Xác thực quyền Admin API Key cho các endpoint quản trị/làm sạch cache."""
    provided = x_api_key.encode("utf-8", errors="surrogateescape") if x_api_key else b""
    expected = ADMIN_API_KEY.encode("utf-8") if ADMIN_API_KEY else b""
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=401,
            detail="Yêu cầu Admin API Key hợp lệ qua header 'X-API-Key' để thực hiện thao tác quản trị cache.",
        )
    return x_api_key
