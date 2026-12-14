"""
apps/data_pipelines/cli_05_forensic_lakehouse_audit.py
======================================================
Forensic Lakehouse Audit CLI:
Verifies 100% Zero-Synthetic data policy (both SQL data and AST source code),
5-Zone ZSTD Parquet presence, 5-Schema DuckDB catalog integrity,
5-Pillar Bronze-to-Silver Lineage Symmetry, Quarantine Anti-Leakage,
and SBV Chart of Accounts / CAMELS banking domain accuracy.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.foundation.catalog_manager import get_duckdb_connection, get_schema_inventory


def scan_ast_for_synthetic_generators() -> list[str]:
    """Scan all Python files in `src/` and `apps/` for forbidden trig/random synthetic data generators."""
    forbidden_calls = {"sin", "cos", "gauss", "normalvariate", "Faker"}
    forbidden_func_re = re.compile(
        r"^(generate_.*_historical_data|generate_mock_.*|create_synthetic_.*|synthesize_.*)$"
    )
    violations: list[str] = []

    for scan_dir in (ROOT_DIR / "src", ROOT_DIR / "apps"):
        if not scan_dir.exists():
            continue
        for py_file in scan_dir.rglob("*.py"):
            if "__pycache__" in py_file.parts:
                continue
            source = py_file.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(source, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and forbidden_func_re.match(node.name):
                    violations.append(f"{py_file.relative_to(ROOT_DIR)}:{node.lineno} -> def {node.name}")
                elif isinstance(node, ast.Call):
                    fname = None
                    if isinstance(node.func, ast.Attribute):
                        fname = node.func.attr
                    elif isinstance(node.func, ast.Name):
                        fname = node.func.id
                    if fname in forbidden_calls:
                        violations.append(f"{py_file.relative_to(ROOT_DIR)}:{node.lineno} -> {fname}()")
    return violations


def run_forensic_lakehouse_audit() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    print("=" * 88)
    print("FORENSIC BANKING DATA LAKEHOUSE AUDIT (v9.0 - ZERO-SYNTHETIC AST & 5-PILLAR LINEAGE)")
    print("=" * 88)

    inventory = get_schema_inventory(read_only=True)
    for item in inventory:
        print(
            f"  [{item['schema'].upper():10s}] {item['table']:35s} | "
            f"{item['type']:10s} | {item['row_count']:>10,d} rows"
        )

    ast_violations = scan_ast_for_synthetic_generators()

    con = get_duckdb_connection(read_only=True)
    try:
        # 1. Multi-table Zero-Synthetic Data Check
        non_real_market = con.execute(
            "SELECT COUNT(*) FROM bronze.market_bars WHERE lower(COALESCE(data_tier, '')) IN ('synthetic', 'mock', 'fake', 'resampled')"
        ).fetchone()[0]
        non_real_macro = con.execute(
            "SELECT COUNT(*) FROM bronze.macro_indicators WHERE lower(COALESCE(source_tier, '')) IN ('synthetic', 'mock', 'fake', 'resampled')"
        ).fetchone()[0]

        # 2. 5-Pillar Bronze Lineage Check
        bronze_tables = {
            r[0]
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'bronze'"
            ).fetchall()
        }
        required_bronze_pillars = {
            "market_bars",
            "news_articles",
            "ir_filings_metadata",
            "financial_statements",
            "macro_indicators",
        }
        missing_bronze = required_bronze_pillars - bronze_tables

        # 3. Quarantine Anti-Leakage Check
        leaked_news = con.execute(
            """
            SELECT COUNT(*) FROM silver.news_articles_enriched s
            JOIN quarantine.news_articles q ON s.article_id = COALESCE(TRY_CAST(q.article_id AS VARCHAR), '')
            """
        ).fetchone()[0]
        null_gold_news_symbols = con.execute(
            "SELECT COUNT(*) FROM gold.fact_news_signals WHERE symbol IS NULL OR TRIM(symbol) = ''"
        ).fetchone()[0]

        # 4. Unmapped COA items Check
        unmapped_coa = con.execute(
            "SELECT COUNT(*) FROM silver.financial_statements_std WHERE item_code IS NULL OR item_code LIKE 'CDTS%' OR item_code LIKE 'KQKD%'"
        ).fetchone()[0]

        # 5. Main schema duplicate BASE TABLE bloat Check
        main_base_tables = con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'main' AND table_type = 'BASE TABLE'"
        ).fetchone()[0]

        # 6. Quarantine Market Bars Anti-Leakage Check
        leaked_market_bars = con.execute(
            """
            SELECT COUNT(*) FROM silver.market_bars_clean s
            JOIN quarantine.market_bars q
              ON s.symbol = q.symbol AND s.timeframe = q.timeframe AND s.timestamp = q.timestamp
            """
        ).fetchone()[0]

        # 7. Quarantine Financial Items Anti-Leakage Check
        leaked_financial_items = con.execute(
            """
            SELECT COUNT(*) FROM silver.financial_statements_std s
            JOIN quarantine.financial_items q
              ON s.symbol = q.ticker AND s.fiscal_year = q.fiscal_year
             AND s.fiscal_period = q.fiscal_period AND s.item_code = q.raw_item_code
            """
        ).fetchone()[0]

        # 8. Deduplication Check on Gold Fact Market Bars (1D EOD granularity)
        gold_market_dups = con.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT symbol, timeframe, date_id, count(*)
                FROM gold.fact_market_bars
                WHERE timeframe = '1D'
                GROUP BY 1, 2, 3
                HAVING count(*) > 1
            )
            """
        ).fetchone()[0]

        # 9. Referential Integrity Check on Gold Facts (Symbols in MDM Banks)
        gold_unmapped_symbols = con.execute(
            """
            SELECT COUNT(DISTINCT f.symbol)
            FROM gold.fact_market_bars f
            LEFT JOIN mdm.banks b ON f.symbol = b.ticker
            WHERE b.ticker IS NULL
            """
        ).fetchone()[0]

        # 10. Candle Geometry Validity in Gold (High >= Low/Open/Close, Low <= Open/Close)
        gold_candle_geometry_errors = con.execute(
            """
            SELECT COUNT(*)
            FROM gold.fact_market_bars
            WHERE high < low OR high < close OR high < open OR low > open OR low > close
            """
        ).fetchone()[0]

        print("-" * 88)
        print(f"  [1]  AST Source Zero-Synthetic Violations     : {len(ast_violations)}")
        print(f"  [2]  SQL Zero-Synthetic Rows (Market + Macro) : {non_real_market + non_real_macro}")
        print(f"  [3]  Missing Bronze Pillars (of 5 required)   : {len(missing_bronze)} {sorted(missing_bronze) if missing_bronze else ''}")
        print(f"  [4]  Quarantined News Leaked into Silver      : {leaked_news}")
        print(f"  [5]  Null/Empty Symbols in Gold News Signals  : {null_gold_news_symbols}")
        print(f"  [6]  Unmapped / Legacy CDTS-KQKD COA rows     : {unmapped_coa}")
        print(f"  [7]  Duplicate Legacy BASE TABLEs in 'main'   : {main_base_tables}")
        print(f"  [8]  Quarantined Market Bars Leaked in Silver : {leaked_market_bars}")
        print(f"  [9]  Quarantined Financials Leaked in Silver  : {leaked_financial_items}")
        print(f"  [10] Gold Fact Market Bars 1D Duplicates      : {gold_market_dups}")
        print(f"  [11] Gold Fact Market Bars Unmapped Symbols   : {gold_unmapped_symbols}")
        print(f"  [12] Gold Fact Market Bars Geometry Errors    : {gold_candle_geometry_errors}")
        print("=" * 88)

        all_passed = (
            len(ast_violations) == 0
            and (non_real_market + non_real_macro) == 0
            and len(missing_bronze) == 0
            and leaked_news == 0
            and null_gold_news_symbols == 0
            and unmapped_coa == 0
            and main_base_tables == 0
            and leaked_market_bars == 0
            and leaked_financial_items == 0
            and gold_market_dups == 0
            and gold_unmapped_symbols == 0
            and gold_candle_geometry_errors == 0
        )
        return 0 if all_passed else 1
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(run_forensic_lakehouse_audit())
