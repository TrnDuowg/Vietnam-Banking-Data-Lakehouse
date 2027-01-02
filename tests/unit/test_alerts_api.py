"""Unit tests for /api/v1/alerts/* FastAPI router, RFC 7807, CORS PATCH, and security."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import duckdb
import pytest
from fastapi.testclient import TestClient

from src.serving.alerts.providers import EmailMessagePayload, MockEmailProvider
from src.serving.alerts.store import AlertsStore
from src.serving.alerts.tokens import TokenPurpose, create_signed_token


def _seed_api_duckdb(db_path: Path) -> None:
    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE SCHEMA mdm; CREATE SCHEMA gold;")
        con.execute(
            "CREATE TABLE mdm.banking_news_topics (topic_code VARCHAR, topic_name_vi VARCHAR);"
        )
        con.execute(
            """
            CREATE TABLE gold.fact_market_bars (
                symbol VARCHAR, timeframe VARCHAR, bar_time TIMESTAMP, date_id DATE,
                close DOUBLE, close_vnd DOUBLE, volume BIGINT
            );
            INSERT INTO gold.fact_market_bars VALUES
                ('VCB', '1D', TIMESTAMP '2026-12-24 09:00:00', DATE '2026-12-24', 44.0, 44000.0, 1000000),
                ('VCB', '1D', TIMESTAMP '2026-12-25 09:00:00', DATE '2026-12-25', 45.1, 45100.0, 1500000);
            """
        )
        con.execute(
            """
            CREATE TABLE gold.ta_cross_stock_rrg (
                timeframe VARCHAR, symbol VARCHAR, bar_time VARCHAR,
                rs_ratio DOUBLE, rs_momentum DOUBLE, quadrant VARCHAR, relative_return_20d DOUBLE
            );
            INSERT INTO gold.ta_cross_stock_rrg VALUES
                ('1D', 'VCB', '2026-12-25T09:00:00', 101.0, 100.5, 'LEADING', 0.03);
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_news_signals (
                article_id VARCHAR, symbol VARCHAR, banking_topic_code VARCHAR, title VARCHAR,
                published_time TIMESTAMP, date_id DATE, summary VARCHAR, url VARCHAR,
                source_domain VARCHAR, sentiment_score DOUBLE, sentiment_label VARCHAR, sentiment_confidence DOUBLE
            );
            """
        )
        con.execute(
            """
            CREATE TABLE gold.news_ml_scores (
                article_id VARCHAR, symbol VARCHAR, ml_impact_class VARCHAR,
                ml_impact_confidence DOUBLE, ml_predicted_car DOUBLE
            );
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_ir_filings (
                file_id VARCHAR, symbol VARCHAR, filing_category VARCHAR, doc_type VARCHAR,
                file_name VARCHAR, published_date DATE, published_date_source VARCHAR
            );
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_insider_trades (
                symbol VARCHAR, insider_name VARCHAR, position VARCHAR, action VARCHAR,
                plan_volume DOUBLE, executed_volume DOUBLE, published_date VARCHAR, execution_date VARCHAR
            );
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_macro_daily (
                date VARCHAR, usd_vnd_vcb_sell DOUBLE, interbank_on DOUBLE,
                vn10y DOUBLE, yield_slope_10_2 DOUBLE, macro_regime_label VARCHAR
            );
            INSERT INTO gold.fact_macro_daily VALUES ('2026-12-25', 25400.0, 4.1, 4.4, 0.65, 'EXPANSION');
            """
        )
    finally:
        con.close()


def _extract_token_from_text(text_body: str, path_segment: str) -> str:
    for line in text_body.splitlines():
        if path_segment in line:
            url_start = line.find("http")
            if url_start >= 0:
                url_str = line[url_start:].strip()
                qs = parse_qs(urlparse(url_str).query)
                if "token" in qs:
                    return qs["token"][0]
    raise AssertionError(f"Could not extract token for {path_segment} from:\n{text_body}")


@pytest.fixture
def alerts_client(tmp_path, monkeypatch):
    monkeypatch.setenv("SKIP_STARTUP_WARMUP", "true")
    monkeypatch.setenv("ALERTS_HMAC_SECRET", "t" * 40)
    monkeypatch.setenv("ALERTS_WEB_BASE_URL", "https://da2-terminal.vercel.app")
    monkeypatch.setenv("ALERTS_API_BASE_URL", "https://4.217.196.197.sslip.io")

    store = AlertsStore(tmp_path / "alerts.sqlite")
    store.init_db()
    provider = MockEmailProvider()
    duck_path = tmp_path / "mini.duckdb"
    _seed_api_duckdb(duck_path)

    from src.serving import api as api_mod
    from src.serving.api import app
    from src.serving.routers import alerts as alerts_router_mod
    from src.serving.routers.dependencies import limiter

    limiter.reset()
    monkeypatch.setattr(api_mod, "_init_alerts_store_safe", lambda: None)
    monkeypatch.setattr(alerts_router_mod, "get_alerts_store", lambda: store)
    monkeypatch.setattr(alerts_router_mod, "get_email_provider", lambda: provider)
    monkeypatch.setattr(alerts_router_mod, "get_alerts_duckdb_path", lambda: duck_path)

    with TestClient(app) as client:
        yield client, store, provider


def test_public_config_and_cors_patch_preflight(alerts_client):
    """GET /api/v1/alerts/public-config works and CORS preflight allows PATCH."""
    client, _, _ = alerts_client

    res = client.get("/api/v1/alerts/public-config")
    assert res.status_code == 200
    body = res.json()
    assert body["enabled"] is True
    assert body["max_symbols"] == 10
    assert "morning_digest" in body["schedules_ict"]
    assert "intraday_watcher" in body["schedules_ict"]

    # CORS preflight for PATCH from allowed dev origin
    pre = client.options(
        "/api/v1/alerts/manage",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert pre.status_code == 200
    allow_methods = pre.headers.get("access-control-allow-methods", "")
    assert "PATCH" in allow_methods


def test_full_double_opt_in_manage_patch_preview_and_rfc8058_unsubscribe(alerts_client):
    """End-to-end API flow: subscribe -> anti-enumeration -> confirm (1-use) -> manage GET/PATCH -> preview (3/day cap) -> RFC 8058 unsubscribe."""
    client, store, provider = alerts_client

    # 1. Invalid symbol rejected with 422 RFC 7807 INVALID_SYMBOLS
    bad_sym = client.post(
        "/api/v1/alerts/subscriptions",
        json={"email": "user@example.com", "symbols": ["FAKE999"], "frequency": "DAILY"},
    )
    assert bad_sym.status_code == 422
    assert bad_sym.headers["content-type"].startswith("application/problem+json")
    assert bad_sym.json()["code"] == "INVALID_SYMBOLS"

    # 2. Valid subscribe -> 202 Accepted + confirm email sent
    sub_res = client.post(
        "/api/v1/alerts/subscriptions",
        json={
            "email": "Investor@Example.com",
            "symbols": ["VCB", "TCB"],
            "frequency": "DAILY",
            "intraday_enabled": True,
            "rules": {"price_change_pct": 3.0, "volume_spike_ratio": 2.0},
        },
    )
    assert sub_res.status_code == 202
    assert sub_res.json()["status"] == "verification_sent"
    assert len(provider.sent_messages) == 1
    confirm_mail = provider.sent_messages[0]
    assert confirm_mail.to_email == "investor@example.com"
    assert "https://da2-terminal.vercel.app/alerts/confirm" in confirm_mail.text_body
    assert confirm_mail.unsubscribe_url and confirm_mail.unsubscribe_url.startswith(
        "https://4.217.196.197.sslip.io/api/v1/alerts/unsubscribe?token="
    )
    confirm_token = _extract_token_from_text(confirm_mail.text_body, "/alerts/confirm")

    # 3. Wrong purpose token on /manage -> 400 TOKEN_PURPOSE_MISMATCH
    wrong_purpose = client.get(f"/api/v1/alerts/manage?token={confirm_token}")
    assert wrong_purpose.status_code == 400
    assert wrong_purpose.json()["code"] == "TOKEN_PURPOSE_MISMATCH"

    # 4. Confirm -> 200 ACTIVE + returns manage_token
    conf_res = client.post("/api/v1/alerts/confirm", json={"token": confirm_token})
    assert conf_res.status_code == 200
    conf_body = conf_res.json()
    assert conf_body["status"] == "ACTIVE"
    assert conf_body["email_masked"] == "i***@example.com"
    assert "investor@example.com" not in conf_res.text
    manage_token = conf_body["manage_token"]
    assert manage_token

    # Confirm token is single-use -> replay returns 401 TOKEN_REVOKED
    replay_conf = client.post("/api/v1/alerts/confirm", json={"token": confirm_token})
    assert replay_conf.status_code == 401
    assert replay_conf.json()["code"] == "TOKEN_REVOKED"

    # 5. Anti-enumeration: re-submitting already ACTIVE email returns identical 202 and sends manage link
    resub = client.post(
        "/api/v1/alerts/subscriptions",
        json={"email": "investor@example.com", "symbols": ["BID"], "frequency": "WEEKLY"},
    )
    assert resub.status_code == 202
    assert resub.json()["status"] == "verification_sent"
    assert len(provider.sent_messages) == 2
    assert "/alerts/manage?token=" in provider.sent_messages[-1].text_body

    # 6. GET /manage accepts X-Alert-Token header (no query string leak) and hides raw email
    m_get = client.get("/api/v1/alerts/manage", headers={"X-Alert-Token": manage_token})
    assert m_get.status_code == 200
    m_data = m_get.json()
    assert m_data["email_masked"] == "i***@example.com"
    assert "investor@example.com" not in m_get.text
    assert set(m_data["symbols"]) == {"VCB", "TCB"}
    assert m_data["preview_remaining_today"] == 3

    # 7. PATCH /manage updates symbols, frequency, and rules
    m_patch = client.patch(
        "/api/v1/alerts/manage",
        json={
            "token": manage_token,
            "symbols": ["VCB"],
            "frequency": "WEEKLY",
            "intraday_enabled": False,
            "rules": {"price_change_pct": 4.5},
        },
    )
    assert m_patch.status_code == 200
    assert m_patch.json()["symbols"] == ["VCB"]
    assert m_patch.json()["frequency"] == "WEEKLY"
    assert m_patch.json()["intraday_enabled"] is False
    assert m_patch.json()["rules"]["price_change_pct"] == pytest.approx(4.5)

    # 8. Preview send works up to 3/day, 4th returns 429 PREVIEW_QUOTA_EXCEEDED
    for expected_rem in (2, 1, 0):
        pv = client.post("/api/v1/alerts/subscriptions/preview-send", json={"token": manage_token})
        assert pv.status_code == 200
        assert pv.json()["status"] == "SENT"
        assert pv.json()["preview_remaining_today"] == expected_rem
    pv4 = client.post("/api/v1/alerts/subscriptions/preview-send", json={"token": manage_token})
    assert pv4.status_code == 429
    assert pv4.json()["code"] == "PREVIEW_QUOTA_EXCEEDED"

    # 9. RFC 8058 One-Click Unsubscribe via form-urlencoded POST with ?token=...
    unsub_url = provider.sent_messages[-1].unsubscribe_url
    assert unsub_url is not None
    unsub_token = parse_qs(urlparse(unsub_url).query)["token"][0]
    u1 = client.post(
        f"/api/v1/alerts/unsubscribe?token={unsub_token}",
        data={"List-Unsubscribe": "One-Click"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert u1.status_code == 200
    assert u1.json()["status"] == "UNSUBSCRIBED"

    # Idempotent repeat unsubscribe succeeds cleanly
    u2 = client.post("/api/v1/alerts/unsubscribe", json={"token": unsub_token})
    assert u2.status_code == 200
    assert u2.json()["status"] == "UNSUBSCRIBED"

    # Old manage_token is now revoked (token_version incremented)
    m_after = client.get(f"/api/v1/alerts/manage?token={manage_token}")
    assert m_after.status_code == 401
    assert m_after.json()["code"] == "TOKEN_REVOKED"


def test_preview_send_returns_503_when_provider_fails_and_409_when_paused(alerts_client, monkeypatch):
    """Paused subscriptions return 409 SUBSCRIPTION_NOT_ACTIVE; SMTP failure returns 503 EMAIL_PROVIDER_UNAVAILABLE."""
    client, store, _ = alerts_client
    sub = store.upsert_pending_subscription(email="paused@example.com", symbols=["VCB"], frequency="DAILY")
    active = store.confirm_subscription(sub["id"])
    assert active is not None
    manage_tok = create_signed_token(active["id"], TokenPurpose.MANAGE, active["token_version"])

    # Pause subscription
    store.update_subscription(active["id"], status="PAUSED")
    r_paused = client.post("/api/v1/alerts/subscriptions/preview-send", json={"token": manage_tok})
    assert r_paused.status_code == 409
    assert r_paused.json()["code"] == "SUBSCRIPTION_NOT_ACTIVE"

    # Re-activate and simulate provider failure
    store.update_subscription(active["id"], status="ACTIVE")

    class _BrokenProvider:
        def send(self, payload: EmailMessagePayload) -> str:
            raise ConnectionError("SMTP unreachable")

    from src.serving.routers import alerts as alerts_router_mod

    monkeypatch.setattr(alerts_router_mod, "get_email_provider", lambda: _BrokenProvider())
    r_fail = client.post("/api/v1/alerts/subscriptions/preview-send", json={"token": manage_tok})
    assert r_fail.status_code == 503
    assert r_fail.json()["code"] == "EMAIL_PROVIDER_UNAVAILABLE"


def test_alerts_endpoints_bypass_api_key_when_require_api_key_enabled(alerts_client, monkeypatch):
    """Public /api/v1/alerts/* paths stay accessible even when REQUIRE_API_KEY=true, while unknown subpaths do not."""
    client, _, _ = alerts_client
    import src.serving.api as api_mod

    monkeypatch.setattr(api_mod, "REQUIRE_API_KEY", True)
    res = client.get("/api/v1/alerts/public-config")
    assert res.status_code == 200
    unknown = client.get("/api/v1/alerts/internal-admin-debug")
    assert unknown.status_code == 401


def test_paused_protection_alias_rate_limit_non_ascii_token_and_isolated_confirm_drain(alerts_client):
    """Verify PAUSED non-overwrite, Gmail +alias rate limiting, non-ASCII 401, and isolated outbox drain on subscribe."""
    client, store, provider = alerts_client

    # Seed an unrelated pending batch digest row; POST /subscriptions must NOT hijack/send it
    other_sub = store.upsert_pending_subscription(email="batch@example.com", symbols=["VCB"], frequency="DAILY")
    other_active = store.confirm_subscription(other_sub["id"])
    assert other_active is not None
    store.enqueue_email(
        idempotency_key="unrelated_batch_digest_1",
        subscription_id=other_active["id"],
        job_type="daily",
        subject="Unrelated Morning Digest",
        html_body="<p>batch</p>",
        text_body="batch",
    )

    # Pause other_active, then submit same email to POST /subscriptions -> must stay PAUSED with VCB intact
    store.update_subscription(other_active["id"], status="PAUSED")
    r_paused = client.post(
        "/api/v1/alerts/subscriptions",
        json={"email": "batch@example.com", "symbols": ["BID"], "frequency": "WEEKLY"},
    )
    assert r_paused.status_code == 202
    reloaded = store.get_subscription_by_id(other_active["id"])
    assert reloaded is not None
    assert reloaded["status"] == "PAUSED"
    assert reloaded["symbols"] == ["VCB"]
    # Only the confirm/manage email was sent (NOT the unrelated batch digest!)
    assert len(provider.sent_messages) == 1
    assert "Unrelated Morning Digest" not in provider.sent_messages[0].subject

    # Non-ASCII token returns clean RFC 7807 401 (never 500)
    r_bad = client.post("/api/v1/alerts/confirm", json={"token": "không-hợp-lệ.chữ-ký-lỗi"})
    assert r_bad.status_code == 401
    assert r_bad.json()["code"] == "TOKEN_INVALID"

    # Gmail +alias bombing hits 429 RATE_LIMITED on the 4th alias of the same mailbox
    for idx in range(1, 4):
        r_ok = client.post(
            "/api/v1/alerts/subscriptions",
            json={"email": f"victim.user+tag{idx}@gmail.com", "symbols": ["VCB"], "frequency": "DAILY"},
        )
        assert r_ok.status_code == 202
    r_block = client.post(
        "/api/v1/alerts/subscriptions",
        json={"email": "victimuser+tag4@googlemail.com", "symbols": ["VCB"], "frequency": "DAILY"},
    )
    assert r_block.status_code == 429
    assert r_block.json()["code"] == "RATE_LIMITED"


def test_manage_link_endpoint_anti_enumeration_public_allowlist_and_rate_limit(alerts_client, monkeypatch):
    """POST /api/v1/alerts/manage-link works under REQUIRE_API_KEY, hides non-active emails, and sends real manage link."""
    client, store, provider = alerts_client
    import src.serving.api as api_mod

    monkeypatch.setattr(api_mod, "REQUIRE_API_KEY", True)

    # 1. Invalid email -> 422 RFC 7807
    r_bad = client.post("/api/v1/alerts/manage-link", json={"email": "not-an-email"})
    assert r_bad.status_code == 422
    assert r_bad.json()["code"] == "INVALID_EMAIL"

    # 2. Unknown email -> uniform 202, 0 emails sent
    r_unknown = client.post("/api/v1/alerts/manage-link", json={"email": "nobody@example.com"})
    assert r_unknown.status_code == 202
    assert r_unknown.json()["status"] == "manage_link_sent"
    assert len(provider.sent_messages) == 0

    # 3. PENDING subscription -> uniform 202, 0 emails sent
    pending_sub = store.upsert_pending_subscription(email="pending.only@example.com", symbols=["VCB"], frequency="DAILY")
    r_pending = client.post("/api/v1/alerts/manage-link", json={"email": "pending.only@example.com"})
    assert r_pending.status_code == 202
    assert r_pending.json()["message"] == r_unknown.json()["message"]
    assert len(provider.sent_messages) == 0
    assert store.get_subscription_by_id(pending_sub["id"])["status"] == "PENDING"

    # 4. ACTIVE subscription -> uniform 202 + 1 real manage link email that unlocks GET /manage
    active_sub = store.confirm_subscription(pending_sub["id"])
    assert active_sub is not None
    r_active = client.post("/api/v1/alerts/manage-link", json={"email": "pending.only@example.com"})
    assert r_active.status_code == 202
    assert r_active.json()["message"] == r_unknown.json()["message"]
    assert len(provider.sent_messages) == 1

    manage_tok = _extract_token_from_text(provider.sent_messages[0].text_body, "/alerts/manage")
    r_manage = client.get("/api/v1/alerts/manage", headers={"X-Alert-Token": manage_tok})
    assert r_manage.status_code == 200
    assert r_manage.json()["symbols"] == ["VCB"]
    assert "no-store" in r_manage.headers.get("cache-control", "").lower()
    assert "x-alert-token" in r_manage.headers.get("vary", "").lower()

    # 5. Rate-limit cap (3/24h per mailbox): already used 2 slots (pending + active); 3rd ok, 4th 429 RATE_LIMITED
    r_third = client.post("/api/v1/alerts/manage-link", json={"email": "pending.only@example.com"})
    assert r_third.status_code == 202
    from src.serving.routers.dependencies import limiter

    limiter._storage.reset()
    r_fourth = client.post("/api/v1/alerts/manage-link", json={"email": "pending.only@example.com"})
    assert r_fourth.status_code == 429
    assert r_fourth.json()["code"] == "RATE_LIMITED"


def test_unsubscribe_with_erase_email_removes_pii_and_allows_fresh_resubscribe(alerts_client):
    """POST /api/v1/alerts/unsubscribe with erase_email=true erases PII ciphertext/hash and revokes tokens."""
    import sqlite3

    client, store, provider = alerts_client

    sub = store.upsert_pending_subscription(email="erase.me@example.com", symbols=["VCB", "TCB"], frequency="DAILY")
    active = store.confirm_subscription(sub["id"])
    assert active is not None
    manage_tok = create_signed_token(active["id"], TokenPurpose.MANAGE, active["token_version"])

    r_erase = client.post(
        "/api/v1/alerts/unsubscribe",
        json={"token": manage_tok, "erase_email": True},
    )
    assert r_erase.status_code == 200
    assert r_erase.json()["status"] == "UNSUBSCRIBED"
    assert "xóa" in r_erase.json()["message"].lower()

    # Old token is immediately revoked
    r_after = client.get("/api/v1/alerts/manage", headers={"X-Alert-Token": manage_tok})
    assert r_after.status_code == 401

    # PII is gone on disk
    with sqlite3.connect(store.db_path) as con:
        raw_email, raw_hash = con.execute(
            "SELECT email, email_hash FROM subscriptions WHERE id = ?", (active["id"],)
        ).fetchone()
    assert raw_email == f"erased:{active['id']}"
    assert raw_hash == f"erased:{active['id']}"

    # Fresh resubscribe creates a brand-new subscription cleanly
    r_resub = client.post(
        "/api/v1/alerts/subscriptions",
        json={"email": "erase.me@example.com", "symbols": ["BID"], "frequency": "WEEKLY"},
    )
    assert r_resub.status_code == 202
    assert len(provider.sent_messages) == 1
    fresh = store.get_subscription_by_email("erase.me@example.com")
    assert fresh is not None and fresh["id"] != active["id"] and fresh["status"] == "PENDING"
