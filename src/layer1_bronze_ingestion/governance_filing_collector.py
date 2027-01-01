"""Thu thập bù Báo cáo Tình hình Quản trị Công ty (2024–2026) & Công bố Cổ đông >= 1% (Luật TCTD 2024).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_24_GOVERNANCE_OWNERSHIP_DATA_COVERAGE_SPEC.md
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from src.layer1_bronze_ingestion.filing_downloader import FilingDownloader

logger = logging.getLogger(__name__)


class GovernanceFilingCollector:
    """Quét CafeF Events để tải bù PDF BCQT còn thiếu (2024–2026) và CBTT cổ đông >= 1%."""

    CAFEF_BASE = "https://cafef.vn"

    def __init__(self, timeout: int = 20, delay: float = 0.25):
        self.timeout = timeout
        self.delay = delay
        self.downloader = FilingDownloader(timeout=timeout)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
                "Referer": "https://cafef.vn/du-lieu.chn",
            }
        )

    @staticmethod
    def classify_event_title(title: str) -> str:
        """Phân loại tiêu đề sự kiện CBTT: CORPORATE_GOVERNANCE / INTERNAL_REGULATION / SHAREHOLDER_1PCT / OTHER."""
        low = (title or "").lower()
        if any(
            k in low
            for k in (
                "sở hữu từ 1%",
                "so huu tu 1%",
                "sở hữu trên 1%",
                "nắm giữ từ 1%",
                "nắm từ 1%",
                "cổ đông sở hữu 1%",
                "từ 1% vốn điều lệ",
                "trên 1% vốn điều lệ",
            )
        ):
            return "SHAREHOLDER_1PCT"
        if any(
            k in low
            for k in (
                "quy chế nội bộ",
                "quy che noi bo",
                "điều lệ ngân hàng",
                "điều lệ công ty",
                "sửa đổi điều lệ",
                "bổ sung điều lệ",
                "dieu le cong ty",
                "dieu le ngan hang",
            )
        ):
            return "INTERNAL_REGULATION"
        if any(
            k in low
            for k in (
                "báo cáo tình hình quản trị",
                "bao cao tinh hinh quan tri",
                "báo cáo quản trị công ty",
                "bao cao quan tri cong ty",
                "tình hình quản trị công ty",
                "quản trị 6 tháng",
                "quản trị bán niên",
                "quản trị năm 20",
            )
        ):
            return "CORPORATE_GOVERNANCE"
        return "OTHER"

    @staticmethod
    def _parse_vn_date(raw: str) -> str:
        s = (raw or "").strip()
        m = re.search(r"(\d{2})/(\d{2})/(\d{4})", s)
        if m:
            return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        m2 = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
        if m2:
            return m2.group(0)
        return ""

    def parse_cafef_event_list(self, html: str, symbol: str) -> List[Dict[str, Any]]:
        """Parse danh sách sự kiện từ HTML của Events_RelatedNews_New.aspx."""
        if not html:
            return []
        soup = BeautifulSoup(html, "html.parser")
        sym = symbol.upper().strip()
        items: List[Dict[str, Any]] = []
        for li in soup.select("li"):
            a = li.find("a", href=True)
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            kind = self.classify_event_title(title)
            if kind not in ("CORPORATE_GOVERNANCE", "SHAREHOLDER_1PCT"):
                continue
            href = a["href"].strip()
            full_url = urljoin(self.CAFEF_BASE, href)
            time_span = li.find("span", class_="time") or li.find("span")
            pub_date = self._parse_vn_date(time_span.get_text(" ", strip=True) if time_span else "")
            items.append(
                {
                    "symbol": sym,
                    "title": title,
                    "event_kind": kind,
                    "event_url": full_url,
                    "published_date": pub_date,
                }
            )
        return items

    def scan_cafef_events(
        self,
        symbol: str,
        max_pages: int = 8,
        min_year: int = 2024,
    ) -> List[Dict[str, Any]]:
        """Quét nhiều trang CafeF Events (Type=2 & Type=1) cho một mã ngân hàng."""
        sym = symbol.upper().strip()
        seen_urls: Set[str] = set()
        results: List[Dict[str, Any]] = []
        for event_type in (2, 1):
            for page in range(1, max_pages + 1):
                url = (
                    f"{self.CAFEF_BASE}/du-lieu/Ajax/Events_RelatedNews_New.aspx"
                    f"?symbol={sym}&floorID=0&configID=0&PageIndex={page}&PageSize=30&Type={event_type}"
                )
                try:
                    from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes
                    status_code, body_bytes, _ = safe_http_get_bytes(self.session, url, timeout=self.timeout)
                    body_text = body_bytes.decode("utf-8", errors="replace")
                    if status_code != 200 or not body_text.strip():
                        break
                    parsed = self.parse_cafef_event_list(body_text, sym)
                    # Stop early if all items on page are older than min_year
                    soup = BeautifulSoup(body_text, "html.parser")
                    all_dates = [
                        self._parse_vn_date(sp.get_text(" ", strip=True))
                        for sp in soup.select("li span.time")
                    ]
                    valid_years = [int(d[:4]) for d in all_dates if len(d) >= 4 and d[:4].isdigit()]
                    for item in parsed:
                        pub_yr = int(item["published_date"][:4]) if len(item["published_date"]) >= 4 else 9999
                        if pub_yr < min_year:
                            continue
                        if item["event_url"] not in seen_urls:
                            seen_urls.add(item["event_url"])
                            results.append(item)
                    if valid_years and max(valid_years) < min_year:
                        break
                    if not soup.select("li a"):
                        break
                except Exception as exc:
                    logger.warning("[%s] CafeF Events page %d (Type=%d) lỗi: %s", sym, page, event_type, exc)
                    break
                if self.delay > 0:
                    time.sleep(self.delay * 0.5)
        return results

    def extract_pdf_urls_from_event_page(self, event_url: str) -> List[str]:
        """Lấy tất cả đường dẫn tải tệp PDF từ trang chi tiết sự kiện CafeF."""
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes
            status_code, body_bytes, _ = safe_http_get_bytes(self.session, event_url, timeout=self.timeout)
            if status_code != 200:
                return []
            body_text = body_bytes.decode("utf-8", errors="replace")
            pdfs = re.findall(r'https?://[^\s"\'<>]+\.pdf(?:\?[^\s"\'<>]*)?', body_text, re.I)
            dedup: List[str] = []
            seen: Set[str] = set()
            for u in pdfs:
                clean = u.strip()
                if clean not in seen:
                    seen.add(clean)
                    dedup.append(clean)
            return dedup
        except Exception as exc:
            logger.warning("Lỗi tải trang sự kiện %s: %s", event_url, exc)
            return []

    @staticmethod
    def _infer_fiscal_year_and_period(title: str, pub_date: str) -> Tuple[int, str]:
        low = (title or "").lower()
        m_yr = re.search(r"20(1[0-9]|2[0-9])", low)
        yr = int(m_yr.group(0)) if m_yr else (int(pub_date[:4]) if len(pub_date) >= 4 else 2026)
        if any(k in low for k in ("6 tháng", "6 thang", "bán niên", "ban nien", "6m")):
            period = "SEMI_ANNUAL"
        else:
            period = "ANNUAL"
        return yr, period

    def download_missing_filings(
        self,
        symbols: List[str],
        bronze_pdf_dir: Path,
        known_sha256: Set[str],
        known_source_urls: Set[str],
        max_pages: int = 8,
        min_year: int = 2024,
    ) -> List[Dict[str, Any]]:
        """Quét và tải các PDF BCQT / CBTT >= 1% còn thiếu về 02_bronze_raw/ir_filings_pdf."""
        downloaded_records: List[Dict[str, Any]] = []
        batch_id = f"batch_gov_backfill_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"

        for sym in [s.upper().strip() for s in symbols]:
            events = self.scan_cafef_events(sym, max_pages=max_pages, min_year=min_year)
            logger.info("[%s] Quét CafeF Events phát hiện %d sự kiện BCQT/1%% từ %d+.", sym, len(events), min_year)
            for ev in events:
                pdf_urls = self.extract_pdf_urls_from_event_page(ev["event_url"])
                for pdf_url in pdf_urls:
                    clean_url = pdf_url.split("?")[0].strip()
                    if clean_url in known_source_urls or pdf_url in known_source_urls:
                        continue
                    try:
                        pdf_bytes = self.downloader.download_filing(pdf_url)
                        val = self.downloader.validate_pdf_bytes(pdf_bytes)
                        if not val.get("valid"):
                            logger.warning("[%s] Bỏ qua PDF không hợp lệ (%s): %s", sym, pdf_url, val.get("reason"))
                            continue
                        sha_hex = hashlib.sha256(pdf_bytes).hexdigest()
                        if sha_hex in known_sha256:
                            continue
                        md5_hex = hashlib.md5(pdf_bytes).hexdigest()
                        yr, period = self._infer_fiscal_year_and_period(ev["title"], ev["published_date"])
                        pub_year = int(ev["published_date"][:4]) if len(ev["published_date"]) >= 4 else yr
                        doc_sub = (
                            "corporate_governance"
                            if ev["event_kind"] == "CORPORATE_GOVERNANCE"
                            else "shareholders_1pct"
                        )
                        orig_name = Path(clean_url).name or f"{sym}_{yr}_{sha_hex[:8]}.pdf"
                        safe_sym = re.sub(r"[^A-Z0-9]", "", sym) or "UNKNOWN"
                        safe_slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", orig_name)[:80]
                        target_dir = bronze_pdf_dir / f"symbol={safe_sym}" / f"year={pub_year}" / f"doc_type={doc_sub}"
                        target_dir.mkdir(parents=True, exist_ok=True)
                        fname = f"{safe_sym}_{yr}_{ev['event_kind']}_{sha_hex[:8]}_{safe_slug}"
                        if not fname.lower().endswith(".pdf"):
                            fname += ".pdf"
                        dest = target_dir / fname
                        tmp = dest.with_suffix(".tmp.pdf")
                        tmp.write_bytes(pdf_bytes)
                        tmp.replace(dest)

                        file_id = f"sha256:{sha_hex}"
                        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                        meta = {
                            "ingestion_id": file_id,
                            "dedup_key": sha_hex,
                            "batch_id": batch_id,
                            "target_scope": sym,
                            "source_name": "CAFEF_EVENTS",
                            "source_url": pdf_url,
                            "ingested_at": now_utc,
                            "raw_storage_path": str(dest),
                            "checksum_md5": md5_hex,
                            "http_status": 200,
                            "ticker": sym,
                            "announcement_title": ev["title"],
                            "ir_category_raw": ev["event_kind"],
                            "published_date": ev["published_date"] or None,
                            "original_filename": orig_name,
                            "file_size_bytes": len(pdf_bytes),
                            "mime_type": "application/pdf",
                            "page_count": int(val.get("total_pages") or 0),
                            "sha256_checksum": sha_hex,
                            "fiscal_year": yr,
                            "report_period": period,
                            "filing_year": pub_year,
                            "is_text_based": int(bool(val.get("is_text_based"))),
                            "file_name": fname,
                            "file_path": str(dest),
                            "event_kind": ev["event_kind"],
                        }
                        sidecar = dest.with_suffix(".pdf.metadata.json")
                        sidecar.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

                        known_sha256.add(sha_hex)
                        known_source_urls.add(clean_url)
                        downloaded_records.append(meta)
                        logger.info("[%s] Tải thành công (%d trang): %s", sym, meta["page_count"], fname)
                    except Exception as exc:
                        logger.warning("[%s] Lỗi tải PDF %s: %s", sym, pdf_url, exc)
                    if self.delay > 0:
                        time.sleep(self.delay)
        return downloaded_records
