"""VnEconomy News Source Adapter.

Thu thập tin tức ngành ngân hàng từ VnEconomy.
"""

import logging
import time
from typing import List, Dict, Any
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

from src.layer1_bronze_ingestion.news_adapters.base_adapter import BaseNewsSourceAdapter

logger = logging.getLogger(__name__)

VNECONOMY_SECTOR_URL = "https://vneconomy.vn/tai-chinh-ngan-hang.htm"


class VnEconomyAdapter(BaseNewsSourceAdapter):
    """Adapter chuyên biệt cào tin tức từ VnEconomy."""

    def __init__(self, timeout: int = 15, max_retries: int = 3):
        super().__init__(name="vneconomy", source_domain="vneconomy.vn", timeout=timeout)
        self.max_retries = max(1, int(max_retries))

    def _fetch_bytes_with_retry(self, url: str, max_bytes: int) -> tuple[int, bytes, str]:
        from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes

        conn_timeout = min(5.0, float(self.timeout))
        read_timeout = float(self.timeout)
        for attempt in range(1, self.max_retries + 1):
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
                if attempt < self.max_retries:
                    logger.warning(f"[VnEconomy] Lỗi kết nối/TLS tạm thời ({attempt}/{self.max_retries}) cho {url}: {exc}")
                    time.sleep(0.4 * attempt)
                    continue
                raise
        raise ConnectionError(f"Failed to fetch {url}")

    def fetch_feed(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Quét danh mục Tài chính - Ngân hàng của VnEconomy."""
        articles = []
        try:
            status_code, raw_bytes, _ = self._fetch_bytes_with_retry(
                VNECONOMY_SECTOR_URL, max_bytes=5 * 1024 * 1024
            )
            if status_code != 200:
                logger.warning(f"[VnEconomy] HTTP {status_code} khi tải danh mục")
                return []

            soup = BeautifulSoup(raw_bytes, "html.parser")
            items = soup.find_all("article") or soup.find_all("div", class_="story")

            for item in items:
                target_a = None
                for a in item.find_all("a"):
                    text = a.get_text(strip=True)
                    href = a.get("href", "").strip()
                    if len(text) >= 15 and href.endswith(".htm"):
                        target_a = a
                        break

                if not target_a:
                    continue

                href = target_a["href"].strip()
                full_url = urljoin("https://vneconomy.vn/", href)
                clean_url = full_url.split("?")[0].strip()
                title = target_a.get_text(strip=True)

                img_tag = item.find("img")
                img_url = ""
                if img_tag:
                    img_url = img_tag.get("src") or img_tag.get("data-src") or ""

                summary_tag = item.find("p") or item.find("div", class_="story__summary")
                summary = summary_tag.get_text(strip=True) if summary_tag else title

                time_tag = item.find("time") or item.find("span", class_="story__time")
                pub_time = time_tag.get_text(strip=True) if time_tag else ""

                articles.append({
                    "title": title,
                    "url": clean_url,
                    "summary": summary,
                    "image_url": img_url,
                    "published_at": pub_time,
                    "source": "vneconomy",
                    "source_domain": self.source_domain
                })

                if len(articles) >= limit:
                    break

        except Exception as e:
            logger.error(f"[VnEconomy] Lỗi quét danh mục: {e}")
            raise

        return articles

    def scrape_detail(self, url: str) -> Dict[str, Any]:
        """Bóc tách toàn văn bài viết từ VnEconomy."""
        content = ""
        image_url = ""
        pub_time = ""

        status_code, raw_bytes, _ = self._fetch_bytes_with_retry(
            url, max_bytes=2 * 1024 * 1024
        )
        if status_code != 200:
            raise ConnectionError(f"HTTP {status_code} when fetching {url}")

        soup = BeautifulSoup(raw_bytes, "html.parser")

        og_img = soup.find("meta", property="og:image")
        if og_img and og_img.get("content"):
            image_url = og_img.get("content").strip()

        pub_meta = soup.find("meta", property="article:published_time") or soup.find("meta", {"name": "pubdate"})
        if pub_meta and pub_meta.get("content"):
            pub_time = pub_meta.get("content").strip()[:19].replace("T", " ")

        content_div = (
            soup.find("div", class_="detail__content") or
            soup.find("div", class_="post-content") or
            soup.find("div", id="mainContent") or
            soup.find("article")
        )

        if content_div:
            for ad in content_div.find_all(class_=["relate-news", "box-taitro", "ads"]):
                ad.decompose()
            content = self.clean_soup_text(content_div)

        return {
            "content": content,
            "image_url": image_url,
            "published_at": pub_time
        }
