"""
tests/unit/test_ops_auth.py
===========================
Anti-Gaming TDD Suite for Task 2.2:
FastAPI Ops Router & JWT Authentication Engine with Dynamic Check & TTL Cache.
"""

import pytest
from fastapi.testclient import TestClient

from src.serving.api import app
from src.serving.ops_control.db.connection import get_sqlite_connection
from src.serving.ops_control.auth.dependencies import evict_user_cache

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    app.state.limiter._storage.reset()
    yield
    app.state.limiter._storage.reset()


def test_login_success():
    """Verify that valid admin credentials return 200, access_token, and user info."""
    response = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
    data = response.json()
    assert "access_token" in data
    assert data["token_type"].lower() == "bearer"
    assert "user" in data
    assert data["user"]["username"] == "admin"
    assert "ROLE_ADMIN" in data["user"]["roles"]


def test_login_invalid_credentials():
    """Verify that wrong password returns 401 Unauthorized."""
    response = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "WrongPassword@999"},
    )
    assert response.status_code == 401
    assert "detail" in response.json()


def test_me_endpoint_authenticated():
    """Verify that /api/ops/auth/me returns current user info when valid token is supplied."""
    login_resp = client.post(
        "/api/ops/auth/login",
        json={"username": "dataeng", "password": "DataEngineer@2026"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    me_resp = client.get(
        "/api/ops/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["username"] == "dataeng"
    assert "ROLE_DATA_ENGINEER" in me_data["roles"]


def test_me_endpoint_unauthorized():
    """Verify that /api/ops/auth/me returns 401 if token is missing or malformed."""
    resp_no_token = client.get("/api/ops/auth/me")
    assert resp_no_token.status_code == 401

    resp_bad_token = client.get(
        "/api/ops/auth/me",
        headers={"Authorization": "Bearer invalid_garbage_token_123"},
    )
    assert resp_bad_token.status_code in (401, 403)


def test_dynamic_is_active_revocation():
    """Verify that deactivating a user immediately blocks subsequent requests with 403."""
    # 1. Login to obtain valid token
    login_resp = client.post(
        "/api/ops/auth/login",
        json={"username": "viewer", "password": "GuestViewer@2026"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    # 2. Deactivate viewer in database directly
    conn = get_sqlite_connection()
    try:
        conn.execute("UPDATE sys_users SET is_active = 0 WHERE username = 'viewer';")
        conn.commit()
    finally:
        conn.close()

    # Evict cache to simulate proactive eviction
    evict_user_cache("viewer")

    # 3. Request /me with old token - must be rejected with 403 Forbidden!
    try:
        resp = client.get(
            "/api/ops/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 403, f"Expected 403 for inactive user, got {resp.status_code}"
    finally:
        # Re-activate viewer for other tests
        conn = get_sqlite_connection()
        conn.execute("UPDATE sys_users SET is_active = 1 WHERE username = 'viewer';")
        conn.commit()
        conn.close()
        evict_user_cache("viewer")


def test_admin_rbac_guard_on_users_list():
    """Verify that only ROLE_ADMIN can access /api/ops/users, while ROLE_AUDITOR is blocked."""
    # 1. Login as Admin
    admin_login = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    admin_token = admin_login.json()["access_token"]

    # 2. Login as Auditor
    auditor_login = client.post(
        "/api/ops/auth/login",
        json={"username": "auditor", "password": "SecurityAuditor@2026"},
    )
    auditor_token = auditor_login.json()["access_token"]

    # Admin access -> 200 OK
    admin_resp = client.get(
        "/api/ops/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_resp.status_code == 200
    users_list = admin_resp.json()
    assert isinstance(users_list, list)
    assert len(users_list) >= 4

    # Auditor access -> 403 Forbidden
    auditor_resp = client.get(
        "/api/ops/users",
        headers={"Authorization": f"Bearer {auditor_token}"},
    )
    assert auditor_resp.status_code == 403


def test_user_role_update_replaces_old_roles_cleanly():
    """Verify that updating user roles deletes old mappings and applies new ones in a single transaction."""
    admin_login = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    admin_token = admin_login.json()["access_token"]

    # Update viewer's role to ROLE_DATA_ENGINEER
    resp = client.put(
        "/api/ops/users/usr_viewer_01/roles",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"role_ids": ["ROLE_DATA_ENGINEER"]},
    )
    assert resp.status_code == 200

    # Verify directly in SQLite that old role ROLE_VIEWER is gone and only ROLE_DATA_ENGINEER exists
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT role_id FROM sys_user_roles WHERE user_id = 'usr_viewer_01';")
        roles = [r[0] for r in cursor.fetchall()]
        assert roles == ["ROLE_DATA_ENGINEER"], f"Expected clean replacement, got {roles}"
    finally:
        # Restore role back to ROLE_VIEWER
        conn.execute("DELETE FROM sys_user_roles WHERE user_id = 'usr_viewer_01';")
        conn.execute("INSERT INTO sys_user_roles (user_id, role_id) VALUES ('usr_viewer_01', 'ROLE_VIEWER');")
        conn.commit()
        conn.close()
        evict_user_cache("viewer")


def test_admin_cannot_self_deactivate():
    """Verify that an admin cannot deactivate their own account."""
    admin_login = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    admin_token = admin_login.json()["access_token"]
    admin_uid = admin_login.json()["user"]["user_id"]

    resp = client.put(
        f"/api/ops/users/{admin_uid}/status",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"is_active": False},
    )
    assert resp.status_code == 400
    assert "Không thể tự khóa tài khoản" in resp.json()["detail"]


def test_login_inactive_user_rejected():
    """Verify that an inactive account cannot log in even with correct password."""
    conn = get_sqlite_connection()
    try:
        conn.execute("UPDATE sys_users SET is_active = 0 WHERE username = 'viewer';")
        conn.commit()
    finally:
        conn.close()
    evict_user_cache("viewer")

    try:
        resp = client.post(
            "/api/ops/auth/login",
            json={"username": "viewer", "password": "GuestViewer@2026"},
        )
        assert resp.status_code == 401
        assert "không chính xác" in resp.json()["detail"].lower()
    finally:
        conn = get_sqlite_connection()
        conn.execute("UPDATE sys_users SET is_active = 1 WHERE username = 'viewer';")
        conn.commit()
        conn.close()
        evict_user_cache("viewer")


def test_jwt_expired_token_rejected():
    """Verify that an expired JWT token is rejected with HTTP 401."""
    from src.serving.ops_control.auth.jwt_handler import create_access_token

    expired_token = create_access_token(
        payload={"sub": "admin", "uid": "usr_admin_01", "roles": ["ROLE_ADMIN"]},
        expires_delta_minutes=-5,  # Expired 5 minutes ago
    )

    resp = client.get(
        "/api/ops/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert resp.status_code == 401
    assert "hết hạn" in resp.json()["detail"]


def test_jwt_forged_signature_rejected():
    """Verify that a token with tampered signature is rejected with HTTP 401."""
    admin_login = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    valid_token = admin_login.json()["access_token"]
    parts = valid_token.split(".")
    # Tamper with the signature portion
    tampered_sig = parts[2][:-2] + ("aa" if parts[2][-2:] != "aa" else "bb")
    forged_token = f"{parts[0]}.{parts[1]}.{tampered_sig}"

    resp = client.get(
        "/api/ops/auth/me",
        headers={"Authorization": f"Bearer {forged_token}"},
    )
    assert resp.status_code == 401
    assert "chữ ký" in resp.json()["detail"].lower() or "hợp lệ" in resp.json()["detail"].lower()


def test_malformed_authorization_headers():
    """Verify that non-Bearer or invalid token formats return HTTP 401."""
    # Non-bearer scheme
    resp_basic = client.get(
        "/api/ops/auth/me",
        headers={"Authorization": "Basic YWRtaW46cGFzc3dvcmQ="},
    )
    assert resp_basic.status_code == 401

    # Malformed token (missing parts)
    resp_bad = client.get(
        "/api/ops/auth/me",
        headers={"Authorization": "Bearer not_a_real_jwt_token"},
    )
    assert resp_bad.status_code == 401


def test_admin_cannot_demote_self_or_last_admin():
    """Verify that an admin cannot remove ROLE_ADMIN from their own account."""
    admin_login = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "LakehouseAdmin@2026"},
    )
    admin_token = admin_login.json()["access_token"]
    admin_uid = admin_login.json()["user"]["user_id"]

    resp = client.put(
        f"/api/ops/users/{admin_uid}/roles",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"role_ids": ["ROLE_VIEWER"]},
    )
    assert resp.status_code == 400
    assert "Không thể tự tước quyền Quản trị viên" in resp.json()["detail"]
