"""
src/serving/ops_control/auth/crypto.py
======================================
Cryptographic helper using standard library hashlib.
Implements PBKDF2-HMAC-SHA256 with 100,000 iterations and 16-byte salt.
Zero external C dependencies, 100% cross-platform compatible.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from typing import Tuple

PBKDF2_ITERATIONS = 100_000
SALT_BYTES = 16


def generate_salt() -> str:
    """Generate a cryptographically secure random salt hex string (32 chars)."""
    return os.urandom(SALT_BYTES).hex()


def hash_password(password: str, salt: str | None = None) -> Tuple[str, str]:
    """
    Hash a password using PBKDF2-HMAC-SHA256.
    Returns: (password_hash_hex, salt_hex)
    """
    if salt is None:
        salt = generate_salt()

    salt_bytes = bytes.fromhex(salt)
    key = hashlib.pbkdf2_hmac(
        hash_name="sha256",
        password=password.encode("utf-8"),
        salt=salt_bytes,
        iterations=PBKDF2_ITERATIONS,
        dklen=32,
    )
    return key.hex(), salt


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    """
    Verify a plaintext password against a stored hash and salt.
    Uses constant-time comparison to prevent timing attacks.
    Safely handles malformed non-hex salts without throwing exceptions.
    """
    try:
        computed_hash, _ = hash_password(password, salt)
        return hmac.compare_digest(computed_hash, password_hash)
    except (ValueError, TypeError):
        return False
