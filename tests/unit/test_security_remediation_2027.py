"""TDD regression tests for run-20270101T1522 security remediation fixes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from src.serving import api as api_mod
from src.serving.ops_control.auth import jwt_handler
from src.serving.routers import dependencies as deps


def test_metrics_rejects_secondary_and_empty_proxy_headers():
    """/metrics must block Forwarded, CF-Connecting-IP, True-Client-IP, X-Client-IP, and empty XFF."""
    client = TestClient(api_mod.app)
    for headers in (
        {"Forwarded": "for=1.2.3.4"},
        {"CF-Connecting-IP": "1.2.3.4"},
        {"True-Client-IP": "1.2.3.4"},
        {"X-Client-IP": "1.2.3.4"},
        {"X-Forwarded-For": ""},
        {"X-Real-IP": ""},
    ):
        res = client.get("/metrics", headers=headers)
        assert res.status_code == 403, f"Expected 403 for {headers}, got {res.status_code}"


def test_metrics_method_label_allowlist():
    from src.serving import metrics as metrics_mod

    assert metrics_mod._normalize_method("get") == "GET"
    assert metrics_mod._normalize_method("POST") == "POST"
    assert metrics_mod._normalize_method("PROPFIND") == "OTHER"
    assert metrics_mod._normalize_method("WEIRD_CUSTOM_METHOD") == "OTHER"


def test_get_client_ip_validates_ip_and_avoids_leftmost_fallback(monkeypatch):
    """Malformed CF-Connecting-IP / XFF and all-trusted XFF chains must not bypass validation."""
    monkeypatch.setattr(deps, "_TRUSTED_PROXY_IPS", {"127.0.0.1", "::1", "localhost"})
    monkeypatch.setattr(deps, "_TRUSTED_PROXY_NETS", [])

    class DummyClient:
        def __init__(self, host: str):
            self.host = host

    class DummyRequest:
        def __init__(self, host: str, headers: dict[str, str]):
            self.client = DummyClient(host)
            self.headers = headers

    # Malformed CF-Connecting-IP must be ignored
    req_bad_cf = DummyRequest("127.0.0.1", {"CF-Connecting-IP": "not-an-ip"})
    assert deps.get_client_ip(req_bad_cf) == "127.0.0.1"

    # All-trusted XFF must return peer_ip, NOT leftmost spoofed hops[0]
    req_all_trusted = DummyRequest("127.0.0.1", {"X-Forwarded-For": "127.0.0.1, 127.0.0.1"})
    assert deps.get_client_ip(req_all_trusted) == "127.0.0.1"

    # Malformed hop stops scan and returns peer_ip instead of raw string
    req_bad_xff = DummyRequest("127.0.0.1", {"X-Forwarded-For": "203.0.113.5, garbage"})
    assert deps.get_client_ip(req_bad_xff) == "127.0.0.1"


def test_cors_regex_uses_fullmatch_not_prefix_match(monkeypatch):
    """_resolve_allowed_cors_origin must reject suffix-spoofed origins when regex lacks '$'."""
    monkeypatch.setattr(api_mod, "ALLOWED_ORIGINS", [])
    monkeypatch.setattr(api_mod, "_CORS_ORIGIN_REGEX", r"^https://app\.example\.com")

    class DummyReq:
        def __init__(self, origin: str):
            self.headers = {"origin": origin}

    assert api_mod._resolve_allowed_cors_origin(DummyReq("https://app.example.com")) == "https://app.example.com"
    assert api_mod._resolve_allowed_cors_origin(DummyReq("https://app.example.com.evil.tld")) is None


def test_non_ascii_headers_return_401_not_500(monkeypatch):
    """Non-ASCII latin-1 header values must fail authentication cleanly with 401/ValueError, not TypeError."""
    import asyncio
    from fastapi import HTTPException

    monkeypatch.setattr(api_mod, "REQUIRE_API_KEY", True)
    monkeypatch.setattr(api_mod, "VALID_API_KEYS", {"valid-key"})
    monkeypatch.setattr(deps, "ADMIN_API_KEY", "admin-key")

    # Test verify_admin_key directly with latin-1 decoded non-ASCII header string
    with pytest.raises(HTTPException) as exc_info:
        deps.verify_admin_key(None, x_api_key="\xe9\xe9\xe9")
    assert exc_info.value.status_code == 401

    # Test security_and_auth_middleware via ASGI-style raw header bytes (b"\xe9\xe9\xe9")
    class FakeReq:
        method = "GET"
        headers = {"X-API-Key": "\xe9\xe9\xe9"}
        client = type("C", (), {"host": "203.0.113.10"})()
        url = type("U", (), {"path": "/api/market/sector-pulse"})()

    async def fake_next(_req):
        raise AssertionError("call_next must not be invoked")

    resp = asyncio.run(api_mod.security_and_auth_middleware(FakeReq(), fake_next))
    assert resp.status_code == 401

    # JWT signature with non-ASCII chars must raise ValueError (not TypeError)
    tok = jwt_handler.create_access_token({"sub": "tester"})
    bad_tok = ".".join(tok.split(".")[:2] + ["\xe9\xe9\xe9"])
    with pytest.raises(ValueError):
        jwt_handler.decode_access_token(bad_tok)


def test_api_import_succeeds_in_production_without_ops_jwt_secret_when_ops_disabled():
    """ENABLE_OPS_PLANE=false + ENVIRONMENT=production + empty OPS_JWT_SECRET_KEY must import cleanly."""
    env = dict(os.environ)
    env["ENVIRONMENT"] = "production"
    env["ENABLE_OPS_PLANE"] = "false"
    env["ENABLE_GRAPH_PLANE"] = "false"
    env["OPS_JWT_SECRET_KEY"] = ""
    proc = subprocess.run(
        [sys.executable, "-c", "import src.serving.api as a; assert a.ENABLE_OPS_PLANE is False"],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"Import crashed: {proc.stderr}"


def test_grafana_alert_rules_have_no_unescaped_lt_under_html_parse_mode():
    """Grafana Telegram HTML templates must not ship literal '< ' inside rules.yml annotations."""
    repo_root = Path(__file__).resolve().parents[2]
    cp = yaml.safe_load((repo_root / "docker/monitoring/grafana/provisioning/alerting/contact-points.yml").read_text(encoding="utf-8"))
    rules = yaml.safe_load((repo_root / "docker/monitoring/grafana/provisioning/alerting/rules.yml").read_text(encoding="utf-8"))
    parse_mode = cp["contactPoints"][0]["receivers"][0]["settings"].get("parse_mode", "")
    if str(parse_mode).upper() == "HTML":
        for group in rules["groups"]:
            for rule in group["rules"]:
                summary = rule.get("annotations", {}).get("summary", "")
                assert "<" not in summary and ">" not in summary, f"Unescaped angle bracket in {rule['title']}: {summary}"


def test_da2_export_metrics_escapes_prometheus_labels(tmp_path: Path):
    """Metric exporter must escape quotes, backslashes, and newlines in table labels."""
    import importlib.util

    exp_path = Path(__file__).resolve().parents[2] / "docker/monitoring/da2_export_metrics.py"
    spec = importlib.util.spec_from_file_location("da2_export_metrics", exp_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    summary = tmp_path / "summary.json"
    summary.write_text(
        json.dumps(
            {
                "status": "ok",
                "integrity_gate": {
                    "ok": True,
                    "db_size_bytes": 123,
                    "counts": {'bad"tbl\\name\ninjected_metric 999': 10},
                },
            }
        ),
        encoding="utf-8",
    )
    out = mod.build_metrics_text(summary_path=summary, health_url="http://127.0.0.1:1/unreachable")
    assert "\ninjected_metric 999" not in out
    assert r'table="bad\"tbl\\name\ninjected_metric 999"' in out


def test_cli02_rejects_symlinks_and_cross_ticker_fallback(tmp_path: Path, monkeypatch):
    """_build_ir_pdf_path_index must skip symlinks and never cross-attribute another bank's PDF."""
    import duckdb
    from apps.data_pipelines import cli_02_ingest_bronze_core as cli02

    custom_root = tmp_path / "data"
    pdf_dir = custom_root / "02_bronze_raw" / "ir_filings_pdf"
    vcb_pdf = pdf_dir / "symbol=VCB" / "year=2026" / "doc_type=financial_reports" / "SHARED.pdf"
    vcb_pdf.parent.mkdir(parents=True, exist_ok=True)
    vcb_pdf.write_bytes(b"%PDF-1.4 dummy")

    # External file + symlink inside pdf_dir (skip if OS disallows symlink creation)
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(b"SECRET")
    sym_link = pdf_dir / "symbol=TCB" / "year=2026" / "EVIL.pdf"
    sym_link.parent.mkdir(parents=True, exist_ok=True)
    symlink_created = False
    try:
        sym_link.symlink_to(outside)
        symlink_created = True
    except OSError:
        pass

    monkeypatch.setattr(cli02, "BRONZE_IR_FILINGS_PDF_DIR", pdf_dir)
    monkeypatch.setattr(cli02, "LAKEHOUSE_DATA_ROOT", custom_root, raising=False)

    idx = cli02._build_ir_pdf_path_index()
    if symlink_created:
        assert "TCB/EVIL.pdf" not in idx
        assert "EVIL.pdf" not in idx

    con = duckdb.connect(":memory:")
    try:
        sql = """
        SELECT
            'TCB' AS ticker,
            'data/02_bronze_raw/ir_filings_pdf/symbol=TCB/year=2026/SHARED.pdf' AS raw_storage_path,
            'https://example.test/tcb/SHARED.pdf' AS source_url,
            'BCTC' AS ir_category_raw,
            2026 AS fiscal_year,
            'Q4' AS report_period
        UNION ALL
        SELECT
            'MBB' AS ticker,
            'data/02_bronze_raw/ir_filings_pdf/symbol=MBB/year=2026/../../etc/passwd' AS raw_storage_path,
            'https://example.test/mbb/passwd' AS source_url,
            'BCTC' AS ir_category_raw,
            2026 AS fiscal_year,
            'Q4' AS report_period
        """
        df = cli02._stamp_ir_filings_dataframe(con, sql)
    finally:
        con.close()

    by_t = dict(zip(df["ticker"], df["raw_storage_path"]))
    # TCB must NOT inherit VCB's path
    assert "symbol=VCB" not in by_t["TCB"]
    # Traversal segments must be stripped/sanitized
    assert ".." not in by_t["MBB"]


def test_ssrf_validator_fails_closed_on_dns_and_blocks_mapped_ips(monkeypatch):
    import socket
    from src.layer1_bronze_ingestion import filing_downloader as fd

    for bad in (
        "http://localhost./secret",
        "http://0.0.0.0/secret",
        "http://[::ffff:127.0.0.1]/secret",
    ):
        with pytest.raises(ValueError):
            fd.validate_public_http_url(bad)

    def fail_dns(*args, **kwargs):
        raise OSError("dns failure")

    monkeypatch.setattr(socket, "getaddrinfo", fail_dns)
    with pytest.raises(ValueError):
        fd.validate_public_http_url("https://unresolvable.invalid/file.pdf")


def test_safe_parse_xml_rejects_doctype_and_entities():
    from src.layer1_bronze_ingestion.filing_downloader import safe_parse_xml

    with pytest.raises(ValueError):
        safe_parse_xml(b'<!DOCTYPE foo [<!ENTITY xxe "boom">]><root>&xxe;</root>')
    root = safe_parse_xml(b"<rss><channel><item><title>OK</title></item></channel></rss>")
    assert root.findtext(".//title") == "OK"


def test_market_indices_rejects_excessive_and_invalid_symbols():
    client = TestClient(api_mod.app)
    too_many = ",".join(["VNINDEX"] * 28)
    assert client.get(f"/api/v1/market/indices?symbols={too_many}").status_code == 400
    assert client.get("/api/v1/market/indices?symbols=BAD$SYM").status_code == 400


def test_iceberg_time_travel_blocks_union_and_duckdb_functions():
    from src.layer3_gold_analytics.iceberg_time_travel import LakehouseTimeTravelManager

    for bad in ("1=1 UNION SELECT * FROM other", "read_text('/etc/passwd')", "getenv('HOME') = 'x'"):
        with pytest.raises(ValueError):
            LakehouseTimeTravelManager._validate_where_clause(bad)


def test_ops_env_denylist_includes_api_key_gemini_and_storage_secrets():
    from src.serving.ops_control.services import pipeline_executor_service as pes

    for key in ("API_KEY", "NEO4J_PASSWORD", "MINIO_ROOT_PASSWORD", "ICEBERG_S3_SECRET_KEY", "GRAFANA_ADMIN_PASSWORD"):
        assert key in pes._STRIPPED_CHILD_ENV_VARS
    assert any("GEMINI_API_KEY_2".startswith(p) for p in pes._STRIPPED_CHILD_ENV_PREFIXES)
    assert any("OPS_SEED_ADMIN_PASSWORD".startswith(p) for p in pes._STRIPPED_CHILD_ENV_PREFIXES)
