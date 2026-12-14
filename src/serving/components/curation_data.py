"""Curation Data Service for Human-in-the-Loop Workflow.

Tuân thủ:
- Data-Intensive Contracts: 100% Parameterized queries.
- Zero-Lock Contention: timeout=60.0 & PRAGMA busy_timeout=60000.
- Decoupled Service: Dùng chung cho Streamlit và FastAPI.
"""

import sqlite3
from datetime import datetime, timezone
import pandas as pd
from typing import Dict, Any, List, Optional

import unicodedata
from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import is_procedural_notice, PROCEDURAL_NOTICE_KEYWORDS

PROC_TEXT_KWS = (
    "thong bao", "tb-hdqt", "tb-hđqt",
    "ve viec to chuc dai hoi", "thu moi hop", "giay moi",
    "ngay dang ky cuoi", "tam hoan", "gia han thoi gian to chuc",
    "chuong trinh cuoc hop", "chuong trinh hop",
    "notice of", "invitation", "postponement", "rescheduling"
)

RES_TEXT_KWS = (
    "nghi quyet dai hoi dong co dong", "nghi quyet dhdcd",
    "quyet nghi dai hoi", "nghi quyet phien hop thuong nien",
    "bien ban hop dai hoi dong co dong",
    "resolution of the general meeting of shareholders",
    "resolution of annual general meeting",
    "agm resolution"
)

MAT_TEXT_KWS = (
    "to trinh", "bao cao cua hoi dong quan tri",
    "bao cao ban kiem soat", "quy che", "dieu le",
    "voting slip", "phieu bieu quyet", "nomination",
    "ung cu vien", "phuong an phan phoi", "proposal",
    "voting ballot", "charter", "internal regulations"
)


def _remove_accents_lower(s: str) -> str:
    """Loại bỏ dấu tiếng Việt và chuyển chữ thường để đối soát text linh hoạt."""
    if not s:
        return ""
    nfkd = unicodedata.normalize("NFKD", s)
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def classify_filing_category(
    file_name: str,
    doc_type: str = "",
    total_pages: int = 0,
    sample_text: str = ""
) -> str:
    """Phân loại tệp 2 cấp (Cấp 1: Text inspection 1-3 trang đầu, Cấp 2: Heuristic tên tệp).
    - 'RESOLUTION': Nghị quyết ĐHĐCĐ thực thụ (ưu tiên gán tay cao nhất)
    - 'PROCEDURAL': Thông báo thủ tục hành chính (link tài liệu, hoãn họp, ngày chốt quyền)
    - 'MATERIALS': Tài liệu họp phụ trợ (tờ trình, quy chế, báo cáo ban kiểm soát)
    - 'OTHER': Khác
    """
    fn_lower = (file_name or "").lower()
    doc_lower = (doc_type or "").lower()

    # 1. CẤP 1: KIỂM ĐỊNH SÂU NỘI DUNG VĂN BẢN (DEEP CONTENT INSPECTION LÊN TỚI 4.000 KÝ TỰ)
    if sample_text:
        text_norm = _remove_accents_lower(sample_text[:4000])

        # Loại trừ nếu là Nghị quyết HĐQT (BOD)
        is_bod = "bod_resolution" in doc_lower or "nghi quyet cua hoi dong quan tri" in text_norm or "nghi quyet hdqt" in text_norm
        if not is_bod:
            if any(kw in text_norm for kw in RES_TEXT_KWS):
                return "RESOLUTION"

        if any(kw in text_norm for kw in PROC_TEXT_KWS):
            return "PROCEDURAL"
        if any(kw in text_norm for kw in MAT_TEXT_KWS):
            return "MATERIALS"

    # 2. CẤP 2: HEURISTICS DỰA TRÊN TÊN TỆP VÀ SỐ TRANG
    if is_procedural_notice(file_name, total_pages):
        return "PROCEDURAL"

    # Chặn BOD_RESOLUTION không gán nhầm sang RESOLUTION của ĐHĐCĐ
    if "bod_resolution" in doc_lower or any(kw in fn_lower for kw in ("nghi-quyet-h-qt", "nghi-quyet-hdqt", "nq-hdqt", "nq_hdqt")):
        return "OTHER"

    if any(kw in fn_lower for kw in (
        "nghi-quyet-ai-hoi", "nghi-quyet-dhdcd", "nq-dhdcd", "nqdhdcd", "nq_dhdcd",
        "nghi_quyet_dhdcd", "nghi-quyet-dai-hoi", "nghi-quyet-va-bien-ban",
        "h-c-thuon", "nghi-quyet-h-c", "nq-h-c", "d-h-c-d"
    )):
        return "RESOLUTION"
    if any(kw in fn_lower for kw in ("tai-lieu", "to-trinh", "quy-che", "bao-cao", "dieu-le", "phuong-an")):
        return "MATERIALS"
    if "AGM" in (doc_type or "").upper():
        return "MATERIALS"
    return "OTHER"


def batch_approve_procedural_notices(db_path: str, operator_name: str = "analyst") -> int:
    """Duyệt hàng loạt các thông báo thủ tục hành chính chuyển sang AUTO_VERIFIED.
    Chỉ duyệt các tệp chưa từng bị gán tay (is_manually_overridden = 0) và thuộc diện filing_category = 'PROCEDURAL'.
    """
    conn = sqlite3.connect(db_path, timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout = 60000;")
    cur = conn.cursor()

    approved_count = 0
    now_iso = datetime.now(timezone.utc).isoformat()
    note_msg = f"Batch approved by {operator_name}: Thông báo thủ tục hành chính không chứa chỉ tiêu kinh doanh"

    try:
        cur.execute("""
            UPDATE silver_filing_summary
            SET verification_status = 'AUTO_VERIFIED',
                flag_reasons = NULL,
                manual_notes = ?,
                updated_at = ?
            WHERE verification_status = 'NEEDS_REVIEW'
              AND is_manually_overridden = 0
              AND filing_category = 'PROCEDURAL'
        """, (note_msg, now_iso))
        approved_count = cur.rowcount
        conn.commit()
    finally:
        conn.close()

    return approved_count


def load_curation_queue_stats(db_path: str) -> Dict[str, int]:
    """Thống kê tổng số lượng hồ sơ theo từng trạng thái thẩm định."""
    conn = sqlite3.connect(db_path, timeout=60.0)
    conn.execute("PRAGMA busy_timeout = 60000;")
    cur = conn.cursor()

    stats = {
        "total": 0,
        "AUTO_VERIFIED": 0,
        "NEEDS_REVIEW": 0,
        "MANUALLY_OVERRIDDEN": 0,
        "REJECTED": 0
    }

    try:
        cur.execute("SELECT count(*) FROM silver_filing_summary")
        row = cur.fetchone()
        stats["total"] = row[0] if row else 0

        cur.execute("""
            SELECT COALESCE(verification_status, 'AUTO_VERIFIED'), count(*)
            FROM silver_filing_summary
            GROUP BY verification_status
        """)
        for status, cnt in cur.fetchall():
            if status in stats:
                stats[status] = cnt
            else:
                stats[status] = cnt
    finally:
        conn.close()

    return stats


def count_curation_queue(
    db_path: str,
    status: Optional[str] = None,
    symbol: Optional[str] = None,
    category: Optional[str] = None
) -> int:
    """Đếm tổng số bản ghi khớp bộ lọc để phục vụ phân trang trên UI."""
    conn = sqlite3.connect(db_path, timeout=60.0)
    conn.execute("PRAGMA busy_timeout = 60000;")
    cur = conn.cursor()

    conditions = []
    params: List[Any] = []

    if status and status != "TẤT CẢ":
        conditions.append("verification_status = ?")
        params.append(status)

    if symbol and symbol != "TẤT CẢ":
        conditions.append("symbol = ?")
        params.append(symbol.strip().upper())

    if category and category != "TẤT CẢ":
        conditions.append("filing_category = ?")
        params.append(category)

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    cur.execute(f"SELECT COUNT(*) FROM silver_filing_summary {where_clause}", params)
    cnt = cur.fetchone()[0]
    conn.close()
    return cnt


def load_curation_queue(
    db_path: str,
    status: Optional[str] = None,
    symbol: Optional[str] = None,
    category: Optional[str] = None,
    limit: Optional[int] = 300,
    offset: int = 0
) -> pd.DataFrame:
    """Truy vấn danh sách hồ sơ trong hàng đợi hậu kiểm kèm bộ lọc trực tiếp trên SQL Index."""
    conn = sqlite3.connect(db_path, timeout=60.0)
    conn.execute("PRAGMA busy_timeout = 60000;")

    conditions = []
    params: List[Any] = []

    if status and status != "TẤT CẢ":
        conditions.append("verification_status = ?")
        params.append(status)

    if symbol and symbol != "TẤT CẢ":
        conditions.append("symbol = ?")
        params.append(symbol.strip().upper())

    if category and category != "TẤT CẢ":
        conditions.append("filing_category = ?")
        params.append(category)

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    query = f"""
        SELECT file_id, symbol, fiscal_year, doc_type, file_name, file_path,
               auditor_name, audit_opinion_type,
               profit_before_tax_target, profit_after_tax_target,
               dividend_cash_rate, dividend_stock_rate,
               raw_profit_before_tax_target, raw_dividend_cash_rate,
               verification_status, flag_reasons, is_manually_overridden,
               evidence_page_ref, manual_notes, overridden_at, overridden_by,
               total_pages, pages_processed, execution_duration_sec, updated_at,
               COALESCE(filing_category, 'OTHER') AS category
        FROM silver_filing_summary
        {where_clause}
        ORDER BY 
            CASE 
                WHEN verification_status = 'NEEDS_REVIEW' THEN 1
                WHEN verification_status = 'MANUALLY_OVERRIDDEN' THEN 2
                ELSE 3 
            END,
            fiscal_year DESC, symbol ASC
    """
    if limit is not None and limit > 0:
        query += " LIMIT ? OFFSET ?"
        params.extend([limit, offset])

    try:
        df = pd.read_sql_query(query, conn, params=params)
    finally:
        conn.close()

    return df


def load_filing_pages_text(db_path: str, file_id: str) -> List[Dict[str, Any]]:
    """Nạp chi tiết từng trang nội dung đã trích xuất/OCR của tệp PDF."""
    conn = sqlite3.connect(db_path, timeout=60.0)
    conn.execute("PRAGMA busy_timeout = 60000;")
    cur = conn.cursor()

    try:
        cur.execute("""
            SELECT page_number, extraction_mode, page_text, char_count,
                   ocr_confidence_avg, processing_time_ms
            FROM silver_filing_extracted_content
            WHERE file_id = ?
            ORDER BY page_number ASC
        """, (file_id,))
        rows = cur.fetchall()
        pages = [
            {
                "page_number": r[0],
                "extraction_mode": r[1],
                "page_text": r[2] or "",
                "char_count": r[3],
                "ocr_confidence_avg": r[4],
                "processing_time_ms": r[5]
            }
            for r in rows
        ]
    finally:
        conn.close()

    return pages
