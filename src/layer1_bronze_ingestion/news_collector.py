"""Thu thập và làm sạch tin tức tài chính ngân hàng (Web Portal 5 trường & 3 luồng tin).

Tuân thủ nghiêm ngặt Hợp đồng dữ liệu SPEC-CONTRACT-001 và Đặc tả SPEC-INGEST-003 v3.1:
- Cấu trúc 5 trường hiển thị Web Portal: title, summary, content, source/domain, image_url.
- Tự động phân loại 3 luồng tin nghiệp vụ:
    + 'equity_event'   : Sự kiện chứng khoán (GDKHQ, ĐHCĐ, cổ tức, phát hành...)
    + 'banking_sector' : Tin tức ngành (Chính sách NHNN, lãi suất, room tín dụng...)
    + 'general'        : Tin tức tài chính chung và cổng thông tin ngân hàng.
- Nhận diện toàn bộ 27 mã cổ phiếu ngân hàng Việt Nam (HOSE, HNX, UPCoM).
- Gắn Audit Envelope 6 trường bắt buộc (_id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version).
- Lưu trữ JSONL nén Gzip theo cấu trúc: news/source={source}/year={YYYY}/month={MM}/.
"""

import os
import sys
import re
import gzip
import json
import time
import random
import hashlib
import sqlite3
import logging
from typing import List, Dict, Any, Optional, Set, Tuple
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup

from src.layer2_silver_curation.news_nlp.ticker_matcher import TickerMatcher
from src.layer2_silver_curation.news_nlp.entity_salience_filter import EntitySalienceFilter, SimHash64
from src.layer1_bronze_ingestion.news_adapters.base_adapter import BaseNewsSourceAdapter
from src.layer1_bronze_ingestion.news_adapters.cafef_adapter import CafeFAdapter
from src.layer1_bronze_ingestion.news_adapters.vietstock_adapter import VietstockAdapter
from src.layer1_bronze_ingestion.news_adapters.vneconomy_adapter import VnEconomyAdapter
from src.layer1_bronze_ingestion.news_adapters.vietnambiz_adapter import VietnamBizAdapter

logger = logging.getLogger(__name__)

USER_AGENTS_POOL = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:130.0) Gecko/20100101 Firefox/130.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36 Edg/128.0.0.0"
]

CAFEF_RSS_ENDPOINTS = [
    ("cafef_banking", "https://cafef.vn/tai-chinh-ngan-hang.rss"),
    ("cafef_enterprise", "https://cafef.vn/doanh-nghiep.rss"),
    ("cafef_stock", "https://cafef.vn/thi-truong-chung-khoan.rss"),
    ("cafef_macro", "https://cafef.vn/tai-chinh-quoc-te.rss"),
    ("vnexpress_business", "https://vnexpress.net/rss/kinh-doanh.rss")
]

VNECONOMY_RSS_ENDPOINTS = [
    ("vneconomy_finance", "https://vneconomy.vn/tai-chinh.rss"),
    ("vneconomy_stock", "https://vneconomy.vn/chung-khoan.rss"),
]


# Từ khóa phân loại 3 luồng tin nghiệp vụ
EQUITY_EVENT_KEYWORDS = [
    "cổ tức", "đại hội cổ đông", "đhcđ", "gdkhq", "không hưởng quyền", 
    "phát hành", "chào bán", "cổ phiếu thưởng", "tăng vốn", "thoái vốn", 
    "room ngoại", "niêm yết", "esop", "giao dịch nội bộ", "cổ đông lớn"
]

BANKING_SECTOR_KEYWORDS = [
    "ngân hàng nhà nước", "nhnn", "thống đốc", "lãi suất điều hành", 
    "tái cấp vốn", "trần lãi suất", "thông tư", "chỉ thị", "room tín dụng", 
    "tăng trưởng tín dụng", "thị trường mở", "omo", "dự trữ bắt buộc", 
    "liên ngân hàng", "tỷ giá trung tâm", "nợ xấu toàn ngành", "basel"
]

# Ánh xạ từ khóa nhận diện 27 mã ngân hàng
BANK_TICKER_KEYWORDS = {
    "VCB": ["vietcombank", "vcb", "ngoại thương việt nam"],
    "BID": ["bidv", "bid", "đầu tư và phát triển việt nam"],
    "CTG": ["vietinbank", "ctg", "công thương việt nam"],
    "TCB": ["techcombank", "tcb", "kỹ thương việt nam"],
    "MBB": ["mbbank", "mbb", "quân đội"],
    "VPB": ["vpbank", "vpb", "việt nam thịnh vượng"],
    "ACB": ["acb", "á châu"],
    "STB": ["sacombank", "stb", "sài gòn thương tín"],
    "HDB": ["hdbank", "hdb", "phát triển tp.hcm"],
    "SHB": ["shb", "sài gòn - hà nội", "sài gòn hà nội"],
    "LPB": ["lpbank", "lpb", "lộc phát việt nam", "lienvietpostbank"],
    "TPB": ["tpbank", "tpb", "tiên phong"],
    "VIB": ["vib", "quốc tế việt nam"],
    "MSB": ["msb", "hàng hải việt nam"],
    "OCB": ["ocb", "phương đông"],
    "SSB": ["seabank", "ssb", "đông nam á"],
    "EIB": ["eximbank", "eib", "xuất nhập khẩu việt nam"],
    "BAB": ["bac a bank", "bab", "bắc á"],
    "NVB": ["ncb", "nvb", "quốc dân"],
    "NAB": ["nam a bank", "nab", "nam á"],
    "BVB": ["bvbank", "bvb", "bản việt"],
    "ABB": ["abbank", "abb", "an bình"],
    "VBB": ["vietbank", "vbb", "việt nam thương tín"],
    "KLB": ["kienlongbank", "klb", "kiên long"],
    "PGB": ["pgbank", "pgb", "thịnh vượng và phát triển", "xăng dầu petrolimex"],
    "SGB": ["saigonbank", "sgb", "sài gòn công thương"],
    "VAB": ["viet a bank", "vab", "việt á"]
}


class NewsCrawler:
    """Crawler tin tức tài chính ngân hàng hỗ trợ Web Portal 5 trường và 3 luồng tin."""

    def __init__(self, timeout: int = 15, max_retries: int = 3, salience_threshold: float = 0.45):
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        self.ticker_matcher = TickerMatcher()
        self.salience_filter = EntitySalienceFilter(threshold=salience_threshold)
        self.simhash = SimHash64()
        self._rotate_user_agent()
        self.adapters: List[BaseNewsSourceAdapter] = [
            CafeFAdapter(timeout=timeout),
            VietstockAdapter(timeout=timeout),
            VnEconomyAdapter(timeout=timeout, max_retries=max_retries),
            VietnamBizAdapter(timeout=timeout)
        ]

    @staticmethod
    def extract_date_from_url(url: str) -> Optional[str]:
        """Cố gắng trích xuất mốc thời gian xuất bản từ cấu trúc đường dẫn URL bài báo tài chính."""
        if not url:
            return None

        # 1. Định dạng YYYY/MM/DD (Ví dụ: /2026/10/07/ hoặc /2026-10-07/)
        m_ymd = re.search(r'/(20\d{2})[-/](0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])(?:/|$|\.|\?)', url)
        if m_ymd:
            y, m, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
            return f"{y:04d}-{m:02d}-{d:02d} 08:00:00"

        # 2. Định dạng CafeF: -YYYYMMDDHHMMSS.chn hoặc -188YYMMDD...
        m_cafef1 = re.search(r'-(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{4,}\.chn', url)
        if m_cafef1:
            return f"{m_cafef1.group(1)}-{m_cafef1.group(2)}-{m_cafef1.group(3)} 08:00:00"

        m_cafef2 = re.search(r'-188(\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{6,}\.chn', url)
        if m_cafef2:
            return f"20{m_cafef2.group(1)}-{m_cafef2.group(2)}-{m_cafef2.group(3)} 08:00:00"

        # 3. Định dạng chuỗi 8 số liên tiếp YYYYMMDD (Ví dụ: ...-20261007.htm)
        m_ymd_compact = re.search(r'[-_](20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?:\D|$)', url)
        if m_ymd_compact:
            return f"{m_ymd_compact.group(1)}-{m_ymd_compact.group(2)}-{m_ymd_compact.group(3)} 08:00:00"

        # 4. Định dạng YYYY/MM (Ví dụ Vietstock: /2026/10/slug-757-1499670.htm)
        m_ym = re.search(r'/(20\d{2})/(0?[1-9]|1[0-2])/', url)
        if m_ym:
            y, m = int(m_ym.group(1)), int(m_ym.group(2))
            return f"{y:04d}-{m:02d}-01 08:00:00"

        return None

    def resolve_published_at(
        self,
        detail_pub: Optional[str] = None,
        item_pub: Optional[str] = None,
        url: str = ""
    ) -> str:
        """Chuẩn hóa mốc thời gian xuất bản: Ưu tiên bóc tách thật > Regex URL > Fallback hiện tại."""
        pub = (detail_pub or "").strip() or (item_pub or "").strip()
        if pub:
            return pub

        url_date = self.extract_date_from_url(url)
        if url_date:
            logger.info(f"Trích xuất mốc thời gian xuất bản từ URL: {url_date} ({url})")
            return url_date

        return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d %H:%M:%S")

    def crawl_from_adapters(self, limit_per_source: int = 20) -> List[Dict[str, Any]]:
        """Thu thập tin tức đa nguồn qua Source Adapter Pattern có Error Sandbox kép.
        
        - Cấp độ Nguồn (Source-level sandbox): Nếu 1 nguồn thay đổi DOM hoặc sập mạng,
          hệ thống log cảnh báo và tiếp tục cào các nguồn còn lại mà không dừng batch.
        - Cấp độ Bài viết (Item-level sandbox): Nếu 1 bài bị lỗi parser, bỏ qua bài đó
          và tiếp tục các bài khác trong cùng nguồn.
        """
        all_articles: List[Dict[str, Any]] = []

        for adapter in self.adapters:
            adapter_name = getattr(adapter, "name", adapter.__class__.__name__)
            logger.info(f"==> Bắt đầu cào nguồn: {adapter_name}...")

            try:
                feed_items = adapter.fetch_feed(limit=limit_per_source)
            except Exception as e:
                logger.error(f"[{adapter_name}] Nguồn bị lỗi DOM hoặc kết nối: {e}. Cô lập lỗi và tiếp tục nguồn khác.")
                continue

            source_count = 0
            for item in feed_items:
                url = item.get("url")
                if not url:
                    continue

                try:
                    detail = adapter.scrape_detail(url)
                    article_record = {
                        "title": item.get("title", ""),
                        "url": url,
                        "summary": item.get("summary", item.get("title", "")),
                        "content": detail.get("content") or item.get("summary", item.get("title", "")),
                        "image_url": detail.get("image_url") or item.get("image_url", ""),
                        "published_at": self.resolve_published_at(detail.get("published_at"), item.get("published_at"), url),
                        "source": item.get("source", adapter_name),
                        "source_domain": getattr(adapter, "source_domain", f"{adapter_name}.vn")
                    }
                    all_articles.append(article_record)
                    source_count += 1
                except Exception as item_err:
                    logger.warning(f"[{adapter_name}] Lỗi bóc tách bài {url}: {item_err}. Bỏ qua bài này.")
                    continue

            logger.info(f"[{adapter_name}] Hoàn thành thu thập {source_count} bài.")

        logger.info(f"Tổng số bài thu thập qua {len(self.adapters)} adapters: {len(all_articles)} bài.")
        return all_articles

    def _rotate_user_agent(self):
        """Xoay vòng User-Agent ngẫu nhiên từ pool danh tiếng."""
        ua = random.choice(USER_AGENTS_POOL)
        self.session.headers.update({
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
        })

    def adaptive_delay(self, min_sec: float = 0.4, max_sec: float = 1.2):
        """Giãn cách ngẫu nhiên để chống chặn IP (Anti-blocking & Adaptive Rate Limiting)."""
        time.sleep(random.uniform(min_sec, max_sec))

    def _safe_fetch_bytes(
        self,
        url: str,
        connect_timeout: float = 5.0,
        max_bytes: int = 5 * 1024 * 1024,
    ) -> Tuple[int, bytes, str]:
        """Fetch URL via safe_http_get_bytes with bounded retry on transient TLS/connect timeouts."""
        from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes

        attempts = max(1, int(self.max_retries))
        read_timeout = float(self.timeout)
        conn_timeout = min(float(connect_timeout), read_timeout)
        last_exc: Optional[Exception] = None

        for attempt in range(1, attempts + 1):
            self._rotate_user_agent()
            extra_headers = {"Connection": "close"} if attempt > 1 else None
            try:
                return safe_http_get_bytes(
                    self.session,
                    url,
                    timeout=(conn_timeout, read_timeout),
                    max_bytes=max_bytes,
                    headers=extra_headers,
                )
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError, TimeoutError, OSError) as exc:
                last_exc = exc
                if attempt < attempts:
                    logger.warning(
                        f"Lỗi mạng/TLS tạm thời khi tải {url} (lần {attempt}/{attempts}): {exc}. Thử lại..."
                    )
                    time.sleep(0.4 * attempt)
                    continue
                raise

        if last_exc is not None:
            raise last_exc
        raise RuntimeError(f"Failed to fetch URL: {url}")

    def fetch_rss_feed(self, rss_url: str, source_tag: str = "cafef") -> List[Dict[str, Any]]:
        """Tải và bóc tách danh sách bài viết từ RSS feed XML."""
        logger.info(f"Đọc RSS feed từ: {rss_url}")
        articles = []

        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_parse_xml
            status_code, raw_bytes, _ = self._safe_fetch_bytes(rss_url)
            if status_code != 200:
                logger.error(f"Lỗi tải RSS {rss_url}: HTTP {status_code}")
                return []

            root = safe_parse_xml(raw_bytes)
            items = root.findall(".//item")
            logger.info(f"Tìm thấy {len(items)} bài báo từ {source_tag}")

            for item in items:
                title = item.findtext("title", "").strip()
                link = item.findtext("link", "").strip()
                pub_date_raw = item.findtext("pubDate", "").strip()
                description_raw = item.findtext("description", "").strip()

                if not link or not title:
                    continue

                # Chuẩn hóa mốc thời gian xuất bản sang ISO-8601 UTC+7
                published_at_str = ""
                try:
                    dt = parsedate_to_datetime(pub_date_raw)
                    tz_vn = timezone(timedelta(hours=7))
                    dt_vn = dt.astimezone(tz_vn)
                    published_at_str = dt_vn.strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    published_at_str = self.resolve_published_at("", "", link)

                # Bóc tách ảnh đại diện và làm sạch mô tả tóm tắt từ description
                image_url = ""
                clean_desc = ""

                # 1. Tìm trong thẻ <enclosure>
                enclosure = item.find("enclosure")
                if enclosure is not None and enclosure.get("url"):
                    image_url = enclosure.get("url").strip()

                # 2. Tìm ảnh trong thẻ description HTML
                desc_soup = BeautifulSoup(description_raw, "html.parser")
                if not image_url:
                    img_tag = desc_soup.find("img")
                    if img_tag and img_tag.get("src"):
                        image_url = img_tag.get("src").strip()

                clean_desc = desc_soup.get_text(separator=" ", strip=True)

                parsed_domain = urlparse(link).netloc or "cafef.vn"

                articles.append({
                    "title": title,
                    "url": link,
                    "published_at": published_at_str,
                    "summary": clean_desc,
                    "image_url": image_url,
                    "source": source_tag,
                    "source_domain": parsed_domain
                })

        except Exception as e:
            logger.error(f"Lỗi phân tích XML RSS {rss_url}: {e}")

        return articles

    def scrape_article_content_and_image(self, article_url: str) -> Dict[str, Any]:
        """Tải trang chi tiết, bóc tách toàn văn sạch và bổ sung og:image nếu thiếu ảnh."""
        content = ""
        image_url = ""
        article_pub_time = ""

        try:
            status_code, raw_bytes, _ = self._safe_fetch_bytes(article_url)
            if status_code != 200:
                return {"content": content, "image_url": image_url}

            soup = BeautifulSoup(raw_bytes, "html.parser")

            # Tìm ảnh đại diện từ meta og:image
            og_img = soup.find("meta", property="og:image")
            if og_img and og_img.get("content"):
                image_url = og_img.get("content").strip()

            # Tìm thời gian xuất bản từ meta tag nếu có
            pub_meta = (
                soup.find("meta", property="article:published_time") or
                soup.find("meta", {"name": "article:published_time"}) or
                soup.find("meta", property="pubdate") or
                soup.find("meta", {"name": "pubdate"})
            )
            if pub_meta and pub_meta.get("content"):
                raw_dt = pub_meta.get("content").strip()
                try:
                    from dateutil import parser as dt_parser
                    dt_parsed = dt_parser.parse(raw_dt)
                    article_pub_time = dt_parsed.strftime("%Y-%m-%d %H:%M:%S")
                except Exception:
                    article_pub_time = raw_dt[:19].replace("T", " ")

            # Loại bỏ các thẻ không phải văn bản
            for tag in soup(["script", "style", "iframe", "video", "button", "nav"]):
                tag.decompose()

            # Định vị khối nội dung bài viết
            content_div = (
                soup.find("div", {"id": "mainContent"}) or
                soup.find("div", class_="article-detail-section__main") or
                soup.find("div", class_="content-detail") or
                soup.find("div", class_="fck_detail") or
                soup.find("div", class_="detail-content") or
                soup.find("div", class_="detail__content") or
                soup.find("div", class_="post-content") or
                soup.find("article")
            )

            if content_div:
                for ad_or_rel in content_div.find_all(class_=["link-content-footer", "relate-news", "box-taitro", "ads"]):
                    ad_or_rel.decompose()
                content = content_div.get_text(separator=" ", strip=True)
            else:
                paragraphs = soup.find_all("p")
                content = " ".join(p.get_text(strip=True) for p in paragraphs if len(p.get_text(strip=True)) > 40)
        except ValueError as e:
            logger.warning(f"Chặn tải trang chi tiết không hợp lệ ({article_url}): {e}")
        except Exception as e:
            logger.warning(f"Lỗi bóc tách trang chi tiết ({article_url}): {e}")

        res = {"content": content, "image_url": image_url}
        if article_pub_time:
            res["published_at"] = article_pub_time
        return res

    def crawl_symbol_events(
        self,
        symbol: str,
        max_articles: int = 50,
        existing_urls: Optional[Set[str]] = None,
        existing_ids: Optional[Set[str]] = None
    ) -> List[Dict[str, Any]]:
        """Cào kho tin tức sự kiện doanh nghiệp và bài báo lịch sử theo từng mã cổ phiếu ngân hàng."""
        url = f"https://s.cafef.vn/tin-doanh-nghiep/{symbol.upper()}/Event.chn"
        logger.info(f"[{symbol}] Đang cào trang sự kiện doanh nghiệp từ: {url}")
        self._rotate_user_agent()
        articles = []

        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code != 200:
                logger.warning(f"[{symbol}] Không tải được trang sự kiện: HTTP {resp.status_code}")
                return []

            soup = BeautifulSoup(resp.content, "html.parser")
            raw_links = soup.find_all("a")
            seen_urls = set()

            for a in raw_links:
                href = a.get("href", "").strip()
                title = a.get_text(strip=True)

                if len(title) < 18 or not href:
                    continue

                if ".chn" not in href:
                    continue

                full_url = href if href.startswith("http") else f"https://s.cafef.vn{href}"
                clean_url = full_url.split("?")[0]

                if clean_url in seen_urls:
                    continue
                seen_urls.add(clean_url)

                # Pre-flight Cache Filter: Bỏ qua ngay lập tức nếu URL hoặc ID đã có trong Database
                url_hash = hashlib.md5(clean_url.encode("utf-8")).hexdigest()
                if existing_urls and clean_url in existing_urls:
                    continue
                if existing_ids and url_hash in existing_ids:
                    continue

                # Bóc tách nội dung và ảnh bài báo
                scraped = self.scrape_article_content_and_image(clean_url)
                event_pub_time = self.resolve_published_at(scraped.get("published_at"), "", clean_url)

                articles.append({
                    "title": title,
                    "url": clean_url,
                    "summary": title,
                    "content": scraped.get("content", title),
                    "image_url": scraped.get("image_url", ""),
                    "published_at": event_pub_time,
                    "source": "cafef.event",
                    "source_domain": "cafef.vn",
                    "source_tag": f"cafef_{symbol.lower()}"
                })

                if len(articles) >= max_articles:
                    break

                self.adaptive_delay(min_sec=0.2, max_sec=0.4)

            logger.info(f"[{symbol}] Đã thu thập thành công {len(articles)} bài báo sự kiện mới.")
        except Exception as e:
            logger.error(f"[{symbol}] Lỗi khi cào sự kiện doanh nghiệp: {e}")

        return articles

    def crawl_cafef_search_archive(
        self,
        keyword: str,
        max_pages: int = 5,
        max_articles: int = 100,
        start_page: int = 1,
        existing_urls: Optional[Set[str]] = None,
        existing_ids: Optional[Set[str]] = None
    ) -> List[Dict[str, Any]]:
        """Cào sâu kho tin tức lưu trữ lịch sử CafeF theo từ khóa và phân trang kèm Pre-flight Deduplication."""
        logger.info(f"Bắt đầu cào kho lưu trữ CafeF cho từ khóa: '{keyword}' (trang {start_page}..{start_page + max_pages - 1})")
        self._rotate_user_agent()
        articles = []
        seen_urls = set()

        for page in range(start_page, start_page + max_pages):
            if page <= 1:
                url = f"https://cafef.vn/tim-kiem.chn?keywords={requests.utils.quote(keyword)}"
            else:
                url = f"https://cafef.vn/tim-kiem/trang-{page}.chn?keywords={requests.utils.quote(keyword)}"
            try:
                self._rotate_user_agent()
                resp = self.session.get(url, timeout=self.timeout)
                if resp.status_code != 200:
                    continue

                soup = BeautifulSoup(resp.content, "html.parser")
                items = soup.find_all(class_="item") or soup.find_all(class_="box-category-item") or soup.find_all(class_="tlitem") or soup.find_all("h3")

                page_new_count = 0
                for item in items:
                    a = item.find("a") if item.name != "a" else item
                    if not a or not a.get("href") or ".chn" not in a.get("href"):
                        continue

                    title = a.get_text(strip=True)
                    if len(title) < 20:
                        continue

                    href = a["href"]
                    full_url = href if href.startswith("http") else f"https://cafef.vn{href}"
                    clean_url = full_url.split("?")[0]

                    if clean_url in seen_urls:
                        continue
                    seen_urls.add(clean_url)

                    # Pre-flight Cache Filter: Bỏ qua ngay nếu URL hoặc MD5 ID đã có trong Database
                    url_hash = hashlib.md5(clean_url.encode("utf-8")).hexdigest()
                    if existing_urls and clean_url in existing_urls:
                        continue
                    if existing_ids and url_hash in existing_ids:
                        continue

                    # Bóc tách thumbnail sơ bộ nếu có
                    item_thumb = ""
                    img_tag = item.find("img")
                    if img_tag and img_tag.get("src"):
                        item_thumb = img_tag["src"].strip()

                    # Bóc tách nội dung chi tiết & ảnh đại diện
                    scraped = self.scrape_article_content_and_image(clean_url)
                    art_content = scraped.get("content", "").strip()
                    if len(art_content) < 120:
                        # Bỏ qua bài viết ngắn/stub/không có nội dung thực chất
                        continue

                    final_image = scraped.get("image_url") or item_thumb

                    # Trích xuất thời gian xuất bản thực tế từ trang chi tiết hoặc URL
                    art_pub_time = self.resolve_published_at(scraped.get("published_at"), "", clean_url)

                    articles.append({
                        "title": title,
                        "url": clean_url,
                        "summary": title,
                        "content": art_content,
                        "image_url": final_image,
                        "published_at": art_pub_time,
                        "source": "cafef.archive",
                        "source_domain": "cafef.vn",
                        "source_tag": f"cafef_search_{keyword.lower()}"
                    })
                    page_new_count += 1

                    if len(articles) >= max_articles:
                        break

                    time.sleep(0.3)

                logger.info(f"Trang {page} ({keyword}): Lấy được {page_new_count} bài mới (Tổng: {len(articles)})")
                if len(articles) >= max_articles or page_new_count == 0:
                    break

                time.sleep(0.8)
            except Exception as e:
                logger.error(f"Lỗi cào tìm kiếm CafeF ({keyword}, page {page}): {e}")

        return articles

    def crawl_vneconomy_banking(
        self,
        max_articles: int = 100,
        max_pages: int = 5,
        start_page: int = 1,
        existing_urls: Optional[Set[str]] = None,
        existing_ids: Optional[Set[str]] = None
    ) -> List[Dict[str, Any]]:
        """Cào chuyên mục Tài chính - Ngân hàng từ VnEconomy (ưu tiên RSS chính thức có retry, fallback HTML)."""
        logger.info(f"Đang cào chuyên mục Tài chính Ngân hàng từ VnEconomy (Trang {start_page}..{start_page + max_pages - 1})")
        self._rotate_user_agent()
        articles: List[Dict[str, Any]] = []
        seen_urls: Set[str] = set()

        # 1. Ưu tiên RSS chính thức của VnEconomy khi thu thập trang đầu (nhanh, đầy đủ metadata, tránh cào từng trang chi tiết)
        rss_fetched_any = False
        if start_page <= 1:
            for tag, rss_url in VNECONOMY_RSS_ENDPOINTS:
                rss_items = self.fetch_rss_feed(rss_url, source_tag=tag)
                if rss_items:
                    rss_fetched_any = True
                for item in rss_items:
                    raw_url = str(item.get("url") or "").strip()
                    title = str(item.get("title") or "").strip()
                    if not raw_url or not title:
                        continue
                    clean_url = raw_url.split("?")[0]
                    if clean_url in seen_urls:
                        continue
                    seen_urls.add(clean_url)

                    url_hash = hashlib.md5(clean_url.encode("utf-8")).hexdigest()
                    if existing_urls and clean_url in existing_urls:
                        continue
                    if existing_ids and url_hash in existing_ids:
                        continue

                    summary = str(item.get("summary") or title).strip()
                    articles.append({
                        "title": title,
                        "url": clean_url,
                        "summary": summary,
                        "content": summary,
                        "image_url": str(item.get("image_url") or ""),
                        "published_at": str(item.get("published_at") or self.resolve_published_at("", "", clean_url)),
                        "source": "vneconomy.banking",
                        "source_domain": "vneconomy.vn",
                        "source_tag": tag,
                    })
                    if len(articles) >= max_articles:
                        break
                if len(articles) >= max_articles:
                    break

            if rss_fetched_any and max_pages <= 1:
                logger.info(f"Đã thu thập thành công {len(articles)} bài báo mới từ VnEconomy RSS.")
                return articles

        # 2. Fallback HTML (hoặc cào phân trang sâu khi max_pages > 1) dùng safe fetch có retry TLS
        for page in range(start_page, start_page + max_pages):
            if len(articles) >= max_articles:
                break
            if page <= 1:
                url = "https://vneconomy.vn/tai-chinh-ngan-hang.htm"
            else:
                url = f"https://vneconomy.vn/tai-chinh-ngan-hang.htm?page={page}"

            try:
                status_code, raw_bytes, _ = self._safe_fetch_bytes(url)
                if status_code != 200:
                    logger.warning(f"Lỗi tải VnEconomy trang {page}: HTTP {status_code}")
                    continue

                soup = BeautifulSoup(raw_bytes, "html.parser")
                raw_links = [a for a in soup.find_all("a") if a.get("href") and ".htm" in a.get("href") and len(a.get_text(strip=True)) > 25]

                page_new_count = 0
                for a in raw_links:
                    href = a.get("href", "").strip()
                    title = a.get_text(strip=True)
                    full_url = urljoin("https://vneconomy.vn/", href)
                    clean_url = full_url.split("?")[0]

                    if clean_url in seen_urls:
                        continue
                    seen_urls.add(clean_url)

                    # Pre-flight Cache Filter: Bỏ qua ngay lập tức nếu URL hoặc MD5 ID đã có trong Database
                    url_hash = hashlib.md5(clean_url.encode("utf-8")).hexdigest()
                    if existing_urls and clean_url in existing_urls:
                        continue
                    if existing_ids and url_hash in existing_ids:
                        continue

                    scraped = self.scrape_article_content_and_image(clean_url)
                    pub_time = self.resolve_published_at(scraped.get("published_at"), "", clean_url)

                    articles.append({
                        "title": title,
                        "url": clean_url,
                        "summary": title,
                        "content": scraped.get("content", title),
                        "image_url": scraped.get("image_url", ""),
                        "published_at": pub_time,
                        "source": "vneconomy.banking",
                        "source_domain": "vneconomy.vn",
                        "source_tag": "vneconomy_sector"
                    })
                    page_new_count += 1

                    if len(articles) >= max_articles:
                        break

                    time.sleep(0.2)

                logger.info(f"VnEconomy trang {page}: Thu thập được {page_new_count} bài mới (Tổng tích lũy: {len(articles)})")
                if len(articles) >= max_articles:
                    break

                time.sleep(0.5)
            except Exception as e:
                logger.error(f"Lỗi cào VnEconomy trang {page}: {e}")

        logger.info(f"Đã thu thập thành công {len(articles)} bài báo mới từ VnEconomy.")
        return articles


    def classify_stream(self, title: str, text: str) -> str:
        """Phân loại bài báo vào 1 trong 3 luồng tin nghiệp vụ."""
        combined = f"{title} {text}".lower()

        # Luồng 1: Sự kiện chứng khoán
        for kw in EQUITY_EVENT_KEYWORDS:
            if kw in combined:
                return "equity_event"

        # Luồng 2: Ngành ngân hàng & chính sách NHNN
        for kw in BANKING_SECTOR_KEYWORDS:
            if kw in combined:
                return "banking_sector"

        # Luồng 3: Tin tức chung
        return "general"

    def detect_bank_tickers(self, title: str, text: str) -> List[str]:
        """Nhận diện các mã cổ phiếu ngân hàng liên quan qua TickerMatcher (27 mã, 3 tầng danh xưng)."""
        return self.ticker_matcher.extract_tickers(title=title, content=text)

    def attach_audit_envelope(
        self,
        articles: List[Dict[str, Any]],
        source_name: str = "cafef.rss"
    ) -> List[Dict[str, Any]]:
        """Gắn Audit Envelope 6 trường bắt buộc, cấu trúc 5 trường Web Portal, gán 3 luồng tin và chấm điểm Entity Salience."""
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        enveloped = []

        for art in articles:
            clean_url = art["url"].split("?")[0].strip()
            article_id = hashlib.md5(clean_url.encode("utf-8")).hexdigest()

            content_str = art.get("content", art.get("summary", ""))
            payload_str = f"{art['title']}_{art['published_at']}_{content_str}"
            md5_checksum = hashlib.md5(payload_str.encode("utf-8")).hexdigest()

            # Phân loại luồng tin và nhận diện mã ngân hàng
            stream_type = self.classify_stream(art["title"], content_str)
            tickers = self.detect_bank_tickers(art["title"], content_str)
            tickers_str = ",".join(tickers) if tickers else ""

            # Đánh giá qua Mô hình Phễu Lai Entity Salience Score
            salience_res = self.salience_filter.evaluate_article(title=art["title"], content=content_str)
            salience_score = salience_res.get("salience_score", 0.0)
            is_quant_relevant = salience_res.get("is_quant_relevant", False)
            filter_stage = salience_res.get("filter_stage", "UNKNOWN")
            primary_ticker = salience_res.get("ticker") or (tickers[0] if tickers else "")

            # Tính toán SimHash 64-bit khử trùng lặp
            simhash_val = self.simhash.compute_hash(f"{art['title']} {content_str}")
            simhash_hex = hex(simhash_val)

            # Xử lý ảnh đại diện: Kiểm tra URL hợp lệ, không chứa khoảng trắng hay ký tự tiếng Việt, và không phải ảnh AI
            img = art.get("image_url", "").strip()
            logo_ticker = primary_ticker or "VCB"
            if not img or " " in img or not (img.startswith("http://") or img.startswith("https://")) or BaseNewsSourceAdapter.is_ai_image(img):
                img = f"https://img.vietstock.vn/logo/{logo_ticker}.png"
            else:
                try:
                    img.encode("ascii")
                except UnicodeEncodeError:
                    img = f"https://img.vietstock.vn/logo/{logo_ticker}.png"

            # Xác định lý do cách ly nếu không đạt tiêu chuẩn định lượng
            quarantine_reason = None
            if filter_stage == "REJECTED_CRIME_BLOTTER":
                quarantine_reason = "CRIME_BLOTTER_NO_FINANCIAL_CONTEXT"
            elif filter_stage == "REJECTED_CONSUMER_PR":
                quarantine_reason = "CONSUMER_PR_MARKETING_NOISE"
            elif filter_stage == "REJECTED_NON_QUANT":
                quarantine_reason = "NON_QUANT_IRRELEVANT"
            elif not is_quant_relevant:
                quarantine_reason = f"LOW_SALIENCE_{filter_stage}"

            enveloped_record = {
                "_id": article_id,
                "_source": source_name,
                "_ingested_at": now_utc,
                "_source_url": clean_url,
                "_checksum_md5": md5_checksum,
                "_schema_version": "6.0.0",
                # 5 trường hiển thị Web Portal:
                "title": art["title"],
                "summary": art.get("summary", ""),
                "content": content_str,
                "source": art.get("source", source_name),
                "source_domain": art.get("source_domain", "cafef.vn"),
                "source_url": clean_url,
                "image_url": img,
                "stream_type": stream_type,
                "tickers": tickers_str,
                "primary_ticker": primary_ticker,
                "published_at": art["published_at"],
                # Trường định lượng Phễu Lai & SimHash:
                "salience_score": salience_score,
                "is_quant_relevant": is_quant_relevant,
                "filter_stage": filter_stage,
                "quarantine_reason": quarantine_reason,
                "simhash_64": simhash_hex
            }
            enveloped.append(enveloped_record)

        return enveloped

    def deduplicate_near_duplicates(
        self,
        articles: List[Dict[str, Any]],
        threshold: float = 0.80
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Khử trùng lặp liên trang báo dựa trên SimHash 64-bit (Near-Duplicate Syndication >= threshold).
        
        Returns:
            Tuple[danh sách bài sạch không trùng lặp, số bài bị gộp trùng].
        """
        unique_articles = []
        seen_hashes = []
        dup_count = 0

        for art in articles:
            raw_hash = art.get("simhash_64")
            if isinstance(raw_hash, str) and raw_hash.startswith("0x"):
                h_val = int(raw_hash, 16)
            else:
                content_str = art.get("content", art.get("summary", ""))
                h_val = self.simhash.compute_hash(f"{art.get('title', '')} {content_str}")

            is_dup = False
            for prev_h in seen_hashes:
                if self.simhash.is_near_duplicate(h_val, prev_h, threshold=threshold):
                    is_dup = True
                    dup_count += 1
                    break

            if not is_dup:
                seen_hashes.append(h_val)
                unique_articles.append(art)

        logger.info(f"Khử trùng SimHash: giữ lại {len(unique_articles)} bài, loại bỏ {dup_count} bài sao chép.")
        return unique_articles, dup_count

    def serialize_to_jsonl_gz(
        self,
        articles: List[Dict[str, Any]],
        base_dir: str,
        source_tag: str = "cafef"
    ) -> List[str]:
        """Đóng gói bài báo thành tệp JSONL nén gzip."""
        if not articles:
            return []

        saved_files = []
        now = datetime.now()
        year_str = now.strftime("%Y")
        month_str = now.strftime("%m")
        date_str = now.strftime("%Y%m%d")

        partition_dir = os.path.join(base_dir, "news", f"source={source_tag}", f"year={year_str}", f"month={month_str}")
        os.makedirs(partition_dir, exist_ok=True)

        filename = f"news_{source_tag}_{date_str}_batch01.jsonl.gz"
        filepath = os.path.join(partition_dir, filename)

        with gzip.open(filepath, "wt", encoding="utf-8") as gz_file:
            for item in articles:
                gz_file.write(json.dumps(item, ensure_ascii=False) + "\n")

        saved_files.append(filepath)
        logger.info(f"Đã đóng gói {len(articles)} bài báo vào tệp gzip: {filepath}")
        return saved_files

    def sync_to_lakehouse(
        self,
        articles: List[Dict[str, Any]],
        sqlite_path: str,
        duckdb_path: Optional[str] = None
    ) -> Dict[str, int]:
        """Tự động phân luồng và đồng bộ bài báo vào Bronze/Silver CSDL.
        
        - Mọi bài cào đều có thể lưu vết Bronze.
        - Bài bị gắn cờ cách ly (quarantine_reason != None hoặc is_quant_relevant=False):
          Được phân luồng trực tiếp sang bảng kiểm dịch `silver_quarantine_news` (SQLite & DuckDB)
          nhằm bảo vệ tầng Silver và Gold không bị nhiễm tạp chất án điểm/rác SEO.
        """
        if not articles:
            return {"total": 0, "quarantined": 0, "quant_clean": 0}

        quarantined_items = [
            a for a in articles 
            if a.get("quarantine_reason") is not None or not a.get("is_quant_relevant", True)
        ]
        quant_clean_items = [
            a for a in articles 
            if a.get("quarantine_reason") is None and a.get("is_quant_relevant", True)
        ]

        # 1. Đồng bộ sang SQLite
        conn_sql = sqlite3.connect(sqlite_path, timeout=60.0)
        cur_sql = conn_sql.cursor()
        cur_sql.execute("PRAGMA journal_mode = WAL;")
        cur_sql.execute("PRAGMA synchronous = NORMAL;")
        cur_sql.execute("PRAGMA busy_timeout = 30000;")

        # Đảm bảo bảng silver_quarantine_news tồn tại
        cur_sql.execute("""
            CREATE TABLE IF NOT EXISTS silver_quarantine_news (
                article_id TEXT PRIMARY KEY,
                symbol TEXT,
                published_at TEXT,
                title TEXT,
                summary TEXT,
                source TEXT,
                url TEXT,
                image_url TEXT,
                quarantine_reason TEXT,
                salience_score REAL,
                quarantined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Đảm bảo bảng news và silver_news_sentiment tồn tại trong SQLite
        cur_sql.execute("""
            CREATE TABLE IF NOT EXISTS news (
                _id TEXT PRIMARY KEY,
                _source TEXT,
                _ingested_at TEXT,
                _source_url TEXT,
                _checksum_md5 TEXT,
                _schema_version TEXT,
                title TEXT,
                published_at TEXT,
                summary TEXT,
                content TEXT,
                url TEXT,
                source TEXT,
                source_domain TEXT,
                source_url TEXT,
                image_url TEXT,
                stream_type TEXT,
                tickers TEXT,
                salience_score REAL,
                is_quant_relevant BOOLEAN,
                simhash_64 TEXT,
                primary_ticker TEXT,
                sentiment_score REAL,
                sentiment_label TEXT,
                sentiment_confidence REAL
            )
        """)
        cur_sql.execute("""
            CREATE TABLE IF NOT EXISTS silver_news_sentiment (
                article_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                published_at TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT,
                source TEXT NOT NULL,
                url TEXT NOT NULL,
                image_url TEXT,
                sentiment_score REAL NOT NULL,
                sentiment_label TEXT NOT NULL,
                sentiment_confidence REAL NOT NULL,
                is_quant_relevant INTEGER NOT NULL,
                entity_salience_score REAL NOT NULL,
                _processed_at TEXT NOT NULL,
                PRIMARY KEY (article_id, symbol)
            )
        """)

        # Ghi các bài cách ly vào silver_quarantine_news
        for q_art in quarantined_items:
            cur_sql.execute("""
                INSERT OR REPLACE INTO silver_quarantine_news 
                (article_id, symbol, published_at, title, summary, source, url, image_url, quarantine_reason, salience_score, quarantined_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                q_art.get("_id"),
                q_art.get("primary_ticker") or (q_art.get("tickers", "").split(",")[0] if q_art.get("tickers") else "VCB"),
                q_art.get("published_at"),
                q_art.get("title"),
                q_art.get("summary"),
                q_art.get("source"),
                q_art.get("source_url") or q_art.get("url"),
                q_art.get("image_url"),
                q_art.get("quarantine_reason") or "LOW_SALIENCE",
                float(q_art.get("salience_score", 0.0))
            ))

        # Ghi các bài sạch định lượng vào news và silver_news_sentiment
        for c_art in quant_clean_items:
            art_id = c_art.get("_id")
            cur_sql.execute("""
                INSERT OR REPLACE INTO news 
                (_id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version,
                 title, published_at, summary, content, url, source, source_domain, source_url,
                 image_url, stream_type, tickers, salience_score, is_quant_relevant,
                 simhash_64, primary_ticker, sentiment_score, sentiment_label, sentiment_confidence)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                art_id,
                c_art.get("_source") or c_art.get("source"),
                c_art.get("_ingested_at"),
                c_art.get("_source_url") or c_art.get("url"),
                c_art.get("_checksum_md5"),
                c_art.get("_schema_version", "6.0.0"),
                c_art.get("title"),
                c_art.get("published_at"),
                c_art.get("summary", ""),
                c_art.get("content", ""),
                c_art.get("url") or c_art.get("source_url"),
                c_art.get("source"),
                c_art.get("source_domain", "cafef.vn"),
                c_art.get("source_url") or c_art.get("url"),
                c_art.get("image_url"),
                c_art.get("stream_type", "SYMBOL_STREAM"),
                c_art.get("tickers", ""),
                float(c_art.get("salience_score", 1.0)),
                1 if c_art.get("is_quant_relevant", True) else 0,
                str(c_art.get("simhash_64", "")),
                c_art.get("primary_ticker") or (c_art.get("tickers", "").split(",")[0] if c_art.get("tickers") else "VCB"),
                float(c_art.get("sentiment_score", 0.0)),
                str(c_art.get("sentiment_label", "NEUTRAL")),
                float(c_art.get("sentiment_confidence", 0.8))
            ))

            sym = c_art.get("primary_ticker") or (c_art.get("tickers", "").split(",")[0] if c_art.get("tickers") else "VCB")
            cur_sql.execute("""
                INSERT OR REPLACE INTO silver_news_sentiment 
                (article_id, symbol, published_at, title, summary, source, url, image_url,
                 sentiment_score, sentiment_label, sentiment_confidence, is_quant_relevant,
                 entity_salience_score, _processed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                art_id,
                sym,
                c_art.get("published_at"),
                c_art.get("title"),
                c_art.get("summary", ""),
                c_art.get("source", ""),
                c_art.get("source_url") or c_art.get("url", ""),
                c_art.get("image_url", ""),
                float(c_art.get("sentiment_score", 0.0)),
                str(c_art.get("sentiment_label", "NEUTRAL")),
                float(c_art.get("sentiment_confidence", 0.8)),
                1,
                float(c_art.get("salience_score", 1.0))
            ))

        conn_sql.commit()
        conn_sql.close()

        # 2. Đồng bộ sang DuckDB nếu có cấu hình
        if duckdb_path and os.path.exists(duckdb_path):
            try:
                import duckdb
                conn_ddb = duckdb.connect(duckdb_path)
                conn_ddb.execute("""
                    CREATE TABLE IF NOT EXISTS silver_quarantine_news (
                        article_id VARCHAR PRIMARY KEY,
                        symbol VARCHAR,
                        published_at VARCHAR,
                        title VARCHAR,
                        summary VARCHAR,
                        source VARCHAR,
                        url VARCHAR,
                        image_url VARCHAR,
                        quarantine_reason VARCHAR,
                        salience_score DOUBLE,
                        quarantined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn_ddb.execute("""
                    CREATE TABLE IF NOT EXISTS news (
                        _id VARCHAR,
                        _source VARCHAR,
                        _ingested_at VARCHAR,
                        _source_url VARCHAR,
                        _checksum_md5 VARCHAR,
                        _schema_version VARCHAR,
                        title VARCHAR,
                        published_at VARCHAR,
                        summary VARCHAR,
                        "content" VARCHAR,
                        url VARCHAR,
                        "source" VARCHAR,
                        source_domain VARCHAR,
                        source_url VARCHAR,
                        image_url VARCHAR,
                        stream_type VARCHAR,
                        tickers VARCHAR,
                        salience_score DOUBLE,
                        is_quant_relevant BIGINT,
                        simhash_64 VARCHAR,
                        primary_ticker VARCHAR,
                        sentiment_score DOUBLE,
                        sentiment_label VARCHAR,
                        sentiment_confidence DOUBLE
                    )
                """)
                conn_ddb.execute("""
                    CREATE TABLE IF NOT EXISTS silver_news_sentiment (
                        article_id VARCHAR,
                        symbol VARCHAR,
                        published_at VARCHAR,
                        title VARCHAR,
                        summary VARCHAR,
                        "source" VARCHAR,
                        url VARCHAR,
                        image_url VARCHAR,
                        sentiment_score DOUBLE,
                        sentiment_label VARCHAR,
                        sentiment_confidence DOUBLE,
                        is_quant_relevant BIGINT,
                        entity_salience_score DOUBLE,
                        _processed_at VARCHAR
                    )
                """)
                for q_art in quarantined_items:
                    conn_ddb.execute("""
                        INSERT OR REPLACE INTO silver_quarantine_news 
                        (article_id, symbol, published_at, title, summary, source, url, image_url, quarantine_reason, salience_score, quarantined_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """, [
                        q_art.get("_id"),
                        q_art.get("primary_ticker") or (q_art.get("tickers", "").split(",")[0] if q_art.get("tickers") else "VCB"),
                        q_art.get("published_at"),
                        q_art.get("title"),
                        q_art.get("summary"),
                        q_art.get("source"),
                        q_art.get("source_url") or q_art.get("url"),
                        q_art.get("image_url"),
                        q_art.get("quarantine_reason") or "LOW_SALIENCE",
                        float(q_art.get("salience_score", 0.0))
                    ])
                for c_art in quant_clean_items:
                    art_id = c_art.get("_id")
                    conn_ddb.execute("DELETE FROM news WHERE _id = ?", [art_id])
                    conn_ddb.execute("""
                        INSERT INTO news 
                        (_id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version,
                         title, published_at, summary, "content", url, "source", source_domain, source_url,
                         image_url, stream_type, tickers, salience_score, is_quant_relevant,
                         simhash_64, primary_ticker, sentiment_score, sentiment_label, sentiment_confidence)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [
                        art_id,
                        c_art.get("_source") or c_art.get("source"),
                        c_art.get("_ingested_at"),
                        c_art.get("_source_url") or c_art.get("url"),
                        c_art.get("_checksum_md5"),
                        c_art.get("_schema_version", "6.0.0"),
                        c_art.get("title"),
                        c_art.get("published_at"),
                        c_art.get("summary", ""),
                        c_art.get("content", ""),
                        c_art.get("url") or c_art.get("source_url"),
                        c_art.get("source"),
                        c_art.get("source_domain", "cafef.vn"),
                        c_art.get("source_url") or c_art.get("url"),
                        c_art.get("image_url"),
                        c_art.get("stream_type", "SYMBOL_STREAM"),
                        c_art.get("tickers", ""),
                        float(c_art.get("salience_score", 1.0)),
                        1 if c_art.get("is_quant_relevant", True) else 0,
                        str(c_art.get("simhash_64", "")),
                        c_art.get("primary_ticker") or (c_art.get("tickers", "").split(",")[0] if c_art.get("tickers") else "VCB"),
                        float(c_art.get("sentiment_score", 0.0)),
                        str(c_art.get("sentiment_label", "NEUTRAL")),
                        float(c_art.get("sentiment_confidence", 0.8))
                    ])

                    sym = c_art.get("primary_ticker") or (c_art.get("tickers", "").split(",")[0] if c_art.get("tickers") else "VCB")
                    conn_ddb.execute("DELETE FROM silver_news_sentiment WHERE article_id = ? AND symbol = ?", [art_id, sym])
                    conn_ddb.execute("""
                        INSERT INTO silver_news_sentiment 
                        (article_id, symbol, published_at, title, summary, "source", url, image_url,
                         sentiment_score, sentiment_label, sentiment_confidence, is_quant_relevant,
                         entity_salience_score, _processed_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    """, [
                        art_id,
                        sym,
                        c_art.get("published_at"),
                        c_art.get("title"),
                        c_art.get("summary", ""),
                        c_art.get("source", ""),
                        c_art.get("source_url") or c_art.get("url", ""),
                        c_art.get("image_url", ""),
                        float(c_art.get("sentiment_score", 0.0)),
                        str(c_art.get("sentiment_label", "NEUTRAL")),
                        float(c_art.get("sentiment_confidence", 0.8)),
                        1,
                        float(c_art.get("salience_score", 1.0))
                    ])
                conn_ddb.close()
            except Exception as e:
                logger.error(f"Lỗi đồng bộ tin tức sang DuckDB: {e}")

        logger.info(f"Đã đồng bộ {len(articles)} bài báo: {len(quant_clean_items)} bài sạch, {len(quarantined_items)} bài cách ly.")
        return {
            "total": len(articles),
            "quarantined": len(quarantined_items),
            "quant_clean": len(quant_clean_items)
        }
