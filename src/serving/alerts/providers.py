"""Email provider adapter layer (Gmail SMTP STARTTLS, Brevo, Resend, and offline Mock)."""

from __future__ import annotations

import json
import os
import smtplib
import ssl
import urllib.request
import uuid
from dataclasses import asdict, dataclass
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid, parseaddr
from pathlib import Path
from typing import List, Optional, Protocol


def _validate_header_safe(value: Optional[str], field_name: str) -> None:
    if value is None:
        return
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError(f"Rejected {field_name}: potential SMTP header injection detected.")


def _validate_unsubscribe_url_header(value: Optional[str]) -> None:
    if value is None:
        return
    _validate_header_safe(value, "unsubscribe_url")
    if any(ch in value for ch in ("<", ">", " ", "\t")):
        raise ValueError("Rejected unsubscribe_url: invalid characters for List-Unsubscribe header.")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block unexpected 3xx redirects when posting credentials to pinned email vendor APIs."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"Blocked unexpected HTTP {code} redirect from email API provider.")


def _build_pinned_https_opener() -> urllib.request.OpenerDirector:
    tls_ctx = ssl.create_default_context()
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=tls_ctx),
        _NoRedirectHandler(),
    )


@dataclass(frozen=True)
class EmailMessagePayload:
    """Normalized outbound email payload shared across all transport adapters."""

    to_email: str
    subject: str
    html_body: str
    text_body: str
    unsubscribe_url: Optional[str] = None
    idempotency_key: Optional[str] = None


class EmailProvider(Protocol):
    """Transport adapter interface for outbound email delivery."""

    def send(self, payload: EmailMessagePayload) -> str:
        """Send one email message and return a provider message identifier."""
        ...


class MockEmailProvider:
    """Offline email provider for local development, dry-runs, and automated tests."""

    def __init__(self, outbox_dir: Optional[Path | str] = None):
        self.outbox_dir = Path(outbox_dir) if outbox_dir else None
        self.sent_messages: List[EmailMessagePayload] = []

    def send(self, payload: EmailMessagePayload) -> str:
        _validate_header_safe(payload.to_email, "to_email")
        _validate_header_safe(payload.subject, "subject")
        _validate_unsubscribe_url_header(payload.unsubscribe_url)

        msg_id = f"mock-{uuid.uuid4().hex[:12]}"
        self.sent_messages.append(payload)

        if self.outbox_dir is not None:
            self.outbox_dir.mkdir(parents=True, exist_ok=True)
            out_file = self.outbox_dir / f"{msg_id}.json"
            record = asdict(payload)
            record["provider_message_id"] = msg_id
            out_file.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        return msg_id


class GmailSmtpProvider:
    """Default zero-cost SMTP transport using Gmail STARTTLS (port 587) + App Password."""

    def __init__(
        self,
        *,
        host: str = "smtp.gmail.com",
        port: int = 587,
        username: str,
        password: str,
        email_from: Optional[str] = None,
        timeout: int = 15,
    ):
        self.host = host
        self.port = int(port)
        self.username = username
        self.password = password
        self.email_from = (email_from or username).strip()
        self.timeout = int(timeout)

        _validate_header_safe(self.email_from, "email_from")
        if "," in self.email_from or ";" in self.email_from:
            raise ValueError("Invalid EMAIL_FROM format: multiple addresses are not allowed.")
        parsed_list = getaddresses([self.email_from])
        if len(parsed_list) != 1:
            raise ValueError("Invalid EMAIL_FROM format: expected exactly one sender address.")
        _, parsed_addr = parseaddr(self.email_from)
        if not parsed_addr or "@" not in parsed_addr or any(ch.isspace() for ch in parsed_addr):
            raise ValueError(
                "Invalid EMAIL_FROM format: expected 'Display Name <user@domain>' or 'user@domain'."
            )
        if any(ch.isspace() for ch in self.email_from):
            lt_idx = self.email_from.find("<")
            gt_idx = self.email_from.rfind(">")
            if lt_idx < 0 or gt_idx <= lt_idx or gt_idx != len(self.email_from) - 1:
                raise ValueError(
                    "Invalid EMAIL_FROM format: display name must wrap email address in '<...>'."
                )
        local_part, _, domain_part = parsed_addr.partition("@")
        domain_clean = domain_part.strip().lower()
        if (
            not local_part.strip()
            or "." not in domain_clean
            or domain_clean.startswith(".")
            or domain_clean.endswith(".")
            or ".." in domain_clean
        ):
            raise ValueError("Invalid EMAIL_FROM format: sender local-part or domain is invalid.")
        self._sender_domain = domain_clean

    def send(self, payload: EmailMessagePayload) -> str:
        _validate_header_safe(payload.to_email, "to_email")
        _validate_header_safe(payload.subject, "subject")
        _validate_unsubscribe_url_header(payload.unsubscribe_url)
        _validate_header_safe(self.email_from, "email_from")

        msg = EmailMessage()
        msg["From"] = self.email_from
        msg["To"] = payload.to_email
        msg["Subject"] = payload.subject
        msg["Date"] = formatdate(localtime=False)
        msg_id = make_msgid(idstring=f"da2-{uuid.uuid4().hex[:12]}", domain=self._sender_domain)
        msg["Message-ID"] = msg_id
        if payload.unsubscribe_url:
            msg["List-Unsubscribe"] = f"<{payload.unsubscribe_url}>"
            msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"

        msg.set_content(payload.text_body, subtype="plain", charset="utf-8")
        msg.add_alternative(payload.html_body, subtype="html", charset="utf-8")

        tls_ctx = ssl.create_default_context()
        with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as server:
            server.ehlo()
            server.starttls(context=tls_ctx)
            server.ehlo()
            server.login(self.username, self.password)
            server.send_message(msg)
        return msg_id


class BrevoApiProvider:
    """HTTPS transactional email adapter pinned strictly to api.brevo.com."""

    ENDPOINT = "https://api.brevo.com/v3/smtp/email"

    def __init__(self, *, api_key: str, sender_email: str, sender_name: str = "VietBanking Lakehouse", timeout: int = 15):
        self.api_key = api_key
        self.sender_email = sender_email
        self.sender_name = sender_name
        self.timeout = int(timeout)

    def send(self, payload: EmailMessagePayload) -> str:
        _validate_header_safe(payload.to_email, "to_email")
        _validate_header_safe(payload.subject, "subject")
        _validate_header_safe(self.sender_email, "sender_email")
        _validate_unsubscribe_url_header(payload.unsubscribe_url)

        body: dict = {
            "sender": {"email": self.sender_email, "name": self.sender_name},
            "to": [{"email": payload.to_email}],
            "subject": payload.subject,
            "htmlContent": payload.html_body,
            "textContent": payload.text_body,
        }
        if payload.unsubscribe_url:
            body["headers"] = {
                "List-Unsubscribe": f"<{payload.unsubscribe_url}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            }
        req = urllib.request.Request(
            self.ENDPOINT,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "api-key": self.api_key,
            },
        )
        opener = _build_pinned_https_opener()
        with opener.open(req, timeout=self.timeout) as resp:
            parsed = json.loads(resp.read().decode("utf-8") or "{}")
            return str(parsed.get("messageId") or f"brevo-{uuid.uuid4().hex[:12]}")


class ResendApiProvider:
    """HTTPS transactional email adapter pinned strictly to api.resend.com."""

    ENDPOINT = "https://api.resend.com/emails"

    def __init__(self, *, api_key: str, email_from: str, timeout: int = 15):
        self.api_key = api_key
        self.email_from = email_from
        self.timeout = int(timeout)

    def send(self, payload: EmailMessagePayload) -> str:
        _validate_header_safe(payload.to_email, "to_email")
        _validate_header_safe(payload.subject, "subject")
        _validate_header_safe(self.email_from, "email_from")
        _validate_unsubscribe_url_header(payload.unsubscribe_url)

        body: dict = {
            "from": self.email_from,
            "to": [payload.to_email],
            "subject": payload.subject,
            "html": payload.html_body,
            "text": payload.text_body,
        }
        if payload.unsubscribe_url:
            body["headers"] = {
                "List-Unsubscribe": f"<{payload.unsubscribe_url}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            }
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        if payload.idempotency_key:
            headers["Idempotency-Key"] = payload.idempotency_key

        req = urllib.request.Request(
            self.ENDPOINT,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        opener = _build_pinned_https_opener()
        with opener.open(req, timeout=self.timeout) as resp:
            parsed = json.loads(resp.read().decode("utf-8") or "{}")
            return str(parsed.get("id") or f"resend-{uuid.uuid4().hex[:12]}")


def build_email_provider(provider_name: Optional[str] = None) -> EmailProvider:
    """Construct configured EmailProvider from EMAIL_PROVIDER environment variable."""
    name = (provider_name or os.getenv("EMAIL_PROVIDER") or "mock").strip().lower()
    if name == "mock":
        outbox_dir = (os.getenv("ALERTS_MOCK_OUTBOX_DIR") or "").strip() or None
        return MockEmailProvider(outbox_dir=outbox_dir)

    if name == "gmail_smtp":
        username = (os.getenv("SMTP_USERNAME") or "").strip()
        password = (os.getenv("SMTP_PASSWORD") or "").strip()
        if not username or not password:
            raise RuntimeError("SMTP_USERNAME and SMTP_PASSWORD are required when EMAIL_PROVIDER=gmail_smtp.")
        return GmailSmtpProvider(
            host=(os.getenv("SMTP_HOST") or "smtp.gmail.com").strip(),
            port=int(os.getenv("SMTP_PORT") or "587"),
            username=username,
            password=password,
            email_from=(os.getenv("EMAIL_FROM") or username).strip(),
        )

    if name == "brevo":
        api_key = (os.getenv("BREVO_API_KEY") or "").strip()
        raw_from = (os.getenv("EMAIL_FROM") or "").strip()
        parsed_name, parsed_email = parseaddr(raw_from)
        sender_email = (parsed_email or raw_from).strip()
        if not api_key or not sender_email:
            raise RuntimeError("BREVO_API_KEY and EMAIL_FROM are required when EMAIL_PROVIDER=brevo.")
        return BrevoApiProvider(
            api_key=api_key,
            sender_email=sender_email,
            sender_name=parsed_name or "VietBanking Lakehouse",
        )

    if name == "resend":
        api_key = (os.getenv("RESEND_API_KEY") or "").strip()
        email_from = (os.getenv("EMAIL_FROM") or "").strip()
        if not api_key or not email_from:
            raise RuntimeError("RESEND_API_KEY and EMAIL_FROM are required when EMAIL_PROVIDER=resend.")
        return ResendApiProvider(api_key=api_key, email_from=email_from)

    raise ValueError(f"Unsupported EMAIL_PROVIDER: {name}")
