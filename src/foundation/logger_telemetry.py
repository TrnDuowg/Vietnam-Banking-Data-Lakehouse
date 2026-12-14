"""
src/foundation/logger_telemetry.py
==================================
Structured Logging & 1-Way Outbound Telegram Notification Client
(Consolidated from `src/common/logger.py` and `src/common/telegram_notifier.py`).
"""
from __future__ import annotations

import logging
import os
from typing import Dict, Optional

import requests

from config.paths import REPO_ROOT

logger = logging.getLogger("LakehouseTelemetry")


def get_structured_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Return a configured structured logger."""
    log = logging.getLogger(name)
    if not log.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        log.addHandler(handler)
    log.setLevel(level)
    return log


def load_telegram_credentials() -> Dict[str, str]:
    """Read Telegram credentials from environment variables or .env."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if not token or not chat_id:
        env_path = REPO_ROOT / ".env"
        if env_path.exists():
            try:
                with open(env_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("TELEGRAM_BOT_TOKEN=") and not token:
                            token = line.split("=", 1)[1].strip().strip('"').strip("'")
                        elif line.startswith("TELEGRAM_CHAT_ID=") and not chat_id:
                            chat_id = line.split("=", 1)[1].strip().strip('"').strip("'")
            except Exception as e:
                logger.warning("Cannot read credentials from .env: %s", e)

    return {"token": token, "chat_id": chat_id}


def _redact_bot_token(text: object, bot_token: Optional[str]) -> str:
    msg = str(text)
    if bot_token:
        msg = msg.replace(bot_token, "[REDACTED_TOKEN]")
    return msg


def send_telegram_alert(
    message: str,
    chat_id: Optional[str] = None,
    token: Optional[str] = None,
) -> bool:
    """Send 1-way outbound notification via Telegram Bot API (HTTPS POST)."""
    creds = load_telegram_credentials()
    bot_token = token or creds.get("token")
    target_chat = chat_id or creds.get("chat_id")

    if not bot_token or not target_chat:
        logger.warning("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": target_chat,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    try:
        resp = requests.post(url, json=payload, timeout=10, verify=True)
        if resp.status_code == 200:
            return True
        logger.error("Telegram HTTP %d error: %s", resp.status_code, _redact_bot_token(resp.text, bot_token))
        return False
    except Exception as e:
        logger.error("Telegram connection error: %s", _redact_bot_token(e, bot_token))
        return False


def discover_chat_id(token: Optional[str] = None) -> Optional[str]:
    """Discover the user's Chat ID from latest /start interaction."""
    creds = load_telegram_credentials()
    bot_token = token or creds.get("token")
    if not bot_token:
        return None

    url = f"https://api.telegram.org/bot{bot_token}/getUpdates"
    try:
        resp = requests.get(url, timeout=10, verify=True)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("ok") and data.get("result"):
                latest = data["result"][-1]
                msg = (
                    latest.get("message")
                    or latest.get("channel_post")
                    or latest.get("my_chat_member", {})
                )
                chat = msg.get("chat") or msg.get("from")
                if chat and "id" in chat:
                    return str(chat["id"])
    except Exception as e:
        logger.error("Error checking getUpdates: %s", _redact_bot_token(e, bot_token))
    return None
