"""Blocking pre-Gold Write-Audit-Publish (WAP) Data Quality Gate.

Unifies the 12 forensic checks from `cli_13_forensic_lakehouse_audit.py` and the
serving integrity assertions from `cli_15_vm_daily_incremental_sync.py` so every
pipeline runner validates staging artifacts read-only BEFORE atomic swap to Gold.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple

import duckdb

_IMMUTABLE_SHA_VIEW_RE = re.compile(
    r"read_parquet\(\s*'[^']*/objects/sha256/[0-9a-f]{2}/[0-9a-f]{64}\.parquet'\s*\)",
    re.IGNORECASE,
)

REQUIRED_BRONZE_PILLARS = {
    "market_bars",
    "news_articles",
    "ir_filings_metadata",
    "financial_statements",
    "macro_indicators",
}

DEFAULT_PK_SPECS: tuple[tuple[str, str, str], ...] = (
    ("gold.fact_market_bars", "symbol", "bar_time"),
    ("gold.fact_market_indices", "symbol", "trading_date"),
    ("gold.fact_investor_flow", "symbol", "trading_date"),
    ("gold.fact_news_signals", "article_id", "date_id"),
    ("gold.fact_macro_daily", "date", "date_key"),
    ("mdm.vn_trading_calendar", "date_id", "year"),
)


@dataclass(frozen=True)
class DQCheckItem:
    name: str
    passed: bool
    observed_value: int | float | str
    threshold: str
    blocking: bool = True


@dataclass(frozen=True)
class DQGateReport:
    passed: bool
    checks: tuple[DQCheckItem, ...]

    def failed_blocking(self) -> list[DQCheckItem]:
        return [c for c in self.checks if c.blocking and not c.passed]

    def summary_lines(self) -> list[str]:
        return [
            f"[{'PASS' if c.passed else 'FAIL'}] {c.name}: observed={c.observed_value} (rule: {c.threshold})"
            for c in self.checks
        ]


def _existing_tables(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    rows = con.execute(
        "SELECT table_schema || '.' || table_name, table_type "
        "FROM information_schema.tables "
        "WHERE table_schema IN ('mdm', 'bronze', 'silver', 'quarantine', 'gold')"
    ).fetchall()
    return {fqn: ttype for fqn, ttype in rows}


def _safe_scalar(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    return int(con.execute(sql).fetchall()[0][0])


def evaluate_staging_dq_gate(
    duckdb_path: Path,
    *,
    prev_row_counts: dict[str, int] | None = None,
    require_base_tables: tuple[str, ...] = (),
    allow_view_catalog: bool = False,
    expected_bank_count: int | None = None,
    min_db_size_bytes: int = 0,
    check_bronze_pillars: bool = True,
    check_main_bloat: bool = True,
    check_coa: bool = True,
    check_financial_leakage: bool = True,
) -> DQGateReport:
    """Evaluate staging DuckDB invariants read-only BEFORE atomic swap to production."""
    db_path = Path(duckdb_path)
    checks: List[DQCheckItem] = []

    if not db_path.exists():
        checks.append(
            DQCheckItem("duckdb_file_exists", False, str(db_path), "file must exist")
        )
        return DQGateReport(passed=False, checks=tuple(checks))

    db_size = db_path.stat().st_size
    if min_db_size_bytes > 0:
        checks.append(
            DQCheckItem(
                "duckdb_min_size_bytes",
                db_size >= min_db_size_bytes,
                db_size,
                f">= {min_db_size_bytes}",
            )
        )

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = _existing_tables(con)

        # 1. Zero-synthetic rows check across Bronze pillars present
        syn_rows = 0
        if "bronze.market_bars" in tables:
            syn_rows += _safe_scalar(
                con,
                "SELECT COUNT(*) FROM bronze.market_bars "
                "WHERE lower(COALESCE(data_tier, '')) IN ('synthetic', 'mock', 'fake', 'resampled')",
            )
        if "bronze.macro_indicators" in tables:
            syn_rows += _safe_scalar(
                con,
                "SELECT COUNT(*) FROM bronze.macro_indicators "
                "WHERE lower(COALESCE(source_tier, '')) IN ('synthetic', 'mock', 'fake', 'resampled')",
            )
        checks.append(DQCheckItem("sql_zero_synthetic_rows", syn_rows == 0, syn_rows, "== 0"))

        # 2. 5-Pillar Bronze lineage completeness
        if check_bronze_pillars:
            bronze_names = {
                fqn.split(".", 1)[1] for fqn in tables if fqn.startswith("bronze.")
            }
            missing = sorted(REQUIRED_BRONZE_PILLARS - bronze_names)
            checks.append(
                DQCheckItem(
                    "missing_bronze_pillars",
                    len(missing) == 0,
                    len(missing) if not missing else f"{len(missing)} {missing}",
                    "== 0",
                )
            )

        # 3. Optional exact MDM bank count guard (e.g. 27 banks + SECTOR == 28 on VM)
        if expected_bank_count is not None and "mdm.banks" in tables:
            bank_cnt = _safe_scalar(con, "SELECT COUNT(*) FROM mdm.banks")
            checks.append(
                DQCheckItem(
                    "mdm_banks_count",
                    bank_cnt == expected_bank_count,
                    bank_cnt,
                    f"== {expected_bank_count}",
                )
            )

        # 4. Quarantine anti-leakage: News
        if "silver.news_articles_enriched" in tables and "quarantine.news_articles" in tables:
            leaked_news = _safe_scalar(
                con,
                "SELECT COUNT(*) FROM silver.news_articles_enriched s "
                "JOIN quarantine.news_articles q "
                "ON s.article_id = COALESCE(TRY_CAST(q.article_id AS VARCHAR), '')",
            )
            checks.append(
                DQCheckItem("quarantined_news_leaked_in_silver", leaked_news == 0, leaked_news, "== 0")
            )

        # 5. Gold news symbols non-empty
        if "gold.fact_news_signals" in tables:
            news_cols = {r[0] for r in con.execute("DESCRIBE gold.fact_news_signals").fetchall()}
            if "symbol" in news_cols:
                null_sym = _safe_scalar(
                    con,
                    "SELECT COUNT(*) FROM gold.fact_news_signals WHERE symbol IS NULL OR TRIM(symbol) = ''",
                )
                checks.append(
                    DQCheckItem("null_gold_news_symbols", null_sym == 0, null_sym, "== 0")
                )

        # 6. Unmapped legacy COA codes
        if check_coa and "silver.financial_statements_std" in tables:
            unmapped_coa = _safe_scalar(
                con,
                "SELECT COUNT(*) FROM silver.financial_statements_std "
                "WHERE item_code IS NULL OR item_code LIKE 'CDTS%' OR item_code LIKE 'KQKD%'",
            )
            checks.append(DQCheckItem("unmapped_coa_rows", unmapped_coa == 0, unmapped_coa, "== 0"))

        # 7. Duplicate BASE TABLEs in legacy `main` schema
        if check_main_bloat:
            main_base = _safe_scalar(
                con,
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = 'main' AND table_type = 'BASE TABLE'",
            )
            checks.append(DQCheckItem("main_schema_base_tables", main_base == 0, main_base, "== 0"))

        # 8. Quarantine anti-leakage: Market bars
        if "silver.market_bars_clean" in tables and "quarantine.market_bars" in tables:
            leaked_bars = _safe_scalar(
                con,
                "SELECT COUNT(*) FROM silver.market_bars_clean s "
                "JOIN quarantine.market_bars q "
                "ON s.symbol = q.symbol AND s.timeframe = q.timeframe AND s.timestamp = q.timestamp",
            )
            checks.append(
                DQCheckItem("quarantined_market_bars_leaked", leaked_bars == 0, leaked_bars, "== 0")
            )

        # 9. Quarantine anti-leakage: Financial items
        if (
            check_financial_leakage
            and "silver.financial_statements_std" in tables
            and "quarantine.financial_items" in tables
        ):
            leaked_fin = _safe_scalar(
                con,
                "SELECT COUNT(*) FROM silver.financial_statements_std s "
                "JOIN quarantine.financial_items q "
                "ON s.symbol = q.ticker AND s.fiscal_year = q.fiscal_year "
                "AND s.fiscal_period = q.fiscal_period AND s.item_code = q.raw_item_code",
            )
            checks.append(
                DQCheckItem("quarantined_financials_leaked", leaked_fin == 0, leaked_fin, "== 0")
            )

        # 10–12. Gold market bars deduplication, MDM symbol integrity, and candle geometry
        if "gold.fact_market_bars" in tables:
            cols = {
                r[0] for r in con.execute("DESCRIBE gold.fact_market_bars").fetchall()
            }
            if {"symbol", "timeframe", "date_id"}.issubset(cols):
                dups = _safe_scalar(
                    con,
                    "SELECT COUNT(*) FROM ("
                    "SELECT symbol, timeframe, date_id, COUNT(*) "
                    "FROM gold.fact_market_bars WHERE timeframe = '1D' "
                    "GROUP BY 1, 2, 3 HAVING COUNT(*) > 1)",
                )
                checks.append(DQCheckItem("gold_market_bars_1d_duplicates", dups == 0, dups, "== 0"))

            if "mdm.banks" in tables and "symbol" in cols:
                unmapped_sym = _safe_scalar(
                    con,
                    "SELECT COUNT(DISTINCT f.symbol) FROM gold.fact_market_bars f "
                    "LEFT JOIN mdm.banks b ON f.symbol = b.ticker "
                    "WHERE b.ticker IS NULL",
                )
                checks.append(
                    DQCheckItem("gold_market_bars_unmapped_symbols", unmapped_sym == 0, unmapped_sym, "== 0")
                )

            if {"open", "high", "low", "close"}.issubset(cols):
                geom_err = _safe_scalar(
                    con,
                    "SELECT COUNT(*) FROM gold.fact_market_bars "
                    "WHERE high < low OR high < close OR high < open OR low > open OR low > close",
                )
                checks.append(
                    DQCheckItem("gold_candle_geometry_errors", geom_err == 0, geom_err, "== 0")
                )

        # 13. Non-regression check against previous row counts
        if prev_row_counts:
            for fqn, prev_cnt in prev_row_counts.items():
                if fqn not in tables:
                    checks.append(
                        DQCheckItem(f"row_regression_{fqn}", False, "MISSING", f">= {prev_cnt}")
                    )
                    continue
                cur_cnt = _safe_scalar(con, f"SELECT COUNT(*) FROM {fqn}")
                checks.append(
                    DQCheckItem(f"row_regression_{fqn}", cur_cnt >= prev_cnt, cur_cnt, f">= {prev_cnt}")
                )

        # 14. NULL primary key checks for present Gold/MDM tables
        for fqn, pk1, pk2 in DEFAULT_PK_SPECS:
            if fqn not in tables:
                continue
            tcols = {r[0] for r in con.execute(f"DESCRIBE {fqn}").fetchall()}
            if {pk1, pk2}.issubset(tcols):
                null_pk = _safe_scalar(
                    con, f"SELECT COUNT(*) FROM {fqn} WHERE {pk1} IS NULL OR {pk2} IS NULL"
                )
                checks.append(DQCheckItem(f"null_pk_{fqn}", null_pk == 0, null_pk, "== 0"))

        # 15. Optional self-contained BASE TABLE check (or immutable SHA-256 VIEWs in Git-for-Data mode)
        if require_base_tables:
            view_sql_map: dict[str, str] = {}
            if allow_view_catalog:
                view_sql_map = {
                    str(fqn): str(sql)
                    for fqn, sql in con.execute(
                        "SELECT schema_name || '.' || view_name, sql "
                        "FROM duckdb_views() WHERE internal = false"
                    ).fetchall()
                }
            for fqn in require_base_tables:
                ttype = tables.get(fqn, "MISSING")
                if ttype == "BASE TABLE":
                    checks.append(
                        DQCheckItem(f"base_table_{fqn}", True, ttype, "== BASE TABLE")
                    )
                elif allow_view_catalog and ttype == "VIEW":
                    vsql = view_sql_map.get(fqn, "").replace("\\", "/")
                    is_immutable_sha = (
                        ".." not in vsql
                        and len(_IMMUTABLE_SHA_VIEW_RE.findall(vsql)) == 1
                    )
                    checks.append(
                        DQCheckItem(
                            f"base_table_{fqn}",
                            is_immutable_sha,
                            "VIEW(sha256)" if is_immutable_sha else "VIEW(unpinned)",
                            "== BASE TABLE or immutable sha256 VIEW",
                        )
                    )
                else:
                    checks.append(
                        DQCheckItem(
                            f"base_table_{fqn}",
                            False,
                            ttype,
                            "== BASE TABLE or immutable sha256 VIEW" if allow_view_catalog else "== BASE TABLE",
                        )
                    )
    finally:
        con.close()

    all_passed = all(c.passed for c in checks if c.blocking)
    return DQGateReport(passed=all_passed, checks=tuple(checks))
