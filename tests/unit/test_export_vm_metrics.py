"""Unit tests for `docker/monitoring/da2_export_metrics.py`, Grafana Unified Alerting & Dashboard v3."""
from __future__ import annotations

import importlib.util
import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORTER_PATH = REPO_ROOT / "docker" / "monitoring" / "da2_export_metrics.py"
PROMETHEUS_CFG_PATH = REPO_ROOT / "docker" / "monitoring" / "prometheus" / "prometheus.yml"
ALERTING_DIR = REPO_ROOT / "docker" / "monitoring" / "grafana" / "provisioning" / "alerting"
DASHBOARD_PATH = REPO_ROOT / "docker" / "monitoring" / "grafana" / "dashboards" / "da2_lakehouse_ops.json"


def _load_exporter():
    spec = importlib.util.spec_from_file_location("da2_export_metrics", EXPORTER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _OkHealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, format, *args):
        return


def test_exporter_emits_valid_prometheus_metrics_when_api_up_and_summary_valid(tmp_path: Path):
    mod = _load_exporter()
    server = HTTPServer(("127.0.0.1", 0), _OkHealthHandler)
    port = server.server_address[1]
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        summary = tmp_path / "last_sync_summary.json"
        summary.write_text(
            json.dumps(
                {
                    "status": "ok",
                    "finished_at": "2026-12-29T19:02:31Z",
                    "duration_sec": 60.92,
                    "total_new_rows": 619,
                    "stage1_market": {"bars_added": 566},
                    "stage2_flow": {"flow_added": 27},
                    "stage3_news": {"news_added": 23, "news_quarantined": 143},
                    "integrity_gate": {
                        "ok": True,
                        "db_size_bytes": 411578368,
                        "counts": {"gold.fact_market_bars": 320689, "mdm.banks": 28},
                    },
                }
            ),
            encoding="utf-8",
        )
        text = mod.build_metrics_text(
            summary_path=summary,
            state_path=tmp_path / "missing_state.json",
            git_root=tmp_path / "no_git",
            dlq_root=tmp_path / "no_dlq",
            health_url=f"http://127.0.0.1:{port}/api/healthz",
        )
    finally:
        server.shutdown()
        server.server_close()

    assert "da2_api_up 1" in text
    assert "da2_dq_gate_ok 1" in text
    assert "da2_sync_status 1" in text
    assert "da2_sync_duration_seconds 60.92" in text
    assert "da2_sync_total_new_rows 619" in text
    assert "da2_sync_news_quarantined 143" in text
    assert "da2_duckdb_size_bytes 411578368" in text
    assert 'da2_table_rows{table="gold.fact_market_bars"} 320689' in text
    assert 'da2_table_rows{table="mdm.banks"} 28' in text

    sample_re = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*(\{[^}]*\})?\s+-?\d+(\.\d+)?$")
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            assert sample_re.match(line), f"Invalid Prometheus line: {line}"


def test_exporter_handles_down_api_and_missing_or_corrupt_summary(tmp_path: Path):
    mod = _load_exporter()
    missing = tmp_path / "does_not_exist.json"
    no_state = tmp_path / "no_state.json"
    no_git = tmp_path / "no_git"
    no_dlq = tmp_path / "no_dlq"
    t_miss = mod.build_metrics_text(
        summary_path=missing,
        state_path=no_state,
        git_root=no_git,
        dlq_root=no_dlq,
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_api_up 0" in t_miss
    assert "da2_sync_status" not in t_miss

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{broken-json", encoding="utf-8")
    t_corrupt = mod.build_metrics_text(
        summary_path=corrupt,
        state_path=no_state,
        git_root=no_git,
        dlq_root=no_dlq,
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_api_up 0" in t_corrupt
    assert "da2_dq_gate_ok 0" in t_corrupt
    assert "da2_sync_status 0" in t_corrupt

    # Fresh VM: summary absent, state_path reports contract CB trip -> must still emit status=0 and cb=1
    state_cb = tmp_path / "state_cb.json"
    state_cb.write_text(
        json.dumps({"status": "failed", "updated_at": "2027-01-02T19:02:00Z", "reason": "contract_circuit_breaker_tripped"}),
        encoding="utf-8",
    )
    t_state_only = mod.build_metrics_text(
        summary_path=missing,
        state_path=state_cb,
        git_root=no_git,
        dlq_root=no_dlq,
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_sync_status 0" in t_state_only
    assert "da2_contract_circuit_breaker_tripped 1" in t_state_only

    # Corrupt state_path must fail closed
    state_bad = tmp_path / "state_bad.json"
    state_bad.write_text("{bad", encoding="utf-8")
    t_state_bad = mod.build_metrics_text(
        summary_path=missing,
        state_path=state_bad,
        git_root=no_git,
        dlq_root=no_dlq,
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_sync_status 0" in t_state_bad


def test_exporter_marks_sync_status_failed_when_newer_state_file_reports_crash(tmp_path: Path):
    mod = _load_exporter()
    summary = tmp_path / "last_sync_summary.json"
    summary.write_text(
        json.dumps(
            {
                "status": "ok",
                "finished_at": "2027-01-01T19:02:38Z",
                "duration_sec": 60.0,
                "total_new_rows": 100,
                "integrity_gate": {"ok": True, "db_size_bytes": 1000, "counts": {}},
            }
        ),
        encoding="utf-8",
    )
    state = tmp_path / "last_sync_state.json"
    state.write_text(
        json.dumps({"status": "failed", "updated_at": "2027-01-02T19:03:22Z", "reason": "cli_15_nonzero"}),
        encoding="utf-8",
    )
    text = mod.build_metrics_text(
        summary_path=summary,
        state_path=state,
        git_root=tmp_path / "no_git",
        dlq_root=tmp_path / "no_dlq",
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_sync_status 0" in text
    assert f"da2_sync_last_finished_timestamp_seconds {int(mod._parse_iso_ts('2027-01-01T19:02:38Z'))}" in text

    # Older failure marker must NOT override a newer successful summary
    state.write_text(
        json.dumps({"status": "failed", "updated_at": "2027-01-01T10:00:00Z", "reason": "old_failure"}),
        encoding="utf-8",
    )
    text_ok = mod.build_metrics_text(
        summary_path=summary,
        state_path=state,
        git_root=tmp_path / "no_git",
        dlq_root=tmp_path / "no_dlq",
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_sync_status 1" in text_ok


def test_grafana_alerting_provisioning_and_dashboard_v4_consistency(tmp_path: Path):
    from src.serving.alerts.store import AlertsStore

    mod = _load_exporter()
    summary = tmp_path / "s.json"
    summary.write_text(
        json.dumps(
            {
                "status": "ok",
                "finished_at": "2026-12-29T19:02:31Z",
                "duration_sec": 12.0,
                "total_new_rows": 10,
                "integrity_gate": {"ok": True, "db_size_bytes": 100, "counts": {"gold.fact_macro_daily": 7821}},
            }
        ),
        encoding="utf-8",
    )
    alerts_db = tmp_path / "alerts.sqlite"
    AlertsStore(alerts_db).init_db()
    exported_text = mod.build_metrics_text(
        summary_path=summary,
        state_path=tmp_path / "no_state.json",
        git_root=tmp_path / "no_git",
        dlq_root=tmp_path / "no_dlq",
        alerts_db_path=alerts_db,
        health_url="http://127.0.0.1:1/unreachable",
    )
    exported_names = set(re.findall(r"^# TYPE (da2_[a-z0-9_]+) ", exported_text, flags=re.M))

    # 1. Prometheus scrapes da2_api and has no duplicated rule_files
    prom_cfg = yaml.safe_load(PROMETHEUS_CFG_PATH.read_text(encoding="utf-8"))
    assert "rule_files" not in prom_cfg
    job_names = {j["job_name"] for j in prom_cfg["scrape_configs"]}
    assert {"prometheus", "node_exporter", "da2_api"} <= job_names

    # 2. Grafana Unified Alerting contact point, policy, and 10 rules
    cp_cfg = yaml.safe_load((ALERTING_DIR / "contact-points.yml").read_text(encoding="utf-8"))
    rec = cp_cfg["contactPoints"][0]["receivers"][0]
    assert rec["type"] == "telegram"
    assert rec["disableResolveMessage"] is False
    assert rec["settings"]["bottoken"] == "${TELEGRAM_BOT_TOKEN}"
    assert rec["settings"]["chatid"] == "${TELEGRAM_CHAT_ID}"
    assert rec["settings"]["message_thread_id"] == "${TG_THREAD_VM_HEALTH}"

    pol_cfg = yaml.safe_load((ALERTING_DIR / "policies.yml").read_text(encoding="utf-8"))
    assert pol_cfg["policies"][0]["receiver"] == "da2-telegram-vm-health"

    rules_cfg = yaml.safe_load((ALERTING_DIR / "rules.yml").read_text(encoding="utf-8"))
    rules = rules_cfg["groups"][0]["rules"]
    assert len(rules) == 10
    rule_uids = {r["uid"] for r in rules}
    assert rule_uids == {
        "da2_api_down",
        "da2_api_5xx_high",
        "da2_api_p95_slow",
        "da2_daily_sync_stale",
        "da2_dq_gate_failed",
        "da2_disk_low",
        "da2_ram_low",
        "da2_email_dlq_nonzero",
        "da2_daily_sync_failed",
        "da2_contract_cb_tripped",
    }
    by_uid = {r["uid"]: r for r in rules}
    assert by_uid["da2_api_5xx_high"]["noDataState"] == "OK"
    assert by_uid["da2_api_p95_slow"]["noDataState"] == "OK"
    assert by_uid["da2_email_dlq_nonzero"]["noDataState"] == "OK"
    assert by_uid["da2_daily_sync_failed"]["noDataState"] == "OK"
    assert by_uid["da2_contract_cb_tripped"]["noDataState"] == "OK"
    for r in rules:
        for step in r["data"]:
            if step.get("model", {}).get("type") == "reduce":
                mode = step["model"].get("settings", {}).get("mode")
                assert mode in {"dropNN", "replaceNN"}, f"Unsupported Grafana reduce mode in {r['uid']}: {mode}"

    rule_exprs = " ".join(
        step["model"].get("expr", "")
        for r in rules
        for step in r["data"]
        if step.get("datasourceUid") == "prometheus"
    )

    # 3. Dashboard v4 has 17 non-overlapping panels and all da2_* metrics match exporter
    dash_data = json.loads(DASHBOARD_PATH.read_text(encoding="utf-8"))
    assert dash_data["version"] == 4
    assert len(dash_data["panels"]) == 17

    occupied: set[tuple[int, int]] = set()
    for panel in dash_data["panels"]:
        g = panel["gridPos"]
        for gx in range(g["x"], g["x"] + g["w"]):
            for gy in range(g["y"], g["y"] + g["h"]):
                assert (gx, gy) not in occupied, f"Overlapping panel grid at ({gx},{gy}) for {panel['title']}"
                occupied.add((gx, gy))

    dash_exprs = " ".join(
        t.get("expr", "") for p in dash_data["panels"] for t in p.get("targets", [])
    )
    unquoted_exprs = re.sub(r'"[^"]*"', "", rule_exprs + " " + dash_exprs)
    referenced = set(re.findall(r"\bda2_[a-z0-9_]+\b", unquoted_exprs))
    missing = referenced - exported_names
    assert not missing, f"Metrics referenced in rules/dashboard but not exported: {sorted(missing)}"


def test_render_contact_points_quotes_strings_atomically_and_fails_closed(tmp_path: Path):
    """render_contact_points.py renders quoted string values for Grafana 11.4 and fails closed on missing keys."""
    import pytest

    script_path = REPO_ROOT / "docker" / "monitoring" / "render_contact_points.py"
    assert script_path.exists(), f"Missing {script_path}"
    spec = importlib.util.spec_from_file_location("render_contact_points", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    template_path = ALERTING_DIR / "contact-points.yml"
    out_path = tmp_path / "contact-points.yml"

    env_ok = tmp_path / ".env"
    env_ok.write_text(
        'TELEGRAM_BOT_TOKEN=123456:TEST_TOKEN_VAL\nTELEGRAM_CHAT_ID=-100999888777\nTG_THREAD_VM_HEALTH=2\n',
        encoding="utf-8",
    )
    mod.render_contact_points(
        template_path=template_path,
        env_path=env_ok,
        output_path=out_path,
        apply_grafana_owner=False,
    )
    rendered_text = out_path.read_text(encoding="utf-8")
    assert "${" not in rendered_text
    assert 'chatid: "-100999888777"' in rendered_text
    assert 'message_thread_id: "2"' in rendered_text
    assert 'bottoken: "123456:TEST_TOKEN_VAL"' in rendered_text
    parsed = yaml.safe_load(rendered_text)
    settings = parsed["contactPoints"][0]["receivers"][0]["settings"]
    assert isinstance(settings["chatid"], str)
    assert isinstance(settings["message_thread_id"], str)
    assert settings["chatid"] == "-100999888777"
    assert settings["message_thread_id"] == "2"

    env_missing = tmp_path / ".env.missing"
    env_missing.write_text("TELEGRAM_BOT_TOKEN=123456:ONLY_TOKEN\n", encoding="utf-8")
    with pytest.raises(ValueError, match="TELEGRAM_CHAT_ID"):
        mod.render_contact_points(
            template_path=template_path,
            env_path=env_missing,
            output_path=tmp_path / "should_not_exist.yml",
            apply_grafana_owner=False,
        )
    assert not (tmp_path / "should_not_exist.yml").exists()

    env_bad_thread = tmp_path / ".env.bad"
    env_bad_thread.write_text(
        "TELEGRAM_BOT_TOKEN=123456:TOKEN\nTELEGRAM_CHAT_ID=-100123\nTG_THREAD_VM_HEALTH=not-an-int\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="TG_THREAD_VM_HEALTH"):
        mod.render_contact_points(
            template_path=template_path,
            env_path=env_bad_thread,
            output_path=tmp_path / "bad.yml",
            apply_grafana_owner=False,
        )


def test_daily_sync_script_records_failed_state_on_all_error_exits_including_low_disk(tmp_path: Path):
    """Every `exit 1` branch in da2_daily_sync.sh (including disk guard & unexpected set -e trap) records failed state and exports metrics."""
    script_path = REPO_ROOT / "docker" / "systemd" / "da2_daily_sync.sh"
    raw_bytes = script_path.read_bytes()
    assert b"\r\n" not in raw_bytes, "da2_daily_sync.sh must use LF line endings for Linux systemd"
    script_text = raw_bytes.decode("utf-8")
    lines = script_text.splitlines()
    exit1_lines = [idx for idx, line in enumerate(lines) if line.strip() == "exit 1"]
    assert len(exit1_lines) >= 4, f"Expected >= 4 failure exits in da2_daily_sync.sh, got {len(exit1_lines)}"

    for idx in exit1_lines:
        window = "\n".join(lines[max(0, idx - 10) : idx])
        assert 'record_sync_state "failed"' in window, (
            f"exit 1 at da2_daily_sync.sh:{idx + 1} missing record_sync_state \"failed\""
        )
        assert "refresh_metrics" in window, (
            f"exit 1 at da2_daily_sync.sh:{idx + 1} missing refresh_metrics"
        )
        assert window.index("refresh_metrics") < window.index("alert_error"), (
            f"exit 1 at da2_daily_sync.sh:{idx + 1} should export metrics BEFORE blocking on Telegram alert_error"
        )

    assert "trap on_exit EXIT" in script_text
    assert "trap - EXIT" not in script_text
    assert 'record_sync_state "failed" "unexpected_exit_${rc}"' in script_text
    assert "contract_circuit_breaker_tripped" in script_text
    assert "trap 'exit 143' TERM" in script_text
    assert "trap 'exit 130' INT" in script_text

    import os
    import shutil
    import subprocess
    import sys

    bash_bin = shutil.which("bash")
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    if git_bash.exists():
        bash_bin = str(git_bash)
    assert bash_bin is not None, "bash is required to execute da2_daily_sync.sh"

    syntax_res = subprocess.run([bash_bin, "-n", str(script_path)], capture_output=True, text=True)
    assert syntax_res.returncode == 0, syntax_res.stderr

    def _to_posix(p: Path) -> str:
        s = p.resolve().as_posix()
        if len(s) >= 2 and s[1] == ":":
            return f"/{s[0].lower()}{s[2:]}"
        return s

    py_posix = _to_posix(Path(sys.executable))

    def _run_scenario(name: str, *, df_avail_kb: int, docker_run_rc: int, docker_restart_rc: int = 0, summary_payload: dict | None = None) -> tuple[subprocess.CompletedProcess, dict, str, Path]:
        root = tmp_path / name
        bin_dir = root / "bin"
        data_dir = root / "data"
        log_dir = root / "logs"
        dlq_dir = root / "dlq_v2"
        bin_dir.mkdir(parents=True)
        data_dir.mkdir(parents=True)
        (data_dir / "sentinel.txt").write_text("orig", encoding="utf-8")
        log_dir.mkdir(parents=True)
        dlq_dir.mkdir(parents=True)
        if summary_payload is not None:
            (log_dir / "last_sync_summary.json").write_text(json.dumps(summary_payload), encoding="utf-8")
        events_log = root / "events.log"
        exporter_stub = root / "exporter_stub.py"
        exporter_stub.write_text(
            f"from pathlib import Path\nPath(r'{events_log.as_posix()}').open('a', encoding='utf-8').write('EXPORTER\\n')\n",
            encoding="utf-8",
        )
        for tool_name, body in {
            "python3": f"#!/usr/bin/env bash\nexec '{py_posix}' \"$@\"\n",
            "flock": "#!/usr/bin/env bash\nexit 0\n",
            "chown": "#!/usr/bin/env bash\nexit 0\n",
            "curl": "#!/usr/bin/env bash\nexit 0\n",
            "df": f"#!/usr/bin/env bash\necho 'Filesystem 1024-blocks Used Available Capacity Mounted on'\necho '/dev/root 30000000 10000000 {df_avail_kb} 34% /'\n",
            "du": "#!/usr/bin/env bash\necho '1024\t/data'\n",
            "docker": (
                f"#!/usr/bin/env bash\n"
                f"echo \"DOCKER:$1\" >> '{_to_posix(events_log)}'\n"
                f"if [ \"$1\" = \"run\" ]; then exit {docker_run_rc}; fi\n"
                f"if [ \"$1\" = \"restart\" ]; then exit {docker_restart_rc}; fi\n"
                f"exit 0\n"
            ),
        }.items():
            f = bin_dir / tool_name
            f.write_bytes(body.encode("utf-8"))
            f.chmod(0o755)
        env = os.environ.copy()
        env.update(
            {
                "DA2_LOCK_FILE": _to_posix(root / "sync.lock"),
                "DA2_DATA_DIR": _to_posix(data_dir),
                "DA2_DLQ_DIR": _to_posix(dlq_dir),
                "DA2_STAGING_DIR": _to_posix(root / "staging"),
                "DA2_PREV_DIR": _to_posix(root / "prev"),
                "DA2_FAILED_DIR": _to_posix(root / "failed"),
                "DA2_LOG_DIR": _to_posix(log_dir),
                "DA2_TG_ENV": _to_posix(root / "no_telegram.env"),
                "DA2_EXPORTER_BIN": _to_posix(exporter_stub),
                "LAKEHOUSE_GIT_ROOT": _to_posix(root / "no_lake"),
                "USE_GIT_FOR_DATA": "0",
            }
        )
        proc = subprocess.run(
            [bash_bin, "-c", f'export PATH="{_to_posix(bin_dir)}:$PATH"; exec bash "{_to_posix(script_path)}"'],
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        state_file = log_dir / "last_sync_state.json"
        assert state_file.exists(), f"{name}: missing state file; rc={proc.returncode}\nstdout={proc.stdout}\nstderr={proc.stderr}"
        state = json.loads(state_file.read_text(encoding="utf-8"))
        events = events_log.read_text(encoding="utf-8") if events_log.exists() else ""
        return proc, state, events, data_dir

    # (a) cli_15 rc=2 -> contract_circuit_breaker_tripped
    p_cb, st_cb, ev_cb, _ = _run_scenario("cb_rc2", df_avail_kb=10_000_000, docker_run_rc=2)
    assert p_cb.returncode == 1
    assert st_cb["status"] == "failed"
    assert st_cb["reason"] == "contract_circuit_breaker_tripped"
    assert "EXPORTER" in ev_cb

    # (b) cli_15 rc=1 -> cli_15_nonzero
    p_err, st_err, _, _ = _run_scenario("cli_rc1", df_avail_kb=10_000_000, docker_run_rc=1)
    assert p_err.returncode == 1
    assert st_err["reason"] == "cli_15_nonzero"

    # (c) low disk -> insufficient_disk_space and docker run never called
    p_disk, st_disk, ev_disk, _ = _run_scenario("low_disk", df_avail_kb=1024, docker_run_rc=0)
    assert p_disk.returncode == 1
    assert st_disk["reason"] == "insufficient_disk_space"
    assert "DOCKER:run" not in ev_disk

    # (d) data_changed=true with total_new_rows=0 swaps, and failed docker restart rolls back DATA_DIR cleanly
    p_rb, st_rb, ev_rb, data_dir_rb = _run_scenario(
        "restart_rollback",
        df_avail_kb=10_000_000,
        docker_run_rc=0,
        docker_restart_rc=1,
        summary_payload={"status": "ok", "total_new_rows": 0, "data_changed": True, "integrity_gate": {"ok": True}},
    )
    assert p_rb.returncode == 1
    assert st_rb["reason"] == "post_swap_restart_failed_rollback"
    assert "DOCKER:restart" in ev_rb
    assert (data_dir_rb / "sentinel.txt").read_text(encoding="utf-8") == "orig"


def test_api_dockerfile_decouples_dependency_install_from_src_copy():
    """Builder stage installs hash-locked runtime deps from uv.lock before copying src/ or config/."""
    import tomllib

    dockerfile_path = REPO_ROOT / "apps" / "api_serving" / "Dockerfile"
    raw_bytes = dockerfile_path.read_bytes()
    assert b"\r\n" not in raw_bytes, "Dockerfile must use LF line endings"
    text = raw_bytes.decode("utf-8")
    builder_stage, _, runner_stage = text.partition("AS runner")
    assert builder_stage and runner_stage, "Expected multi-stage builder + runner Dockerfile"

    assert "COPY pyproject.toml uv.lock" in builder_stage
    assert "COPY src" not in builder_stage, "src/ must NOT be copied into builder stage before pip install"
    assert "COPY config" not in builder_stage, "config/ must NOT be copied into builder stage before pip install"
    assert "--frozen" in builder_stage, "Dockerfile must resolve dependencies with --frozen against uv.lock"
    assert "--require-hashes" in builder_stage, "Dockerfile must verify SHA-256 hashes from uv.lock"
    assert "pip install --require-hashes --no-deps -r" in builder_stage

    # Runner copies site-packages from builder BEFORE copying mutable app source code
    copy_site_pos = runner_stage.index("COPY --from=builder /usr/local/lib/python3.12/site-packages")
    copy_src_pos = runner_stage.index("COPY src /app/src")
    assert copy_site_pos < copy_src_pos

    # Verify pyproject.toml dependency extraction produces valid non-empty requirement lines
    deps = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    assert len(deps) >= 15
    dep_names = {re.split(r"[<>=!~;\[]", d)[0].strip().lower() for d in deps}
    assert {"duckdb", "fastapi", "uvicorn", "prometheus-client", "pyarrow", "requests"} <= dep_names

    # Verify CI Job 3 runs offline news source adapter and SPEC_31 alerts tests
    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "tests/unit/test_news_source_adapters.py" in ci_text
    assert "tests/unit/test_alerts_store_and_tokens.py" in ci_text
    assert "tests/unit/test_alerts_dispatch_engine.py" in ci_text
    assert "tests/unit/test_alerts_api.py" in ci_text


def test_exporter_emits_4_reverse_etl_email_metrics_and_systemd_units_valid(tmp_path: Path):
    """Exporter emits Reverse-ETL metrics via WAL-safe temp copy, flags corrupt DB, and systemd units enforce hardening."""
    from src.serving.alerts.store import AlertsStore

    mod = _load_exporter()
    alerts_db = tmp_path / "alerts.sqlite"
    store = AlertsStore(alerts_db)
    store.init_db()

    s1 = store.upsert_pending_subscription(email="d1@example.com", symbols=["VCB"], frequency="DAILY")
    store.confirm_subscription(s1["id"])
    s2 = store.upsert_pending_subscription(email="w1@example.com", symbols=["TCB"], frequency="WEEKLY")
    store.confirm_subscription(s2["id"])

    o1, _ = store.enqueue_email(
        idempotency_key="alerts_sent_1",
        subscription_id=s1["id"],
        job_type="daily",
        subject="Daily",
        html_body="<p>ok</p>",
        text_body="ok",
    )
    store.mark_outbox_sent(o1, "mock-1")

    # Non-terminal FAILED row (max_attempts=3, attempts=1) must NOT inflate monotonic counter
    o_retry, _ = store.enqueue_email(
        idempotency_key="alerts_retry_1",
        subscription_id=s1["id"],
        job_type="daily",
        subject="Retryable",
        html_body="<p>retry</p>",
        text_body="retry",
        max_attempts=3,
    )
    store.mark_outbox_failed(o_retry, "SMTP 421 temp")

    o2, _ = store.enqueue_email(
        idempotency_key="alerts_dlq_1",
        subscription_id=s2["id"],
        job_type="intraday",
        subject="Alert",
        html_body="<p>err</p>",
        text_body="err",
        max_attempts=1,
    )
    store.mark_outbox_failed(o2, "SMTP 550")

    run_id = store.start_dispatch_run("daily")
    store.finish_dispatch_run(run_id, status="OK", duration_seconds=2.45, evaluated_subs=1, enqueued_count=1, sent_count=1)

    text = mod.build_metrics_text(
        summary_path=tmp_path / "no_summary.json",
        state_path=tmp_path / "no_state.json",
        git_root=tmp_path / "no_git",
        dlq_root=tmp_path / "no_dlq",
        alerts_db_path=alerts_db,
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_alerts_db_scrape_error 0" in text
    assert 'da2_digest_subscriptions_active{frequency="DAILY"} 1' in text
    assert 'da2_digest_subscriptions_active{frequency="WEEKLY"} 1' in text
    assert 'da2_digest_subscriptions_active{frequency="ALERTS_ONLY"} 0' in text
    assert 'da2_email_dispatched_total{job_type="daily",status="sent"} 1' in text
    assert 'da2_email_dispatched_total{job_type="daily",status="failed"} 0' in text
    assert 'da2_email_dispatched_total{job_type="intraday",status="failed"} 1' in text
    assert 'da2_email_dispatch_duration_seconds{job_type="daily"} 2.4500' in text
    assert "da2_email_dlq_size 1" in text

    sample_re = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*(\{[^}]*\})?\s+-?\d+(\.\d+)?$")
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            assert sample_re.match(line), f"Invalid Prometheus sample line: {line}"

    # Corrupt alerts.sqlite must signal da2_alerts_db_scrape_error 1 and omit zeroed DLQ gauges
    corrupt_db = tmp_path / "corrupt_alerts.sqlite"
    corrupt_db.write_bytes(b"not-a-valid-sqlite-file")
    text_corrupt = mod.build_metrics_text(
        summary_path=tmp_path / "no_summary.json",
        state_path=tmp_path / "no_state.json",
        git_root=tmp_path / "no_git",
        dlq_root=tmp_path / "no_dlq",
        alerts_db_path=corrupt_db,
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_alerts_db_scrape_error 1" in text_corrupt
    assert "da2_email_dlq_size" not in text_corrupt

    # Verify graceful no-op when alerts.sqlite does not exist
    text_missing = mod.build_metrics_text(
        summary_path=tmp_path / "no_summary.json",
        state_path=tmp_path / "no_state.json",
        git_root=tmp_path / "no_git",
        dlq_root=tmp_path / "no_dlq",
        alerts_db_path=tmp_path / "missing_alerts.sqlite",
        health_url="http://127.0.0.1:1/unreachable",
    )
    assert "da2_email_dlq_size" not in text_missing

    # Verify all 6 systemd service & timer units use LF and hardened Docker flags
    systemd_dir = REPO_ROOT / "docker" / "systemd"
    for fname in (
        "da2-intraday-watcher.service",
        "da2-intraday-watcher.timer",
        "da2-morning-digest.service",
        "da2-morning-digest.timer",
        "da2-outbox-drain.service",
        "da2-outbox-drain.timer",
    ):
        raw = (systemd_dir / fname).read_bytes()
        assert b"\r\n" not in raw, f"{fname} must use LF line endings"
        content = raw.decode("utf-8")
        if fname.endswith(".service"):
            assert "--entrypoint python " in content
            assert "--read-only" in content
            assert "-e ENVIRONMENT=production" in content
            assert "--cap-drop=ALL" in content
            assert "--security-opt no-new-privileges:true" in content
            assert "--pids-limit=64" in content
            assert "-v /opt/da2/data:/data:ro" in content
            assert "-v /opt/da2/state:/state:rw" in content
            assert "/usr/bin/flock -n /var/lock/da2_alerts.lock" in content
            assert "ExecStopPost=-/usr/bin/docker rm -f " in content
            assert "ExecStopPost=-/usr/bin/python3 /usr/local/bin/da2_export_metrics.py" in content
        elif fname == "da2-intraday-watcher.timer":
            cal_lines = [l for l in content.splitlines() if l.startswith("OnCalendar=")]
            assert len(cal_lines) == 5
            assert "OnCalendar=Mon..Fri *-*-* 02:30:00 UTC" in cal_lines
            assert "OnCalendar=Mon..Fri *-*-* 07:15,45:00 UTC" in cal_lines
