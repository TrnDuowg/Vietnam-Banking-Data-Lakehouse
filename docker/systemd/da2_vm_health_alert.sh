#!/usr/bin/env bash
set -euo pipefail

TG_ENV="/opt/da2/telegram.env"
COOLDOWN_FILE="/var/run/da2_vm_health_alert.ts"
COOLDOWN_SEC=1800 # 30 min cooldown to prevent alert spam

FREE_DISK_MB=$(df -Pm /opt/da2 | awk 'NR==2 {print $4}')
AVAIL_RAM_MB=$(free -m | awk '/^Mem:/ {print $7}')
USED_SWAP_MB=$(free -m | awk '/^Swap:/ {print $3}')
API_OK=1
if ! curl -sf --max-time 5 http://127.0.0.1:8000/api/healthz >/dev/null 2>&1; then
    API_OK=0
fi

ALERTS=()
[ "${FREE_DISK_MB}" -lt 5120 ] && ALERTS+=("Ổ đĩa trống thấp: ${FREE_DISK_MB} MB (< 5120 MB)")
[ "${AVAIL_RAM_MB}" -lt 400 ] && ALERTS+=("RAM khả dụng thấp: ${AVAIL_RAM_MB} MB (< 400 MB)")
[ "${USED_SWAP_MB}" -gt 1024 ] && ALERTS+=("Swap đang dùng cao: ${USED_SWAP_MB} MB (> 1024 MB)")
[ "${API_OK}" -eq 0 ] && ALERTS+=("Container da2-api không phản hồi /api/healthz!")

if [ "${#ALERTS[@]}" -eq 0 ]; then
    exit 0
fi

NOW=$(date +%s)
if [ -f "${COOLDOWN_FILE}" ]; then
    LAST=$(cat "${COOLDOWN_FILE}" 2>/dev/null || echo 0)
    if [ $((NOW - LAST)) -lt "${COOLDOWN_SEC}" ]; then
        exit 0
    fi
fi
echo "${NOW}" > "${COOLDOWN_FILE}"

MSG=$(printf "• %s\n" "${ALERTS[@]}")
python3 - "${TG_ENV}" "${MSG}" "${FREE_DISK_MB}" "${AVAIL_RAM_MB}" "${USED_SWAP_MB}" "${API_OK}" <<'PY' || true
import sys, urllib.request, urllib.parse
from pathlib import Path

tg_env, issues, free_disk, avail_ram, used_swap, api_ok = sys.argv[1:7]
creds = {}
for line in Path(tg_env).read_text(encoding="utf-8", errors="ignore").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        creds[k.strip()] = v.strip().strip('"').strip("'")
token = creds.get("TELEGRAM_BOT_TOKEN", "")
chat_id = creds.get("TELEGRAM_CHAT_ID", "")
thread_id = creds.get("TG_THREAD_VM_HEALTH", "")
if not token or not chat_id:
    raise SystemExit(0)

text = (
    "[DA2 #vm-health] ⚠️ CẢNH BÁO TÀI NGUYÊN\n"
    f"{issues}"
    f"Trạng thái: Disk trống {free_disk} MB | RAM khả dụng {avail_ram} MB | Swap {used_swap} MB | da2-api: {'OK' if api_ok == '1' else 'DOWN'}"
)
params = {"chat_id": chat_id, "text": text}
if thread_id.isdigit():
    params["message_thread_id"] = int(thread_id)
data = urllib.parse.urlencode(params).encode("utf-8")
urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data), timeout=15).read()
PY
