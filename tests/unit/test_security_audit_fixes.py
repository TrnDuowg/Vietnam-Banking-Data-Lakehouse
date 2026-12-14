"""TDD regression tests for Cloudflare Security Audit findings (C-01, H-02..H-05, M-03..M-05)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.serving.api import app
from src.serving.routers import dependencies as deps


def test_c01_regular_api_key_cannot_pass_verify_admin_key(monkeypatch):
    monkeypatch.setattr(deps, "VALID_API_KEYS", {"regular-readonly-key"})
    monkeypatch.setattr(deps, "ADMIN_API_KEY", "super-secret-admin-key")

    class DummyReq:
        pass

    with pytest.raises(HTTPException) as exc:
        deps.verify_admin_key(DummyReq(), x_api_key="regular-readonly-key")
    assert exc.value.status_code == 401

    assert deps.verify_admin_key(DummyReq(), x_api_key="super-secret-admin-key") == "super-secret-admin-key"


def test_h02_cloudflare_ip_extraction_trusts_only_loopback():
    from src.serving.api import get_client_ip

    class DummyClient:
        def __init__(self, host: str):
            self.host = host

    class DummyRequest:
        def __init__(self, host: str, headers: dict[str, str]):
            self.client = DummyClient(host)
            self.headers = headers

    # Trusted local tunnel -> uses CF-Connecting-IP
    req_tunnel = DummyRequest("127.0.0.1", {"CF-Connecting-IP": "198.51.100.42"})
    assert get_client_ip(req_tunnel) == "198.51.100.42"

    # Untrusted direct client -> ignores spoofed CF-Connecting-IP
    req_direct = DummyRequest("203.0.113.9", {"CF-Connecting-IP": "1.2.3.4"})
    assert get_client_ip(req_direct) == "203.0.113.9"


def test_h03_cors_options_preflight_not_blocked_when_require_api_key_enabled(monkeypatch):
    import src.serving.api as api_mod

    monkeypatch.setattr(api_mod, "REQUIRE_API_KEY", True)
    client = TestClient(app)
    res = client.options(
        "/api/market/sector-pulse",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert res.status_code != 401


def test_h04_formula_dsl_enforces_deadline_inside_backtest_loop(monkeypatch):
    import numpy as np
    import pandas as pd
    from src.layer3_gold_analytics.ta_verification import formula_dsl

    df = pd.DataFrame(
        {
            "bar_time": pd.date_range("2026-01-01", periods=60, freq="D"),
            "open": np.linspace(20.0, 25.0, 60),
            "high": np.linspace(20.5, 25.5, 60),
            "low": np.linspace(19.5, 24.5, 60),
            "close": np.linspace(20.0, 25.0, 60),
            "volume": np.full(60, 100000.0),
        }
    )

    ticks = iter([0.0, 0.1, 5.0, 5.0, 5.0])
    monkeypatch.setattr(formula_dsl.time, "perf_counter", lambda: next(ticks, 5.0))

    with pytest.raises(formula_dsl.FormulaTimeoutError):
        formula_dsl.evaluate_formula_sandbox(
            df=df,
            formula_expr="sma(close, fast) > sma(close, slow)",
            symbol="VCB",
            timeframe="1D",
            horizon=5,
            cost_bps=35.0,
            param_grid_spec={"fast": [5, 10], "slow": [20, 30]},
            timeout_sec=1.0,
        )


def test_m05_unbounded_symbols_and_news_offset_rejected():
    client = TestClient(app)
    too_many = ",".join(["VCB"] * 28)

    r_dd = client.get(f"/api/market/drawdown?symbols={too_many}&start_date=2026-01-01")
    assert r_dd.status_code == 400

    r_corr = client.get(f"/api/market/correlation-matrix?symbols={too_many}&start_date=2026-01-01")
    assert r_corr.status_code == 400

    r_news = client.get("/api/news?offset=10001")
    assert r_news.status_code == 422


def test_login_rate_limit_enforces_5_per_minute():
    from src.serving.api import limiter

    limiter.reset()
    client = TestClient(app)
    statuses = []
    for _ in range(6):
        res = client.post(
            "/api/ops/auth/login",
            json={"username": "nonexistent_probe_user", "password": "wrong_password"},
        )
        statuses.append(res.status_code)
    limiter.reset()
    assert statuses[:5] == [401, 401, 401, 401, 401]
    assert statuses[5] == 429


def test_enable_ops_plane_flag_blocks_ops_when_disabled(monkeypatch):
    import src.serving.api as api_mod

    monkeypatch.setattr(api_mod, "ENABLE_OPS_PLANE", False)
    client = TestClient(app)
    res = client.post(
        "/api/ops/auth/login",
        json={"username": "admin", "password": "wrong"},
    )
    assert res.status_code == 404


def test_rightmost_untrusted_xff_resists_leftmost_spoofing():
    from src.serving.api import get_client_ip

    class DummyClient:
        def __init__(self, host: str):
            self.host = host

    class DummyRequest:
        def __init__(self, host: str, headers: dict[str, str]):
            self.client = DummyClient(host)
            self.headers = headers

    # Spoofed leftmost IP behind trusted Nginx proxy -> resolves to rightmost untrusted hop
    req = DummyRequest("127.0.0.1", {"X-Forwarded-For": "203.0.113.99, 198.51.100.12, 127.0.0.1"})
    assert get_client_ip(req) == "198.51.100.12"


def test_user_cache_epoch_blocks_stale_repopulation(monkeypatch):
    from src.serving.ops_control.auth import dependencies as ops_deps

    ops_deps.clear_all_user_cache()

    class FakeCursor:
        def __init__(self):
            self._step = 0

        def execute(self, sql, params=()):
            if "FROM sys_users" in sql:
                # Simulate concurrent role demotion/deactivation during SQLite query
                ops_deps.evict_user_cache("alice")
                self._step = 1
            else:
                self._step = 2

        def fetchone(self):
            return ("1", "alice", "Alice", "alice@example.com", 1)

        def fetchall(self):
            return [("ROLE_ADMIN",)]

    class FakeConn:
        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

    monkeypatch.setattr(ops_deps, "get_sqlite_connection", lambda: FakeConn())
    ops_deps.get_current_active_user({"sub": "alice"})
    assert "alice" not in ops_deps._user_cache


def test_telegram_token_redacted_from_error_logs(caplog, monkeypatch):
    import logging
    from src.foundation import telegram_notifier

    secret_tok = "123456789:ABCDEF_SECRET_TOKEN_XYZ"
    monkeypatch.setattr(
        telegram_notifier,
        "load_telegram_credentials",
        lambda: {"token": secret_tok, "chat_id": "999"},
    )

    def fake_post(*args, **kwargs):
        raise RuntimeError(f"Connection failed to https://api.telegram.org/bot{secret_tok}/sendMessage")

    monkeypatch.setattr(telegram_notifier.requests, "post", fake_post)
    with caplog.at_level(logging.ERROR):
        ok = telegram_notifier.send_telegram_alert("hello")
    assert ok is False
    assert secret_tok not in caplog.text
    assert "[REDACTED_TOKEN]" in caplog.text


def test_filing_downloader_blocks_ssrf_and_path_traversal():
    from src.layer1_bronze_ingestion.filing_downloader import validate_public_http_url

    for bad in ("http://127.0.0.1:8000/secret", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "http://localhost/admin"):
        with pytest.raises(ValueError):
            validate_public_http_url(bad)


def test_formula_dsl_rejects_boolean_unary_and_excess_params():
    import numpy as np
    import pandas as pd
    from src.layer3_gold_analytics.ta_verification import formula_dsl

    df = pd.DataFrame(
        {
            "bar_time": pd.date_range("2026-01-01", periods=30, freq="D"),
            "open": np.linspace(20.0, 22.0, 30),
            "high": np.linspace(20.5, 22.5, 30),
            "low": np.linspace(19.5, 21.5, 30),
            "close": np.linspace(20.0, 22.0, 30),
            "volume": np.full(30, 100000.0),
        }
    )

    with pytest.raises(formula_dsl.FormulaValidationError):
        formula_dsl.evaluate_formula_sandbox(
            df=df,
            formula_expr="-(close > open)",
            symbol="VCB",
            timeframe="1D",
        )

    many_params = {f"p{i}": [1] for i in range(13)}
    with pytest.raises(formula_dsl.FormulaValidationError):
        formula_dsl.validate_formula_and_grid("close > open", many_params)


def test_viewer_denied_mdm_and_quarantine_endpoints(monkeypatch):
    from src.serving.ops_control.auth.jwt_handler import create_access_token
    from src.serving.ops_control.auth import dependencies as ops_deps
    from src.serving.ops_control.schemas.auth_schemas import UserInfo

    ops_deps.clear_all_user_cache()
    monkeypatch.setattr(
        ops_deps,
        "get_current_active_user",
        lambda claims=None: UserInfo(
            user_id="99",
            username="viewer_test",
            full_name="Viewer",
            email="viewer@example.com",
            roles=["ROLE_VIEWER"],
            is_active=True,
        ),
    )
    app.dependency_overrides[ops_deps.get_current_active_user] = lambda: UserInfo(
        user_id="99",
        username="viewer_test",
        full_name="Viewer",
        email="viewer@example.com",
        roles=["ROLE_VIEWER"],
        is_active=True,
    )
    try:
        tok = create_access_token({"sub": "viewer_test", "uid": "99", "roles": ["ROLE_VIEWER"]})
        client = TestClient(app)
        r_mdm = client.get("/api/ops/mdm/tables", headers={"Authorization": f"Bearer {tok}"})
        r_q = client.get("/api/ops/quarantine/records?type=market", headers={"Authorization": f"Bearer {tok}"})
        assert r_mdm.status_code == 403
        assert r_q.status_code == 403
    finally:
        app.dependency_overrides.pop(ops_deps.get_current_active_user, None)

