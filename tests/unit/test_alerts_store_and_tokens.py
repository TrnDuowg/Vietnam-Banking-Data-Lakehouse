"""Unit tests for alerts.sqlite WAL store, HMAC tokens, and email providers."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


def test_alerts_sqlite_path_config_default_and_env(monkeypatch, tmp_path):
    """ALERTS_SQLITE_PATH resolves under _catalog_and_state/operational_db by default and honors env override."""
    import importlib
    import config.paths as paths_mod

    monkeypatch.delenv("ALERTS_SQLITE_PATH", raising=False)
    importlib.reload(paths_mod)
    assert paths_mod.ALERTS_SQLITE_PATH == paths_mod.CATALOG_OPERATIONAL_DB_DIR / "alerts.sqlite"

    custom = tmp_path / "state" / "alerts.sqlite"
    monkeypatch.setenv("ALERTS_SQLITE_PATH", str(custom))
    importlib.reload(paths_mod)
    assert paths_mod.ALERTS_SQLITE_PATH == custom.resolve()

    monkeypatch.delenv("ALERTS_SQLITE_PATH", raising=False)
    importlib.reload(paths_mod)


def test_alerts_store_wal_schema_and_crud_lifecycle(tmp_path):
    """init_alerts_db creates all 6 tables with WAL, FK, CHECK constraints, and full subscription lifecycle."""
    from src.serving.alerts.store import AlertsStore, compute_idempotency_key

    db_path = tmp_path / "alerts.sqlite"
    store = AlertsStore(db_path)
    store.init_db()

    with sqlite3.connect(db_path) as con:
        journal = con.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(journal).lower() == "wal"
        tables = {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        }
        assert {
            "subscriptions",
            "subscription_symbols",
            "alert_rules",
            "delivery_outbox",
            "dispatch_runs",
            "rate_limit_events",
        }.issubset(tables)

    # Create pending subscription
    sub = store.upsert_pending_subscription(
        email="Analyst.User@Example.COM ",
        symbols=["VCB", "TCB", "VCB"],
        frequency="DAILY",
        intraday_enabled=True,
        rules={
            "price_change_pct": 3.5,
            "volume_spike_ratio": 2.2,
            "watch_negative_news": True,
            "watch_npl_news": True,
            "watch_ir_filings": False,
        },
    )
    assert sub["email"] == "analyst.user@example.com"
    assert sub["status"] == "PENDING"
    assert sub["token_version"] == 1
    assert sub["symbols"] == ["TCB", "VCB"] or set(sub["symbols"]) == {"VCB", "TCB"}
    assert sub["rules"]["price_change_pct"] == pytest.approx(3.5)
    assert sub["rules"]["watch_ir_filings"] is False

    # Confirm increments token_version and activates
    confirmed = store.confirm_subscription(sub["id"])
    assert confirmed is not None
    assert confirmed["status"] == "ACTIVE"
    assert confirmed["token_version"] == 2
    assert confirmed["confirmed_at"] is not None

    # Update preferences
    updated = store.update_subscription(
        sub["id"],
        symbols=["MBB", "VCB"],
        frequency="WEEKLY",
        intraday_enabled=False,
        status="PAUSED",
        rules={"price_change_pct": 4.0},
    )
    assert updated["status"] == "PAUSED"
    assert updated["frequency"] == "WEEKLY"
    assert updated["intraday_enabled"] is False
    assert set(updated["symbols"]) == {"MBB", "VCB"}
    assert updated["rules"]["price_change_pct"] == pytest.approx(4.0)

    # Invalid CHECK constraint rejected
    with pytest.raises(sqlite3.IntegrityError):
        store.update_subscription(sub["id"], rules={"price_change_pct": 0.1})

    # Unsubscribe increments token_version; second call is idempotent
    unsub1 = store.unsubscribe_subscription(sub["id"])
    assert unsub1["status"] == "UNSUBSCRIBED"
    assert unsub1["token_version"] == 3
    unsub2 = store.unsubscribe_subscription(sub["id"])
    assert unsub2["status"] == "UNSUBSCRIBED"
    assert unsub2["token_version"] == 3

    # Outbox idempotency + exponential retry -> DEAD_LETTER (on active subscription)
    retry_sub = store.upsert_pending_subscription(email="retry.active@example.com", symbols=["VCB"], frequency="DAILY")
    retry_active = store.confirm_subscription(retry_sub["id"])
    assert retry_active is not None
    idem_key = compute_idempotency_key("DAILY", retry_active["id"], "2027-01-02")
    row_id, inserted = store.enqueue_email(
        idempotency_key=idem_key,
        subscription_id=retry_active["id"],
        job_type="daily",
        subject="Morning Briefing",
        html_body="<p>Hello</p>",
        text_body="Hello",
        unsubscribe_url="https://4.217.196.197.sslip.io/api/v1/alerts/unsubscribe?token=abc",
    )
    assert inserted is True
    assert row_id > 0

    dup_id, dup_inserted = store.enqueue_email(
        idempotency_key=idem_key,
        subscription_id=retry_active["id"],
        job_type="daily",
        subject="Morning Briefing",
        html_body="<p>Hello</p>",
        text_body="Hello",
    )
    assert dup_inserted is False
    assert dup_id == row_id

    # Fail 3 times: attempt 1 -> FAILED (+60s), attempt 2 -> FAILED (+300s), attempt 3 -> DEAD_LETTER
    t0 = datetime(2027, 1, 2, 0, 30, 0, tzinfo=timezone.utc)
    st1 = store.mark_outbox_failed(row_id, "SMTP 421 temporary", now_utc=t0)
    assert st1["status"] == "FAILED"
    assert st1["attempts"] == 1
    assert st1["next_attempt_at"] == (t0 + timedelta(seconds=60)).isoformat()

    st2 = store.mark_outbox_failed(row_id, "SMTP 421 again", now_utc=t0 + timedelta(seconds=61))
    assert st2["status"] == "FAILED"
    assert st2["attempts"] == 2
    assert st2["next_attempt_at"] == (t0 + timedelta(seconds=361)).isoformat()

    st3 = store.mark_outbox_failed(row_id, "SMTP 550 permanent", now_utc=t0 + timedelta(seconds=400))
    assert st3["status"] == "DEAD_LETTER"
    assert st3["attempts"] == 3

    # Rate limit events window counting
    store.record_rate_limit_event("preview:sub1", now_utc=t0)
    store.record_rate_limit_event("preview:sub1", now_utc=t0 + timedelta(hours=1))
    assert store.count_rate_limit_events("preview:sub1", window_seconds=86400, now_utc=t0 + timedelta(hours=2)) == 2
    assert store.count_rate_limit_events("preview:sub1", window_seconds=1800, now_utc=t0 + timedelta(hours=2)) == 0


def test_hmac_tokens_sign_verify_expiry_purpose_revocation_and_prod_fail_closed(monkeypatch):
    """HMAC tokens enforce signature, purpose, TTL expiry, token_version revocation, and fail-closed prod secret."""
    from src.serving.alerts.tokens import (
        TokenError,
        TokenPurpose,
        create_signed_token,
        get_hmac_secret,
        hash_email,
        mask_email,
        normalize_email,
        verify_signed_token,
    )

    assert normalize_email("  Alice.Nguyen@Gmail.COM ") == "alice.nguyen@gmail.com"
    assert len(hash_email("Alice@Gmail.com")) == 64
    assert mask_email("alice.nguyen@gmail.com") == "a***@gmail.com"
    assert mask_email("a@x.vn") == "*@x.vn"

    secret = "s" * 40
    monkeypatch.setenv("ALERTS_HMAC_SECRET", secret)
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert get_hmac_secret() == secret.encode("utf-8")

    # Fail closed in production if missing or < 32 bytes
    monkeypatch.setenv("ALERTS_HMAC_SECRET", "short_secret_123")
    with pytest.raises(RuntimeError, match="ALERTS_HMAC_SECRET"):
        get_hmac_secret()

    monkeypatch.delenv("ALERTS_HMAC_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="ALERTS_HMAC_SECRET"):
        get_hmac_secret()

    # Non-production allows ephemeral/dev fallback
    monkeypatch.setenv("ENVIRONMENT", "development")
    dev_secret = get_hmac_secret()
    assert len(dev_secret) >= 32

    # Sign and verify valid token
    now_ts = int(time.time())
    tok = create_signed_token(
        subscription_id="sub_abc123",
        purpose=TokenPurpose.CONFIRM,
        token_version=1,
        secret=secret.encode("utf-8"),
        now_ts=now_ts,
    )
    payload = verify_signed_token(
        tok,
        expected_purpose=TokenPurpose.CONFIRM,
        secret=secret.encode("utf-8"),
        now_ts=now_ts + 10,
    )
    assert payload["sid"] == "sub_abc123"
    assert payload["v"] == 1
    assert payload["p"] == "confirm"

    # Tampered signature rejected
    body_b64, sig_b64 = tok.split(".")
    tampered = f"{body_b64}.{'A' * len(sig_b64)}"
    with pytest.raises(TokenError) as exc_tampered:
        verify_signed_token(tampered, expected_purpose=TokenPurpose.CONFIRM, secret=secret.encode("utf-8"))
    assert exc_tampered.value.code == "TOKEN_INVALID"
    assert exc_tampered.value.status_code == 401

    # Wrong purpose rejected
    with pytest.raises(TokenError) as exc_purpose:
        verify_signed_token(tok, expected_purpose=TokenPurpose.MANAGE, secret=secret.encode("utf-8"), now_ts=now_ts + 10)
    assert exc_purpose.value.code == "TOKEN_PURPOSE_MISMATCH"
    assert exc_purpose.value.status_code == 400

    # Expired token rejected (24h + 1s)
    with pytest.raises(TokenError) as exc_exp:
        verify_signed_token(
            tok,
            expected_purpose=TokenPurpose.CONFIRM,
            secret=secret.encode("utf-8"),
            now_ts=now_ts + 86401,
        )
    assert exc_exp.value.code == "TOKEN_EXPIRED"
    assert exc_exp.value.status_code == 410


def test_email_providers_mock_smtp_headers_and_crlf_injection_guard(monkeypatch, tmp_path):
    """MockEmailProvider works offline; GmailSmtpProvider enforces STARTTLS, List-Unsubscribe, and blocks CRLF."""
    from src.serving.alerts.providers import (
        EmailMessagePayload,
        GmailSmtpProvider,
        MockEmailProvider,
        build_email_provider,
    )

    outbox_dir = tmp_path / "mock_outbox"
    mock_provider = MockEmailProvider(outbox_dir=outbox_dir)
    payload = EmailMessagePayload(
        to_email="user@example.com",
        subject="Bản tin ngân hàng sáng nay",
        html_body="<h1>Test</h1>",
        text_body="Test",
        unsubscribe_url="https://4.217.196.197.sslip.io/api/v1/alerts/unsubscribe?token=xyz",
        idempotency_key="k123",
    )
    msg_id = mock_provider.send(payload)
    assert msg_id.startswith("mock-")
    assert len(mock_provider.sent_messages) == 1
    written_files = list(outbox_dir.glob("*.json"))
    assert len(written_files) == 1
    saved = json.loads(written_files[0].read_text(encoding="utf-8"))
    assert saved["to_email"] == "user@example.com"
    assert saved["unsubscribe_url"] == payload.unsubscribe_url

    # Factory honors EMAIL_PROVIDER=mock
    monkeypatch.setenv("EMAIL_PROVIDER", "mock")
    assert isinstance(build_email_provider(), MockEmailProvider)

    # GmailSmtpProvider blocks CRLF header injection
    smtp_provider = GmailSmtpProvider(
        host="smtp.gmail.com",
        port=587,
        username="sender@gmail.com",
        password="app-password-16ch",
        email_from="DA2 Alerts <sender@gmail.com>",
    )
    with pytest.raises(ValueError, match="header injection"):
        smtp_provider.send(
            EmailMessagePayload(
                to_email="victim@example.com\r\nBcc: evil@attacker.com",
                subject="Normal",
                html_body="<p>x</p>",
                text_body="x",
            )
        )
    with pytest.raises(ValueError, match="header injection"):
        smtp_provider.send(
            EmailMessagePayload(
                to_email="victim@example.com",
                subject="Bad\nSubject",
                html_body="<p>x</p>",
                text_body="x",
            )
        )

    # GmailSmtpProvider calls STARTTLS + login + send_message with RFC 8058 headers
    fake_smtp = MagicMock()
    fake_smtp.__enter__.return_value = fake_smtp
    with patch("smtplib.SMTP", return_value=fake_smtp) as smtp_cls:
        res_id = smtp_provider.send(payload)
        assert res_id
        smtp_cls.assert_called_once_with("smtp.gmail.com", 587, timeout=15)
        fake_smtp.ehlo.assert_called()
        fake_smtp.starttls.assert_called_once()
        fake_smtp.login.assert_called_once_with("sender@gmail.com", "app-password-16ch")
        fake_smtp.send_message.assert_called_once()
        sent_mime = fake_smtp.send_message.call_args[0][0]
        assert sent_mime["List-Unsubscribe"] == f"<{payload.unsubscribe_url}>"
        assert sent_mime["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_outbox_atomic_lease_paused_protection_cas_confirm_and_non_ascii_token(tmp_path):
    """Verify atomic SENDING lease, PAUSED preservation, PENDING version bump, CAS confirm, and non-ASCII token 401."""
    from src.serving.alerts.store import AlertsStore
    from src.serving.alerts.tokens import (
        TokenError,
        TokenPurpose,
        canonical_mailbox_hash,
        sanitize_error_for_log,
        verify_signed_token,
    )

    store = AlertsStore(tmp_path / "alerts.sqlite")
    store.init_db()

    # PENDING overwrite increments token_version so older confirm links cannot activate tampered symbols
    p1 = store.upsert_pending_subscription(email="race@example.com", symbols=["VCB"], frequency="DAILY")
    assert p1["token_version"] == 1
    p2 = store.upsert_pending_subscription(email="race@example.com", symbols=["TCB"], frequency="WEEKLY")
    assert p2["token_version"] == 2

    # CAS confirm rejects stale token_version=1 and succeeds on token_version=2
    assert store.confirm_subscription(p2["id"], expected_token_version=1) is None
    active = store.confirm_subscription(p2["id"], expected_token_version=2)
    assert active is not None and active["status"] == "ACTIVE" and active["token_version"] == 3

    # PAUSED subscription must NOT be overwritten or downgraded by unauthenticated upsert
    store.update_subscription(active["id"], status="PAUSED")
    after_paused = store.upsert_pending_subscription(email="race@example.com", symbols=["BID"], frequency="ALERTS_ONLY")
    assert after_paused["status"] == "PAUSED"
    assert after_paused["symbols"] == ["TCB"]

    # Atomic outbox claim skips PAUSED subscribers for daily digests, then claims & leases once ACTIVE
    t0 = datetime(2027, 1, 4, 1, 0, 0, tzinfo=timezone.utc)
    oid, _ = store.enqueue_email(
        idempotency_key="lease_test_1",
        subscription_id=active["id"],
        job_type="daily",
        subject="Lease Test",
        html_body="<p>ok</p>",
        text_body="ok",
        now_utc=t0,
    )
    assert store.claim_due_outbox(limit=10, lease_seconds=120, now_utc=t0) == []
    store.update_subscription(active["id"], status="ACTIVE")
    claim1 = store.claim_due_outbox(limit=10, lease_seconds=120, now_utc=t0)
    assert [r["id"] for r in claim1] == [oid]
    # Second concurrent worker sees 0 due rows while lease is active
    assert store.claim_due_outbox(limit=10, lease_seconds=120, now_utc=t0 + timedelta(seconds=60)) == []
    # Reclaimed once lease expires (+121s)
    claim2 = store.claim_due_outbox(limit=10, lease_seconds=120, now_utc=t0 + timedelta(seconds=121))
    assert [r["id"] for r in claim2] == [oid]

    # Non-ASCII token raises structured 401 TokenError (never UnicodeEncodeError 500)
    with pytest.raises(TokenError) as exc_non_ascii:
        verify_signed_token("abc\u00e9.def\u00e9", expected_purpose=TokenPurpose.CONFIRM, secret=b"x" * 32)
    assert exc_non_ascii.value.code == "TOKEN_INVALID"
    assert exc_non_ascii.value.status_code == 401

    # Canonical mailbox hashing collapses Gmail dots and +aliases
    assert canonical_mailbox_hash("Alice.Nguyen+spam1@gmail.com") == canonical_mailbox_hash("alicenguyen@googlemail.com")

    # Error sanitizer strips embedded recipient email PII
    redacted = sanitize_error_for_log(RuntimeError("SMTPRecipientsRefused: {'alice@example.com': (550, b'denied')}"))
    assert "alice@example.com" not in redacted
    assert "[REDACTED_EMAIL]" in redacted


def test_pii_column_encryption_legacy_migration_outbox_scrub_and_erasure(tmp_path, monkeypatch):
    """Verify AES-256-GCM email encryption at rest, legacy plaintext migration, outbox scrubbing, and erasure."""
    from src.serving.alerts.store import AlertsStore
    from src.serving.alerts.tokens import hash_email

    monkeypatch.setenv("ALERTS_PII_KEY", "p" * 48)
    db_path = tmp_path / "alerts_pii.sqlite"
    store = AlertsStore(db_path)
    store.init_db()

    # 1. Newly stored email must be encrypted on disk (never plaintext) yet readable via store API
    sub = store.upsert_pending_subscription(
        email="Privacy.First@Example.com",
        symbols=["VCB", "MBB"],
        frequency="DAILY",
    )
    assert sub["email"] == "privacy.first@example.com"
    with sqlite3.connect(db_path) as con:
        raw_email = con.execute("SELECT email FROM subscriptions WHERE id = ?", (sub["id"],)).fetchone()[0]
    assert raw_email.startswith("enc:v1:")
    assert "privacy.first@example.com" not in raw_email

    reloaded = store.get_subscription_by_email("PRIVACY.FIRST@example.com")
    assert reloaded is not None
    assert reloaded["id"] == sub["id"]
    assert reloaded["email"] == "privacy.first@example.com"

    # 2. Legacy plaintext row inserted directly is encrypted in-place on init_db()
    legacy_email = "legacy.user@gmail.com"
    with sqlite3.connect(db_path) as con:
        con.execute(
            """
            INSERT INTO subscriptions (
                id, email, email_hash, status, frequency, intraday_enabled,
                token_version, created_at, updated_at
            ) VALUES ('legacy_sub_1', ?, ?, 'ACTIVE', 'DAILY', 1, 2, '2027-01-01T00:00:00+00:00', '2027-01-01T00:00:00+00:00')
            """,
            (legacy_email, hash_email(legacy_email)),
        )
    store.init_db()
    with sqlite3.connect(db_path) as con:
        migrated_raw = con.execute("SELECT email FROM subscriptions WHERE id = 'legacy_sub_1'").fetchone()[0]
    assert migrated_raw.startswith("enc:v1:")
    assert legacy_email not in migrated_raw
    assert store.get_subscription_by_email(legacy_email)["id"] == "legacy_sub_1"

    # 3. mark_outbox_sent scrubs html_body, text_body, and live unsubscribe_url token while keeping metadata
    oid, inserted = store.enqueue_email(
        idempotency_key="scrub_test_1",
        subscription_id=sub["id"],
        job_type="confirm",
        subject="Confirm Subject",
        html_body="<a href='https://example.com/alerts/confirm?token=live_secret'>Confirm</a>",
        text_body="https://example.com/alerts/confirm?token=live_secret",
        unsubscribe_url="https://api.example.com/unsubscribe?token=live_unsub_secret",
    )
    assert inserted is True
    claimed = store.claim_due_outbox(outbox_id=oid)
    assert len(claimed) == 1
    assert claimed[0]["to_email"] == "privacy.first@example.com"
    store.mark_outbox_sent(oid, "<msg-1@gmail.com>")

    with sqlite3.connect(db_path) as con:
        row = con.execute(
            "SELECT subject, status, html_body, text_body, unsubscribe_url FROM delivery_outbox WHERE id = ?",
            (oid,),
        ).fetchone()
    assert row[0] == "Confirm Subject"
    assert row[1] == "SENT"
    assert row[2] == ""
    assert row[3] == ""
    assert row[4] is None

    # 4. Right to Erasure removes email ciphertext, hash, symbols, and rules while preserving SENT audit count
    erased = store.unsubscribe_subscription(sub["id"], erase_email=True)
    assert erased is not None
    assert erased["status"] == "UNSUBSCRIBED"
    assert erased["symbols"] == []
    with sqlite3.connect(db_path) as con:
        sub_row = con.execute(
            "SELECT email, email_hash, status FROM subscriptions WHERE id = ?", (sub["id"],)
        ).fetchone()
        sent_cnt = con.execute("SELECT COUNT(*) FROM delivery_outbox WHERE status = 'SENT'").fetchone()[0]
    assert sub_row[0] == f"erased:{sub['id']}"
    assert sub_row[1] == f"erased:{sub['id']}"
    assert sub_row[2] == "UNSUBSCRIBED"
    assert sent_cnt == 1

    # Erased email can re-subscribe cleanly as a brand-new subscription
    assert store.get_subscription_by_email("privacy.first@example.com") is None
    fresh = store.upsert_pending_subscription(email="privacy.first@example.com", symbols=["TCB"], frequency="WEEKLY")
    assert fresh["id"] != sub["id"]
    assert fresh["status"] == "PENDING"


def test_pii_key_upgrade_from_hmac_to_dedicated_legacy_sent_scrub_and_dlq_scrub(tmp_path, monkeypatch):
    """Verify enc:v1h: -> enc:v1: seamless re-wrap, legacy SENT backfill scrub, DLQ scrub, and unsubscribed outbox exclusion."""
    from src.serving.alerts.store import AlertsStore

    monkeypatch.setenv("ALERTS_HMAC_SECRET", "h" * 40)
    monkeypatch.delenv("ALERTS_PII_KEY", raising=False)
    db_path = tmp_path / "alerts_upgrade.sqlite"
    store = AlertsStore(db_path)
    store.init_db()

    sub = store.upsert_pending_subscription(email="upgrade@example.com", symbols=["VCB"], frequency="DAILY")
    active = store.confirm_subscription(sub["id"])
    assert active is not None
    with sqlite3.connect(db_path) as con:
        raw_before = con.execute("SELECT email FROM subscriptions WHERE id = ?", (active["id"],)).fetchone()[0]
        # Seed a legacy pre-Phase-2 SENT row that still holds HTML + unsubscribe_url
        con.execute(
            """
            INSERT INTO delivery_outbox (
                idempotency_key, subscription_id, job_type, subject, html_body, text_body,
                unsubscribe_url, status, attempts, max_attempts, next_attempt_at, created_at, sent_at
            ) VALUES (
                'legacy_sent_1', ?, 'confirm', 'Old Confirm', '<p>secret_link</p>', 'secret_link',
                'https://api.example.com/unsub?token=old_secret', 'SENT', 1, 3,
                '2027-01-01T00:00:00+00:00', '2027-01-01T00:00:00+00:00', '2027-01-01T00:00:01+00:00'
            )
            """,
            (active["id"],),
        )
    assert raw_before.startswith("enc:v1h:")

    # Now enable dedicated ALERTS_PII_KEY -> init_db re-wraps enc:v1h: -> enc:v1: AND scrubs legacy SENT row
    monkeypatch.setenv("ALERTS_PII_KEY", "k" * 48)
    store.init_db()
    with sqlite3.connect(db_path) as con:
        raw_after = con.execute("SELECT email FROM subscriptions WHERE id = ?", (active["id"],)).fetchone()[0]
        legacy_row = con.execute(
            "SELECT html_body, text_body, unsubscribe_url FROM delivery_outbox WHERE idempotency_key = 'legacy_sent_1'"
        ).fetchone()
    assert raw_after.startswith("enc:v1:")
    assert store.get_subscription_by_id(active["id"])["email"] == "upgrade@example.com"
    assert legacy_row == ("", "", None)

    # Terminal DEAD_LETTER scrubs tokens/bodies immediately
    oid_dlq, _ = store.enqueue_email(
        idempotency_key="dlq_scrub_1",
        subscription_id=active["id"],
        job_type="preview",
        subject="Preview",
        html_body="<p>token_in_dlq</p>",
        text_body="token_in_dlq",
        unsubscribe_url="https://api.example.com/unsub?token=dlq_tok",
        max_attempts=1,
    )
    res_dlq = store.mark_outbox_failed(oid_dlq, "SMTP 550")
    assert res_dlq["status"] == "DEAD_LETTER"
    with sqlite3.connect(db_path) as con:
        dlq_row = con.execute(
            "SELECT html_body, text_body, unsubscribe_url FROM delivery_outbox WHERE id = ?", (oid_dlq,)
        ).fetchone()
    assert dlq_row == ("", "", None)

    # Regular unsubscribe deletes queued PENDING rows and excludes subscriber from claim_due_outbox
    oid_pending, _ = store.enqueue_email(
        idempotency_key="pending_before_unsub",
        subscription_id=active["id"],
        job_type="daily",
        subject="Queued Digest",
        html_body="<p>queued</p>",
        text_body="queued",
    )
    assert oid_pending > 0
    store.unsubscribe_subscription(active["id"], erase_email=False)
    assert store.claim_due_outbox(limit=10) == []


def test_manage_token_ttl_24h_and_gmail_smtp_rfc5322_deliverability():
    """Verify 24h MANAGE token TTL, RFC 5322 EMAIL_FROM validation, RFC 2822 Date, and non-.local Message-ID."""
    from src.serving.alerts.providers import EmailMessagePayload, GmailSmtpProvider
    from src.serving.alerts.tokens import TOKEN_TTL_SECONDS, TokenPurpose

    assert TOKEN_TTL_SECONDS[TokenPurpose.MANAGE] == 24 * 3600

    # Malformed EMAIL_FROM missing <...> must be rejected upfront
    with pytest.raises(ValueError, match="EMAIL_FROM"):
        GmailSmtpProvider(
            username="sender@gmail.com",
            password="app-password-16ch",
            email_from="VietBanking Lakehouse sender@gmail.com",
        )

    smtp_provider = GmailSmtpProvider(
        username="sender@gmail.com",
        password="app-password-16ch",
        email_from="VietBanking Lakehouse <sender@gmail.com>",
    )
    payload = EmailMessagePayload(
        to_email="user@gmail.com",
        subject="Digest",
        html_body="<p>Hi</p>",
        text_body="Hi",
    )
    fake_smtp = MagicMock()
    fake_smtp.__enter__.return_value = fake_smtp
    with patch("smtplib.SMTP", return_value=fake_smtp):
        msg_id = smtp_provider.send(payload)
        sent_mime = fake_smtp.send_message.call_args[0][0]
        assert sent_mime["Date"] is not None
        assert "@gmail.com>" in msg_id
        assert ".local" not in msg_id
        assert sent_mime["Message-ID"] == msg_id
