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

_TRUSTED_PROXY_IPS = {"127.0.0.1", "::1", "localhost", "testclient"}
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


def _extract_rightmost_untrusted_xff(xff: str, trusted_checker) -> str:
    """Walk X-Forwarded-For right-to-left skipping trusted proxies to resist leftmost spoofing."""
    hops = [h.strip() for h in xff.split(",") if h.strip()]
    if not hops:
        return ""
    for hop in reversed(hops):
        if not trusted_checker(hop):
            return hop
    return hops[0]


def get_client_ip(request: Request) -> str:
    """Extract end-user IP behind Cloudflare/Nginx proxy only when peer is a trusted proxy."""
    peer_ip = request.client.host if request.client else ""
    if _is_trusted_proxy(peer_ip):
        cf_ip = request.headers.get("CF-Connecting-IP")
        if cf_ip and cf_ip.strip():
            return cf_ip.strip()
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

_env_api_keys = os.getenv("API_KEYS", os.getenv("API_KEY", "")).strip()
VALID_API_KEYS: Set[str] = set(k.strip() for k in _env_api_keys.split(",") if k.strip())

ADMIN_API_KEY: Optional[str] = os.getenv("ADMIN_API_KEY") or os.getenv("API_KEY")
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
    if not ADMIN_API_KEY or not x_api_key or not hmac.compare_digest(x_api_key, ADMIN_API_KEY):
        raise HTTPException(
            status_code=401,
            detail="Yêu cầu Admin API Key hợp lệ qua header 'X-API-Key' để thực hiện thao tác quản trị cache.",
        )
    return x_api_key
