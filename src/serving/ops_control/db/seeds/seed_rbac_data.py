"""
src/serving/ops_control/db/seeds/seed_rbac_data.py
==================================================
Migration Runner & Seed Data Initializer for RBAC & Audit System.
Initializes 4 canonical roles and 4 seed accounts with PBKDF2 credentials.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Also ensure da2-banking-lakehouse is on sys.path if invoked from outer workspace
LAKEHOUSE_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(LAKEHOUSE_ROOT) not in sys.path:
    sys.path.insert(0, str(LAKEHOUSE_ROOT))

from src.serving.ops_control.auth.crypto import hash_password
from src.serving.ops_control.db.connection import get_sqlite_connection

MIGRATION_SQL_PATH = (
    Path(__file__).resolve().parent.parent
    / "migrations"
    / "001_create_rbac_and_audit_tables.sql"
)

CANONICAL_ROLES = [
    ("ROLE_ADMIN", "Quản trị viên toàn quyền", "Toàn quyền quản trị hệ thống, người dùng và kích hoạt lại pipeline."),
    ("ROLE_DATA_ENGINEER", "Kỹ sư Dữ liệu Nền tảng", "Giám sát pipeline DAG, quản lý DLQ vùng cách ly và kích hoạt chạy lại job."),
    ("ROLE_AUDITOR", "Kiểm toán viên Tuân thủ & An ninh", "Kiểm toán sổ cái log truy cập, đối soát mã băm SHA-256 kho PDF, chỉ đọc."),
    ("ROLE_VIEWER", "Người xem Tổng quan", "Chỉ xem các biểu đồ telemetry tổng quan và từ điển dữ liệu."),
]

def _resolve_seed_password(env_var: str, dev_default: str) -> str:
    val = os.getenv(env_var, "").strip()
    if val:
        return val
    if os.getenv("ENVIRONMENT", "development").strip().lower() == "production":
        raise RuntimeError(
            f"{env_var} must be set when ENVIRONMENT=production; refusing to seed with a default or unknown password."
        )
    return dev_default


CANONICAL_USERS = [
    ("usr_admin_01", "admin", _resolve_seed_password("OPS_SEED_ADMIN_PASSWORD", "LakehouseAdmin@2026"), "Quản Trị Viên Hệ Thống", "admin@lakehouse.local", "ROLE_ADMIN"),
    ("usr_de_01", "dataeng", _resolve_seed_password("OPS_SEED_DATAENG_PASSWORD", "DataEngineer@2026"), "Kỹ Sư Dữ Liệu Trưởng", "dataeng@lakehouse.local", "ROLE_DATA_ENGINEER"),
    ("usr_auditor_01", "auditor", _resolve_seed_password("OPS_SEED_AUDITOR_PASSWORD", "SecurityAuditor@2026"), "Kiểm Toán Viên An Ninh", "auditor@lakehouse.local", "ROLE_AUDITOR"),
    ("usr_viewer_01", "viewer", _resolve_seed_password("OPS_SEED_VIEWER_PASSWORD", "GuestViewer@2026"), "Người Xem Khách", "viewer@lakehouse.local", "ROLE_VIEWER"),
]


def run_migration_and_seed(db_path: Path | None = None) -> None:
    """Run DDL migration and insert initial seed roles and users."""
    conn = get_sqlite_connection(db_path)
    try:
        cursor = conn.cursor()

        # 1. Execute DDL script
        if not MIGRATION_SQL_PATH.exists():
            raise FileNotFoundError(f"Migration file not found at: {MIGRATION_SQL_PATH}")

        sql_script = MIGRATION_SQL_PATH.read_text(encoding="utf-8")
        cursor.executescript(sql_script)

        # 2. Seed Roles
        for role_id, role_name, description in CANONICAL_ROLES:
            cursor.execute(
                """
                INSERT INTO sys_roles (role_id, role_name, description)
                VALUES (?, ?, ?)
                ON CONFLICT(role_id) DO UPDATE SET
                    role_name=excluded.role_name,
                    description=excluded.description;
                """,
                (role_id, role_name, description),
            )

        # 3. Seed Users & Password Hashes
        for user_id, username, raw_pwd, full_name, email, role_id in CANONICAL_USERS:
            pwd_hash, salt = hash_password(raw_pwd)
            cursor.execute(
                """
                INSERT INTO sys_users (user_id, username, password_hash, salt, full_name, email, is_active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(username) DO NOTHING;
                """,
                (user_id, username, pwd_hash, salt, full_name, email),
            )

            # Map user to role
            cursor.execute(
                """
                INSERT INTO sys_user_roles (user_id, role_id)
                VALUES (?, ?)
                ON CONFLICT(user_id, role_id) DO NOTHING;
                """,
                (user_id, role_id),
            )

        conn.commit()
        print(f"SUCCESS: Seeded {len(CANONICAL_ROLES)} roles and {len(CANONICAL_USERS)} users into operational DB.")
    finally:
        conn.close()


if __name__ == "__main__":
    run_migration_and_seed()
