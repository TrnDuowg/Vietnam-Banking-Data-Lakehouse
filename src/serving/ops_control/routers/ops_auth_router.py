"""
src/serving/ops_control/routers/ops_auth_router.py
==================================================
FastAPI REST Router for Ops Control Authentication & User RBAC Management.
Endpoints: /api/ops/auth/* and /api/ops/users/*
"""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status

from src.serving.routers.dependencies import limiter

from src.serving.ops_control.auth.crypto import hash_password, verify_password
from src.serving.ops_control.auth.dependencies import (
    evict_user_cache,
    get_current_active_user,
    require_roles,
)
from src.serving.ops_control.auth.jwt_handler import create_access_token
from src.serving.ops_control.db.connection import get_sqlite_connection
from src.serving.ops_control.schemas.auth_schemas import (
    LoginRequest,
    TokenResponse,
    UserCreateRequest,
    UserInfo,
    UserRoleUpdateRequest,
    UserStatusUpdateRequest,
)

auth_router = APIRouter(tags=["Ops Security & Auth"])
users_router = APIRouter(tags=["Ops User Management"])


# ==============================================================================
# AUTHENTICATION ENDPOINTS (/api/ops/auth/*)
# ==============================================================================

@auth_router.post("/login", response_model=TokenResponse, summary="Đăng nhập Ops Console cấp JWT Bearer Token")
@limiter.limit("5/minute")
def login(request: Request, req: LoginRequest) -> TokenResponse:
    """Xác thực người dùng bằng username và password, trả về JWT Access Token nếu hợp lệ."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT user_id, username, password_hash, salt, full_name, email, is_active
            FROM sys_users
            WHERE username = ?;
            """,
            (req.username,),
        )
        row = cursor.fetchone()
        if not row:
            # Constant-time dummy PBKDF2 check to prevent username enumeration
            verify_password(req.password, "0" * 64, "0" * 32)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tài khoản hoặc mật khẩu không chính xác.",
            )

        user_id, username, pwd_hash, salt, full_name, email, is_active = row

        if not verify_password(req.password, pwd_hash, salt) or not is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Tài khoản hoặc mật khẩu không chính xác.",
            )

        # Lấy danh sách roles của user
        cursor.execute("SELECT role_id FROM sys_user_roles WHERE user_id = ?;", (user_id,))
        roles = [r[0] for r in cursor.fetchall()]

        user_info = UserInfo(
            user_id=user_id,
            username=username,
            full_name=full_name,
            email=email,
            roles=roles,
            is_active=bool(is_active),
        )

        # Phát sinh token JWT HS256
        token_payload = {
            "sub": username,
            "uid": user_id,
            "user_id": user_id,
            "roles": roles,
        }
        access_token = create_access_token(token_payload)

        return TokenResponse(
            access_token=access_token,
            token_type="bearer",
            expires_in_minutes=480,
            user=user_info,
        )
    finally:
        conn.close()


@auth_router.get("/me", response_model=UserInfo, summary="Lấy thông tin người dùng hiện tại đang đăng nhập")
def get_current_user_profile(
    current_user: UserInfo = Depends(get_current_active_user),
) -> UserInfo:
    """Trả về thông tin hồ sơ và danh sách quyền của người dùng dựa trên JWT Token."""
    return current_user


# ==============================================================================
# USER MANAGEMENT ENDPOINTS (/api/ops/users/*) - CHỈ DÀNH CHO ROLE_ADMIN
# ==============================================================================

@users_router.get("", response_model=List[UserInfo], summary="[ROLE_ADMIN] Liệt kê toàn bộ người dùng và vai trò")
def list_users(
    admin: UserInfo = Depends(require_roles(["ROLE_ADMIN"])),
) -> List[UserInfo]:
    """Chỉ Quản trị viên toàn quyền (ROLE_ADMIN) được phép xem danh sách người dùng và vai trò."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT user_id, username, full_name, email, is_active
            FROM sys_users
            ORDER BY created_at ASC;
            """
        )
        user_rows = cursor.fetchall()

        users_list: List[UserInfo] = []
        for user_id, username, full_name, email, is_active in user_rows:
            cursor.execute("SELECT role_id FROM sys_user_roles WHERE user_id = ?;", (user_id,))
            roles = [r[0] for r in cursor.fetchall()]

            users_list.append(
                UserInfo(
                    user_id=user_id,
                    username=username,
                    full_name=full_name,
                    email=email,
                    roles=roles,
                    is_active=bool(is_active),
                )
            )
        return users_list
    finally:
        conn.close()


@users_router.post("", response_model=UserInfo, summary="[ROLE_ADMIN] Tạo mới người dùng và gán vai trò ban đầu")
def create_user(
    req: UserCreateRequest,
    admin: UserInfo = Depends(require_roles(["ROLE_ADMIN"])),
) -> UserInfo:
    """Tạo mới tài khoản người dùng với mật khẩu băm PBKDF2 và gán vai trò."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()

        # Kiểm tra username đã tồn tại chưa
        cursor.execute("SELECT user_id FROM sys_users WHERE username = ?;", (req.username,))
        if cursor.fetchone():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Tên người dùng '{req.username}' đã tồn tại trên hệ thống.",
            )

        # Kiểm tra tính hợp lệ của các role_ids
        for r_id in req.role_ids:
            cursor.execute("SELECT role_id FROM sys_roles WHERE role_id = ?;", (r_id,))
            if not cursor.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Mã vai trò '{r_id}' không tồn tại trong danh mục sys_roles.",
                )

        new_user_id = f"usr_{uuid.uuid4().hex[:8]}"
        pwd_hash, salt = hash_password(req.password)

        cursor.execute(
            """
            INSERT INTO sys_users (user_id, username, password_hash, salt, full_name, email, is_active)
            VALUES (?, ?, ?, ?, ?, ?, 1);
            """,
            (new_user_id, req.username, pwd_hash, salt, req.full_name, req.email),
        )

        for r_id in req.role_ids:
            cursor.execute(
                """
                INSERT INTO sys_user_roles (user_id, role_id)
                VALUES (?, ?);
                """,
                (new_user_id, r_id),
            )

        conn.commit()

        return UserInfo(
            user_id=new_user_id,
            username=req.username,
            full_name=req.full_name,
            email=req.email,
            roles=req.role_ids,
            is_active=True,
        )
    finally:
        conn.close()


@users_router.put("/{user_id}/status", summary="[ROLE_ADMIN] Khóa hoặc mở khóa tài khoản người dùng")
def update_user_status(
    user_id: str,
    req: UserStatusUpdateRequest,
    admin: UserInfo = Depends(require_roles(["ROLE_ADMIN"])),
):
    """Khóa/Mở khóa tài khoản người dùng và ngay lập tức xóa cache để tước quyền thời gian thực."""
    if user_id == admin.user_id and not req.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể tự khóa tài khoản quản trị của chính mình.",
        )

    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM sys_users WHERE user_id = ?;", (user_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Không tìm thấy người dùng có ID '{user_id}'.",
            )
        username = row[0]

        cursor.execute(
            "UPDATE sys_users SET is_active = ? WHERE user_id = ?;",
            (1 if req.is_active else 0, user_id),
        )
        conn.commit()

        # Thu hồi cache tức thì
        evict_user_cache(username)

        return {
            "message": "Cập nhật trạng thái người dùng thành công.",
            "user_id": user_id,
            "username": username,
            "is_active": req.is_active,
        }
    finally:
        conn.close()


@users_router.put("/{user_id}/roles", summary="[ROLE_ADMIN] Thay thế toàn bộ vai trò của người dùng")
def update_user_roles(
    user_id: str,
    req: UserRoleUpdateRequest,
    admin: UserInfo = Depends(require_roles(["ROLE_ADMIN"])),
):
    """
    Thay thế toàn bộ danh sách vai trò của người dùng.
    Thực hiện xóa vai trò cũ và gán vai trò mới trong duy nhất một transaction nguyên tử (Atomic).
    """
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM sys_users WHERE user_id = ?;", (user_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Không tìm thấy người dùng có ID '{user_id}'.",
            )
        username = row[0]

        # Kiểm tra tính hợp lệ của các role_ids
        for r_id in req.role_ids:
            cursor.execute("SELECT role_id FROM sys_roles WHERE role_id = ?;", (r_id,))
            if not cursor.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Mã vai trò '{r_id}' không tồn tại trong danh mục sys_roles.",
                )

        # Ràng buộc an ninh: Chặn Admin tự tước quyền ROLE_ADMIN của chính mình
        if user_id == admin.user_id and "ROLE_ADMIN" not in req.role_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Không thể tự tước quyền Quản trị viên (ROLE_ADMIN) của chính mình.",
            )

        # Ràng buộc an ninh: Chặn hạ quyền Quản trị viên duy nhất còn lại
        cursor.execute(
            """
            SELECT COUNT(DISTINCT u.user_id)
            FROM sys_users u
            JOIN sys_user_roles r ON u.user_id = r.user_id
            WHERE r.role_id = 'ROLE_ADMIN' AND u.is_active = 1 AND u.user_id != ?;
            """,
            (user_id,),
        )
        remaining_admins = cursor.fetchone()[0]
        if "ROLE_ADMIN" not in req.role_ids and remaining_admins == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Từ chối thao tác: Hệ thống bắt buộc phải duy trì ít nhất 01 Quản trị viên đang kích hoạt.",
            )

        # 1. Xóa toàn bộ mapping cũ của người dùng này
        cursor.execute("DELETE FROM sys_user_roles WHERE user_id = ?;", (user_id,))

        # 2. Gán toàn bộ vai trò mới
        for r_id in req.role_ids:
            cursor.execute(
                "INSERT INTO sys_user_roles (user_id, role_id) VALUES (?, ?);",
                (user_id, r_id),
            )

        conn.commit()

        # Thu hồi cache tức thì
        evict_user_cache(username)

        return {
            "message": "Cập nhật vai trò người dùng thành công.",
            "user_id": user_id,
            "username": username,
            "roles": req.role_ids,
        }
    finally:
        conn.close()
