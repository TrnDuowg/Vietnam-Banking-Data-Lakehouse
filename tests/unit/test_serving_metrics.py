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


def test_startup_warmup_prewarms_duckdb_without_caching_cold_sla_and_handles_offline(monkeypatch):
    """Startup warmup pre-warms DuckDB & leaderboard in lifespan and degrades safely offline."""
    from unittest.mock import MagicMock

    fake_client = MagicMock()
    fake_client.duckdb_path = __file__  # existing path so warmup proceeds
    fake_client.gold_serving_dir = __file__

    leaderboard_mock = MagicMock()
    count_mock = MagicMock(return_value=100)
    tech_bars_mock = MagicMock()

    monkeypatch.delenv("SKIP_STARTUP_WARMUP", raising=False)
    with (
        patch("src.serving.components.data_loader.get_duckdb_client", return_value=fake_client),
        patch.object(api_mod, "load_leaderboard_data", leaderboard_mock),
        patch.object(api_mod, "count_total_market_bars", count_mock),
        patch.object(api_mod, "load_technical_bars", tech_bars_mock),
    ):
        with TestClient(api_mod.app) as scoped_client:
            assert scoped_client.get("/api/healthz").status_code == 200

    fake_client.query_bars_with_features.assert_called_once_with(symbol="VCB", timeframe="1D", limit=10)
    leaderboard_mock.assert_called_once()
    count_mock.assert_called_once()
    # Must NOT call load_technical_bars directly (would cache cold-start sla_ms in _GLOBAL_CACHE)
    tech_bars_mock.assert_not_called()

    # Edge case 1: SKIP_STARTUP_WARMUP=true bypasses warmup completely
    fake_client.reset_mock()
    monkeypatch.setenv("SKIP_STARTUP_WARMUP", "true")
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=fake_client):
        api_mod._warmup_serving_engine()
    fake_client.query_bars_with_features.assert_not_called()

    # Edge case 2: Missing storage paths or DuckDB error never crash FastAPI startup
    monkeypatch.delenv("SKIP_STARTUP_WARMUP", raising=False)
    broken_client = MagicMock()
    broken_client.duckdb_path = __file__
    broken_client.gold_serving_dir = __file__
    broken_client.query_bars_with_features.side_effect = RuntimeError("simulated cold db lock")
    with patch("src.serving.components.data_loader.get_duckdb_client", return_value=broken_client):
        api_mod._warmup_serving_engine()  # must not raise


def test_startup_warmup_runs_in_anyio_worker_pool_matching_sync_routes(monkeypatch):
    """Lifespan warmup must use AnyIO's threadpool so sync routes reuse the same thread-local DuckDB handle."""
    import threading
    from unittest.mock import MagicMock

    tids: dict[str, int] = {}

    def record_warmup_tid(*args, **kwargs):
        tids["warmup"] = threading.get_ident()

    def record_health_tid(*args, **kwargs):
        tids["health"] = threading.get_ident()
        return (None, 1.5)

    fake_client = MagicMock()
    fake_client.duckdb_path = __file__
    fake_client.gold_serving_dir = __file__
    fake_client.query_bars_with_features.side_effect = record_warmup_tid

    monkeypatch.delenv("SKIP_STARTUP_WARMUP", raising=False)
    monkeypatch.setattr(api_mod, "_health_cache_payload", None)
    monkeypatch.setattr(api_mod, "_health_cache_ts", 0.0)
    with (
        patch("src.serving.components.data_loader.get_duckdb_client", return_value=fake_client),
        patch.object(api_mod, "load_leaderboard_data", return_value=[]),
        patch.object(api_mod, "count_total_market_bars", return_value=10),
        patch.object(api_mod, "load_technical_bars", side_effect=record_health_tid),
    ):
        with TestClient(api_mod.app) as scoped_client:
            r = scoped_client.get("/api/health")
            assert r.status_code == 200

    assert "warmup" in tids and "health" in tids
    assert tids["warmup"] == tids["health"], (
        f"Warmup ran on thread {tids['warmup']} but /api/health ran on {tids['health']} "
        "(expected shared AnyIO worker pool to reuse thread-local DuckDB connection)"
    )
