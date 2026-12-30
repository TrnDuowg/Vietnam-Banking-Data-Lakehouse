"""TDD tests for Portal 2 Production DE & Security Monitoring upgrades."""

from __future__ import annotations

from fastapi.testclient import TestClient
from src.serving.api import app
from src.serving.ops_control.auth.jwt_handler import create_access_token

client = TestClient(app)


_ROLE_USERNAME = {
    "ROLE_ADMIN": "admin",
    "ROLE_DATA_ENGINEER": "dataeng",
    "ROLE_AUDITOR": "auditor",
    "ROLE_VIEWER": "viewer",
}


def _auth_header(role: str) -> dict[str, str]:
    uname = _ROLE_USERNAME[role]
    token = create_access_token(
        {
            "sub": uname,
            "username": uname,
            "roles": [role],
        }
    )
    return {"Authorization": f"Bearer {token}"}


def test_sla_freshness_requires_auth_and_returns_real_table_watermarks():
    unauth = client.get("/api/ops/monitoring/sla-freshness")
    assert unauth.status_code in (401, 403)

    res = client.get(
        "/api/ops/monitoring/sla-freshness",
        headers=_auth_header("ROLE_DATA_ENGINEER"),
    )
    assert res.status_code == 200
    body = res.json()

    assert body["overall_status"] in ("PASS", "WARN", "BREACH", "DEGRADED")
    assert body["expected_eod_date"]
    tables = {t["table_name"]: t for t in body["tables"]}

    expected_tables = {
        "gold.fact_market_bars",
        "gold.fact_bank_features",
        "gold.fact_macro_daily",
        "gold.ta_model_scorecard",
        "gold.ta_forecast_metrics",
        "gold.fact_news_signals",
        "gold.fact_camels_ratios",
    }
    assert expected_tables.issubset(set(tables.keys()))

    # Verify macro watermark does not leak future calendar rows (e.g. '2027-05-31')
    from datetime import date

    macro = tables["gold.fact_macro_daily"]
    assert macro["latest_date"] is not None
    assert macro["latest_date"] <= date.today().isoformat()
    assert macro["covered_banks"] is None

    # Verify news coverage is bounded to <= 27 MDM banks
    news = tables["gold.fact_news_signals"]
    assert news["covered_banks"] is not None
    assert 1 <= news["covered_banks"] <= 27

    # Storage & spillover telemetry must be present
    assert "storage" in body
    assert "free_disk_gb" in body["storage"]
    assert "spillover_lines" in body["storage"]


def test_sla_freshness_reports_degraded_when_duckdb_fails(monkeypatch):
    from src.serving.ops_control.services import monitoring_service

    monitoring_service.invalidate_sla_cache()

    class BrokenClient:
        def query_dict(self, *_args, **_kwargs):
            raise RuntimeError("DuckDB file lock simulated")

    monkeypatch.setattr(monitoring_service, "get_duckdb_client", lambda: BrokenClient())
    res = client.get(
        "/api/ops/monitoring/sla-freshness",
        headers=_auth_header("ROLE_ADMIN"),
    )
    assert res.status_code == 200
    body = res.json()
    assert body["overall_status"] == "DEGRADED"
    assert body["error_detail"]
    monitoring_service.invalidate_sla_cache()


def test_security_watch_rbac_and_metrics():
    # ROLE_VIEWER & ROLE_DATA_ENGINEER must be denied (403)
    for denied_role in ("ROLE_VIEWER", "ROLE_DATA_ENGINEER"):
        denied = client.get(
            "/api/ops/monitoring/security-watch",
            headers=_auth_header(denied_role),
        )
        assert denied.status_code == 403

    # ROLE_ADMIN & ROLE_AUDITOR must succeed (200)
    for allowed_role in ("ROLE_ADMIN", "ROLE_AUDITOR"):
        ok = client.get(
            "/api/ops/monitoring/security-watch",
            headers=_auth_header(allowed_role),
        )
        assert ok.status_code == 200
        data = ok.json()
        assert data["alert_level"] in ("NORMAL", "ELEVATED", "CRITICAL")
        assert "failed_logins_401_24h" in data
        assert "rbac_denied_403_24h" in data
        assert "rate_limit_429_24h" in data
        assert "server_errors_5xx_24h" in data
        assert "p95_latency_ms_24h" in data
        assert "audit_queue" in data
        assert isinstance(data["top_offending_ips"], list)


def test_audit_middleware_wraps_outside_slowapi():
    # Verify AuditLoggingMiddleware is outermost relative to SlowAPIMiddleware
    # so 429 RateLimitExceeded responses are captured in sys_access_logs.
    middleware_classes = [m.cls.__name__ for m in app.user_middleware]
    assert "AuditLoggingMiddleware" in middleware_classes
    assert "SlowAPIMiddleware" in middleware_classes
    # In Starlette, index 0 is outermost (registered last)
    assert middleware_classes.index("AuditLoggingMiddleware") < middleware_classes.index("SlowAPIMiddleware")
