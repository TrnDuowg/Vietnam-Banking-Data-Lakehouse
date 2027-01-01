"""Bộ bóc tách và phân tích văn bản PDF filings chuẩn hóa (TASK-OVERNIGHT-PDF).

Tuân thủ nghiêm ngặt OVERNIGHT_PDF_OCR_PIPELINE_SPEC.md v1.0.0:
1. Fast-path text extraction (PyMuPDF) tức thì cho các trang có digital text layer.
2. Targeted OCR Fallback (RapidOCR ONNX Runtime) cho các trang scan ảnh ở 150 DPI.
3. Phân loại 4 nhóm ý kiến kiểm toán theo Chuẩn mực Kiểm toán Việt Nam (VSA):
   - UNQUALIFIED (Chấp nhận toàn phần)
   - QUALIFIED (Ý kiến ngoại trừ)
   - DISCLAIMER (Từ chối đưa ra ý kiến)
   - ADVERSE (Ý kiến trái ngược)
4. Nhận diện đơn vị kiểm toán Big 4 (PwC, EY, KPMG, Deloitte) và các đơn vị kiểm toán uy tín khác.
5. Trích xuất chỉ số tài chính từ Nghị quyết ĐHĐCĐ & HĐQT (Cổ tức tiền mặt/cổ phiếu, Kế hoạch LNTT/LNST).
6. Phòng vệ 5 Cổng An toàn: Chặn file hỏng, file < 10KB, file mã hóa mật khẩu, bẫy rò rỉ RAM (gc.collect).
7. Phát hiện văn bản thay đổi mẫu dấu và cảnh báo mẫu đơn có chữ viết tay.
"""

import os
import gc
import re
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Any, Optional, List, Tuple

import pymupdf

logger = logging.getLogger(__name__)


class AuditOpinionType:
    UNQUALIFIED = "UNQUALIFIED"  # Chấp nhận toàn phần (chuẩn mực, sạch sẽ)
    QUALIFIED = "QUALIFIED"      # Ngoại trừ (có vấn đề cần lưu ý)
    DISCLAIMER = "DISCLAIMER"    # Từ chối đưa ra ý kiến (rủi ro cực cao)
    ADVERSE = "ADVERSE"          # Ý kiến trái ngược (vi phạm nghiêm trọng)


# Danh mục các hãng kiểm toán Big 4 và các công ty kiểm toán uy tín tại Việt Nam
AUDITOR_SIGNATURES: Dict[str, List[str]] = {
    "PwC": ["pwc việt nam", "pricewaterhousecoopers", "pwc", "công ty tnhh pwc"],
    "Ernst & Young": ["ernst & young", "ey việt nam", "e&y", "ernst and young", "công ty tnhh ernst & young"],
    "KPMG": ["kpmg việt nam", "kpmg", "công ty tnhh kpmg"],
    "Deloitte": ["deloitte việt nam", "deloitte", "công ty tnhh deloitte"],
    "A&C": ["kiểm toán và tư vấn a&c", "công ty tnhh kiểm toán và tư vấn a&c", "a&c"],
    "AASC": ["hãng kiểm toán aasc", "công ty tnhh hãng kiểm toán aasc", "aasc"],
    "UHY": ["uhy", "kiểm toán và tư vấn uhy"],
    "BDO": ["bdo việt nam", "công ty tnhh bdo", "công ty kiểm toán bdo", "bdo audit"],
    "Grant Thornton": ["grant thornton"],
    "VACO": ["vaco", "kiểm toán vaco"],
    "AFC": ["afc việt nam", "kiểm toán afc"]
}


@dataclass
class PageExtractionResult:
    """Kết quả bóc tách chi tiết từng trang của tệp PDF."""
    file_id: str
    page_number: int
    symbol: str
    fiscal_year: int
    doc_type: str
    extraction_mode: str  # 'TEXT_FASTPATH' | 'RAPID_OCR'
    page_text: str
    char_count: int
    ocr_confidence_avg: float
    processing_time_ms: int
    extracted_at: str
    ocr_tokens: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class FilingSummaryResult:
    """Kết quả tổng hợp cấp tệp với các chỉ số nghiệp vụ chuẩn hóa."""
    file_id: str
    symbol: str
    fiscal_year: int
    report_period: str
    doc_type: str
    file_name: str
    file_path: str
    auditor_name: str
    audit_opinion_type: str
    audit_opinion_snippet: str
    dividend_cash_rate: Optional[float]
    dividend_stock_rate: Optional[float]
    profit_before_tax_target: Optional[float]
    profit_after_tax_target: Optional[float]
    executive_changes: str
    has_seal_change: int
    is_handwritten_risk: int
    total_pages: int
    pages_processed: int
    status: str  # 'SUCCESS' | 'PARTIAL' | 'LOCKED_PASSWORD' | 'CORRUPTED' | 'SKIPPED_IDEMPOTENT'
    error_message: Optional[str]
    execution_duration_sec: float
    updated_at: str
    pages: List[PageExtractionResult] = field(default_factory=list)
    target_token_conf: Optional[float] = None


MAX_PDF_PREFLIGHT_BYTES = 50 * 1024 * 1024
MAX_PDF_PAGES = 500
MAX_OCR_DPI = 150
OCR_DOCUMENT_TIMEOUT_SEC = 180


def validate_pdf_preflight_gates(file_path: str) -> Tuple[bool, str]:
    """Kiểm định cổng an toàn nhị phân và trần dung lượng trước khi mở file."""
    if not os.path.exists(file_path):
        return False, "FILE_NOT_FOUND"

    try:
        size_bytes = os.path.getsize(file_path)
    except Exception as exc:
        return False, f"IO_STAT_ERROR: {str(exc)}"

    if size_bytes < 10240:  # < 10 KB
        return False, f"FILE_TOO_SMALL: {size_bytes} bytes < 10 KB"
    if size_bytes > MAX_PDF_PREFLIGHT_BYTES:
        return False, f"FILE_TOO_LARGE: {size_bytes} bytes > {MAX_PDF_PREFLIGHT_BYTES}"

    try:
        with open(file_path, "rb") as f:
            header = f.read(1024)
            if b"%PDF-" not in header:
                return False, "INVALID_MAGIC_BYTES: Missing %PDF- header"
    except Exception as exc:
        return False, f"IO_READ_ERROR: {str(exc)}"

    return True, "VALID"


class FilingSectionParser:
    """Trích xuất và chuẩn hóa thông tin nghiệp vụ ngân hàng từ văn bản."""

    def parse_audit_opinion_and_auditor(self, text: str) -> Tuple[str, str, str]:
        """Phân loại 4 nhóm ý kiến kiểm toán (VSA) và định danh hãng kiểm toán."""
        if not text or not text.strip():
            return AuditOpinionType.UNQUALIFIED, "", "OTHER"

        text_lower = text.lower()

        # 1. Nhận diện hãng kiểm toán
        auditor = "OTHER"
        for aud_name, aliases in AUDITOR_SIGNATURES.items():
            for alias in aliases:
                if re.search(r"\b" + re.escape(alias) + r"\b", text_lower):
                    auditor = aud_name
                    break
            if auditor != "OTHER":
                break

        # 2. Phân loại ý kiến kiểm toán theo thứ tự ưu tiên rủi ro:
        # DISCLAIMER -> ADVERSE -> QUALIFIED -> UNQUALIFIED
        disclaimer_patterns = [
            r"chúng tôi từ chối đưa ra ý kiến",
            r"từ chối đưa ra ý kiến kiểm toán",
            r"chúng tôi không thể đưa ra ý kiến",
            r"không thể thu thập đầy đủ bằng chứng kiểm toán thích hợp",
            r"chúng tôi không đưa ra ý kiến kiểm toán"
        ]
        for pat in disclaimer_patterns:
            match = re.search(pat, text_lower)
            if match:
                start = max(0, match.start() - 50)
                end = min(len(text), match.end() + 200)
                return AuditOpinionType.DISCLAIMER, text[start:end].strip(), auditor

        # Kiểm tra loại trừ nếu rơi vào điều lệ/quy chế công ty đại chúng
        is_charter_clause = any(kw in text_lower for kw in (
            "hoặc từ chối, ngân hàng phải mời",
            "hoặc từ chối, eximbank phải mời",
            "hoặc từ chối, bac a bank phải mời",
            "phải mời đại diện tổ chức kiểm toán",
            "quy định của pháp luật, điều lệ này"
        ))

        adverse_patterns = [
            r"chúng tôi đưa ra ý kiến (?:kiểm toán )?trái ngược",
            r"cơ sở của ý kiến (?:kiểm toán )?trái ngược",
            r"báo cáo tài chính không phản ánh trung thực và hợp lý",
            r"theo ý kiến của chúng tôi.*?không phản ánh trung thực"
        ]
        if not is_charter_clause:
            for pat in adverse_patterns:
                match = re.search(pat, text_lower, re.DOTALL)
                if match:
                    start = max(0, match.start() - 50)
                    end = min(len(text), match.end() + 200)
                    return AuditOpinionType.ADVERSE, text[start:end].strip(), auditor

        qualified_patterns = [
            r"ý kiến kiểm toán ngoại trừ",
            r"cơ sở của ý kiến (?:kiểm toán )?ngoại trừ",
            r"theo ý kiến của chúng tôi.*?ngoại trừ ảnh hưởng",
            r"ngoại trừ ảnh hưởng của",
            r"ngoại trừ (?:các )?vấn đề nêu tại",
            r"theo ý kiến ngoại trừ"
        ]
        for pat in qualified_patterns:
            match = re.search(pat, text_lower, re.DOTALL)
            if match:
                # Chặn match nhầm phân công thẩm quyền HĐQT/ĐHĐCĐ
                matched_slice = text_lower[match.start():min(len(text_lower), match.end() + 100)]
                if any(skip_kw in matched_slice for skip_kw in ("thuộc thẩm quyền của", "hội đồng quản trị", "ban kiểm soát")):
                    continue
                start = max(0, match.start() - 50)
                end = min(len(text), match.end() + 200)
                return AuditOpinionType.QUALIFIED, text[start:end].strip(), auditor

        unqualified_patterns = [
            r"phản ánh trung thực và hợp lý",
            r"trung thực và hợp lý, trên các khía cạnh trọng yếu",
            r"chấp nhận toàn phần",
            r"phù hợp với các chuẩn mực kế toán việt nam"
        ]
        for pat in unqualified_patterns:
            match = re.search(pat, text_lower)
            if match:
                start = max(0, match.start() - 50)
                end = min(len(text), match.end() + 200)
                return AuditOpinionType.UNQUALIFIED, text[start:end].strip(), auditor

        return AuditOpinionType.UNQUALIFIED, text[:300].strip(), auditor

    def _parse_number_with_magnitude(self, raw_str: str, context_text: str = "") -> Optional[float]:
        """Chuẩn hóa số từ chuỗi có dấu chấm/phẩy, xử lý dấu phân cách nghìn và đơn vị triệu/tỷ."""
        if not raw_str:
            return None
        s = raw_str.strip().replace(" ", "")

        # 1. Nếu có cả dấu chấm và phẩy
        if "." in s and "," in s:
            if s.rfind(",") > s.rfind("."):
                # 1.500,50 -> 1500.50
                s = s.replace(".", "").replace(",", ".")
            else:
                # 1,500.50 -> 1500.50
                s = s.replace(",", "")
        elif "." in s:
            # 1.500 hoặc 15.5
            parts = s.split(".")
            if len(parts) == 2 and len(parts[1]) == 3 and int(parts[0]) < 1000:
                s = parts[0] + parts[1]
            elif len(parts) > 2:
                s = "".join(parts)
        elif "," in s:
            # 1,500 hoặc 15,5
            parts = s.split(",")
            if len(parts) == 2 and len(parts[1]) == 3 and int(parts[0]) < 1000:
                s = parts[0] + parts[1]
            elif len(parts) > 2:
                s = "".join(parts)
            else:
                s = s.replace(",", ".")

        try:
            val = float(s)
            ctx_lower = context_text.lower()
            if any(u in ctx_lower for u in ("triệu đồng", "triệu đ", "tr đ", "tr.đ")):
                if val > 10000.0:
                    val = val / 1000.0
            return val
        except ValueError:
            return None

    def extract_business_metrics(
        self,
        text: str,
        pages_tokens: Optional[List[List[Dict[str, Any]]]] = None
    ) -> Dict[str, Any]:
        """Trích xuất tỷ lệ cổ tức và kế hoạch lợi nhuận từ Nghị quyết ĐHĐCĐ/HĐQT qua 2D Spatial Clustering và Regex."""
        metrics: Dict[str, Any] = {
            "dividend_cash_rate": None,
            "dividend_stock_rate": None,
            "profit_before_tax_target": None,
            "profit_after_tax_target": None,
            "target_token_conf": None
        }
        if not text and not pages_tokens:
            return metrics

        # 0. BÓC TÁCH BẢNG BIỂU PHI CẤU TRÚC QUA 2D SPATIAL ANCHOR CLUSTERING
        if pages_tokens:
            for p_tokens in pages_tokens:
                if not p_tokens:
                    continue

                # 1. Định vị anchor LNTT
                pbt_anchors = []
                for t in p_tokens:
                    t_txt = t.get("text", "").strip().lower()
                    if any(kw in t_txt for kw in ("lợi nhuận trước thuế", "lợi nhuận tt", "kế hoạch lntt", "lntt:")) or t_txt == "lntt":
                        pbt_anchors.append(t)

                # 2. Định vị các headers cột (nằm phía trên anchor)
                headers = []
                for t in p_tokens:
                    t_txt = t.get("text", "").strip().lower()
                    if any(kw in t_txt for kw in ("kế hoạch", "ke hoach", "chỉ tiêu", "thực hiện", "ước thực hiện", "năm 20", "nam 20")):
                        headers.append(t)

                for anchor in pbt_anchors:
                    a_box = anchor.get("box", [])
                    x_mid = (anchor["x_min"] + anchor["x_max"]) / 2.0
                    y_mid = (anchor["y_min"] + anchor["y_max"]) / 2.0
                    h = max(10.0, anchor["y_max"] - anchor["y_min"])

                    # Tính độ dốc (slope = tan(theta)) của anchor box nếu trang scan bị nghiêng xiên (skew angle)
                    slope = 0.0
                    if len(a_box) >= 2:
                        dx = float(a_box[1][0]) - float(a_box[0][0])
                        dy = float(a_box[1][1]) - float(a_box[0][1])
                        if abs(dx) > 5.0:
                            raw_slope = dy / dx
                            slope = max(-0.5, min(0.5, raw_slope))  # khống chế tilt an toàn trong khoảng ~26 độ

                    # Tìm các token số trên cùng hàng Y (ở bên phải anchor theo góc nghiêng)
                    row_candidates = []
                    for t in p_tokens:
                        if t["x_min"] >= anchor["x_min"] + 15:
                            t_xmid = (t["x_min"] + t["x_max"]) / 2.0
                            t_ymid = (t["y_min"] + t["y_max"]) / 2.0
                            y_expected = y_mid + slope * (t_xmid - x_mid)
                            if abs(t_ymid - y_expected) <= max(25.0, h * 1.5):
                                clean_t = t.get("text", "").strip().replace(" ", "")
                                m_num = re.search(r"([0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]+)?|[0-9]+)", clean_t)
                                if m_num:
                                    row_candidates.append((t, m_num.group(1)))

                    if row_candidates:
                        # So khớp với header kế hoạch (loại trừ cột nhãn "Chỉ tiêu" căn lề với anchor)
                        plan_hdrs = [
                            h for h in headers
                            if any(kw in h.get("text", "").lower() for kw in ("kế hoạch", "ke hoach", "mục tiêu", "dự toán"))
                            and h["y_max"] <= anchor["y_min"] + 20
                            and abs(h["x_min"] - anchor["x_min"]) > 40
                        ]
                        sel_tok, sel_num_str = None, None
                        if plan_hdrs:
                            best_h = min(plan_hdrs, key=lambda ph: abs(anchor["y_min"] - ph["y_max"]))
                            hx_mid = (best_h["x_min"] + best_h["x_max"]) / 2.0
                            best_cand = min(row_candidates, key=lambda c: abs(((c[0]["x_min"] + c[0]["x_max"]) / 2.0) - hx_mid))
                            sel_tok, sel_num_str = best_cand
                        else:
                            if len(row_candidates) >= 2:
                                sel_tok, sel_num_str = row_candidates[1]
                            else:
                                sel_tok, sel_num_str = row_candidates[0]

                        if sel_num_str:
                            val = self._parse_number_with_magnitude(sel_num_str, text or "")
                            if val is not None:
                                metrics["profit_before_tax_target"] = val
                                metrics["target_token_conf"] = float(sel_tok.get("score", 1.0))
                                break
                if metrics["profit_before_tax_target"] is not None:
                    break

        # 1. Cổ tức tiền mặt: Tách riêng tỷ lệ % và mệnh giá đồng/cổ phiếu
        pct_cash_patterns = [
            r"cổ tức bằng tiền(?: mặt)?(?:\s+với)?\s+tỷ lệ\s+([0-9]+(?:[\.,][0-9]+)?)\s*%",
            r"cổ tức tiền mặt(?:\s*:|\s+là)?\s+([0-9]+(?:[\.,][0-9]+)?)\s*%"
        ]
        vnd_cash_patterns = [
            r"cổ tức bằng tiền(?: mặt)?(?:\s*:|\s+là)?\s+([0-9]{1,3}(?:[\.,][0-9]{3})*)\s*(?:đồng|đ)\s*/\s*(?:cổ phiếu|cp)"
        ]
        for pat in pct_cash_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                metrics["dividend_cash_rate"] = float(m.group(1).replace(",", "."))
                break

        if metrics["dividend_cash_rate"] is None:
            for pat in vnd_cash_patterns:
                m = re.search(pat, text, re.IGNORECASE)
                if m:
                    raw_val = m.group(1).replace(".", "").replace(",", "")
                    val = float(raw_val)
                    if val > 100.0:
                        val = (val / 10000.0) * 100.0
                    metrics["dividend_cash_rate"] = val
                    break

        # 2. Cổ tức cổ phiếu (vd: "cổ tức bằng cổ phiếu với tỷ lệ 18.0%" hoặc "trả cổ tức bằng cổ phiếu: 15%")
        stock_patterns = [
            r"cổ tức bằng cổ phiếu(?:\s+với)?\s+tỷ lệ\s+([0-9]+(?:[\.,][0-9]+)?)\s*%",
            r"cổ tức bằng cổ phiếu(?:\s*:|\s+là)?\s+([0-9]+(?:[\.,][0-9]+)?)\s*%"
        ]
        for pat in stock_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                val = float(m.group(1).replace(",", "."))
                metrics["dividend_stock_rate"] = val
                break

        # 3. Kế hoạch Lợi nhuận Trước thuế (LNTT) - Fallback Regex nếu Spatial Clustering chưa tìm thấy
        if metrics["profit_before_tax_target"] is None:
            pbt_patterns = [
                r"lợi nhuận trước thuế(?:\s*:|\s+là)?\s+([0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]+)?)\s*(tỷ đồng|triệu đồng|tỷ|tr)",
                r"lntt(?:\s*:|\s+là)?\s+([0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]+)?)\s*(tỷ đồng|tỷ)"
            ]
            for pat in pbt_patterns:
                m = re.search(pat, text, re.IGNORECASE)
                if m:
                    raw_num = re.sub(r'[,.](?=\d{3}(?:[^\d]|$))', '', m.group(1)).replace(",", ".")
                    try:
                        num_val = float(raw_num)
                        unit = m.group(2).lower()
                        if "triệu" in unit or unit == "tr":
                            num_val = num_val / 1000.0  # Chuẩn hóa về tỷ đồng
                        metrics["profit_before_tax_target"] = num_val
                        break
                    except ValueError:
                        pass

        # 4. Kế hoạch Lợi nhuận Sau thuế (LNST)
        pat_patterns = [
            r"lợi nhuận sau thuế(?:\s*:|\s+là)?\s+([0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]+)?)\s*(tỷ đồng|triệu đồng|tỷ|tr)",
            r"lnst(?:\s*:|\s+là)?\s+([0-9]{1,3}(?:[.,][0-9]{3})*(?:[.,][0-9]+)?)\s*(tỷ đồng|tỷ)"
        ]
        for pat in pat_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                raw_num = re.sub(r'[,.](?=\d{3}(?:[^\d]|$))', '', m.group(1)).replace(",", ".")
                try:
                    num_val = float(raw_num)
                    unit = m.group(2).lower()
                    if "triệu" in unit or unit == "tr":
                        num_val = num_val / 1000.0
                    metrics["profit_after_tax_target"] = num_val
                    break
                except ValueError:
                    pass

        return metrics

    def detect_seal_change(self, text: str) -> bool:
        """Phát hiện văn bản thông báo thay đổi mẫu dấu con dấu doanh nghiệp."""
        if not text:
            return False
        keywords = ["thay đổi mẫu con dấu", "thay đổi mẫu dấu", "mẫu dấu mới", "sử dụng mẫu dấu"]
        text_lower = text.lower()
        return any(kw in text_lower for kw in keywords)

    def detect_handwritten_risk(self, text: str, avg_confidence: float = 1.0) -> bool:
        """Gắn cờ rủi ro mẫu đơn viết tay (độ tin cậy thấp hoặc đơn từ cá nhân)."""
        if not text:
            return False
        text_lower = text.lower()
        has_form_keywords = any(kw in text_lower for kw in ["đơn xin", "tôi tên là", "sinh ngày", "cmnd số", "cccd số"])
        if has_form_keywords and avg_confidence < 0.65:
            return True
        if avg_confidence < 0.40 and len(text.strip()) > 30:
            return True
        return False


PROCEDURAL_NOTICE_KEYWORDS = (
    "thong-bao", "thong_bao", "dang-ky-cuoi", "moi-hop", "tam-hoan",
    "duong-link", "chuong-trinh", "dia-diem", "trieu-tap", "gia-han",
    "thu-moi", "cbtt", "danh-sach", "ung-cu-vien"
)


def is_procedural_notice(file_name: str, total_pages: int = 0) -> bool:
    """Xác định tệp có phải là thông báo thủ tục hành chính thuần túy không chứa chỉ tiêu kinh doanh."""
    if not file_name:
        return False
    fn_lower = file_name.lower()
    if any(kw in fn_lower for kw in PROCEDURAL_NOTICE_KEYWORDS):
        return True
    if total_pages in (1, 2) and not any(kw in fn_lower for kw in ("nghi-quyet", "nghi_quyet", "nq-", "nq_", "nqdhdcd")):
        return True
    return False


def evaluate_curation_flags(
    symbol: str,
    fiscal_year: int,
    doc_type: str,
    profit_before_tax_target: Optional[float] = None,
    dividend_cash_rate: Optional[float] = None,
    actual_prev_pbt: Optional[float] = None,
    ocr_confidence: float = 1.0,
    file_name: str = "",
    total_pages: int = 0,
    filing_category: Optional[str] = None,
    target_token_conf: Optional[float] = None
) -> List[str]:
    """Tự động kiểm định và cắm cờ nghi vấn (Auto-Flagging Rules) cho chỉ tiêu bóc tách."""
    flags: List[str] = []

    # 1. Bounds check cho LNTT mục tiêu: [20 tỷ, 70.000 tỷ]
    if profit_before_tax_target is not None:
        if profit_before_tax_target < 20.0 or profit_before_tax_target > 70000.0:
            flags.append("TARGET_OUT_OF_BOUNDS")

    # 2. Growth anomaly & Magnitude 1000x check so với LNTT năm trước (từ CafeF V2)
    if profit_before_tax_target is not None and actual_prev_pbt is not None and actual_prev_pbt > 0:
        ratio = profit_before_tax_target / actual_prev_pbt
        if 0.0003 <= ratio <= 0.003:
            flags.append(f"MAGNITUDE_1000X_UNDER_{ratio:.4f}")
        elif 300.0 <= ratio <= 3000.0:
            flags.append(f"MAGNITUDE_1000X_OVER_{ratio:.1f}")
        elif ratio < 0.3 or ratio > 3.0:
            flags.append(f"UNREALISTIC_GROWTH_{ratio:.2f}")

    # 2.5 Kiểm tra số mờ chứa 3, 8, 5, 6, 9, 0 có OCR confidence thấp
    if profit_before_tax_target is not None and target_token_conf is not None:
        target_str = str(profit_before_tax_target)
        if any(c in target_str for c in ("3", "8", "5", "6", "9", "0")):
            if target_token_conf < 0.75:
                flags.append(f"AMBIGUOUS_DIGIT_CONF_{target_token_conf:.2f}")

    # 3. Dividend bounds check: [0%, 50%]
    if dividend_cash_rate is not None:
        if dividend_cash_rate > 50.0 or dividend_cash_rate < 0.0:
            flags.append("DIVIDEND_SUSPECT")

    # 4. Thiếu chỉ tiêu trong Nghị quyết ĐHĐCĐ (Bỏ qua nếu là thông báo thủ tục hành chính)
    if doc_type in ("AGM_RESOLUTION", "agm_materials", "NQ_DHCD") or "AGM" in doc_type.upper():
        if filing_category != "PROCEDURAL" and not is_procedural_notice(file_name, total_pages):
            if profit_before_tax_target is None and dividend_cash_rate is None:
                flags.append("MISSING_TARGET_AGM")

    # 5. Low OCR confidence
    if ocr_confidence < 0.65:
        flags.append("LOW_OCR_CONFIDENCE")

    return flags


def apply_filing_manual_override(
    db_path: str,
    file_id: str,
    profit_before_tax_target: Optional[float] = None,
    profit_after_tax_target: Optional[float] = None,
    dividend_cash_rate: Optional[float] = None,
    dividend_stock_rate: Optional[float] = None,
    auditor_name: Optional[str] = None,
    audit_opinion_type: Optional[str] = None,
    evidence_page_ref: str = "",
    manual_notes: str = "",
    overridden_by: str = "analyst",
    verification_status: str = "MANUALLY_OVERRIDDEN"
) -> bool:
    """Hàm gán tay Metadata có chống tranh chấp khóa (timeout=60.0 & PRAGMA busy_timeout=60000)."""
    import sqlite3
    import time

    max_retries = 3
    for attempt in range(max_retries):
        try:
            conn = sqlite3.connect(db_path, timeout=60.0)
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA busy_timeout = 60000;")
            cur = conn.cursor()

            # Lấy giá trị hiện tại để lưu raw_* nếu chưa có
            cur.execute("""
                SELECT profit_before_tax_target, dividend_cash_rate,
                       raw_profit_before_tax_target, raw_dividend_cash_rate
                FROM silver_filing_summary WHERE file_id = ?
            """, (file_id,))
            row = cur.fetchone()
            if not row:
                conn.close()
                return False

            curr_pbt, curr_div, raw_pbt, raw_div = row
            eff_raw_pbt = raw_pbt if raw_pbt is not None else curr_pbt
            eff_raw_div = raw_div if raw_div is not None else curr_div

            now_iso = datetime.now(timezone.utc).isoformat()

            cur.execute("""
                UPDATE silver_filing_summary
                SET profit_before_tax_target = COALESCE(?, profit_before_tax_target),
                    profit_after_tax_target = COALESCE(?, profit_after_tax_target),
                    dividend_cash_rate = COALESCE(?, dividend_cash_rate),
                    dividend_stock_rate = COALESCE(?, dividend_stock_rate),
                    auditor_name = COALESCE(?, auditor_name),
                    audit_opinion_type = COALESCE(?, audit_opinion_type),
                    raw_profit_before_tax_target = ?,
                    raw_dividend_cash_rate = ?,
                    evidence_page_ref = ?,
                    manual_notes = ?,
                    overridden_at = ?,
                    overridden_by = ?,
                    is_manually_overridden = 1,
                    verification_status = ?,
                    updated_at = ?
                WHERE file_id = ?
            """, (
                profit_before_tax_target,
                profit_after_tax_target,
                dividend_cash_rate,
                dividend_stock_rate,
                auditor_name,
                audit_opinion_type,
                eff_raw_pbt,
                eff_raw_div,
                evidence_page_ref,
                manual_notes,
                now_iso,
                overridden_by,
                verification_status,
                now_iso,
                file_id
            ))
            conn.commit()
            conn.close()
            return True
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() and attempt < max_retries - 1:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise
        except Exception:
            raise
    return False


def configure_gpu_execution_provider() -> str:
    """Khóa cứng CPUExecutionProvider thuần túy để đảm bảo độ chính xác 100% và không bị lỗi dynamic shape."""
    logger.info("Chế độ chuẩn mực: Sử dụng CPUExecutionProvider thuần túy (Zero-Data-Loss).")
    return "CPUExecutionProvider"


class PdfExtractionEngine:
    """Động cơ bóc tách PDF lai Fast-Path kết hợp RapidOCR ONNX Runtime trên CPU (Chuẩn mực Lakehouse)."""

    def __init__(self, rapid_ocr_instance=None):
        self._ocr = rapid_ocr_instance
        self._parser = FilingSectionParser()

    def _get_ocr_engine(self):
        """Lazy load RapidOCR engine trên CPU có khống chế 4 luồng để tải CPU ~70%-80%."""
        if self._ocr is None:
            try:
                import onnxruntime as ort
                import rapidocr_onnxruntime.utils as r_utils

                # Khống chế số luồng CPU của ONNX Runtime (4 luồng/worker x 2 workers = 8/12 luồng logic)
                if not hasattr(r_utils, "_da2_thread_bounded"):
                    def bounded_ort_init(self_session, config):
                        sess_opt = ort.SessionOptions()
                        sess_opt.log_severity_level = 4
                        sess_opt.enable_cpu_mem_arena = False
                        sess_opt.intra_op_num_threads = 4
                        sess_opt.inter_op_num_threads = 1
                        sess_opt.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                        self_session.session = ort.InferenceSession(
                            config["model_path"],
                            sess_options=sess_opt,
                            providers=["CPUExecutionProvider"]
                        )

                    r_utils.OrtInferSession.__init__ = bounded_ort_init
                    r_utils._da2_thread_bounded = True

                from rapidocr_onnxruntime import RapidOCR
                self._ocr = RapidOCR()
            except Exception as exc:
                logger.warning("Không thể khởi tạo RapidOCR: %s", exc)
                self._ocr = False
        return self._ocr

    def _run_ocr_on_page(self, page: pymupdf.Page) -> Tuple[str, float, List[Dict[str, Any]]]:
        """Render trang PDF sang Pixmap 150 DPI và chạy OCR với hỗ trợ tự động xoay và trích xuất token tọa độ."""
        ocr_engine = self._get_ocr_engine()
        if not ocr_engine:
            return "", 0.0, []

        def _do_ocr(rot_deg: int = 0):
            dpi = min(150, MAX_OCR_DPI)
            matrix = pymupdf.Matrix(dpi / 72, dpi / 72)
            if rot_deg != 0:
                matrix.prerotate(rot_deg)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img_bytes = pix.tobytes("png")
            del pix

            res, _ = ocr_engine(img_bytes)
            if not res:
                return "", 0.0, []

            toks = []
            lines = []
            scs = []
            for item in res:
                if len(item) >= 3:
                    box = item[0]
                    txt = str(item[1])
                    score = float(item[2])
                    xs = [pt[0] for pt in box]
                    ys = [pt[1] for pt in box]
                    toks.append({
                        "box": box,
                        "text": txt,
                        "score": score,
                        "x_min": min(xs),
                        "y_min": min(ys),
                        "x_max": max(xs),
                        "y_max": max(ys)
                    })
                    lines.append(txt)
                    scs.append(score)

            text_out = "\n".join(lines)
            avg_sc = sum(scs) / len(scs) if scs else 0.0
            return text_out, avg_sc, toks

        try:
            # 1. Lần chạy chính ở góc 0 độ
            text, avg_score, tokens = _do_ocr(rot_deg=0)

            # 2. FALLBACK TỰ ĐỘNG XOAY (Orientation Fallback):
            # Nếu kết quả quá mờ (conf < 0.50) hoặc quá ít ký tự (< 40) trên trang nghi vấn
            if (avg_score < 0.50 or len(text.strip()) < 40) and page.rect.width > 200:
                best_text, best_score, best_tokens = text, avg_score, tokens
                best_metric = avg_score * len(text.strip())

                for angle in (90, 270):
                    rot_text, rot_score, rot_tokens = _do_ocr(rot_deg=angle)
                    rot_metric = rot_score * len(rot_text.strip())
                    if rot_metric > best_metric and len(rot_text.strip()) >= 30:
                        best_text, best_score, best_tokens = rot_text, rot_score, rot_tokens
                        best_metric = rot_metric

                return best_text, best_score, best_tokens

            return text, avg_score, tokens
        except Exception as exc:
            logger.warning("Lỗi chạy OCR trang: %s", exc)
            return "", 0.0, []

    def extract_document(
        self,
        file_path: str,
        file_id: str,
        symbol: str,
        fiscal_year: int,
        doc_type: str,
        max_pages_to_ocr: Optional[int] = None
    ) -> List[PageExtractionResult]:
        """Bóc tách toàn văn tài liệu theo cơ chế kết hợp Fast-Path và OCR thông minh hai đầu (Bi-directional Head-Tail Sampling).
        - Toàn bộ trang có digital text layer (text_len >= 50) được nạp tức thì qua Fast-Path (0 chi phí OCR).
        - Đối với các trang scan thuần túy (text_len < 50): Nếu vượt quá max_pages_to_ocr, hệ thống tự động phân bổ
          cửa sổ kép: Đầu tài liệu (Tiêu đề, Tờ trình mở đầu) + Cuối tài liệu (Nghị quyết chính thức, Biểu quyết, Phụ lục chỉ tiêu).
        """
        import time as _time

        doc = pymupdf.open(file_path)
        total_pages = min(len(doc), MAX_PDF_PAGES)
        if len(doc) > MAX_PDF_PAGES:
            logger.warning(
                "PDF %s has %d pages; capping extraction to MAX_PDF_PAGES=%d",
                file_path,
                len(doc),
                MAX_PDF_PAGES,
            )
        deadline = _time.monotonic() + OCR_DOCUMENT_TIMEOUT_SEC
        pages_results: List[PageExtractionResult] = []

        now_iso = datetime.now(timezone.utc).isoformat()

        # BƯỚC 1: Quét nhanh toàn bộ tệp để nhận diện trang Fast-Path (text >= 50) và trang Scan ảnh
        fastpath_pages: Dict[int, str] = {}
        scan_page_indices: List[int] = []

        for page_idx in range(total_pages):
            raw_text = doc[page_idx].get_text() or ""
            if len(raw_text.strip()) >= 50:
                fastpath_pages[page_idx] = raw_text
            else:
                scan_page_indices.append(page_idx)

        # BƯỚC 2: Chiến lược chọn trang OCR thông minh hai đầu (Bi-directional Window):
        # Nếu tổng số trang scan <= max_pages_to_ocr: OCR toàn bộ các trang scan
        # Nếu tổng số trang scan > max_pages_to_ocr:
        # Bắt buộc phân bổ cửa sổ: Đầu (min 2 hoặc 1/3) + Đuôi (2/3 còn lại)
        ocr_candidates: set = set()
        if max_pages_to_ocr is None or len(scan_page_indices) <= max_pages_to_ocr:
            ocr_candidates = set(scan_page_indices)
        else:
            K = max_pages_to_ocr
            H = min(len(scan_page_indices), max(2, K // 3))
            T = min(len(scan_page_indices) - H, K - H)

            head_selection = scan_page_indices[:H]
            tail_selection = scan_page_indices[-T:] if T > 0 else []
            ocr_candidates = set(head_selection + tail_selection)

        # BƯỚC 3: Xử lý và trích xuất từng trang theo thứ tự tuần tự bảo toàn số trang
        for page_idx in range(total_pages):
            t0 = datetime.now()
            page = doc[page_idx]

            if page_idx in fastpath_pages:
                # FAST-PATH: Trang có sẵn digital text layer (hoàn toàn miễn phí, không tốn hạn ngạch OCR)
                raw_text = fastpath_pages[page_idx]
                dt_ms = int((datetime.now() - t0).total_seconds() * 1000)
                pages_results.append(PageExtractionResult(
                    file_id=file_id,
                    page_number=page_idx + 1,
                    symbol=symbol,
                    fiscal_year=fiscal_year,
                    doc_type=doc_type,
                    extraction_mode="TEXT_FASTPATH",
                    page_text=raw_text,
                    char_count=len(raw_text.strip()),
                    ocr_confidence_avg=1.0,
                    processing_time_ms=dt_ms,
                    extracted_at=now_iso,
                    ocr_tokens=[]
                ))
            elif page_idx in ocr_candidates:
                if _time.monotonic() >= deadline:
                    logger.warning(
                        "OCR deadline (%.0fs) reached on %s at page %d/%d; skipping remaining OCR pages",
                        OCR_DOCUMENT_TIMEOUT_SEC,
                        file_path,
                        page_idx + 1,
                        total_pages,
                    )
                    break
                # TARGETED OCR: Nằm trong cửa sổ chiến lược Đầu hoặc Đuôi tài liệu
                ocr_res = self._run_ocr_on_page(page)
                if len(ocr_res) == 3:
                    ocr_text, ocr_conf, ocr_tokens = ocr_res
                else:
                    ocr_text, ocr_conf = ocr_res
                    ocr_tokens = []

                dt_ms = int((datetime.now() - t0).total_seconds() * 1000)
                pages_results.append(PageExtractionResult(
                    file_id=file_id,
                    page_number=page_idx + 1,
                    symbol=symbol,
                    fiscal_year=fiscal_year,
                    doc_type=doc_type,
                    extraction_mode="RAPID_OCR",
                    page_text=ocr_text,
                    char_count=len(ocr_text),
                    ocr_confidence_avg=ocr_conf,
                    processing_time_ms=dt_ms,
                    extracted_at=now_iso,
                    ocr_tokens=ocr_tokens
                ))
            else:
                # Trang giữa không thuộc cửa sổ trọng điểm (bỏ qua để tiết kiệm CPU và RAM)
                pages_results.append(PageExtractionResult(
                    file_id=file_id,
                    page_number=page_idx + 1,
                    symbol=symbol,
                    fiscal_year=fiscal_year,
                    doc_type=doc_type,
                    extraction_mode="SKIPPED_MAX_PAGES",
                    page_text="",
                    char_count=0,
                    ocr_confidence_avg=0.0,
                    processing_time_ms=0,
                    extracted_at=now_iso
                ))

            del page

        doc.close()
        gc.collect()  # Dọn dẹp RAM sau mỗi tệp
        return pages_results

    def process_single_filing_safely(
        self,
        file_path: str,
        meta: Dict[str, Any],
        max_pages_to_ocr: int = 10
    ) -> FilingSummaryResult:
        """Xử lý an toàn 1 tệp PDF qua tất cả các cổng phòng vệ."""
        t_start = datetime.now()
        file_id = meta.get("file_id", "unknown")
        symbol = meta.get("symbol", "UNKNOWN")
        fiscal_year = int(meta.get("fiscal_year", 0))
        report_period = meta.get("report_period", meta.get("fiscal_quarter", "ANNUAL"))
        doc_type = meta.get("doc_type", meta.get("report_type", "financial_reports"))
        file_name = meta.get("file_name", os.path.basename(file_path))
        now_iso = datetime.now(timezone.utc).isoformat()

        # CỔNG 1: Kiểm định Tiền trạm
        is_safe, error_reason = validate_pdf_preflight_gates(file_path)
        if not is_safe:
            duration = (datetime.now() - t_start).total_seconds()
            return FilingSummaryResult(
                file_id=file_id,
                symbol=symbol,
                fiscal_year=fiscal_year,
                report_period=report_period,
                doc_type=doc_type,
                file_name=file_name,
                file_path=file_path,
                auditor_name="UNKNOWN_CORRUPTED",
                audit_opinion_type=AuditOpinionType.UNQUALIFIED,
                audit_opinion_snippet="",
                dividend_cash_rate=None,
                dividend_stock_rate=None,
                profit_before_tax_target=None,
                profit_after_tax_target=None,
                executive_changes="",
                has_seal_change=0,
                is_handwritten_risk=0,
                total_pages=0,
                pages_processed=0,
                status="CORRUPTED",
                error_message=error_reason,
                execution_duration_sec=duration,
                updated_at=now_iso,
                pages=[]
            )

        # CỔNG 2: Mở tệp & Kiểm tra Mã hóa mật khẩu
        try:
            doc = pymupdf.open(file_path)
        except Exception as exc:
            duration = (datetime.now() - t_start).total_seconds()
            return FilingSummaryResult(
                file_id=file_id,
                symbol=symbol,
                fiscal_year=fiscal_year,
                report_period=report_period,
                doc_type=doc_type,
                file_name=file_name,
                file_path=file_path,
                auditor_name="UNKNOWN_ERROR",
                audit_opinion_type=AuditOpinionType.UNQUALIFIED,
                audit_opinion_snippet="",
                dividend_cash_rate=None,
                dividend_stock_rate=None,
                profit_before_tax_target=None,
                profit_after_tax_target=None,
                executive_changes="",
                has_seal_change=0,
                is_handwritten_risk=0,
                total_pages=0,
                pages_processed=0,
                status="CORRUPTED",
                error_message=f"PYMUPDF_OPEN_ERROR: {str(exc)}",
                execution_duration_sec=duration,
                updated_at=now_iso,
                pages=[]
            )

        if doc.is_encrypted:
            # Thử xác thực mật khẩu rỗng
            is_unlocked = doc.authenticate("")
            if not is_unlocked:
                doc.close()
                duration = (datetime.now() - t_start).total_seconds()
                return FilingSummaryResult(
                    file_id=file_id,
                    symbol=symbol,
                    fiscal_year=fiscal_year,
                    report_period=report_period,
                    doc_type=doc_type,
                    file_name=file_name,
                    file_path=file_path,
                    auditor_name="LOCKED_PASSWORD",
                    audit_opinion_type=AuditOpinionType.UNQUALIFIED,
                    audit_opinion_snippet="",
                    dividend_cash_rate=None,
                    dividend_stock_rate=None,
                    profit_before_tax_target=None,
                    profit_after_tax_target=None,
                    executive_changes="",
                    has_seal_change=0,
                    is_handwritten_risk=0,
                    total_pages=0,
                    pages_processed=0,
                    status="LOCKED_PASSWORD",
                    error_message="ENCRYPTED_PDF_PASSWORD_PROTECTED",
                    execution_duration_sec=duration,
                    updated_at=now_iso,
                    pages=[]
                )

        total_pages = len(doc)
        doc.close()

        # CỔNG 3: Bóc tách nội dung các trang
        pages = self.extract_document(
            file_path=file_path,
            file_id=file_id,
            symbol=symbol,
            fiscal_year=fiscal_year,
            doc_type=doc_type,
            max_pages_to_ocr=max_pages_to_ocr
        )

        # CỔNG 4: Phân tích chỉ số nghiệp vụ từ văn bản tổng hợp
        combined_text = "\n".join(p.page_text for p in pages)
        pages_tokens = [p.ocr_tokens for p in pages if p.ocr_tokens]
        opinion_type, snippet, auditor = self._parser.parse_audit_opinion_and_auditor(combined_text)
        metrics = self._parser.extract_business_metrics(combined_text, pages_tokens=pages_tokens)
        has_seal = 1 if self._parser.detect_seal_change(combined_text) else 0

        avg_conf = (
            sum(p.ocr_confidence_avg for p in pages if p.extraction_mode == "RAPID_OCR")
            / max(1, sum(1 for p in pages if p.extraction_mode == "RAPID_OCR"))
        ) if any(p.extraction_mode == "RAPID_OCR" for p in pages) else 1.0

        is_hw = 1 if self._parser.detect_handwritten_risk(combined_text, avg_conf) else 0

        duration = (datetime.now() - t_start).total_seconds()
        return FilingSummaryResult(
            file_id=file_id,
            symbol=symbol,
            fiscal_year=fiscal_year,
            report_period=report_period,
            doc_type=doc_type,
            file_name=file_name,
            file_path=file_path,
            auditor_name=auditor,
            audit_opinion_type=opinion_type,
            audit_opinion_snippet=snippet,
            dividend_cash_rate=metrics["dividend_cash_rate"],
            dividend_stock_rate=metrics["dividend_stock_rate"],
            profit_before_tax_target=metrics["profit_before_tax_target"],
            profit_after_tax_target=metrics["profit_after_tax_target"],
            executive_changes="",
            has_seal_change=has_seal,
            is_handwritten_risk=is_hw,
            total_pages=total_pages,
            pages_processed=len(pages),
            status="SUCCESS",
            error_message=None,
            execution_duration_sec=duration,
            updated_at=now_iso,
            pages=pages,
            target_token_conf=metrics.get("target_token_conf")
        )
