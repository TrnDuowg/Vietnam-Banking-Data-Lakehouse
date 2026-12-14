"""Trình bóc tách Phụ lục I, II & Giao dịch nội bộ từ kho PDF Báo cáo Tình hình Quản trị Công ty (2010–2026).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_24_GOVERNANCE_OWNERSHIP_DATA_COVERAGE_SPEC.md
Tuân thủ Nghị định 13/2023/NĐ-CP (Che PII) và Zero-Synthetic Policy (CONSTRAINTS.md C3.1).
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import logging
import os
import re
import socket
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Set, Tuple

import httpx
import pymupdf
from pydantic import BaseModel, Field

from src.layer2_silver_curation.filings_ocr.gemini_vision_extractor import (
    DEFAULT_MODEL_CASCADE,
    GeminiKeyPool,
)

# Cưỡng chế IPv4 để triệt tiêu Windows IPv6 socket freeze
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo

logger = logging.getLogger("lakehouse.governance_extractor")
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] [GovExtractor] %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)


BANK_ISSUER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "VCB": ("vietcombank", "ngoại thương", "ngoai thuong", "vcb"),
    "BID": ("bidv", "đầu tư và phát triển", "dau tu va phat trien", "bid"),
    "CTG": ("vietinbank", "công thương", "cong thuong", "ctg"),
    "TCB": ("techcombank", "kỹ thương", "ky thuong", "tcb"),
    "MBB": ("mbbank", "quân đội", "quan doi", "mb bank", "mbb"),
    "VPB": ("vpbank", "việt nam thịnh vượng", "viet nam thinh vuong", "vpb"),
    "ACB": ("acb", "á châu", "a chau"),
    "STB": ("sacombank", "sài gòn thương tín", "sai gon thuong tin", "stb"),
    "HDB": ("hdbank", "phát triển thành phố hồ chí minh", "phat trien tp", "hdb"),
    "SHB": ("shb", "sài gòn - hà nội", "sai gon - ha noi", "sài gòn hà nội"),
    "LPB": ("lpbank", "lộc phát", "loc phat", "bưu điện liên việt", "buu dien lien viet", "lienvietpostbank", "lpb"),
    "TPB": ("tpbank", "tiên phong", "tien phong", "tpb"),
    "VIB": ("vib", "quốc tế việt nam", "quoc te viet nam"),
    "MSB": ("msb", "hàng hải", "hang hai"),
    "OCB": ("ocb", "phương đông", "phuong dong"),
    "SSB": ("seabank", "đông nam á", "dong nam a", "ssb"),
    "EIB": ("eximbank", "xuất nhập khẩu", "xuat nhap khau", "eib"),
    "BAB": ("bacabank", "bắc á", "bac a", "bab"),
    "NVB": ("ncb", "quốc dân", "quoc dan", "nvb"),
    "BVB": ("bvbank", "bản việt", "ban viet", "viet capital bank", "bvb"),
    "ABB": ("abbank", "an bình", "an binh", "abb"),
    "NAB": ("nam a bank", "namabank", "nam á", "nam a", "nab"),
    "VBB": ("vietbank", "việt nam thương tín", "viet nam thuong tin", "vbb"),
    "KLB": ("kienlongbank", "kiên long", "kien long", "klb"),
    "PGB": ("pgbank", "pg bank", "thịnh vượng và phát triển", "xăng dầu petrolimex", "petrolimex", "pgb"),
    "SGB": ("saigonbank", "sài gòn công thương", "sai gon cong thuong", "sgb"),
    "VAB": ("vietabank", "việt á", "viet a", "vab"),
}

NON_BANK_ISSUER_KEYWORDS: Tuple[str, ...] = (
    "thủy điện",
    "thuy dien",
    "kho vận",
    "kho van",
    "nhựa",
    "dệt may",
    "cao su",
    "xi măng",
    "thép",
    "xây dựng",
    "vận tải biển",
    "khoáng sản",
)

VN_DIACRITICS_RE = re.compile(
    r"[áàảãạăắằẳẵặâấầẩẫậđéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵ]",
    re.I,
)


def hash_and_mask_id(raw_id: Optional[str], salt: str = "da2_gov_pii_2026") -> Tuple[str, str]:
    """Băm một chiều SHA-256 và che PII (CCCD/CMND/Hộ chiếu) theo Nghị định 13/2023/NĐ-CP."""
    if not raw_id:
        return "", ""
    clean = re.sub(r"[\s.\-_/]+", "", str(raw_id).strip())
    if not clean or clean.lower() in ("none", "null", "n/a", "-"):
        return "", ""
    digest = hashlib.sha256(f"{salt}:{clean}".encode("utf-8")).hexdigest()
    if len(clean) >= 6:
        masked = f"{clean[:3]}******{clean[-2:]}"
    else:
        masked = "******"
    return digest, masked


def is_clean_page_text(text: str) -> bool:
    """Kiểm tra 1 trang PDF có text layer Unicode sạch (chấp nhận cả trang bảng/song ngữ Anh-Việt), loại bỏ OCR rác."""
    if not text or len(text.strip()) < 60:
        return False
    stripped = text.strip()
    words = re.findall(r"\S+", stripped)
    if len(words) < 8:
        return False
    # Broken OCR often contains excessive punctuation or brackets attached to short gibberish tokens
    weird_tokens = sum(
        1 for w in words if re.search(r"[a-zA-Z][;:|\$][a-zA-Z0-9]|[0-9][a-zA-Z]{2,}[0-9]|[{}\[\]<>~`^\\]", w)
    )
    if weird_tokens / len(words) > 0.06:
        return False
    # Broken Vietnamese OCR often substitutes digits into words (e.g., 'ng6n', 'h6ng', 'Qu6c')
    digit_mid_word = sum(1 for w in words if re.search(r"[a-zA-Z]{1,}[0-9]+[a-zA-Z]{1,}", w))
    if digit_mid_word / len(words) > 0.04:
        return False
    return True


def is_clean_vietnamese_text(text: str) -> bool:
    """Phát hiện text layer Unicode sạch vs OCR ẩn lỗi font kiểu 'cQxc noa xA'."""
    if not is_clean_page_text(text):
        return False
    stripped = text.strip()
    diacritics = len(VN_DIACRITICS_RE.findall(stripped))
    low = stripped.lower()
    has_vn_anchor = any(
        kw in low
        for kw in ("ngân hàng", "quản trị", "hội đồng", "cổ đông", "phụ lục", "ban kiểm soát", "tổng giám đốc")
    )
    return (diacritics / max(1, len(stripped)) >= 0.03) and has_vn_anchor


def verify_issuer_authenticity(
    expected_symbol: str,
    extracted_bank_name: Optional[str],
    file_name: str,
    page1_text: str,
) -> Tuple[bool, str]:
    """Kiểm định tệp PDF có đúng là Báo cáo Tình hình Quản trị của ngân hàng mục tiêu không."""
    sym = expected_symbol.upper().strip()
    fname_low = (file_name or "").lower()
    p1_low = (page1_text or "").lower()
    ext_low = (extracted_bank_name or "").lower()
    combined = f"{ext_low} {p1_low}"

    if any(k in fname_low for k in ("quy-che", "dieu-le")) or any(
        k in p1_low for k in ("quy chế nội bộ về quản trị", "điều lệ tổ chức và hoạt động")
    ):
        return False, "INTERNAL_REGULATION"

    expected_aliases = BANK_ISSUER_ALIASES.get(sym, (sym.lower(),))
    matches_expected = any(alias in combined for alias in expected_aliases)

    # Check if text explicitly identifies a non-bank company (e.g. Thủy điện Thác Bà, Kho vận Miền Nam)
    has_non_bank_marker = any(nb in combined for nb in NON_BANK_ISSUER_KEYWORDS)
    has_bank_word = ("ngân hàng" in combined) or ("bank" in combined) or ("ngan hang" in combined)
    if has_non_bank_marker and not matches_expected:
        return False, "ISSUER_MISMATCH"
    if ext_low.strip() and not matches_expected and not has_bank_word:
        return False, "ISSUER_MISMATCH"

    # Check if extracted_bank_name matches another bank in our 27-bank list while failing expected
    if ext_low.strip() and not matches_expected:
        for other_sym, other_aliases in BANK_ISSUER_ALIASES.items():
            if other_sym == sym:
                continue
            if any(alias in ext_low for alias in other_aliases):
                return False, "ISSUER_MISMATCH"

    return True, "OK"


# ==============================================================================
# Pydantic Schemas cho Structured Outputs (Phụ lục I, II & Giao dịch nội bộ)
# ==============================================================================

class GovernanceInsiderRow(BaseModel):
    full_name: str = Field(description="Họ và tên đầy đủ của người nội bộ (HĐQT, BKS, BĐH, CBTT).")
    position: str = Field(description="Chức vụ tại ngân hàng (VD: Chủ tịch HĐQT, Thành viên HĐQT, Tổng Giám đốc, Trưởng BKS).")
    board_group: Literal["HDQT", "BKS", "BDH", "CBTT", "OTHER"] = Field(
        description="Nhóm cơ quan quản trị: HDQT, BKS, BDH (Ban điều hành/Kế toán trưởng), CBTT (Người phụ trách quản trị/Thư ký)."
    )
    birth_year: Optional[int] = Field(None, description="Năm sinh (4 chữ số) nếu có trong tài liệu, không có trả null.")
    appointment_date: Optional[str] = Field(None, description="Ngày bắt đầu/bổ nhiệm YYYY-MM-DD hoặc YYYY nếu có.")
    dismissal_date: Optional[str] = Field(None, description="Ngày miễn nhiệm/kết thúc YYYY-MM-DD nếu có.")
    shares_end: Optional[float] = Field(None, description="Số lượng cổ phiếu nắm giữ cuối kỳ (null nếu không nêu).")
    ownership_pct_end: Optional[float] = Field(None, description="Tỷ lệ sở hữu cuối kỳ (%) (null nếu không nêu).")


class ContentBlockedError(RuntimeError):
    """Raised when Gemini rejects a slice via prompt_feedback.block_reason (non-retryable)."""


class GovernanceRelatedPartyRow(BaseModel):
    insider_name: str = Field(description="Họ tên người nội bộ gốc mà cá nhân/tổ chức này có liên quan.")
    related_entity_name: str = Field(description="Tên cá nhân hoặc tên doanh nghiệp/tổ chức có liên quan.")
    entity_type: Literal["PERSON", "ENTERPRISE"] = Field(description="PERSON nếu là cá nhân; ENTERPRISE nếu là tổ chức/doanh nghiệp.")
    relationship: str = Field(description="Mối quan hệ (VD: Vợ, Chồng, Con, Bố, Mẹ, Anh, Chị, Em, Chủ tịch tại, Cổ đông lớn tại, Đại diện vốn).")
    related_position_org: Optional[str] = Field(None, description="Chức vụ hiện tại tại tổ chức liên quan hoặc tên công ty nơi người liên quan làm việc.")
    shares_end: Optional[float] = Field(None, description="Số lượng cổ phiếu ngân hàng nắm giữ cuối kỳ nếu có.")
    ownership_pct_end: Optional[float] = Field(None, description="Tỷ lệ sở hữu cổ phiếu ngân hàng cuối kỳ (%) nếu có.")


class GovernanceTransactionRow(BaseModel):
    trader_name: str = Field(description="Tên người nội bộ hoặc người có liên quan thực hiện giao dịch cổ phiếu.")
    related_to: Optional[str] = Field(None, description="Tên người nội bộ nếu người giao dịch là người có liên quan.")
    relationship: Optional[str] = Field(None, description="Quan hệ với người nội bộ.")
    shares_before: Optional[float] = Field(None, description="Số cổ phiếu trước giao dịch.")
    shares_after: Optional[float] = Field(None, description="Số cổ phiếu sau giao dịch.")
    ownership_pct_after: Optional[float] = Field(None, description="Tỷ lệ sở hữu sau giao dịch (%).")
    transaction_date: Optional[str] = Field(None, description="Ngày thực hiện/kết thúc giao dịch (YYYY-MM-DD).")
    reason: Optional[str] = Field(None, description="Lý do giao dịch (Mua, Bán, Cổ tức, Thưởng, ESOP...).")


class GovernanceReportExtractionSchema(BaseModel):
    issuing_bank_name: str = Field(description="Tên đầy đủ tổ chức phát hành ghi trên văn bản.")
    issuing_symbol: Optional[str] = Field(None, description="Mã chứng khoán ghi trong văn bản (nếu có).")
    is_valid_governance_report: bool = Field(
        description="True nếu là Báo cáo tình hình quản trị công ty; False nếu là Quy chế nội bộ, Điều lệ hoặc văn bản công ty khác."
    )
    report_period: Literal["6M", "FY", "UNKNOWN"] = Field(description="6M (6 tháng đầu năm/bán niên) hoặc FY (Cả năm).")
    fiscal_year: Optional[int] = Field(None, description="Năm báo cáo (VD: 2024, 2025, 2026).")
    report_date: Optional[str] = Field(None, description="Ngày lập/ký báo cáo (YYYY-MM-DD) nếu đọc rõ.")
    insiders: List[GovernanceInsiderRow] = Field(default_factory=list, description="Danh sách người nội bộ (HĐQT, BKS, Ban Điều hành, Người phụ trách quản trị).")
    related_parties: List[GovernanceRelatedPartyRow] = Field(default_factory=list, description="Danh sách Phụ lục II: Người có liên quan & Tổ chức liên quan của người nội bộ.")
    insider_transactions: List[GovernanceTransactionRow] = Field(default_factory=list, description="Danh sách giao dịch cổ phiếu của người nội bộ & người liên quan trong kỳ.")
    audit_flag: Literal["VERIFIED_CLEAR", "FLAGGED_HUMAN_REVIEW"] = Field(description="Cờ chất lượng bóc tách.")


GOV_SYSTEM_INSTRUCTION = """
Nhiệm vụ: Trích xuất có cấu trúc 100% danh sách Người nội bộ (Phụ lục I), Người có liên quan & Tổ chức liên quan (Phụ lục II), và Giao dịch cổ phiếu nội bộ từ Báo cáo tình hình quản trị ngân hàng Việt Nam theo Thông tư 96/2020/TT-BTC.
Quy tắc bắt buộc:
1. Chỉ trích xuất tên, chức vụ, quan hệ, tổ chức, số cổ phần và tỷ lệ (%) thực sự xuất hiện trong tài liệu; không suy đoán hoặc nội suy số liệu.
2. Nếu tài liệu là Quy chế nội bộ, Điều lệ hoặc thuộc công ty phi ngân hàng (không phải ngân hàng niêm yết), đặt is_valid_governance_report = false và để trống các mảng.
3. Giữ nguyên dấu tiếng Việt chuẩn cho họ tên và tên doanh nghiệp; ô trống hoặc mờ trả null.
4. Phân biệt rõ entity_type: 'PERSON' (cá nhân người thân) vs 'ENTERPRISE' (công ty, quỹ, tổ chức liên quan).
5. Phân tách bắt buộc Phụ lục I vs Phụ lục II:
   - Mảng `insiders` chỉ lấy thành viên HĐQT, BKS, Ban Điều hành, Thư ký/Người phụ trách quản trị của chính ngân hàng (Phụ lục I).
   - Bảng 'Danh sách người có liên quan của người nội bộ' (Phụ lục II: có cột quan hệ với người nội bộ, chức vụ tại công ty nếu có, thời điểm bắt đầu/không còn là người liên quan) phải đưa toàn bộ vào `related_parties`, không đưa vào `insiders`.
6. Bỏ qua số CCCD/CMND, Hộ chiếu, số ĐKKD, số tài khoản chứng khoán và địa chỉ liên hệ cá nhân; chỉ trích xuất họ tên công khai, tổ chức, chức vụ, quan hệ, số cổ phiếu và tỷ lệ (%).
"""


class GovernanceAppendixExtractor:
    """Bộ bóc tách BCQT toàn bộ kho PDF (2010–2026) hỗ trợ text fast-path, chunking & checkpoint."""

    def __init__(
        self,
        key_pool: Optional[GeminiKeyPool] = None,
        model_cascade: Optional[List[str]] = None,
        request_timeout_sec: float = 90.0,
        chunk_pages: int = 10,
        key_lock: Optional[threading.Lock] = None,
        min_call_delay_sec: float = 4.2,
        slice_workers: int = 1,
        pair_cooldowns: Optional[Dict[Tuple[str, str], float]] = None,
        dispatch_state: Optional[Dict[str, Any]] = None,
        slice_cache_path: Optional[Path] = None,
        slice_cache_map: Optional[Dict[Tuple[str, str], Dict[str, Any]]] = None,
        slice_cache_lock: Optional[threading.Lock] = None,
    ):
        self.key_pool = key_pool or GeminiKeyPool()
        self._interleave_keys()
        self.model_cascade = model_cascade or [
            "gemini-3.5-flash-lite",
            "gemini-3-flash-preview",
            "gemini-3.5-flash",
            "gemini-3.6-flash",
        ]
        self.request_timeout_sec = request_timeout_sec
        self.chunk_pages = chunk_pages
        self._key_lock = key_lock or threading.Lock()
        self.min_call_delay_sec = min_call_delay_sec
        self.slice_workers = max(1, slice_workers)
        self._pair_cooldowns: Dict[Tuple[str, str], float] = pair_cooldowns if pair_cooldowns is not None else {}
        self._dispatch_state: Dict[str, Any] = (
            dispatch_state if dispatch_state is not None else {"cursor": 0, "last_ts": 0.0}
        )
        self.slice_cache_path = slice_cache_path
        self._slice_cache_map: Dict[Tuple[str, str], Dict[str, Any]] = (
            slice_cache_map if slice_cache_map is not None else {}
        )
        self._slice_cache_lock = slice_cache_lock or threading.Lock()

    @staticmethod
    def _build_generate_config(types_mod: Any, model_name: str) -> Any:
        """Build structured output config; cap Gemini 3 Flash thinking to LOW for speed + schema fidelity."""
        kwargs: Dict[str, Any] = {
            "response_mime_type": "application/json",
            "response_schema": GovernanceReportExtractionSchema,
        }
        if "3-flash" in model_name and hasattr(types_mod, "ThinkingConfig"):
            kwargs["thinking_config"] = types_mod.ThinkingConfig(thinking_level="LOW")
        return types_mod.GenerateContentConfig(**kwargs)

    def _interleave_keys(self) -> None:
        """Xen kẽ API keys giữa các tài khoản (4 + 3 + 3 + 3) để không gọi dồn vào 1 Google Account."""
        keys = list(getattr(self.key_pool, "keys", []))
        if len(keys) == 13:
            order = [10, 0, 4, 7, 11, 1, 5, 8, 12, 2, 6, 9, 3]
            self.key_pool.keys = [keys[i] for i in order]
        elif len(keys) == 10:
            order = [0, 4, 7, 1, 5, 8, 2, 6, 9, 3]
            self.key_pool.keys = [keys[i] for i in order]

    @staticmethod
    def _extract_retry_delay(err_str: str, default_sec: int = 60) -> int:
        if "PerDay" in err_str or "per day" in err_str.lower():
            return 21600
        m_sec = re.search(r"retryDelay['\":\s]+(\d+)s?", err_str, re.I)
        if m_sec:
            sec = int(m_sec.group(1))
            return 21600 if sec > 3600 else max(15, min(120, sec + 3))
        m_in = re.search(r"Please retry in\s+(\d+)\s*([smh])", err_str, re.I)
        if m_in:
            val, unit = int(m_in.group(1)), m_in.group(2).lower()
            if unit == "h":
                return 21600
            if unit == "m":
                return max(60, min(600, val * 60 + 5))
            return max(15, min(120, val + 3))
        return default_sec

    def _acquire_key_model_pair(self) -> Tuple[str, str, float, bool]:
        """Chọn cặp (key, model) không bị cooldown; trả về (key, model, wait_sec, is_cooldown)."""
        keys = list(getattr(self.key_pool, "keys", []))
        if not keys:
            k = self.key_pool.get_next_key()
            return k, self.model_cascade[0], 0.0, False
        now = time.time()
        with self._key_lock:
            n_keys = len(keys)
            cur = int(self._dispatch_state.get("cursor", 0))
            active_pairs: Set[Tuple[str, str]] = self._dispatch_state.setdefault("active_pairs", set())
            for model_name in self.model_cascade:
                for offset in range(n_keys):
                    idx = (cur + offset) % n_keys
                    k = keys[idx]
                    if (k, model_name) in active_pairs:
                        continue
                    until = self._pair_cooldowns.get((k, model_name), 0.0)
                    if until <= now:
                        self._dispatch_state["cursor"] = (idx + 1) % n_keys
                        last_ts = float(self._dispatch_state.get("last_ts", 0.0))
                        slot = max(now, last_ts + self.min_call_delay_sec)
                        self._dispatch_state["last_ts"] = slot
                        return k, model_name, max(0.0, slot - now), False
            # All (key, model) pairs are genuinely on cooldown
            best_pair: Optional[Tuple[str, str]] = None
            min_until = float("inf")
            for model_name in self.model_cascade:
                for k in keys:
                    until = self._pair_cooldowns.get((k, model_name), 0.0)
                    if until < min_until:
                        min_until = until
                        best_pair = (k, model_name)
            wait_sec = max(0.0, min_until - now)
            assert best_pair is not None
            return best_pair[0], best_pair[1], wait_sec, True

    def _mark_pair_cooldown(self, key: str, model_name: str, cooldown_sec: int) -> None:
        with self._key_lock:
            self._pair_cooldowns[(key, model_name)] = time.time() + cooldown_sec

    @staticmethod
    def _build_deterministic_person_key(
        symbol: str,
        full_name: str,
        id_hash: str = "",
        birth_year: Optional[int] = None,
    ) -> str:
        if id_hash:
            return f"ID:{id_hash[:24]}"
        norm = re.sub(r"\s+", " ", (full_name or "").strip().lower())
        yr_part = str(birth_year) if birth_year else ""
        raw = f"{symbol.upper().strip()}|{norm}|{yr_part}"
        return "PGOV:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]

    @staticmethod
    def _build_enterprise_key(entity_name: str, id_hash: str = "") -> str:
        if id_hash:
            return f"ORGID:{id_hash[:24]}"
        norm = re.sub(r"\s+", " ", (entity_name or "").strip().lower())
        return "ORG:" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:20]

    def _execute_gemini_request(
        self,
        contents_factory: Any,
        label: str,
        max_retries: int = 40,
    ) -> GovernanceReportExtractionSchema:
        """Gọi Gemini với xoay vòng độc lập theo cặp (key, model) và dừng sớm nếu cạn quota ngày."""
        from google import genai
        from google.genai import types

        last_err: Optional[Exception] = None
        attempt = 0
        cooldown_cycles = 0
        while attempt < max_retries:
            current_key, model_name, wait_sec, is_cooldown = self._acquire_key_model_pair()
            if is_cooldown:
                if wait_sec > 300.0:
                    raise RuntimeError(f"ALL_QUOTA_EXHAUSTED_PER_DAY on {label} (next available in {int(wait_sec)}s)")
                cooldown_cycles += 1
                if cooldown_cycles > 10:
                    last_err = last_err or RuntimeError(f"All (key, model) pairs remained on cooldown ({int(wait_sec)}s)")
                    break
                time.sleep(min(wait_sec + 5.0, 85.0))
                continue
            if wait_sec > 0.0:
                time.sleep(wait_sec)
            attempt += 1

            uploaded_file = None
            client = None
            with self._key_lock:
                self._dispatch_state.setdefault("active_pairs", set()).add((current_key, model_name))
            try:
                http_opts = types.HttpOptions(
                    timeout=int(self.request_timeout_sec * 1000),
                    client_args={
                        "timeout": httpx.Timeout(
                            timeout=self.request_timeout_sec,
                            connect=30.0,
                            read=self.request_timeout_sec,
                            write=60.0,
                            pool=30.0,
                        )
                    },
                )
                client = genai.Client(api_key=current_key, http_options=http_opts)
                contents, uploaded_file = contents_factory(client, types)

                executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
                try:
                    try:
                        fut = executor.submit(
                            client.models.generate_content,
                            model=model_name,
                            contents=contents,
                            config=self._build_generate_config(types, model_name),
                        )
                        interaction = fut.result(timeout=self.request_timeout_sec + 10.0)
                    finally:
                        executor.shutdown(wait=False, cancel_futures=True)
                except Exception:
                    raise

                pf = getattr(interaction, "prompt_feedback", None)
                block_reason = getattr(pf, "block_reason", None) if pf else None
                if block_reason:
                    raise ContentBlockedError(f"BLOCKED:{block_reason} on {label}")

                raw_out = interaction.text
                if not raw_out:
                    cand_reasons = [getattr(c, "finish_reason", None) for c in (getattr(interaction, "candidates", None) or [])]
                    raise ValueError(f"Empty output from {model_name} (finish={cand_reasons})")
                return GovernanceReportExtractionSchema.model_validate(json.loads(raw_out))
            except ContentBlockedError:
                raise
            except Exception as exc:
                last_err = exc
                err_s = str(exc)
                key_tail = current_key[-4:] if len(current_key) >= 4 else "????"
                if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s:
                    cd = self._extract_retry_delay(err_s, 75)
                    self._mark_pair_cooldown(current_key, model_name, cd)
                    logger.warning("Pair (key=...%s, %s) 429 cooldown %ds | %s", key_tail, model_name, cd, err_s[:100])
                    time.sleep(0.5)
                elif any(t in err_s for t in ("503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED", "timed out")):
                    self._mark_pair_cooldown(current_key, model_name, 45)
                    logger.warning("Pair (key=...%s, %s) %s cooldown 45s", key_tail, model_name, err_s[:60])
                    time.sleep(1.0)
                else:
                    time.sleep(1.5)
            finally:
                with self._key_lock:
                    self._dispatch_state.get("active_pairs", set()).discard((current_key, model_name))
                if uploaded_file is not None and client is not None:
                    try:
                        client.files.delete(name=uploaded_file.name)
                    except Exception:
                        pass

        raise RuntimeError(f"Gemini failed on {label} after {max_retries} attempts: {last_err}")

    def _call_gemini_on_text_slice(
        self,
        text_slice: str,
        symbol: str,
        fiscal_year: int,
        chunk_label: str,
        max_retries: int = 40,
    ) -> GovernanceReportExtractionSchema:
        prompt_text = (
            f"Tài liệu mục tiêu: Ngân hàng {symbol}, năm tài chính {fiscal_year}, phần {chunk_label}.\n"
            f"{GOV_SYSTEM_INSTRUCTION}\n"
            "Hãy đọc kỹ toàn bộ văn bản bên dưới và trích xuất ĐẦY ĐỦ:\n"
            "- Thông tin văn bản (issuing_bank_name, report_period, fiscal_year, report_date, is_valid_governance_report)\n"
            "- Tất cả thành viên HĐQT, BKS, Ban Điều hành, Người phụ trách quản trị (insiders)\n"
            "- Tất cả người có liên quan & tổ chức/công ty liên quan trong Phụ lục II (related_parties)\n"
            "- Tất cả giao dịch cổ phiếu của người nội bộ/người liên quan trong kỳ (insider_transactions).\n\n"
            f"NỘI DUNG VĂN BẢN:\n{text_slice}"
        )
        return self._execute_gemini_request(
            contents_factory=lambda _client, _types: (prompt_text, None),
            label=f"{symbol} {fiscal_year} ({chunk_label})",
            max_retries=max_retries,
        )

    def _call_gemini_on_pdf_slice(
        self,
        pdf_path: Path,
        symbol: str,
        fiscal_year: int,
        chunk_label: str,
        max_retries: int = 40,
    ) -> GovernanceReportExtractionSchema:
        prompt_text = (
            f"Tài liệu mục tiêu: Ngân hàng {symbol}, năm tài chính {fiscal_year}, đoạn {chunk_label} (file: {pdf_path.name}).\n"
            f"{GOV_SYSTEM_INSTRUCTION}\n"
            "Hãy đọc kỹ toàn bộ các trang đính kèm và trích xuất ĐẦY ĐỦ:\n"
            "- Thông tin văn bản (issuing_bank_name, report_period, fiscal_year, report_date, is_valid_governance_report)\n"
            "- Tất cả thành viên HĐQT, BKS, Ban Điều hành, Người phụ trách quản trị (insiders)\n"
            "- Tất cả người có liên quan & tổ chức/công ty liên quan trong Phụ lục II (related_parties)\n"
            "- Tất cả giao dịch cổ phiếu của người nội bộ/người liên quan trong kỳ (insider_transactions).\n"
            "Không bỏ sót dòng nào trong bảng Phụ lục I và II."
        )
        pdf_size = pdf_path.stat().st_size if pdf_path.exists() else 0
        use_inline_bytes = 0 < pdf_size <= 10 * 1024 * 1024
        inline_bytes = pdf_path.read_bytes() if use_inline_bytes else b""

        def _build_pdf_contents(client: Any, types: Any) -> Tuple[Any, Any]:
            if use_inline_bytes:
                return [types.Part.from_bytes(data=inline_bytes, mime_type="application/pdf"), prompt_text], None
            uploaded_file = client.files.upload(file=str(pdf_path))
            polls = 0
            while uploaded_file.state.name == "PROCESSING" and polls < 60:
                time.sleep(1)
                polls += 1
                uploaded_file = client.files.get(name=uploaded_file.name)
            if uploaded_file.state.name != "ACTIVE":
                raise TimeoutError(f"Files API state={uploaded_file.state.name}")
            return [uploaded_file, prompt_text], uploaded_file

        return self._execute_gemini_request(
            contents_factory=_build_pdf_contents,
            label=f"{pdf_path.name} ({chunk_label})",
            max_retries=max_retries,
        )

    def extract_single_pdf(
        self,
        file_id: str,
        symbol: str,
        fiscal_year: int,
        file_path: str,
        file_name: str,
    ) -> Dict[str, Any]:
        """Bóc tách 1 tệp BCQT kèm Issuer Gate, chunking PDF dày và che PII ngay trong RAM."""
        p = Path(file_path)
        if not p.exists():
            return {"file_id": file_id, "symbol": symbol, "status": "QUARANTINE", "reason": "FILE_NOT_FOUND"}

        # Pre-check filename regulation filter
        ok_pre, reason_pre = verify_issuer_authenticity(symbol, None, file_name, "")
        if not ok_pre:
            return {"file_id": file_id, "symbol": symbol, "status": "QUARANTINE", "reason": reason_pre}

        doc = pymupdf.open(p)
        try:
            total_pages = len(doc)
            if total_pages == 0:
                return {"file_id": file_id, "symbol": symbol, "status": "QUARANTINE", "reason": "EMPTY_PDF"}

            p1_text = doc[0].get_text("text") or ""
            # Only allow Text Fast-Path if >= 85% of ALL pages have clean Unicode text (tables/bilingual allowed)
            # AND the whole document carries Vietnamese banking/governance anchor terms (blocks garbled OCR & mixed covers).
            all_page_texts = [(doc[i].get_text("text") or "").strip() for i in range(total_pages)]
            clean_page_count = sum(1 for t in all_page_texts if is_clean_page_text(t))
            full_doc_text = "\n".join(all_page_texts)
            full_doc_diac = len(VN_DIACRITICS_RE.findall(full_doc_text))
            has_doc_anchor = any(
                kw in full_doc_text.lower() for kw in ("ngân hàng", "quản trị", "cổ đông", "hội đồng")
            )
            use_text_fastpath = (
                total_pages > 0
                and (clean_page_count / total_pages) >= 0.85
                and len(full_doc_text) >= 1500
                and (full_doc_diac / max(1, len(full_doc_text)) >= 0.025)
                and has_doc_anchor
            )
            if is_clean_vietnamese_text(p1_text):
                ok_p1, reason_p1 = verify_issuer_authenticity(symbol, None, file_name, p1_text)
                if not ok_p1:
                    return {"file_id": file_id, "symbol": symbol, "status": "QUARANTINE", "reason": reason_p1}

            # Build either Text chunks (for clean Unicode PDFs: ~25x fewer tokens!) or PDF slices (scanned)
            text_chunks: List[str] = []
            slices: List[Tuple[int, int]] = []
            if use_text_fastpath:
                buf: List[str] = []
                buf_len = 0
                for idx in range(total_pages):
                    pg_txt = (doc[idx].get_text("text") or "").strip()
                    if not pg_txt:
                        continue
                    tagged = f"--- TRANG {idx + 1} ---\n{pg_txt}"
                    if buf_len + len(tagged) > 28000 and buf:
                        text_chunks.append("\n\n".join(buf))
                        buf = [tagged]
                        buf_len = len(tagged)
                    else:
                        buf.append(tagged)
                        buf_len += len(tagged)
                if buf:
                    text_chunks.append("\n\n".join(buf))
            else:
                if total_pages <= self.chunk_pages + 3:
                    slices.append((0, total_pages - 1))
                else:
                    start = 0
                    while start < total_pages:
                        end = min(total_pages - 1, start + self.chunk_pages - 1)
                        slices.append((start, end))
                        if end == total_pages - 1:
                            break
                        start = end  # 1-page overlap

            merged_insiders: List[Dict[str, Any]] = []
            merged_related: List[Dict[str, Any]] = []
            merged_tx: List[Dict[str, Any]] = []
            seen_ins: Set[Tuple[str, str]] = set()
            seen_rel: Set[Tuple[str, str, str]] = set()
            seen_tx: Set[Tuple[str, str, str]] = set()

            meta_out: Dict[str, Any] = {
                "issuing_bank_name": "",
                "report_period": "FY" if "fy" in file_name.lower() or "nam" in file_name.lower() else "6M",
                "fiscal_year": fiscal_year,
                "report_date": None,
            }

            # Pre-split scanned PDF slices sequentially (PyMuPDF doc is not thread-safe) before any parallel Gemini calls
            prepared_tasks: List[Tuple[str, int, Any, bool]] = []
            if use_text_fastpath:
                for idx, chunk in enumerate(text_chunks):
                    prepared_tasks.append(("TEXT", idx, (str(chunk), f"text_chunk_{idx + 1}/{len(text_chunks)}"), False))
            else:
                max_slice_bytes = 4_200_000
                task_seq = 0

                def _emit_pdf_slice(pg_a: int, pg_b: int) -> None:
                    nonlocal task_seq
                    if pg_a == 0 and pg_b == total_pages - 1 and p.stat().st_size <= max_slice_bytes:
                        prepared_tasks.append(("PDF", task_seq, (p, f"p1-{total_pages}"), False))
                        task_seq += 1
                        return
                    sub_doc = pymupdf.open()
                    sub_doc.insert_pdf(doc, from_page=pg_a, to_page=pg_b)
                    raw_len = len(sub_doc.tobytes())
                    if raw_len > max_slice_bytes and pg_b > pg_a:
                        sub_doc.close()
                        mid = (pg_a + pg_b) // 2
                        _emit_pdf_slice(pg_a, mid)
                        _emit_pdf_slice(mid + 1, pg_b)
                        return
                    fd, tmp_name = tempfile.mkstemp(suffix=".pdf")
                    os.close(fd)
                    tmp_path = Path(tmp_name)
                    sub_doc.save(tmp_path)
                    sub_doc.close()
                    prepared_tasks.append(
                        ("PDF", task_seq, (tmp_path, f"p{pg_a + 1}-{pg_b + 1}/{total_pages}"), True)
                    )
                    task_seq += 1

                for pg_start, pg_end in slices:
                    _emit_pdf_slice(pg_start, pg_end)

            mode_tag = "TEXT_FASTPATH_GEMINI" if use_text_fastpath else "GEMINI_VISION_APPENDIX"

            def _merge_sub_schemas(parts: List[GovernanceReportExtractionSchema]) -> GovernanceReportExtractionSchema:
                base = parts[0] if parts else GovernanceReportExtractionSchema(
                    issuing_bank_name="", is_valid_governance_report=True, report_period="UNKNOWN", audit_flag="FLAGGED_HUMAN_REVIEW"
                )
                ins_all, rel_all, tx_all = [], [], []
                for pt in parts:
                    ins_all.extend(pt.insiders)
                    rel_all.extend(pt.related_parties)
                    tx_all.extend(pt.insider_transactions)
                return GovernanceReportExtractionSchema(
                    issuing_bank_name=base.issuing_bank_name,
                    issuing_symbol=base.issuing_symbol,
                    is_valid_governance_report=base.is_valid_governance_report,
                    report_period=base.report_period,
                    fiscal_year=base.fiscal_year,
                    report_date=base.report_date,
                    insiders=ins_all,
                    related_parties=rel_all,
                    insider_transactions=tx_all,
                    audit_flag=base.audit_flag,
                )

            def _call_pdf_with_block_bisection(sl_path: Path, lbl: str) -> GovernanceReportExtractionSchema:
                try:
                    return self._call_gemini_on_pdf_slice(sl_path, symbol, fiscal_year, lbl)
                except ContentBlockedError as cb_err:
                    logger.warning("Blocked slice %s (%s): bisecting pages...", lbl, cb_err)
                    s_doc = pymupdf.open(sl_path)
                    try:
                        n_pg = len(s_doc)
                        if n_pg <= 1:
                            logger.warning("Skipping single blocked page %s (%s)", lbl, cb_err)
                            return GovernanceReportExtractionSchema(
                                issuing_bank_name="",
                                is_valid_governance_report=True,
                                report_period="UNKNOWN",
                                audit_flag="FLAGGED_HUMAN_REVIEW",
                            )
                        mid = n_pg // 2
                        halves: List[GovernanceReportExtractionSchema] = []
                        for h_idx, (a, b) in enumerate(((0, mid - 1), (mid, n_pg - 1))):
                            h_doc = pymupdf.open()
                            h_doc.insert_pdf(s_doc, from_page=a, to_page=b)
                            fd_h, tmp_h = tempfile.mkstemp(suffix=".pdf")
                            os.close(fd_h)
                            h_path = Path(tmp_h)
                            try:
                                h_doc.save(h_path)
                                h_doc.close()
                                halves.append(_call_pdf_with_block_bisection(h_path, f"{lbl}_h{h_idx + 1}"))
                            finally:
                                h_path.unlink(missing_ok=True)
                        return _merge_sub_schemas(halves)
                    finally:
                        s_doc.close()

            def _exec_prepared(task_item: Tuple[str, int, Any, bool]) -> Tuple[int, GovernanceReportExtractionSchema]:
                m_kind, s_i, payload_tup, is_tmp = task_item
                lbl = str(payload_tup[1])
                cache_key = (file_id, lbl)
                with self._slice_cache_lock:
                    cached_dict = self._slice_cache_map.get(cache_key)
                if cached_dict is not None:
                    if is_tmp:
                        try:
                            Path(payload_tup[0]).unlink(missing_ok=True)
                        except Exception:
                            pass
                    return s_i, GovernanceReportExtractionSchema.model_validate(cached_dict)
                try:
                    if m_kind == "TEXT":
                        txt_body, _ = payload_tup
                        out = self._call_gemini_on_text_slice(txt_body, symbol, fiscal_year, lbl)
                    else:
                        sl_path, _ = payload_tup
                        out = _call_pdf_with_block_bisection(sl_path, lbl)
                    with self._slice_cache_lock:
                        out_dict = out.model_dump()
                        self._slice_cache_map[cache_key] = out_dict
                        if self.slice_cache_path is not None:
                            self.slice_cache_path.parent.mkdir(parents=True, exist_ok=True)
                            with open(self.slice_cache_path, "a", encoding="utf-8") as sf:
                                sf.write(json.dumps({"file_id": file_id, "label": lbl, "res": out_dict}, ensure_ascii=False) + "\n")
                                sf.flush()
                    return s_i, out
                finally:
                    if is_tmp:
                        try:
                            Path(payload_tup[0]).unlink(missing_ok=True)
                        except Exception:
                            pass

            def _cleanup_remaining(tasks_left: List[Tuple[str, int, Any, bool]]) -> None:
                for _, _, payload_tup, is_tmp in tasks_left:
                    if is_tmp:
                        try:
                            Path(payload_tup[0]).unlink(missing_ok=True)
                        except Exception:
                            pass

            ordered_results: List[Tuple[int, GovernanceReportExtractionSchema]] = []
            if prepared_tasks:
                try:
                    _, first_res = _exec_prepared(prepared_tasks[0])
                except Exception:
                    _cleanup_remaining(prepared_tasks[1:])
                    raise

                # Gate slice 0 before dispatching remaining slices
                if not first_res.is_valid_governance_report:
                    _cleanup_remaining(prepared_tasks[1:])
                    return {
                        "file_id": file_id,
                        "symbol": symbol,
                        "status": "QUARANTINE",
                        "reason": "NOT_GOVERNANCE_REPORT",
                        "issuing_bank_name": first_res.issuing_bank_name,
                    }
                ok_ext, reason_ext = verify_issuer_authenticity(symbol, first_res.issuing_bank_name, file_name, p1_text)
                if not ok_ext:
                    _cleanup_remaining(prepared_tasks[1:])
                    return {
                        "file_id": file_id,
                        "symbol": symbol,
                        "status": "QUARANTINE",
                        "reason": reason_ext,
                        "issuing_bank_name": first_res.issuing_bank_name,
                    }
                ordered_results.append((0, first_res))

                if len(prepared_tasks) > 1:
                    if self.slice_workers > 1:
                        try:
                            with concurrent.futures.ThreadPoolExecutor(
                                max_workers=min(self.slice_workers, len(prepared_tasks) - 1)
                            ) as slice_ex:
                                rem_results = list(slice_ex.map(_exec_prepared, prepared_tasks[1:]))
                            ordered_results.extend(rem_results)
                        except Exception:
                            _cleanup_remaining(prepared_tasks[1:])
                            raise
                    else:
                        for t_item in prepared_tasks[1:]:
                            ordered_results.append(_exec_prepared(t_item))

            ordered_results.sort(key=lambda x: x[0])

            for s_idx, res in ordered_results:
                if s_idx == 0:
                    meta_out["issuing_bank_name"] = res.issuing_bank_name
                    if res.report_period != "UNKNOWN":
                        meta_out["report_period"] = res.report_period
                    if res.fiscal_year:
                        meta_out["fiscal_year"] = int(res.fiscal_year)
                    meta_out["report_date"] = res.report_date

                rep_yr = meta_out["fiscal_year"]
                rep_per = meta_out["report_period"]
                rep_dt = meta_out["report_date"] or f"{rep_yr}-06-30" if rep_per == "6M" else f"{rep_yr}-12-31"

                for ins in res.insiders:
                    k = (ins.full_name.strip().lower(), ins.position.strip().lower())
                    if k in seen_ins or not ins.full_name.strip():
                        continue
                    seen_ins.add(k)
                    pk = self._build_deterministic_person_key(symbol, ins.full_name, "", ins.birth_year)
                    merged_insiders.append(
                        {
                            "file_id": file_id,
                            "symbol": symbol,
                            "fiscal_year": rep_yr,
                            "report_period": rep_per,
                            "report_date": rep_dt,
                            "person_key": pk,
                            "full_name": ins.full_name.strip(),
                            "birth_year": ins.birth_year,
                            "id_masked": "",
                            "position": ins.position.strip(),
                            "board_group": ins.board_group,
                            "appointment_date": ins.appointment_date or "",
                            "dismissal_date": ins.dismissal_date or "",
                            "shares_end": ins.shares_end,
                            "ownership_pct_end": ins.ownership_pct_end,
                            "extraction_mode": mode_tag,
                            "confidence_score": 0.98 if res.audit_flag == "VERIFIED_CLEAR" else 0.85,
                        }
                    )

                for rel in res.related_parties:
                    rk = (
                        rel.insider_name.strip().lower(),
                        rel.related_entity_name.strip().lower(),
                        rel.relationship.strip().lower(),
                    )
                    if rk in seen_rel or not rel.related_entity_name.strip():
                        continue
                    seen_rel.add(rk)
                    id_hash, id_masked = hash_and_mask_id(getattr(rel, "id_number_raw", None))
                    insider_pk = self._build_deterministic_person_key(symbol, rel.insider_name)
                    if rel.entity_type == "PERSON":
                        rel_ek = self._build_deterministic_person_key(symbol, rel.related_entity_name, id_hash)
                    else:
                        rel_ek = self._build_enterprise_key(rel.related_entity_name, id_hash)
                    merged_related.append(
                        {
                            "file_id": file_id,
                            "symbol": symbol,
                            "fiscal_year": rep_yr,
                            "report_period": rep_per,
                            "report_date": rep_dt,
                            "insider_person_key": insider_pk,
                            "insider_name": rel.insider_name.strip(),
                            "related_entity_key": rel_ek,
                            "related_entity_name": rel.related_entity_name.strip(),
                            "entity_type": rel.entity_type,
                            "relationship": rel.relationship.strip(),
                            "related_position_org": (rel.related_position_org or "").strip(),
                            "shares_end": rel.shares_end,
                            "ownership_pct_end": rel.ownership_pct_end,
                            "id_masked": id_masked,
                            "extraction_mode": mode_tag,
                        }
                    )

                for tx in res.insider_transactions:
                    tk = (
                        tx.trader_name.strip().lower(),
                        str(tx.transaction_date or ""),
                        str(tx.shares_after or ""),
                    )
                    if tk in seen_tx or not tx.trader_name.strip():
                        continue
                    seen_tx.add(tk)
                    merged_tx.append(
                        {
                            "file_id": file_id,
                            "symbol": symbol,
                            "fiscal_year": rep_yr,
                            "report_period": rep_per,
                            "report_date": rep_dt,
                            "trader_name": tx.trader_name.strip(),
                            "related_to": (tx.related_to or "").strip(),
                            "relationship": (tx.relationship or "").strip(),
                            "shares_before": tx.shares_before,
                            "shares_after": tx.shares_after,
                            "ownership_pct_after": tx.ownership_pct_after,
                            "transaction_date": tx.transaction_date or "",
                            "reason": (tx.reason or "").strip(),
                            "extraction_mode": mode_tag,
                        }
                    )

            return {
                "file_id": file_id,
                "symbol": symbol,
                "status": "SUCCESS",
                "total_pages": total_pages,
                "meta": meta_out,
                "insiders": merged_insiders,
                "related_parties": merged_related,
                "transactions": merged_tx,
                "extracted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        finally:
            doc.close()
