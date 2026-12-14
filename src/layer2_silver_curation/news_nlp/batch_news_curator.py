"""Tiến trình Batch Reprocessor NLP V2 cho kho dữ liệu tin tức Lakehouse (TASK-NLP-V2).

Tuân thủ nghiêm ngặt các nguyên tắc kỹ thuật:
1. Đọc an toàn từ bảng `news` thô trong DuckDB/SQLite.
2. Áp dụng cơ chế Fallback Content (xử lý 1,003 bài rỗng content).
3. Phân tầng tín hiệu 3 Cấp (Tier 1 Direct, Tier 2 Analytical, Tier 3 Macro).
4. Áp dụng Rule-Engine Expectation Gap, Negation Inversion, Rumor Clarification.
5. Tận dụng kiến trúc Multiprocessing (6 CPU workers) xử lý song song 87,687 bài báo dưới 4 phút.
6. Lưu vào bảng mới `silver_news_sentiment_v2` (bảo toàn 100% dữ liệu cũ).
7. Xuất bảng báo cáo đối soát thống kê định lượng.
"""

import os
import sys
import time
import math
import duckdb
import sqlite3
import pandas as pd
from typing import List, Dict, Any, Tuple, Optional
from datetime import datetime, timezone
from concurrent.futures import ProcessPoolExecutor, as_completed

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from src.layer2_silver_curation.news_nlp.simhash_deduplicator import RobustNlpPipeline, SignalTier, ProcessedArticle


def init_silver_v2_schema(duck_path: str, sqlite_path: str) -> None:
    """Tạo bảng silver_news_sentiment_v2 trong cả DuckDB và SQLite nếu chưa tồn tại."""
    schema_sql = """
    CREATE TABLE IF NOT EXISTS silver_news_sentiment_v2 (
        article_id VARCHAR,
        ticker VARCHAR,
        published_at VARCHAR,
        title VARCHAR,
        summary VARCHAR,
        source VARCHAR,
        url VARCHAR,
        image_url VARCHAR,
        signal_tier VARCHAR,
        signal_weight DOUBLE,
        text_source VARCHAR,
        sentiment_score DOUBLE,
        sentiment_label VARCHAR,
        sentiment_confidence DOUBLE,
        activated_keywords VARCHAR,
        expectation_flag VARCHAR,
        _processed_at VARCHAR,
        PRIMARY KEY (article_id, ticker)
    )
    """
    
    # 1. SQLite
    if os.path.exists(sqlite_path):
        conn = sqlite3.connect(sqlite_path)
        conn.execute(schema_sql.replace("VARCHAR", "TEXT").replace("DOUBLE", "REAL"))
        conn.commit()
        conn.close()

    # 2. DuckDB
    if os.path.exists(duck_path):
        dconn = duckdb.connect(duck_path)
        dconn.execute(schema_sql)
        dconn.close()


def process_article_chunk(chunk_records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Worker function xử lý độc lập một chunk bài báo cho ProcessPoolExecutor."""
    pipeline = RobustNlpPipeline()
    now_iso = datetime.now(timezone.utc).isoformat()
    rows = []
    chunk_stats = {
        "records_generated": 0,
        "by_tier": {},
        "by_label": {},
        "by_text_source": {},
        "by_flag": {}
    }

    for row in chunk_records:
        art_dict = {
            "article_id": row["article_id"],
            "title": row["title"],
            "summary": row["summary"],
            "content": row["content"],
            "published_at": row["published_at"],
            "source": row["source"],
            "url": row["url"],
            "image_url": row["image_url"],
        }
        results = pipeline.process_single_article(art_dict)
        for res in results:
            chunk_stats["records_generated"] += 1
            chunk_stats["by_tier"][res.signal_tier] = chunk_stats["by_tier"].get(res.signal_tier, 0) + 1
            chunk_stats["by_label"][res.sentiment_label] = chunk_stats["by_label"].get(res.sentiment_label, 0) + 1
            chunk_stats["by_text_source"][res.text_source] = chunk_stats["by_text_source"].get(res.text_source, 0) + 1
            chunk_stats["by_flag"][res.expectation_flag] = chunk_stats["by_flag"].get(res.expectation_flag, 0) + 1

            rows.append({
                "article_id": str(res.article_id),
                "ticker": str(res.ticker),
                "published_at": str(row["published_at"] or ""),
                "title": str(row["title"] or "")[:500],
                "summary": str(row["summary"] or "")[:1000],
                "source": str(row["source"] or ""),
                "url": str(row["url"] or ""),
                "image_url": str(row["image_url"] or ""),
                "signal_tier": str(res.signal_tier),
                "signal_weight": float(res.signal_weight),
                "text_source": str(res.text_source),
                "sentiment_score": float(res.sentiment_score),
                "sentiment_label": str(res.sentiment_label),
                "sentiment_confidence": float(res.sentiment_confidence),
                "activated_keywords": "; ".join(res.activated_keywords[:10]),
                "expectation_flag": str(res.expectation_flag),
                "_processed_at": now_iso
            })

    return rows, chunk_stats


def run_batch_reprocessor(
    limit: Optional[int] = None,
    chunk_size: int = 3000,
    max_workers: int = 6,
    duck_path: str = "data/banking_lakehouse.duckdb",
    sqlite_path: str = "data/_catalog_and_state/operational_db/banking_database.sqlite"
) -> Dict[str, Any]:
    """Chạy tiến trình bóc tách và phân tầng NLP V2 song song trên toàn bộ kho bài báo thô."""
    init_silver_v2_schema(duck_path, sqlite_path)

    dconn = duckdb.connect(duck_path, read_only=True)
    query = """
        SELECT 
            _id as article_id,
            title,
            summary,
            content,
            published_at,
            source,
            url,
            image_url
        FROM news
        ORDER BY published_at DESC
    """
    if limit:
        query += f" LIMIT {limit}"

    print(f"[*] Đang tải dữ liệu bài báo từ {duck_path}...")
    t0 = time.time()
    df_raw = dconn.execute(query).fetchdf()
    dconn.close()
    load_time = time.time() - t0
    total_articles = len(df_raw)
    print(f"[+] Đã tải {total_articles:,} bài báo thô trong {load_time:.2f} giây.")

    records = df_raw.to_dict("records")
    del df_raw

    # Chia nhỏ thành các chunks
    chunks = [records[i:i + chunk_size] for i in range(0, total_articles, chunk_size)]
    total_chunks = len(chunks)
    print(f"[*] Phân bổ {total_articles:,} bài thành {total_chunks} chunks ({chunk_size:,} bài/chunk) cho {max_workers} worker processes...")

    # Thống kê tổng hợp
    stats = {
        "total_raw": total_articles,
        "total_records_generated": 0,
        "by_tier": {
            SignalTier.TIER_1_DIRECT.value: 0,
            SignalTier.TIER_2_ANALYTICAL.value: 0,
            SignalTier.TIER_3_MACRO.value: 0,
        },
        "by_label": {
            "VERY_POSITIVE": 0,
            "POSITIVE": 0,
            "NEUTRAL": 0,
            "NEGATIVE": 0,
            "VERY_NEGATIVE": 0,
        },
        "by_text_source": {
            "FULL_BODY": 0,
            "TITLE_AND_SUMMARY_FALLBACK": 0,
            "TITLE_ONLY_FALLBACK": 0,
        },
        "by_flag": {
            "NORMAL": 0,
            "EXPECTATION_GAP_OVERRIDDEN": 0,
            "NEGATION_INVERTED": 0,
            "RUMOR_CLARIFIED": 0,
        }
    }

    all_processed_rows: List[Dict[str, Any]] = []
    t_start_nlp = time.time()
    completed_chunks = 0
    processed_count = 0

    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        future_to_chunk_idx = {
            executor.submit(process_article_chunk, chunk): idx for idx, chunk in enumerate(chunks)
        }

        for future in as_completed(future_to_chunk_idx):
            chunk_idx = future_to_chunk_idx[future]
            chunk_size_actual = len(chunks[chunk_idx])
            processed_count += chunk_size_actual
            completed_chunks += 1

            rows, chunk_stats = future.result()
            all_processed_rows.extend(rows)

            # Cập nhật thống kê
            stats["total_records_generated"] += chunk_stats["records_generated"]
            for k, v in chunk_stats["by_tier"].items():
                stats["by_tier"][k] = stats["by_tier"].get(k, 0) + v
            for k, v in chunk_stats["by_label"].items():
                stats["by_label"][k] = stats["by_label"].get(k, 0) + v
            for k, v in chunk_stats["by_text_source"].items():
                stats["by_text_source"][k] = stats["by_text_source"].get(k, 0) + v
            for k, v in chunk_stats["by_flag"].items():
                stats["by_flag"][k] = stats["by_flag"].get(k, 0) + v

            elapsed = time.time() - t_start_nlp
            rate = processed_count / elapsed if elapsed > 0 else 0
            pct = (processed_count / total_articles) * 100
            print(f"[*] Tiến độ: {processed_count:,} / {total_articles:,} bài ({pct:.1f}%) | Chunk {completed_chunks}/{total_chunks} | Tốc độ: {rate:.0f} bài/s...")

    nlp_time = time.time() - t_start_nlp
    rate_final = total_articles / nlp_time if nlp_time > 0 else 0
    print(f"\n[+] Hoàn tất xử lý NLP song song {total_articles:,} bài trong {nlp_time:.2f}s ({nlp_time/60:.2f} phút). Tốc độ đạt: {rate_final:.0f} bài/s.")
    print(f"[+] Sinh ra tổng cộng {stats['total_records_generated']:,} bản ghi tín hiệu có cấu trúc.")

    # Lưu trữ đồng bộ vào DuckDB và SQLite
    if all_processed_rows:
        print("[*] Đang chuyển đổi sang DataFrame và lưu trữ vào DuckDB...")
        t_save0 = time.time()
        df_out = pd.DataFrame(all_processed_rows)

        dconn_write = duckdb.connect(duck_path)
        dconn_write.execute("INSERT OR REPLACE INTO silver_news_sentiment_v2 SELECT * FROM df_out")
        dconn_write.close()
        print(f"[+] Đã ghi xong DuckDB trong {time.time() - t_save0:.2f}s.")

        if os.path.exists(sqlite_path):
            print("[*] Đang lưu trữ đồng bộ vào SQLite...")
            t_sql0 = time.time()
            sconn = sqlite3.connect(sqlite_path)
            cur = sconn.cursor()
            cols = list(all_processed_rows[0].keys())
            placeholders = ", ".join(["?"] * len(cols))
            sql_insert = f"INSERT OR REPLACE INTO silver_news_sentiment_v2 ({', '.join(cols)}) VALUES ({placeholders})"
            
            # Ghi theo batch 10,000 dòng để tối ưu SQLite IO
            batch_insert_size = 10000
            data_tuples = [tuple(r[c] for c in cols) for r in all_processed_rows]
            for b_idx in range(0, len(data_tuples), batch_insert_size):
                cur.executemany(sql_insert, data_tuples[b_idx:b_idx + batch_insert_size])
                sconn.commit()
            sconn.close()
            print(f"[+] Đã ghi xong SQLite trong {time.time() - t_sql0:.2f}s.")

    return stats


if __name__ == "__main__":
    run_all = "--sample" not in sys.argv
    sample_limit = None if run_all else 5000
    if run_all:
        print("=== KHỞI ĐỘNG TIẾN TRÌNH XỬ LÝ TOÀN BỘ 87,687 BÀI BÁO THÔ (FULL BATCH RUN) ===")
    else:
        print(f"=== CHẠY KIỂM THỬ MẪU {sample_limit:,} BÀI BÁO ===")

    stats = run_batch_reprocessor(limit=sample_limit, max_workers=6)
    print("\n=== THỐNG KÊ KẾT QUẢ ĐỐI SOÁT NLP V2 TOÀN BỘ KHO DỮ LIỆU ===")
    import json
    print(json.dumps(stats, indent=2, ensure_ascii=False))
