"""Dedicated SQLite WAL OLTP store for Reverse-ETL email subscriptions & idempotent outbox."""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from config.paths import ALERTS_SQLITE_PATH
from src.serving.alerts.tokens import (
    canonical_mailbox_hash,
    decrypt_email,
    encrypt_email,
    has_dedicated_pii_key,
    hash_email,
    is_encrypted_email,
    is_erased_email,
    is_hmac_derived_encrypted_email,
    normalize_email,
)

logger = logging.getLogger(__name__)

RETRY_BACKOFF_SECONDS: Tuple[int, ...] = (60, 300, 900)

DEFAULT_ALERT_RULES: Dict[str, Any] = {
    "price_change_pct": 3.0,
    "volume_spike_ratio": 2.0,
    "watch_negative_news": True,
    "watch_npl_news": True,
    "watch_ir_filings": True,
}

SCHEMA_DDL = """
CREATE TABLE IF NOT EXISTS subscriptions (
    id                  TEXT PRIMARY KEY,
    email               TEXT NOT NULL UNIQUE,
    email_hash          TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('PENDING', 'ACTIVE', 'PAUSED', 'UNSUBSCRIBED')),
    frequency           TEXT NOT NULL CHECK (frequency IN ('DAILY', 'WEEKLY', 'ALERTS_ONLY')),
    intraday_enabled    INTEGER NOT NULL DEFAULT 1 CHECK (intraday_enabled IN (0, 1)),
    token_version       INTEGER NOT NULL DEFAULT 1,
    created_at          TEXT NOT NULL,
    confirmed_at        TEXT,
    updated_at          TEXT NOT NULL,
    unsubscribed_at     TEXT,
    last_digest_sent_at TEXT,
    last_news_watermark TEXT
);

CREATE TABLE IF NOT EXISTS subscription_symbols (
    subscription_id     TEXT NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
    symbol              TEXT NOT NULL,
    added_at            TEXT NOT NULL,
    PRIMARY KEY (subscription_id, symbol)
);

CREATE TABLE IF NOT EXISTS alert_rules (
    subscription_id     TEXT PRIMARY KEY REFERENCES subscriptions(id) ON DELETE CASCADE,
    price_change_pct    REAL NOT NULL DEFAULT 3.0 CHECK (price_change_pct >= 0.5 AND price_change_pct <= 15.0),
    volume_spike_ratio  REAL NOT NULL DEFAULT 2.0 CHECK (volume_spike_ratio >= 1.2 AND volume_spike_ratio <= 20.0),
    watch_negative_news INTEGER NOT NULL DEFAULT 1 CHECK (watch_negative_news IN (0, 1)),
    watch_npl_news      INTEGER NOT NULL DEFAULT 1 CHECK (watch_npl_news IN (0, 1)),
    watch_ir_filings    INTEGER NOT NULL DEFAULT 1 CHECK (watch_ir_filings IN (0, 1)),
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS delivery_outbox (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key     TEXT NOT NULL UNIQUE,
    subscription_id     TEXT NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
    job_type            TEXT NOT NULL CHECK (job_type IN ('confirm', 'daily', 'weekly', 'intraday', 'preview')),
    symbol              TEXT,
    trigger_tier        TEXT,
    subject             TEXT NOT NULL,
    html_body           TEXT NOT NULL,
    text_body           TEXT NOT NULL,
    unsubscribe_url     TEXT,
    status              TEXT NOT NULL CHECK (status IN ('PENDING', 'SENDING', 'SENT', 'FAILED', 'DEAD_LETTER')),
    attempts            INTEGER NOT NULL DEFAULT 0,
    max_attempts        INTEGER NOT NULL DEFAULT 3,
    next_attempt_at     TEXT NOT NULL,
    locked_until        TEXT,
    last_error          TEXT,
    provider_message_id TEXT,
    created_at          TEXT NOT NULL,
    sent_at             TEXT
);

CREATE TABLE IF NOT EXISTS dispatch_runs (
    run_id              TEXT PRIMARY KEY,
    job_type            TEXT NOT NULL CHECK (job_type IN ('daily', 'weekly', 'intraday', 'drain_outbox')),
    started_at          TEXT NOT NULL,
    finished_at         TEXT,
    duration_seconds    REAL NOT NULL DEFAULT 0.0,
    evaluated_subs      INTEGER NOT NULL DEFAULT 0,
    enqueued_count      INTEGER NOT NULL DEFAULT 0,
    sent_count          INTEGER NOT NULL DEFAULT 0,
    failed_count        INTEGER NOT NULL DEFAULT 0,
    status              TEXT NOT NULL CHECK (status IN ('RUNNING', 'OK', 'SKIPPED_HOLIDAY', 'PARTIAL_ERROR', 'FAILED')),
    error_summary       TEXT
);

CREATE TABLE IF NOT EXISTS rate_limit_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    bucket_key          TEXT NOT NULL,
    created_at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_subs_status_freq ON subscriptions(status, frequency);
CREATE UNIQUE INDEX IF NOT EXISTS idx_subs_email_hash_unique ON subscriptions(email_hash);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON delivery_outbox(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS idx_outbox_sub_type ON delivery_outbox(subscription_id, job_type, created_at);
CREATE INDEX IF NOT EXISTS idx_runs_type_finished ON dispatch_runs(job_type, finished_at DESC);
CREATE INDEX IF NOT EXISTS idx_rl_bucket_time ON rate_limit_events(bucket_key, created_at);
"""


def compute_idempotency_key(*parts: str) -> str:
    """Deterministic SHA-256 idempotency key preventing duplicate outbound email delivery."""
    normalized = "|".join(str(p).strip() for p in parts)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _utc_now(now_utc: Optional[datetime] = None) -> datetime:
    dt = now_utc if now_utc is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utc_iso(now_utc: Optional[datetime] = None) -> str:
    return _utc_now(now_utc).isoformat()


def _dedupe_symbols(symbols: Iterable[str]) -> List[str]:
    seen = set()
    cleaned: List[str] = []
    for sym in symbols:
        token = str(sym or "").strip().upper()
        if token and token not in seen:
            seen.add(token)
            cleaned.append(token)
    return cleaned


def init_alerts_db(db_path: Optional[Path | str] = None) -> Path:
    """Initialize alerts.sqlite schema with WAL mode and required indexes."""
    store = AlertsStore(db_path)
    store.init_db()
    return store.db_path


class AlertsStore:
    """SQLite WAL repository strictly isolated from DuckDB OLAP storage."""

    def __init__(self, db_path: Optional[Path | str] = None):
        self.db_path = Path(db_path) if db_path is not None else Path(ALERTS_SQLITE_PATH)

    @contextmanager
    def _connect(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        isolation = None if immediate else ""
        con = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=isolation)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA busy_timeout = 15000;")
            con.execute("PRAGMA foreign_keys = ON;")
            con.execute("PRAGMA synchronous = NORMAL;")
            con.execute("PRAGMA secure_delete = ON;")
            if immediate:
                con.execute("BEGIN IMMEDIATE;")
            yield con
            con.commit()
        except Exception:
            if con.in_transaction:
                con.rollback()
            raise
        finally:
            con.close()

    def init_db(self) -> None:
        """Idempotently enable WAL mode, create tables/indexes, encrypt legacy PII, and scrub historical SENT/DLQ tokens."""
        with self._connect() as con:
            con.execute("PRAGMA journal_mode = WAL;")
            con.executescript(SCHEMA_DDL)
            cols = {r[1] for r in con.execute("PRAGMA table_info(delivery_outbox)").fetchall()}
            if "locked_until" not in cols:
                con.execute("ALTER TABLE delivery_outbox ADD COLUMN locked_until TEXT;")
            con.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_subs_email_hash_unique ON subscriptions(email_hash);"
            )
            con.execute("DROP INDEX IF EXISTS idx_subs_email_hash;")

        migrated = False
        dedicated_key_active = has_dedicated_pii_key()
        with self._connect(immediate=True) as con:
            sub_rows = con.execute(
                "SELECT id, email, email_hash FROM subscriptions WHERE email NOT LIKE 'erased:%'"
            ).fetchall()
            for row in sub_rows:
                raw_email = str(row["email"] or "")
                if not raw_email or is_erased_email(raw_email):
                    continue
                if not is_encrypted_email(raw_email):
                    norm_email = normalize_email(raw_email)
                    con.execute(
                        "UPDATE subscriptions SET email = ?, email_hash = ? WHERE id = ?",
                        (encrypt_email(norm_email), hash_email(norm_email), row["id"]),
                    )
                    migrated = True
                elif dedicated_key_active and is_hmac_derived_encrypted_email(raw_email):
                    try:
                        plain = decrypt_email(raw_email)
                        con.execute(
                            "UPDATE subscriptions SET email = ? WHERE id = ?",
                            (encrypt_email(plain), row["id"]),
                        )
                        migrated = True
                    except Exception:
                        logger.warning("Skipped PII key re-wrap for subscription %s", row["id"])

            scrub_cur = con.execute(
                """
                UPDATE delivery_outbox
                SET html_body = '', text_body = '', unsubscribe_url = NULL
                WHERE status IN ('SENT', 'DEAD_LETTER')
                  AND (html_body != '' OR text_body != '' OR unsubscribe_url IS NOT NULL)
                """
            )
            if scrub_cur.rowcount and scrub_cur.rowcount > 0:
                migrated = True

        if migrated:
            with self._connect() as con:
                con.execute("PRAGMA wal_checkpoint(TRUNCATE);")

    def _hydrate_subscription_row(
        self, con: sqlite3.Connection, row: sqlite3.Row
    ) -> Dict[str, Any]:
        sub_id = row["id"]
        sym_rows = con.execute(
            "SELECT symbol FROM subscription_symbols WHERE subscription_id = ? ORDER BY symbol ASC",
            (sub_id,),
        ).fetchall()
        rule_row = con.execute(
            """
            SELECT price_change_pct, volume_spike_ratio, watch_negative_news, watch_npl_news, watch_ir_filings
            FROM alert_rules WHERE subscription_id = ?
            """,
            (sub_id,),
        ).fetchone()
        if rule_row is not None:
            rules = {
                "price_change_pct": float(rule_row["price_change_pct"]),
                "volume_spike_ratio": float(rule_row["volume_spike_ratio"]),
                "watch_negative_news": bool(rule_row["watch_negative_news"]),
                "watch_npl_news": bool(rule_row["watch_npl_news"]),
                "watch_ir_filings": bool(rule_row["watch_ir_filings"]),
            }
        else:
            rules = dict(DEFAULT_ALERT_RULES)

        return {
            "id": sub_id,
            "email": decrypt_email(row["email"]),
            "email_hash": row["email_hash"],
            "status": row["status"],
            "frequency": row["frequency"],
            "intraday_enabled": bool(row["intraday_enabled"]),
            "token_version": int(row["token_version"]),
            "created_at": row["created_at"],
            "confirmed_at": row["confirmed_at"],
            "updated_at": row["updated_at"],
            "unsubscribed_at": row["unsubscribed_at"],
            "last_digest_sent_at": row["last_digest_sent_at"],
            "last_news_watermark": row["last_news_watermark"],
            "symbols": [r["symbol"] for r in sym_rows],
            "rules": rules,
        }

    def get_subscription_by_id(self, subscription_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as con:
            row = con.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
            return self._hydrate_subscription_row(con, row) if row is not None else None

    def get_subscription_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        e_hash = hash_email(email)
        with self._connect() as con:
            row = con.execute("SELECT * FROM subscriptions WHERE email_hash = ?", (e_hash,)).fetchone()
            return self._hydrate_subscription_row(con, row) if row is not None else None

    def upsert_pending_subscription(
        self,
        *,
        email: str,
        symbols: Sequence[str],
        frequency: str = "DAILY",
        intraday_enabled: bool = True,
        rules: Optional[Dict[str, Any]] = None,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Create a PENDING subscription or update PENDING/UNSUBSCRIBED while preserving ACTIVE/PAUSED intact."""
        norm_email = normalize_email(email)
        e_hash = hash_email(norm_email)
        now_str = _utc_iso(now_utc)
        cleaned_symbols = _dedupe_symbols(symbols)
        merged_rules = dict(DEFAULT_ALERT_RULES)
        if rules:
            merged_rules.update(rules)

        with self._connect(immediate=True) as con:
            existing = con.execute("SELECT * FROM subscriptions WHERE email_hash = ?", (e_hash,)).fetchone()
            if existing is not None:
                if existing["status"] in ("ACTIVE", "PAUSED"):
                    return self._hydrate_subscription_row(con, existing)
                sub_id = existing["id"]
                new_ver = int(existing["token_version"]) + 1
                con.execute(
                    """
                    UPDATE subscriptions
                    SET email = ?,
                        status = 'PENDING',
                        frequency = ?,
                        intraday_enabled = ?,
                        token_version = ?,
                        updated_at = ?,
                        unsubscribed_at = NULL
                    WHERE id = ?
                    """,
                    (encrypt_email(norm_email), frequency, int(bool(intraday_enabled)), new_ver, now_str, sub_id),
                )
            else:
                sub_id = uuid.uuid4().hex
                con.execute(
                    """
                    INSERT INTO subscriptions (
                        id, email, email_hash, status, frequency, intraday_enabled,
                        token_version, created_at, updated_at
                    ) VALUES (?, ?, ?, 'PENDING', ?, ?, 1, ?, ?)
                    """,
                    (
                        sub_id,
                        encrypt_email(norm_email),
                        e_hash,
                        frequency,
                        int(bool(intraday_enabled)),
                        now_str,
                        now_str,
                    ),
                )

            con.execute("DELETE FROM subscription_symbols WHERE subscription_id = ?", (sub_id,))
            con.executemany(
                "INSERT INTO subscription_symbols (subscription_id, symbol, added_at) VALUES (?, ?, ?)",
                [(sub_id, sym, now_str) for sym in cleaned_symbols],
            )
            con.execute(
                """
                INSERT INTO alert_rules (
                    subscription_id, price_change_pct, volume_spike_ratio,
                    watch_negative_news, watch_npl_news, watch_ir_filings, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(subscription_id) DO UPDATE SET
                    price_change_pct = excluded.price_change_pct,
                    volume_spike_ratio = excluded.volume_spike_ratio,
                    watch_negative_news = excluded.watch_negative_news,
                    watch_npl_news = excluded.watch_npl_news,
                    watch_ir_filings = excluded.watch_ir_filings,
                    updated_at = excluded.updated_at
                """,
                (
                    sub_id,
                    float(merged_rules["price_change_pct"]),
                    float(merged_rules["volume_spike_ratio"]),
                    int(bool(merged_rules["watch_negative_news"])),
                    int(bool(merged_rules["watch_npl_news"])),
                    int(bool(merged_rules["watch_ir_filings"])),
                    now_str,
                ),
            )
            row = con.execute("SELECT * FROM subscriptions WHERE id = ?", (sub_id,)).fetchone()
            if row is None:
                raise RuntimeError(f"Failed to reload upserted subscription {sub_id}")
            return self._hydrate_subscription_row(con, row)

    def confirm_subscription(
        self,
        subscription_id: str,
        *,
        expected_token_version: Optional[int] = None,
        now_utc: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """Atomically activate a subscription with optional CAS token_version check."""
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            if expected_token_version is not None:
                cur = con.execute(
                    """
                    UPDATE subscriptions
                    SET status = 'ACTIVE',
                        confirmed_at = COALESCE(confirmed_at, ?),
                        updated_at = ?,
                        unsubscribed_at = NULL,
                        token_version = token_version + 1
                    WHERE id = ? AND token_version = ?
                    """,
                    (now_str, now_str, subscription_id, int(expected_token_version)),
                )
            else:
                cur = con.execute(
                    """
                    UPDATE subscriptions
                    SET status = 'ACTIVE',
                        confirmed_at = COALESCE(confirmed_at, ?),
                        updated_at = ?,
                        unsubscribed_at = NULL,
                        token_version = token_version + 1
                    WHERE id = ?
                    """,
                    (now_str, now_str, subscription_id),
                )
            if cur.rowcount != 1:
                return None
            row = con.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
            return self._hydrate_subscription_row(con, row) if row is not None else None

    def update_subscription(
        self,
        subscription_id: str,
        *,
        symbols: Optional[Sequence[str]] = None,
        frequency: Optional[str] = None,
        intraday_enabled: Optional[bool] = None,
        status: Optional[str] = None,
        rules: Optional[Dict[str, Any]] = None,
        now_utc: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """Patch subscriber preferences, symbols, status, and alert rules atomically."""
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            existing = con.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
            if existing is None:
                return None

            new_freq = frequency if frequency is not None else existing["frequency"]
            new_intraday = (
                int(bool(intraday_enabled))
                if intraday_enabled is not None
                else int(existing["intraday_enabled"])
            )
            new_status = status if status is not None else existing["status"]

            con.execute(
                """
                UPDATE subscriptions
                SET frequency = ?, intraday_enabled = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_freq, new_intraday, new_status, now_str, subscription_id),
            )

            if symbols is not None:
                cleaned_symbols = _dedupe_symbols(symbols)
                con.execute("DELETE FROM subscription_symbols WHERE subscription_id = ?", (subscription_id,))
                con.executemany(
                    "INSERT INTO subscription_symbols (subscription_id, symbol, added_at) VALUES (?, ?, ?)",
                    [(subscription_id, sym, now_str) for sym in cleaned_symbols],
                )

            if rules:
                cur_rule = con.execute(
                    "SELECT * FROM alert_rules WHERE subscription_id = ?", (subscription_id,)
                ).fetchone()
                merged = dict(DEFAULT_ALERT_RULES)
                if cur_rule is not None:
                    merged.update(
                        {
                            "price_change_pct": float(cur_rule["price_change_pct"]),
                            "volume_spike_ratio": float(cur_rule["volume_spike_ratio"]),
                            "watch_negative_news": bool(cur_rule["watch_negative_news"]),
                            "watch_npl_news": bool(cur_rule["watch_npl_news"]),
                            "watch_ir_filings": bool(cur_rule["watch_ir_filings"]),
                        }
                    )
                merged.update({k: v for k, v in rules.items() if v is not None})
                con.execute(
                    """
                    INSERT INTO alert_rules (
                        subscription_id, price_change_pct, volume_spike_ratio,
                        watch_negative_news, watch_npl_news, watch_ir_filings, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(subscription_id) DO UPDATE SET
                        price_change_pct = excluded.price_change_pct,
                        volume_spike_ratio = excluded.volume_spike_ratio,
                        watch_negative_news = excluded.watch_negative_news,
                        watch_npl_news = excluded.watch_npl_news,
                        watch_ir_filings = excluded.watch_ir_filings,
                        updated_at = excluded.updated_at
                    """,
                    (
                        subscription_id,
                        float(merged["price_change_pct"]),
                        float(merged["volume_spike_ratio"]),
                        int(bool(merged["watch_negative_news"])),
                        int(bool(merged["watch_npl_news"])),
                        int(bool(merged["watch_ir_filings"])),
                        now_str,
                    ),
                )

            row = con.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
            return self._hydrate_subscription_row(con, row) if row is not None else None

    def unsubscribe_subscription(
        self,
        subscription_id: str,
        *,
        erase_email: bool = False,
        now_utc: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """Idempotently unsubscribe, revoke prior tokens, cancel queued outbox items, and optionally erase PII."""
        now_str = _utc_iso(now_utc)
        did_erase = False
        with self._connect(immediate=True) as con:
            existing = con.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
            if existing is None:
                return None

            already_erased = is_erased_email(existing["email"])
            if erase_email and not already_erased:
                mbox_hash: Optional[str] = None
                try:
                    plain_email = decrypt_email(existing["email"])
                    if plain_email:
                        mbox_hash = canonical_mailbox_hash(plain_email)
                except Exception:
                    mbox_hash = None

                tombstone = f"erased:{subscription_id}"
                con.execute(
                    """
                    UPDATE subscriptions
                    SET email = ?,
                        email_hash = ?,
                        status = 'UNSUBSCRIBED',
                        unsubscribed_at = COALESCE(unsubscribed_at, ?),
                        updated_at = ?,
                        token_version = token_version + 1
                    WHERE id = ?
                    """,
                    (tombstone, tombstone, now_str, now_str, subscription_id),
                )
                con.execute("DELETE FROM subscription_symbols WHERE subscription_id = ?", (subscription_id,))
                con.execute("DELETE FROM alert_rules WHERE subscription_id = ?", (subscription_id,))
                con.execute(
                    "DELETE FROM delivery_outbox WHERE subscription_id = ? AND status IN ('PENDING', 'FAILED', 'SENDING')",
                    (subscription_id,),
                )
                con.execute(
                    """
                    UPDATE delivery_outbox
                    SET subject = '[ERASED]',
                        symbol = NULL,
                        last_error = NULL,
                        html_body = '',
                        text_body = '',
                        unsubscribe_url = NULL
                    WHERE subscription_id = ?
                    """,
                    (subscription_id,),
                )
                con.execute("DELETE FROM rate_limit_events WHERE bucket_key = ?", (f"preview:{subscription_id}",))
                if mbox_hash:
                    con.execute("DELETE FROM rate_limit_events WHERE bucket_key = ?", (f"confirm_box:{mbox_hash}",))
                did_erase = True
            elif existing["status"] != "UNSUBSCRIBED":
                con.execute(
                    """
                    UPDATE subscriptions
                    SET status = 'UNSUBSCRIBED',
                        unsubscribed_at = ?,
                        updated_at = ?,
                        token_version = token_version + 1
                    WHERE id = ?
                    """,
                    (now_str, now_str, subscription_id),
                )
                con.execute(
                    "DELETE FROM delivery_outbox WHERE subscription_id = ? AND status IN ('PENDING', 'FAILED')",
                    (subscription_id,),
                )
            row = con.execute("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,)).fetchone()
            hydrated = self._hydrate_subscription_row(con, row) if row is not None else None

        if did_erase:
            with self._connect() as con:
                con.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        return hydrated

    def update_digest_watermark(
        self,
        subscription_id: str,
        *,
        last_digest_sent_at: Optional[str] = None,
        last_news_watermark: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> None:
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            con.execute(
                """
                UPDATE subscriptions
                SET last_digest_sent_at = COALESCE(?, last_digest_sent_at),
                    last_news_watermark = COALESCE(?, last_news_watermark),
                    updated_at = ?
                WHERE id = ?
                """,
                (last_digest_sent_at, last_news_watermark, now_str, subscription_id),
            )

    def list_active_subscriptions(
        self,
        *,
        frequencies: Optional[Sequence[str]] = None,
        intraday_only: bool = False,
    ) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM subscriptions WHERE status = 'ACTIVE'"
        params: List[Any] = []
        if frequencies:
            placeholders = ",".join("?" for _ in frequencies)
            sql += f" AND frequency IN ({placeholders})"
            params.extend(frequencies)
        if intraday_only:
            sql += " AND intraday_enabled = 1"
        sql += " ORDER BY created_at ASC"

        with self._connect() as con:
            rows = con.execute(sql, params).fetchall()
            hydrated_subs: List[Dict[str, Any]] = []
            for row in rows:
                try:
                    hydrated_subs.append(self._hydrate_subscription_row(con, row))
                except Exception:
                    logger.warning("Skipping subscription %s due to PII decryption error.", row["id"])
            return hydrated_subs

    def enqueue_email(
        self,
        *,
        idempotency_key: str,
        subscription_id: str,
        job_type: str,
        subject: str,
        html_body: str,
        text_body: str,
        symbol: Optional[str] = None,
        trigger_tier: Optional[str] = None,
        unsubscribe_url: Optional[str] = None,
        max_attempts: int = 3,
        now_utc: Optional[datetime] = None,
    ) -> Tuple[int, bool]:
        """Idempotently enqueue an outbound email into delivery_outbox. Returns (row_id, inserted)."""
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            cur = con.execute(
                """
                INSERT OR IGNORE INTO delivery_outbox (
                    idempotency_key, subscription_id, job_type, symbol, trigger_tier,
                    subject, html_body, text_body, unsubscribe_url,
                    status, attempts, max_attempts, next_attempt_at, locked_until, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', 0, ?, ?, NULL, ?)
                """,
                (
                    idempotency_key,
                    subscription_id,
                    job_type,
                    symbol,
                    trigger_tier,
                    subject,
                    html_body,
                    text_body,
                    unsubscribe_url,
                    int(max_attempts),
                    now_str,
                    now_str,
                ),
            )
            inserted = cur.rowcount == 1
            if inserted and cur.lastrowid:
                return int(cur.lastrowid), True
            existing = con.execute(
                "SELECT id FROM delivery_outbox WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            return (int(existing["id"]) if existing else 0), False

    def has_outbox_key(self, idempotency_key: str) -> bool:
        with self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM delivery_outbox WHERE idempotency_key = ? LIMIT 1",
                (idempotency_key,),
            ).fetchone()
            return row is not None

    def claim_due_outbox(
        self,
        *,
        limit: int = 100,
        outbox_id: Optional[int] = None,
        lease_seconds: int = 120,
        now_utc: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Atomically claim due outbox rows into SENDING with lease_seconds to prevent concurrent double-sends."""
        now_dt = _utc_now(now_utc)
        now_str = now_dt.isoformat()
        lease_until = (now_dt + timedelta(seconds=int(lease_seconds))).isoformat()

        with self._connect(immediate=True) as con:
            if outbox_id is not None:
                rows = con.execute(
                    """
                    SELECT o.*, s.email AS to_email, s.email_hash AS email_hash
                    FROM delivery_outbox o
                    JOIN subscriptions s ON s.id = o.subscription_id
                    WHERE o.id = ?
                      AND s.status != 'UNSUBSCRIBED'
                      AND s.email NOT LIKE 'erased:%'
                      AND (o.job_type = 'confirm' OR s.status = 'ACTIVE')
                      AND (
                        (o.status IN ('PENDING', 'FAILED') AND o.next_attempt_at <= ?)
                        OR (o.status = 'SENDING' AND (o.locked_until IS NULL OR o.locked_until <= ?))
                      )
                    LIMIT 1
                    """,
                    (int(outbox_id), now_str, now_str),
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT o.*, s.email AS to_email, s.email_hash AS email_hash
                    FROM delivery_outbox o
                    JOIN subscriptions s ON s.id = o.subscription_id
                    WHERE s.status != 'UNSUBSCRIBED'
                      AND s.email NOT LIKE 'erased:%'
                      AND (o.job_type = 'confirm' OR s.status = 'ACTIVE')
                      AND (
                        (o.status IN ('PENDING', 'FAILED') AND o.next_attempt_at <= ?)
                        OR (o.status = 'SENDING' AND (o.locked_until IS NULL OR o.locked_until <= ?))
                      )
                    ORDER BY o.id ASC
                    LIMIT ?
                    """,
                    (now_str, now_str, int(limit)),
                ).fetchall()

            if not rows:
                return []

            hydrated: List[Dict[str, Any]] = []
            claimed_ids: List[int] = []
            for r in rows:
                item = dict(r)
                try:
                    plain_to = decrypt_email(item.get("to_email"))
                except Exception:
                    logger.warning("Skipping outbox row %s due to PII decryption error.", item["id"])
                    continue
                if not plain_to:
                    continue
                item["to_email"] = plain_to
                hydrated.append(item)
                claimed_ids.append(int(item["id"]))

            if not claimed_ids:
                return []

            placeholders = ",".join("?" for _ in claimed_ids)
            con.execute(
                f"""
                UPDATE delivery_outbox
                SET status = 'SENDING', locked_until = ?
                WHERE id IN ({placeholders})
                """,
                [lease_until, *claimed_ids],
            )
            return hydrated

    def mark_outbox_sent(
        self,
        outbox_id: int,
        provider_message_id: str,
        *,
        now_utc: Optional[datetime] = None,
    ) -> None:
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            con.execute(
                """
                UPDATE delivery_outbox
                SET status = 'SENT',
                    attempts = attempts + 1,
                    provider_message_id = ?,
                    html_body = '',
                    text_body = '',
                    unsubscribe_url = NULL,
                    locked_until = NULL,
                    last_error = NULL,
                    sent_at = ?
                WHERE id = ?
                """,
                (provider_message_id, now_str, int(outbox_id)),
            )

    def mark_outbox_failed(
        self,
        outbox_id: int,
        error_message: str,
        *,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Increment attempts and schedule exponential backoff or move to DEAD_LETTER."""
        now_dt = _utc_now(now_utc)
        with self._connect(immediate=True) as con:
            row = con.execute(
                """
                SELECT o.attempts, o.max_attempts, s.status AS sub_status, s.email AS sub_email
                FROM delivery_outbox o
                JOIN subscriptions s ON s.id = o.subscription_id
                WHERE o.id = ?
                """,
                (int(outbox_id),),
            ).fetchone()
            if row is None:
                raise KeyError(f"Outbox row {outbox_id} not found")
            if row["sub_status"] == "UNSUBSCRIBED" or is_erased_email(row["sub_email"]):
                con.execute("DELETE FROM delivery_outbox WHERE id = ?", (int(outbox_id),))
                return {
                    "id": int(outbox_id),
                    "status": "CANCELLED",
                    "attempts": int(row["attempts"]),
                    "next_attempt_at": now_dt.isoformat(),
                }

            new_attempts = int(row["attempts"]) + 1
            max_attempts = int(row["max_attempts"])
            if new_attempts >= max_attempts:
                new_status = "DEAD_LETTER"
                next_at = now_dt.isoformat()
                con.execute(
                    """
                    UPDATE delivery_outbox
                    SET status = ?,
                        attempts = ?,
                        next_attempt_at = ?,
                        html_body = '',
                        text_body = '',
                        unsubscribe_url = NULL,
                        locked_until = NULL,
                        last_error = ?
                    WHERE id = ?
                    """,
                    (new_status, new_attempts, next_at, str(error_message)[:500], int(outbox_id)),
                )
            else:
                new_status = "FAILED"
                backoff_idx = min(new_attempts - 1, len(RETRY_BACKOFF_SECONDS) - 1)
                next_at = (now_dt + timedelta(seconds=RETRY_BACKOFF_SECONDS[backoff_idx])).isoformat()
                con.execute(
                    """
                    UPDATE delivery_outbox
                    SET status = ?,
                        attempts = ?,
                        next_attempt_at = ?,
                        locked_until = NULL,
                        last_error = ?
                    WHERE id = ?
                    """,
                    (new_status, new_attempts, next_at, str(error_message)[:500], int(outbox_id)),
                )
            return {
                "id": int(outbox_id),
                "status": new_status,
                "attempts": new_attempts,
                "next_attempt_at": next_at,
            }

    def count_sent_today_utc(
        self,
        *,
        job_type: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> int:
        day_start = _utc_now(now_utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        with self._connect() as con:
            if job_type is not None:
                row = con.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM delivery_outbox
                    WHERE status = 'SENT' AND job_type = ? AND sent_at >= ?
                    """,
                    (job_type, day_start),
                ).fetchone()
            else:
                row = con.execute(
                    "SELECT COUNT(*) AS cnt FROM delivery_outbox WHERE status = 'SENT' AND sent_at >= ?",
                    (day_start,),
                ).fetchone()
            return int(row["cnt"]) if row else 0

    def list_delivery_history(self, subscription_id: str, limit: int = 10) -> List[Dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT id, job_type, symbol, trigger_tier, subject, status, attempts, created_at, sent_at
                FROM delivery_outbox
                WHERE subscription_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (subscription_id, int(limit)),
            ).fetchall()
            return [dict(r) for r in rows]

    def start_dispatch_run(self, job_type: str, *, now_utc: Optional[datetime] = None) -> str:
        run_id = uuid.uuid4().hex
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            con.execute(
                """
                INSERT INTO dispatch_runs (run_id, job_type, started_at, status)
                VALUES (?, ?, ?, 'RUNNING')
                """,
                (run_id, job_type, now_str),
            )
        return run_id

    def finish_dispatch_run(
        self,
        run_id: str,
        *,
        status: str,
        duration_seconds: float,
        evaluated_subs: int = 0,
        enqueued_count: int = 0,
        sent_count: int = 0,
        failed_count: int = 0,
        error_summary: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> None:
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            con.execute(
                """
                UPDATE dispatch_runs
                SET finished_at = ?,
                    duration_seconds = ?,
                    evaluated_subs = ?,
                    enqueued_count = ?,
                    sent_count = ?,
                    failed_count = ?,
                    status = ?,
                    error_summary = ?
                WHERE run_id = ?
                """,
                (
                    now_str,
                    float(duration_seconds),
                    int(evaluated_subs),
                    int(enqueued_count),
                    int(sent_count),
                    int(failed_count),
                    status,
                    error_summary[:500] if error_summary else None,
                    run_id,
                ),
            )

    def record_rate_limit_event(
        self, bucket_key: str, *, now_utc: Optional[datetime] = None
    ) -> None:
        now_str = _utc_iso(now_utc)
        with self._connect(immediate=True) as con:
            con.execute(
                "INSERT INTO rate_limit_events (bucket_key, created_at) VALUES (?, ?)",
                (bucket_key, now_str),
            )

    def count_rate_limit_events(
        self,
        bucket_key: str,
        *,
        window_seconds: int = 86400,
        now_utc: Optional[datetime] = None,
    ) -> int:
        cutoff = (_utc_now(now_utc) - timedelta(seconds=int(window_seconds))).isoformat()
        with self._connect() as con:
            row = con.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM rate_limit_events
                WHERE bucket_key = ? AND created_at >= ?
                """,
                (bucket_key, cutoff),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def reserve_rate_limit_slot(
        self,
        bucket_key: str,
        *,
        max_count: int,
        window_seconds: int = 86400,
        now_utc: Optional[datetime] = None,
    ) -> Tuple[bool, int]:
        """Atomically check quota and record an event in one BEGIN IMMEDIATE transaction.

        Returns (allowed, count_after_if_allowed_else_current_count).
        """
        now_dt = _utc_now(now_utc)
        now_str = now_dt.isoformat()
        cutoff = (now_dt - timedelta(seconds=int(window_seconds))).isoformat()
        prune_cutoff = (now_dt - timedelta(days=7)).isoformat()

        with self._connect(immediate=True) as con:
            con.execute("DELETE FROM rate_limit_events WHERE created_at < ?", (prune_cutoff,))
            row = con.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM rate_limit_events
                WHERE bucket_key = ? AND created_at >= ?
                """,
                (bucket_key, cutoff),
            ).fetchone()
            current = int(row["cnt"]) if row else 0
            if current >= int(max_count):
                return False, current
            con.execute(
                "INSERT INTO rate_limit_events (bucket_key, created_at) VALUES (?, ?)",
                (bucket_key, now_str),
            )
            return True, current + 1

    def prune_stale_records(self, *, now_utc: Optional[datetime] = None) -> None:
        """Prune old rate_limit_events (> 7d) and scrub bodies/tokens from terminal SENT/DEAD_LETTER outbox rows."""
        now_dt = _utc_now(now_utc)
        rl_cutoff = (now_dt - timedelta(days=7)).isoformat()
        with self._connect(immediate=True) as con:
            con.execute("DELETE FROM rate_limit_events WHERE created_at < ?", (rl_cutoff,))
            con.execute(
                """
                UPDATE delivery_outbox
                SET html_body = '', text_body = '', unsubscribe_url = NULL
                WHERE status IN ('SENT', 'DEAD_LETTER')
                  AND (html_body != '' OR text_body != '' OR unsubscribe_url IS NOT NULL)
                """
            )
