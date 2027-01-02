"""Passwordless HMAC-SHA256 token signer/verifier and PII email helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from enum import Enum
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_EMAIL_REDACT_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class TokenPurpose(str, Enum):
    """Allowed HMAC token scopes for email subscription lifecycle."""

    CONFIRM = "confirm"
    MANAGE = "manage"
    UNSUBSCRIBE = "unsubscribe"


TOKEN_TTL_SECONDS: Dict[TokenPurpose, int] = {
    TokenPurpose.CONFIRM: 24 * 3600,
    TokenPurpose.MANAGE: 7 * 24 * 3600,
    TokenPurpose.UNSUBSCRIBE: 30 * 24 * 3600,
}

_DEV_FALLBACK_WARNED = False


class TokenError(ValueError):
    """Structured token validation failure mapped directly to RFC 7807 HTTP responses."""

    def __init__(self, code: str, message: str, status_code: int = 401):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def sanitize_error_for_log(exc: Exception) -> str:
    """Redact any email addresses embedded in exception strings (e.g. SMTPRecipientsRefused)."""
    raw = f"{type(exc).__name__}: {exc}"
    return _EMAIL_REDACT_RE.sub("[REDACTED_EMAIL]", raw)[:300]


def normalize_email(email: str) -> str:
    """Normalize subscriber email to trimmed lowercase."""
    return (email or "").strip().lower()


def hash_email(email: str) -> str:
    """Return SHA-256 hex digest of normalized email (safe for logs and metrics)."""
    normalized = normalize_email(email)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def canonical_mailbox_hash(email: str) -> str:
    """Return SHA-256 hash of canonical mailbox (strips +tag and Gmail dots) for anti-bombing rate limits."""
    normalized = normalize_email(email)
    if "@" not in normalized:
        return hash_email(normalized)
    local, domain = normalized.split("@", 1)
    if "+" in local:
        local = local.split("+", 1)[0]
    if domain in ("gmail.com", "googlemail.com"):
        local = local.replace(".", "")
        domain = "gmail.com"
    canonical = f"{local}@{domain}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def mask_email(email: str) -> str:
    """Mask subscriber email for API responses (e.g. 'alice@gmail.com' -> 'a***@gmail.com')."""
    normalized = normalize_email(email)
    if "@" not in normalized:
        return "***"
    local, domain = normalized.split("@", 1)
    if len(local) <= 1:
        return f"*@{domain}"
    return f"{local[0]}***@{domain}"


def is_production_environment() -> bool:
    for env_name in ("ENVIRONMENT", "APP_ENV", "DA2_ENV"):
        if os.getenv(env_name, "").strip().lower() in ("production", "prod"):
            return True
    return False


def get_hmac_secret() -> bytes:
    """Load ALERTS_HMAC_SECRET with strict fail-closed enforcement in production."""
    global _DEV_FALLBACK_WARNED
    raw = (os.getenv("ALERTS_HMAC_SECRET") or "").strip()
    if raw:
        raw_bytes = raw.encode("utf-8")
        if len(raw_bytes) < 32:
            raise RuntimeError("ALERTS_HMAC_SECRET must be at least 32 bytes.")
        return raw_bytes

    if is_production_environment():
        raise RuntimeError(
            "ALERTS_HMAC_SECRET is required (>= 32 bytes) when ENVIRONMENT/APP_ENV/DA2_ENV=production."
        )

    if not _DEV_FALLBACK_WARNED:
        logger.warning("ALERTS_HMAC_SECRET not set; using non-production local development HMAC key.")
        _DEV_FALLBACK_WARNED = True
    return hashlib.sha256(b"da2-local-dev-only-alerts-hmac-key").digest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def create_signed_token(
    subscription_id: str,
    purpose: TokenPurpose,
    token_version: int,
    *,
    secret: Optional[bytes] = None,
    ttl_seconds: Optional[int] = None,
    now_ts: Optional[int] = None,
) -> str:
    """Create URL-safe HMAC-SHA256 signed token without external JWT dependencies."""
    key = secret if secret is not None else get_hmac_secret()
    issued_at = int(time.time()) if now_ts is None else int(now_ts)
    ttl = TOKEN_TTL_SECONDS[purpose] if ttl_seconds is None else int(ttl_seconds)
    payload = {
        "sid": str(subscription_id),
        "p": purpose.value,
        "v": int(token_version),
        "exp": issued_at + ttl,
    }
    encoded_payload = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(key, encoded_payload.encode("ascii"), hashlib.sha256).digest()
    encoded_sig = _b64url_encode(signature)
    return f"{encoded_payload}.{encoded_sig}"


def verify_signed_token(
    token: str,
    *,
    expected_purpose: Optional[TokenPurpose] = None,
    allowed_purposes: Optional[tuple[TokenPurpose, ...]] = None,
    secret: Optional[bytes] = None,
    now_ts: Optional[int] = None,
) -> Dict[str, Any]:
    """Verify signature, expiration, and purpose of a signed alerts token."""
    raw = (token or "").strip()
    if "." not in raw:
        raise TokenError("TOKEN_INVALID", "Liên kết xác thực không hợp lệ.", status_code=401)

    parts = raw.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise TokenError("TOKEN_INVALID", "Liên kết xác thực không đúng định dạng.", status_code=401)

    encoded_payload, encoded_sig = parts
    try:
        payload_bytes = encoded_payload.encode("ascii")
        sig_bytes = encoded_sig.encode("ascii")
    except UnicodeEncodeError as exc:
        raise TokenError("TOKEN_INVALID", "Liên kết xác thực chứa ký tự không hợp lệ.", status_code=401) from exc

    key = secret if secret is not None else get_hmac_secret()
    expected_sig_bytes = _b64url_encode(
        hmac.new(key, payload_bytes, hashlib.sha256).digest()
    ).encode("ascii")
    if not hmac.compare_digest(sig_bytes, expected_sig_bytes):
        raise TokenError("TOKEN_INVALID", "Chữ ký liên kết xác thực không hợp lệ.", status_code=401)

    try:
        payload = json.loads(_b64url_decode(encoded_payload).decode("utf-8"))
    except Exception as exc:
        raise TokenError("TOKEN_INVALID", "Không thể giải mã nội dung liên kết.", status_code=401) from exc

    if not isinstance(payload, dict) or not all(k in payload for k in ("sid", "p", "v", "exp")):
        raise TokenError("TOKEN_INVALID", "Thiếu thông tin bắt buộc trong liên kết.", status_code=401)

    current_ts = int(time.time()) if now_ts is None else int(now_ts)
    try:
        exp_ts = int(payload["exp"])
    except (TypeError, ValueError) as exc:
        raise TokenError("TOKEN_INVALID", "Thời hạn liên kết không hợp lệ.", status_code=401) from exc

    if exp_ts < current_ts:
        raise TokenError(
            "TOKEN_EXPIRED",
            "Liên kết xác thực đã hết hạn. Vui lòng đăng ký lại để nhận liên kết mới.",
            status_code=410,
        )

    purpose_val = str(payload["p"])
    if expected_purpose is not None and purpose_val != expected_purpose.value:
        raise TokenError(
            "TOKEN_PURPOSE_MISMATCH",
            "Liên kết này không khớp với thao tác bạn đang thực hiện.",
            status_code=400,
        )
    if allowed_purposes is not None and purpose_val not in {p.value for p in allowed_purposes}:
        raise TokenError(
            "TOKEN_PURPOSE_MISMATCH",
            "Liên kết này không được phép dùng cho thao tác hiện tại.",
            status_code=400,
        )

    return payload
