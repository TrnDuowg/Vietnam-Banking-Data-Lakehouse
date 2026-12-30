"""
src/serving/ops_control/services/alerting_service.py
===================================================
Telegram Webhook Alerting Daemon for Urgent Data Quality & Pipeline Incidents (< 500ms).
Includes Anti-Spam Message Throttling & De-bouncing and Graceful Simulated Fallback.
"""

from __future__ import annotations

import html
import json
import logging
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

from src.serving.ops_control.schemas.alert_schemas import AlertTestRequest, AlertTestResponse

logger = logging.getLogger("ops_control.alerting")

# 1. Biến môi trường Telegram Bot
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# 2. Cơ chế chống bão tin nhắn (Alert Throttling & Debouncing: tối đa 1 tin / 30s cho cùng job + error)
_throttle_lock = threading.Lock()
_last_sent_timestamps: Dict[str, float] = {}
THROTTLE_WINDOW_SECONDS = 30.0


def format_telegram_alert_message(
    job_name: str,
    severity: str,
    error_code: str,
    quarantined_count: int,
    message: str,
    direct_link: str = "http://localhost:3000/d/da2-lakehouse-ops",
) -> str:
    """Định dạng bản tin cảnh báo khẩn cấp chuẩn HTML an toàn gửi tới Telegram."""
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    sev_upper = html.escape(severity.upper())
    badge = "🚨" if sev_upper == "CRITICAL" else "⚠️" if sev_upper == "WARNING" else "ℹ️"

    safe_job = html.escape(job_name)
    safe_err = html.escape(error_code)
    safe_msg = html.escape(message)
    safe_link = html.escape(direct_link)

    return (
        f"{badge} <b>[{sev_upper}] DATA LAKEHOUSE INCIDENT ALERT</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📌 <b>Pipeline Job:</b> <code>{safe_job}</code>\n"
        f"⚠️ <b>Error Code:</b> <code>{safe_err}</code>\n"
        f"📉 <b>Quarantined Records:</b> <code>{quarantined_count:,}</code>\n"
        f"⏱ <b>Timestamp:</b> <code>{now_str}</code>\n"
        f"📝 <b>Details:</b> {safe_msg}\n"
        f'🔗 <b>Console Link:</b> <a href="{safe_link}">{safe_link}</a>\n'
        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    )


def send_telegram_alert(
    job_name: str,
    severity: str = "WARNING",
    error_code: str = "GATE_OUTLIER_REJECTION",
    quarantined_count: int = 0,
    message: str = "",
    direct_link: str = "http://localhost:3000/d/da2-lakehouse-ops",
    bypass_throttle: bool = False,
) -> Tuple[str, float, Optional[str], str, bool]:
    """
    Gửi tin nhắn cảnh báo tới Telegram Webhook.
    Cam kết thời gian xử lý < 500ms.
    Trả về: (status, latency_ms, recipient_chat_id, delivered_message, is_simulated)
    """
    start_time = time.perf_counter()
    throttle_key = f"{job_name}:{error_code}"

    # 1. Kiểm tra throttling chống bão tin nhắn
    now = time.time()
    with _throttle_lock:
        last_time = _last_sent_timestamps.get(throttle_key, 0.0)
        if not bypass_throttle and (now - last_time < THROTTLE_WINDOW_SECONDS):
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
            delivered_text = f"[THROTTLED] Cảnh báo cho '{throttle_key}' bị hoãn vì đã gửi trong vòng {THROTTLE_WINDOW_SECONDS}s qua."
            return ("THROTTLED", elapsed_ms, TELEGRAM_CHAT_ID or None, delivered_text, False)
        _last_sent_timestamps[throttle_key] = now

    formatted_text = format_telegram_alert_message(
        job_name=job_name,
        severity=severity,
        error_code=error_code,
        quarantined_count=quarantined_count,
        message=message,
        direct_link=direct_link,
    )

    # 2. Xử lý môi trường phát triển / Chưa cấu hình Token -> Chế độ mô phỏng an toàn (< 10ms)
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        logger.info(
            "Telegram credentials not configured. Simulated alert dispatch in %.2fms:\n%s",
            elapsed_ms,
            formatted_text,
        )
        return ("SIMULATED", elapsed_ms, "SIMULATED_CHANNEL", formatted_text, True)

    # 3. Gửi HTTP Webhook tới Telegram Bot API với timeout ngắn (0.45s)
    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = json.dumps(
        {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": formatted_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        api_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=0.45) as resp:
            elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
            if resp.status == 200:
                return ("SUCCESS", elapsed_ms, TELEGRAM_CHAT_ID, formatted_text, False)
            return ("ERROR", elapsed_ms, TELEGRAM_CHAT_ID, f"HTTP {resp.status}", False)
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        logger.warning(
            "Telegram webhook call failed or timed out (%.2fms): %s. Falling back to local logging.",
            elapsed_ms,
            exc,
        )
        return ("SIMULATED_FAILOVER", elapsed_ms, TELEGRAM_CHAT_ID, formatted_text, True)


def dispatch_test_alert(req: AlertTestRequest) -> AlertTestResponse:
    """Xử lý yêu cầu kiểm thử gửi cảnh báo thời gian thực."""
    status, latency, chat_id, msg, is_sim = send_telegram_alert(
        job_name=req.job_name,
        severity=req.severity,
        error_code=req.error_code,
        quarantined_count=req.quarantined_count,
        message=req.message,
        bypass_throttle=True,  # Test alert luôn cho phép gửi để kiểm tra độ trễ
    )

    return AlertTestResponse(
        status=status,
        latency_ms=latency,
        recipient_chat_id=chat_id,
        delivered_message=msg,
        is_simulated=is_sim,
    )
