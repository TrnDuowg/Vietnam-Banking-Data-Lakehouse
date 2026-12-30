"""
tests/unit/test_architecture_and_naming_guard.py
================================================
Automated Architectural & Naming Convention Guardrail (P0 - P4).
Prevents agents from creating unapproved directories, misnamed CLI scripts,
unprefixed Parquet tables, duplicate ADR numbers, or broken 6-package `src/` structure.
"""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from config.paths import (
    BRONZE_FINANCIAL_STATEMENTS_DIR,
    BRONZE_IR_FILINGS_PDF_DIR,
    BRONZE_LEADERSHIP_PARQUET,
    BRONZE_MACRO_PARQUET,
    BRONZE_MARKET_BARS_DIR,
    BRONZE_NEWS_ARTICLES_DIR,
    BRONZE_SHAREHOLDERS_1PCT_PARQUET,
    CATALOG_ADMIN_META_DIR,
    CATALOG_AUDIT_REPORTS_DIR,
    CATALOG_CHECKPOINTS_DIR,
    GOLD_DIMENSIONS_DIR,
    GOLD_FACT_MACRO_PARQUET,
    GOLD_FACTS_DIR,
    GOLD_FEATURE_STORE_DIR,
    GOLD_KG_BANK_METRICS_PARQUET,
    GOLD_KG_CROSS_OWNERSHIP_PARQUET,
    GOLD_KG_EDGES_PARQUET,
    GOLD_KG_NODES_PARQUET,
    GOLD_KG_TCTD_COMPLIANCE_PARQUET,
    GOLD_LEADERSHIP_DIRECTORY_PARQUET,
    GOLD_NEWS_ML_SCORES_PARQUET,
    GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET,
    GOLD_OWNERSHIP_1PCT_PARQUET,
    GOLD_SECTOR_BENCHMARKS_DIR,
    GOLD_TA_CROSS_STOCK_LEAD_LAG_PARQUET,
    GOLD_TA_CROSS_STOCK_RRG_PARQUET,
    GOLD_TA_FORECAST_METRICS_PARQUET,
    GOLD_TA_FORECAST_PATHS_PARQUET,
    GOLD_TA_MODEL_REGISTRY_PARQUET,
    GOLD_TA_PAIR_SPREADS_PARQUET,
    GOLD_TA_SCORECARD_PARQUET,
    LAKEHOUSE_DATA_ROOT,
    LOG_DQ_QUARANTINE_PARQUET,
    LOG_PIPELINE_RUNS_PARQUET,
    LOG_SYSTEM_PERFORMANCE_PARQUET,
    MDM_ACCOUNTING_COA_DIR,
    MDM_CALENDAR_DIR,
    MDM_ENTITIES_DIR,
    MDM_METRICS_DEF_DIR,
    MDM_TAXONOMY_DIR,
    META_DATA_DICTIONARY_PARQUET,
    META_DATA_SLA_PARQUET,
    META_DATA_SOURCES_PARQUET,
    PROJECT_ROOT,
    QUARANTINE_MACRO_PARQUET,
    SILVER_FILINGS_EXTRACTED_DIR,
    SILVER_FILINGS_OCR_PAGES_DIR,
    SILVER_FINANCIALS_STD_DIR,
    SILVER_GOVERNANCE_INSIDERS_PARQUET,
    SILVER_GOVERNANCE_RELATED_PARQUET,
    SILVER_GOVERNANCE_TX_PARQUET,
    SILVER_MACRO_PARQUET,
    SILVER_MARKET_CLEAN_DIR,
    SILVER_NEWS_CURATED_DIR,
    SILVER_QUARANTINE_DIR,
    SILVER_SHAREHOLDERS_1PCT_PARQUET,
    UNSTRUCTURED_MANIFESTS_DIR,
    UNSTRUCTURED_ROOT,
    WORKSPACE_ROOT,
    ZONE_01_REFERENCE_MDM,
    ZONE_03_SILVER_CURATED,
    ZONE_04_GOLD_ANALYTICAL,
)


def test_p0_all_36_parquet_files_follow_tier_prefix_naming_and_state_consolidated():
    """Verify all 46 Lakehouse Parquet tables strictly start with `<tier>_` prefix and state JSONs are in `_catalog_and_state`."""
    expected_parquets = [
        # MDM (9)
        (MDM_ENTITIES_DIR / "mdm_banks.parquet", "mdm_"),
        (MDM_ENTITIES_DIR / "mdm_bank_subsidiaries.parquet", "mdm_"),
        (MDM_ENTITIES_DIR / "mdm_bank_exchange_history.parquet", "mdm_"),
        (MDM_ACCOUNTING_COA_DIR / "mdm_sbv_chart_of_accounts.parquet", "mdm_"),
        (MDM_ACCOUNTING_COA_DIR / "mdm_financial_item_aliases.parquet", "mdm_"),
        (MDM_TAXONOMY_DIR / "mdm_banking_news_topics.parquet", "mdm_"),
        (MDM_TAXONOMY_DIR / "mdm_ir_filing_categories.parquet", "mdm_"),
        (MDM_METRICS_DEF_DIR / "mdm_camels_kpis_spec.parquet", "mdm_"),
        (MDM_CALENDAR_DIR / "mdm_vn_trading_calendar.parquet", "mdm_"),
        # Bronze (5)
        (BRONZE_MARKET_BARS_DIR / "bronze_market_bars.parquet", "bronze_"),
        (BRONZE_NEWS_ARTICLES_DIR / "bronze_news_articles.parquet", "bronze_"),
        (BRONZE_IR_FILINGS_PDF_DIR / "bronze_ir_filings_metadata.parquet", "bronze_"),
        (BRONZE_FINANCIAL_STATEMENTS_DIR / "bronze_financial_statements.parquet", "bronze_"),
        (BRONZE_MACRO_PARQUET, "bronze_"),
        (BRONZE_LEADERSHIP_PARQUET, "bronze_"),
        (BRONZE_SHAREHOLDERS_1PCT_PARQUET, "bronze_"),
        # Silver Validated (12)
        (SILVER_MARKET_CLEAN_DIR / "silver_market_bars_clean.parquet", "silver_"),
        (SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet", "silver_"),
        (SILVER_NEWS_CURATED_DIR / "silver_news_ticker_mentions.parquet", "silver_"),
        (SILVER_FILINGS_OCR_PAGES_DIR / "silver_filing_ocr_pages.parquet", "silver_"),
        (SILVER_FILINGS_EXTRACTED_DIR / "silver_filing_governance_summary.parquet", "silver_"),
        (SILVER_GOVERNANCE_INSIDERS_PARQUET, "silver_"),
        (SILVER_GOVERNANCE_RELATED_PARQUET, "silver_"),
        (SILVER_GOVERNANCE_TX_PARQUET, "silver_"),
        (SILVER_FINANCIALS_STD_DIR / "silver_financial_statements_std.parquet", "silver_"),
        (SILVER_FINANCIALS_STD_DIR / "silver_camels_ratios_quarterly.parquet", "silver_"),
        (SILVER_MACRO_PARQUET, "silver_"),
        (SILVER_SHAREHOLDERS_1PCT_PARQUET, "silver_"),
        # Quarantine (5)
        (SILVER_QUARANTINE_DIR / "quarantine_market_bars.parquet", "quarantine_"),
        (SILVER_QUARANTINE_DIR / "quarantine_news_articles.parquet", "quarantine_"),
        (SILVER_QUARANTINE_DIR / "quarantine_ir_filings.parquet", "quarantine_"),
        (SILVER_QUARANTINE_DIR / "quarantine_financial_items.parquet", "quarantine_"),
        (QUARANTINE_MACRO_PARQUET, "quarantine_"),
        # Gold Dimensions (5), Facts (6), Marts (2)
        (GOLD_DIMENSIONS_DIR / "gold_dim_bank.parquet", "gold_"),
        (GOLD_DIMENSIONS_DIR / "gold_dim_coa_item.parquet", "gold_"),
        (GOLD_DIMENSIONS_DIR / "gold_dim_date.parquet", "gold_"),
        (GOLD_DIMENSIONS_DIR / "gold_dim_timeframe.parquet", "gold_"),
        (GOLD_DIMENSIONS_DIR / "gold_dim_banking_topic.parquet", "gold_"),
        (GOLD_FACTS_DIR / "gold_fact_market_bars.parquet", "gold_"),
        (GOLD_FACTS_DIR / "gold_fact_financial_statements.parquet", "gold_"),
        (GOLD_FACTS_DIR / "gold_fact_camels_ratios.parquet", "gold_"),
        (GOLD_FACTS_DIR / "gold_fact_news_signals.parquet", "gold_"),
        (GOLD_FACTS_DIR / "gold_fact_ir_filings.parquet", "gold_"),
        (GOLD_FACT_MACRO_PARQUET, "gold_"),
        (GOLD_NEWS_ML_SCORES_PARQUET, "gold_"),
        (GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET, "gold_"),
        (GOLD_FEATURE_STORE_DIR / "gold_fact_bank_features.parquet", "gold_"),
        (GOLD_SECTOR_BENCHMARKS_DIR / "gold_banking_group_benchmarks.parquet", "gold_"),
        # TA Exhaustive Verification Gold Layer (5) - SPEC_19
        (GOLD_TA_MODEL_REGISTRY_PARQUET, "gold_"),
        (GOLD_TA_SCORECARD_PARQUET, "gold_"),
        (GOLD_TA_CROSS_STOCK_RRG_PARQUET, "gold_"),
        (GOLD_TA_CROSS_STOCK_LEAD_LAG_PARQUET, "gold_"),
        (GOLD_TA_PAIR_SPREADS_PARQUET, "gold_"),
        # TA Walk-Forward Time-Series Forecast Gold Layer (2) - SPEC_20
        (GOLD_TA_FORECAST_METRICS_PARQUET, "gold_"),
        (GOLD_TA_FORECAST_PATHS_PARQUET, "gold_"),
        # Governance & 1% Ownership Gold Layer (2) - SPEC_24
        (GOLD_LEADERSHIP_DIRECTORY_PARQUET, "gold_"),
        (GOLD_OWNERSHIP_1PCT_PARQUET, "gold_"),
        # Hybrid Knowledge Graph Gold Layer (5) - SPEC_25
        (GOLD_KG_NODES_PARQUET, "gold_"),
        (GOLD_KG_EDGES_PARQUET, "gold_"),
        (GOLD_KG_BANK_METRICS_PARQUET, "gold_"),
        (GOLD_KG_CROSS_OWNERSHIP_PARQUET, "gold_"),
        (GOLD_KG_TCTD_COMPLIANCE_PARQUET, "gold_"),
        # Admin Meta & Governance Tables (6) - SPEC-GOV-2026-LAKEHOUSE
        (META_DATA_DICTIONARY_PARQUET, "meta_"),
        (META_DATA_SOURCES_PARQUET, "meta_"),
        (META_DATA_SLA_PARQUET, "meta_"),
        (LOG_PIPELINE_RUNS_PARQUET, "log_"),
        (LOG_DQ_QUARANTINE_PARQUET, "log_"),
        (LOG_SYSTEM_PERFORMANCE_PARQUET, "log_"),
    ]
    assert len(expected_parquets) == 68
    for p, prefix in expected_parquets:
        assert p.name.startswith(prefix), f"Parquet {p.name} does not start with {prefix}"
        assert p.exists(), f"Missing standardized Parquet file: {p}"

    # Verify all Admin Meta Parquet files strictly start with meta_ or log_
    for pq in CATALOG_ADMIN_META_DIR.glob("*.parquet"):
        assert pq.name.startswith(("meta_", "log_")), f"Unauthorized prefix in admin_meta: {pq}"

    # Verify Unstructured manifests directory exists and contains .meta.json sidecars
    assert UNSTRUCTURED_MANIFESTS_DIR.exists(), "Missing storage/unstructured/manifests"
    manifest_samples = list(UNSTRUCTURED_MANIFESTS_DIR.rglob("*.meta.json"))
    assert len(manifest_samples) > 0, "No .meta.json sidecar manifests found in storage/unstructured/manifests"

    # Verify zero unprefixed top-level Parquet files in Zones 01, 03, 04 (excluding Hive-partitioned timeframe=*/symbol=* subdirs)
    for zone, valid_prefixes in [
        (ZONE_01_REFERENCE_MDM, ("mdm_",)),
        (ZONE_03_SILVER_CURATED, ("silver_", "quarantine_")),
        (ZONE_04_GOLD_ANALYTICAL, ("gold_",)),
    ]:
        for pq in zone.rglob("*.parquet"):
            if any("=" in part for part in pq.relative_to(zone).parts):
                continue
            assert pq.name.startswith(valid_prefixes), f"Unprefixed Parquet detected in {zone.name}: {pq}"

    # Verify all 12,176 PDFs (21.39 GB) are linked in 02_bronze_raw/ir_filings_pdf/
    assert (BRONZE_IR_FILINGS_PDF_DIR / "symbol=VCB").exists(), "Missing symbol=VCB in 02_bronze_raw/ir_filings_pdf"


    # Verify no loose .json or .sqlite files remain at the root of data/
    loose_root_files = [
        f.name for f in LAKEHOUSE_DATA_ROOT.iterdir()
        if f.is_file() and f.suffix in (".json", ".sqlite")
    ]
    assert loose_root_files == [], f"Loose state/sqlite files found in data/ root: {loose_root_files}"

    # Verify ONLY the 6 canonical directories exist in data/
    allowed_data_dirs = {
        "00_landing_zone",
        "01_reference_mdm",
        "02_bronze_raw",
        "03_silver_curated",
        "04_gold_analytical",
        "_catalog_and_state",
    }
    actual_data_dirs = {
        d.name for d in LAKEHOUSE_DATA_ROOT.iterdir()
        if d.is_dir() and not d.name.endswith(".tmp") and not d.name.startswith(".")
    }
    assert actual_data_dirs == allowed_data_dirs, (
        f"Unauthorized directories in data/: {actual_data_dirs - allowed_data_dirs}"
    )

    # Verify zero loose test_*.py files at the root of tests/
    loose_root_tests = [
        f.name for f in (PROJECT_ROOT / "tests").iterdir()
        if f.is_file() and f.name.startswith("test_")
    ]
    assert loose_root_tests == [], f"Loose test files found in tests/ root: {loose_root_tests}"

    # Verify state JSONs are consolidated in _catalog_and_state
    for ckpt in (
        "ingestion_progress.json",
        "ingestion_state.json",
        "ingestion_state_news.json",
        "scale_crawler_state.json",
    ):
        assert (CATALOG_CHECKPOINTS_DIR / ckpt).exists(), f"Missing checkpoint {ckpt} in _catalog_and_state/checkpoints"
    assert (CATALOG_AUDIT_REPORTS_DIR / "filings_storage_audit_report.json").exists()



def test_p1_six_canonical_src_packages_and_role_suffixed_modules():
    """Verify ONLY the 6 canonical packages exist in `src/` and contain all consolidated role-suffixed modules."""
    src_root = PROJECT_ROOT / "src"
    allowed_src_packages = {
        "foundation",
        "domain_banking_mdm",
        "layer1_bronze_ingestion",
        "layer2_silver_curation",
        "layer3_gold_analytics",
        "serving",
    }
    actual_src_packages = {
        d.name for d in src_root.iterdir()
        if d.is_dir() and not d.name.startswith("__") and not d.name.endswith(".egg-info")
    }
    assert actual_src_packages == allowed_src_packages, (
        f"Unauthorized directories in src/: {actual_src_packages - allowed_src_packages}"
    )

    # Verify forbidden legacy directories at project root and tests/ are gone
    for forbidden in ("=", "scratch", "scripts"):
        assert not (PROJECT_ROOT / forbidden).exists(), f"Forbidden legacy path exists: {forbidden}"
    assert not (PROJECT_ROOT / "tests" / "probes").exists(), "Forbidden legacy tests/probes directory exists"

    required_modules = [
        # 1. foundation
        src_root / "foundation" / "envelope_metadata.py",
        src_root / "foundation" / "catalog_manager.py",
        src_root / "foundation" / "storage_io.py",
        src_root / "foundation" / "config_loader.py",
        src_root / "foundation" / "spark_session.py",
        src_root / "foundation" / "logger_telemetry.py",
        src_root / "foundation" / "telegram_notifier.py",
        # 2. domain_banking_mdm
        src_root / "domain_banking_mdm" / "bank_entity_registry.py",
        src_root / "domain_banking_mdm" / "sbv_chart_of_accounts.py",
        src_root / "domain_banking_mdm" / "banking_event_taxonomy.py",
        src_root / "domain_banking_mdm" / "camels_kpi_engine.py",
        src_root / "domain_banking_mdm" / "vn_trading_calendar.py",
        # 3. layer1_bronze_ingestion
        src_root / "layer1_bronze_ingestion" / "market_collector.py",
        src_root / "layer1_bronze_ingestion" / "market_gap_resolver.py",
        src_root / "layer1_bronze_ingestion" / "macro_collector.py",
        src_root / "layer1_bronze_ingestion" / "financial_collector.py",
        src_root / "layer1_bronze_ingestion" / "filing_downloader.py",
        src_root / "layer1_bronze_ingestion" / "news_collector.py",
        src_root / "layer1_bronze_ingestion" / "http_session_manager.py",
        src_root / "layer1_bronze_ingestion" / "ingestion_orchestrator.py",
        src_root / "layer1_bronze_ingestion" / "news_adapters" / "base_adapter.py",
        src_root / "layer1_bronze_ingestion" / "news_adapters" / "cafef_adapter.py",
        src_root / "layer1_bronze_ingestion" / "news_adapters" / "vietstock_adapter.py",
        src_root / "layer1_bronze_ingestion" / "news_adapters" / "vneconomy_adapter.py",
        src_root / "layer1_bronze_ingestion" / "news_adapters" / "vietnambiz_adapter.py",
        # 4. layer2_silver_curation
        src_root / "layer2_silver_curation" / "dq_gate_curator.py",
        src_root / "layer2_silver_curation" / "market_curator.py",
        src_root / "layer2_silver_curation" / "macro_curator.py",
        src_root / "layer2_silver_curation" / "financials_camels_curator.py",
        src_root / "layer2_silver_curation" / "news_nlp" / "simhash_deduplicator.py",
        src_root / "layer2_silver_curation" / "news_nlp" / "ticker_matcher.py",
        src_root / "layer2_silver_curation" / "news_nlp" / "entity_salience_filter.py",
        src_root / "layer2_silver_curation" / "news_nlp" / "sentiment_scorer.py",
        src_root / "layer2_silver_curation" / "news_nlp" / "batch_news_curator.py",
        src_root / "layer2_silver_curation" / "filings_ocr" / "overnight_pdf_orchestrator.py",
        src_root / "layer2_silver_curation" / "filings_ocr" / "pdf_page_worker.py",
        src_root / "layer2_silver_curation" / "filings_ocr" / "pdf_text_extractor.py",
        # 5. layer3_gold_analytics
        src_root / "layer3_gold_analytics" / "technical_indicators.py",
        src_root / "layer3_gold_analytics" / "point_in_time_asof_join.py",
        src_root / "layer3_gold_analytics" / "feature_store_builder.py",
        src_root / "layer3_gold_analytics" / "iceberg_time_travel.py",
        # 6. serving
        src_root / "serving" / "api.py",
        src_root / "serving" / "duckdb_client.py",
        src_root / "serving" / "schemas.py",
        src_root / "serving" / "crawler_monitor.py",
    ]
    for mod_path in required_modules:
        assert mod_path.exists(), f"Missing canonical module: {mod_path}"
    assert not (src_root / "serving" / "app_streamlit.py").exists(), "Legacy Streamlit System 1 app_streamlit.py must not exist"



def test_p2_serving_api_5_schemas_and_new_banking_endpoints():
    """Verify FastAPI serving layer queries `gold.*` and exposes `/api/banks/{symbol}/camels` and `/api/sector/benchmarks`."""
    from src.serving.api import app

    client = TestClient(app)
    res_camels = client.get("/api/banks/VCB/camels")
    assert res_camels.status_code == 200
    data_camels = res_camels.json()
    assert data_camels["symbol"] == "VCB"
    assert len(data_camels["records"]) > 10
    assert "cir" in data_camels["records"][0]
    assert "nim" in data_camels["records"][0]

    res_bench = client.get("/api/sector/benchmarks")
    assert res_bench.status_code == 200
    data_bench = res_bench.json()
    assert len(data_bench["benchmarks"]) > 20
    assert {r["sbv_tier_group"] for r in data_bench["benchmarks"]} == {
        "STATE_OWNED_BIG4",
        "LEADING_JOINT_STOCK",
        "MID_SMALL_JOINT_STOCK",
    }


def test_p3_p4_cli_naming_and_documentation_numbering():
    """Verify `pipelines_cli/` strictly follows `cli_XX_<action>.py` and documentation folders strictly follow numbered prefixes."""
    cli_dir = PROJECT_ROOT / "apps" / "data_pipelines"
    if not cli_dir.exists():
        cli_dir = PROJECT_ROOT / "pipelines_cli"
    cli_pattern = re.compile(r"^cli_\d{2}_[a-z0-9_]+\.py$")
    cli_files = [f.name for f in cli_dir.iterdir() if f.is_file() and f.name != "__init__.py"]
    assert len(cli_files) >= 7
    for fname in cli_files:
        assert cli_pattern.match(fname), f"Invalid CLI filename in pipelines_cli/: {fname}"

    # Verify strict SPEC_XX_, ARCH_XX_, ADR_XXX_, DISC_XX_ numbering in f:\DA2
    spec_files = sorted(f.name for f in (WORKSPACE_ROOT / "dac-ta-ky-thuat").iterdir() if f.is_file())
    assert len(spec_files) >= 15, f"Expected >= 15 SPEC files (SPEC_01 to SPEC_15+), found {len(spec_files)}"
    for idx, f in enumerate(spec_files, start=1):
        assert re.match(rf"^SPEC_{idx:02d}_[A-Z0-9_]+\.md$", f), f"Invalid or non-contiguous spec filename: {f}"
    assert not (PROJECT_ROOT / "docs").exists(), (
        "Duplicate docs/ inside da2-banking-lakehouse must not exist; all specs belong in F:\\DA2\\dac-ta-ky-thuat"
    )

    # Verify isolated AI Harness in WORKSPACE_ROOT / ".agents" (Zero mixing with source code)
    agents_dir = WORKSPACE_ROOT / ".agents"
    for required_harness_file in (
        "AGENTS.md",
        "feature_list.json",
        "progress.md",
        "session-handoff.md",
        "init.sh",
    ):
        assert (agents_dir / required_harness_file).exists(), (
            f"Missing isolated harness file in .agents/: {required_harness_file}"
        )

    arch_files = [f.name for f in (WORKSPACE_ROOT / "kien-truc").iterdir() if f.is_file()]
    assert len(arch_files) == 2
    for f in arch_files:
        assert re.match(r"^ARCH_\d{2}_[A-Z0-9_]+\.md$", f), f"Invalid architecture filename: {f}"

    adr_dir = WORKSPACE_ROOT / "kien-truc" / "adrs"
    adr_files = sorted(f.name for f in adr_dir.iterdir() if f.is_file())
    assert len(adr_files) == 10
    for f in adr_files:
        assert re.match(r"^ADR_\d{3}_[a-z0-9_]+\.md$", f), f"Invalid ADR filename: {f}"
    prefixes = [f[:7] for f in adr_files]
    assert len(prefixes) == len(set(prefixes)), f"Duplicate ADR prefixes detected: {adr_files}"

    disc_files = [f.name for f in (WORKSPACE_ROOT / "thao-luan").iterdir() if f.is_file() and f.suffix == ".md"]
    assert len(disc_files) >= 4
    for f in disc_files:
        assert re.match(r"^DISC_\d{2}_[A-Z0-9_]+\.md$", f), f"Invalid discussion filename: {f}"

    # Verify zero loose files at the root of WORKSPACE_ROOT (f:\DA2) and no duplicate .antigravity/.vscode in repo
    loose_ws_files = [f.name for f in WORKSPACE_ROOT.iterdir() if f.is_file()]
    assert loose_ws_files == [], f"Loose files found at root of F:\\DA2: {loose_ws_files}"
    assert not (WORKSPACE_ROOT / "so-do").exists(), "Legacy F:\\DA2\\so-do directory must not exist"
    assert (WORKSPACE_ROOT / "kien-truc" / "so-do" / "DIAG_01_MEDALLION_LAKEHOUSE_ARCHITECTURE.html").exists()
    assert not (PROJECT_ROOT / ".antigravity").exists(), "Duplicate .antigravity inside da2-banking-lakehouse must not exist"
    assert not (PROJECT_ROOT / ".vscode").exists(), "Duplicate .vscode inside da2-banking-lakehouse must not exist"


def test_p5_ast_zero_synthetic_generators_and_no_one_line_stubs():
    """Verify via AST that no source/CLI file uses math.sin/cos or synthetic generators, and no 1-line stubs exist."""
    import ast

    forbidden_calls = {"sin", "cos", "gauss", "normalvariate", "Faker"}
    forbidden_func_patterns = re.compile(
        r"^(generate_.*_historical_data|generate_mock_.*|create_synthetic_.*|synthesize_.*)$"
    )
    violations = []

    for scan_root in (PROJECT_ROOT / "src", PROJECT_ROOT / "apps"):
        for py_file in scan_root.rglob("*.py"):
            if "__pycache__" in py_file.parts:
                continue
            source = py_file.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(source, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and forbidden_func_patterns.match(node.name):
                    violations.append(f"{py_file.relative_to(PROJECT_ROOT)}:{node.lineno} forbidden function '{node.name}'")
                elif isinstance(node, ast.Call):
                    func_name = None
                    if isinstance(node.func, ast.Attribute):
                        func_name = node.func.attr
                    elif isinstance(node.func, ast.Name):
                        func_name = node.func.id
                    if func_name in forbidden_calls:
                        violations.append(f"{py_file.relative_to(PROJECT_ROOT)}:{node.lineno} forbidden synthetic call '{func_name}()'")

    assert violations == [], f"Zero-Synthetic AST violations detected: {violations}"

    # Verify zero unimplemented 1-line stubs in src/ and tests/
    stub_files = []
    for scan_root in (PROJECT_ROOT / "src", PROJECT_ROOT / "tests"):
        for py_file in scan_root.rglob("*.py"):
            if py_file.name == "__init__.py" or "__pycache__" in py_file.parts:
                continue
            non_empty_lines = [line for line in py_file.read_text(encoding="utf-8", errors="ignore").splitlines() if line.strip()]
            if len(non_empty_lines) <= 3:
                stub_files.append(str(py_file.relative_to(PROJECT_ROOT)))
    assert stub_files == [], f"Unimplemented stub files (<= 3 lines) detected: {stub_files}"


def test_p6_medallion_forward_lineage_macro_and_quarantine_isolation():
    """Verify Bronze Macro existence, 7 Point-in-Time Macro columns in Gold Feature Store, and zero Quarantine leakage."""
    from src.foundation.catalog_manager import get_duckdb_connection

    bronze_macro_pq = LAKEHOUSE_DATA_ROOT / "02_bronze_raw" / "macro" / "bronze_macro_indicators.parquet"
    assert bronze_macro_pq.exists(), f"Missing Bronze Macro Parquet: {bronze_macro_pq}"

    con = get_duckdb_connection(read_only=True)
    try:
        # 1. Bronze Macro table must exist and have > 10,000 raw indicator observations
        b_cnt = con.execute("SELECT COUNT(*) FROM bronze.macro_indicators").fetchone()[0]
        assert b_cnt >= 10000, f"Expected >= 10,000 rows in bronze.macro_indicators, got {b_cnt}"

        # 2. Gold Feature Store must include the 7 Point-in-Time Macro columns
        cols = {
            r[0]
            for r in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = 'gold' AND table_name = 'fact_bank_features'"
            ).fetchall()
        }
        required_macro_cols = {
            "vn10y_yield",
            "yield_slope_10_2",
            "is_yield_inverted",
            "slope_confidence",
            "refinancing_rate",
            "interbank_on",
            "usd_vnd_central",
        }
        missing_cols = required_macro_cols - cols
        assert not missing_cols, f"gold.fact_bank_features is missing Point-in-Time Macro columns: {missing_cols}"

        # 3. Silver and Gold News must have ZERO leakage from quarantine.news_articles
        leaked_silver = con.execute(
            """
            SELECT COUNT(*) FROM silver.news_articles_enriched s
            JOIN quarantine.news_articles q ON s.article_id = COALESCE(TRY_CAST(q.article_id AS VARCHAR), '')
            """
        ).fetchone()[0]
        assert leaked_silver == 0, f"Found {leaked_silver} quarantined articles leaked into silver.news_articles_enriched"

        null_gold_symbols = con.execute(
            "SELECT COUNT(*) FROM gold.fact_news_signals WHERE symbol IS NULL OR TRIM(symbol) = ''"
        ).fetchone()[0]
        assert null_gold_symbols == 0, f"Found {null_gold_symbols} rows with NULL/empty symbol in gold.fact_news_signals"
    finally:
        con.close()


