"""
src/foundation/database_documentation.py
========================================
Living Database Documentation & DuckDB SQL Comment Injector.
Automates:
1. Injecting `COMMENT ON TABLE` and `COMMENT ON COLUMN` directly into `banking_lakehouse.duckdb`.
2. Generating Markdown & HTML Living Data Catalog documentation at `docs/LAKEHOUSE_DATA_CATALOG.md`.
"""
from __future__ import annotations

import datetime
import sys
from pathlib import Path
from typing import Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import duckdb
import pyarrow.parquet as pq

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    META_DATA_DICTIONARY_PARQUET,
    PROJECT_ROOT,
    WORKSPACE_ROOT,
)


def inject_duckdb_sql_comments(db_path: Optional[Path] = None) -> int:
    """Inject COMMENT ON COLUMN statements into DuckDB from meta_data_dictionary."""
    if not META_DATA_DICTIONARY_PARQUET.exists():
        print(f"Notice: {META_DATA_DICTIONARY_PARQUET} does not exist.")
        return 0

    target_db = str(db_path or DUCKDB_LAKEHOUSE_PATH)
    con = duckdb.connect(target_db, read_only=False)
    injected_count = 0
    try:
        dict_rows = con.execute(f"""
            SELECT table_schema, table_name, column_name, business_description_vi
            FROM read_parquet('{META_DATA_DICTIONARY_PARQUET.as_posix()}')
            WHERE table_schema IN ('mdm', 'bronze', 'silver', 'quarantine', 'gold');
        """).fetchall()

        for schema_name, tbl_name, col_name, desc in dict_rows:
            if not desc:
                continue
            clean_desc = desc.replace("'", "''")
            try:
                con.execute(f"""
                    COMMENT ON COLUMN {schema_name}.{tbl_name}.{col_name} IS '{clean_desc}';
                """)
                injected_count += 1
            except Exception:
                # Column or table view might not be materialized in this specific session
                pass
    finally:
        con.close()

    print(f"Injected {injected_count} SQL comments into {target_db}")
    return injected_count


def generate_living_markdown_documentation(output_path: Optional[Path] = None) -> Path:
    """Generate comprehensive living documentation Markdown for the entire Lakehouse."""
    out_file = output_path or (WORKSPACE_ROOT / "dac-ta-ky-thuat" / "SPEC_12_LAKEHOUSE_DATA_CATALOG_AND_GOVERNANCE_SPEC.md")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    if not META_DATA_DICTIONARY_PARQUET.exists():
        raise FileNotFoundError(f"{META_DATA_DICTIONARY_PARQUET} is required to generate documentation.")

    tbl = pq.read_table(str(META_DATA_DICTIONARY_PARQUET))
    df = tbl.to_pandas()

    lines = [
        "# SỔ TAY TỪ ĐIỂN DỮ LIỆU SỐNG (LIVING LAKEHOUSE DATA CATALOG)",
        "",
        f"> **Thời điểm xuất bản tự động:** {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%SZ')}",
        "> **Tiêu chuẩn:** Level 4 Enterprise Banking Data Governance (`SPEC-GOV-2026-LAKEHOUSE`)",
        "",
        "## Mục Lục Các Phân Lớp Dữ Liệu",
        "- [1. Master Data Management (`mdm`)](#1-master-data-management-mdm)",
        "- [2. Tầng Bronze Thô (`bronze`)](#2-tầng-bronze-thô-bronze)",
        "- [3. Tầng Silver Chuẩn Hóa (`silver`)](#3-tầng-silver-chuẩn-hóa-silver)",
        "- [4. Vùng Cách Ly Lỗi (`quarantine`)](#4-vùng-cách-ly-lỗi-quarantine)",
        "- [5. Tầng Gold Phân Tích & CAMELS Marts (`gold`)](#5-tầng-gold-phân-tích--camels-marts-gold)",
        "",
        "---",
    ]

    tier_titles = {
        "mdm": "1. Master Data Management (`mdm`)",
        "bronze": "2. Tầng Bronze Thô (`bronze`)",
        "silver": "3. Tầng Silver Chuẩn Hóa (`silver`)",
        "quarantine": "4. Vùng Cách Ly Lỗi (`quarantine`)",
        "gold": "5. Tầng Gold Phân Tích & CAMELS Marts (`gold`)",
    }

    for tier_code in ("mdm", "bronze", "silver", "quarantine", "gold"):
        tier_df = df[df["table_schema"] == tier_code]
        if tier_df.empty:
            continue

        lines.append(f"## {tier_titles.get(tier_code, tier_code.upper())}")
        lines.append("")

        tables = tier_df["table_name"].unique()
        for tbl_name in sorted(tables):
            sub_df = tier_df[tier_df["table_name"] == tbl_name]
            lines.append(f"### Bảng `{tier_code}.{tbl_name}`")
            lines.append(f"- **Tổng số cột:** {len(sub_df)}")
            lines.append("")
            lines.append("| Cột | Kiểu Dữ Liệu | Nullable | Tên Nghiệp Vụ | Đơn Vị | Phân Loại | Mô Tả & Công Thức |")
            lines.append("|---|---|:---:|---|---|:---:|---|")

            for _, row in sub_df.iterrows():
                formula_str = f"<br>*Công thức:* `{row['calculation_formula']}`" if row["calculation_formula"] and "Direct" not in row["calculation_formula"] else ""
                lines.append(
                    f"| `{row['column_name']}` | `{row['data_type']}` | {'Có' if row['is_nullable'] else 'Không'} | "
                    f"{row['business_name_vi']} | `{row['unit_of_measure']}` | `{row['classification']}` | "
                    f"{row['business_description_vi']}{formula_str} |"
                )
            lines.append("")

    with open(out_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Generated Living Documentation at {out_file}")
    return out_file


if __name__ == "__main__":
    generate_living_markdown_documentation()
    inject_duckdb_sql_comments()
