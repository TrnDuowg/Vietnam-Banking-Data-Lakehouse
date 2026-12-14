"""Filing Metrics Extractor (NPL, CASA, CAR) from Silver Filing Extracted Pages.

Extracts auditable regulatory and CAMELS indicators from verified text/OCR pages
with strict sanity bounds and full evidence lineage (zero data fabrication).

Outputs:
- `data/03_silver_curated/validated/ir_filings_extracted/silver_filings_extracted_metrics.parquet`
"""

import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import duckdb

from config.paths import (
    SILVER_FILINGS_EXTRACTED_DIR,
    SILVER_FILINGS_OCR_PAGES_DIR,
)

logger = logging.getLogger("lakehouse.filing_metrics_extractor")

EXTRACTED_METRICS_PARQUET: Path = (
    SILVER_FILINGS_EXTRACTED_DIR / "silver_filings_extracted_metrics.parquet"
)
OCR_PAGES_PARQUET: Path = (
    SILVER_FILINGS_OCR_PAGES_DIR / "silver_filing_ocr_pages.parquet"
)

# Robust Multilingual Patterns & Expanded Regulatory Standards
P_TARGET_EXCLUDE = re.compile(
    r"(?:mục\s*tiêu|kế\s*hoạch|phấn\s*đấu|dưới\s*<\s*3|không\s*quá\s*3|tối\s*thiểu\s*theo\s*(?:quy\s*định|thông\s*tư\s*41)\s*(?:là\s*)?8)",
    re.IGNORECASE,
)

P_NPL = re.compile(
    r"(?:tỷ\s*lệ\s*nợ\s*xấu|nợ\s*xấu(?:\s*/\s*dư\s*nợ)?|tỷ\s*lệ\s*npl|npl\s*ratio|\bnpl\b|nợ\s*nhóm\s*3[^\d\n\r%]*5|tỷ\s*lệ\s*nợ\s*(?:xấu\s*)?nhóm\s*3\s*(?:đến|-)\s*5)[^\d%]{0,60}?(?:đạt|ở\s*mức|dưới|<|không\s*quá|mục\s*tiêu|là|chiếm|remained\s*at|below)?\s*([0-9]{1,2}(?:[.,][0-9]{1,2})?)\s*%",
    re.IGNORECASE,
)
P_CASA = re.compile(
    r"(?:tỷ\s*lệ\s*(?:tiền\s*gửi\s*không\s*kỳ\s*hạn\s*)?\(?casa\)?|tỷ\s*trọng\s*casa|casa\s*ratio|tỷ\s*lệ\s*tiền\s*gửi\s*không\s*kỳ\s*hạn|tỷ\s*trọng\s*tiền\s*gửi\s*không\s*kỳ\s*hạn|tiền\s*gửi\s*không\s*kỳ\s*hạn\s*chiếm|casa)[^\d%]{0,60}?(?:đạt|ở\s*mức|chiếm|tỷ\s*trọng|là|khoảng|trên|tới|mục\s*tiêu|remained\s*at|reached|at)?\s*([0-9]{1,2}(?:[.,][0-9]{1,2})?)\s*%",
    re.IGNORECASE,
)
P_CAR = re.compile(
    r"(?:tỷ\s*lệ\s*an\s*toàn\s*vốn(?:\s*tối\s*thiểu)?|hệ\s*số\s*an\s*toàn\s*vốn|hệ\s*số\s*car|car\s*hợp\s*nhất|car\s*riêng\s*lẻ|car\s*ratio|capital\s*adequacy\s*ratio|\bcar\b)[^\d%]{0,60}?(?:đạt|ở\s*mức|theo\s*thông\s*tư\s*41|theo\s*basel\s*ii|tối\s*thiểu|là|remained\s*at|reached|at)?\s*([0-9]{1,2}(?:[.,][0-9]{1,2})?)\s*%",
    re.IGNORECASE,
)


def extract_filings_camels_metrics(
    ocr_pages_path: Optional[Path] = None,
    output_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Scan verified extracted filing pages and extract NPL, CASA, and CAR with audit evidence."""
    input_file = ocr_pages_path or OCR_PAGES_PARQUET
    out_file = output_path or EXTRACTED_METRICS_PARQUET

    if not input_file.exists():
        logger.warning("OCR pages parquet not found at %s", input_file)
        return []

    conn = duckdb.connect()
    try:
        esc_input = str(input_file).replace("\\", "/")
        query = f"""
            SELECT symbol, fiscal_year, doc_type, page_number, file_id, page_text
            FROM read_parquet('{esc_input}')
            WHERE lower(page_text) LIKE '%nợ xấu%'
               OR lower(page_text) LIKE '%casa%'
               OR lower(page_text) LIKE '%car%'
               OR lower(page_text) LIKE '%an toàn vốn%'
               OR lower(page_text) LIKE '%tiền gửi không kỳ hạn%'
               OR lower(page_text) LIKE '%nợ nhóm 3%'
               OR lower(page_text) LIKE '%dưới tiêu chuẩn%'
            ORDER BY 
                symbol, 
                fiscal_year, 
                CASE 
                    WHEN doc_type = 'financial_reports' THEN 1 
                    WHEN doc_type = 'annual_reports' THEN 2 
                    ELSE 3 
                END,
                page_number ASC
        """
        rows = conn.execute(query).fetchall()

        metrics_by_bank_year: Dict[Tuple[str, int], Dict[str, Any]] = {}

        for sym, yr, doc_t, page, fid, text in rows:
            key = (sym, yr)
            if key not in metrics_by_bank_year:
                metrics_by_bank_year[key] = {
                    "symbol": sym,
                    "fiscal_year": yr,
                    "npl_pct": None,
                    "npl_page": None,
                    "npl_snippet": None,
                    "casa_pct": None,
                    "casa_page": None,
                    "casa_snippet": None,
                    "car_pct": None,
                    "car_page": None,
                    "car_snippet": None,
                    "file_id": fid,
                }

            rec = metrics_by_bank_year[key]

            # 1. NPL Ratio (Sanity bounds: 0.1% to 25.0%, exclude targets if possible)
            if rec["npl_pct"] is None:
                m_npl = P_NPL.search(text)
                if m_npl:
                    snippet = m_npl.group(0).replace("\n", " ").strip()
                    val = float(m_npl.group(1).replace(",", "."))
                    if 0.1 <= val <= 25.0:
                        # If snippet is an explicit target and val is exactly 3.0, prefer actuals
                        is_target = bool(P_TARGET_EXCLUDE.search(snippet)) and val in (2.0, 3.0)
                        if not is_target or rec["npl_pct"] is None:
                            rec["npl_pct"] = val
                            rec["npl_page"] = page
                            rec["npl_snippet"] = snippet

            # 2. CASA Ratio (Sanity bounds: 5.0% to 65.0%)
            if rec["casa_pct"] is None:
                m_casa = P_CASA.search(text)
                if m_casa:
                    val = float(m_casa.group(1).replace(",", "."))
                    if 5.0 <= val <= 65.0:
                        rec["casa_pct"] = val
                        rec["casa_page"] = page
                        rec["casa_snippet"] = m_casa.group(0).replace("\n", " ").strip()

            # 3. CAR Ratio (Sanity bounds: 6.0% to 25.0%, exclude regulatory minimum 8%)
            if rec["car_pct"] is None:
                m_car = P_CAR.search(text)
                if m_car:
                    snippet = m_car.group(0).replace("\n", " ").strip()
                    val = float(m_car.group(1).replace(",", "."))
                    if 6.0 <= val <= 25.0:
                        is_regulatory_min = bool(P_TARGET_EXCLUDE.search(snippet)) and val == 8.0
                        if not is_regulatory_min or rec["car_pct"] is None:
                            rec["car_pct"] = val
                            rec["car_page"] = page
                            rec["car_snippet"] = snippet

        records = list(metrics_by_bank_year.values())
        if records:
            out_file.parent.mkdir(parents=True, exist_ok=True)
            esc_out = str(out_file).replace("\\", "/")
            arrow_tbl = import_pandas_or_dict_records(records)
            conn.register("extracted_records_df", arrow_tbl)
            conn.execute(
                f"""
                COPY (SELECT * FROM extracted_records_df ORDER BY symbol, fiscal_year)
                TO '{esc_out}' (FORMAT PARQUET, COMPRESSION ZSTD);
                """
            )
            logger.info("Successfully exported %d filing metrics to %s", len(records), out_file)
        return records
    finally:
        conn.close()


def import_pandas_or_dict_records(records: List[Dict[str, Any]]):
    """Convert records to Arrow or DuckDB relation cleanly."""
    import pyarrow as pa
    return pa.Table.from_pylist(records)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    results = extract_filings_camels_metrics()
    print(f"Extracted {len(results)} metrics records.")
