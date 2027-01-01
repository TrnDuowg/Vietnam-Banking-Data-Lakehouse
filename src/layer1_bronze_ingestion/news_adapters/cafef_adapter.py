"""CafeF News Source Adapter.

Thu thập tin tức tài chính ngân hàng từ CafeF RSS và trang chi tiết bài viết.
"""

import time
import logging
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import List, Dict, Any, Optional
from bs4 import BeautifulSoup

from src.layer1_bronze_ingestion.news_adapters.base_adapter import BaseNewsSourceAdapter

logger = logging.getLogger(__name__)

CAFEF_RSS_URL = "https://cafef.vn/tai-chinh-ngan-hang.rss"


class CafeFAdapter(BaseNewsSourceAdapter):
    """Adapter chuyên biệt cào tin tức từ CafeF."""

    def __init__(self, timeout: int = 15):
        super().__init__(name="cafef", source_domain="cafef.vn", timeout=timeout)

    def fetch_feed(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Quét RSS chuyên mục Tài chính - Ngân hàng của CafeF."""
        articles = []
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes, safe_parse_xml
            status_code, raw_bytes, _ = safe_http_get_bytes(self.session, CAFEF_RSS_URL, timeout=self.timeout)
            if status_code != 200:
                logger.warning(f"[CafeF] Lỗi HTTP status {status_code} khi tải RSS")
                return []

            root = safe_parse_xml(raw_bytes)
            for item in root.findall(".//item"):
                title_elem = item.find("title")
                link_elem = item.find("link")
                pub_elem = item.find("pubDate")
                desc_elem = item.find("description")

                title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
                url = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
                if not title or not url:
                    continue

                clean_url = url.split("?")[0].strip()
                summary = ""
                image_url = ""
                if desc_elem is not None and desc_elem.text:
                    soup_desc = BeautifulSoup(desc_elem.text, "html.parser")
                    summary = soup_desc.get_text(strip=True)
                    img_tag = soup_desc.find("img")
                    if img_tag and img_tag.get("src"):
                        image_url = img_tag.get("src").strip()

                pub_time = ""
                if pub_elem is not None and pub_elem.text:
                    try:
                        dt = parsedate_to_datetime(pub_elem.text)
                        pub_time = dt.strftime("%Y-%m-%d %H:%M:%S")
                    except Exception:
                        pub_time = ""

                articles.append({
                    "title": title,
                    "url": clean_url,
                    "summary": summary or title,
                    "image_url": image_url,
                    "published_at": pub_time,
                    "source": "cafef",
                    "source_domain": self.source_domain
                })

                if len(articles) >= limit:
                    break

        except Exception as e:
            logger.error(f"[CafeF] Lỗi bóc tách RSS: {e}")
            raise

        return articles

    def scrape_detail(self, url: str) -> Dict[str, Any]:
        """Bóc tách toàn văn bài viết và meta og:image của CafeF."""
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
            soup.find("div", class_="fck_detail") or
            soup.find("div", class_="detail-content") or
            soup.find("div", class_="content-detail") or
            soup.find("div", {"id": "mainContent"}) or
            soup.find("article")
        )

        # Áp dụng Quy tắc 3 tầng lựa chọn ảnh (Tuyệt đối không lấy ảnh AI)
        final_image_url = self.resolve_article_image(
            cover_image=image_url,
            content_soup=content_div
        )

        if content_div:
            for ad in content_div.find_all(class_=["link-content-footer", "relate-news", "box-taitro", "ads"]):
                ad.decompose()
            content = self.clean_soup_text(content_div)

        return {
            "content": content,
            "image_url": final_image_url,
            "published_at": pub_time
        }
