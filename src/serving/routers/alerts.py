"""FastAPI Router for Reverse-ETL Email Subscriptions & Intraday Alerting (/api/v1/alerts/*)."""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import urlencode

import anyio
from fastapi import APIRouter, BackgroundTasks, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from config.paths import ALERTS_SQLITE_PATH, DUCKDB_LAKEHOUSE_PATH
from src.layer1_bronze_ingestion.market_collector import ALL_BANKING_SYMBOLS
from src.serving.alerts.digest_builder import (
    get_api_base_url,
    get_web_base_url,
    render_confirm_email,
    render_manage_link_email,
)
from src.serving.alerts.dispatcher import (
    DailyQuotaExceededError,
    drain_outbox,
    get_confirm_daily_quota_cap,
    send_preview_digest,
)
from src.serving.alerts.providers import EmailProvider, build_email_provider
from src.serving.alerts.store import (
    DEFAULT_ALERT_RULES,
    AlertsStore,
    compute_idempotency_key,
)
from src.serving.alerts.tokens import (
    TokenError,
    TokenPurpose,
    canonical_mailbox_hash,
    create_signed_token,
    hash_email,
    mask_email,
    normalize_email,
    sanitize_error_for_log,
    verify_signed_token,
)
from src.serving.routers.dependencies import get_client_ip, limiter
from src.serving.schemas import ProblemDetails

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/alerts", tags=["Email Alerts & Reverse-ETL"])

CANONICAL_BANK_SET = frozenset(ALL_BANKING_SYMBOLS)
MAX_SUBSCRIPTION_SYMBOLS = 10
MAX_CONFIRM_PER_DAY = 3
MAX_CONFIRM_PER_IP_DAY = 10
MAX_PREVIEW_PER_DAY = 3

_EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")
_INITIALIZED_DB_PATHS: set[Path] = set()


def get_alerts_store() -> AlertsStore:
    db_path = Path(ALERTS_SQLITE_PATH).resolve()
    store = AlertsStore(db_path)
    if db_path not in _INITIALIZED_DB_PATHS:
        store.init_db()
        _INITIALIZED_DB_PATHS.add(db_path)
    return store


def get_email_provider() -> EmailProvider:
    return build_email_provider()


def get_alerts_duckdb_path() -> Path:
    return Path(DUCKDB_LAKEHOUSE_PATH)


def _no_store_json(content: Dict[str, Any], status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=content,
        headers={
            "Cache-Control": "no-store, private",
            "Pragma": "no-cache",
            "Vary": "X-Alert-Token",
        },
    )


def _drain_single_outbox_safe(store: AlertsStore, outbox_id: int, sub_hash_prefix: str) -> None:
    """Drain one outbox item inside BackgroundTasks so public 202 routes have constant latency."""
    try:
        drain_outbox(store, get_email_provider(), outbox_id=outbox_id)
    except Exception as exc:
        logger.warning(
            "Background email drain deferred for sub_hash=%s: %s",
            sub_hash_prefix,
            sanitize_error_for_log(exc),
        )


def _parse_strict_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1"):
            return True
        if low in ("false", "0"):
            return False
    return None
def _problem(
    request: Request,
    status_code: int,
    title: str,
    detail: str,
    code: str,
    field_errors: Optional[dict] = None,
) -> JSONResponse:
    body = ProblemDetails(
        type=f"https://httpstatuses.com/{status_code}",
        title=title,
        status=status_code,
        detail=detail,
        instance=request.url.path,
        code=code,
        timestamp=datetime.now(timezone.utc).isoformat(),
        fieldErrors=field_errors,
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(exclude_none=True),
        media_type="application/problem+json",
    )


def _validate_symbols(symbols: List[str]) -> Optional[str]:
    if not symbols:
        return "Vui lòng chọn ít nhất 1 mã ngân hàng."
    deduped = list(dict.fromkeys(str(s or "").strip().upper() for s in symbols if str(s or "").strip()))
    if not deduped:
        return "Vui lòng chọn ít nhất 1 mã ngân hàng."
    if len(deduped) > MAX_SUBSCRIPTION_SYMBOLS:
        return f"Tối đa {MAX_SUBSCRIPTION_SYMBOLS} mã ngân hàng cho mỗi đăng ký."
    invalid = [s for s in deduped if s not in CANONICAL_BANK_SET]
    if invalid:
        return f"Mã ngân hàng không thuộc danh sách 27 ngân hàng niêm yết: {', '.join(invalid)}."
    return None


def _validate_email_format(email: str) -> Optional[str]:
    norm = normalize_email(email)
    if not norm or len(norm) > 254 or any(c in norm for c in ("\r", "\n", "\x00")):
        return "Địa chỉ email không hợp lệ."
    if not _EMAIL_REGEX.match(norm):
        return "Địa chỉ email không đúng định dạng."
    return None


def _verify_subscription_token(
    store: AlertsStore,
    token: str,
    *,
    expected_purpose: Optional[TokenPurpose] = None,
    allowed_purposes: Optional[tuple[TokenPurpose, ...]] = None,
    allow_idempotent_unsubscribed: bool = False,
) -> Dict[str, Any]:
    payload = verify_signed_token(
        token,
        expected_purpose=expected_purpose,
        allowed_purposes=allowed_purposes,
    )
    sub = store.get_subscription_by_id(str(payload["sid"]))
    if sub is None:
        raise TokenError("TOKEN_REVOKED", "Đăng ký không tồn tại hoặc đã bị thu hồi.", status_code=401)
    if int(sub["token_version"]) != int(payload["v"]):
        if (
            allow_idempotent_unsubscribed
            and sub["status"] == "UNSUBSCRIBED"
            and int(sub["token_version"]) == int(payload["v"]) + 1
        ):
            return sub
        raise TokenError("TOKEN_REVOKED", "Liên kết xác thực đã được sử dụng hoặc bị thu hồi.", status_code=401)
    return sub


def _build_manage_payload(store: AlertsStore, sub: Dict[str, Any]) -> Dict[str, Any]:
    used_preview = store.count_rate_limit_events(f"preview:{sub['id']}", window_seconds=86400)
    return {
        "status": sub["status"],
        "email_masked": mask_email(sub["email"]),
        "symbols": sub["symbols"],
        "frequency": sub["frequency"],
        "intraday_enabled": sub["intraday_enabled"],
        "rules": sub["rules"],
        "confirmed_at": sub["confirmed_at"],
        "last_digest_sent_at": sub["last_digest_sent_at"],
        "preview_remaining_today": max(0, MAX_PREVIEW_PER_DAY - used_preview),
        "delivery_history": store.list_delivery_history(sub["id"], limit=10),
    }


class AlertRulesPayload(BaseModel):
    price_change_pct: float = Field(default=3.0, ge=0.5, le=15.0)
    volume_spike_ratio: float = Field(default=2.0, ge=1.2, le=20.0)
    watch_negative_news: bool = True
    watch_npl_news: bool = True
    watch_ir_filings: bool = True


class AlertRulesPatchPayload(BaseModel):
    price_change_pct: Optional[float] = Field(default=None, ge=0.5, le=15.0)
    volume_spike_ratio: Optional[float] = Field(default=None, ge=1.2, le=20.0)
    watch_negative_news: Optional[bool] = None
    watch_npl_news: Optional[bool] = None
    watch_ir_filings: Optional[bool] = None


class SubscribeRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    symbols: List[str] = Field(default_factory=list)
    frequency: Literal["DAILY", "WEEKLY", "ALERTS_ONLY"] = "DAILY"
    intraday_enabled: bool = True
    rules: Optional[AlertRulesPayload] = None


class TokenRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=2048)


class ManageLinkRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)


class ManagePatchRequest(BaseModel):
    token: Optional[str] = Field(default=None, min_length=10, max_length=2048)
    symbols: Optional[List[str]] = None
    frequency: Optional[Literal["DAILY", "WEEKLY", "ALERTS_ONLY"]] = None
    intraday_enabled: Optional[bool] = None
    status: Optional[Literal["ACTIVE", "PAUSED"]] = None
    rules: Optional[AlertRulesPatchPayload] = None


@router.get("/public-config")
@limiter.limit("60/minute")
def get_public_config(request: Request):
    """Return public configuration, defaults, and Vietnam ICT schedules for email alerting UI."""
    return {
        "enabled": True,
        "max_symbols": MAX_SUBSCRIPTION_SYMBOLS,
        "default_rules": dict(DEFAULT_ALERT_RULES),
        "schedules_ict": {
            "morning_digest": "07:30 T2–T6",
            "weekly_digest": "07:30 Thứ 2",
            "intraday_watcher": "09:30–14:45 T2–T6 (mỗi 30 phút)",
        },
    }


@router.post("/subscriptions", status_code=202)
@limiter.limit("5/minute")
def create_subscription(
    request: Request,
    payload: SubscribeRequest,
    background_tasks: BackgroundTasks,
):
    """Register or re-verify an email subscription using anti-enumeration 202 Double Opt-in."""
    email_err = _validate_email_format(payload.email)
    if email_err:
        return _problem(request, 422, "Invalid Email", email_err, code="INVALID_EMAIL")

    sym_err = _validate_symbols(payload.symbols)
    if sym_err:
        return _problem(request, 422, "Invalid Symbols", sym_err, code="INVALID_SYMBOLS")

    store = get_alerts_store()
    norm_email = normalize_email(payload.email)
    e_hash = hash_email(norm_email)
    mailbox_hash = canonical_mailbox_hash(norm_email)
    client_ip = get_client_ip(request) or "unknown"
    ip_hash = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:24]

    # Separate confirm budget to protect verified subscribers' daily quota from unauthenticated exhaustion
    if store.count_sent_today_utc(job_type="confirm") >= get_confirm_daily_quota_cap():
        return _problem(
            request,
            429,
            "Too Many Requests",
            "Hệ thống tạm đạt giới hạn gửi email xác nhận trong ngày. Vui lòng thử lại vào ngày mai.",
            code="RATE_LIMITED",
        )

    ip_ok, _ = store.reserve_rate_limit_slot(
        f"confirm_ip:{ip_hash}", max_count=MAX_CONFIRM_PER_IP_DAY, window_seconds=86400
    )
    if not ip_ok:
        return _problem(
            request,
            429,
            "Too Many Requests",
            "Thiết bị của bạn đã vượt giới hạn số lần đăng ký trong 24 giờ.",
            code="RATE_LIMITED",
        )

    box_ok, _ = store.reserve_rate_limit_slot(
        f"confirm_box:{mailbox_hash}", max_count=MAX_CONFIRM_PER_DAY, window_seconds=86400
    )
    if not box_ok:
        return _problem(
            request,
            429,
            "Too Many Requests",
            "Địa chỉ email này đã vượt giới hạn 3 lần gửi liên kết xác nhận trong 24 giờ.",
            code="RATE_LIMITED",
        )

    existing = store.get_subscription_by_email(norm_email)
    rules_dict = payload.rules.model_dump() if payload.rules is not None else dict(DEFAULT_ALERT_RULES)

    web_base = get_web_base_url()
    api_base = get_api_base_url()
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)

    if existing is not None and existing["status"] in ("ACTIVE", "PAUSED"):
        # Anti-enumeration: preserve verified ACTIVE/PAUSED config and send manage link instead
        sub = existing
        manage_tok = create_signed_token(sub["id"], TokenPurpose.MANAGE, sub["token_version"])
        unsub_tok = create_signed_token(sub["id"], TokenPurpose.UNSUBSCRIBE, sub["token_version"])
        manage_url = f"{web_base}/alerts/manage?{urlencode({'token': manage_tok})}"
        web_unsub = f"{web_base}/alerts/unsubscribe?{urlencode({'token': unsub_tok})}"
        api_unsub = f"{api_base}/api/v1/alerts/unsubscribe?{urlencode({'token': unsub_tok})}"
        rendered = render_manage_link_email(
            symbols=sub["symbols"],
            manage_url=manage_url,
            unsubscribe_url=web_unsub,
        )
    else:
        sub = store.upsert_pending_subscription(
            email=norm_email,
            symbols=payload.symbols,
            frequency=payload.frequency,
            intraday_enabled=payload.intraday_enabled,
            rules=rules_dict,
        )
        confirm_tok = create_signed_token(sub["id"], TokenPurpose.CONFIRM, sub["token_version"])
        unsub_tok = create_signed_token(sub["id"], TokenPurpose.UNSUBSCRIBE, sub["token_version"])
        confirm_url = f"{web_base}/alerts/confirm?{urlencode({'token': confirm_tok})}"
        web_unsub = f"{web_base}/alerts/unsubscribe?{urlencode({'token': unsub_tok})}"
        api_unsub = f"{api_base}/api/v1/alerts/unsubscribe?{urlencode({'token': unsub_tok})}"
        rendered = render_confirm_email(
            symbols=sub["symbols"],
            frequency=sub["frequency"],
            confirm_url=confirm_url,
            unsubscribe_url=web_unsub,
        )

    idem_key = compute_idempotency_key("CONFIRM", sub["id"], str(now_ms))
    outbox_id, _ = store.enqueue_email(
        idempotency_key=idem_key,
        subscription_id=sub["id"],
        job_type="confirm",
        subject=rendered["subject"],
        html_body=rendered["html_body"],
        text_body=rendered["text_body"],
        unsubscribe_url=api_unsub,
    )
    background_tasks.add_task(_drain_single_outbox_safe, store, outbox_id, e_hash[:12])

    return JSONResponse(
        status_code=202,
        content={
            "status": "verification_sent",
            "message": "Vui lòng kiểm tra hộp thư để xác nhận đăng ký trong 24 giờ.",
        },
    )


@router.post("/manage-link", status_code=202)
@limiter.limit("5/minute")
def request_manage_link(
    request: Request,
    payload: ManageLinkRequest,
    background_tasks: BackgroundTasks,
):
    """Send a fresh 24h Magic Link for ACTIVE/PAUSED subscribers using anti-enumeration 202 semantics."""
    email_err = _validate_email_format(payload.email)
    if email_err:
        return _problem(request, 422, "Invalid Email", email_err, code="INVALID_EMAIL")

    store = get_alerts_store()
    norm_email = normalize_email(payload.email)
    e_hash = hash_email(norm_email)
    mailbox_hash = canonical_mailbox_hash(norm_email)
    client_ip = get_client_ip(request) or "unknown"
    ip_hash = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:24]

    if store.count_sent_today_utc(job_type="confirm") >= get_confirm_daily_quota_cap():
        return _problem(
            request,
            429,
            "Too Many Requests",
            "Hệ thống tạm đạt giới hạn gửi liên kết xác thực trong ngày. Vui lòng thử lại vào ngày mai.",
            code="RATE_LIMITED",
        )

    ip_ok, _ = store.reserve_rate_limit_slot(
        f"confirm_ip:{ip_hash}", max_count=MAX_CONFIRM_PER_IP_DAY, window_seconds=86400
    )
    if not ip_ok:
        return _problem(
            request,
            429,
            "Too Many Requests",
            "Thiết bị của bạn đã vượt giới hạn số lần yêu cầu trong 24 giờ.",
            code="RATE_LIMITED",
        )

    box_ok, _ = store.reserve_rate_limit_slot(
        f"confirm_box:{mailbox_hash}", max_count=MAX_CONFIRM_PER_DAY, window_seconds=86400
    )
    if not box_ok:
        return _problem(
            request,
            429,
            "Too Many Requests",
            "Địa chỉ email này đã vượt giới hạn 3 lần gửi liên kết xác thực trong 24 giờ.",
            code="RATE_LIMITED",
        )

    existing = store.get_subscription_by_email(norm_email)
    if existing is not None and existing["status"] in ("ACTIVE", "PAUSED"):
        web_base = get_web_base_url()
        api_base = get_api_base_url()
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        manage_tok = create_signed_token(existing["id"], TokenPurpose.MANAGE, existing["token_version"])
        unsub_tok = create_signed_token(existing["id"], TokenPurpose.UNSUBSCRIBE, existing["token_version"])
        manage_url = f"{web_base}/alerts/manage?{urlencode({'token': manage_tok})}"
        web_unsub = f"{web_base}/alerts/unsubscribe?{urlencode({'token': unsub_tok})}"
        api_unsub = f"{api_base}/api/v1/alerts/unsubscribe?{urlencode({'token': unsub_tok})}"
        rendered = render_manage_link_email(
            symbols=existing["symbols"],
            manage_url=manage_url,
            unsubscribe_url=web_unsub,
        )
        idem_key = compute_idempotency_key("MANAGE_LINK", existing["id"], str(now_ms))
        outbox_id, _ = store.enqueue_email(
            idempotency_key=idem_key,
            subscription_id=existing["id"],
            job_type="confirm",
            subject=rendered["subject"],
            html_body=rendered["html_body"],
            text_body=rendered["text_body"],
            unsubscribe_url=api_unsub,
        )
        background_tasks.add_task(_drain_single_outbox_safe, store, outbox_id, e_hash[:12])

    return JSONResponse(
        status_code=202,
        content={
            "status": "manage_link_sent",
            "message": "Nếu địa chỉ email này đang đăng ký nhận tin, liên kết quản lý và hủy đăng ký đã được gửi vào hộp thư của bạn.",
        },
    )


@router.post("/confirm")
@limiter.limit("15/minute")
def confirm_subscription(request: Request, payload: TokenRequest):
    """Atomically verify single-use confirm token (CAS token_version), activate, and issue manage token."""
    store = get_alerts_store()
    try:
        sub = _verify_subscription_token(store, payload.token, expected_purpose=TokenPurpose.CONFIRM)
    except TokenError as exc:
        return _problem(request, exc.status_code, "Token Error", exc.message, code=exc.code)

    active = store.confirm_subscription(sub["id"], expected_token_version=int(sub["token_version"]))
    if active is None:
        return _problem(
            request,
            401,
            "Token Revoked",
            "Liên kết xác thực đã được sử dụng hoặc bị thu hồi.",
            code="TOKEN_REVOKED",
        )

    manage_token = create_signed_token(active["id"], TokenPurpose.MANAGE, active["token_version"])
    return _no_store_json(
        {
            "status": active["status"],
            "email_masked": mask_email(active["email"]),
            "symbols": active["symbols"],
            "frequency": active["frequency"],
            "intraday_enabled": active["intraday_enabled"],
            "rules": active["rules"],
            "manage_token": manage_token,
        }
    )


@router.get("/manage")
@limiter.limit("30/minute")
def get_manage_subscription(
    request: Request,
    token: Optional[str] = Query(default=None),
    x_alert_token: Optional[str] = Header(default=None, alias="X-Alert-Token"),
):
    """Inspect current subscription settings and last 10 delivery audit rows via Magic Link token."""
    raw_token = (x_alert_token or token or "").strip()
    store = get_alerts_store()
    try:
        sub = _verify_subscription_token(store, raw_token, expected_purpose=TokenPurpose.MANAGE)
    except TokenError as exc:
        return _problem(request, exc.status_code, "Token Error", exc.message, code=exc.code)

    return _no_store_json(_build_manage_payload(store, sub))


@router.patch("/manage")
@limiter.limit("15/minute")
def patch_manage_subscription(
    request: Request,
    payload: ManagePatchRequest,
    x_alert_token: Optional[str] = Header(default=None, alias="X-Alert-Token"),
):
    """Update watched banks, frequency, status (ACTIVE/PAUSED), or alert thresholds."""
    raw_token = (x_alert_token or payload.token or "").strip()
    store = get_alerts_store()
    try:
        sub = _verify_subscription_token(store, raw_token, expected_purpose=TokenPurpose.MANAGE)
    except TokenError as exc:
        return _problem(request, exc.status_code, "Token Error", exc.message, code=exc.code)

    if payload.symbols is not None:
        sym_err = _validate_symbols(payload.symbols)
        if sym_err:
            return _problem(request, 422, "Invalid Symbols", sym_err, code="INVALID_SYMBOLS")

    rules_patch = payload.rules.model_dump(exclude_none=True) if payload.rules is not None else None
    updated = store.update_subscription(
        sub["id"],
        symbols=payload.symbols,
        frequency=payload.frequency,
        intraday_enabled=payload.intraday_enabled,
        status=payload.status,
        rules=rules_patch,
    )
    if updated is None:
        return _problem(request, 401, "Unauthorized", "Đăng ký không tồn tại.", code="TOKEN_REVOKED")

    return _no_store_json(_build_manage_payload(store, updated))


@router.post("/unsubscribe")
@limiter.limit("20/minute")
async def unsubscribe_alerts(
    request: Request,
    token: Optional[str] = Query(default=None),
    erase_email: bool = Query(default=False),
    x_alert_token: Optional[str] = Header(default=None, alias="X-Alert-Token"),
):
    """One-click RFC 8058 (form-urlencoded + ?token=) and JSON unsubscribe with optional PII erasure."""
    resolved_token = (x_alert_token or token or "").strip()
    should_erase = bool(erase_email)
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            body = await request.json()
            if isinstance(body, dict):
                if not resolved_token and body.get("token"):
                    resolved_token = str(body["token"]).strip()
                if "erase_email" in body and body["erase_email"] is not None:
                    parsed_erase = _parse_strict_bool(body["erase_email"])
                    if parsed_erase is None:
                        return _problem(
                            request,
                            422,
                            "Invalid Field",
                            "Giá trị erase_email phải là kiểu boolean (true/false).",
                            code="INVALID_FIELD",
                        )
                    should_erase = parsed_erase
        except Exception:
            pass
    elif not resolved_token:
        try:
            form = await request.form()
            if form.get("token"):
                resolved_token = str(form.get("token")).strip()
        except Exception:
            pass

    def _exec_unsubscribe() -> None:
        store = get_alerts_store()
        sub = _verify_subscription_token(
            store,
            resolved_token,
            allowed_purposes=(TokenPurpose.UNSUBSCRIBE, TokenPurpose.MANAGE),
            allow_idempotent_unsubscribed=True,
        )
        store.unsubscribe_subscription(sub["id"], erase_email=should_erase)

    try:
        await anyio.to_thread.run_sync(_exec_unsubscribe)
    except TokenError as exc:
        return _problem(request, exc.status_code, "Token Error", exc.message, code=exc.code)

    msg = (
        "Bạn đã hủy nhận bản tin và xóa hẳn địa chỉ email khỏi hệ thống."
        if should_erase
        else "Bạn đã hủy nhận bản tin email thành công."
    )
    return _no_store_json(
        {
            "status": "UNSUBSCRIBED",
            "message": msg,
        }
    )


@router.post("/subscriptions/preview-send")
@limiter.limit("5/hour")
def preview_send_digest(
    request: Request,
    payload: TokenRequest,
):
    """Send an immediate on-demand cross-pillar preview digest (atomically capped 3/day/subscription)."""
    store = get_alerts_store()
    try:
        sub = _verify_subscription_token(store, payload.token, expected_purpose=TokenPurpose.MANAGE)
    except TokenError as exc:
        return _problem(request, exc.status_code, "Token Error", exc.message, code=exc.code)

    if sub["status"] != "ACTIVE":
        return _problem(
            request,
            409,
            "Subscription Not Active",
            "Đăng ký hiện đang tạm dừng hoặc chưa kích hoạt. Vui lòng bật lại trước khi gửi thử.",
            code="SUBSCRIPTION_NOT_ACTIVE",
        )

    rl_bucket = f"preview:{sub['id']}"
    allowed, count_after = store.reserve_rate_limit_slot(
        rl_bucket, max_count=MAX_PREVIEW_PER_DAY, window_seconds=86400
    )
    if not allowed:
        return _problem(
            request,
            429,
            "Preview Quota Exceeded",
            "Bạn đã dùng hết 3 lượt gửi bản tin xem trước trong 24 giờ qua.",
            code="PREVIEW_QUOTA_EXCEEDED",
        )

    try:
        res = send_preview_digest(
            store=store,
            subscription=sub,
            provider=get_email_provider(),
            duckdb_path=get_alerts_duckdb_path(),
        )
    except DailyQuotaExceededError:
        return _problem(
            request,
            429,
            "Daily Email Quota Reached",
            "Hệ thống đã đạt hạn mức gửi email trong ngày. Vui lòng thử lại vào ngày mai.",
            code="DAILY_QUOTA_EXCEEDED",
        )
    except Exception as exc:
        logger.warning(
            "Preview email send failed for sub_hash=%s: %s",
            sub["email_hash"][:12],
            sanitize_error_for_log(exc),
        )
        return _problem(
            request,
            503,
            "Email Provider Unavailable",
            "Không thể kết nối máy chủ gửi email lúc này. Hệ thống đã ghi nhận lỗi và sẽ thử lại sau.",
            code="EMAIL_PROVIDER_UNAVAILABLE",
        )

    remaining = max(0, MAX_PREVIEW_PER_DAY - count_after)
    return _no_store_json(
        {
            "status": res["status"],
            "preview_remaining_today": remaining,
            "symbols_included": res["symbols_included"],
            "snapshot_at": res["snapshot_at"],
        }
    )
