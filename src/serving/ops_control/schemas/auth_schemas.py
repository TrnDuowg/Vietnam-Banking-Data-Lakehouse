"""
src/serving/ops_control/schemas/auth_schemas.py
===============================================
Pydantic V2 Schemas for Ops Control Authentication & User Management.
"""

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50, description="Tên đăng nhập")
    password: str = Field(..., min_length=6, max_length=128, description="Mật khẩu tài khoản")


class UserInfo(BaseModel):
    user_id: str
    username: str
    full_name: str
    email: Optional[str] = None
    roles: List[str] = Field(default_factory=list)
    is_active: bool = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int = 480
    user: UserInfo


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=100)
    email: Optional[str] = None
    role_ids: List[str] = Field(default_factory=lambda: ["ROLE_VIEWER"])


class UserStatusUpdateRequest(BaseModel):
    is_active: bool


class UserRoleUpdateRequest(BaseModel):
    role_ids: List[str] = Field(..., min_length=1, description="Danh sách mã vai trò gán cho người dùng")
