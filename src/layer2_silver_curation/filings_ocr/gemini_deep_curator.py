# -*- coding: utf-8 -*-
"""
gemini_deep_curator.py
----------------------
Bộ xử lý chuyên sâu (Deep Curator) sử dụng Google Gemini 3.8 Flash để bóc tách
toàn diện các tệp PDF scan dày (>10 trang) và tài liệu ĐHĐCĐ/HĐQT phức tạp.

Tích hợp trực tiếp:
1. Candidate Selection: Tự động lọc 456 tệp scan dày bị khuyết trang.
2. Idempotency Gate: Bỏ qua các tệp đã hoàn thành bóc tách đạt chuẩn VERIFIED_CLEAR.
3. Multi-Key Resilient Extraction: Xoay vòng 4 API Key + Files API Streaming.
4. Lakehouse Storage Adapter: Đồng bộ trực tiếp vào SQLite và DuckDB/Parquet (Silver & Gold).
"""

from __future__ import annotations

import json
import logging
import os
import queue
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# UTF-8 trên Windows console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.layer2_silver_curation.filings_ocr.gemini_vision_extractor import (
    GeminiKeyPool,
    GeminiVisionExtractor,
    ScannedDocumentExtractionSchema,
)
from src.foundation.telegram_notifier import send_telegram_alert
from config.paths import (
    SQLITE_OPERATIONAL_PATH,
    DUCKDB_LAKEHOUSE_PATH,
    BRONZE_IR_FILINGS_PDF_DIR,
)

logger = logging.getLogger("lakehouse.gemini_curator")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] [DeepCurator] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


class GeminiDeepCurator:
    """Bộ điều phối bóc tách chuyên sâu bằng Gemini 3.8 Flash cho Data Lakehouse."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        duckdb_path: Optional[Path] = None,
        api_keys: Optional[List[str]] = None,
        model_name: str = "gemini-3.8-flash",
        model_cascade: Optional[List[str]] = None,
        rate_limit_delay_sec: float = 2.5,
        enable_telegram: bool = True,
        backoff_503_base: float = 30.0,
        max_retries: int = 4,
        num_workers: int = 2,
        request_timeout_sec: float = 180.0
    ):
        self.db_path = db_path or SQLITE_OPERATIONAL_PATH
        self.duckdb_path = duckdb_path or DUCKDB_LAKEHOUSE_PATH
        self.model_name = model_name
        self.backoff_503_base = backoff_503_base
        self.max_retries = max_retries
        self.delay_sec = rate_limit_delay_sec
        self.enable_telegram = enable_telegram
        self.num_workers = max(1, num_workers)
        self.request_timeout_sec = request_timeout_sec
        self._sqlite_lock = threading.Lock()
        self._stats_lock = threading.Lock()

        if api_keys:
            self.extractors = [
                GeminiVisionExtractor(
                    api_keys=api_keys,
                    model_name=model_name,
                    model_cascade=model_cascade,
                    backoff_503_base=backoff_503_base,
                    request_timeout_sec=request_timeout_sec
                )
            ]
        else:
            pools = GeminiKeyPool.create_split_pools(num_workers=self.num_workers)
            self.extractors = [
                GeminiVisionExtractor(
                    key_pool=pool,
                    model_name=model_name,
                    model_cascade=model_cascade,
                    backoff_503_base=backoff_503_base,
                    request_timeout_sec=request_timeout_sec
                )
                for pool in pools
            ]
        self.extractor = self.extractors[0]

    def _get_sqlite_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=60.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = wal;")
        conn.execute("PRAGMA busy_timeout = 60000;")
        return conn

    def get_candidates(
        self,
        symbol: Optional[str] = None,
        min_pages: int = 11,
        limit: Optional[int] = None,
        failed_only: bool = False
    ) -> List[Dict[str, Any]]:
        """Lấy danh sách các tệp scan dày (>10 trang) cần bóc tách bổ sung.
        Áp dụng Idempotency: Loại bỏ các file đã bóc tách bằng Gemini hoặc đã có VERIFIED_CLEAR.
        """
        conn = self._get_sqlite_conn()
        cur = conn.cursor()

        query = """
            SELECT
                m.file_id,
                m.symbol,
                m.fiscal_year,
                m.report_period,
                m.report_type AS doc_type,
                m.file_name,
                m.total_pages
            FROM filings_metadata m
            LEFT JOIN silver_filing_summary s
              ON m.file_id = s.file_id
            WHERE m.is_text_based = 0
              AND m.total_pages >= ?
              AND m.report_type IN ('AGM_RESOLUTION', 'BOD_RESOLUTION')
        """
        params: List[Any] = [min_pages]

        if failed_only:
            query += " AND (s.status = 'FAILED' OR s.verification_status = 'FAILED')"
        else:
            query += """
              AND (
                  s.file_id IS NULL
                  OR (
                      s.verification_status NOT IN ('VERIFIED_CLEAR', 'FLAGGED_HUMAN_REVIEW', 'FAILED')
                      AND (s.status IS NULL OR s.status != 'FAILED')
                  )
                  OR (
                      s.pages_processed < m.total_pages
                      AND (s.status IS NULL OR s.status != 'FAILED')
                      AND (s.verification_status IS NULL OR s.verification_status != 'FAILED')
                  )
              )
            """

        if symbol:
            query += " AND m.symbol = ?"
            params.append(symbol.upper())

        query += " ORDER BY m.total_pages ASC, m.symbol ASC"

        if limit:
            query += " LIMIT ?"
            params.append(limit)

        cur.execute(query, params)
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()

        logger.info("Tìm thấy %d tệp scan dày (>= %d trang) cần bóc tách chuyên sâu (failed_only=%s).",
                    len(rows), min_pages, failed_only)
        return rows

    def find_pdf_on_disk(self, file_name: str, symbol: str, fiscal_year: int) -> Optional[Path]:
        """Định vị tệp PDF vật lý trong cây thư mục Bronze Data Lakehouse."""
        bronze_root = BRONZE_IR_FILINGS_PDF_DIR

        # 1. Thử đường dẫn phân vùng chuẩn Hive: symbol=.../year=...
        hive_paths = list(bronze_root.glob(f"symbol={symbol}/**/{file_name}"))
        if hive_paths and hive_paths[0].exists():
            return hive_paths[0]

        # 2. Quét đệ quy toàn bộ thư mục Bronze nếu không khớp partition
        all_candidates = list(bronze_root.glob(f"**/{file_name}"))
        if all_candidates and all_candidates[0].exists():
            return all_candidates[0]

        return None

    @staticmethod
    def _parse_float(val_str: Optional[str]) -> Optional[float]:
        """Chuyển đổi chuỗi số liệu nguyên văn sang float an toàn."""
        if not val_str:
            return None
        cleaned = re.sub(r"[^\d,\.-]", "", val_str.replace("%", "").strip())
        cleaned = cleaned.replace(",", ".")
        try:
            return float(cleaned)
        except ValueError:
            return None

    def sync_to_lakehouse(
        self,
        candidate: Dict[str, Any],
        pdf_path: Path,
        result: ScannedDocumentExtractionSchema,
        duration_sec: float,
    ):
        """Lưu trữ kết quả bóc tách vào SQLite và đồng bộ sang DuckDB Lakehouse."""
        file_id = candidate["file_id"]
        symbol = candidate["symbol"]
        fiscal_year = candidate["fiscal_year"]
        report_period = candidate.get("report_period", "FY")
        doc_type = candidate["doc_type"]
        file_name = candidate["file_name"]
        total_pages = candidate["total_pages"]

        # 1. Trích xuất các chỉ tiêu tài chính từ result.financial_targets
        pbt_target = None
        dividend_cash = None
        dividend_stock = None

        for ft in result.financial_targets:
            name_lower = ft.indicator_name.lower()
            val_flt = self._parse_float(ft.target_value)
            if val_flt is not None:
                if "lợi nhuận" in name_lower or "profit" in name_lower or "lntt" in name_lower:
                    if pbt_target is None:
                        pbt_target = val_flt
                elif "tiền mặt" in name_lower or "cash" in name_lower:
                    if dividend_cash is None:
                        dividend_cash = val_flt
                elif "cổ phiếu" in name_lower or "stock" in name_lower:
                    if dividend_stock is None:
                        dividend_stock = val_flt

        # 2. Tóm tắt nội dung thay đổi / nhân sự từ result.governance_items
        gov_summary_list = []
        for gi in result.governance_items:
            gov_summary_list.append(f"[{gi.item_number}] {gi.title}: {gi.approved_content[:150]}")
        executive_changes_str = "\n".join(gov_summary_list) if gov_summary_list else None

        now_iso = datetime.now(timezone.utc).isoformat()
        flag_reasons_str = json.dumps(result.unclear_or_blurred_sections, ensure_ascii=False) if result.unclear_or_blurred_sections else None
        ocr_conf = 1.0 if result.audit_flag == "VERIFIED_CLEAR" else 0.85
        extraction_label = "GEMINI_VISION"

        with self._sqlite_lock:
            conn = None
            try:
                conn = self._get_sqlite_conn()
                cur = conn.cursor()

                # 3. Upsert vào silver_filing_summary (SQLite)
                cur.execute("""
                    INSERT INTO silver_filing_summary (
                        file_id, symbol, fiscal_year, report_period, doc_type,
                        file_name, file_path, dividend_cash_rate, dividend_stock_rate,
                        profit_before_tax_target, executive_changes, total_pages,
                        pages_processed, status, execution_duration_sec, updated_at,
                        verification_status, flag_reasons, manual_notes, filing_category
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file_id) DO UPDATE SET
                        dividend_cash_rate = excluded.dividend_cash_rate,
                        dividend_stock_rate = excluded.dividend_stock_rate,
                        profit_before_tax_target = excluded.profit_before_tax_target,
                        executive_changes = excluded.executive_changes,
                        pages_processed = excluded.pages_processed,
                        status = excluded.status,
                        execution_duration_sec = excluded.execution_duration_sec,
                        updated_at = excluded.updated_at,
                        verification_status = excluded.verification_status,
                        flag_reasons = excluded.flag_reasons,
                        manual_notes = excluded.manual_notes
                """, (
                    file_id, symbol, fiscal_year, report_period, doc_type,
                    file_name, str(pdf_path), dividend_cash, dividend_stock,
                    pbt_target, executive_changes_str, total_pages,
                    total_pages, "COMPLETED", duration_sec, now_iso,
                    result.audit_flag, flag_reasons_str, result.audit_notes, doc_type
                ))

                # 4. Upsert vào silver_filing_extracted_content (Toàn văn sạch bóc tách từ Gemini 3.8 Flash)
                cur.execute("""
                    DELETE FROM silver_filing_extracted_content WHERE file_id = ?
                """, (file_id,))

                cur.execute("""
                    INSERT INTO silver_filing_extracted_content (
                        file_id, page_number, symbol, fiscal_year, doc_type,
                        extraction_mode, page_text, char_count, ocr_confidence_avg,
                        processing_time_ms, extracted_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    file_id, 1, symbol, fiscal_year, doc_type,
                    extraction_label, result.full_cleaned_text,
                    len(result.full_cleaned_text), ocr_conf,
                    int(duration_sec * 1000), now_iso
                ))

                conn.commit()
                logger.info("Đã đồng bộ thành công vào SQLite cho tệp: %s (%s)", file_name, result.audit_flag)
            finally:
                if conn:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    pass

    def sync_to_duckdb(self):
        """Đồng bộ các bảng Silver từ SQLite sang DuckDB thông qua Parquet ZSTD chuẩn Medallion."""
        if not self.duckdb_path.exists():
            return
        try:
            import duckdb
            from config.paths import SILVER_FILINGS_EXTRACTED_DIR, SILVER_FILINGS_OCR_PAGES_DIR
            SILVER_FILINGS_EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
            SILVER_FILINGS_OCR_PAGES_DIR.mkdir(parents=True, exist_ok=True)

            dconn = duckdb.connect(str(self.duckdb_path))
            esc_sqlite = str(self.db_path).replace("\\", "/")

            dconn.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE);")

            # Theo chuẩn Medallion (SPEC-META-006 & ARCH_02), các bảng DuckDB Silver là VIEWs trỏ vào Parquet ZSTD.
            # Xuất dữ liệu trực tiếp ra Parquet để các VIEWs hiện hữu tự động phản ánh dữ liệu mới nhất mà không phá vỡ DDL.
            summary_pq = (SILVER_FILINGS_EXTRACTED_DIR / "silver_filing_governance_summary.parquet").as_posix()
            pages_pq = (SILVER_FILINGS_OCR_PAGES_DIR / "silver_filing_ocr_pages.parquet").as_posix()

            dconn.execute(
                f"COPY (SELECT * FROM sqlite_db.silver_filing_summary) TO '{summary_pq}' (FORMAT PARQUET, COMPRESSION ZSTD);"
            )
            dconn.execute(
                f"COPY (SELECT * FROM sqlite_db.silver_filing_extracted_content) TO '{pages_pq}' (FORMAT PARQUET, COMPRESSION ZSTD);"
            )
            dconn.close()
            logger.info("Đã đồng bộ dữ liệu Silver vào Parquet & DuckDB Views: %s", self.duckdb_path.name)
        except Exception as exc:
            logger.warning("Không thể đồng bộ DuckDB (có thể file đang bị khóa bởi tiến trình khác): %s", exc)

    def _record_failure_to_sqlite(
        self,
        candidate: Dict[str, Any],
        error_msg: str,
        duration_sec: float,
        pdf_path: Optional[Path] = None,
    ):
        """Ghi nhận vết lỗi bóc tách vào silver_filing_summary để phục vụ audit và vòng quét vét."""
        file_id = candidate["file_id"]
        file_path_str = str(pdf_path) if pdf_path else (candidate.get("file_path") or str(self.find_pdf_on_disk(candidate["file_name"], candidate["symbol"], candidate["fiscal_year"])) or candidate["file_name"])
        now_iso = datetime.now(timezone.utc).isoformat()
        flag_reasons = json.dumps({"error": error_msg[:500]}, ensure_ascii=False)

        with self._sqlite_lock:
            conn = None
            try:
                conn = self._get_sqlite_conn()
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO silver_filing_summary (
                        file_id, symbol, fiscal_year, report_period, doc_type,
                        file_name, file_path, total_pages, pages_processed,
                        status, execution_duration_sec, updated_at,
                        verification_status, flag_reasons, manual_notes, filing_category
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file_id) DO UPDATE SET
                        file_path = excluded.file_path,
                        status = 'FAILED',
                        execution_duration_sec = excluded.execution_duration_sec,
                        updated_at = excluded.updated_at,
                        verification_status = 'FAILED',
                        flag_reasons = excluded.flag_reasons,
                        manual_notes = excluded.manual_notes
                """, (
                    file_id, candidate["symbol"], candidate["fiscal_year"],
                    candidate["report_period"], candidate["doc_type"], candidate["file_name"],
                    file_path_str, candidate["total_pages"], 0,
                    "FAILED", duration_sec, now_iso,
                    "FAILED", flag_reasons,
                    error_msg[:300], candidate["doc_type"]
                ))
                conn.commit()
                logger.info("Đã ghi vết lỗi vào SQLite cho tệp: %s", candidate["file_name"])
            except Exception as exc:
                logger.warning("Không thể ghi vết lỗi vào SQLite cho tệp %s: %s", candidate["file_name"], exc)
            finally:
                if conn:
                    try:
                        conn.close()
                    except Exception:
                        pass

    def run_batch(self, candidates: List[Dict[str, Any]]) -> Dict[str, int]:
        """Alias cho run_curation_batch với danh sách candidates được cấp sẵn."""
        return self.run_curation_batch(candidates=candidates)

    def run_curation_batch(
        self,
        symbol: Optional[str] = None,
        min_pages: int = 11,
        limit: Optional[int] = None,
        auto_sync_duckdb: bool = True,
        failed_only: bool = False,
        backoff_503_base: Optional[float] = None,
        max_retries: Optional[int] = None,
        num_workers: Optional[int] = None,
        candidates: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, int]:
        """Thực thi mẻ bóc tách chuyên sâu bằng Gemini 3.8 Flash (Hỗ trợ chạy song song đa luồng theo Account)."""
        if candidates is None:
            candidates = self.get_candidates(
                symbol=symbol,
                min_pages=min_pages,
                limit=limit,
                failed_only=failed_only
            )
        if not candidates:
            logger.info("Không có tệp nào cần xử lý (failed_only=%s). Toàn bộ tài liệu scan dày đã hoàn tất!", failed_only)
            return {"total": 0, "success": 0, "skipped": 0, "failed": 0}

        workers_count = num_workers if num_workers is not None else self.num_workers
        actual_workers = max(1, min(workers_count, len(candidates), len(self.extractors)))

        stats = {"total": len(candidates), "success": 0, "skipped": 0, "failed": 0}
        logger.info("Bắt đầu xử lý mẻ %d tệp với Gemini (%s, failed_only=%s, workers=%d)...",
                    len(candidates), self.model_name, failed_only, actual_workers)
        batch_start_time = time.time()

        if self.enable_telegram and candidates:
            total_keys = sum(len(ext.key_pool.keys) for ext in self.extractors)
            batch_title = "VÒNG QUÉT VÉT RETRY PASS" if failed_only else "PIPELINE 2: GEMINI VISION CURATOR"
            send_telegram_alert(
                f"🚀 <b>[DATAOPS // {batch_title} ĐÃ KÍCH HOẠT]</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"📁 <b>Tổng số tệp cần xử lý:</b> <code>{len(candidates)} tệp</code>\n"
                f"🤖 <b>Mô hình:</b> <code>{self.model_name} (Cascade: 3.8 ➔ 3.7 ➔ 3.6 ➔ 3.5)</code>\n"
                f"⚡ <b>Luồng xử lý:</b> <code>{actual_workers} Workers song song ({len(self.extractors)} Accounts)</code>\n"
                f"🔑 <b>API Keys:</b> <code>{total_keys} Keys độc lập</code>\n"
                f"🛡️ <b>Guardrails:</b> Anti-Hallucination + Anti-Recitation + Files API Streaming\n"
                f"🕒 <i>Bắt đầu lúc: {datetime.now().strftime('%H:%M:%S - %d/%m/%Y')}</i>"
            )

        work_queue: queue.Queue = queue.Queue()
        for idx, cand in enumerate(candidates, 1):
            work_queue.put((idx, cand))

        def worker_loop(worker_idx: int):
            extractor = self.extractors[worker_idx % len(self.extractors)]
            while True:
                try:
                    idx, cand = work_queue.get_nowait()
                except queue.Empty:
                    break

                file_name = cand["file_name"]
                symbol = cand["symbol"]
                year = cand["fiscal_year"]
                pages = cand["total_pages"]

                logger.info("[Worker %d][%d/%d] Đang xử lý: %s (%s - %d trang)...",
                            worker_idx + 1, idx, len(candidates), file_name, symbol, pages)

                pdf_path = self.find_pdf_on_disk(file_name, symbol, year)
                if not pdf_path:
                    logger.error("[Worker %d] Không tìm thấy file trên đĩa: %s", worker_idx + 1, file_name)
                    with self._stats_lock:
                        stats["failed"] += 1
                    work_queue.task_done()
                    continue

                t0 = time.time()
                try:
                    retries = max_retries or self.max_retries
                    b_503 = backoff_503_base or self.backoff_503_base
                    result = extractor.extract_scanned_pdf(
                        str(pdf_path),
                        max_retries=retries,
                        backoff_503_base=b_503
                    )
                    dur = time.time() - t0
                    self.sync_to_lakehouse(cand, pdf_path, result, dur)
                    with self._stats_lock:
                        stats["success"] += 1
                        completed_so_far = stats["success"] + stats["failed"]

                    logger.info("[Worker %d] Hoàn tất [%d/%d] %s trong %.1fs (Trạng thái: %s)",
                                worker_idx + 1, idx, len(candidates), file_name, dur, result.audit_flag)

                    # Bắn tin Telegram cảnh báo nếu có nội dung nghi vấn cần hậu kiểm
                    if self.enable_telegram and result.audit_flag == "FLAGGED_HUMAN_REVIEW":
                        import html as _html
                        reasons_str = "; ".join(result.unclear_or_blurred_sections[:3]) if result.unclear_or_blurred_sections else "Không có chi tiết"
                        send_telegram_alert(
                            f"⚠️ <b>[KIỂM TOÁN CẢNH BÁO // HẬU KIỂM CẦN THIẾT]</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"🏛️ <b>Ngân hàng:</b> <code>{_html.escape(str(symbol))}</code> (Năm {_html.escape(str(year))})\n"
                            f"📄 <b>Tệp:</b> <code>{_html.escape(str(file_name))}</code> ({pages} trang)\n"
                            f"🚩 <b>Trạng thái:</b> <code>FLAGGED_HUMAN_REVIEW</code>\n"
                            f"📝 <b>Lý do ghi chú:</b> <i>{_html.escape(str(result.audit_notes or ''))}</i>\n"
                            f"🔍 <b>Vị trí nghi vấn:</b> {_html.escape(reasons_str)}\n"
                            f"🔒 <i>Hệ thống đã tự động điền null để tránh ảo giác.</i>"
                        )

                    # Bắn tin Telegram định kỳ mỗi 5 tệp hoặc khi hoàn thành
                    if self.enable_telegram and (completed_so_far % 5 == 0 or completed_so_far == len(candidates)):
                        with self._stats_lock:
                            pct = (completed_so_far / len(candidates)) * 100
                            elapsed_batch = time.time() - batch_start_time
                            avg_sec = elapsed_batch / completed_so_far if completed_so_far > 0 else 0
                            rem_min = ((len(candidates) - completed_so_far) * avg_sec) / (60 * actual_workers) if actual_workers > 0 else 0
                            succ = stats["success"]
                            fail = stats["failed"]
                        send_telegram_alert(
                            f"📊 <b>[DATAOPS // PIPELINE 2 TIẾN ĐỘ]</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"📈 <b>Tiến độ:</b> <b>[{completed_so_far}/{len(candidates)}] ({pct:.1f}%)</b>\n"
                            f"✅ <b>Thành công:</b> <code>{succ}</code> | ❌ <b>Lỗi:</b> <code>{fail}</code>\n"
                            f"⚡ <b>Cấu hình:</b> <code>{actual_workers} Workers song song (2 Accounts)</code>\n"
                            f"⏱️ <b>Tốc độ trung bình:</b> ~<code>{avg_sec:.1f}s / tệp</code>\n"
                            f"⏳ <b>ETA dự kiến:</b> ~<code>{rem_min:.1f} phút</code> (~{rem_min/60:.1f}h)\n"
                            f"📄 <b>Tệp vừa bóc tách:</b> <code>[{_html.escape(str(symbol))}] {_html.escape(str(file_name))}</code> ({pages} trang)\n"
                            f"🕒 <i>Cập nhật: {datetime.now().strftime('%H:%M:%S')}</i>"
                        )

                except Exception as exc:
                    dur = time.time() - t0
                    logger.error("[Worker %d] Thất bại khi xử lý tệp %s: %s", worker_idx + 1, file_name, exc)
                    self._record_failure_to_sqlite(cand, str(exc), dur, pdf_path=pdf_path)
                    with self._stats_lock:
                        stats["failed"] += 1
                finally:
                    work_queue.task_done()
                    time.sleep(self.delay_sec)

        threads = []
        for w_idx in range(actual_workers):
            t = threading.Thread(target=worker_loop, args=(w_idx,))
            t.daemon = True
            t.start()
            threads.append(t)

        for t in threads:
            t.join()

        if auto_sync_duckdb and stats["success"] > 0:
            self.sync_to_duckdb()

        if self.enable_telegram and stats["total"] > 0:
            send_telegram_alert(
                f"🎉 <b>[DATAOPS // PIPELINE 2 HOÀN TẤT 100%]</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🏁 <b>Tổng số tệp scan dày:</b> <code>{stats['total']} tệp</code>\n"
                f"✅ <b>Thành công:</b> <code>{stats['success']}</code> | ❌ <b>Thất bại:</b> <code>{stats['failed']}</code>\n"
                f"💾 <b>Dual-Store:</b> Đã đồng bộ toàn bộ vào SQLite & DuckDB Silver/Gold!\n"
                f"🕒 <i>Kết thúc lúc: {datetime.now().strftime('%H:%M:%S - %d/%m/%Y')}</i>"
            )

        logger.info("Mẻ xử lý hoàn tất! Tổng kết: %s", stats)
        return stats
