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
        text = mod.build_metrics_text(summary_path=summary, health_url=f"http://127.0.0.1:{port}/api/healthz")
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
    t_miss = mod.build_metrics_text(summary_path=missing, health_url="http://127.0.0.1:1/unreachable")
    assert "da2_api_up 0" in t_miss
    assert "da2_sync_status" not in t_miss

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{broken-json", encoding="utf-8")
    t_corrupt = mod.build_metrics_text(summary_path=corrupt, health_url="http://127.0.0.1:1/unreachable")
    assert "da2_api_up 0" in t_corrupt
    assert "da2_dq_gate_ok 0" in t_corrupt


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
    text = mod.build_metrics_text(summary_path=summary, state_path=state, health_url="http://127.0.0.1:1/unreachable")
    assert "da2_sync_status 0" in text
    assert f"da2_sync_last_finished_timestamp_seconds {int(mod._parse_iso_ts('2027-01-01T19:02:38Z'))}" in text

    # Older failure marker must NOT override a newer successful summary
    state.write_text(
        json.dumps({"status": "failed", "updated_at": "2027-01-01T10:00:00Z", "reason": "old_failure"}),
        encoding="utf-8",
    )
    text_ok = mod.build_metrics_text(summary_path=summary, state_path=state, health_url="http://127.0.0.1:1/unreachable")
    assert "da2_sync_status 1" in text_ok


def test_grafana_alerting_provisioning_and_dashboard_v3_consistency(tmp_path: Path):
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
    exported_text = mod.build_metrics_text(summary_path=summary, health_url="http://127.0.0.1:1/unreachable")
    exported_names = set(re.findall(r"^# TYPE (da2_[a-z0-9_]+) ", exported_text, flags=re.M))

    # 1. Prometheus scrapes da2_api and has no duplicated rule_files
    prom_cfg = yaml.safe_load(PROMETHEUS_CFG_PATH.read_text(encoding="utf-8"))
    assert "rule_files" not in prom_cfg
    job_names = {j["job_name"] for j in prom_cfg["scrape_configs"]}
    assert {"prometheus", "node_exporter", "da2_api"} <= job_names

    # 2. Grafana Unified Alerting contact point, policy, and 7 rules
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
    assert len(rules) == 7
    rule_uids = {r["uid"] for r in rules}
    assert rule_uids == {
        "da2_api_down",
        "da2_api_5xx_high",
        "da2_api_p95_slow",
        "da2_daily_sync_stale",
        "da2_dq_gate_failed",
        "da2_disk_low",
        "da2_ram_low",
    }
    by_uid = {r["uid"]: r for r in rules}
    assert by_uid["da2_api_5xx_high"]["noDataState"] == "OK"
    assert by_uid["da2_api_p95_slow"]["noDataState"] == "OK"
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

    # 3. Dashboard v3 has 15 non-overlapping panels and all da2_* metrics match exporter
    dash_data = json.loads(DASHBOARD_PATH.read_text(encoding="utf-8"))
    assert dash_data["version"] == 3
    assert len(dash_data["panels"]) == 15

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
        assert "da2_export_metrics.py" in window, (
            f"exit 1 at da2_daily_sync.sh:{idx + 1} missing da2_export_metrics.py refresh"
        )
        assert window.index("da2_export_metrics.py") < window.index("alert_error"), (
            f"exit 1 at da2_daily_sync.sh:{idx + 1} should export metrics BEFORE blocking on Telegram alert_error"
        )

    # Unexpected set -e exit trap must remain installed (no `trap - EXIT`) and record failed state
    assert "trap on_exit EXIT" in script_text
    assert "trap - EXIT" not in script_text
    assert 'record_sync_state "failed" "unexpected_exit_${rc}"' in script_text

    # Specifically confirm insufficient_disk_space reason sets da2_sync_status=0 in exporter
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
        json.dumps({"status": "failed", "updated_at": "2027-01-02T19:00:05Z", "reason": "insufficient_disk_space"}),
        encoding="utf-8",
    )
    text = mod.build_metrics_text(summary_path=summary, state_path=state, health_url="http://127.0.0.1:1/unreachable")
    assert "da2_sync_status 0" in text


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

    # Verify CI Job 3 runs offline news source adapter tests
    ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "tests/unit/test_news_source_adapters.py" in ci_text
