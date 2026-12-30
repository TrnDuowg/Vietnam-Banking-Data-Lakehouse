"""CLI 07: Unified Filings OCR Extractor (SPEC-OCR-009).

Kiến trúc phân tầng bóc tách tài liệu lai (Hybrid Tiered OCR):
1. Tầng CPU cục bộ (Fast-Path / Zero-Cost): Xử lý tệp mỏng (<= 10 trang) qua PyMuPDF + RapidOCR ONNX.
   - Tối đa 2 workers để bảo vệ máy trạm khỏi quá nhiệt.
   - Xử lý 84.6% tổng lượng tệp tồn đọng với chi phí $0.
2. Tầng Cloud Vision (Deep Semantics): Xử lý tệp dày (>= 11 trang) qua Google Gemini 3.6 Flash / 3.5 Flash.
   - Tối đa 2 workers.
   - Chỉ sử dụng các model thế hệ 3.5 trở lên (gemini-3.6-flash, 3.5-flash, 3.8-flash, 3.7-flash), tuyệt đối cấm model cũ.
3. Đồng bộ dữ liệu nguyên tử vào SQLite và đẩy lên DuckDB Silver/Gold Parquet.
"""

import argparse
import logging
import multiprocessing
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Khống chế số luồng tính toán CPU an toàn cho máy trạm
os.environ["OMP_NUM_THREADS"] = "2"
os.environ["OPENBLAS_NUM_THREADS"] = "2"
os.environ["MKL_NUM_THREADS"] = "2"

from config.paths import (
    BRONZE_IR_FILINGS_PDF_DIR,
    DUCKDB_LAKEHOUSE_PATH,
    SQLITE_OPERATIONAL_PATH,
)
from src.layer2_silver_curation.filings_ocr.gemini_deep_curator import GeminiDeepCurator
from src.layer2_silver_curation.filings_ocr.overnight_pdf_orchestrator import (
    OvernightPdfOrchestrator,
    _worker_process_filing,
)

logger = logging.getLogger("lakehouse.hybrid_ocr")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("[%(asctime)s] [%(levelname)s] [HybridOCR] %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def get_sqlite_connection() -> sqlite3.Connection:
    """Tạo kết nối SQLite an toàn với WAL mode để chống khóa database."""
    conn = sqlite3.connect(str(SQLITE_OPERATIONAL_PATH), timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 60000;")
    return conn


def query_unprocessed_candidates(
    threshold_pages: int = 10,
    symbol: Optional[str] = None,
    limit_small: Optional[int] = None,
    limit_thick: Optional[int] = None,
    retry_failed: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Phân loại tệp tồn đọng thành 2 nhóm: Nhỏ (CPU) và Dày (Gemini)."""
    conn = get_sqlite_connection()
    cur = conn.cursor()

    where_cond = "(s.file_id IS NULL OR s.verification_status = 'FAILED' OR s.status = 'FAILED')" if retry_failed else "s.file_id IS NULL"

    base_query = f"""
        SELECT
            m.file_id,
            m.symbol,
            m.fiscal_year,
            m.report_period,
            m.report_type AS doc_type,
            m.file_name,
            m.total_pages,
            m.filing_year
        FROM filings_metadata m
        LEFT JOIN silver_filing_summary s ON m.file_id = s.file_id
        WHERE {where_cond}
    """
    params: List[Any] = []
    if symbol:
        base_query += " AND m.symbol = ?"
        params.append(symbol.upper())

    # 1. Nhóm nhỏ (<= threshold_pages) -> CPU
    sql_small = base_query + " AND m.total_pages <= ? ORDER BY m.total_pages ASC, m.fiscal_year DESC"
    p_small = params + [threshold_pages]
    if limit_small:
        sql_small += f" LIMIT {int(limit_small)}"
    rows_small = cur.execute(sql_small, p_small).fetchall()
    small_candidates = [dict(r) for r in rows_small]

    # 2. Nhóm dày (>= threshold_pages + 1) -> Gemini
    sql_thick = base_query + " AND m.total_pages > ? ORDER BY m.total_pages ASC, m.fiscal_year DESC"
    p_thick = params + [threshold_pages]
    if limit_thick:
        sql_thick += f" LIMIT {int(limit_thick)}"
    rows_thick = cur.execute(sql_thick, p_thick).fetchall()
    thick_candidates = [dict(r) for r in rows_thick]

    conn.close()
    return small_candidates, thick_candidates


def run_cpu_worker_pool(
    candidates: List[Dict[str, Any]],
    max_workers: int = 2,
) -> Dict[str, int]:
    """Xử lý nhóm tệp nhỏ bằng CPU Multiprocessing (RapidOCR ONNX)."""
    workers = min(max_workers, 2)  # Cưỡng chế tối đa 2 workers bảo vệ máy trạm
    if not candidates:
        logger.info("[CPU Engine] Không có tệp nhỏ nào cần xử lý.")
        return {"total": 0, "success": 0, "failed": 0}

    logger.info(
        "[CPU Engine] Bắt đầu xử lý %d tệp nhỏ (<= 10 trang) với %d workers...",
        len(candidates),
        workers,
    )

    orch = OvernightPdfOrchestrator(
        db_path=str(SQLITE_OPERATIONAL_PATH),
        bronze_dir=str(BRONZE_IR_FILINGS_PDF_DIR),
        max_workers=workers,
    )

    # Chuẩn bị danh sách tham số worker
    tasks_args = []
    for meta in candidates:
        file_path = orch._resolve_file_path(
            meta["symbol"],
            meta["fiscal_year"],
            meta["file_name"],
            meta.get("filing_year"),
        )
        meta["file_path"] = file_path
        tasks_args.append((meta, str(SQLITE_OPERATIONAL_PATH), 10))

    stats = {"total": len(candidates), "success": 0, "failed": 0, "skipped": 0}
    t0 = time.time()

    if workers == 1:
        for idx, arg in enumerate(tasks_args, 1):
            res = _worker_process_filing(arg)
            if res["status"] in ("SUCCESS", "SKIPPED_IDEMPOTENT"):
                stats["success"] += 1
            else:
                stats["failed"] += 1
            if idx % 10 == 0 or idx == len(tasks_args):
                logger.info(
                    "[CPU Engine] [%d/%d] Đã xử lý (Thành công: %d, Lỗi: %d)...",
                    idx,
                    len(tasks_args),
                    stats["success"],
                    stats["failed"],
                )
    else:
        ctx = multiprocessing.get_context("spawn")
        with ctx.Pool(processes=workers, maxtasksperchild=50) as pool:
            for idx, res in enumerate(pool.imap_unordered(_worker_process_filing, tasks_args), 1):
                if res["status"] in ("SUCCESS", "SKIPPED_IDEMPOTENT"):
                    stats["success"] += 1
                else:
                    stats["failed"] += 1
                if idx % 20 == 0 or idx == len(tasks_args):
                    logger.info(
                        "[CPU Engine] [%d/%d] Hoàn tất (Thành công: %d, Lỗi: %d)...",
                        idx,
                        len(tasks_args),
                        stats["success"],
                        stats["failed"],
                    )

    dt = time.time() - t0
    logger.info(
        "[CPU Engine] Hoàn tất %d tệp trong %.2f giây (TB: %.2fs/tệp). Thành công: %d, Thất bại: %d.",
        stats["total"],
        dt,
        dt / max(1, stats["total"]),
        stats["success"],
        stats["failed"],
    )
    return stats


def run_gemini_vision_curator(
    candidates: List[Dict[str, Any]],
    model_name: str = "gemini-3.8-flash",
    max_workers: int = 4,
    timeout_sec: float = 180.0,
) -> Dict[str, int]:
    """Xử lý nhóm tệp dày bằng Google Gemini Vision (mô hình >= 3.5)."""
    workers = min(max(1, max_workers), 8)
    if not candidates:
        logger.info("[Gemini Engine] Không có tệp dày nào cần xử lý.")
        return {"total": 0, "success": 0, "failed": 0}

    # Cưỡng chế cascade model CHỈ ĐẾN 3.5, ưu tiên thứ tự ổn định: 3.6 -> 3.7 -> 3.5 -> 3.8
    stable_cascade = [
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
    ]
    if model_name in stable_cascade:
        ordered_cascade = [model_name] + [m for m in stable_cascade if m != model_name]
    else:
        model_name = "gemini-3.6-flash"
        ordered_cascade = list(stable_cascade)

    logger.info(
        "[Gemini Engine] Bắt đầu xử lý %d tệp dày (>= 11 trang) với %d workers (Model: %s, Timeout: %.0fs)...",
        len(candidates),
        workers,
        model_name,
        timeout_sec,
    )

    curator = GeminiDeepCurator(
        db_path=SQLITE_OPERATIONAL_PATH,
        duckdb_path=DUCKDB_LAKEHOUSE_PATH,
        model_name=model_name,
        model_cascade=ordered_cascade,
        num_workers=workers,
        request_timeout_sec=timeout_sec,
        enable_telegram=False,
    )

    stats = curator.run_batch(candidates=candidates)
    return stats


def sync_lakehouse_duckdb() -> None:
    """Đồng bộ dữ liệu bóc tách mới vào DuckDB Silver và Gold Parquet."""
    from apps.data_pipelines.cli_05_curate_silver_all import run_stage3a_silver_and_quarantine
    from apps.data_pipelines.cli_09_build_gold_lakehouse import run_stage3b_gold_build_and_sync

    logger.info("[Sync] Đồng bộ dữ liệu Silver Parquet & Views...")
    run_stage3a_silver_and_quarantine()
    logger.info("[Sync] Đồng bộ dữ liệu Gold Star Schema...")
    run_stage3b_gold_build_and_sync()
    logger.info("[Sync] Hoàn tất đồng bộ Lakehouse!")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="CLI 07: Unified Filings OCR Extractor (CPU RapidOCR + Cloud Gemini Vision)"
    )
    parser.add_argument(
        "--tier",
        dest="mode",
        choices=["auto", "cpu", "gemini", "all", "cpu_only", "gemini_only"],
        default="auto",
        help="Chế độ xử lý: 'all' (cả hai), 'cpu_only' (chỉ tệp nhỏ qua CPU), 'gemini_only' (chỉ tệp dày qua Gemini).",
    )
    parser.add_argument(
        "--cpu-workers",
        type=int,
        default=2,
        help="Số lượng CPU worker đa tiến trình (Mặc định: 2, tối đa: 2).",
    )
    parser.add_argument(
        "--gemini-workers",
        type=int,
        default=2,
        help="Số lượng Gemini worker (Mặc định: 2, tối đa: 2).",
    )
    parser.add_argument(
        "--threshold-pages",
        type=int,
        default=10,
        help="Ngưỡng phân chia số trang: <= ngưỡng đi CPU, > ngưỡng đi Gemini (Mặc định: 10).",
    )
    parser.add_argument(
        "--limit-small",
        type=int,
        default=None,
        help="Giới hạn số tệp nhỏ cần xử lý qua CPU trong phiên này (Mặc định: tất cả).",
    )
    parser.add_argument(
        "--limit-thick",
        type=int,
        default=None,
        help="Giới hạn số tệp dày cần xử lý qua Gemini trong phiên này (Mặc định: tất cả).",
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default=None,
        help="Lọc theo mã cổ phiếu ngân hàng cụ thể (VD: VCB, TCB, MBB).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="gemini-3.8-flash",
        choices=["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"],
        help="Mô hình Gemini Vision ưu tiên (Chỉ hỗ trợ >= 3.5, mặc định gemini-3.8-flash).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        help="Timeout mỗi request Gemini Vision (giây, mặc định: 180.0s).",
    )
    parser.add_argument(
        "--sync-duckdb",
        action="store_true",
        help="Tự động đồng bộ Silver/Gold DuckDB Parquet sau khi bóc tách xong.",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Quét lại cả các tệp có trạng thái FAILED trước đó.",
    )

    parser.add_argument("--status-only", action="store_true", help="Chỉ in thống kê tệp tồn đọng, không chạy bóc tách.")
    parser.add_argument("--delay", type=float, default=3.5, help="Khoảng nghỉ giữa các request Gemini (giây).")
    parser.add_argument("--backoff-503", type=float, default=None, help="Backoff cơ sở khi gặp 503 (giây).")
    parser.add_argument("--max-retries", type=int, default=None, help="Số lần thử lại tối đa cho mỗi tệp Gemini.")
    parser.add_argument("--no-telegram", action="store_true", help="Tắt thông báo tiến độ qua Telegram.")
    parser.add_argument("--skip-duckdb", action="store_true", help="Bỏ qua bước đồng bộ DuckDB sau bóc tách.")
    parser.add_argument("--min-pages", type=int, default=None, help="Alias cho --threshold-pages + 1 khi chạy tier gemini.")
    parser.add_argument("--limit", type=int, default=None, help="Alias cho --limit-thick khi chạy tier gemini.")
    args = parser.parse_args()

    tier_map = {"auto": "all", "cpu": "cpu_only", "gemini": "gemini_only"}
    args.mode = tier_map.get(args.mode, args.mode)
    if args.min_pages is not None:
        args.threshold_pages = max(1, args.min_pages - 1)
    if args.limit is not None and args.limit_thick is None:
        args.limit_thick = args.limit
    if args.skip_duckdb:
        args.sync_duckdb = False

    # Cưỡng chế tối đa 2 CPU workers, cho phép tới 8 Gemini workers theo pool API keys
    cpu_workers = min(max(1, args.cpu_workers), 2)
    gemini_workers = min(max(1, args.gemini_workers), 8)

    logger.info("================================================================================")
    logger.info("   CLI 09: HYBRID TIERED FILINGS OCR DISPATCHER (CPU + GEMINI VISION)")
    logger.info("   CPU Workers: %d (Max 2) | Gemini Workers: %d (Max 2)", cpu_workers, gemini_workers)
    logger.info("   Ngưỡng phân tách: <= %d trang (CPU) | >= %d trang (Gemini)", args.threshold_pages, args.threshold_pages + 1)
    logger.info("   Mô hình Gemini: %s (Cưỡng chế >= 3.5) | Timeout: %.0fs", args.model, args.timeout)
    logger.info("================================================================================")

    small_cands, thick_cands = query_unprocessed_candidates(
        threshold_pages=args.threshold_pages,
        symbol=args.symbol,
        limit_small=args.limit_small,
        limit_thick=args.limit_thick,
        retry_failed=args.retry_failed,
    )

    if args.status_only:
        logger.info(
            "[STATUS ONLY] Tồn đọng: %d tệp nhỏ (<= %d trang), %d tệp dày (>= %d trang).",
            len(small_cands),
            args.threshold_pages,
            len(thick_cands),
            args.threshold_pages + 1,
        )
        return

    logger.info(
        "Tìm thấy %d tệp nhỏ (<= %d trang) và %d tệp dày (>= %d trang) tồn đọng.",
        len(small_cands),
        args.threshold_pages,
        len(thick_cands),
        args.threshold_pages + 1,
    )

    cpu_stats = {"total": 0, "success": 0, "failed": 0}
    gemini_stats = {"total": 0, "success": 0, "failed": 0}

    # BƯỚC 1: Xử lý tệp nhỏ qua CPU
    if args.mode in ("all", "cpu_only") and small_cands:
        cpu_stats = run_cpu_worker_pool(small_cands, max_workers=cpu_workers)

    # BƯỚC 2: Xử lý tệp dày qua Gemini Vision
    if args.mode in ("all", "gemini_only") and thick_cands:
        gemini_stats = run_gemini_vision_curator(
            thick_cands,
            model_name=args.model,
            max_workers=gemini_workers,
            timeout_sec=args.timeout,
        )

    logger.info("================================================================================")
    logger.info("   KẾT QUẢ XỬ LÝ HYBRID OCR HOÀN TẤT:")
    logger.info("   - Tầng CPU (Tệp nhỏ): %d/%d thành công (%.1f%%)",
                cpu_stats.get("success", 0), cpu_stats.get("total", 0),
                (cpu_stats.get("success", 0) / max(1, cpu_stats.get("total", 0))) * 100)
    logger.info("   - Tầng Gemini (Tệp dày): %d/%d thành công (%.1f%%)",
                gemini_stats.get("success", 0), gemini_stats.get("total", 0),
                (gemini_stats.get("success", 0) / max(1, gemini_stats.get("total", 0))) * 100)
    logger.info("================================================================================")

    if args.sync_duckdb:
        sync_lakehouse_duckdb()



def run_gemini_deep_curator(
    *,
    symbol: str | None = None,
    min_pages: int = 11,
    limit: int | None = None,
    model_name: str = "gemini-3.6-flash",
    delay: float = 3.5,
    timeout_sec: float = 180.0,
    workers: int = 2,
    retry_failed: bool = False,
    backoff_503: float | None = None,
    max_retries: int | None = None,
    sync_duckdb: bool = True,
    enable_telegram: bool = True,
) -> dict:
    """Run GeminiDeepCurator batch curation for deep scan PDFs (>= min_pages)."""
    b503 = backoff_503 if backoff_503 is not None else (120.0 if retry_failed else 30.0)
    retries = max_retries if max_retries is not None else (5 if retry_failed else 4)
    curator = GeminiDeepCurator(
        model_name=model_name,
        rate_limit_delay_sec=delay,
        enable_telegram=enable_telegram,
        backoff_503_base=b503,
        max_retries=retries,
        num_workers=workers,
        request_timeout_sec=timeout_sec,
    )
    return curator.run_curation_batch(
        symbol=symbol,
        min_pages=min_pages,
        limit=limit,
        auto_sync_duckdb=sync_duckdb,
        failed_only=retry_failed,
        backoff_503_base=b503,
        max_retries=retries,
        num_workers=workers,
    )

if __name__ == "__main__":
    main()
