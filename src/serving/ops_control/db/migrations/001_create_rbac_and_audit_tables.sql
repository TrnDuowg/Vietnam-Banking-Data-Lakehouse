-- ==============================================================================
-- Migration: 001_create_rbac_and_audit_tables.sql
-- Target: data/_catalog_and_state/operational_db/banking_database.sqlite
-- Purpose: Physical RBAC tables and Access Audit Trail Ledger for System 2.
-- ==============================================================================

-- 1. Bảng Danh mục Vai trò Hệ thống (Roles)
CREATE TABLE IF NOT EXISTS sys_roles (
    role_id TEXT PRIMARY KEY,           -- 'ROLE_ADMIN', 'ROLE_DATA_ENGINEER', 'ROLE_AUDITOR', 'ROLE_VIEWER'
    role_name TEXT NOT NULL,           -- 'Quản trị viên toàn quyền', 'Kỹ sư Dữ liệu', 'Kiểm toán viên Tuân thủ', 'Người xem'
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Bảng Danh mục Người dùng Vật lý (Users)
CREATE TABLE IF NOT EXISTS sys_users (
    user_id TEXT PRIMARY KEY,           -- 'usr_admin_01', 'usr_de_01', 'usr_auditor_01', 'usr_viewer_01'
    username TEXT UNIQUE NOT NULL,     -- 'admin', 'dataeng', 'auditor', 'viewer'
    password_hash TEXT NOT NULL,       -- Chuẩn PBKDF2-HMAC-SHA256 (100.000 rounds)
    salt TEXT NOT NULL,                -- Muối ngẫu nhiên hex 16 bytes (32 hex chars)
    full_name TEXT NOT NULL,
    email TEXT,
    is_active INTEGER DEFAULT 1,       -- 1: Hoạt động, 0: Đã khóa tài khoản
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Bảng Gán Quyền Người dùng (User - Role Mapping)
CREATE TABLE IF NOT EXISTS sys_user_roles (
    user_id TEXT NOT NULL REFERENCES sys_users(user_id) ON DELETE CASCADE,
    role_id TEXT NOT NULL REFERENCES sys_roles(role_id) ON DELETE CASCADE,
    assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, role_id)
);

-- 4. Bảng Sổ Cái Kiểm Toán & Log Truy Cập (Access Audit Trail Ledger)
CREATE TABLE IF NOT EXISTS sys_access_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT,                      -- ID người dùng thực hiện (hoặc 'ANONYMOUS')
    username TEXT,                     -- Tên người dùng thực hiện
    role_code TEXT,                    -- Vai trò người dùng tại thời điểm gọi API
    endpoint TEXT NOT NULL,            -- '/api/ops/pipeline/trigger', '/api/ops/quarantine/acknowledge'
    http_method TEXT NOT NULL,         -- 'GET', 'POST', 'PUT', 'DELETE'
    status_code INTEGER NOT NULL,      -- 200, 401, 403, 500
    client_ip TEXT,                    -- Địa chỉ IP client gửi request
    execution_time_ms REAL,            -- Thời gian xử lý request (ms)
    request_payload_snippet TEXT,      -- Tóm tắt tham số hoặc payload đã mask
    error_message TEXT,                -- Thông báo lỗi chi tiết nếu status >= 400
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Chỉ mục tối ưu hóa truy vấn kiểm toán và xác thực
CREATE INDEX IF NOT EXISTS idx_sys_users_username ON sys_users(username);
CREATE INDEX IF NOT EXISTS idx_sys_access_logs_created_at ON sys_access_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_sys_access_logs_endpoint ON sys_access_logs(endpoint);
CREATE INDEX IF NOT EXISTS idx_sys_access_logs_status_code ON sys_access_logs(status_code);
CREATE INDEX IF NOT EXISTS idx_sys_access_logs_username ON sys_access_logs(username);
CREATE INDEX IF NOT EXISTS idx_sys_access_logs_client_ip ON sys_access_logs(client_ip, created_at DESC);
