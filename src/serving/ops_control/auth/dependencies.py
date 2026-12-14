"""
src/serving/ops_control/auth/dependencies.py
============================================
FastAPI Security Dependencies with Dynamic Database Verification & In-Memory TTL Cache.
Enforces real-time account revocation (Stale JWT Protection) with zero database thrashing.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

from fastapi import Depends, Header, HTTPException, status

from src.serving.ops_control.auth.jwt_handler import decode_access_token
from src.serving.ops_control.db.connection import get_sqlite_connection
from src.serving.ops_control.schemas.auth_schemas import UserInfo

CACHE_TTL_SECONDS = 10.0

# Thread-safe in-memory cache: username -> (UserInfo, expire_timestamp)
_user_cache_lock = threading.Lock()
_user_cache: Dict[str, Tuple[UserInfo, float]] = {}
_user_cache_epoch: Dict[str, int] = {}


def evict_user_cache(username: str) -> None:
    """Proactively evict a user from TTL cache when status or roles are mutated."""
    with _user_cache_lock:
        _user_cache.pop(username, None)
        _user_cache_epoch[username] = _user_cache_epoch.get(username, 0) + 1


def clear_all_user_cache() -> None:
    """Clear all entries from in-memory cache."""
    with _user_cache_lock:
        _user_cache.clear()
        for uname in list(_user_cache_epoch.keys()):
            _user_cache_epoch[uname] = _user_cache_epoch.get(uname, 0) + 1


def get_current_user_claims(
    authorization: Optional[str] = Header(None, description="Bearer JWT token"),
) -> Dict[str, any]:
    """Extract and cryptographically verify the JWT bearer token from the Authorization header."""
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yêu cầu xác thực: Thiếu header Authorization: Bearer <token>",
            headers={"WWW-Authenticate": "Bearer"},
        )

    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Định dạng token không hợp lệ: Yêu cầu 'Bearer <token>'",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = parts[1]
    try:
        claims = decode_access_token(token)
        return claims
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token không hợp lệ hoặc đã hết hạn: {e}",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_current_active_user(
    claims: Dict[str, any] = Depends(get_current_user_claims),
) -> UserInfo:
    """
    Resolve the current user context with dynamic database status verification.
    Uses in-memory TTL Cache (10s) to eliminate 99% of SQLite read load while guaranteeing
    that deactivated accounts are blocked with 403 Forbidden.
    """
    username = claims.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token không chứa định danh người dùng (sub).",
        )

    now = time.time()

    # 1. Fast-path: Check in-memory TTL cache
    with _user_cache_lock:
        epoch_before = _user_cache_epoch.get(username, 0)
        cached = _user_cache.get(username)
        if cached:
            user_info, expire_at = cached
            if now < expire_at:
                if not user_info.is_active:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Tài khoản đã bị khóa hoặc không có quyền truy cập.",
                    )
                return user_info
            else:
                _user_cache.pop(username, None)

    # 2. Slow-path: Query SQLite operational state
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT user_id, username, full_name, email, is_active
            FROM sys_users
            WHERE username = ?;
            """,
            (username,),
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản không tồn tại trên hệ thống.",
            )

        user_id, uname, full_name, email, is_active = row
        if not is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản đã bị khóa hoặc ngừng kích hoạt bởi Quản trị viên.",
            )

        # Query user roles
        cursor.execute(
            """
            SELECT role_id FROM sys_user_roles WHERE user_id = ?;
            """,
            (user_id,),
        )
        roles = [r[0] for r in cursor.fetchall()]

        user_info = UserInfo(
            user_id=user_id,
            username=uname,
            full_name=full_name,
            email=email,
            roles=roles,
            is_active=bool(is_active),
        )

        # Update TTL cache only if no concurrent eviction bumped the user's epoch
        with _user_cache_lock:
            if _user_cache_epoch.get(username, 0) == epoch_before:
                _user_cache[username] = (user_info, now + CACHE_TTL_SECONDS)

        return user_info
    finally:
        conn.close()


def require_roles(allowed_roles: List[str]) -> Callable[[UserInfo], UserInfo]:
    """Dependency factory enforcing that the authenticated user possesses at least one authorized role."""
    def _role_checker(current_user: UserInfo = Depends(get_current_active_user)) -> UserInfo:
        user_roles_set = set(current_user.roles)
        allowed_roles_set = set(allowed_roles)

        if not user_roles_set.intersection(allowed_roles_set):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Quyền hạn không đủ. Yêu cầu một trong các vai trò: {allowed_roles}",
            )
        return current_user

    return _role_checker
