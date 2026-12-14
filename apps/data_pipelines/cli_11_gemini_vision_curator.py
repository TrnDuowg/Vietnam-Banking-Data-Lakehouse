# -*- coding: utf-8 -*-
"""
cli_11_gemini_vision_curator.py
-------------------------------
CLI Stage 3B: Bóc tách chuyên sâu các tệp PDF scan dày (>10 trang) và tài liệu ĐHĐCĐ/HĐQT phức tạp
bằng Google Gemini 3.8 Flash (Interactions API + Files API Resumable Streaming).

Tự động đồng bộ kết quả vào:
- SQLite: `silver_filing_summary` & `silver_filing_extracted_content`
- DuckDB: `silver.filing_governance_summary` & `silver.filing_ocr_pages`
- ZSTD Parquet: `data/03_silver_curated/...`
"""

import argparse
import os
import sys
from pathlib import Path

# UTF-8 trên Windows console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Tự động nạp .env
env_path = REPO_ROOT / ".env"
if env_path.exists():
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

from src.layer2_silver_curation.filings_ocr.gemini_deep_curator import GeminiDeepCurator


def main():
    parser = argparse.ArgumentParser(
        description="Pipeline Stage 3B: Gemini 3.8 Flash Deep Curator for thick banking scan filings."
    )
    parser.add_argument(
        "--symbol",
        type=str,
        default=None,
        help="Lọc theo mã cổ phiếu ngân hàng (VD: VCB, TCB, VBB, CTG...)."
    )
    parser.add_argument(
        "--min-pages",
        type=int,
        default=11,
        help="Ngưỡng số trang tối thiểu để kích hoạt bóc tách chuyên sâu (Mặc định: 11 trang)."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Số lượng tệp tối đa cần bóc tách trong lượt chạy này (Mặc định: Toàn bộ)."
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=3.5,
        help="Thời gian nghỉ (giây) giữa các request để đảm bảo an toàn hạn ngạch 15 RPM (Mặc định: 3.5s)."
    )
    parser.add_argument(
        "--status-only",
        action="store_true",
        help="Chỉ hiển thị thống kê số lượng tệp cần bóc tách mà không thực thi bóc tách."
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Chế độ quét vét (Retry Pass): Chỉ bóc tách lại các tệp có trạng thái FAILED."
    )
    parser.add_argument(
        "--backoff-503",
        type=float,
        default=None,
        help="Thời gian chờ cơ sở (giây) khi gặp lỗi cụm Google 503 (Mặc định: 120s khi quét vét, 30s khi chạy thường)."
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=None,
        help="Số lần thử tối đa cho mỗi tệp scan (Mặc định: 5 khi quét vét, 4 khi chạy thường)."
    )
    parser.add_argument(
        "--skip-duckdb",
        action="store_true",
        help="Bỏ qua bước đồng bộ DuckDB sau khi bóc tách xong."
    )
    parser.add_argument(
        "--model",
        type=str,
        default="gemini-3.6-flash",
        choices=["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.8-flash", "gemini-3.7-flash"],
        help="Mô hình Gemini Vision ưu tiên hàng đầu (Mặc định: gemini-3.6-flash, tự động cascade xuống 3.5 -> 3.8 -> 3.7)."
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=2,
        help="Số lượng luồng xử lý song song độc lập theo Account (Mặc định: 2 workers)."
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        help="Thời gian chờ tối đa cho mỗi request bóc tách tệp scan (Mặc định: 180.0s)."
    )
    parser.add_argument(
        "--no-telegram",
        action="store_true",
        help="Tắt chức năng gửi báo cáo tiến độ qua Telegram (Mặc định: Bật)."
    )

    args = parser.parse_args()

    mode_label = "RETRY PASS (VÒNG QUÉT VÉT FAILED)" if args.retry_failed else "CHẠY MỚI / TIẾP TỤC"
    backoff_503 = args.backoff_503 if args.backoff_503 is not None else (120.0 if args.retry_failed else 30.0)
    retries = args.max_retries if args.max_retries is not None else (5 if args.retry_failed else 4)

    print("\n" + "=" * 75)
    print(f"🚀 PIPELINE STAGE 3B: GEMINI VISION CURATOR ({args.model.upper()})")
    print(f"📌 Chế độ: {mode_label} | Workers: {args.workers} | Timeout: {args.timeout}s | Backoff 503: {backoff_503}s | Max Retries: {retries}")
    print("=" * 75)

    curator = GeminiDeepCurator(
        model_name=args.model,
        rate_limit_delay_sec=args.delay,
        enable_telegram=not args.no_telegram,
        backoff_503_base=backoff_503,
        max_retries=retries,
        num_workers=args.workers,
        request_timeout_sec=args.timeout
    )

    if args.status_only:
        candidates = curator.get_candidates(
            symbol=args.symbol,
            min_pages=args.min_pages,
            limit=args.limit,
            failed_only=args.retry_failed
        )
        print(f"\n📊 BÁO CÁO TRẠNG THÁI TÀI LIỆU CẦN BÓC TÁCH (failed_only={args.retry_failed}):")
        print(f"   • Tổng số tệp scan dày (>= {args.min_pages} trang): {len(candidates)} tệp")
        if candidates:
            # Thống kê theo ngân hàng
            by_symbol = {}
            for c in candidates:
                sym = c["symbol"]
                by_symbol[sym] = by_symbol.get(sym, 0) + 1
            print("   • Phân bổ theo ngân hàng:")
            for sym, count in sorted(by_symbol.items(), key=lambda x: x[1], reverse=True):
                print(f"     - {sym}: {count} tệp")
            print(f"\n   📄 Top 5 tệp dày nhất:")
            for c in candidates[:5]:
                print(f"     - [{c['symbol']}] {c['file_name']} ({c['total_pages']} trang)")
        print("\n" + "=" * 75 + "\n")
        return

    # Thực thi mẻ bóc tách
    stats = curator.run_curation_batch(
        symbol=args.symbol,
        min_pages=args.min_pages,
        limit=args.limit,
        auto_sync_duckdb=not args.skip_duckdb,
        failed_only=args.retry_failed,
        backoff_503_base=backoff_503,
        max_retries=retries,
        num_workers=args.workers
    )

    print("\n" + "=" * 75)
    print("🎉 HOÀN TẤT LƯỢT CHẠY GEMINI DEEP CURATION!")
    print(f"📊 Kết quả: Tổng {stats['total']} tệp | Thành công: {stats['success']} | Thất bại: {stats['failed']}")
    print("=" * 75 + "\n")


if __name__ == "__main__":
    main()

