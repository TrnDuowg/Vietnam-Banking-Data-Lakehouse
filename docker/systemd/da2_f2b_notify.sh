#!/usr/bin/env bash
set -euo pipefail
JAIL="${1:-unknown}"
IP="${2:-unknown}"
BANTIME="${3:-0}"
TG_ENV="/opt/da2/telegram.env"
[ -f "${TG_ENV}" ] || exit 0
python3 - "${TG_ENV}" "${JAIL}" "${IP}" "${BANTIME}" <<'PY' || true
import sys, urllib.request, urllib.parse
from pathlib import Path
tg_env, jail, ip, bantime = sys.argv[1:5]
creds = {}
for line in Path(tg_env).read_text(encoding="utf-8", errors="ignore").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        creds[k.strip()] = v.strip().strip('"').strip("'")
token = creds.get("TELEGRAM_BOT_TOKEN", "")
chat_id = creds.get("TELEGRAM_CHAT_ID", "")
thread_id = creds.get("TG_THREAD_SECURITY", "")
if not token or not chat_id:
    raise SystemExit(0)
mins = int(bantime) // 60 if bantime.isdigit() else bantime
text = (
    "[DA2 #security] 🛡️ ĐÃ CHẶN IP\n"
    f"Jail: {jail} | IP: {ip}\n"
    f"Thời gian chặn: {mins} phút"
)
params = {"chat_id": chat_id, "text": text}
if thread_id.isdigit():
    params["message_thread_id"] = int(thread_id)
data = urllib.parse.urlencode(params).encode("utf-8")
urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data), timeout=10).read()
PY
