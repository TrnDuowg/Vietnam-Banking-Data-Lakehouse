# -*- coding: utf-8 -*-
"""
gemini_vision_extractor.py
--------------------------
Module bóc tách tài liệu scan PDF ngân hàng bằng Google Gemini 3.8 Flash (Interactions API).
Tích hợp trọn vẹn kiến trúc phòng thủ Enterprise:
1. Dual-Tier Files API Resumable Streaming Upload (Triệt tiêu nghẽn Base64).
2. KeyPool xoay tua 4 API Key độc lập + Circuit Breaker né Rate Limit 429 / 503.
3. Anti-Hallucination Guardrail (Luật thép chống ảo giác: trích xuất nguyên văn, mờ trả về null).
4. Pydantic Structured Outputs (response_format với schema JSON chuẩn Lakehouse DuckDB/Parquet).
5. Auto-Cleanup: Tự động dọn dẹp 100% file tạm trên Google Cloud sau khi xử lý.
"""

from __future__ import annotations

import concurrent.futures
import httpx
import json
import logging
import os
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Union

# Cưỡng chế IPv4 để triệt tiêu 100% hiện tượng Windows IPv6 SYN_SENT / socket freeze
_orig_getaddrinfo = socket.getaddrinfo
def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
socket.getaddrinfo = _ipv4_getaddrinfo

# Đảm bảo console Windows hỗ trợ UTF-8
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")

from pydantic import BaseModel, Field

logger = logging.getLogger("lakehouse.gemini_vision")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] [GeminiVision] %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


# ==============================================================================
# 1. Pydantic Schemas cho Structured Outputs
# ==============================================================================

class FinancialTargetRow(BaseModel):
    """Chỉ tiêu kế hoạch kinh doanh hoặc kết quả tài chính bóc tách từ bảng biểu."""
    indicator_name: str = Field(
        description="Tên chỉ tiêu kinh tế/tài chính nguyên văn trong tài liệu (VD: Lợi nhuận trước thuế, Tổng tài sản, Tăng trưởng tín dụng, Tỷ lệ nợ xấu, Tỷ lệ cổ tức)."
    )
    target_value: Optional[str] = Field(
        None,
        description="Con số kế hoạch/mục tiêu ghi nguyên văn trong tài liệu (VD: '12.500', '15%'). Trả về null nếu tài liệu không đề cập hoặc bị mờ."
    )
    previous_year_value: Optional[str] = Field(
        None,
        description="Con số thực hiện năm trước ghi nguyên văn để so sánh (nếu có). Trả về null nếu không có hoặc bị mờ."
    )
    unit: Optional[str] = Field(
        None,
        description="Đơn vị tính nguyên văn được ghi trong bảng (VD: 'tỷ đồng', 'triệu VND', '%', 'đồng/cổ phiếu'). Trả về null nếu không rõ."
    )


class GovernanceResolutionItem(BaseModel):
    """Nội dung từng điều khoản hoặc quyết nghị của ĐHĐCĐ / HĐQT."""
    item_number: str = Field(
        description="Số hiệu điều khoản hoặc mục (VD: 'Điều 1', 'Nội dung 2', 'Nghị quyết 171/2024/NQ-HĐQT')."
    )
    title: str = Field(
        description="Tiêu đề tóm tắt của quyết nghị (VD: 'Thay đổi địa điểm Chi nhánh Cần Thơ', 'Phê duyệt phương án phát hành trái phiếu')."
    )
    approved_content: str = Field(
        description="Nội dung quyết nghị chính được thông qua, trích xuất trung thực từ văn bản."
    )
    approval_rate_pct: Optional[float] = Field(
        None,
        description="Tỷ lệ biểu quyết tán thành tính theo phần trăm (VD: 99.85). Trả về null nếu không tìm thấy số liệu biểu quyết trong tài liệu."
    )


class ScannedDocumentExtractionSchema(BaseModel):
    """Schema chuẩn tổng thể cho tài liệu scan ngân hàng phục vụ tầng Silver/Gold Lakehouse."""
    document_title: str = Field(
        description="Tiêu đề chính xác của văn bản (VD: 'NGHỊ QUYẾT ĐẠI HỘI ĐỒNG CỔ ĐÔNG THƯỜNG NIÊN', 'CÔNG BỐ THÔNG TIN BẤT THƯỜNG')."
    )
    issuing_bank_name: str = Field(
        description="Tên đầy đủ của ngân hàng ban hành văn bản (VD: 'Ngân hàng TMCP Việt Nam Thương Tín', 'Vietbank')."
    )
    resolution_number: Optional[str] = Field(
        None,
        description="Số hiệu văn bản pháp lý chính (VD: '2717/2024/CV-VB', '171/2024/NQ-HĐQT'). Trả về null nếu không đọc rõ."
    )
    resolution_date: Optional[str] = Field(
        None,
        description="Ngày ban hành văn bản theo định dạng ISO YYYY-MM-DD (VD: '2024-08-18'). Trả về null nếu không xác định được ngày."
    )
    financial_targets: List[FinancialTargetRow] = Field(
        default_factory=list,
        description="Danh sách toàn bộ các chỉ tiêu tài chính, mục tiêu lợi nhuận, nợ xấu, cổ tức được biểu quyết thông qua trong tài liệu."
    )
    governance_items: List[GovernanceResolutionItem] = Field(
        default_factory=list,
        description="Danh sách các quyết nghị quan trọng (thay đổi mạng lưới, nhân sự, tăng vốn, sửa đổi điều lệ, chọn đơn vị kiểm toán)."
    )
    tables_markdown: List[str] = Field(
        default_factory=list,
        description="Tất cả các bảng biểu quan trọng trong tài liệu được tái tạo nguyên vẹn thành định dạng bảng Markdown (| Cột 1 | Cột 2 |)."
    )
    full_cleaned_text: str = Field(
        description="Bản tổng hợp phân tích điều hành và tóm lược các điều khoản chính (Executive Synthesis & Key Clauses Summary), cô đọng các quyết nghị và chỉ tiêu kinh tế mà không sao chép máy móc nguyên văn từng câu chữ."
    )
    audit_flag: Literal["VERIFIED_CLEAR", "FLAGGED_HUMAN_REVIEW"] = Field(
        description=(
            "Cờ đánh dấu kiểm toán chất lượng dữ liệu: "
            "'VERIFIED_CLEAR' nếu toàn bộ văn bản và số liệu trên các trang scan đều rõ nét 100%, không có nghi vấn; "
            "'FLAGGED_HUMAN_REVIEW' nếu có bất kỳ chữ mờ, nhòe, rách, bị con dấu đỏ đè hoặc số liệu nghi vấn cần con người hậu kiểm."
        )
    )
    audit_notes: Optional[str] = Field(
        None,
        description="Tóm tắt ngắn gọn lý do gắn cờ (nếu audit_flag = 'FLAGGED_HUMAN_REVIEW') hoặc ghi 'Dữ liệu đạt chuẩn kiểm toán 100%'."
    )
    unclear_or_blurred_sections: List[str] = Field(
        default_factory=list,
        description="BẮT BUỘC: Danh sách các dòng/vùng bị mờ nhòe, rách hoặc bị con dấu che khuất không đọc rõ 100%. Ghi rõ vị trí (VD: 'Trang 2: Số liệu dòng chi phí hoạt động bị nhòe mực')."
    )


# ==============================================================================
# 2. System Instructions Chống Ảo Giác (Anti-Hallucination Guardrail)
# ==============================================================================

ANTI_HALLUCINATION_SYSTEM_INSTRUCTION = """
BẠN LÀ MỘT KỸ SƯ DATA LAKEHOUSE VÀ CHUYÊN GIA KIỂM TOÁN TÀI LIỆU NGÂN HÀNG HÀNG ĐẦU.
NHIỆM VỤ CỦA BẠN LÀ BÓC TÁCH CHÍNH XÁC 100% CÁC TRANG SCAN TÀI LIỆU PHÁP LÝ (NGHỊ QUYẾT ĐHĐCĐ, NGHỊ QUYẾT HĐQT) CỦA CÁC NGÂN HÀNG VIỆT NAM.

CÁC NGUYÊN TẮC THÉP BẢO VỆ CHỐNG ẢO GIÁC & TUÂN THỦ AN TOÀN (ANTI-HALLUCINATION & RECITATION AVOIDANCE):
1. BẢO TOÀN DỮ LIỆU ĐỊNH LƯỢNG (QUANTITATIVE INTEGRITY):
   - Mọi con số (lợi nhuận, tài sản, tỷ lệ cổ tức, tỷ lệ biểu quyết) PHẢI LÀ CON SỐ XUẤT HIỆN THỰC TẾ TRÊN TÀI LIỆU SCAN.
   - TUYỆT ĐỐI KHÔNG làm tròn số, KHÔNG tự ý suy diễn, KHÔNG tự tính toán toán học.
2. XỬ LÝ CHỮ MỜ HOẶC BỊ CON DẤU CHE (UNCLEAR / BLURRED HANDLING):
   - Nếu bất kỳ con số hoặc câu chữ nào bị mờ, nhoè, rách mép, hoặc bị con dấu đỏ đè lên mà không thể đọc chắc chắn 100%:
     -> BẮT BUỘC gán giá trị là null cho trường đó.
     -> Thêm một mục mô tả vào mảng 'unclear_or_blurred_sections'.
   - TUYỆT ĐỐI CẤM đoán mò con số dựa trên suy luận logic cá nhân.
3. TÁI TẠO BẢNG BIỂU CỐT LÕI (CORE TABLES EXTRACTION):
   - Trích xuất bảng số liệu chỉ tiêu tài chính quan trọng dưới định dạng Markdown Table súc tích.
   - Số âm trong ngoặc đơn (VD: `(1.250)`) phải được giữ nguyên vẹn dấu ngoặc.
4. GẮN CỜ KIỂM TOÁN TƯỜNG MINH (AUDIT FLAGGING):
   - Nếu mảng 'unclear_or_blurred_sections' có bất kỳ phần tử nào, hoặc có con số bị gán null do mờ: BẮT BUỘC gán audit_flag = 'FLAGGED_HUMAN_REVIEW' và tóm tắt lý do vào 'audit_notes'.
   - Chỉ khi toàn bộ tài liệu rõ nét 100% không tì vết mới được gán audit_flag = 'VERIFIED_CLEAR' kèm audit_notes = 'Dữ liệu đạt chuẩn kiểm toán 100%'.
5. NGUYÊN TẮC TỔNG THUẬT ĐIỀU HÀNH & CHỐNG LẶP NGUYÊN VĂN (EXECUTIVE SYNTHESIS & ANTI-RECITATION):
   - Đối với các trường văn bản tự sự ('governance_items' và 'full_cleaned_text'): Diễn đạt và tổng thuật bản chất các quyết nghị/điều khoản chính bằng văn phong phân tích điều hành tài chính của chuyên gia kiểm toán.
   - TUYỆT ĐỐI KHÔNG sao chép nguyên văn từng đoạn văn bản hành chính dài từ tài liệu gốc nhằm tuân thủ quy định kiểm duyệt recitation của hệ thống AI.
"""


# ==============================================================================
# 3. GeminiKeyPool (Quản lý và xoay vòng 4 API Key với Circuit Breaker)
# ==============================================================================

class GeminiKeyPool:
    """Bộ xoay vòng API Keys theo cơ chế Round-robin + Circuit Breaker khi bị Rate Limit."""

    def __init__(self, keys: Optional[List[str]] = None):
        if keys:
            self.keys = [k.strip() for k in keys if k.strip()]
        else:
            self.keys = self._load_keys_from_env()

        if not self.keys:
            raise ValueError("Không tìm thấy bất kỳ GEMINI_API_KEY nào trong môi trường hoặc .env!")

        self._index = 0
        self._cooldowns: Dict[str, float] = {}  # key -> timestamp hết hạn cooldown
        logger.info("Đã khởi tạo GeminiKeyPool với %d API Keys độc lập.", len(self.keys))

    @staticmethod
    def _load_keys_from_env() -> List[str]:
        keys = []
        # Đọc trực tiếp file .env để đảm bảo nạp đủ cả 4 keys
        env_path = Path("f:/DA2/da2-banking-lakehouse/.env")
        if env_path.exists():
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("GEMINI_API_KEY") and "=" in line:
                        v = line.split("=", 1)[1].strip()
                        if v and v not in keys:
                            keys.append(v)

        # Fallback từ os.environ
        for i in range(1, 21):
            env_var = "GEMINI_API_KEY" if i == 1 else f"GEMINI_API_KEY_{i}"
            val = os.environ.get(env_var)
            if val and val.strip() and val.strip() not in keys:
                keys.append(val.strip())

        return keys

    def get_next_key(self) -> str:
        """Lấy key tiếp theo theo vòng tròn (Round-Robin), tự động bỏ qua key đang bị cooldown."""
        now = time.time()
        for _ in range(len(self.keys)):
            key = self.keys[self._index % len(self.keys)]
            self._index += 1

            if key in self._cooldowns:
                if now < self._cooldowns[key]:
                    continue  # Vẫn còn trong thời gian phạt cooldown, bỏ qua
                else:
                    del self._cooldowns[key]  # Đã hết hạn cooldown, kích hoạt lại

            return key

        # Nếu tất cả các key đều đang bị cooldown, chờ key có thời gian ngắn nhất
        min_key = min(self._cooldowns, key=self._cooldowns.get)
        wait_sec = max(1.0, self._cooldowns[min_key] - now)
        logger.warning("Toàn bộ %d API Keys đều đang bị giới hạn tốc độ! Chờ %.1fs...", len(self.keys), wait_sec)
        time.sleep(wait_sec)
        del self._cooldowns[min_key]
        return min_key

    def mark_rate_limited(self, key: str, cooldown_seconds: int = 60):
        """Đưa key vào trạng thái nghỉ phạt (Circuit Breaker Cooldown) khi Google báo lỗi 429 hoặc 503."""
        masked = f"{key[:6]}...{key[-4:]}"
        logger.warning("Đưa Key %s vào trạng thái nghỉ trong %ds do chạm giới hạn Google.", masked, cooldown_seconds)
        self._cooldowns[key] = time.time() + cooldown_seconds

    @classmethod
    def create_split_pools(cls, num_workers: int = 2) -> List["GeminiKeyPool"]:
        """Tách toàn bộ 10 API Keys thành các pool độc lập theo từng Account để chạy song song an toàn."""
        all_keys = cls._load_keys_from_env()
        if not all_keys:
            raise ValueError("Không tìm thấy GEMINI_API_KEY nào trong môi trường hoặc .env!")

        if num_workers <= 1 or len(all_keys) <= 1:
            return [cls(keys=all_keys)]

        # Phân bổ đều keys cho từng worker (VD: 10 keys / 2 workers -> 5 keys/worker)
        chunk_size = (len(all_keys) + num_workers - 1) // num_workers
        pools = []
        for i in range(num_workers):
            subset = all_keys[i * chunk_size : (i + 1) * chunk_size]
            if subset:
                pools.append(cls(keys=subset))
        return pools


# ==============================================================================
# 4. GeminiVisionExtractor Engine (Chuẩn Files API Streaming + Interactions API)
# ==============================================================================

DEFAULT_MODEL_CASCADE = [
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
]

class GeminiVisionExtractor:
    """Bộ máy bóc tách tài liệu scan ngân hàng thông qua Google Gemini Vision Interactions API."""

    def __init__(
        self,
        api_keys: Optional[List[str]] = None,
        key_pool: Optional[GeminiKeyPool] = None,
        model_name: str = "gemini-3.8-flash",
        model_cascade: Optional[List[str]] = None,
        backoff_503_base: float = 30.0,
        request_timeout_sec: float = 180.0
    ):
        if key_pool is not None:
            self.key_pool = key_pool
        else:
            self.key_pool = GeminiKeyPool(keys=api_keys)
        self.model_name = model_name
        ALLOWED_MODELS = {"gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"}
        if model_cascade is not None:
            self.model_cascade = [m for m in model_cascade if m in ALLOWED_MODELS]
        elif model_name:
            remaining = [m for m in DEFAULT_MODEL_CASCADE if m != model_name and m in ALLOWED_MODELS]
            self.model_cascade = [model_name] + remaining if model_name in ALLOWED_MODELS else list(DEFAULT_MODEL_CASCADE)
        else:
            self.model_cascade = list(DEFAULT_MODEL_CASCADE)

        # Cưỡng chế nguyên tắc thép: Tuyệt đối không sử dụng mô hình cũ hơn 3.5
        self.model_cascade = [m for m in self.model_cascade if m in ALLOWED_MODELS]
        if not self.model_cascade:
            self.model_cascade = list(DEFAULT_MODEL_CASCADE)
        self.backoff_503_base = backoff_503_base
        self.request_timeout_sec = request_timeout_sec

    def extract_scanned_pdf(
        self,
        pdf_path: str,
        max_retries: int = 4,
        backoff_503_base: Optional[float] = None
    ) -> ScannedDocumentExtractionSchema:
        """Bóc tách toàn văn tài liệu scan PDF sử dụng Files API và Structured Outputs.

        Quy trình chuẩn:
        1. Upload file qua Google Files API (Resumable Streaming, né 100% nghẽn Base64).
        2. Chờ file chuyển sang trạng thái ACTIVE.
        3. Gửi URI tài liệu vào Interactions API với model 'gemini-3.6-flash'.
        4. Tự động xóa file tạm trên Google Cloud trong khối finally: để tránh rò rỉ dung lượng.
        """
        path_obj = Path(pdf_path)
        if not path_obj.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp PDF tại: {pdf_path}")

        file_size_mb = path_obj.stat().st_size / (1024 * 1024)
        logger.info("Bắt đầu xử lý PDF scan: %s (Dung lượng: %.2f MB)", path_obj.name, file_size_mb)

        prompt_text = (
            f"{ANTI_HALLUCINATION_SYSTEM_INSTRUCTION}\n\n"
            f"Tài liệu đính kèm là văn bản pháp lý scan của một ngân hàng Việt Nam: '{path_obj.name}'.\n"
            "Đây là tài liệu công bố thông tin đại chúng chính thức của tổ chức tín dụng niêm yết theo quy định của "
            "Ủy ban Chứng khoán Nhà nước và Ngân hàng Nhà nước Việt Nam. Việc phân tích phục vụ mục đích trích xuất "
            "dữ liệu tài chính pháp quy cho Data Lakehouse.\n"
            "Hãy đọc và phân tích kỹ lưỡng các trang tài liệu từ đầu đến cuối.\n"
            "Bóc tách đầy đủ các chỉ tiêu kinh tế, quyết nghị, bảng biểu và nội dung cốt lõi của tài liệu.\n"
            "LƯU Ý BẮT BUỘC ĐỂ TRÁNH LỖI BẢN QUYỀN (ANTI-RECITATION): Trình bày trường 'full_cleaned_text' và 'governance_items' "
            "dưới dạng tổng thuật phân tích điều hành (Executive Summary & Synthesis) bằng lời diễn giải súc tích của bạn, "
            "tuyệt đối không chép nguyên văn khối văn bản dài để tránh bị bộ lọc recitation chặn.\n"
            "Mọi con số, chỉ tiêu tài chính định lượng trong 'financial_targets' phải giữ chính xác 100% như trong tài liệu."
        )

        response_format_config = ScannedDocumentExtractionSchema.model_json_schema()

        last_error = None
        base_503 = backoff_503_base if backoff_503_base is not None else self.backoff_503_base
        consecutive_503 = 0

        for attempt in range(1, max_retries + 1):
            current_key = self.key_pool.get_next_key()
            masked_key = f"{current_key[:6]}...{current_key[-4:]}"

            uploaded_file = None
            try:
                from google import genai
                from google.genai import types

                http_opts = types.HttpOptions(
                    timeout=int(self.request_timeout_sec * 1000),
                    client_args={
                        "timeout": httpx.Timeout(
                            timeout=self.request_timeout_sec,
                            connect=30.0,
                            read=self.request_timeout_sec,
                            write=30.0,
                            pool=30.0
                        )
                    }
                )
                client = genai.Client(api_key=current_key, http_options=http_opts)

                # BƯỚC 1: Upload file qua Google Files API (Resumable streaming, cực nhanh)
                t_up = time.time()
                uploaded_file = client.files.upload(file=str(path_obj))
                logger.info("Upload hoàn tất trong %.2fs. URI: %s (Trạng thái: %s)",
                            time.time() - t_up, uploaded_file.name, uploaded_file.state)

                # BƯỚC 2: Kiểm tra trạng thái ACTIVE (Polling tối đa 60s cho tệp scan dày)
                poll_count = 0
                max_polls = 60
                while uploaded_file.state.name == "PROCESSING" and poll_count < max_polls:
                    time.sleep(1)
                    poll_count += 1
                    uploaded_file = client.files.get(name=uploaded_file.name)

                if uploaded_file.state.name == "FAILED":
                    raise RuntimeError(f"Google Files API xử lý tệp thất bại: {uploaded_file.name} (State: FAILED)")

                if uploaded_file.state.name != "ACTIVE":
                    raise TimeoutError(f"Tệp {uploaded_file.name} chưa sẵn sàng (trạng thái: {uploaded_file.state.name}) sau {max_polls}s chờ đợi.")

                # BƯỚC 3: Bóc tách qua Phân tầng mô hình (Tiered Model Cascade: 3.8 -> 3.7 -> 3.6 -> 3.5)
                input_payload = [
                    {
                        "type": "document",
                        "uri": uploaded_file.uri,
                        "mime_type": "application/pdf"
                    },
                    {
                        "type": "text",
                        "text": prompt_text
                    }
                ]

                active_cascade = list(self.model_cascade)
                success_result = None

                for cascade_idx, model_candidate in enumerate(active_cascade):
                    logger.info("[Lượt %d/%d - Tầng %d/%d] Sử dụng Key %s gọi model '%s'...",
                                attempt, max_retries, cascade_idx + 1, len(active_cascade), masked_key, model_candidate)

                    t0 = time.time()
                    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
                    try:
                        try:
                            future = executor.submit(
                                client.interactions.create,
                                model=model_candidate,
                                input=input_payload,
                                response_format=response_format_config,
                                timeout=self.request_timeout_sec
                            )
                            try:
                                interaction = future.result(timeout=self.request_timeout_sec + 10.0)
                            except concurrent.futures.TimeoutError:
                                raise TimeoutError(f"Interactions API ({model_candidate}) bị nghẽn socket/quá hạn {self.request_timeout_sec}s không phản hồi.")
                        finally:
                            executor.shutdown(wait=False, cancel_futures=True)

                        dt = time.time() - t0
                        output_raw = interaction.output_text
                        if not output_raw:
                            raise ValueError(f"Gemini ({model_candidate}) trả về kết quả rỗng (output_text is empty).")

                        # Parse JSON và validate bằng Pydantic Schema
                        parsed_json = json.loads(output_raw)
                        success_result = ScannedDocumentExtractionSchema.model_validate(parsed_json)
                        logger.info("Gemini (%s) bóc tách thành công trong %.2f giây!", model_candidate, dt)
                        break
                    except Exception as model_err:
                        m_err_str = str(model_err)
                        logger.warning("[Lượt %d - Tầng %d/%d] Model '%s' lỗi (%s).",
                                       attempt, cascade_idx + 1, len(active_cascade), model_candidate, m_err_str[:120])
                        if cascade_idx + 1 < len(active_cascade):
                            next_m = active_cascade[cascade_idx + 1]
                            logger.info("=> Chuyển tầng cascade tiếp theo: '%s' -> '%s'...", model_candidate, next_m)
                            time.sleep(1.0)
                            continue
                        else:
                            raise model_err

                if success_result is not None:
                    return success_result

            except Exception as exc:
                err_str = str(exc)
                logger.warning("[Lượt %d] Lỗi khi xử lý qua Gemini: %s", attempt, err_str)
                last_error = exc

                # Xử lý phạt cooldown nếu gặp lỗi hạn ngạch hoặc máy chủ quá tải
                is_503 = "503" in err_str or "UNAVAILABLE" in err_str or "high demand" in err_str.lower()
                is_429 = "429" in err_str or "RESOURCE_EXHAUSTED" in err_str

                if is_503:
                    consecutive_503 += 1
                    # Cooldown cho key hiện tại (gấp đôi base backoff)
                    self.key_pool.mark_rate_limited(current_key, cooldown_seconds=int(base_503 * 2))
                    # Giãn cách toàn cụm (Cluster Backoff): Ngủ theo chuỗi số mũ (tối đa 180s)
                    sleep_sec = min(180.0, base_503 * (1.5 ** (consecutive_503 - 1)))
                    logger.warning(
                        "[Lượt %d] Cụm máy chủ Google đang quá tải (503 High Demand). "
                        "Kích hoạt Cluster Backoff: Ngủ %.1fs trước lượt thử tiếp theo...",
                        attempt, sleep_sec
                    )
                    time.sleep(sleep_sec)
                elif is_429:
                    self.key_pool.mark_rate_limited(current_key, cooldown_seconds=60)
                    time.sleep(2)
                else:
                    time.sleep(2)

            finally:
                # BƯỚC 4: Luôn dọn dẹp file tạm trên Google Cloud để bảo mật và chống Storage Leak
                if uploaded_file is not None:
                    try:
                        client.files.delete(name=uploaded_file.name)
                        logger.info("Đã xóa tệp tạm an toàn trên Google Cloud: %s", uploaded_file.name)
                    except Exception as clean_err:
                        logger.warning("Không thể xóa file tạm (%s): %s", uploaded_file.name, clean_err)

        raise RuntimeError(f"Bóc tách tệp {path_obj.name} thất bại sau {max_retries} lần thử: {last_error}")
