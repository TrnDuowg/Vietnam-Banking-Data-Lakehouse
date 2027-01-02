"""Reverse-ETL Email Digest & Intraday Event Alerting package (SPEC_31)."""

from .digest_builder import (
    build_cross_pillar_digest,
    render_confirm_email,
    render_digest_email,
    render_intraday_alert_email,
    render_manage_link_email,
)
from .dispatcher import (
    build_action_urls,
    compute_session_progress_ratio,
    drain_outbox,
    is_vn_trading_day,
    run_intraday_watcher,
    run_scheduled_digest,
    send_preview_digest,
)
from .providers import (
    BrevoApiProvider,
    EmailMessagePayload,
    EmailProvider,
    GmailSmtpProvider,
    MockEmailProvider,
    ResendApiProvider,
    build_email_provider,
)
from .store import (
    DEFAULT_ALERT_RULES,
    AlertsStore,
    compute_idempotency_key,
    init_alerts_db,
)
from .tokens import (
    TokenError,
    TokenPurpose,
    create_signed_token,
    get_hmac_secret,
    hash_email,
    mask_email,
    normalize_email,
    verify_signed_token,
)

__all__ = [
    "AlertsStore",
    "BrevoApiProvider",
    "DEFAULT_ALERT_RULES",
    "EmailMessagePayload",
    "EmailProvider",
    "GmailSmtpProvider",
    "MockEmailProvider",
    "ResendApiProvider",
    "TokenError",
    "TokenPurpose",
    "build_action_urls",
    "build_cross_pillar_digest",
    "build_email_provider",
    "compute_idempotency_key",
    "compute_session_progress_ratio",
    "create_signed_token",
    "drain_outbox",
    "get_hmac_secret",
    "hash_email",
    "init_alerts_db",
    "is_vn_trading_day",
    "mask_email",
    "normalize_email",
    "render_confirm_email",
    "render_digest_email",
    "render_intraday_alert_email",
    "render_manage_link_email",
    "run_intraday_watcher",
    "run_scheduled_digest",
    "send_preview_digest",
    "verify_signed_token",
]
