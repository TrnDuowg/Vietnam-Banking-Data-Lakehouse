"""Centralized Physical Storage Zone & Path Registry for the Banking Data Lakehouse (v8.0).

Strictly enforces SPEC-REPO-003 (v8.0) and SPEC-META-006 (v1.0).
All modules MUST import paths from this file instead of hardcoding relative string paths.
"""

import os
from pathlib import Path
from typing import List

# Repository & Data Roots
REPO_ROOT: Path = Path(__file__).resolve().parent.parent
PROJECT_ROOT: Path = REPO_ROOT
WORKSPACE_ROOT: Path = REPO_ROOT.parent

# Decoupled Lakehouse Data Storage Root (Enterprise Separation of Storage and Compute):
# Priority 1: Environment variable LAKEHOUSE_DATA_ROOT
# Priority 2: F:\DA2\storage\data (Decoupled Production Storage)
# Priority 3: Fallback to REPO_ROOT / "data" if legacy exists
_target_storage_dir = WORKSPACE_ROOT / "storage" / "data"
_legacy_storage_dir = REPO_ROOT / "data"
_configured_env_dir = os.getenv("LAKEHOUSE_DATA_ROOT")

if _configured_env_dir:
    LAKEHOUSE_DATA_ROOT: Path = Path(_configured_env_dir).resolve()
elif _target_storage_dir.exists():
    LAKEHOUSE_DATA_ROOT: Path = _target_storage_dir.resolve()
else:
    LAKEHOUSE_DATA_ROOT: Path = _legacy_storage_dir.resolve()

# ==============================================================================
# 5 PHYSICAL STORAGE ZONES OF THE BANKING DATA LAKEHOUSE
# ==============================================================================

# [ZONE 0] Staging Dropzone (Landing Zone before Bronze Stamping)
ZONE_00_LANDING: Path = LAKEHOUSE_DATA_ROOT / "00_landing_zone"
LANDING_INCOMING_FILINGS: Path = ZONE_00_LANDING / "incoming_filings"
LANDING_INCOMING_API_BATCHES: Path = ZONE_00_LANDING / "incoming_api_batches"
LANDING_REJECTED_MALFORMED: Path = ZONE_00_LANDING / "rejected_malformed"

# [ZONE 1] Banking Reference & Master Data Management (MDM)
ZONE_01_REFERENCE_MDM: Path = LAKEHOUSE_DATA_ROOT / "01_reference_mdm"
MDM_ENTITIES_DIR: Path = ZONE_01_REFERENCE_MDM / "entities"
MDM_ACCOUNTING_COA_DIR: Path = ZONE_01_REFERENCE_MDM / "accounting_coa"
MDM_TAXONOMY_DIR: Path = ZONE_01_REFERENCE_MDM / "taxonomy"
MDM_METRICS_DEF_DIR: Path = ZONE_01_REFERENCE_MDM / "metrics_definitions"
MDM_CALENDAR_DIR: Path = ZONE_01_REFERENCE_MDM / "calendar"

# Physical MDM Parquet Files
MDM_BANKS_PARQUET: Path = MDM_ENTITIES_DIR / "mdm_banks.parquet"
MDM_SUBSIDIARIES_PARQUET: Path = MDM_ENTITIES_DIR / "mdm_bank_subsidiaries.parquet"
MDM_EXCHANGE_HISTORY_PARQUET: Path = MDM_ENTITIES_DIR / "mdm_bank_exchange_history.parquet"
MDM_COA_PARQUET: Path = MDM_ACCOUNTING_COA_DIR / "mdm_sbv_chart_of_accounts.parquet"
MDM_ITEM_ALIASES_PARQUET: Path = MDM_ACCOUNTING_COA_DIR / "mdm_financial_item_aliases.parquet"
MDM_NEWS_TOPICS_PARQUET: Path = MDM_TAXONOMY_DIR / "mdm_banking_news_topics.parquet"
MDM_FILING_CATEGORIES_PARQUET: Path = MDM_TAXONOMY_DIR / "mdm_ir_filing_categories.parquet"
MDM_CAMELS_SPEC_PARQUET: Path = MDM_METRICS_DEF_DIR / "mdm_camels_kpis_spec.parquet"
MDM_TRADING_CALENDAR_PARQUET: Path = MDM_CALENDAR_DIR / "mdm_vn_trading_calendar.parquet"

# [ZONE 2] Immutable Raw Bronze Layer (With Layer 1 & Layer 2 Metadata)
ZONE_02_BRONZE_RAW: Path = LAKEHOUSE_DATA_ROOT / "02_bronze_raw"
BRONZE_MARKET_BARS_DIR: Path = ZONE_02_BRONZE_RAW / "market_bars"
BRONZE_NEWS_ARTICLES_DIR: Path = ZONE_02_BRONZE_RAW / "news_articles"
BRONZE_IR_FILINGS_PDF_DIR: Path = ZONE_02_BRONZE_RAW / "ir_filings_pdf"
BRONZE_FINANCIAL_STATEMENTS_DIR: Path = ZONE_02_BRONZE_RAW / "financial_statements"
BRONZE_MACRO_DIR: Path = ZONE_02_BRONZE_RAW / "macro"
BRONZE_MACRO_PARQUET: Path = BRONZE_MACRO_DIR / "bronze_macro_indicators.parquet"
BRONZE_INVESTOR_FLOW_DIR: Path = ZONE_02_BRONZE_RAW / "investor_flow"
BRONZE_INVESTOR_FLOW_PARQUET: Path = BRONZE_INVESTOR_FLOW_DIR / "bronze_investor_flow.parquet"
BRONZE_OWNERSHIP_GOV_DIR: Path = ZONE_02_BRONZE_RAW / "ownership_governance"
BRONZE_LEADERSHIP_PARQUET: Path = BRONZE_OWNERSHIP_GOV_DIR / "bronze_leadership_directory.parquet"
BRONZE_SHAREHOLDERS_1PCT_PARQUET: Path = BRONZE_OWNERSHIP_GOV_DIR / "bronze_shareholders_1pct.parquet"

# [ZONE 3] Curated Silver Layer (Validated Clean & Dead-Letter Quarantine)
ZONE_03_SILVER_CURATED: Path = LAKEHOUSE_DATA_ROOT / "03_silver_curated"
SILVER_VALIDATED_DIR: Path = ZONE_03_SILVER_CURATED / "validated"
SILVER_MARKET_CLEAN_DIR: Path = SILVER_VALIDATED_DIR / "market_bars_clean"
SILVER_NEWS_CURATED_DIR: Path = SILVER_VALIDATED_DIR / "news_curated"
SILVER_FILINGS_EXTRACTED_DIR: Path = SILVER_VALIDATED_DIR / "ir_filings_extracted"
SILVER_FILINGS_OCR_PAGES_DIR: Path = SILVER_FILINGS_EXTRACTED_DIR / "filing_ocr_pages"
SILVER_GOVERNANCE_INSIDERS_PARQUET: Path = SILVER_FILINGS_EXTRACTED_DIR / "silver_governance_insiders.parquet"
SILVER_GOVERNANCE_RELATED_PARQUET: Path = SILVER_FILINGS_EXTRACTED_DIR / "silver_governance_related_parties.parquet"
SILVER_GOVERNANCE_TX_PARQUET: Path = SILVER_FILINGS_EXTRACTED_DIR / "silver_governance_transactions.parquet"
SILVER_OWNERSHIP_GOV_DIR: Path = SILVER_VALIDATED_DIR / "ownership_governance"
SILVER_SHAREHOLDERS_1PCT_PARQUET: Path = SILVER_OWNERSHIP_GOV_DIR / "silver_shareholders_1pct.parquet"
SILVER_FINANCIALS_STD_DIR: Path = SILVER_VALIDATED_DIR / "financials_standardized"
SILVER_MACRO_PARQUET: Path = SILVER_VALIDATED_DIR / "silver_macro_daily_aligned.parquet"

SILVER_QUARANTINE_DIR: Path = ZONE_03_SILVER_CURATED / "quarantine"
QUARANTINE_MARKET_PARQUET: Path = SILVER_QUARANTINE_DIR / "quarantine_market_bars.parquet"
QUARANTINE_NEWS_PARQUET: Path = SILVER_QUARANTINE_DIR / "quarantine_news_articles.parquet"
QUARANTINE_FILINGS_PARQUET: Path = SILVER_QUARANTINE_DIR / "quarantine_ir_filings.parquet"
QUARANTINE_FINANCIALS_PARQUET: Path = SILVER_QUARANTINE_DIR / "quarantine_financial_items.parquet"
QUARANTINE_MACRO_PARQUET: Path = SILVER_QUARANTINE_DIR / "quarantine_macro_indicators.parquet"
SILVER_DLQ_DIR: Path = SILVER_QUARANTINE_DIR / "dlq_v2"
DLQ_REPLAY_LEDGER_PARQUET: Path = SILVER_DLQ_DIR / "quarantine_dlq_replay_ledger.parquet"
DATA_CONTRACTS_DIR: Path = REPO_ROOT / "config" / "data_contracts"

# [ZONE 4] Analytical Gold Layer (Star Schema, Quant Feature Store & Sector Benchmarks)
ZONE_04_GOLD_ANALYTICAL: Path = LAKEHOUSE_DATA_ROOT / "04_gold_analytical"
GOLD_STAR_SCHEMA_DIR: Path = ZONE_04_GOLD_ANALYTICAL / "star_schema"
GOLD_DIMENSIONS_DIR: Path = GOLD_STAR_SCHEMA_DIR / "dimensions"
GOLD_FACTS_DIR: Path = GOLD_STAR_SCHEMA_DIR / "facts"
GOLD_FACT_MACRO_PARQUET: Path = GOLD_FACTS_DIR / "gold_fact_macro_daily.parquet"
GOLD_NEWS_ML_SCORES_PARQUET: Path = GOLD_FACTS_DIR / "gold_news_ml_scores.parquet"
GOLD_NEWS_ML_TOPIC_SUMMARY_PARQUET: Path = GOLD_FACTS_DIR / "gold_news_ml_topic_summary.parquet"
GOLD_FEATURE_STORE_DIR: Path = ZONE_04_GOLD_ANALYTICAL / "quant_feature_store"
GOLD_SECTOR_BENCHMARKS_DIR: Path = ZONE_04_GOLD_ANALYTICAL / "sector_benchmarks"
GOLD_TA_VERIFICATION_DIR: Path = ZONE_04_GOLD_ANALYTICAL / "ta_verification"
GOLD_TA_MODEL_REGISTRY_PARQUET: Path = GOLD_TA_VERIFICATION_DIR / "gold_ta_model_registry.parquet"
GOLD_TA_SCORECARD_PARQUET: Path = GOLD_TA_VERIFICATION_DIR / "gold_ta_model_scorecard.parquet"
GOLD_TA_CROSS_STOCK_RRG_PARQUET: Path = GOLD_TA_VERIFICATION_DIR / "gold_ta_cross_stock_rrg.parquet"
GOLD_TA_CROSS_STOCK_LEAD_LAG_PARQUET: Path = GOLD_TA_VERIFICATION_DIR / "gold_ta_cross_stock_lead_lag.parquet"
GOLD_TA_PAIR_SPREADS_PARQUET: Path = GOLD_TA_VERIFICATION_DIR / "gold_ta_pair_spreads.parquet"
GOLD_TA_FORECAST_METRICS_PARQUET: Path = GOLD_TA_VERIFICATION_DIR / "gold_ta_forecast_metrics.parquet"
GOLD_TA_FORECAST_PATHS_PARQUET: Path = GOLD_TA_VERIFICATION_DIR / "gold_ta_forecast_paths.parquet"
GOLD_LEADERSHIP_DIRECTORY_PARQUET: Path = GOLD_DIMENSIONS_DIR / "gold_leadership_directory.parquet"
GOLD_OWNERSHIP_1PCT_PARQUET: Path = GOLD_FACTS_DIR / "gold_ownership_1pct_disclosures.parquet"
GOLD_KG_DIR: Path = ZONE_04_GOLD_ANALYTICAL / "knowledge_graph"
GOLD_KG_NODES_PARQUET: Path = GOLD_KG_DIR / "gold_kg_nodes.parquet"
GOLD_KG_EDGES_PARQUET: Path = GOLD_KG_DIR / "gold_kg_edges.parquet"
GOLD_KG_BANK_METRICS_PARQUET: Path = GOLD_KG_DIR / "gold_kg_bank_metrics.parquet"
GOLD_KG_CROSS_OWNERSHIP_PARQUET: Path = GOLD_KG_DIR / "gold_kg_cross_ownership.parquet"
GOLD_KG_TCTD_COMPLIANCE_PARQUET: Path = GOLD_KG_DIR / "gold_kg_tctd_compliance.parquet"

# [ZONE 5] Catalog, Serving Databases & Operational State
ZONE_05_CATALOG_STATE: Path = LAKEHOUSE_DATA_ROOT / "_catalog_and_state"
CATALOG_WAREHOUSE_DIR: Path = ZONE_05_CATALOG_STATE / "warehouse"
CATALOG_OPERATIONAL_DB_DIR: Path = ZONE_05_CATALOG_STATE / "operational_db"
CATALOG_CHECKPOINTS_DIR: Path = ZONE_05_CATALOG_STATE / "checkpoints"
CATALOG_AUDIT_REPORTS_DIR: Path = ZONE_05_CATALOG_STATE / "audit_reports"
CATALOG_CSV_EXPORTS_DIR: Path = ZONE_05_CATALOG_STATE / "csv_exports"
NEWS_ML_SAMPLE_CSV: Path = CATALOG_CSV_EXPORTS_DIR / "news_ml_calibration_sample_1200.csv"
CATALOG_BACKUPS_DIR: Path = ZONE_05_CATALOG_STATE / "backups"
CATALOG_ADMIN_META_DIR: Path = ZONE_05_CATALOG_STATE / "admin_meta"

# Physical Governance & Catalog Parquet Files (SPEC-GOV-2026-LAKEHOUSE)
META_DATA_DICTIONARY_PARQUET: Path = CATALOG_ADMIN_META_DIR / "meta_data_dictionary.parquet"
META_DATA_SOURCES_PARQUET: Path = CATALOG_ADMIN_META_DIR / "meta_data_sources.parquet"
META_DATA_SLA_PARQUET: Path = CATALOG_ADMIN_META_DIR / "meta_data_sla.parquet"
LOG_PIPELINE_RUNS_PARQUET: Path = CATALOG_ADMIN_META_DIR / "log_pipeline_runs.parquet"
LOG_DQ_QUARANTINE_PARQUET: Path = CATALOG_ADMIN_META_DIR / "log_dq_quarantine_events.parquet"
LOG_SYSTEM_PERFORMANCE_PARQUET: Path = CATALOG_ADMIN_META_DIR / "log_system_performance.parquet"

# [ZONE 6 - DECOUPLED UNSTRUCTURED STORAGE] Raw Blobs, Manifests & Extracted OCR
STORAGE_ROOT: Path = WORKSPACE_ROOT / "storage"
UNSTRUCTURED_ROOT: Path = STORAGE_ROOT / "unstructured"
UNSTRUCTURED_BLOBS_DIR: Path = UNSTRUCTURED_ROOT / "blobs"
UNSTRUCTURED_MANIFESTS_DIR: Path = UNSTRUCTURED_ROOT / "manifests"
UNSTRUCTURED_EXTRACTED_DIR: Path = UNSTRUCTURED_ROOT / "extracted"

# Active Database Paths
_configured_duckdb_path = os.getenv("LAKEHOUSE_DUCKDB_PATH")
if _configured_duckdb_path:
    DUCKDB_LAKEHOUSE_PATH: Path = Path(_configured_duckdb_path).resolve()
else:
    DUCKDB_LAKEHOUSE_PATH: Path = LAKEHOUSE_DATA_ROOT / "banking_lakehouse.duckdb"
SQLITE_OPERATIONAL_PATH: Path = CATALOG_OPERATIONAL_DB_DIR / "banking_database.sqlite"

_configured_alerts_sqlite = os.getenv("ALERTS_SQLITE_PATH")
if _configured_alerts_sqlite and _configured_alerts_sqlite.strip():
    ALERTS_SQLITE_PATH: Path = Path(_configured_alerts_sqlite.strip()).resolve()
else:
    ALERTS_SQLITE_PATH: Path = CATALOG_OPERATIONAL_DB_DIR / "alerts.sqlite"

_configured_git_root = os.getenv("LAKEHOUSE_GIT_ROOT")
if _configured_git_root:
    LAKEHOUSE_GIT_ROOT: Path = Path(_configured_git_root).resolve()
else:
    LAKEHOUSE_GIT_ROOT: Path = ZONE_05_CATALOG_STATE / "lake_git"


# Legacy Paths (Retained for Zero-Data-Loss Copy-on-Write Migration Reference)
LEGACY_BRONZE_DIR: Path = LAKEHOUSE_DATA_ROOT / "bronze"
LEGACY_GOLD_SERVING_DIR: Path = LAKEHOUSE_DATA_ROOT / "gold_serving"


def get_all_lakehouse_directories() -> List[Path]:
    """Return the complete list of required Lakehouse physical directories."""
    return [
        ZONE_00_LANDING,
        LANDING_INCOMING_FILINGS,
        LANDING_INCOMING_API_BATCHES,
        LANDING_REJECTED_MALFORMED,
        ZONE_01_REFERENCE_MDM,
        MDM_ENTITIES_DIR,
        MDM_ACCOUNTING_COA_DIR,
        MDM_TAXONOMY_DIR,
        MDM_METRICS_DEF_DIR,
        MDM_CALENDAR_DIR,
        ZONE_02_BRONZE_RAW,
        BRONZE_MARKET_BARS_DIR,
        BRONZE_NEWS_ARTICLES_DIR,
        BRONZE_IR_FILINGS_PDF_DIR,
        BRONZE_FINANCIAL_STATEMENTS_DIR,
        BRONZE_MACRO_DIR,
        BRONZE_INVESTOR_FLOW_DIR,
        ZONE_03_SILVER_CURATED,
        SILVER_VALIDATED_DIR,
        SILVER_MARKET_CLEAN_DIR,
        SILVER_NEWS_CURATED_DIR,
        SILVER_FILINGS_EXTRACTED_DIR,
        SILVER_FILINGS_OCR_PAGES_DIR,
        SILVER_FINANCIALS_STD_DIR,
        SILVER_QUARANTINE_DIR,
        ZONE_04_GOLD_ANALYTICAL,
        GOLD_STAR_SCHEMA_DIR,
        GOLD_DIMENSIONS_DIR,
        GOLD_FACTS_DIR,
        GOLD_FEATURE_STORE_DIR,
        GOLD_SECTOR_BENCHMARKS_DIR,
        GOLD_KG_DIR,
        ZONE_05_CATALOG_STATE,
        CATALOG_WAREHOUSE_DIR,
        CATALOG_OPERATIONAL_DB_DIR,
        CATALOG_CHECKPOINTS_DIR,
        CATALOG_AUDIT_REPORTS_DIR,
        CATALOG_CSV_EXPORTS_DIR,
        CATALOG_BACKUPS_DIR,
        CATALOG_ADMIN_META_DIR,
        UNSTRUCTURED_ROOT,
        UNSTRUCTURED_BLOBS_DIR,
        UNSTRUCTURED_MANIFESTS_DIR,
        UNSTRUCTURED_EXTRACTED_DIR,
    ]


def ensure_lakehouse_directories() -> List[Path]:
    """Idempotently create all 5 physical storage zones and subdirectories on disk."""
    dirs = get_all_lakehouse_directories()
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
    return dirs
