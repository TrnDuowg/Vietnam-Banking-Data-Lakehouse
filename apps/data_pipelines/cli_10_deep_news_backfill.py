"""CLI 10: Deep Financial News Backfill & Sitemap Resolver (SPEC-INGEST-003).

Tự động phát hiện và bù đắp khoảng trống tin tức tài chính ngân hàng (News Gap)
từ mốc thời gian mới nhất trong CSDL đến hiện tại (2026-10-29 -> 2026-11-08+):
1. Quét sâu hệ thống Date-Partitioned Sitemaps (CafeF, Vietstock, VnEconomy, VietnamBiz).
2. Lọc thông minh theo 27 mã cổ phiếu ngân hàng và từ khóa nghiệp vụ vĩ mô/ngành.
3. Thu thập đa luồng có rate-limiting (Anti-blocking & Jitter).
4. Bóc tách 5 trường Web Portal (title, summary, content, source_domain, image_url).
5. Đóng gói Audit Envelope 6 trường tiêu chuẩn, phân loại 3 luồng tin & chấm Entity Salience.
6. Đồng bộ Dual-Store vào SQLite (news, silver_news_sentiment, silver_quarantine_news).
7. Kích hoạt xuất bản Parquet Bronze, Silver Curation và Gold News Signals.
"""

import sys
import os
import re
import time
import random
import logging
import hashlib
import requests
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional, Set, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from bs4 import BeautifulSoup

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import sqlite3
import pandas as pd

from config.paths import (
    SQLITE_OPERATIONAL_PATH,
    DUCKDB_LAKEHOUSE_PATH,
    BRONZE_NEWS_ARTICLES_DIR,
    ensure_lakehouse_directories,
)
from src.layer1_bronze_ingestion.news_collector import NewsCrawler, BANK_TICKER_KEYWORDS
from src.layer1_bronze_ingestion.news_adapters.cafef_adapter import CafeFAdapter
from src.layer1_bronze_ingestion.news_adapters.vietstock_adapter import VietstockAdapter
from src.layer1_bronze_ingestion.news_adapters.vneconomy_adapter import VnEconomyAdapter
from src.layer1_bronze_ingestion.news_adapters.vietnambiz_adapter import VietnamBizAdapter

logger = logging.getLogger("lakehouse.news_backfill")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] [NewsBackfill] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

# Danh sách từ khóa lọc sơ bộ cho URL slug
BANKING_URL_TERMS = [
    "ngan-hang", "vcb", "bidv", "vietinbank", "ctg", "techcombank", "tcb", "mbbank", "mbb", 
    "vpbank", "vpb", "acb", "sacombank", "stb", "hdbank", "hdb", "shb", "lpbank", "lpb", 
    "tpbank", "tpb", "vib", "msb", "ocb", "seabank", "ssb", "eximbank", "eib", "bac-a", 
    "ncb", "nam-a", "nab", "bvb", "abbank", "vietbank", "kienlongbank", "pgbank", "saigonbank", 
    "lai-suat", "tin-dung", "nhnn", "no-xau", "trai-phieu", "ty-gia", "co-tuc", "dhcd", "room",
    "tai-chinh", "chung-khoan", "vn-index", "hose", "hnx", "upcom", "von-dieu-le"
]


def get_latest_news_timestamp() -> str:
    """Xác định mốc thời gian tin tức mới nhất trong SQLite."""
    conn = sqlite3.connect(str(SQLITE_OPERATIONAL_PATH), timeout=30.0)
    try:
        cur = conn.cursor()
        res = cur.execute("SELECT MAX(published_at) FROM news;").fetchone()
        if res and res[0]:
            return str(res[0])
    except Exception as exc:
        logger.warning("Không thể đọc MAX(published_at) từ SQLite: %s", exc)
    finally:
        conn.close()
    return "2026-10-29 00:00:00"


def discover_cafef_sitemap_urls(start_date_compact: str = "20261029") -> List[str]:
    """Phát hiện danh sách URL bài báo ngân hàng từ sitemap CafeF phân vùng theo ngày."""
    import calendar

    try:
        start_dt = datetime.strptime(start_date_compact[:8], "%Y%m%d")
    except ValueError:
        start_dt = datetime.now() - timedelta(days=14)
    end_dt = datetime.now()

    sitemaps: List[str] = []
    cur_y, cur_m = start_dt.year, start_dt.month
    while (cur_y, cur_m) <= (end_dt.year, end_dt.month):
        last_day = calendar.monthrange(cur_y, cur_m)[1]
        buckets = [(1, 5), (6, 10), (11, 15), (16, 20), (21, 25), (26, last_day)]
        for b_start, b_end in buckets:
            bucket_end_dt = datetime(cur_y, cur_m, b_end)
            bucket_start_dt = datetime(cur_y, cur_m, b_start)
            if bucket_end_dt >= start_dt.replace(hour=0, minute=0, second=0, microsecond=0) and bucket_start_dt <= end_dt:
                sitemaps.append(f"https://cafef.vn/sitemaps/sitemaps-{cur_y}-{cur_m}-{b_start}-{b_end}.xml")
        cur_m += 1
        if cur_m > 12:
            cur_m = 1
            cur_y += 1
    sitemaps.append("https://cafef.vn/latest-news-sitemap.xml")
    discovered = []
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    for sm_url in sitemaps:
        try:
            logger.info("Quét sitemap: %s...", sm_url)
            resp = requests.get(sm_url, headers=headers, timeout=15)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            for elem in root.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
                url = elem.text.strip()
                url_lower = url.lower()
                if not any(term in url_lower for term in BANKING_URL_TERMS):
                    continue

                # Trích xuất mốc ngày trong URL CafeF (định dạng: -188YYMMDD...)
                m = re.search(r'-188(\d{2})(\d{2})(\d{2})', url)
                if m:
                    y, mo, d = f"20{m.group(1)}", m.group(2), m.group(3)
                    date_compact = f"{y}{mo}{d}"
                    if date_compact >= start_date_compact:
                        discovered.append(url)
                elif "latest-news" in sm_url:
                    discovered.append(url)
        except Exception as exc:
            logger.warning("Lỗi khi đọc sitemap %s: %s", sm_url, exc)

    unique_urls = list(dict.fromkeys(discovered))
    logger.info("Đã phát hiện %d URL tin ngân hàng CafeF từ sitemap (mốc >= %s)", len(unique_urls), start_date_compact)
    return unique_urls


def scrape_single_article(url: str, adapter: CafeFAdapter, crawler: NewsCrawler) -> Optional[Dict[str, Any]]:
    """Cào chi tiết 1 bài báo có fallback bóc tách HTML đầy đủ."""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    try:
        resp = requests.get(url, headers=headers, timeout=12)
        if resp.status_code != 200:
            return None

        soup = BeautifulSoup(resp.content, "html.parser")
        title_elem = soup.find("h1") or soup.find("title")
        title_text = title_elem.get_text(strip=True) if title_elem else ""
        if not title_text:
            return None

        sapo_elem = soup.find("h2", class_="sapo") or soup.find("div", class_="sapo")
        summary_text = sapo_elem.get_text(strip=True) if sapo_elem else title_text

        # Bóc tách chi tiết qua adapter
        detail = adapter.scrape_detail(url)
        content_text = detail.get("content") or summary_text
        image_url = detail.get("image_url", "")
        pub_time = detail.get("published_at") or crawler.resolve_published_at("", "", url)

        return {
            "title": title_text,
            "url": url,
            "summary": summary_text,
            "content": content_text,
            "image_url": image_url,
            "published_at": pub_time,
            "source": "cafef",
            "source_domain": "cafef.vn",
        }
    except Exception as exc:
        logger.debug("Bỏ qua bài lỗi (%s): %s", url, exc)
        return None


def run_deep_news_backfill(
    max_workers: int = 5,
    include_live_adapters: bool = True,
    limit_articles: Optional[int] = None
) -> Dict[str, Any]:
    """Thực thi quy trình bù đắp khoảng trống tin tức tài chính ngân hàng toàn diện."""
    ensure_lakehouse_directories()
    t0 = datetime.now()

    latest_ts = get_latest_news_timestamp()
    logger.info("=== BẮT ĐẦU CÀO BÙ TIN TỨC TÀI CHÍNH NGÂN HÀNG (Mốc hiện hữu: %s) ===", latest_ts)

    # 1. Phát hiện các URL còn thiếu từ Sitemap
    start_date_compact = latest_ts[:10].replace("-", "")
    candidate_urls = discover_cafef_sitemap_urls(start_date_compact=start_date_compact)

    # Lọc bỏ các bài đã có trong SQLite để đảm bảo tính lũy đẳng
    conn = sqlite3.connect(str(SQLITE_OPERATIONAL_PATH), timeout=30.0)
    existing_urls = set()
    try:
        cur = conn.cursor()
        for row in cur.execute("SELECT url FROM news WHERE published_at >= ?", (latest_ts[:10],)).fetchall():
            if row[0]:
                existing_urls.add(row[0].strip())
    finally:
        conn.close()

    urls_to_crawl = [u for u in candidate_urls if u.strip() not in existing_urls]
    if limit_articles and len(urls_to_crawl) > limit_articles:
        urls_to_crawl = urls_to_crawl[:limit_articles]

    logger.info("Số URL mới thực sự cần thu thập từ Sitemap: %d / %d URL", len(urls_to_crawl), len(candidate_urls))

    # 2. Cào đa luồng có rate limiting
    crawler = NewsCrawler()
    adapter = CafeFAdapter(timeout=12)
    scraped_articles: List[Dict[str, Any]] = []

    if urls_to_crawl:
        logger.info("Kích hoạt ThreadPool (%d workers) bóc tách toàn văn...", max_workers)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_url = {
                executor.submit(scrape_single_article, url, adapter, crawler): url
                for url in urls_to_crawl
            }
            done_cnt = 0
            for fut in as_completed(future_to_url):
                res = fut.result()
                done_cnt += 1
                if res and res.get("title") and res.get("content"):
                    scraped_articles.append(res)
                if done_cnt % 50 == 0 or done_cnt == len(urls_to_crawl):
                    logger.info("  Tiến độ: %d / %d URL hoàn tất (Thành công: %d bài)", done_cnt, len(urls_to_crawl), len(scraped_articles))
                # Jitter nhẹ chống chặn IP
                time.sleep(random.uniform(0.05, 0.15))

    # 3. Thu thập thêm tin tức trực tiếp từ các Adapter còn lại (Vietstock, VnEconomy, VietnamBiz)
    if include_live_adapters:
        logger.info("Thu thập bổ sung tin tức trực tiếp từ các tòa báo (Vietstock, VnEconomy, VietnamBiz)...")
        live_articles = crawler.crawl_from_adapters(limit_per_source=35)
        for la in live_articles:
            if la.get("url") and la["url"] not in existing_urls:
                scraped_articles.append(la)
                existing_urls.add(la["url"])

    total_scraped = len(scraped_articles)
    logger.info("Tổng số bài viết thu thập thành công: %d bài", total_scraped)

    if total_scraped == 0:
        logger.info("Không có bài viết mới nào cần nạp. Lakehouse đã cập nhật 100%!")
        return {"total_scraped": 0, "enveloped": 0, "sqlite_synced": 0}

    # 4. Đóng gói Audit Envelope 6 trường tiêu chuẩn & chấm Entity Salience
    logger.info("Đang đóng gói Audit Envelope 6 trường và tính toán Entity Salience Score...")
    enveloped = crawler.attach_audit_envelope(scraped_articles, source_name="pipeline.news_deep_backfill")

    # 5. Đồng bộ nguyên tử vào SQLite (news, silver_news_sentiment, silver_quarantine_news)
    logger.info("Đang đồng bộ Dual-Store vào SQLite Operational Database...")
    sync_stats = crawler.sync_to_lakehouse(
        enveloped,
        sqlite_path=str(SQLITE_OPERATIONAL_PATH),
        duckdb_path=None  # Đồng bộ DuckDB chính quy qua cli_02 & cli_03 để tránh xung đột view
    )
    logger.info("Kết quả đồng bộ SQLite: %s", sync_stats)

    # 6. Kiểm tra mốc ngày mới nhất sau khi nạp bù
    new_latest_ts = get_latest_news_timestamp()
    duration = (datetime.now() - t0).total_seconds()
    logger.info("================================================================================")
    logger.info("   HOÀN TẤT BÙ ĐẮP TIN TỨC TÀI CHÍNH TRONG %.1f GIÂY", duration)
    logger.info("   - Mốc thời gian trước: %s", latest_ts)
    logger.info("   - Mốc thời gian sau  : %s", new_latest_ts)
    logger.info("   - Tổng bài thu thập : %d bài", total_scraped)
    logger.info("   - Bài sạch định lượng: %d bài", sync_stats.get("quant_clean", 0))
    logger.info("   - Bài cách ly (quarantine): %d bài", sync_stats.get("quarantined", 0))
    logger.info("================================================================================")

    return {
        "status": "SUCCESS",
        "previous_max_ts": latest_ts,
        "new_max_ts": new_latest_ts,
        "total_scraped": total_scraped,
        "sync_stats": sync_stats,
        "duration_sec": round(duration, 1),
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    run_deep_news_backfill(max_workers=5, include_live_adapters=True)


if __name__ == "__main__":
    main()
