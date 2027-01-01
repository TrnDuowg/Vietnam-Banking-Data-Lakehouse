"""Regression & defense-in-depth tests for batch hardening after commit 35023ec."""

from __future__ import annotations

import ast
import inspect
import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_safe_http_get_bytes_forwards_headers() -> None:
    from src.layer1_bronze_ingestion import filing_downloader

    captured: dict = {}

    class FakeResp:
        status_code = 200
        is_redirect = False
        is_permanent_redirect = False
        headers = {"Content-Type": "application/json", "Content-Length": "12"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_content(self, chunk_size=65536):
            yield b'{"ok": true}'

    class FakeSession:
        def get(self, url, **kwargs):
            captured["url"] = url
            captured["kwargs"] = kwargs
            return FakeResp()

    sig = inspect.signature(filing_downloader.safe_http_get_bytes)
    assert "headers" in sig.parameters

    orig_validate = filing_downloader.validate_public_http_url
    try:
        filing_downloader.validate_public_http_url = lambda _u: None
        status, raw, ctype = filing_downloader.safe_http_get_bytes(
            FakeSession(),
            "https://example.com/api",
            headers={"Referer": "https://example.com/"},
        )
    finally:
        filing_downloader.validate_public_http_url = orig_validate

    assert status == 200
    assert raw == b'{"ok": true}'
    assert ctype == "application/json"
    assert captured["kwargs"].get("headers") == {"Referer": "https://example.com/"}


@pytest.mark.parametrize(
    "adapter_cls_path",
    [
        "src.layer1_bronze_ingestion.news_adapters.cafef_adapter.CafeFAdapter",
        "src.layer1_bronze_ingestion.news_adapters.vietstock_adapter.VietstockAdapter",
        "src.layer1_bronze_ingestion.news_adapters.vietnambiz_adapter.VietnamBizAdapter",
        "src.layer1_bronze_ingestion.news_adapters.vneconomy_adapter.VnEconomyAdapter",
    ],
)
def test_news_adapter_scrape_detail_blocks_loopback(adapter_cls_path: str) -> None:
    module_name, cls_name = adapter_cls_path.rsplit(".", 1)
    mod = __import__(module_name, fromlist=[cls_name])
    adapter = getattr(mod, cls_name)()

    with pytest.raises(ValueError, match="Blocked"):
        adapter.scrape_detail("http://127.0.0.1:8000/internal")


@pytest.mark.parametrize(
    "rel_path",
    [
        "src/layer1_bronze_ingestion/news_adapters/cafef_adapter.py",
        "src/layer1_bronze_ingestion/news_adapters/vietstock_adapter.py",
        "src/layer1_bronze_ingestion/news_adapters/vietnambiz_adapter.py",
        "src/layer1_bronze_ingestion/news_adapters/vneconomy_adapter.py",
        "src/layer1_bronze_ingestion/macro_collector.py",
        "src/layer1_bronze_ingestion/financial_collector.py",
        "src/layer1_bronze_ingestion/investor_flow_collector.py",
        "src/layer1_bronze_ingestion/ownership_collector.py",
        "src/layer1_bronze_ingestion/market_collector.py",
    ],
)
def test_collectors_and_adapters_no_direct_http_get(rel_path: str) -> None:
    src = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    tree = ast.parse(src, filename=rel_path)
    offenders: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get":
            target = ast.unparse(node.func.value)
            if target in {"requests", "self.session"}:
                offenders.append(node.lineno)
    assert offenders == [], f"{rel_path} still has direct HTTP .get() at lines {offenders}"


def test_ocr_limits_defined_and_enforced() -> None:
    from src.layer2_silver_curation.filings_ocr import pdf_page_worker, pdf_text_extractor

    assert hasattr(pdf_text_extractor, "MAX_PDF_PAGES")
    assert hasattr(pdf_text_extractor, "MAX_OCR_DPI")
    assert hasattr(pdf_text_extractor, "OCR_DOCUMENT_TIMEOUT_SEC")
    assert 1 <= pdf_text_extractor.MAX_PDF_PAGES <= 1000
    assert 72 <= pdf_text_extractor.MAX_OCR_DPI <= 200
    assert 10 <= pdf_text_extractor.OCR_DOCUMENT_TIMEOUT_SEC <= 600
    assert hasattr(pdf_page_worker, "MAX_PDF_PAGES")
    assert 1 <= pdf_page_worker.MAX_PDF_PAGES <= 1000


def test_security_watch_does_not_open_write_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.serving.ops_control.services import monitoring_service

    write_called = False

    def fail_write(*_args, **_kwargs):
        nonlocal write_called
        write_called = True
        raise AssertionError("get_security_watch must remain strictly read-only")

    class FakeCur:
        def execute(self, *_args, **_kwargs):
            return None

        def fetchone(self):
            return (0, 0, 0, 0, 0, 0.0)

        def fetchall(self):
            return []

    class FakeConn:
        def cursor(self):
            return FakeCur()

        def close(self):
            return None

    monkeypatch.setattr(monitoring_service, "get_sqlite_connection", fail_write)
    monkeypatch.setattr(monitoring_service, "get_sqlite_readonly_connection", lambda: FakeConn())
    monkeypatch.setattr(monitoring_service, "_INDEX_ENSURED", False, raising=False)

    res = monitoring_service.get_security_watch(window_hours=24)
    assert res is not None
    assert write_called is False


def test_bootstrap_cache_is_byte_bounded() -> None:
    from src.layer3_gold_analytics.ta_verification import statistics as stats

    stats.stationary_bootstrap_indices.cache_clear()
    stats.stationary_bootstrap_weights.cache_clear()

    # Single matrix larger than 8 MB budget should still compute, but NOT be retained in cache.
    # 1024 * 1200 * 8 bytes = 9.83 MB > 8 MB entry cap.
    big = stats.stationary_bootstrap_indices(n_obs=1200, n_boot=1024, avg_block_len=10, seed=7)
    assert big.shape == (1024, 1200)
    assert not big.flags.writeable
    info = stats.stationary_bootstrap_indices.cache_info()
    assert info.currsize == 0

    small = stats.stationary_bootstrap_indices(n_obs=64, n_boot=32, avg_block_len=5, seed=7)
    assert isinstance(small, np.ndarray)
    info2 = stats.stationary_bootstrap_indices.cache_info()
    assert info2.currsize == 1


def test_seed_rbac_fails_closed_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.serving.ops_control.db.seeds import seed_rbac_data

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("OPS_SEED_ADMIN_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="OPS_SEED_ADMIN_PASSWORD"):
        seed_rbac_data._resolve_seed_password("OPS_SEED_ADMIN_PASSWORD", "DevDefault!1")


def test_docker_compose_no_default_secrets_and_unified_api_name() -> None:
    text = (REPO_ROOT / "docker" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "da2-api-serving" not in text
    assert "container_name: da2-api" in text
    assert ":-password123" not in text
    assert "AIRFLOW_POSTGRES_PASSWORD:-airflow" not in text
    assert "AIRFLOW_POSTGRES_PASSWORD:?" in text
    assert ":-lakehousegrafana" not in text


def test_ci_workflow_sha_pinned_and_has_security_gates() -> None:
    text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    uses_lines = re.findall(r"^\s*uses:\s*([^\s#]+)", text, flags=re.MULTILINE)
    assert len(uses_lines) >= 6
    for ref in uses_lines:
        assert "@" in ref, f"Missing ref in {ref}"
        sha = ref.split("@", 1)[1]
        assert re.fullmatch(r"[0-9a-f]{40}", sha), f"GitHub Action not pinned to 40-char SHA: {ref}"

    assert "test_security_remediation_2027.py" in text
    assert "test_cli02_ir_pdf_path_index.py" in text
    assert "test_defense_in_depth_2027.py" in text
    assert "pip-audit" in text
    assert "trivy-action" in text


def test_frontend_security_headers_and_uv_lock() -> None:
    vercel = json.loads((REPO_ROOT / "apps" / "web-terminal" / "vercel.json").read_text(encoding="utf-8"))
    all_headers = {
        h["key"]: h["value"]
        for rule in vercel.get("headers", [])
        for h in rule.get("headers", [])
    }
    assert "Content-Security-Policy" in all_headers
    assert "Strict-Transport-Security" in all_headers

    nginx = (REPO_ROOT / "apps" / "web-terminal" / "nginx.conf").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in nginx
    assert "Strict-Transport-Security" in nginx
    assert "X-XSS-Protection" not in nginx

    assert (REPO_ROOT / "uv.lock").exists()
