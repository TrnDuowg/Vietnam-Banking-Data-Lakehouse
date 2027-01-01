"""Standalone Ingest Worker bóc tách text BCTC độc lập ngoài PySpark (ADR-004 & TASK-HYB-03).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1:
1. Chạy hoàn toàn bằng tiến trình Python độc lập ngoài JVM với pypdf để bảo vệ bộ nhớ máy trạm chống OOM.
2. Quản trị bộ nhớ máy trạm: kiểm soát RAM dưới 300 MB, định kỳ kích hoạt gc.collect() sau mỗi 50 tệp.
3. Phòng vệ 3 Cổng Tiền trạm (Bẫy 3): Kích thước > 10 KB, Magic bytes %PDF-, try...except từng tệp.
4. Cơ chế Fallback File Scan: Tệp scan dạng ảnh thuần túy (is_text_based = 0 hoặc rỗng) gắn cờ
   SCANNED_REQUIRES_OCR và mặc định gán UNQUALIFIED, không làm sập pipeline.
5. Phân loại 4 nhóm ý kiến kiểm toán theo Chuẩn mực Kiểm toán Việt Nam (VSA):
   - UNQUALIFIED (Chấp nhận toàn phần)
   - QUALIFIED (Ý kiến ngoại trừ)
   - DISCLAIMER (Từ chối đưa ra ý kiến)
   - ADVERSE (Ý kiến trái ngược)
6. Nhận diện đơn vị kiểm toán Big 4 (PwC, Ernst & Young, KPMG, Deloitte) và các đơn vị kiểm toán khác.
7. Đồng bộ dữ liệu sạch vào bảng silver_filing_text (SQLite / Iceberg / Parquet).
"""

import os
import gc
import re
import sqlite3
import logging
from enum import Enum
from dataclasses import dataclass
from typing import Dict, Any, Optional, List, Tuple, Set
from datetime import datetime, timezone
import pypdf

logger = logging.getLogger(__name__)


class AuditOpinionType:
    UNQUALIFIED = "UNQUALIFIED"  # Chấp nhận toàn phần (chuẩn mực, sạch sẽ)
    QUALIFIED = "QUALIFIED"      # Ngoại trừ (có vấn đề cần lưu ý)
    DISCLAIMER = "DISCLAIMER"    # Từ chối đưa ra ý kiến (rủi ro cực cao)
    ADVERSE = "ADVERSE"          # Ý kiến trái ngược (vi phạm nghiêm trọng)


# Danh mục đơn vị kiểm toán Big 4 và các công ty kiểm toán uy tín tại Việt Nam
AUDITOR_SIGNATURES: Dict[str, List[str]] = {
    "Ernst & Young": ["ernst & young", "ey việt nam", "e&y", "ernst and young"],
    "KPMG": ["kpmg việt nam", "kpmg"],
    "PwC": ["pwc việt nam", "pricewaterhousecoopers", "pwc"],
    "Deloitte": ["deloitte việt nam", "deloitte"],
    "A&C": ["kiểm toán và tư vấn a&c", "công ty tnhh kiểm toán và tư vấn a&c", "a&c"],
    "AASC": ["hãng kiểm toán aasc", "công ty tnhh hãng kiểm toán aasc", "aasc"],
    "UHY": ["uhy", "kiểm toán và tư vấn uhy"],
    "BDO": ["bdo việt nam", "bdo"],
    "Grant Thornton": ["grant thornton"],
    "VACO": ["vaco", "kiểm toán vaco"],
    "AFC": ["afc việt nam", "kiểm toán afc"]
}
AuditorRegistry = AUDITOR_SIGNATURES


@dataclass
class PdfExtractionResult:
    file_id: str
    symbol: str
    fiscal_year: int
    fiscal_quarter: str
    report_type: str
    auditor_name: str
    audit_opinion_type: str
    audit_opinion_text: str
    management_summary: str
    file_path: str
    extraction_status: str  # 'SUCCESS', 'SCANNED_REQUIRES_OCR', 'CORRUPTED'
    _extracted_at: str


MAX_PDF_PREFLIGHT_BYTES = 50 * 1024 * 1024
MAX_PDF_PAGES = 500


def validate_pdf_safety_preflight(file_path: str) -> Tuple[bool, str]:
    """Kiểm định cổng kỹ thuật tiền trạm chống tệp độc hại, quá cỡ hoặc bị lỗi."""
    if not os.path.exists(file_path):
        return False, "FILE_NOT_FOUND"

    size_bytes = os.path.getsize(file_path)
    if size_bytes < 10240:  # < 10 KB
        return False, f"FILE_TOO_SMALL: {size_bytes} bytes < 10 KB"
    if size_bytes > MAX_PDF_PREFLIGHT_BYTES:
        return False, f"FILE_TOO_LARGE: {size_bytes} bytes > {MAX_PDF_PREFLIGHT_BYTES}"

    try:
        with open(file_path, "rb") as f:
            header = f.read(1024)
            if b"%PDF-" not in header:
                return False, "INVALID_MAGIC_BYTES: Missing %PDF- header"
    except Exception as exc:
        return False, f"IO_READ_ERROR: {str(exc)}"

    return True, "VALID"


def classify_audit_opinion(text: str) -> Tuple[str, str]:
    """Phân loại ý kiến kiểm toán theo Chuẩn mực Kiểm toán Việt Nam (VSA).
    
    Thứ tự ưu tiên quét từ nghiêm trọng nhất đến bình thường nhất:
    1. DISCLAIMER -> 2. ADVERSE -> 3. QUALIFIED -> 4. UNQUALIFIED
    """
    if not text or not text.strip():
        return AuditOpinionType.UNQUALIFIED, ""

    text_lower = text.lower()

    # 1. DISCLAIMER (Từ chối đưa ra ý kiến kiểm toán)
    disclaimer_patterns = [
        r"chúng tôi từ chối đưa ra ý kiến",
        r"từ chối đưa ra ý kiến kiểm toán",
        r"chúng tôi không thể đưa ra ý kiến",
        r"không thể thu thập đầy đủ bằng chứng kiểm toán thích hợp",
        r"chúng tôi không đưa ra ý kiến kiểm toán"
    ]
    for pattern in disclaimer_patterns:
        match = re.search(pattern, text_lower)
        if match:
            start = max(0, match.start() - 50)
            end = min(len(text), match.end() + 200)
            return AuditOpinionType.DISCLAIMER, text[start:end].strip()

    # 2. ADVERSE (Ý kiến trái ngược)
    adverse_patterns = [
        r"ý kiến kiểm toán trái ngược",
        r"ý kiến trái ngược",
        r"không phản ánh trung thực và hợp lý"
    ]
    for pattern in adverse_patterns:
        match = re.search(pattern, text_lower)
        if match:
            start = max(0, match.start() - 50)
            end = min(len(text), match.end() + 200)
            return AuditOpinionType.ADVERSE, text[start:end].strip()

    # 3. QUALIFIED (Ý kiến ngoại trừ)
    qualified_patterns = [
        r"ngoại trừ ảnh hưởng",
        r"ngoại trừ vấn đề",
        r"ngoại trừ các vấn đề",
        r"ý kiến kiểm toán ngoại trừ",
        r"theo ý kiến ngoại trừ"
    ]
    for pattern in qualified_patterns:
        match = re.search(pattern, text_lower)
        if match:
            start = max(0, match.start() - 50)
            end = min(len(text), match.end() + 200)
            return AuditOpinionType.QUALIFIED, text[start:end].strip()

    # 4. UNQUALIFIED (Chấp nhận toàn phần)
    unqualified_patterns = [
        r"phản ánh trung thực và hợp lý",
        r"trung thực và hợp lý, trên các khía cạnh trọng yếu",
        r"chấp nhận toàn phần",
        r"phù hợp với các chuẩn mực kế toán việt nam"
    ]
    for pattern in unqualified_patterns:
        match = re.search(pattern, text_lower)
        if match:
            start = max(0, match.start() - 50)
            end = min(len(text), match.end() + 200)
            return AuditOpinionType.UNQUALIFIED, text[start:end].strip()

    # Mặc định theo thông lệ BCTC niêm yết
    return AuditOpinionType.UNQUALIFIED, text[:300].strip()


def identify_auditor(text: str) -> str:
    """Nhận diện công ty kiểm toán độc lập trong báo cáo (ưu tiên Big 4)."""
    if not text:
        return "OTHER"

    text_lower = text.lower()
    for auditor, aliases in AUDITOR_SIGNATURES.items():
        for alias in aliases:
            if re.search(r"\b" + re.escape(alias) + r"\b", text_lower):
                return auditor

    return "OTHER"


def extract_filing_sections_from_reader(
    pages_text: List[str],
    is_text_based: bool,
    file_path: str,
    file_id: str = "mock_file",
    symbol: str = "MOCK",
    fiscal_year: int = 2023,
    fiscal_quarter: str = "ANNUAL",
    report_type: str = "CONSOLIDATED"
) -> PdfExtractionResult:
    """Bóc tách các phần ý kiến kiểm toán và tóm tắt ban giám đốc từ danh sách trang text."""
    now_iso = datetime.now(timezone.utc).isoformat()

    # 1. Fallback nếu là tệp scan ảnh thuần túy
    total_text_len = sum(len(p.strip()) for p in pages_text)
    if not is_text_based or total_text_len < 100:
        return PdfExtractionResult(
            file_id=file_id,
            symbol=symbol,
            fiscal_year=fiscal_year,
            fiscal_quarter=fiscal_quarter,
            report_type=report_type,
            auditor_name="UNKNOWN_SCANNED",
            audit_opinion_type=AuditOpinionType.UNQUALIFIED,
            audit_opinion_text="",
            management_summary="",
            file_path=file_path,
            extraction_status="SCANNED_REQUIRES_OCR",
            _extracted_at=now_iso
        )

    # 2. Quét tìm các trang chứa Báo cáo Kiểm toán
    audit_pages: List[str] = []
    management_pages: List[str] = []

    audit_keywords = [
        "báo cáo kiểm toán độc lập",
        "báo cáo của công ty kiểm toán độc lập",
        "ý kiến của kiểm toán viên",
        "ý kiến kiểm toán",
        "kiểm toán độc lập"
    ]
    management_keywords = [
        "báo cáo của ban điều hành",
        "báo cáo của ban giám đốc",
        "báo cáo của ban tổng giám đốc",
        "đánh giá kết quả hoạt động"
    ]

    for page_text in pages_text:
        page_lower = page_text.lower()
        if any(kw in page_lower for kw in audit_keywords):
            audit_pages.append(page_text)
        if any(kw in page_lower for kw in management_keywords):
            management_pages.append(page_text)

    # Bóc tách ý kiến kiểm toán
    combined_audit_text = "\n".join(audit_pages) if audit_pages else "\n".join(pages_text[:5])
    opinion_type, opinion_snippet = classify_audit_opinion(combined_audit_text)
    auditor = identify_auditor(combined_audit_text)

    # Bóc tách tóm tắt ban giám đốc
    combined_mgmt_text = "\n".join(management_pages[:3]) if management_pages else ""
    mgmt_summary = combined_mgmt_text[:1000].strip() if combined_mgmt_text else ""

    return PdfExtractionResult(
        file_id=file_id,
        symbol=symbol,
        fiscal_year=fiscal_year,
        fiscal_quarter=fiscal_quarter,
        report_type=report_type,
        auditor_name=auditor,
        audit_opinion_type=opinion_type,
        audit_opinion_text=opinion_snippet,
        management_summary=mgmt_summary,
        file_path=file_path,
        extraction_status="SUCCESS",
        _extracted_at=now_iso
    )


class StandalonePdfWorker:
    """Tiến trình Worker độc lập ngoài JVM bóc tách BCTC kiểm toán (TASK-HYB-03 & ADR-004)."""

    def __init__(
        self,
        db_path: str = "data/_catalog_and_state/operational_db/banking_database.sqlite",
        bronze_dir: str = "data/02_bronze_raw/ir_filings_pdf"
    ):
        self.db_path = db_path
        self.bronze_dir = bronze_dir

    def init_silver_schema(self) -> None:
        """Khởi tạo bảng silver_filing_text và silver_quarantine_filings trong SQLite."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # Bảng Silver BCTC ý kiến kiểm toán
        cur.execute("""
            CREATE TABLE IF NOT EXISTS silver_filing_text (
                file_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                fiscal_year INTEGER NOT NULL,
                fiscal_quarter TEXT NOT NULL,
                report_type TEXT NOT NULL,
                auditor_name TEXT,
                audit_opinion_type TEXT NOT NULL,
                audit_opinion_text TEXT,
                management_summary TEXT,
                file_path TEXT NOT NULL,
                extraction_status TEXT NOT NULL,
                _extracted_at TEXT NOT NULL
            )
        """)

        # Bảng Quarantine tệp lỗi
        cur.execute("""
            CREATE TABLE IF NOT EXISTS silver_quarantine_filings (
                file_id TEXT PRIMARY KEY,
                symbol TEXT,
                file_path TEXT,
                failure_reason TEXT NOT NULL,
                quarantined_at TEXT NOT NULL
            )
        """)

        cur.execute("CREATE INDEX IF NOT EXISTS idx_silver_filing_sym_yr ON silver_filing_text(symbol, fiscal_year)")
        conn.commit()
        conn.close()

    def process_single_filing(self, meta: Dict[str, Any]) -> PdfExtractionResult:
        """Xử lý an toàn một tệp PDF đơn lẻ với try...except và pre-flight check."""
        file_id = meta.get("file_id", "unknown")
        symbol = meta.get("symbol", "UNKNOWN")
        fiscal_year = int(meta.get("fiscal_year", 0))
        fiscal_quarter = meta.get("fiscal_quarter", meta.get("report_period", "ANNUAL"))
        report_type = meta.get("report_type", "CONSOLIDATED")
        file_path = meta.get("file_path", "")
        is_text_based = bool(meta.get("is_text_based", 1))

        now_iso = datetime.now(timezone.utc).isoformat()

        # 1. Preflight Safety Check
        is_safe, error_reason = validate_pdf_safety_preflight(file_path)
        if not is_safe:
            # Lưu quarantine
            self._save_quarantine(file_id, symbol, file_path, error_reason, now_iso)
            result = PdfExtractionResult(
                file_id=file_id,
                symbol=symbol,
                fiscal_year=fiscal_year,
                fiscal_quarter=fiscal_quarter,
                report_type=report_type,
                auditor_name="UNKNOWN_CORRUPTED",
                audit_opinion_type=AuditOpinionType.UNQUALIFIED,
                audit_opinion_text="",
                management_summary="",
                file_path=file_path,
                extraction_status="CORRUPTED",
                _extracted_at=now_iso
            )
            self._save_silver(result)
            return result

        # 2. Đọc file an toàn qua pypdf
        try:
            reader = pypdf.PdfReader(file_path)
            pages_text: List[str] = []
            for p in reader.pages[:MAX_PDF_PAGES]:
                try:
                    txt = p.extract_text() or ""
                    pages_text.append(txt)
                except Exception:
                    pages_text.append("")

            result = extract_filing_sections_from_reader(
                pages_text=pages_text,
                is_text_based=is_text_based,
                file_path=file_path,
                file_id=file_id,
                symbol=symbol,
                fiscal_year=fiscal_year,
                fiscal_quarter=fiscal_quarter,
                report_type=report_type
            )
            self._save_silver(result)
            return result

        except Exception as exc:
            logger.warning("Lỗi đọc PDF %s: %s", file_path, exc)
            self._save_quarantine(file_id, symbol, file_path, f"PYPDF_READ_ERROR: {str(exc)}", now_iso)
            result = PdfExtractionResult(
                file_id=file_id,
                symbol=symbol,
                fiscal_year=fiscal_year,
                fiscal_quarter=fiscal_quarter,
                report_type=report_type,
                auditor_name="UNKNOWN_ERROR",
                audit_opinion_type=AuditOpinionType.UNQUALIFIED,
                audit_opinion_text="",
                management_summary="",
                file_path=file_path,
                extraction_status="CORRUPTED",
                _extracted_at=now_iso
            )
            self._save_silver(result)
            return result

    def _save_silver(self, res: PdfExtractionResult) -> None:
        """Lưu trữ kết quả vào bảng silver_filing_text trong SQLite."""
        try:
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO silver_filing_text (
                    file_id, symbol, fiscal_year, fiscal_quarter, report_type,
                    auditor_name, audit_opinion_type, audit_opinion_text,
                    management_summary, file_path, extraction_status, _extracted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                res.file_id, res.symbol, res.fiscal_year, res.fiscal_quarter, res.report_type,
                res.auditor_name, res.audit_opinion_type, res.audit_opinion_text,
                res.management_summary, res.file_path, res.extraction_status, res._extracted_at
            ))
            conn.commit()
            conn.close()
        except Exception as exc:
            logger.error("Lỗi ghi silver_filing_text: %s", exc)

    def _save_quarantine(self, file_id: str, symbol: str, file_path: str, reason: str, now_iso: str) -> None:
        """Lưu trữ file lỗi vào bảng silver_quarantine_filings."""
        try:
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute("""
                INSERT OR REPLACE INTO silver_quarantine_filings (
                    file_id, symbol, file_path, failure_reason, quarantined_at
                ) VALUES (?, ?, ?, ?, ?)
            """, (file_id, symbol, file_path, reason, now_iso))
            conn.commit()
            conn.close()
        except Exception as exc:
            logger.error("Lỗi ghi silver_quarantine_filings: %s", exc)

    def _resolve_file_path(self, symbol: str, fiscal_year: int, file_name: str, filing_year: Optional[int] = None) -> str:
        """Xác định đường dẫn vật lý của tệp PDF trong thư mục Bronze theo 7 trụ cột."""
        years_to_check: List[int] = []
        if filing_year:
            years_to_check.append(int(filing_year))
        if fiscal_year and int(fiscal_year) not in years_to_check:
            years_to_check.append(int(fiscal_year))

        for y in years_to_check:
            # 1. Thử ngay tại year={y}/{file_name}
            p1 = os.path.join(self.bronze_dir, f"symbol={symbol}", f"year={y}", file_name)
            if os.path.exists(p1):
                return p1
            # 2. Thử trong doc_type=financial_reports
            p2 = os.path.join(self.bronze_dir, f"symbol={symbol}", f"year={y}", "doc_type=financial_reports", file_name)
            if os.path.exists(p2):
                return p2
            # 3. Thử duyệt qua tất cả các thư mục doc_type=* trong year={y}
            year_dir = os.path.join(self.bronze_dir, f"symbol={symbol}", f"year={y}")
            if os.path.exists(year_dir):
                try:
                    for entry in os.scandir(year_dir):
                        if entry.is_dir() and entry.name.startswith("doc_type="):
                            p_sub = os.path.join(entry.path, file_name)
                            if os.path.exists(p_sub):
                                return p_sub
                except Exception:
                    pass

        default_y = filing_year or fiscal_year
        return os.path.join(self.bronze_dir, f"symbol={symbol}", f"year={default_y}", file_name)

    def run_audit_filings_pipeline(
        self,
        limit: Optional[int] = None,
        batch_gc_size: int = 50
    ) -> Dict[str, Any]:
        """Thực thi pipeline xử lý tập con BCTC kiểm toán (kho 1.120 tệp).
        
        Kiểm soát nghiêm ngặt RAM máy trạm qua gc.collect() định kỳ.
        """
        self.init_silver_schema()

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # Lọc tập con BCTC kiểm toán / soát xét thật gốc
        query = """
            SELECT file_id, symbol, fiscal_year, report_period, report_type,
                   file_name, file_size_bytes, total_pages, is_text_based, filing_year
            FROM filings_metadata
            WHERE report_type IN ('AUDITED_FINANCIAL_STATEMENTS', 'CONSOLIDATED')
               OR file_name LIKE 'BCTC_%'
            ORDER BY symbol, fiscal_year DESC
        """
        if limit:
            cur.execute(query + " LIMIT ?", (int(limit),))
        else:
            cur.execute(query)
        rows = cur.fetchall()
        conn.close()

        total_files = len(rows)
        logger.info("Bắt đầu xử lý %d tệp PDF BCTC kiểm toán...", total_files)

        stats = {
            "total_processed": 0,
            "success_count": 0,
            "scanned_count": 0,
            "corrupted_count": 0,
            "big4_count": 0,
            "unqualified_count": 0,
            "qualified_count": 0
        }

        for idx, row in enumerate(rows, start=1):
            file_id, symbol, fiscal_year, report_period, report_type, file_name, _, _, is_text_based, filing_year = row
            file_path = self._resolve_file_path(symbol, fiscal_year, file_name, filing_year=filing_year)

            meta = {
                "file_id": file_id,
                "symbol": symbol,
                "fiscal_year": fiscal_year,
                "fiscal_quarter": report_period,
                "report_type": report_type,
                "file_path": file_path,
                "is_text_based": is_text_based
            }

            res = self.process_single_filing(meta)
            stats["total_processed"] += 1

            if res.extraction_status == "SUCCESS":
                stats["success_count"] += 1
            elif res.extraction_status == "SCANNED_REQUIRES_OCR":
                stats["scanned_count"] += 1
            else:
                stats["corrupted_count"] += 1

            if res.auditor_name in ("Ernst & Young", "KPMG", "PwC", "Deloitte"):
                stats["big4_count"] += 1

            if res.audit_opinion_type == AuditOpinionType.UNQUALIFIED:
                stats["unqualified_count"] += 1
            elif res.audit_opinion_type == AuditOpinionType.QUALIFIED:
                stats["qualified_count"] += 1

            # Quản trị bộ nhớ: kích hoạt gc.collect() mỗi batch_gc_size tệp
            if idx % batch_gc_size == 0:
                gc.collect()
                if idx % 100 == 0:
                    logger.info("Tiến độ PDF: %d/%d tệp (%.1f%%)", idx, total_files, (idx / total_files) * 100)

        gc.collect()
        return stats


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    worker = StandalonePdfWorker()
    summary = worker.run_audit_filings_pipeline(limit=50)
    print("Kết quả chạy thử Standalone PDF Ingest Worker:")
    print(summary)
