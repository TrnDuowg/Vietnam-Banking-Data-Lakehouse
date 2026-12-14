"""Bộ điều phối Pipeline bóc tách PDF filings chạy xuyên đêm (TASK-OVERNIGHT-PDF).

Tuân thủ nghiêm ngặt OVERNIGHT_PDF_OCR_PIPELINE_SPEC.md v2.0.0:
1. Kiến trúc 3 Phiên Chạy Độc Lập (--session 1, --session 2, --session 3).
2. Kiểm soát An toàn Bộ nhớ Máy trạm (multiprocessing maxtasksperchild=50, max_workers=3).
3. Cơ chế Checkpoint & Resume tức thì qua SQLite WAL mode: Không bao giờ chạy lại file đã thành công.
4. Ghi nhận dữ liệu 2 tầng: Cấp trang (silver_filing_extracted_content) và Cấp tệp (silver_filing_summary).
5. Tự động cách ly tệp hỏng hoặc tệp mã hóa mật khẩu vào silver_quarantine_filings.
"""

import os
import gc
import sys
import time
import sqlite3
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Set, Tuple
import multiprocessing

try:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import (
    PdfExtractionEngine,
    FilingSummaryResult,
    AuditOpinionType
)

# Khống chế số luồng tính toán để bảo vệ CPU duy trì mức 70% - 80%
os.environ["OMP_NUM_THREADS"] = "4"
os.environ["OPENBLAS_NUM_THREADS"] = "4"
os.environ["MKL_NUM_THREADS"] = "4"
os.environ["VECLIB_MAXIMUM_THREADS"] = "4"
os.environ["NUMEXPR_NUM_THREADS"] = "4"

logger = logging.getLogger(__name__)


def _worker_process_filing(args: Tuple[Dict[str, Any], str, Optional[int]]) -> Dict[str, Any]:
    """Hàm worker cấp cao nhất cho multiprocessing pool trên Windows."""
    try:
        import psutil
        p = psutil.Process()
        if p.nice() != psutil.BELOW_NORMAL_PRIORITY_CLASS:
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass

    meta, db_path, max_pages_to_ocr = args
    file_id = meta.get("file_id", "unknown")
    file_path = meta.get("file_path", "")
    now_iso = datetime.now(timezone.utc).isoformat()

    # 1. Kiểm tra Checkpoint Idempotency & Bảo vệ gán tay (Human-in-the-Loop)
    try:
        conn = sqlite3.connect(db_path, timeout=60.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout = 60000;")
        cur = conn.cursor()
        cur.execute("SELECT status, is_manually_overridden FROM silver_filing_summary WHERE file_id = ?", (file_id,))
        row = cur.fetchone()
        conn.close()

        if row:
            status_val = row[0]
            is_overridden = row[1] if len(row) > 1 and row[1] is not None else 0
            if is_overridden == 1 or status_val == "MANUALLY_OVERRIDDEN":
                return {
                    "file_id": file_id,
                    "symbol": meta.get("symbol", ""),
                    "status": "SKIPPED_MANUAL_OVERRIDE",
                    "pages": 0,
                    "duration": 0.0,
                    "error": None
                }
            if status_val in ("SUCCESS", "LOCKED_PASSWORD"):
                return {
                    "file_id": file_id,
                    "symbol": meta.get("symbol", ""),
                    "status": "SKIPPED_IDEMPOTENT",
                    "pages": 0,
                    "duration": 0.0,
                    "error": None
                }
    except Exception as exc:
        logger.warning("Lỗi kiểm tra checkpoint cho file %s: %s", file_id, exc)

    # 2. Khởi tạo engine bóc tách
    engine = PdfExtractionEngine()
    res = engine.process_single_filing_safely(
        file_path=file_path,
        meta=meta,
        max_pages_to_ocr=max_pages_to_ocr
    )

    # 3. Ghi dữ liệu nguyên tử (Atomic Commit) vào SQLite
    try:
        conn = sqlite3.connect(db_path, timeout=60.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout = 60000;")
        cur = conn.cursor()

        # Kiểm tra lại lần cuối trước khi ghi: Nếu trong lúc worker chạy mà người dùng đã gán tay -> KHÔNG ĐÈ
        cur.execute("SELECT is_manually_overridden FROM silver_filing_summary WHERE file_id = ?", (res.file_id,))
        last_check = cur.fetchone()
        if last_check and last_check[0] == 1:
            conn.close()
            return {
                "file_id": res.file_id,
                "symbol": res.symbol,
                "status": "SKIPPED_MANUAL_OVERRIDE",
                "pages": res.pages_processed,
                "duration": res.execution_duration_sec,
                "error": None
            }

        # Truy vấn LNTT năm trước từ BCTC để đối soát cắm cờ (hỗ trợ cả production item_value và test value)
        actual_prev_pbt = None
        try:
            cur.execute("PRAGMA table_info(financial_statements)")
            fin_cols = {r[1] for r in cur.fetchall()}
            val_col = "item_value" if "item_value" in fin_cols else "value"
            cur.execute(f"""
                SELECT {val_col} FROM financial_statements
                WHERE symbol = ? 
                  AND (report_type IN ('IS', 'KQKD'))
                  AND (period_type IN ('YEAR', 'ANNUAL'))
                  AND year = ?
                  AND (item_code IN ('IS_400b58ecce', 'IS_PBT', '50') OR item_name LIKE '%Tổng lợi nhuận trước thuế%' OR item_name LIKE '%Lợi nhuận trước thuế%')
                LIMIT 1
            """, (res.symbol, res.fiscal_year - 1))
            prev_pbt_row = cur.fetchone()
            if prev_pbt_row and prev_pbt_row[0] is not None:
                val = float(prev_pbt_row[0])
                if val > 100000000.0:  # > 100 triệu VNĐ -> lưu theo đơn vị đồng VNĐ đầy đủ
                    actual_prev_pbt = val / 1_000_000_000.0
                elif val > 100000.0:    # nếu lưu theo triệu VNĐ
                    actual_prev_pbt = val / 1000.0
                else:
                    actual_prev_pbt = val
        except (sqlite3.OperationalError, Exception):
            actual_prev_pbt = None

        import json
        from src.layer2_silver_curation.filings_ocr.pdf_text_extractor import evaluate_curation_flags
        from src.serving.components.curation_data import classify_filing_category

        # Lấy sample text từ tối đa 3 trang đầu để phân loại sâu (Deep Inspection)
        sample_text = ""
        if res.pages:
            sample_text = "\n".join(p.page_text for p in res.pages[:3] if p.page_text)

        category = classify_filing_category(
            file_name=res.file_name,
            doc_type=res.doc_type,
            total_pages=res.total_pages,
            sample_text=sample_text
        )

        flags = evaluate_curation_flags(
            symbol=res.symbol,
            fiscal_year=res.fiscal_year,
            doc_type=res.doc_type,
            profit_before_tax_target=res.profit_before_tax_target,
            dividend_cash_rate=res.dividend_cash_rate,
            actual_prev_pbt=actual_prev_pbt,
            file_name=res.file_name,
            total_pages=res.total_pages,
            filing_category=category,
            target_token_conf=res.target_token_conf
        )
        verification_status = "NEEDS_REVIEW" if flags else "AUTO_VERIFIED"
        flag_reasons_json = json.dumps(flags, ensure_ascii=False) if flags else None

        # Ghi bảng tóm tắt kèm metadata curation
        cur.execute("""
            INSERT OR REPLACE INTO silver_filing_summary (
                file_id, symbol, fiscal_year, report_period, doc_type,
                file_name, file_path, auditor_name, audit_opinion_type,
                audit_opinion_snippet, dividend_cash_rate, dividend_stock_rate,
                profit_before_tax_target, profit_after_tax_target,
                executive_changes, has_seal_change, is_handwritten_risk,
                total_pages, pages_processed, status, error_message,
                execution_duration_sec, updated_at,
                verification_status, flag_reasons, is_manually_overridden,
                raw_profit_before_tax_target, raw_dividend_cash_rate,
                filing_category
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        """, (
            res.file_id, res.symbol, res.fiscal_year, res.report_period, res.doc_type,
            res.file_name, res.file_path, res.auditor_name, res.audit_opinion_type,
            res.audit_opinion_snippet, res.dividend_cash_rate, res.dividend_stock_rate,
            res.profit_before_tax_target, res.profit_after_tax_target,
            res.executive_changes, res.has_seal_change, res.is_handwritten_risk,
            res.total_pages, res.pages_processed, res.status, res.error_message,
            res.execution_duration_sec, res.updated_at,
            verification_status, flag_reasons_json,
            res.profit_before_tax_target, res.dividend_cash_rate,
            category
        ))

        # Ghi bảng nội dung chi tiết từng trang
        if res.pages:
            page_rows = [
                (
                    p.file_id, p.page_number, p.symbol, p.fiscal_year, p.doc_type,
                    p.extraction_mode, p.page_text, p.char_count, p.ocr_confidence_avg,
                    p.processing_time_ms, p.extracted_at
                )
                for p in res.pages
            ]
            cur.executemany("""
                INSERT OR REPLACE INTO silver_filing_extracted_content (
                    file_id, page_number, symbol, fiscal_year, doc_type,
                    extraction_mode, page_text, char_count, ocr_confidence_avg,
                    processing_time_ms, extracted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, page_rows)

        # Ghi bảng cách ly nếu có lỗi
        if res.status in ("CORRUPTED", "LOCKED_PASSWORD"):
            cur.execute("""
                INSERT OR REPLACE INTO silver_quarantine_filings (
                    file_id, symbol, file_path, failure_reason, quarantined_at
                ) VALUES (?, ?, ?, ?, ?)
            """, (res.file_id, res.symbol, res.file_path, res.error_message or res.status, res.updated_at))

        conn.commit()
        conn.close()
    except Exception as exc:
        logger.error("Lỗi ghi CSDL cho file %s: %s", file_id, exc)

    return {
        "file_id": file_id,
        "symbol": res.symbol,
        "status": res.status,
        "pages": res.pages_processed,
        "duration": res.execution_duration_sec,
        "error": res.error_message
    }


class OvernightPdfOrchestrator:
    """Bộ điều phối quy trình bóc tách và OCR tài liệu PDF Lakehouse xuyên đêm."""

    def __init__(
        self,
        db_path: str = "data/_catalog_and_state/operational_db/banking_database.sqlite",
        bronze_dir: str = "data/02_bronze_raw/ir_filings_pdf",
        max_workers: int = 2
    ):
        self.db_path = db_path
        self.bronze_dir = bronze_dir
        self.max_workers = max_workers
        self.engine = PdfExtractionEngine()

    def _get_connection(self) -> sqlite3.Connection:
        """Tạo kết nối SQLite an toàn với WAL mode để chống khóa database."""
        conn = sqlite3.connect(self.db_path, timeout=60.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def init_database_schema(self) -> None:
        """Khởi tạo toàn bộ cấu trúc bảng Silver cho PDF Filings."""
        conn = self._get_connection()
        cur = conn.cursor()

        # 1. Bảng cấp trang
        cur.execute("""
            CREATE TABLE IF NOT EXISTS silver_filing_extracted_content (
                file_id TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                fiscal_year INTEGER NOT NULL,
                doc_type TEXT NOT NULL,
                extraction_mode TEXT NOT NULL,
                page_text TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                ocr_confidence_avg REAL,
                processing_time_ms INTEGER NOT NULL,
                extracted_at TEXT NOT NULL,
                PRIMARY KEY (file_id, page_number)
            )
        """)

        # 2. Bảng cấp tệp (chỉ số nghiệp vụ & audit envelope)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS silver_filing_summary (
                file_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                fiscal_year INTEGER NOT NULL,
                report_period TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                auditor_name TEXT,
                audit_opinion_type TEXT,
                audit_opinion_snippet TEXT,
                dividend_cash_rate REAL,
                dividend_stock_rate REAL,
                profit_before_tax_target REAL,
                profit_after_tax_target REAL,
                executive_changes TEXT,
                has_seal_change INTEGER DEFAULT 0,
                is_handwritten_risk INTEGER DEFAULT 0,
                total_pages INTEGER NOT NULL,
                pages_processed INTEGER NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                execution_duration_sec REAL,
                updated_at TEXT NOT NULL,
                verification_status TEXT DEFAULT 'AUTO_VERIFIED',
                flag_reasons TEXT,
                is_manually_overridden INTEGER DEFAULT 0,
                raw_profit_before_tax_target REAL,
                raw_dividend_cash_rate REAL,
                evidence_page_ref TEXT,
                manual_notes TEXT,
                overridden_at TEXT,
                overridden_by TEXT DEFAULT 'analyst',
                filing_category TEXT DEFAULT 'OTHER'
            )
        """)

        # 3. Bảng cách ly tệp hỏng
        cur.execute("""
            CREATE TABLE IF NOT EXISTS silver_quarantine_filings (
                file_id TEXT PRIMARY KEY,
                symbol TEXT,
                file_path TEXT,
                failure_reason TEXT NOT NULL,
                quarantined_at TEXT NOT NULL
            )
        """)

        cur.execute("CREATE INDEX IF NOT EXISTS idx_fcontent_sym_yr ON silver_filing_extracted_content(symbol, fiscal_year)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_fsummary_sym_yr ON silver_filing_summary(symbol, fiscal_year)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_fsummary_cat_status ON silver_filing_summary(filing_category, verification_status)")

        conn.commit()
        conn.close()

    def _resolve_file_path(self, symbol: str, fiscal_year: int, file_name: str, filing_year: Optional[int] = None) -> str:
        """Xác định đường dẫn vật lý của tệp PDF trong thư mục Bronze."""
        years_to_check: List[int] = []
        if filing_year:
            years_to_check.append(int(filing_year))
        if fiscal_year and int(fiscal_year) not in years_to_check:
            years_to_check.append(int(fiscal_year))

        for y in years_to_check:
            p1 = os.path.join(self.bronze_dir, f"symbol={symbol}", f"year={y}", file_name)
            if os.path.exists(p1):
                return p1
            p2 = os.path.join(self.bronze_dir, f"symbol={symbol}", f"year={y}", "doc_type=financial_reports", file_name)
            if os.path.exists(p2):
                return p2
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

    def get_processed_file_ids(self) -> Set[str]:
        """Lấy danh sách các file_id đã hoàn thành để phục vụ Checkpoint / Resume."""
        conn = self._get_connection()
        cur = conn.cursor()
        cur.execute("SELECT file_id FROM silver_filing_summary WHERE status IN ('SUCCESS', 'LOCKED_PASSWORD')")
        rows = cur.fetchall()
        conn.close()
        return {r[0] for r in rows}

    def process_filing(self, meta: Dict[str, Any], max_pages_to_ocr: Optional[int] = None) -> FilingSummaryResult:
        """Xử lý đơn lẻ 1 tệp có kiểm tra Checkpoint (dùng cho unit test & sequential)."""
        task_res = _worker_process_filing((meta, self.db_path, max_pages_to_ocr))
        return FilingSummaryResult(
            file_id=task_res["file_id"],
            symbol=task_res["symbol"],
            fiscal_year=int(meta.get("fiscal_year", 0)),
            report_period=meta.get("report_period", "ANNUAL"),
            doc_type=meta.get("doc_type", "financial_reports"),
            file_name=meta.get("file_name", ""),
            file_path=meta.get("file_path", ""),
            auditor_name="",
            audit_opinion_type="",
            audit_opinion_snippet="",
            dividend_cash_rate=None,
            dividend_stock_rate=None,
            profit_before_tax_target=None,
            profit_after_tax_target=None,
            executive_changes="",
            has_seal_change=0,
            is_handwritten_risk=0,
            total_pages=0,
            pages_processed=task_res["pages"],
            status=task_res["status"],
            error_message=task_res["error"],
            execution_duration_sec=task_res["duration"],
            updated_at=datetime.now(timezone.utc).isoformat(),
            pages=[]
        )

    def get_session_filings(
        self,
        session: int,
        limit: Optional[int] = None,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        report_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Lấy danh sách tệp theo 3 Phiên Chạy Độc Lập chuẩn hóa hoặc toàn bộ kho tài liệu."""
        where_clauses = []
        if session == 0:
            pass
        elif session == 1:
            where_clauses.append("(is_text_based = 1 OR report_type IN ('AUDITED_FINANCIAL_STATEMENTS', 'CONSOLIDATED') OR file_name LIKE 'BCTC_%')")
        elif session == 2:
            where_clauses.append("is_text_based = 0 AND report_type IN ('AGM_RESOLUTION', 'BOD_RESOLUTION') AND file_name NOT LIKE 'BCTC_%'")
        elif session == 3:
            where_clauses.append("is_text_based = 0 AND report_type NOT IN ('AUDITED_FINANCIAL_STATEMENTS', 'CONSOLIDATED', 'AGM_RESOLUTION', 'BOD_RESOLUTION') AND file_name NOT LIKE 'BCTC_%'")
        else:
            raise ValueError(f"Phiên chạy không hợp lệ: {session}. Chỉ hỗ trợ session 0 (all), 1, 2, 3.")

        params: list = []
        if report_type:
            where_clauses.append("report_type = ?")
            params.append(report_type)
        if year_min is not None:
            where_clauses.append("fiscal_year >= ?")
            params.append(int(year_min))
        if year_max is not None:
            where_clauses.append("fiscal_year <= ?")
            params.append(int(year_max))

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        if session == 0:
            order_sql = "ORDER BY is_text_based DESC, symbol, fiscal_year DESC"
        elif session == 2:
            # Ưu tiên tuyệt đối AGM_RESOLUTION (chứa chỉ tiêu kinh doanh) lên trước BOD_RESOLUTION (thủ tục hành chính)
            order_sql = "ORDER BY report_type ASC, symbol, fiscal_year DESC"
        else:
            order_sql = "ORDER BY symbol, fiscal_year DESC"

        query = f"""
            SELECT file_id, symbol, fiscal_year, report_period, report_type,
                   file_name, file_size_bytes, total_pages, is_text_based, filing_year
            FROM filings_metadata
            {where_sql}
            {order_sql}
        """

        if limit:
            query += " LIMIT ?"
            params.append(int(limit))

        conn = self._get_connection()
        cur = conn.cursor()
        cur.execute(query, params)
        rows = cur.fetchall()
        conn.close()

        filings: List[Dict[str, Any]] = []
        for r in rows:
            file_id, symbol, fiscal_year, report_period, report_type, file_name, file_size, pages, is_text_based, filing_year = r
            file_path = self._resolve_file_path(symbol, fiscal_year, file_name, filing_year=filing_year)
            filings.append({
                "file_id": file_id,
                "symbol": symbol,
                "fiscal_year": fiscal_year,
                "report_period": report_period,
                "report_type": report_type,
                "doc_type": report_type,
                "file_name": file_name,
                "file_size": file_size,
                "total_pages": pages,
                "is_text_based": is_text_based,
                "file_path": file_path
            })
        return filings

    def run_session(
        self,
        session: int,
        limit: Optional[int] = None,
        max_workers: Optional[int] = None,
        max_pages_to_ocr: Optional[int] = None,
        year_min: Optional[int] = None,
        year_max: Optional[int] = None,
        report_type: Optional[str] = None
    ) -> Dict[str, Any]:
        """Thực thi một phiên chạy đầy đủ với quản trị đa tiến trình an toàn."""
        workers = max_workers or self.max_workers
        self.init_database_schema()

        # Tối ưu an toàn cho Phiên 2 (Scan PDFs): Mặc định tối đa 10 trang OCR nếu không chỉ định rõ
        if session == 2 and max_pages_to_ocr is None:
            max_pages_to_ocr = 10
            print("[TỐI ƯU AN TOÀN PHIÊN 2] Thiết lập mặc định max_pages_to_ocr = 10 trang để triệt tiêu nguy cơ treo CPU.")

        filings = self.get_session_filings(session, limit=None, year_min=year_min, year_max=year_max, report_type=report_type)
        total_files = len(filings)
        processed_ids = self.get_processed_file_ids()

        all_remaining = [f for f in filings if f["file_id"] not in processed_ids]
        already_done_count = total_files - len(all_remaining)
        remaining_filings = all_remaining[:limit] if (limit is not None and limit > 0) else all_remaining

        session_title = f"PHIÊN CHẠY {session} (SESSION {session})" if session > 0 else "TOÀN BỘ KHO TÀI LIỆU (ALL SESSIONS: 12.176 TỆP)"
        print(f"================================================================================")
        print(f"KÍCH HOẠT {session_title}")
        print(f"Tổng số tệp phiên: {total_files}")
        print(f"Đã hoàn thành trước đó (Checkpoint): {already_done_count}")
        print(f"Số tệp cần xử lý: {len(remaining_filings)}")
        print(f"Số tiến trình song song (Workers): {workers}")
        print(f"Giới hạn OCR tối đa mỗi tệp (max_pages_to_ocr): {max_pages_to_ocr}")
        print(f"================================================================================")

        stats = {
            "session": session,
            "total_files": total_files,
            "already_done": already_done_count,
            "processed": 0,
            "success": 0,
            "scanned_ocr": 0,
            "corrupted": 0,
            "locked_password": 0,
            "skipped": already_done_count,
            "total_duration_sec": 0.0
        }

        if not remaining_filings:
            print(f"Phiên {session} đã hoàn tất 100%! Không có tệp nào cần xử lý.")
            return stats

        task_payloads = [
            (f, self.db_path, max_pages_to_ocr)
            for f in remaining_filings
        ]

        t_session_start = time.time()
        completed_count = 0

        # Chạy pool tiến trình có maxtasksperchild=50 để triệt tiêu rò rỉ RAM
        with multiprocessing.Pool(processes=workers, maxtasksperchild=50) as pool:
            try:
                for res in pool.imap_unordered(_worker_process_filing, task_payloads, chunksize=1):
                    completed_count += 1
                    stats["processed"] += 1

                    # Xả định kỳ SQLite WAL sau mỗi 500 tệp
                    if completed_count % 500 == 0:
                        try:
                            conn_chk = sqlite3.connect(self.db_path, timeout=60.0)
                            conn_chk.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                            conn_chk.close()
                        except Exception:
                            pass

                    status = res.get("status", "UNKNOWN")
                    if status == "SUCCESS":
                        stats["success"] += 1
                    elif status == "CORRUPTED":
                        stats["corrupted"] += 1
                    elif status == "LOCKED_PASSWORD":
                        stats["locked_password"] += 1
                    elif status == "SKIPPED_IDEMPOTENT":
                        stats["skipped"] += 1

                    elapsed = time.time() - t_session_start
                    rate = completed_count / max(1.0, elapsed)  # files / sec
                    remaining_count = len(remaining_filings) - completed_count
                    eta_sec = remaining_count / max(0.001, rate)
                    eta_min = eta_sec / 60.0

                    pct = ((already_done_count + completed_count) / total_files) * 100.0
                    print(
                        f"[Phiên {session}] [{already_done_count + completed_count}/{total_files}] ({pct:.1f}%) | "
                        f"{res.get('symbol')} ({res.get('file_id')}) | {res.get('pages', 0)} trang | {res.get('duration', 0):.1f}s | "
                        f"Thành công: {stats['success']} | Hỏng: {stats['corrupted']} | Khóa: {stats['locked_password']} | "
                        f"Tốc độ: {rate * 60:.1f} tệp/phút | ETA: {eta_min:.1f} phút",
                        flush=True
                    )
            except KeyboardInterrupt:
                print("\n[CẢNH BÁO] Người dùng nhấn Ctrl+C! Đang dừng an toàn các worker...")
                pool.terminate()
                pool.join()
                print("Đã dừng tiến trình. Dữ liệu các tệp đã xong được bảo lưu an toàn.")
                return stats

        stats["total_duration_sec"] = time.time() - t_session_start

        # Xả sạch SQLite WAL về tệp chính
        try:
            conn_final = sqlite3.connect(self.db_path, timeout=60.0)
            conn_final.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            conn_final.close()
        except Exception:
            pass

        print(f"================================================================================")
        print(f"KẾT THÚC PHIÊN CHẠY {session}")
        print(f"Thời gian thực thi: {stats['total_duration_sec'] / 60:.1f} phút")
        print(f"Tổng thành công: {stats['success']}, Lỗi hỏng: {stats['corrupted']}, Mật khẩu: {stats['locked_password']}")
        print(f"================================================================================")
        return stats


if __name__ == "__main__":
    import argparse
    multiprocessing.freeze_support()

    parser = argparse.ArgumentParser(description="Overnight PDF Extraction Orchestrator (CPU High-Reliability Engine)")
    parser.add_argument("--session", type=int, default=1, choices=[1, 2, 3], help="Phiên chạy độc lập (1, 2, hoặc 3)")
    parser.add_argument("--all", action="store_true", help="Chạy toàn bộ 12.176 tệp trong kho tài liệu")
    parser.add_argument("--limit", type=int, default=None, help="Giới hạn số tệp chạy thử")
    parser.add_argument("--workers", type=int, default=2, help="Số worker song song (mặc định 2)")
    parser.add_argument("--max-pages-to-ocr", type=int, default=None, help="Giới hạn số trang OCR mỗi tệp scan")
    parser.add_argument("--year-min", type=int, default=None, help="Năm tài chính tối thiểu (ví dụ 2010)")
    parser.add_argument("--year-max", type=int, default=None, help="Năm tài chính tối đa (ví dụ 2015)")
    parser.add_argument("--report-type", type=str, default=None, help="Lọc riêng theo report_type (ví dụ AGM_RESOLUTION hoặc BOD_RESOLUTION)")
    args = parser.parse_args()

    orchestrator = OvernightPdfOrchestrator(max_workers=args.workers)
    target_session = 0 if args.all else args.session
    orchestrator.run_session(
        session=target_session,
        limit=args.limit,
        max_workers=args.workers,
        max_pages_to_ocr=args.max_pages_to_ocr,
        year_min=args.year_min,
        year_max=args.year_max,
        report_type=args.report_type
    )
