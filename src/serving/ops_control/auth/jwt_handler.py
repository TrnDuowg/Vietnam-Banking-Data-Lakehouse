"""
src/serving/ops_control/auth/jwt_handler.py
===========================================
Pure Python standard library implementation of RFC 7519 JSON Web Token (JWT) with HS256.
Enforces Level 3 Ladder of Restraint (Native Platform / Zero External Dependencies).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import secrets
from typing import Any, Dict, Optional

# Secret key configured via environment variable, with ephemeral fallback for dev/test
DEFAULT_DEV_SECRET = "lakehouse-enterprise-ops-jwt-secret-key-32chars-min-dev-2026!!"
_env_secret = os.getenv("OPS_JWT_SECRET_KEY")
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()

if _env_secret == DEFAULT_DEV_SECRET:
    raise RuntimeError(
        "FATAL AN NINH: Không được phép sử dụng DEFAULT_DEV_SECRET làm OPS_JWT_SECRET_KEY."
    )

if ENVIRONMENT == "production":
    if not _env_secret:
        raise RuntimeError(
            "FATAL AN NINH (CRITICAL SECURITY RISK): Đang chạy trên môi trường PRODUCTION nhưng "
            "OPS_JWT_SECRET_KEY chưa được khai báo riêng an toàn. "
            "Từ chối khởi động máy chủ để ngăn chặn rủi ro giả mạo token quản trị."
        )
    JWT_SECRET_KEY = _env_secret
else:
    # In development/testing, use environment variable if provided, or generate cryptographically secure key
    JWT_SECRET_KEY = _env_secret if _env_secret else secrets.token_urlsafe(32)

JWT_ALGORITHM = "HS256"
DEFAULT_EXPIRATION_MINUTES = 480  # 8 hours


def _b64url_encode(data: bytes) -> str:
    """Encode bytes to URL-safe base64 string without trailing padding."""
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _b64url_decode(data_str: str) -> bytes:
    """Decode URL-safe base64 string adding back any missing padding."""
    rem = len(data_str) % 4
    if rem > 0:
        data_str += "=" * (4 - rem)
    return base64.urlsafe_b64decode(data_str.encode("utf-8"))


def create_access_token(
    payload: Dict[str, Any],
    expires_delta_minutes: Optional[int] = None,
    secret_key: Optional[str] = None,
) -> str:
    """
    Create a signed JWT token with HS256 algorithm.
    Automatically attaches `iat` (issued at) and `exp` (expiration timestamp).
    """
    key = (secret_key or JWT_SECRET_KEY).encode("utf-8")
    now = int(time.time())
    exp_minutes = expires_delta_minutes if expires_delta_minutes is not None else DEFAULT_EXPIRATION_MINUTES

    header = {"alg": JWT_ALGORITHM, "typ": "JWT"}
    claims = dict(payload)
    claims.setdefault("iat", now)
    claims.setdefault("exp", now + (exp_minutes * 60))

    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    claims_b64 = _b64url_encode(json.dumps(claims, separators=(",", ":")).encode("utf-8"))

    signing_input = f"{header_b64}.{claims_b64}".encode("utf-8")
    signature = hmac.new(key, signing_input, hashlib.sha256).digest()
    sig_b64 = _b64url_encode(signature)

    return f"{header_b64}.{claims_b64}.{sig_b64}"


def decode_access_token(
    token: str,
    secret_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Decode and verify a signed JWT token.
    Raises ValueError on invalid format, bad signature, or expired token.
    """
    key = (secret_key or JWT_SECRET_KEY).encode("utf-8")
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid JWT token format: expected 3 segments.")

    header_b64, claims_b64, sig_b64 = parts

    # 1. Parse and verify header
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        if header.get("alg") != JWT_ALGORITHM:
            raise ValueError(f"Unsupported algorithm: {header.get('alg')}")
    except Exception as e:
        raise ValueError(f"Malformed JWT header: {e}")

    # 2. Verify Signature in constant time
    signing_input = f"{header_b64}.{claims_b64}".encode("utf-8")
    expected_sig = hmac.new(key, signing_input, hashlib.sha256).digest()
    expected_sig_b64 = _b64url_encode(expected_sig)

    if not hmac.compare_digest(
        sig_b64.encode("utf-8", errors="surrogateescape"),
        expected_sig_b64.encode("utf-8"),
    ):
        raise ValueError("Invalid JWT signature.")

    # 3. Parse claims
    try:
        claims = json.loads(_b64url_decode(claims_b64).decode("utf-8"))
    except Exception as e:
        raise ValueError(f"Malformed JWT payload: {e}")

    # 4. Check expiration
    exp = claims.get("exp")
    if exp is None or isinstance(exp, bool):
        raise ValueError("Invalid JWT token: missing required 'exp' expiration claim.")
    try:
        exp_ts = int(exp)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid JWT token: malformed 'exp' claim.") from exc
    if int(time.time()) > exp_ts:
        raise ValueError("JWT token has expired.")

    return claims
