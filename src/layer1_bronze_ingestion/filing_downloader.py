"""Tải và kiểm định tính toàn vẹn của tệp PDF Báo cáo tài chính & Hồ sơ pháp lý ngân hàng.

Tuân thủ nghiêm ngặt DATA_SOURCES_AND_INGESTION_SPEC.md v6.0 (Mục 3.4.2 & 3.4.3 & Bẫy 4):
- Quản trị 7 nhóm hồ sơ pháp lý chuẩn hóa theo Thông tư 96/2020/TT-BTC.
- Hệ thống Khử Trùng Lặp 3 Lớp (Pre-flight Cache -> Local Disk Fingerprint -> Binary SHA-256).
- Kiểm định 3 Cổng kỹ thuật: Kích thước > 10 KB, Magic Bytes `%PDF-`, Text layer vs Scanned.
- Sinh tệp Sidecar Metadata JSON chuẩn hóa đi kèm.
- Cấu trúc lưu trữ Bronze: filings/symbol={SYM}/year={YYYY}/doc_type={TYPE}/
"""

import os
import io
import re
import json
import hashlib
import ipaddress
import logging
import socket
from typing import Dict, Any, Optional, Set, List
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
import requests
import pypdf

MAX_FILING_DOWNLOAD_BYTES = 50 * 1024 * 1024
_MAX_SAFE_REDIRECTS = 3


def validate_public_http_url(url: str) -> None:
    """Validate that url uses http(s) and does not resolve to loopback, private, or link-local IPs."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Unsupported or malformed URL: {url}")
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith(".local"):
        raise ValueError(f"Blocked internal hostname in URL: {host}")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"Blocked non-public IP literal in URL: {host}")
        return
    except ValueError as exc:
        if "Blocked non-public IP literal" in str(exc):
            raise
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        return
    for info in infos:
        addr_str = info[4][0]
        ip = ipaddress.ip_address(addr_str)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"Blocked DNS resolution to non-public IP ({addr_str}) for host: {host}")

logger = logging.getLogger(__name__)

# Danh mục 7 Trụ Cột Hồ sơ Pháp lý theo Thông tư 96/2020/TT-BTC
FILING_PILLARS_REGISTRY = {
    "financial_reports": {
        "name": "Báo cáo tài chính các kỳ & Giải trình",
        "keywords": ["báo cáo tài chính", "bctc", "giải trình", "kiểm toán", "soát xét", "kết quả kinh doanh", "báo cáo tài chính hợp nhất", "báo cáo tài chính riêng"]
    },
    "agm_packages": {
        "name": "Trọn bộ Mùa họp Đại hội đồng cổ đông",
        "keywords": ["đại hội đồng cổ đông", "đhcđ", "đhđcđ", "nghị quyết đhcđ", "nghị quyết đại hội", "tờ trình", "biên bản kiểm phiếu", "thông báo mời họp", "quy chế biểu quyết"]
    },
    "bod_resolutions": {
        "name": "Nghị quyết & Biên bản họp HĐQT",
        "keywords": ["nghị quyết hđqt", "nq hđqt", "hội đồng quản trị", "trả cổ tức", "chi trả cổ tức", "phát hành trái phiếu", "tăng vốn điều lệ", "esop", "bổ nhiệm", "hạn mức"]
    },
    "prospectus": {
        "name": "Bản cáo bạch & Hồ sơ chào bán",
        "keywords": ["bản cáo bạch", "cáo bạch", "chào bán", "hồ sơ niêm yết", "chào bán trái phiếu", "chào bán cổ phiếu"]
    },
    "corporate_governance": {
        "name": "Báo cáo Tình hình Quản trị Công ty",
        "keywords": ["quản trị công ty", "tình hình quản trị", "quản trị bán niên"]
    },
    "stock_transactions": {
        "name": "Công bố thông tin Giao dịch Cổ phiếu",
        "keywords": ["giao dịch cổ phiếu", "kết quả giao dịch", "người nội bộ", "cổ đông lớn", "người có liên quan", "đăng ký giao dịch"]
    },
    "annual_reports": {
        "name": "Báo cáo Thường niên",
        "keywords": ["báo cáo thường niên", "annual report"]
    }
}


class FilingDownloader:
    """Tải và kiểm định tính toàn vẹn của tệp PDF 7 Trụ Cột Pháp Lý."""

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        })

    def classify_document_type(self, title: str, file_name: str = "") -> str:
        """Phân loại hồ sơ pháp lý vào 1 trong 7 trụ cột theo Thông tư 96/2020/TT-BTC."""
        text = f"{title or ''} {file_name or ''}".lower()

        # Kiểm tra theo thứ tự ưu tiên
        if any(kw in text for kw in FILING_PILLARS_REGISTRY["annual_reports"]["keywords"]):
            return "annual_reports"
        if any(kw in text for kw in FILING_PILLARS_REGISTRY["corporate_governance"]["keywords"]):
            return "corporate_governance"
        if any(kw in text for kw in FILING_PILLARS_REGISTRY["prospectus"]["keywords"]):
            return "prospectus"
        if any(kw in text for kw in FILING_PILLARS_REGISTRY["agm_packages"]["keywords"]):
            return "agm_packages"
        if any(kw in text for kw in FILING_PILLARS_REGISTRY["bod_resolutions"]["keywords"]):
            return "bod_resolutions"
        if any(kw in text for kw in FILING_PILLARS_REGISTRY["stock_transactions"]["keywords"]):
            return "stock_transactions"
        if any(kw in text for kw in FILING_PILLARS_REGISTRY["financial_reports"]["keywords"]):
            return "financial_reports"

        # Mặc định thuộc nhóm Báo cáo tài chính
        return "financial_reports"

    def is_duplicate_preflight(self, url: str, cache_urls: Set[str]) -> bool:
        """Vòng 1: Kiểm tra URL gốc đã tồn tại trong Pre-flight Cache hay chưa."""
        if not url:
            return False
        clean = url.split("?")[0].strip()
        return clean in cache_urls or url in cache_urls

    def is_duplicate_disk(self, file_path: str) -> bool:
        """Vòng 2: Kiểm tra tệp đã tồn tại trên đĩa cứng cục bộ hay chưa."""
        return os.path.exists(file_path) and os.path.getsize(file_path) > 0

    def is_duplicate_hash(self, sha256_hash: str, known_hashes: Set[str]) -> bool:
        """Vòng 3: Kiểm tra mã băm SHA-256 đã tồn tại trong kho Lakehouse hay chưa."""
        return sha256_hash in known_hashes

    def download_filing(self, url: str) -> bytes:
        """Tải tệp PDF trực tiếp từ nguồn URL ngoại sinh với kiểm tra SSRF và giới hạn dung lượng."""
        current_url = url
        for _ in range(_MAX_SAFE_REDIRECTS + 1):
            validate_public_http_url(current_url)
            with self.session.get(current_url, timeout=self.timeout, allow_redirects=False, stream=True) as resp:
                if resp.is_redirect or resp.is_permanent_redirect:
                    location = resp.headers.get("Location")
                    if not location:
                        break
                    current_url = urljoin(current_url, location)
                    continue
                resp.raise_for_status()
                content_len = resp.headers.get("Content-Length")
                if content_len and content_len.isdigit() and int(content_len) > MAX_FILING_DOWNLOAD_BYTES:
                    raise ValueError(f"Filing exceeds max allowed size ({MAX_FILING_DOWNLOAD_BYTES} bytes)")
                chunks: List[bytes] = []
                total = 0
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > MAX_FILING_DOWNLOAD_BYTES:
                        raise ValueError(f"Filing stream exceeded max allowed size ({MAX_FILING_DOWNLOAD_BYTES} bytes)")
                    chunks.append(chunk)
                return b"".join(chunks)
        raise ValueError(f"Too many redirects downloading filing: {url}")

    def validate_pdf_bytes(self, pdf_bytes: bytes) -> Dict[str, Any]:
        """Kiểm định tính toàn vẹn kỹ thuật 3 Cổng của tệp PDF (Bẫy 4)."""
        file_size = len(pdf_bytes) if pdf_bytes else 0

        # Cổng 1: Kiểm tra kích thước tối thiểu (> 10 KB)
        if file_size < 10240:
            return {
                "valid": False,
                "reason": f"Kích thước tệp nhỏ hơn ngưỡng 10 KB ({file_size} bytes, có thể là trang lỗi HTML)",
                "file_size": file_size,
                "has_magic_bytes": False
            }

        # Cổng 2: Kiểm tra Magic Bytes nhị phân đầu tệp (%PDF-)
        has_magic = pdf_bytes.startswith(b"%PDF-")
        if not has_magic:
            return {
                "valid": False,
                "reason": "Tệp thiếu Magic bytes %PDF- (có thể là trang lỗi HTML 403/404 bị đổi đuôi)",
                "file_size": file_size,
                "has_magic_bytes": False
            }

        # Tính toán mã băm SHA-256 và MD5
        sha256_hash = hashlib.sha256(pdf_bytes).hexdigest()
        md5_hash = hashlib.md5(pdf_bytes).hexdigest()

        # Cổng 3: Kiểm tra cấu trúc PDF và Text Layer qua pypdf
        is_text_based = False
        sample_text = ""
        total_pages = 0
        try:
            reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
            total_pages = len(reader.pages)
            if total_pages > 0:
                pages_to_check = min(total_pages, 5)
                for p_idx in range(pages_to_check):
                    page_text = reader.pages[p_idx].extract_text() or ""
                    if len(page_text.strip()) >= 50:
                        is_text_based = True
                        sample_text = page_text.strip()[:200]
                        break
        except Exception as e:
            # Nếu có magic bytes nhưng hỏng cấu trúc bên trong
            return {
                "valid": False,
                "reason": f"Không đọc được cấu trúc nội dung PDF: {e}",
                "file_size": file_size,
                "has_magic_bytes": True,
                "sha256": sha256_hash,
                "md5": md5_hash
            }

        return {
            "valid": True,
            "has_magic_bytes": True,
            "is_text_based": is_text_based,
            "total_pages": total_pages,
            "file_size": file_size,
            "sha256": sha256_hash,
            "md5": md5_hash,
            "sample_text": sample_text
        }

    def create_sidecar_metadata(
        self,
        symbol: str,
        fiscal_year: int,
        report_period: str,
        report_type: str,
        file_name: str,
        val_result: Dict[str, Any],
        doc_type: str = "financial_reports",
        source_portal: str = "s.cafef.vn",
        source_url: str = ""
    ) -> Dict[str, Any]:
        """Tạo đối tượng metadata sidecar JSON theo chuẩn TT 96/2020 và SPEC-INGEST-003 v6.0."""
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        sha256 = val_result.get("sha256", "")
        file_id = f"sha256:{sha256}"

        return {
            "file_id": file_id,
            "symbol": symbol.upper(),
            "fiscal_year": fiscal_year,
            "report_period": report_period,
            "report_type": report_type,
            "doc_type": doc_type,
            "doc_category_name": FILING_PILLARS_REGISTRY.get(doc_type, {}).get("name", "Hồ sơ pháp lý"),
            "file_name": file_name,
            "file_size_bytes": val_result.get("file_size", 0),
            "sha256_checksum": sha256,
            "checksum_sha256": sha256,
            "md5_checksum": val_result.get("md5", ""),
            "source_portal": source_portal,
            "source_url": source_url,
            "ingested_at": now_utc,
            "total_pages": val_result.get("total_pages", 0),
            "is_text_based": val_result.get("is_text_based", False),
            "regulatory_standard": "TT 96/2020/TT-BTC"
        }

    def save_filing(
        self,
        pdf_bytes: bytes,
        metadata: Dict[str, Any],
        base_dir: str
    ) -> str:
        """Lưu tệp PDF và file sidecar metadata.json theo cấu trúc:
        filings/symbol={SYM}/year={YYYY}/doc_type={TYPE}/{file_name}
        """
        symbol = re.sub(r"[^A-Za-z0-9._-]", "_", str(metadata["symbol"]))
        year = re.sub(r"[^0-9]", "", str(metadata["fiscal_year"])) or "0000"
        doc_type = re.sub(r"[^A-Za-z0-9._-]", "_", str(metadata.get("doc_type", "financial_reports")))
        raw_file_name = metadata.get("file_name", f"{symbol}_{year}_{doc_type}.pdf")
        file_name = os.path.basename(raw_file_name)
        if not file_name or file_name in (".", ".."):
            file_name = f"{symbol}_{year}_{doc_type}.pdf"

        target_dir = os.path.realpath(os.path.join(base_dir, "filings", f"symbol={symbol}", f"year={year}", f"doc_type={doc_type}"))
        os.makedirs(target_dir, exist_ok=True)

        pdf_path = os.path.realpath(os.path.join(target_dir, file_name))
        if os.path.commonpath([target_dir, pdf_path]) != target_dir:
            raise ValueError(f"Path traversal detected in file_name: {raw_file_name}")
        with open(pdf_path, "wb") as f:
            f.write(pdf_bytes)

        metadata_path = os.path.join(target_dir, f"{file_name}.metadata.json")
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

        logger.info(f"Đã lưu tệp PDF và sidecar metadata vào: {pdf_path}")
        return pdf_path
