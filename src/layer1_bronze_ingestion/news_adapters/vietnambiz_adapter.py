"""VietnamBiz News Source Adapter.

Thu thập tin tức tài chính ngân hàng từ VietnamBiz.
"""

import logging
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import List, Dict, Any
from bs4 import BeautifulSoup

from src.layer1_bronze_ingestion.news_adapters.base_adapter import BaseNewsSourceAdapter

logger = logging.getLogger(__name__)

VIETNAMBIZ_FEED_URL = "https://vietnambiz.vn/tai-chinh/ngan-hang.htm"


class VietnamBizAdapter(BaseNewsSourceAdapter):
    """Adapter chuyên biệt cào tin tức từ VietnamBiz."""

    def __init__(self, timeout: int = 15):
        super().__init__(name="vietnambiz", source_domain="vietnambiz.vn", timeout=timeout)

    def fetch_feed(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Quét danh mục Tài chính - Ngân hàng của VietnamBiz."""
        articles = []
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes
            status_code, raw_bytes, _ = safe_http_get_bytes(
                self.session, VIETNAMBIZ_FEED_URL, timeout=self.timeout, max_bytes=5 * 1024 * 1024
            )
            if status_code != 200:
                logger.warning(f"[VietnamBiz] HTTP {status_code} khi tải danh mục")
                return []

            soup = BeautifulSoup(raw_bytes, "html.parser")
            items = soup.find_all("div", class_="item") or soup.find_all("article") or soup.find_all("div", class_="item-news")

            for item in items:
                target_a = None
                for a in item.find_all("a"):
                    text = a.get_text(strip=True)
                    href = a.get("href", "").strip()
                    if len(text) >= 15 and href.endswith(".htm") and "tai-chinh" not in text.lower():
                        target_a = a
                        break

                if not target_a:
                    continue

                href = target_a["href"].strip()
                full_url = href if href.startswith("http") else f"https://vietnambiz.vn{href}"
                clean_url = full_url.split("?")[0].strip()
                title = target_a.get_text(strip=True)

                img_tag = item.find("img")
                img_url = ""
                if img_tag:
                    img_url = img_tag.get("src") or img_tag.get("data-src") or ""

                summary_tag = item.find("p", class_="sapo") or item.find("p") or item.find("div", class_="summary")
                summary = summary_tag.get_text(strip=True) if summary_tag else title

                articles.append({
                    "title": title,
                    "url": clean_url,
                    "summary": summary,
                    "image_url": img_url,
                    "published_at": "",
                    "source": "vietnambiz",
                    "source_domain": self.source_domain
                })

                if len(articles) >= limit:
                    break

        except Exception as e:
            logger.error(f"[VietnamBiz] Lỗi quét danh mục: {e}")
            raise

        return articles

    def scrape_detail(self, url: str) -> Dict[str, Any]:
        """Bóc tách toàn văn bài viết từ VietnamBiz."""
        content = ""
        image_url = ""
        pub_time = ""

        from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes
        status_code, raw_bytes, _ = safe_http_get_bytes(
            self.session, url, timeout=self.timeout, max_bytes=2 * 1024 * 1024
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
            soup.find("div", class_="article-body-content") or
            soup.find("div", class_="content-detail") or
            soup.find("div", class_="detail-content") or
            soup.find("div", class_="post-content") or
            soup.find("article")
        )

        # Áp dụng Quy tắc 3 tầng lựa chọn ảnh (Tuyệt đối không lấy ảnh AI)
        final_image_url = self.resolve_article_image(
            cover_image=image_url,
            content_soup=content_div
        )

        if content_div:
            for ad in content_div.find_all(class_=["relate-news", "box-taitro", "ads"]):
                ad.decompose()
            content = self.clean_soup_text(content_div)

        return {
            "content": content,
            "image_url": final_image_url,
            "published_at": pub_time
        }
