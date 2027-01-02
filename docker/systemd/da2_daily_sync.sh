#!/usr/bin/env bash
set -euo pipefail

LOCK_FILE="/var/lock/da2_daily_sync.lock"
DATA_DIR="/opt/da2/data"
DLQ_DIR="/opt/da2/dlq_v2"
LAKE_GIT_ROOT="${LAKEHOUSE_GIT_ROOT:-/opt/da2/lake}"
USE_GIT_FOR_DATA="${USE_GIT_FOR_DATA:-0}"
STAGING_DIR="/opt/da2/data_staging"
PREV_DIR="/opt/da2/data_prev"
FAILED_DIR="/opt/da2/data_failed"
LOG_DIR="/opt/da2/logs"
SUMMARY_FILE="${LOG_DIR}/last_sync_summary.json"
STATE_FILE="${LOG_DIR}/last_sync_state.json"
TG_ENV="/opt/da2/telegram.env"

SYNC_STATE_RECORDED=0
CLEANUP_STAGING=0

record_sync_state() {
    local st="$1"
    local reason="${2:-}"
    SYNC_STATE_RECORDED=1
    python3 - "${STATE_FILE}" "${st}" "${reason}" <<'PY' || true
import json, os, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
out = Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
payload = {
    "status": sys.argv[2],
    "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "reason": sys.argv[3],
}
fd, tmp = tempfile.mkstemp(prefix=".sync_state.", suffix=".tmp", dir=str(out.parent))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, out)
except Exception:
    try:
        os.unlink(tmp)
    except OSError:
        pass
PY
}
MIN_FREE_KB=$((3 * 1024 * 1024)) # 3 GB

mkdir -p "${LOG_DIR}"

send_telegram() {
    local thread_key="$1"
    local status_label="$2"
    local detail_msg="${3:-}"
    [ -f "${TG_ENV}" ] || return 0
    python3 - "${TG_ENV}" "${SUMMARY_FILE}" "${thread_key}" "${status_label}" "${detail_msg}" <<'PY' || true
import json, os, stat, sys, urllib.request, urllib.parse
from pathlib import Path

def _safe_load_json(path_str: str, max_bytes: int = 1048576):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path_str, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
            raise ValueError("summary file is not a regular bounded file")
        with os.fdopen(fd, "r", encoding="utf-8") as fh:
            fd = -1
            return json.loads(fh.read(max_bytes + 1))
    finally:
        if fd >= 0:
            os.close(fd)

tg_env, summary_path, thread_key, status_label, detail_msg = sys.argv[1:6]
creds = {}
for line in Path(tg_env).read_text(encoding="utf-8", errors="ignore").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        creds[k.strip()] = v.strip().strip('"').strip("'")

token = creds.get("TELEGRAM_BOT_TOKEN", "")
chat_id = creds.get("TELEGRAM_CHAT_ID", "")
thread_id = creds.get(thread_key, "")
if not token or not chat_id:
    raise SystemExit(0)

lines = [f"[DA2 #daily-sync] {status_label}"]
if detail_msg:
    lines.append(detail_msg)

sp = Path(summary_path)
if sp.exists():
    try:
        s = _safe_load_json(str(sp))
        m = s.get("stage1_market", {})
        f = s.get("stage2_flow", {})
        n = s.get("stage3_news", {})
        mac = s.get("stage4_macro", {})
        g = s.get("integrity_gate", {})
        c = g.get("counts", {})
        fx_src = mac.get("fx_source", "-")
        ib_dt = mac.get("interbank_date") or "-"
        fx_line = f"Vĩ mô: USD/VND={mac.get('fx_sell')} ({fx_src}) | O/N={mac.get('interbank_on')}% (@ {ib_dt})"
        if fx_src == "YAHOO_VND_X":
            fx_line += "\n⚠️ Fallback FX: VCB_JSON_API lỗi -> dùng Yahoo VND=X"
        lines.extend([
            f"Thời điểm: {s.get('finished_at', '-')} | Thời lượng: {s.get('duration_sec', '-')}s",
            f"Mới: +{s.get('total_new_rows', 0)} dòng | Integrity Gate: {'PASS' if g.get('ok') else 'FAIL'}",
            f"• Giá (1D/1H/15m): +{m.get('bars_added', 0)} | 1W resample: {m.get('bars_1w_updated', 0)} | Chỉ số: +{m.get('indices_added', 0)}",
            f"• Khối ngoại/Tự doanh: +{f.get('flow_added', 0)} | Tin tức: +{n.get('news_added', 0)} (lọc rác: +{n.get('news_quarantined', 0)})",
            f"• {fx_line}",
            f"Tổng DB: bars={c.get('gold.fact_market_bars', '-')}, news={c.get('gold.fact_news_signals', '-')}, flow={c.get('gold.fact_investor_flow', '-')}",
        ])
        if g.get("errors"):
            lines.append("Lỗi: " + "; ".join(g["errors"][:3]))
    except Exception as exc:
        lines.append(f"(Không đọc được summary JSON: {exc})")

params = {"chat_id": chat_id, "text": "\n".join(lines)[:3900]}
if thread_id.isdigit():
    params["message_thread_id"] = int(thread_id)
data = urllib.parse.urlencode(params).encode("utf-8")
req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
with urllib.request.urlopen(req, timeout=15) as r:
    r.read()
PY
}

alert_error() {
    local title="$1"
    local msg="$2"
    send_telegram "TG_THREAD_DAILY_SYNC" "${title}" "${msg}"
    send_telegram "TG_THREAD_VM_HEALTH" "${title}" "${msg}"
}

ping_deadmans_switch() {
    [ -f "${TG_ENV}" ] || return 0
    local hc_url
    hc_url=$(awk -F= '/^HEALTHCHECKS_PING_URL=/ {sub(/^[^=]*=/,""); sub(/\r$/,""); gsub(/^["'\'']|["'\'']$/,""); print}' "${TG_ENV}" 2>/dev/null || true)
    if [[ "${hc_url}" == https://* ]]; then
        curl -fsS -m 10 --retry 2 -- "${hc_url}" >/dev/null 2>&1 || echo "[WARN] External Healthchecks ping failed (non-fatal)."
    elif [ -n "${hc_url}" ]; then
        echo "[WARN] Ignoring non-HTTPS HEALTHCHECKS_PING_URL."
    fi
}

exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
    echo "[SKIP] Another da2-daily-sync run holds ${LOCK_FILE}"
    exit 0
fi

on_exit() {
    local rc=$?
    if [ "${CLEANUP_STAGING}" -eq 1 ]; then
        rm -rf "${STAGING_DIR}"
    fi
    if [ "${rc}" -ne 0 ] && [ "${SYNC_STATE_RECORDED}" -eq 0 ]; then
        record_sync_state "failed" "unexpected_exit_${rc}"
        /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
    fi
}
trap on_exit EXIT

# 1. Disk space guard (>= 3 GB free)
FREE_KB=$(df -Pk /opt/da2 | awk 'NR==2 {print $4}')
if [ "${FREE_KB}" -lt "${MIN_FREE_KB}" ]; then
    echo "[ERROR] Insufficient disk space on /opt/da2: ${FREE_KB} KB < ${MIN_FREE_KB} KB"
    record_sync_state "failed" "insufficient_disk_space"
    /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
    alert_error "🚨 LỖI ĐẦY Ổ ĐĨA" "Ổ /opt/da2 chỉ còn $((FREE_KB / 1024)) MB trống (< 3072 MB)."
    exit 1
fi

# 2. Prepare isolated staging copy (never touch live :ro bind-mount while running)
rm -rf "${STAGING_DIR}"
CLEANUP_STAGING=1
cp -a "${DATA_DIR}" "${STAGING_DIR}"
mkdir -p "${DLQ_DIR}"
chown -R 10001:10001 "${STAGING_DIR}" "${LOG_DIR}" "${DLQ_DIR}"

# 3. Execute cli_15 inside ephemeral memory-capped container (image embeds cli_15 + src/)
if ! docker run --rm \
    --cap-drop=ALL --security-opt=no-new-privileges --pids-limit=128 \
    --memory=1536m --memory-swap=2048m --cpus=1.5 \
    -v "${STAGING_DIR}:/data" \
    -v "${DLQ_DIR}:/dlq_v2" \
    -v "${LOG_DIR}:/logs" \
    -e LAKEHOUSE_DATA_ROOT=/data \
    -e DA2_DLQ_ROOT=/dlq_v2 \
    -e LAKEHOUSE_MAX_MEMORY=1024MB \
    -e PYTHONPATH=/app \
    --entrypoint python \
    da2-api:latest \
    apps/data_pipelines/cli_15_vm_daily_incremental_sync.py \
        --data-root /data \
        --materialize-duckdb \
        --summary-json /logs/last_sync_summary.json; then
    echo "[ERROR] cli_15 exited non-zero; keeping live data untouched."
    record_sync_state "failed" "cli_15_nonzero"
    /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
    alert_error "🚨 SYNC THẤT BẠI" "cli_15 lỗi khi chạy. Dữ liệu live vẫn an toàn. Kiểm tra: journalctl -u da2-daily-sync.service -n 50"
    exit 1
fi

# 4. Check summary status and skip swap if zero new rows (weekend/holiday)
read_summary_field() {
    python3 - "$1" "$2" <<'PY'
import json, os, stat, sys
path, mode = sys.argv[1], sys.argv[2]
flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
fd = os.open(path, flags)
try:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_size > 1048576:
        raise ValueError("unsafe summary file")
    with os.fdopen(fd, "r", encoding="utf-8") as fh:
        fd = -1
        d = json.loads(fh.read(1048577))
finally:
    if fd >= 0:
        os.close(fd)
if mode == "gate":
    print("1" if d.get("integrity_gate", {}).get("ok") else "0")
else:
    print(int(d.get("total_new_rows", 0)))
PY
}

GATE_OK=$(read_summary_field "${SUMMARY_FILE}" gate || echo "0")
if [ "${GATE_OK}" != "1" ]; then
    echo "[ERROR] Integrity gate failed; keeping live data untouched."
    record_sync_state "failed" "integrity_gate_failed"
    /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
    alert_error "🚨 INTEGRITY GATE FAIL" "Chặn swap để bảo vệ dữ liệu đang chạy."
    exit 1
fi

TOTAL_NEW=$(read_summary_field "${SUMMARY_FILE}" total_new || echo "0")
if [ "${TOTAL_NEW}" -le 0 ]; then
    echo "[NOOP] total_new_rows=${TOTAL_NEW}; skipping atomic swap and da2-api restart."
    record_sync_state "ok" "noop"
    /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
    ping_deadmans_switch
    send_telegram "TG_THREAD_DAILY_SYNC" "ℹ️ NO-OP (Cuối tuần / Ngày lễ)" "Không có dữ liệu mới — giữ nguyên da2-api (không restart)."
    exit 0
fi

# 4b. Feature-flagged Git-for-Data zero-copy WAP branch/diff/merge path (default OFF until shadow benchmark passes)
if [ "${USE_GIT_FOR_DATA}" = "1" ] && [ -f "${LAKE_GIT_ROOT}/refs/heads/main" ]; then
    SYNC_BRANCH="sync/$(date -u +%Y-%m-%d)"
    chown -R 10001:10001 "${LAKE_GIT_ROOT}"
    if ! docker run --rm \
        --cap-drop=ALL --security-opt=no-new-privileges --pids-limit=128 \
        --memory=1024m --memory-swap=1536m --cpus=1.0 \
        -v "${LAKE_GIT_ROOT}:/lake" \
        -v "${STAGING_DIR}:/staging:ro" \
        -e PYTHONPATH=/app \
        -e SYNC_BRANCH="${SYNC_BRANCH}" \
        --entrypoint python \
        da2-api:latest \
        -c "
import os, sys
from apps.data_pipelines.cli_17_git_for_data import main as gfd_main
br = os.environ['SYNC_BRANCH']
if gfd_main(['--git-root', '/lake', 'branch', br, '--from', 'main']) != 0:
    sys.exit(1)
if gfd_main(['--git-root', '/lake', 'commit', br, '-m', 'Daily sync ' + br, '--changed-dir', '/staging', '--mount-prefix', '/lake']) != 0:
    sys.exit(1)
if gfd_main(['--git-root', '/lake', 'merge', br, 'main', '--run-wap-gate', '--mount-prefix', '/lake']) != 0:
    sys.exit(2)
"; then
        echo "[ERROR] Git-for-Data WAP merge blocked; keeping live main ref untouched."
        record_sync_state "failed" "gfd_wap_merge_blocked"
        /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
        alert_error "🚨 GIT-FOR-DATA CHẶN MERGE" "Nhánh ${SYNC_BRANCH} bị chặn bởi WAP Gate / Data Diff. Dữ liệu live vẫn an toàn."
        exit 1
    fi
    record_sync_state "ok" "gfd_merged"
    /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
    ping_deadmans_switch
    echo "[OK] Git-for-Data branch ${SYNC_BRANCH} merged atomically (0s downtime)."
    send_telegram "TG_THREAD_DAILY_SYNC" "✅ THÀNH CÔNG (Git-for-Data)" "Đã merge atomic nhánh ${SYNC_BRANCH} — 0s downtime."
    exit 0
fi

# 5. Atomic swap with single rollback backup
chown -R 10001:10001 "${STAGING_DIR}"
rm -rf "${PREV_DIR}"
mv "${DATA_DIR}" "${PREV_DIR}"
mv "${STAGING_DIR}" "${DATA_DIR}"
CLEANUP_STAGING=0

docker restart da2-api

# 6. Post-swap healthcheck (30s) with automatic rollback
HEALTHY=0
for _ in $(seq 1 15); do
    if curl -sf http://127.0.0.1:8000/api/healthz >/dev/null 2>&1; then
        HEALTHY=1
        break
    fi
    sleep 2
done

if [ "${HEALTHY}" -ne 1 ]; then
    echo "[ERROR] Post-swap healthcheck failed; rolling back to ${PREV_DIR}!"
    if [ -d "${PREV_DIR}" ]; then
        rm -rf "${FAILED_DIR}"
        mv "${DATA_DIR}" "${FAILED_DIR}"
        mv "${PREV_DIR}" "${DATA_DIR}"
    fi
    docker restart da2-api || true
    record_sync_state "failed" "post_swap_healthcheck_rollback"
    /usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
    alert_error "🚨 ROLLBACK TỰ ĐỘNG" "Healthcheck /api/healthz lỗi sau swap. Đã khôi phục bản /opt/da2/data_prev!"
    exit 1
fi

record_sync_state "ok" "swapped"
/usr/bin/python3 /usr/local/bin/da2_export_metrics.py || true
ping_deadmans_switch
echo "[OK] Daily sync swapped and verified healthy (total_new_rows=${TOTAL_NEW})."
send_telegram "TG_THREAD_DAILY_SYNC" "✅ THÀNH CÔNG" "Đã swap atomic và kiểm chứng /api/healthz OK."
