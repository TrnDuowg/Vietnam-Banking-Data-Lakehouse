"""Base Abstract Adapter for News Sources.

Tuân thủ Source Adapter Pattern & Code Simplification:
- Quy định hợp đồng chuẩn (Interface Contract) cho mọi adapter cào báo.
- Cung cấp tiện ích dọn dẹp HTML và bóc tách meta og:image / publication time dùng chung.
"""

import time
import random
import logging
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

COMMON_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:130.0) Gecko/20100101 Firefox/130.0"
]


class BaseNewsSourceAdapter(ABC):
    """Lớp cơ sở trừu tượng cho mọi nguồn cào tin tức."""

    def __init__(self, name: str, source_domain: str, timeout: int = 15):
        self.name = name
        self.source_domain = source_domain
        self.timeout = timeout
        self.session = requests.Session()
        self._setup_session()

    def _setup_session(self):
        """Khởi tạo header và xoay vòng User-Agent."""
        ua = random.choice(COMMON_USER_AGENTS)
        self.session.headers.update({
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7"
        })

    @abstractmethod
    def fetch_feed(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Thu thập danh sách bài báo mới nhất từ RSS hoặc trang danh mục."""
        pass

    @abstractmethod
    def scrape_detail(self, url: str) -> Dict[str, Any]:
        """Bóc tách toàn văn, ảnh đại diện và thời gian xuất bản từ trang chi tiết."""
        pass

    def clean_soup_text(self, soup: BeautifulSoup) -> str:
        """Loại bỏ thẻ rác không phải nội dung báo và lấy văn bản sạch."""
        for tag in soup(["script", "style", "iframe", "video", "button", "nav", "footer", "header"]):
            tag.decompose()
        return soup.get_text(separator=" ", strip=True)

    @staticmethod
    def is_ai_image(image_url: Optional[str]) -> bool:
        """Nhận diện ảnh do AI tạo (ChatGPT, DALL-E, Midjourney, v.v.)."""
        if not image_url or not isinstance(image_url, str):
            return False
        u = image_url.lower()
        ai_indicators = [
            "chatgpt-image", "chatgpt_image", "chatgpt", "dall-e", "dalle", 
            "midjourney", "bing-image", "bing_image", "ai-generated", "ai_generated", 
            "genai", "copilot", "stable-diffusion", "stablediffusion", "firefly"
        ]
        return any(ind in u for ind in ai_indicators)

    def resolve_article_image(
        self,
        cover_image: Optional[str],
        content_soup: Optional[BeautifulSoup],
        symbol: Optional[str] = None
    ) -> str:
        """Quy tắc 3 tầng lựa chọn ảnh bài báo (Tuyệt đối không lấy ảnh AI):
        1. Ưu tiên 1: Ảnh bìa đại diện (Cover/Thumbnail/og:image) nếu sạch và không chứa yếu tố AI.
        2. Ưu tiên 2: Ảnh biểu đồ / số liệu thực tế đầu tiên trong thân bài (không chứa AI).
        3. Ưu tiên 3: Logo ngân hàng chính thức (Fallback cuối cùng khi không có ảnh thực tế).
        """
        # Tầng 1: Ảnh bìa đại diện nếu sạch và không phải ảnh AI
        if cover_image and isinstance(cover_image, str):
            clean_cover = cover_image.strip()
            if (clean_cover.startswith("http://") or clean_cover.startswith("https://")) and not self.is_ai_image(clean_cover):
                return clean_cover

        # Tầng 2: Tìm ảnh biểu đồ / số liệu thực tế trong thân bài
        if content_soup:
            body_imgs = content_soup.find_all("img")
            for img in body_imgs:
                src = img.get("src") or img.get("data-src") or ""
                src = src.strip()
                if not src:
                    continue
                if not (src.startswith("http://") or src.startswith("https://")):
                    if src.startswith("//"):
                        src = f"https:{src}"
                    elif src.startswith("/"):
                        src = f"https://{self.source_domain}{src}"
                    else:
                        continue

                # Loại bỏ ảnh AI
                if self.is_ai_image(src):
                    continue

                # Loại bỏ các ảnh icon, avatar tác giả, box header trang trí nhỏ
                src_lower = src.lower()
                if any(x in src_lower for x in ["icon", "avatar-author", "logo", "box-header", "spacer", "thumb"]):
                    continue

                # Tìm thấy ảnh số liệu / biểu đồ thực tế
                return src

        # Tầng 3: Logo ngân hàng chính thức
        sym = (symbol or "VCB").strip().upper()
        return f"https://img.vietstock.vn/logo/{sym}.png"
