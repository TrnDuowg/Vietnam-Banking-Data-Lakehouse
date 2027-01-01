#!/usr/bin/env python3
"""Estimated Azure credit < $20 Telegram alert (no Azure credentials stored on VM).

Anchored to Microsoft Cost Management API ground truth queried on 2026-12-30:
- Spent 2026-01-01..2026-12-01: $0.00
- Spent 2026-12-18..2026-12-30T07:00Z: $17.1203
- Full-day burn rate (2026-12-19..29 avg): $1.4631/day
"""
from __future__ import annotations

import argparse
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TG_ENV = Path("/opt/da2/telegram.env")
COOLDOWN_FILE = Path("/var/run/da2_budget_alert.ts")
COOLDOWN_SEC = 86400  # 24 hours

CREDIT_TOTAL_USD = 100.0
BASELINE_UTC = datetime(2026, 12, 30, 7, 0, 0, tzinfo=timezone.utc)
BASELINE_SPENT_USD = 17.1203
DAILY_BURN_USD = 1.4631
ALERT_BELOW_USD = 20.0


def estimate_remaining_usd(now_utc: datetime) -> tuple[float, float]:
    elapsed_days = max(0.0, (now_utc - BASELINE_UTC).total_seconds() / 86400.0)
    est_spent = BASELINE_SPENT_USD + elapsed_days * DAILY_BURN_USD
    est_remaining = max(0.0, CREDIT_TOTAL_USD - est_spent)
    return round(est_spent, 2), round(est_remaining, 2)


def send_telegram(text: str) -> None:
    creds: dict[str, str] = {}
    for line in TG_ENV.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            creds[k.strip()] = v.strip().strip('"').strip("'")
    token = creds.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = creds.get("TELEGRAM_CHAT_ID", "")
    thread_id = creds.get("TG_THREAD_VM_HEALTH", "")
    if not token or not chat_id:
        return
    params: dict[str, str | int] = {"chat_id": chat_id, "text": text}
    if thread_id.isdigit():
        params["message_thread_id"] = int(thread_id)
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    urllib.request.urlopen(req, timeout=15).read()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--simulate-remaining", type=float, default=None)
    args = parser.parse_args()

    now_utc = datetime.now(timezone.utc)
    est_spent, est_remaining = estimate_remaining_usd(now_utc)
    if args.simulate_remaining is not None:
        est_remaining = round(args.simulate_remaining, 2)
        est_spent = round(CREDIT_TOTAL_USD - est_remaining, 2)

    if est_remaining >= ALERT_BELOW_USD:
        if args.dry_run:
            print(f"SILENT est_spent=${est_spent:.2f} est_remaining=${est_remaining:.2f} threshold=<${ALERT_BELOW_USD:.2f}")
        return 0

    days_left = est_remaining / DAILY_BURN_USD
    msg = (
        "[DA2 #vm-health] 💸 CẢNH BÁO NGÂN SÁCH AZURE (< $20)\n"
        f"• Ước tính còn lại: ${est_remaining:.2f} / ${CREDIT_TOTAL_USD:.0f} (đã dùng ~${est_spent:.2f})\n"
        f"• Dự kiến hết tiền sau: ~{days_left:.1f} ngày (tốc độ ${DAILY_BURN_USD:.3f}/ngày)\n"
        "• Đối chiếu số dư thực: https://www.microsoftazuresponsorships.com/Balance"
    )
    if args.dry_run:
        print("WOULD_ALERT:")
        print(msg)
        return 0

    now_ts = int(time.time())
    if COOLDOWN_FILE.exists():
        try:
            last_ts = int(COOLDOWN_FILE.read_text(encoding="utf-8").strip() or "0")
            if now_ts - last_ts < COOLDOWN_SEC:
                return 0
        except Exception:
            pass

    send_telegram(msg)
    COOLDOWN_FILE.write_text(str(now_ts), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
