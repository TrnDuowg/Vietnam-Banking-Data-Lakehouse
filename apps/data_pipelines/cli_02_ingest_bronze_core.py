"""CLI Stage 2: Stamp Two-Tier Raw Metadata (SPEC-META-006) & Materialize `02_bronze_raw/`.

Executes vectorized single-pass stamping across all 5 exogenous pillars:
1. `bronze.market_bars` -> `data/02_bronze_raw/market_bars/`
2. `bronze.news_articles` -> `data/02_bronze_raw/news_articles/`
3. `bronze.ir_filings_metadata` -> `data/02_bronze_raw/ir_filings_pdf/`
4. `bronze.financial_statements` -> `data/02_bronze_raw/financial_statements/`
5. `bronze.macro_indicators` -> `data/02_bronze_raw/macro/`
"""

import argparse
import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    BRONZE_FINANCIAL_STATEMENTS_DIR,
    BRONZE_IR_FILINGS_PDF_DIR,
    BRONZE_MACRO_PARQUET,
    BRONZE_MARKET_BARS_DIR,
    BRONZE_NEWS_ARTICLES_DIR,
    DUCKDB_LAKEHOUSE_PATH,
    LAKEHOUSE_DATA_ROOT,
    MDM_ACCOUNTING_COA_DIR,
    MDM_CALENDAR_DIR,
    MDM_ENTITIES_DIR,
    SQLITE_OPERATIONAL_PATH,
    ensure_lakehouse_directories,
)
from src.layer1_bronze_ingestion.filing_downloader import (
    classify_ir_filing_category,
    derive_announcement_title,
)
from src.layer1_bronze_ingestion.macro_collector import MacroCollector
from src.layer1_bronze_ingestion.market_gap_resolver import MarketGapResolver
from src.layer2_silver_curation.news_nlp.news_rules import (
    sql_resolved_news_url,
    sql_sanitized_image_url,
)

_CAFEF_DOWNLOAD_DATE_RE = re.compile(r"/download/(\d{2})(\d{2})(\d{2})/")
_VIETSTOCK_URL_DATE_RE = re.compile(r"/vietstock/(\d{4})/(\d{1,2})/(\d{1,2})/")
_YYYYMMDD_RE = re.compile(r"(?<!\d)(20[0-3]\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)")


def _coerce_date(raw_date: Any) -> Optional[date]:
    if raw_date is None or pd.isna(raw_date):
        return None
    text = str(raw_date).strip()
    if not text or text.lower() in {"nan", "nat", "none"}:
        return None
    if isinstance(raw_date, datetime):
        return raw_date.date()
    if isinstance(raw_date, date):
        return raw_date
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return None


def resolve_ir_published_date_with_source(
    raw_date: Any,
    source_url: str,
    original_filename: str,
) -> tuple[Optional[date], str]:
    """Resolve IR `published_date` together with its provenance tier (`SOURCE_DATE`, URL/filename recovery, or fallback)."""
    parsed_raw = _coerce_date(raw_date)
    if parsed_raw is not None and not (parsed_raw.month == 1 and parsed_raw.day == 1):
        return parsed_raw, "SOURCE_DATE"

    url_text = str(source_url or "")
    file_text = str(original_filename or "")
    today = date.today()

    match = _CAFEF_DOWNLOAD_DATE_RE.search(url_text)
    if match:
        dd, mm, yy = int(match.group(1)), int(match.group(2)), 2000 + int(match.group(3))
        try:
            candidate_date = date(yy, mm, dd)
            if candidate_date <= today:
                return candidate_date, "CDN_URL_DDMMYY"
        except ValueError:
            pass

    match = _VIETSTOCK_URL_DATE_RE.search(url_text)
    if match:
        yyyy, mm, dd = int(match.group(1)), int(match.group(2)), int(match.group(3))
        try:
            candidate_date = date(yyyy, mm, dd)
            if candidate_date <= today:
                return candidate_date, "VIETSTOCK_URL"
        except ValueError:
            pass

    for candidate in (file_text, url_text):
        match = _YYYYMMDD_RE.search(candidate)
        if match:
            yyyy, mm, dd = int(match.group(1)), int(match.group(2)), int(match.group(3))
            try:
                candidate_date = date(yyyy, mm, dd)
                if candidate_date <= today:
                    return candidate_date, "FILENAME_YYYYMMDD"
            except ValueError:
                pass

    if parsed_raw is not None:
        return parsed_raw, "FALLBACK_JAN1"
    return None, "MISSING"


def recover_ir_published_date(
    raw_date: Any,
    source_url: str,
    original_filename: str,
) -> Optional[date]:
    """Recover real upload date when `published_date` is missing or a synthetic `YYYY-01-01` fallback."""
    return resolve_ir_published_date_with_source(raw_date, source_url, original_filename)[0]


def _connect_bronze_engine() -> tuple[duckdb.DuckDBPyConnection, bool]:
    """Connect to DuckDB Lakehouse, falling back to in-memory with MDM Parquet views if locked."""
    try:
        dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
        return dconn, False
    except duckdb.IOException as exc:
        print(
            f"  [STAGE 2 WARN] DuckDB file locked/restricted ({exc}); "
            "falling back to in-memory engine with MDM Parquet views."
        )
        dconn = duckdb.connect(":memory:")
        dconn.execute("CREATE SCHEMA IF NOT EXISTS mdm;")
        mdm_mounts = {
            "banks": MDM_ENTITIES_DIR / "mdm_banks.parquet",
            "bank_exchange_history": MDM_ENTITIES_DIR / "mdm_bank_exchange_history.parquet",
            "financial_item_aliases": MDM_ACCOUNTING_COA_DIR / "mdm_financial_item_aliases.parquet",
            "sbv_chart_of_accounts": MDM_ACCOUNTING_COA_DIR / "mdm_sbv_chart_of_accounts.parquet",
            "vn_trading_calendar": MDM_CALENDAR_DIR / "mdm_vn_trading_calendar.parquet",
        }
        for tbl_name, pq_path in mdm_mounts.items():
            esc_pq = pq_path.as_posix()
            dconn.execute(
                f"CREATE OR REPLACE VIEW mdm.{tbl_name} AS SELECT * FROM read_parquet('{esc_pq}');"
            )
        return dconn, True


def _build_ir_pdf_path_index() -> Dict[str, str]:
    """Index existing Bronze IR PDFs into deterministic ticker-scoped `data/...` POSIX paths."""
    index: Dict[str, str] = {}
    if not BRONZE_IR_FILINGS_PDF_DIR.exists():
        return index
    resolved_pdf_dir = BRONZE_IR_FILINGS_PDF_DIR.resolve()
    resolved_data_root = LAKEHOUSE_DATA_ROOT.resolve()
    for pdf_file in sorted(BRONZE_IR_FILINGS_PDF_DIR.rglob("*")):
        if pdf_file.is_symlink() or not pdf_file.is_file() or pdf_file.suffix.lower() != ".pdf":
            continue
        try:
            resolved_file = pdf_file.resolve()
            resolved_file.relative_to(resolved_pdf_dir)
            rel_to_root = resolved_file.relative_to(resolved_data_root).as_posix()
            rel_to_pdf_dir = resolved_file.relative_to(resolved_pdf_dir).parts
        except ValueError:
            continue
        rel_posix = f"data/{rel_to_root}"
        if rel_to_pdf_dir and rel_to_pdf_dir[0].startswith("symbol="):
            symbol = rel_to_pdf_dir[0].split("=", 1)[1].upper()
            index.setdefault(f"{symbol}/{pdf_file.name}", rel_posix)
    return index


def _export_news_by_publisher_atomic(dconn: duckdb.DuckDBPyConnection, target_dir: Path) -> None:
    """Export `bronze.news_articles` partitioned by `source_name` via staging dir to avoid stale shards."""
    staging_dir = target_dir.with_name(f"{target_dir.name}.staging")
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    esc_staging = staging_dir.as_posix()
    dconn.execute(
        f"""
        COPY (SELECT * FROM bronze.news_articles)
        TO '{esc_staging}'
        (FORMAT PARQUET, PARTITION_BY (source_name), COMPRESSION ZSTD);
        """
    )
    expected = dconn.execute("SELECT count(*) FROM bronze.news_articles").fetchone()[0]
    exported = dconn.execute(
        f"SELECT count(*) FROM read_parquet('{esc_staging}/**/*.parquet', hive_partitioning=true)"
    ).fetchone()[0]
    if exported != expected:
        shutil.rmtree(staging_dir, ignore_errors=True)
        raise RuntimeError(f"by_publisher staging mismatch: exported={exported} != expected={expected}")

    prev_dir = target_dir.with_name(f"{target_dir.name}.prev")
    if prev_dir.exists():
        shutil.rmtree(prev_dir)
    if target_dir.exists():
        target_dir.rename(prev_dir)
    staging_dir.rename(target_dir)
    if prev_dir.exists():
        shutil.rmtree(prev_dir, ignore_errors=True)


def _sanitize_fallback_storage_path(raw_path: str) -> str:
    """Normalize slash direction and drop traversal segments from legacy SQLite fallback paths."""
    normalized = (raw_path or "").replace("\\", "/")
    parts = [p for p in normalized.split("/") if p and p not in (".", "..")]
    return "/".join(parts)


def _stamp_ir_filings_dataframe(dconn: duckdb.DuckDBPyConnection, select_sql: str):
    """Apply slug/category-aware title, classification, and real on-disk path resolution to IR filings."""
    df = dconn.execute(select_sql).df()
    disk_index = _build_ir_pdf_path_index()
    titles: List[str] = []
    categories: List[str] = []
    resolved_paths: List[str] = []
    for row in df.itertuples(index=False):
        raw_path = str(row.raw_storage_path or "")
        file_name = Path(raw_path.replace("\\", "/")).name
        source_url = str(row.source_url or "")
        existing_cat = str(row.ir_category_raw or "")
        raw_fy = row.fiscal_year
        fiscal_year = None if pd.isna(raw_fy) else int(raw_fy)
        report_period = str(row.report_period or "")
        ticker = str(row.ticker or "").upper()
        fallback_path = _sanitize_fallback_storage_path(raw_path)
        resolved_paths.append(disk_index.get(f"{ticker}/{file_name}", fallback_path))
        categories.append(
            classify_ir_filing_category(
                file_name=file_name,
                source_url=source_url,
                existing_category=existing_cat,
            )
        )
        titles.append(
            derive_announcement_title(
                symbol=str(row.ticker or ""),
                file_name=file_name,
                source_url=source_url,
                fallback_category=existing_cat,
                fiscal_year=fiscal_year,
                report_period=report_period,
            )
        )
    df["raw_storage_path"] = resolved_paths
    df["announcement_title"] = titles
    df["ir_category_raw"] = categories
    if "published_date" in df.columns:
        filenames = (
            df["original_filename"].tolist()
            if "original_filename" in df.columns
            else [Path(p).name for p in resolved_paths]
        )
        df["published_date"] = [
            recover_ir_published_date(pd_val, str(url_val or ""), str(fn_val or ""))
            for pd_val, url_val, fn_val in zip(
                df["published_date"].tolist(),
                df["source_url"].tolist(),
                filenames,
            )
        ]
    return df


def _export_bronze_ir_filings(
    dconn: duckdb.DuckDBPyConnection,
    select_sql: str,
    parquet_path: Path,
) -> int:
    """Materialize accurately classified IR filings metadata without synthetic title overwrites."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    esc = str(parquet_path).replace("\\", "/")
    df = _stamp_ir_filings_dataframe(dconn, select_sql)
    dconn.register("_tmp_ir_filings_df", df)
    try:
        dconn.execute(
            f"COPY (SELECT * FROM _tmp_ir_filings_df) TO '{esc}' (FORMAT PARQUET, COMPRESSION ZSTD);"
        )
        dconn.execute(
            f"CREATE OR REPLACE TABLE bronze.ir_filings_metadata AS SELECT * FROM read_parquet('{esc}');"
        )
    finally:
        dconn.unregister("_tmp_ir_filings_df")
    cnt = dconn.execute("SELECT count(*) FROM bronze.ir_filings_metadata").fetchone()[0]
    print(f"  [BRONZE] Materialized bronze.ir_filings_metadata: {cnt:,} rows -> {parquet_path.name}")
    return cnt


def _export_bronze(
    dconn: duckdb.DuckDBPyConnection,
    bronze_table: str,
    select_sql: str,
    parquet_path: Path,
) -> int:
    """Materialize Bronze query to ZSTD Parquet and register `bronze.<bronze_table>`."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    esc = str(parquet_path).replace("\\", "/")
    dconn.execute(
        f"COPY ({select_sql}) TO '{esc}' (FORMAT PARQUET, COMPRESSION ZSTD);"
    )
    dconn.execute(
        f"CREATE OR REPLACE TABLE bronze.{bronze_table} AS SELECT * FROM read_parquet('{esc}');"
    )
    cnt = dconn.execute(f"SELECT count(*) FROM bronze.{bronze_table}").fetchone()[0]
    print(f"  [BRONZE] Materialized bronze.{bronze_table}: {cnt:,} rows -> {parquet_path.name}")
    return cnt


def run_stage2_bronze_stamping(
    auto_fetch: bool = True,
    target_date: Optional[str] = None,
    symbols: Optional[List[str]] = None,
) -> Dict[str, int]:
    """Execute Stage 2: Stamp Layer 1 & Layer 2 metadata and materialize `02_bronze_raw/`."""
    ensure_lakehouse_directories()

    # ======================================================================
    # STAGE 2.0: AUTONOMOUS MARKET GAP RESOLVER (SPEC-ORCH-002)
    # Tự động phát hiện khoảng trống chuỗi thời gian nến và cào bù trước khi đóng dấu!
    # ======================================================================
    if auto_fetch:
        print("  [STAGE 2.0] Kích hoạt Autonomous Market Gap Resolver...")
        resolver = MarketGapResolver(
            sqlite_path=str(SQLITE_OPERATIONAL_PATH),
            duckdb_path=str(DUCKDB_LAKEHOUSE_PATH),
        )
        gap_res = resolver.resolve_gap(symbols=symbols, target_date=target_date)
        resynced_splits = resolver.detect_and_resync_corporate_actions(
            symbols=symbols, target_date=target_date
        )
        print(
            f"  [STAGE 2.0] Trạng thái Gap Resolver: {gap_res['status']} | "
            f"Lấy mới: {gap_res['total_fetched']} | "
            f"SQLite: +{gap_res['sqlite_inserted']} | "
            f"DuckDB: +{gap_res['duckdb_inserted']} | "
            f"Nghỉ lễ: {len(gap_res.get('non_trading_symbols', []))} | "
            f"Hồi tố chia tách: {resynced_splits}"
        )

    dconn, _ = _connect_bronze_engine()
    # Bắt buộc giới hạn bộ nhớ và luồng trong container để tránh OOM Killer
    dconn.execute("SET max_memory = '1GB';")
    dconn.execute("SET threads = 2;")
    dconn.execute("SET preserve_insertion_order = false;")
    counts: Dict[str, int] = {}

    try:
        dconn.execute("CREATE SCHEMA IF NOT EXISTS bronze;")
        esc_sqlite = str(SQLITE_OPERATIONAL_PATH).replace("\\", "/")
        dconn.execute("INSTALL sqlite; LOAD sqlite;")
        dconn.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE, READ_ONLY);")

        # ======================================================================
        # 1. BRONZE MARKET BARS (Layer 1 Envelope + Layer 2A Market Metadata)
        # ======================================================================
        counts["bronze.market_bars"] = _export_bronze(
            dconn,
            "market_bars",
            """
            WITH base_bars AS (
                SELECT
                    COALESCE(m._id, uuid()::VARCHAR) AS ingestion_id,
                    'batch_market_' || substr(COALESCE(m._ingested_at, '2026-10-05'), 1, 10) AS batch_id,
                    UPPER(TRIM(m.symbol)) AS target_scope,
                    CASE
                        WHEN m._source LIKE '%cafef%' THEN 'CAFEF'
                        WHEN m._source LIKE '%vnstock%' THEN 'VNSTOCK_DNSE'
                        ELSE 'DNSE_ENTRADE'
                    END AS source_name,
                    CASE
                        WHEN m._source_url LIKE 'http%' THEN m._source_url
                        ELSE 'https://services.entrade.com.vn/chart-api/v2/ohlcs/stock?symbol=' || m.symbol
                    END AS source_url,
                    COALESCE(m._ingested_at, '2026-10-05T00:00:00Z') AS ingested_at,
                    'data/02_bronze_raw/market_bars/bronze_market_bars.parquet' AS raw_storage_path,
                    COALESCE(m._checksum_md5, md5(m.symbol || m.timeframe || m.timestamp)) AS checksum_md5,
                    200 AS http_status,
                    UPPER(TRIM(m.symbol)) AS ticker,
                    COALESCE(eh.exchange, b.current_exchange, 'HOSE') AS exchange,
                    CASE WHEN m.timeframe = '1' THEN '1m' ELSE TRIM(m.timeframe) END AS resolution,
                    CAST(substr(m.timestamp, 1, 10) AS DATE) AS trading_date,
                    TRIM(m.timestamp) AS bar_timestamp_raw,
                    TRIM(m.timestamp) AS bar_timestamp_utc,
                    TRUE AS data_vendor_adjusted,
                    'VENDOR_DEFAULT_ADJUSTED' AS adjustment_type,
                    CASE
                        WHEN m.close >= 500.0 THEN 'VND'
                        ELSE '1000_VND'
                    END AS currency,
                    m.open AS open_raw,
                    m.high AS high_raw,
                    m.low AS low_raw,
                    m.close AS close_raw,
                    m.volume AS volume_raw,
                    CAST(NULL AS DOUBLE) AS value_raw,
                    m.data_tier
                FROM sqlite_db.market_bars m
                LEFT JOIN mdm.banks b ON m.symbol = b.ticker
                LEFT JOIN mdm.bank_exchange_history eh
                  ON m.symbol = eh.ticker
                 AND substr(m.timestamp, 1, 10) >= eh.effective_from
                 AND substr(m.timestamp, 1, 10) <= eh.effective_to
            )
            SELECT
                ingestion_id,
                sha256(source_name || '|' || ticker || '|' || resolution || '|' || bar_timestamp_utc) AS dedup_key,
                batch_id,
                target_scope,
                source_name,
                source_url,
                ingested_at,
                raw_storage_path,
                checksum_md5,
                http_status,
                ticker,
                exchange,
                resolution,
                trading_date,
                bar_timestamp_raw,
                bar_timestamp_utc,
                data_vendor_adjusted,
                adjustment_type,
                currency,
                open_raw,
                high_raw,
                low_raw,
                close_raw,
                volume_raw,
                value_raw,
                data_tier
            FROM base_bars
            """,
            BRONZE_MARKET_BARS_DIR / "bronze_market_bars.parquet",
        )

        # ======================================================================
        # 2. BRONZE NEWS ARTICLES (Layer 1 Envelope + Layer 2B News Metadata)
        #    Exports raw news payload normalized by canonical media publisher.
        # ======================================================================
        resolved_news_url = sql_resolved_news_url()
        sanitized_news_img = sql_sanitized_image_url("image_url")
        counts["bronze.news_articles"] = _export_bronze(
            dconn,
            "news_articles",
            f"""
            WITH base_news AS (
                SELECT
                    COALESCE(_id, uuid()::VARCHAR) AS ingestion_id,
                    'batch_news_' || substr(COALESCE(_ingested_at, '2026-10-07'), 1, 10) AS batch_id,
                    CASE
                        WHEN primary_ticker IS NOT NULL AND primary_ticker != '' AND primary_ticker != 'None'
                        THEN primary_ticker
                        ELSE 'BANKING_SECTOR'
                    END AS target_scope,
                    CASE
                        WHEN lower(COALESCE(source_domain, source, _source, '')) LIKE '%vietnambiz%' THEN 'VIETNAMBIZ'
                        WHEN lower(COALESCE(source_domain, source, _source, '')) LIKE '%vietstock%' THEN 'VIETSTOCK'
                        WHEN lower(COALESCE(source_domain, source, _source, '')) LIKE '%vneconomy%' THEN 'VNECONOMY'
                        WHEN lower(COALESCE(source_domain, source, _source, '')) LIKE '%baodautu%' THEN 'BAODAUTU'
                        WHEN lower(COALESCE(source_domain, source, _source, '')) LIKE '%thoibaonganhang%' THEN 'THOIBAONGANHANG'
                        WHEN lower(COALESCE(source_domain, source, _source, '')) LIKE '%vnexpress%' THEN 'VNEXPRESS'
                        ELSE 'CAFEF'
                    END AS source_name,
                    {resolved_news_url} AS source_url,
                    COALESCE(_ingested_at, '2026-10-07T00:00:00Z') AS ingested_at,
                    'data/02_bronze_raw/news_articles/bronze_news_articles.parquet' AS raw_storage_path,
                    COALESCE(_checksum_md5, md5(COALESCE(title, '') || COALESCE({resolved_news_url}, ''))) AS checksum_md5,
                    200 AS http_status,
                    COALESCE(
                        NULLIF(regexp_extract(COALESCE({resolved_news_url}, ''), '[-/]([0-9]{{5,22}})\\.(?:chn|htm|html)', 1), ''),
                        substr(md5(COALESCE({resolved_news_url}, title, '')), 1, 16)
                    ) AS source_article_id,
                    published_at AS published_at_raw,
                    published_at AS published_at_utc,
                    title,
                    COALESCE(stream_type, 'Tài chính - Ngân hàng') AS category_tag,
                    CAST(NULL AS VARCHAR) AS author_raw,
                    CASE
                        WHEN tickers IS NOT NULL AND tickers != '' AND tickers != 'None'
                        THEN string_split(tickers, ',')
                        ELSE CAST([] AS VARCHAR[])
                    END AS tagged_tickers,
                    summary AS summary_raw,
                    content AS content_raw,
                    {sanitized_news_img} AS image_url_raw
                FROM sqlite_db.news
            )
            SELECT
                ingestion_id,
                sha256(source_name || '|' || source_article_id) AS dedup_key,
                batch_id,
                target_scope,
                source_name,
                source_url,
                ingested_at,
                raw_storage_path,
                checksum_md5,
                http_status,
                source_article_id,
                published_at_raw,
                published_at_utc,
                title,
                category_tag,
                author_raw,
                tagged_tickers,
                summary_raw,
                content_raw,
                image_url_raw
            FROM base_news
            """,
            BRONZE_NEWS_ARTICLES_DIR / "bronze_news_articles.parquet",
        )

        # Also export partitioned by canonical `source_name` via staging swap
        _export_news_by_publisher_atomic(dconn, BRONZE_NEWS_ARTICLES_DIR / "by_publisher")

        # ======================================================================
        # 3. BRONZE IR FILINGS METADATA (Layer 1 Envelope + Layer 2C PDF Metadata)
        # ======================================================================
        counts["bronze.ir_filings_metadata"] = _export_bronze_ir_filings(
            dconn,
            """
            SELECT
                file_id AS ingestion_id,
                lower(replace(sha256_checksum, 'sha256:', '')) AS dedup_key,
                'batch_filings_' || substr(COALESCE(ingested_at, '2026-10-07'), 1, 10) AS batch_id,
                symbol AS target_scope,
                CASE
                    WHEN lower(COALESCE(source_portal, '')) LIKE '%vietstock%' THEN 'VIETSTOCK_IR'
                    ELSE 'CAFEF_IR'
                END AS source_name,
                source_url,
                ingested_at,
                'data/02_bronze_raw/ir_filings_pdf/symbol=' || symbol || '/year=' || CAST(filing_year AS VARCHAR) || '/' || file_name AS raw_storage_path,
                md5_checksum AS checksum_md5,
                200 AS http_status,
                symbol AS ticker,
                '' AS announcement_title,
                report_type AS ir_category_raw,
                CAST(COALESCE(NULLIF(filing_date, ''), CAST(filing_year AS VARCHAR) || '-01-01') AS DATE) AS published_date,
                COALESCE(
                    NULLIF(regexp_extract(source_url, '([^/]+)$', 1), ''),
                    file_name
                ) AS original_filename,
                file_size_bytes,
                'application/pdf' AS mime_type,
                COALESCE(total_pages, 0) AS page_count,
                lower(replace(sha256_checksum, 'sha256:', '')) AS sha256_checksum,
                fiscal_year,
                report_period,
                filing_year,
                is_text_based
            FROM sqlite_db.filings_metadata
            """,
            BRONZE_IR_FILINGS_PDF_DIR / "bronze_ir_filings_metadata.parquet",
        )

        # ======================================================================
        # 4. BRONZE FINANCIAL STATEMENTS (Layer 1 Envelope + Layer 2D Financials Metadata)
        # ======================================================================
        counts["bronze.financial_statements"] = _export_bronze(
            dconn,
            "financial_statements",
            """
            WITH period_scale AS (
                SELECT
                    symbol,
                    period_type,
                    year,
                    quarter,
                    MAX(CASE WHEN item_code IN ('BS_21c590d125', 'ASSETS_TOTAL') THEN item_value ELSE NULL END) AS total_assets_raw
                FROM sqlite_db.financial_statements
                GROUP BY 1, 2, 3, 4
            ),
            base_fin AS (
                SELECT
                    fs.id AS ingestion_id,
                    'batch_fin_' || substr(COALESCE(fs.ingested_at, '2026-10-06'), 1, 10) AS batch_id,
                    UPPER(TRIM(fs.symbol)) AS target_scope,
                    CASE
                        WHEN fs.source LIKE '%listspending%' THEN 'CAFEF_SUMMARY_API'
                        ELSE 'CAFEF_BCTC_V2'
                    END AS source_name,
                    'https://cafef.vn/du-lieu/bctc/' || lower(fs.symbol) || '.chn' AS source_url,
                    COALESCE(fs.ingested_at, '2026-10-06T00:00:00Z') AS ingested_at,
                    'data/02_bronze_raw/financial_statements/bronze_financial_statements.parquet' AS raw_storage_path,
                    md5(fs.id || '|' || CAST(fs.item_value AS VARCHAR)) AS checksum_md5,
                    200 AS http_status,
                    UPPER(TRIM(fs.symbol)) AS ticker,
                    fs.year AS fiscal_year,
                    CASE
                        WHEN fs.period_type IN ('QUARTER', 'QUARTERLY') THEN 'Q' || CAST(fs.quarter AS VARCHAR)
                        ELSE 'FY'
                    END AS fiscal_period,
                    CAST(q.publish_date AS DATE) AS published_date,
                    'CONSOLIDATED' AS report_scope,
                    CASE
                        WHEN fs.period_type = 'YEAR' THEN 'AUDITED'
                        WHEN fs.quarter = 2 THEN 'REVIEWED'
                        ELSE 'UNAUDITED'
                    END AS audit_type,
                    CASE
                        WHEN ps.total_assets_raw IS NOT NULL AND ps.total_assets_raw < 1e9 THEN 'MILLION_VND'
                        WHEN ps.total_assets_raw IS NOT NULL AND ps.total_assets_raw < 1e12 THEN 'THOUSAND_VND'
                        ELSE 'VND'
                    END AS unit_raw,
                    'JSON' AS data_format,
                    CASE
                        WHEN fs.report_type IN ('BS', 'CDTS') THEN 'BALANCE_SHEET'
                        WHEN fs.report_type IN ('IS', 'KQKD') THEN 'INCOME_STATEMENT'
                        WHEN fs.report_type = 'CF' THEN 'CASH_FLOW'
                        ELSE 'NOTES'
                    END AS component_type,
                    fs.item_code AS raw_item_code,
                    TRIM(fs.item_name) AS raw_item_label,
                    coa.display_order,
                    fs.item_value AS raw_item_value
                FROM sqlite_db.financial_statements fs
                LEFT JOIN period_scale ps
                  ON fs.symbol = ps.symbol
                 AND fs.period_type = ps.period_type
                 AND fs.year = ps.year
                 AND fs.quarter = ps.quarter
                LEFT JOIN mdm.financial_item_aliases al
                  ON fs.report_type = al.raw_report_type AND fs.item_code = al.raw_item_code
                LEFT JOIN mdm.sbv_chart_of_accounts coa
                  ON al.canonical_item_code = coa.canonical_item_code
                LEFT JOIN sqlite_db.silver_financial_ratios_quarterly q
                  ON fs.symbol = q.symbol
                 AND fs.year = q.year
                 AND fs.quarter = q.quarter
                 AND fs.period_type IN ('QUARTER', 'QUARTERLY')
            )
            SELECT
                ingestion_id,
                sha256(
                    source_name || '|' ||
                    ticker || '|' ||
                    CAST(fiscal_year AS VARCHAR) || '|' ||
                    fiscal_period || '|' ||
                    report_scope || '|' ||
                    audit_type || '|' ||
                    component_type || '|' ||
                    raw_item_label
                ) AS dedup_key,
                batch_id,
                target_scope,
                source_name,
                source_url,
                ingested_at,
                raw_storage_path,
                checksum_md5,
                http_status,
                ticker,
                fiscal_year,
                fiscal_period,
                published_date,
                report_scope,
                audit_type,
                unit_raw,
                data_format,
                component_type,
                raw_item_code,
                raw_item_label,
                display_order,
                raw_item_value
            FROM base_fin
            """,
            BRONZE_FINANCIAL_STATEMENTS_DIR / "bronze_financial_statements.parquet",
        )

        # ======================================================================
        # 5. BRONZE MACRO INDICATORS (Layer 1 Envelope + Layer 2E Macro Metadata)
        # ======================================================================
        if auto_fetch or not BRONZE_MACRO_PARQUET.exists():
            dates_df = dconn.execute("SELECT date_id FROM mdm.vn_trading_calendar ORDER BY date_id").df()
            MacroCollector().materialize_bronze_macro_indicators(dates_df["date_id"])
        esc_macro = BRONZE_MACRO_PARQUET.as_posix()
        dconn.execute(
            f"CREATE OR REPLACE TABLE bronze.macro_indicators AS SELECT * FROM read_parquet('{esc_macro}');"
        )
        counts["bronze.macro_indicators"] = dconn.execute(
            "SELECT count(*) FROM bronze.macro_indicators"
        ).fetchone()[0]
        print(
            f"  [BRONZE] Materialized bronze.macro_indicators: {counts['bronze.macro_indicators']:,} rows -> {BRONZE_MACRO_PARQUET.name}"
        )

        dconn.execute("DETACH sqlite_db;")
        return counts
    finally:
        dconn.close()


run_stage2_bronze_stamp = run_stage2_bronze_stamping


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="CLI Stage 2: Stamp Raw Metadata & Materialize Bronze Parquet."
    )
    parser.add_argument(
        "--auto-fetch",
        dest="auto_fetch",
        action="store_true",
        default=True,
        help="Tự động phát hiện khoảng trống ngày giao dịch và cào bù nến (Mặc định: Bật).",
    )
    parser.add_argument(
        "--skip-fetch",
        dest="auto_fetch",
        action="store_false",
        help="Bỏ qua bước cào bù mạng (dùng cho offline test/benchmark).",
    )
    parser.add_argument(
        "--target-date",
        type=str,
        default=None,
        help="Ngày giao dịch mục tiêu (YYYY-MM-DD). Mặc định: hôm nay.",
    )
    parser.add_argument(
        "--symbols",
        type=str,
        nargs="+",
        default=None,
        help="Danh sách mã cổ phiếu chỉ định.",
    )
    args = parser.parse_args()

    res = run_stage2_bronze_stamping(
        auto_fetch=args.auto_fetch,
        target_date=args.target_date,
        symbols=args.symbols,
    )
    print("[STAGE 2 COMPLETE] Summary:", res)
