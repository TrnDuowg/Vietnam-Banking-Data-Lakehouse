"""TDD unit tests for FastAPI native Prometheus RED metrics (`/metrics`) and security guard."""
from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from src.serving import api as api_mod

client = TestClient(api_mod.app)


def test_metrics_endpoint_returns_200_and_red_metrics_internally():
    """Internal requests receive Prometheus exposition with RED metrics grouped by route template."""
    import pandas as pd
    from src.serving.routers import market as market_router

    sample_df = pd.DataFrame(
        [
            {
                "symbol": "VCB",
                "daily_change_pct": 1.2,
                "volume": 1_000_000,
                "close": 90_000.0,
                "pb": 2.1,
                "pe": 12.5,
                "roe": 20.0,
                "nim": 3.2,
                "total_assets": 1.9e15,
            }
        ]
    )
    # Generate sample traffic on an included templated router route, health route, and 404 probe
    r_health = client.get("/api/healthz")
    assert r_health.status_code == 200
    with patch.object(market_router, "load_leaderboard_data", return_value=sample_df):
        r_router = client.get("/api/market/sector-pulse")
    assert r_router.status_code == 200
    r_missing = client.get("/api/nonexistent-scanner-probe-xyz-99999")
    assert r_missing.status_code == 404

    r = client.get("/metrics")
    assert r.status_code == 200
    body = r.text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds_bucket" in body
    assert "http_requests_inprogress" in body
    assert 'handler="/api/market/sector-pulse"' in body
    # Anti-cardinality: untemplated scanner 404 path must NOT appear as a handler label
    assert "/api/nonexistent-scanner-probe-xyz-99999" not in body
    # Self-scrape exclusion: /metrics must NOT instrument itself
    assert 'handler="/metrics"' not in body


def test_metrics_endpoint_blocks_proxied_and_public_requests_with_403():
    """Requests carrying X-Forwarded-For or X-Real-IP from Caddy/public internet are rejected 403."""
    r_xff = client.get("/metrics", headers={"X-Forwarded-For": "203.0.113.10"})
    assert r_xff.status_code == 403
    assert r_xff.headers.get("content-type", "").startswith("application/problem+json")

    r_xri = client.get("/metrics", headers={"X-Real-IP": "198.51.100.7"})
    assert r_xri.status_code == 403

    r_sub = client.get("/metrics/anything", headers={"X-Forwarded-For": "203.0.113.10"})
    assert r_sub.status_code == 403


def test_metrics_endpoint_rejects_testclient_host_when_production_mode():
    """In production mode, non-IP 'testclient' host is rejected; only RFC1918/loopback IPs pass."""
    with patch.object(api_mod, "_is_prod_env", True):
        r = client.get("/metrics")
        assert r.status_code == 403


def test_metrics_endpoint_exempt_from_api_key_for_internal_prometheus_scrape():
    """Prometheus scraping internally succeeds even when REQUIRE_API_KEY=True for /api/* routes."""
    with patch.object(api_mod, "REQUIRE_API_KEY", True), patch.object(api_mod, "VALID_API_KEYS", {"secret-key"}):
        r = client.get("/metrics")
        assert r.status_code == 200
        assert "http_requests_total" in r.text
