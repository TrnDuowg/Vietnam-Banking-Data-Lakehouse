"""Unit tests for `docker/monitoring/da2_export_metrics.py` and config consistency."""
from __future__ import annotations

import importlib.util
import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

REPO_ROOT = Path(__file__).resolve().parents[2]
EXPORTER_PATH = REPO_ROOT / "docker" / "monitoring" / "da2_export_metrics.py"
ALERT_RULES_PATH = REPO_ROOT / "docker" / "monitoring" / "prometheus" / "alert_rules.yml"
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

    # Every non-comment line must follow Prometheus exposition syntax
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


def test_alert_rules_and_dashboard_reference_exported_da2_metrics(tmp_path: Path):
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

    rules_text = ALERT_RULES_PATH.read_text(encoding="utf-8")
    rule_exprs = " ".join(re.findall(r"^\s*expr:\s*(.+)$", rules_text, flags=re.M))
    dash_data = json.loads(DASHBOARD_PATH.read_text(encoding="utf-8"))
    dash_exprs = " ".join(
        t.get("expr", "") for p in dash_data["panels"] for t in p.get("targets", [])
    )

    referenced = set(re.findall(r"\bda2_[a-z0-9_]+\b", rule_exprs + " " + dash_exprs))
    missing = referenced - exported_names
    assert not missing, f"Metrics referenced in rules/dashboard but not exported: {sorted(missing)}"
    assert len(dash_data["panels"]) == 12
