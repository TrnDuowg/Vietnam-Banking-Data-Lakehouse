"""
tests/unit/test_rbac_schema.py
==============================
Anti-Gaming TDD Test Suite for Task 2.1:
Physical RBAC Schema, Seed Data, Foreign Key Enforcement & Password Hashing.
"""

import sqlite3
import pytest
from pathlib import Path

from config.paths import SQLITE_OPERATIONAL_PATH
from src.foundation.catalog_manager import get_sqlite_connection


def test_sqlite_connection_pragmas():
    """Verify that get_sqlite_connection enforces WAL, busy_timeout=10000, and foreign_keys=ON."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode;")
        journal_mode = cursor.fetchone()[0]
        assert journal_mode.lower() == "wal", f"Expected WAL mode, got {journal_mode}"

        cursor.execute("PRAGMA busy_timeout;")
        busy_timeout = cursor.fetchone()[0]
        assert busy_timeout >= 10000, f"Expected busy_timeout >= 10000, got {busy_timeout}"

        cursor.execute("PRAGMA foreign_keys;")
        foreign_keys = cursor.fetchone()[0]
        assert foreign_keys == 1, f"Expected foreign_keys=1 (ON), got {foreign_keys}"
    finally:
        conn.close()


def test_rbac_tables_exist():
    """Verify that all 4 physical security tables exist in banking_database.sqlite."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = {r[0] for r in cursor.fetchall()}
        
        required_tables = {"sys_roles", "sys_users", "sys_user_roles", "sys_access_logs"}
        missing = required_tables - tables
        assert not missing, f"Missing required security tables: {missing}"
    finally:
        conn.close()


def test_seed_roles_exist():
    """Verify that the 4 canonical enterprise roles exist in sys_roles."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT role_id, role_name FROM sys_roles ORDER BY role_id;")
        roles = {r[0]: r[1] for r in cursor.fetchall()}

        expected_roles = {
            "ROLE_ADMIN",
            "ROLE_DATA_ENGINEER",
            "ROLE_AUDITOR",
            "ROLE_VIEWER",
        }
        assert expected_roles.issubset(roles.keys()), f"Missing roles: {expected_roles - set(roles.keys())}"
    finally:
        conn.close()


def test_seed_users_and_credentials():
    """Verify that 4 seed users exist, are active, and have valid PBKDF2 credentials."""
    from src.serving.ops_control.auth.crypto import verify_password

    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT username, password_hash, salt, is_active FROM sys_users;")
        users = {r[0]: (r[1], r[2], r[3]) for r in cursor.fetchall()}

        expected_users = {"admin", "dataeng", "auditor", "viewer"}
        assert expected_users.issubset(users.keys()), f"Missing seed users: {expected_users - set(users.keys())}"

        # Verify admin active and password verification works
        pwd_hash, salt, is_active = users["admin"]
        assert is_active == 1, "Admin user must be active"
        assert verify_password("LakehouseAdmin@2026", pwd_hash, salt) is True
        assert verify_password("WrongPassword123", pwd_hash, salt) is False
    finally:
        conn.close()


def test_user_roles_mapping():
    """Verify that seed users are mapped to their corresponding roles."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT u.username, r.role_id
            FROM sys_user_roles ur
            JOIN sys_users u ON ur.user_id = u.user_id
            JOIN sys_roles r ON ur.role_id = r.role_id;
        """)
        mappings = set(cursor.fetchall())

        assert ("admin", "ROLE_ADMIN") in mappings
        assert ("dataeng", "ROLE_DATA_ENGINEER") in mappings
        assert ("auditor", "ROLE_AUDITOR") in mappings
        assert ("viewer", "ROLE_VIEWER") in mappings
    finally:
        conn.close()


def test_foreign_key_constraint_enforcement():
    """Verify that inserting orphaned user_role mappings raises IntegrityError."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        with pytest.raises(sqlite3.IntegrityError):
            cursor.execute(
                "INSERT INTO sys_user_roles (user_id, role_id) VALUES (?, ?);",
                ("non_existent_user_id_999", "ROLE_ADMIN")
            )
            conn.commit()
    finally:
        conn.close()


def test_access_logs_schema():
    """Verify that sys_access_logs table has all audit envelope columns."""
    conn = get_sqlite_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(sys_access_logs);")
        columns = {r[1] for r in cursor.fetchall()}

        expected_columns = {
            "log_id",
            "user_id",
            "username",
            "role_code",
            "endpoint",
            "http_method",
            "status_code",
            "client_ip",
            "execution_time_ms",
            "request_payload_snippet",
            "error_message",
            "created_at",
        }
        missing = expected_columns - columns
        assert not missing, f"Missing columns in sys_access_logs: {missing}"
    finally:
        conn.close()
