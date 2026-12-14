"""Telegram 1-Way Outbound Notification Client (Zero-Attack-Surface DataOps Notifier).

Tuân thủ nguyên tắc an toàn tuyệt đối:
- Hoàn toàn 1 chiều đi ra (Outbound-only client qua HTTPS POST).
- Không mở port lắng nghe, không bật webhook, không nhận lệnh vào.
- Tự động che giấu (masking) token trong mọi bản log.
"""

import os
import logging
import requests
from typing import Optional, Dict, Any

logger = logging.getLogger("TelegramNotifier")

def load_telegram_credentials() -> Dict[str, str]:
    """Đọc credentials từ biến môi trường hoặc tệp .env."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    if not token or not chat_id:
        env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env")
        if os.path.exists(env_path):
            try:
                with open(env_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("TELEGRAM_BOT_TOKEN=") and not token:
                            token = line.split("=", 1)[1].strip().strip('"').strip("'")
                        elif line.startswith("TELEGRAM_CHAT_ID=") and not chat_id:
                            chat_id = line.split("=", 1)[1].strip().strip('"').strip("'")
            except Exception as e:
                logger.warning(f"Không thể đọc credentials từ .env: {e}")

    return {"token": token, "chat_id": chat_id}


def _redact_bot_token(text: object, bot_token: Optional[str]) -> str:
    msg = str(text)
    if bot_token:
        msg = msg.replace(bot_token, "[REDACTED_TOKEN]")
    return msg


def send_telegram_alert(message: str, chat_id: Optional[str] = None, token: Optional[str] = None) -> bool:
    """Gửi bản tin thông báo 1 chiều qua Telegram Bot API (Outbound HTTPS POST duy nhất)."""
    creds = load_telegram_credentials()
    bot_token = token or creds.get("token")
    target_chat = chat_id or creds.get("chat_id")

    if not bot_token or not target_chat:
        logger.warning("Chưa cấu hình TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": target_chat,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }

    try:
        resp = requests.post(url, json=payload, timeout=10, verify=True)
        if resp.status_code == 200:
            return True
        else:
            logger.error("Lỗi gửi Telegram (HTTP %d): %s", resp.status_code, _redact_bot_token(resp.text, bot_token))
            return False
    except Exception as e:
        logger.error("Lỗi kết nối máy chủ Telegram: %s", _redact_bot_token(e, bot_token))
        return False


def discover_chat_id(token: Optional[str] = None) -> Optional[str]:
    """Tự động phát hiện Chat ID của người dùng khi vừa bấm /start với bot."""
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
                # Lấy tin nhắn mới nhất
                latest = data["result"][-1]
                msg = latest.get("message") or latest.get("channel_post") or latest.get("my_chat_member", {})
                chat = msg.get("chat") or msg.get("from")
                if chat and "id" in chat:
                    return str(chat["id"])
    except Exception as e:
        logger.error("Lỗi kiểm tra getUpdates: %s", _redact_bot_token(e, bot_token))
    return None
