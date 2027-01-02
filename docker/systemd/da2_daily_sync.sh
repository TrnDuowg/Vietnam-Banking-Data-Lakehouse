#!/usr/bin/env bash
set -euo pipefail

LOCK_FILE="${DA2_LOCK_FILE:-/var/lock/da2_daily_sync.lock}"
DATA_DIR="${DA2_DATA_DIR:-/opt/da2/data}"
DLQ_DIR="${DA2_DLQ_DIR:-/opt/da2/dlq_v2}"
LAKE_GIT_ROOT="${LAKEHOUSE_GIT_ROOT:-/opt/da2/lake}"
USE_GIT_FOR_DATA="${USE_GIT_FOR_DATA:-0}"
STAGING_DIR="${DA2_STAGING_DIR:-/opt/da2/data_staging}"
PREV_DIR="${DA2_PREV_DIR:-/opt/da2/data_prev}"
FAILED_DIR="${DA2_FAILED_DIR:-/opt/da2/data_failed}"
LOG_DIR="${DA2_LOG_DIR:-/opt/da2/logs}"
SUMMARY_FILE="${LOG_DIR}/last_sync_summary.json"
STATE_FILE="${LOG_DIR}/last_sync_state.json"
TG_ENV="${DA2_TG_ENV:-/opt/da2/telegram.env}"
EXPORTER_BIN="${DA2_EXPORTER_BIN:-/usr/local/bin/da2_export_metrics.py}"
HEALTHZ_URL="${DA2_HEALTHZ_URL:-http://127.0.0.1:8000/api/healthz}"

SYNC_STATE_RECORDED=0
CLEANUP_STAGING=0
MOVED_PREV=0
PYTHON_BIN="/usr/bin/python3"
if [ ! -x "${PYTHON_BIN}" ]; then
    PYTHON_BIN="$(command -v python3 || echo python3)"
fi

record_sync_state() {
    local st="$1"
    local reason="${2:-}"
    if "${PYTHON_BIN}" - "${STATE_FILE}" "${st}" "${reason}" <<'PY'; then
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
        fd = -1
        json.dump(payload, fh, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, out)
except Exception:
    if fd >= 0:
        os.close(fd)
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
PY
        SYNC_STATE_RECORDED=1
    else
        echo "[WARN] Failed to persist sync state (${st}/${reason}) to ${STATE_FILE}" >&2
    fi
}
MIN_FREE_KB=$((3 * 1024 * 1024)) # 3 GB

mkdir -p "${LOG_DIR}"

send_telegram() {
    local thread_key="$1"
    local status_label="$2"
    local detail_msg="${3:-}"
    local include_summary="${4:-1}"
    [ -f "${TG_ENV}" ] || return 0
    "${PYTHON_BIN}" - "${TG_ENV}" "${SUMMARY_FILE}" "${thread_key}" "${status_label}" "${detail_msg}" "${include_summary}" <<'PY' || true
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

tg_env, summary_path, thread_key, status_label, detail_msg, include_summary = sys.argv[1:7]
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
if include_summary == "1" and sp.exists():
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
    local include_summary="${3:-1}"
    send_telegram "TG_THREAD_DAILY_SYNC" "${title}" "${msg}" "${include_summary}"
    send_telegram "TG_THREAD_VM_HEALTH" "${title}" "${msg}" "${include_summary}"
}

refresh_metrics() {
    "${PYTHON_BIN}" "${EXPORTER_BIN}" || true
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
    if [ "${MOVED_PREV}" -eq 1 ] && [ ! -d "${DATA_DIR}" ] && [ -d "${PREV_DIR}" ]; then
        mv "${PREV_DIR}" "${DATA_DIR}" || true
    fi
    if [ "${CLEANUP_STAGING}" -eq 1 ]; then
        rm -rf "${STAGING_DIR}" || true
    fi
    if [ "${rc}" -ne 0 ] && [ "${SYNC_STATE_RECORDED}" -eq 0 ]; then
        record_sync_state "failed" "unexpected_exit_${rc}"
        refresh_metrics
    fi
}
trap on_exit EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

# 1. Disk space guard (at least max(3 GB, DATA_DIR + 1 GB) free)
FREE_KB=$(df -Pk "${DATA_DIR}" | awk 'NR==2 {print $4}')
DATA_KB=$(du -sk "${DATA_DIR}" 2>/dev/null | awk '{print $1}')
DATA_KB="${DATA_KB:-0}"
REQ_FREE_KB=$((DATA_KB + 1048576))
if [ "${REQ_FREE_KB}" -lt "${MIN_FREE_KB}" ]; then
    REQ_FREE_KB="${MIN_FREE_KB}"
fi
if [ "${FREE_KB}" -lt "${REQ_FREE_KB}" ]; then
    echo "[ERROR] Insufficient disk space for ${DATA_DIR}: ${FREE_KB} KB < ${REQ_FREE_KB} KB"
    record_sync_state "failed" "insufficient_disk_space"
    refresh_metrics
    alert_error "🚨 LỖI ĐẦY Ổ ĐĨA" "Ổ chỉ còn $((FREE_KB / 1024)) MB trống (< $((REQ_FREE_KB / 1024)) MB)." "0"
    exit 1
fi

# 2. Prepare isolated staging copy (never touch live :ro bind-mount while running)
rm -rf "${STAGING_DIR}"
CLEANUP_STAGING=1
cp -a "${DATA_DIR}" "${STAGING_DIR}"
mkdir -p "${DLQ_DIR}"
chown -R 10001:10001 "${STAGING_DIR}" "${LOG_DIR}" "${DLQ_DIR}"

# 3. Execute cli_15 inside ephemeral memory-capped container (image embeds cli_15 + src/)
CLI15_RC=0
docker run --rm \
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
        --summary-json /logs/last_sync_summary.json || CLI15_RC=$?
if [ "${CLI15_RC}" -ne 0 ]; then
    FAIL_REASON="cli_15_nonzero"
    FAIL_TITLE="🚨 SYNC THẤT BẠI"
    FAIL_MSG="cli_15 lỗi khi chạy (rc=${CLI15_RC}). Dữ liệu live vẫn an toàn. Kiểm tra: journalctl -u da2-daily-sync.service -n 50"
    INC_SUM="0"
    if [ "${CLI15_RC}" -eq 2 ]; then
        FAIL_REASON="contract_circuit_breaker_tripped"
        FAIL_TITLE="🚨 CONTRACT CIRCUIT BREAKER CHẶN SYNC"
        FAIL_MSG="Data Contract chặn batch (rc=2). Dữ liệu live vẫn an toàn. Kiểm tra: journalctl -u da2-daily-sync.service -n 50"
        INC_SUM="1"
    fi
    echo "[ERROR] cli_15 exited rc=${CLI15_RC} (${FAIL_REASON}); keeping live data untouched."
    record_sync_state "failed" "${FAIL_REASON}"
    refresh_metrics
    alert_error "${FAIL_TITLE}" "${FAIL_MSG}" "${INC_SUM}"
    exit 1
fi

# 4. Check summary status and skip swap only when no rows or in-place values changed
read_summary_field() {
    "${PYTHON_BIN}" - "$1" "$2" <<'PY'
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
elif mode == "changed":
    if "data_changed" in d:
        print("1" if d.get("data_changed") else "0")
    else:
        print("1" if int(d.get("total_new_rows", 0)) > 0 else "0")
else:
    print(int(d.get("total_new_rows", 0)))
PY
}

GATE_OK=$(read_summary_field "${SUMMARY_FILE}" gate || echo "0")
if [ "${GATE_OK}" != "1" ]; then
    echo "[ERROR] Integrity gate failed; keeping live data untouched."
    record_sync_state "failed" "integrity_gate_failed"
    refresh_metrics
    alert_error "🚨 INTEGRITY GATE FAIL" "Chặn swap để bảo vệ dữ liệu đang chạy."
    exit 1
fi

TOTAL_NEW=$(read_summary_field "${SUMMARY_FILE}" total_new || echo "0")
DATA_CHANGED=$(read_summary_field "${SUMMARY_FILE}" changed || echo "0")
if [ "${DATA_CHANGED}" != "1" ]; then
    echo "[NOOP] total_new_rows=${TOTAL_NEW} data_changed=${DATA_CHANGED}; skipping atomic swap and da2-api restart."
    record_sync_state "ok" "noop"
    refresh_metrics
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
        refresh_metrics
        alert_error "🚨 GIT-FOR-DATA CHẶN MERGE" "Nhánh ${SYNC_BRANCH} bị chặn bởi WAP Gate / Data Diff. Dữ liệu live vẫn an toàn."
        exit 1
    fi
    record_sync_state "ok" "gfd_merged"
    refresh_metrics
    ping_deadmans_switch
    echo "[OK] Git-for-Data branch ${SYNC_BRANCH} merged atomically (0s downtime)."
    send_telegram "TG_THREAD_DAILY_SYNC" "✅ THÀNH CÔNG (Git-for-Data)" "Đã merge atomic nhánh ${SYNC_BRANCH} — 0s downtime."
    exit 0
fi

# 5. Atomic swap with partial-swap recovery and single rollback backup
chown -R 10001:10001 "${STAGING_DIR}"
rm -rf "${PREV_DIR}"
mv "${DATA_DIR}" "${PREV_DIR}"
MOVED_PREV=1
if ! mv "${STAGING_DIR}" "${DATA_DIR}"; then
    echo "[ERROR] Failed moving ${STAGING_DIR} into ${DATA_DIR}; restoring ${PREV_DIR}!"
    mv "${PREV_DIR}" "${DATA_DIR}" || true
    MOVED_PREV=0
    record_sync_state "failed" "atomic_swap_failed_restored"
    refresh_metrics
    alert_error "🚨 LỖI SWAP ATOMIC" "Không thể chuyển staging vào data. Đã khôi phục bản ${PREV_DIR}!"
    exit 1
fi
MOVED_PREV=0
CLEANUP_STAGING=0

rollback_and_exit() {
    local reason="$1"
    local title="$2"
    local msg="$3"
    if [ -d "${PREV_DIR}" ]; then
        if [ -d "${DATA_DIR}" ]; then
            rm -rf "${FAILED_DIR}"
            mv "${DATA_DIR}" "${FAILED_DIR}"
        fi
        mv "${PREV_DIR}" "${DATA_DIR}"
    fi
    docker restart da2-api || true
    record_sync_state "failed" "${reason}"
    refresh_metrics
    alert_error "${title}" "${msg}"
    exit 1
}

if ! docker restart da2-api; then
    echo "[ERROR] docker restart da2-api failed after swap; rolling back to ${PREV_DIR}!"
    rollback_and_exit "post_swap_restart_failed_rollback" "🚨 ROLLBACK TỰ ĐỘNG" "docker restart da2-api thất bại sau swap. Đã khôi phục ${PREV_DIR}!"
fi

# 6. Post-swap healthcheck (30s) with automatic rollback
HEALTHY=0
for _ in $(seq 1 15); do
    if curl -sf "${HEALTHZ_URL}" >/dev/null 2>&1; then
        HEALTHY=1
        break
    fi
    sleep 2
done

if [ "${HEALTHY}" -ne 1 ]; then
    echo "[ERROR] Post-swap healthcheck failed; rolling back to ${PREV_DIR}!"
    rollback_and_exit "post_swap_healthcheck_rollback" "🚨 ROLLBACK TỰ ĐỘNG" "Healthcheck /api/healthz lỗi sau swap. Đã khôi phục bản ${PREV_DIR}!"
fi

record_sync_state "ok" "swapped"
refresh_metrics
ping_deadmans_switch
echo "[OK] Daily sync swapped and verified healthy (total_new_rows=${TOTAL_NEW})."
send_telegram "TG_THREAD_DAILY_SYNC" "✅ THÀNH CÔNG" "Đã swap atomic và kiểm chứng /api/healthz OK."
