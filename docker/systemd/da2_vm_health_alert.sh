#!/usr/bin/env bash
set -euo pipefail

# Slim SRE Meta-Watchdog:
# - Exports DataOps batch metrics (`da2_export_metrics.py`) for Prometheus node_exporter textfile collector.
# - Runs daily Azure budget check (`da2_budget_alert.py`).
# - Alerts Telegram ONLY if Prometheus or Grafana themselves are down (all Infra/API/DataOps thresholds
#   are owned by Grafana Unified Alerting as the single source of truth).

TG_ENV="/opt/da2/telegram.env"
COOLDOWN_FILE="/var/run/da2_vm_health_alert.ts"
COOLDOWN_SEC=1800 # 30 min cooldown to prevent alert spam

/usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
/usr/bin/python3 /usr/local/bin/da2_budget_alert.py || true

PROM_OK=1
if ! curl -sf --max-time 5 http://127.0.0.1:9090/-/healthy >/dev/null 2>&1; then
    PROM_OK=0
fi

GRAFANA_OK=1
if ! curl -sf --max-time 5 http://127.0.0.1:3000/api/health >/dev/null 2>&1; then
    GRAFANA_OK=0
fi

ALERTS=()
[ "${PROM_OK}" -eq 0 ] && ALERTS+=("Prometheus (127.0.0.1:9090) không phản hồi /-/healthy!")
[ "${GRAFANA_OK}" -eq 0 ] && ALERTS+=("Grafana (127.0.0.1:3000) không phản hồi /api/health!")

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
python3 - "${TG_ENV}" "${MSG}" "${PROM_OK}" "${GRAFANA_OK}" <<'PY' || true
import sys, urllib.request, urllib.parse
from pathlib import Path

tg_env, issues, prom_ok, grafana_ok = sys.argv[1:5]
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
    "[DA2 #vm-health] 🚨 META-WATCHDOG: TẦNG GIÁM SÁT GẶP SỰ CỐ\n"
    f"{issues}"
    f"Trạng thái: Prometheus={'OK' if prom_ok == '1' else 'DOWN'} | Grafana={'OK' if grafana_ok == '1' else 'DOWN'}"
)
params = {"chat_id": chat_id, "text": text}
if thread_id.isdigit():
    params["message_thread_id"] = int(thread_id)
data = urllib.parse.urlencode(params).encode("utf-8")
urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data), timeout=15).read()
PY
