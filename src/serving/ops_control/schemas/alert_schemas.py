"""
src/serving/ops_control/schemas/alert_schemas.py
================================================
Pydantic V2 Schemas for Telegram Alerting Daemon and Emergency Notification Telemetry.
"""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class AlertTestRequest(BaseModel):
    job_name: str = Field("job_market_bars_daily", description="Tên tác vụ gặp sự cố")
    severity: str = Field("WARNING", description="Mức độ nghiêm trọng: CRITICAL, WARNING, INFO")
    error_code: str = Field("GATE_OUTLIER_REJECTION", description="Mã lỗi phân loại")
    quarantined_count: int = Field(15, ge=0, description="Số lượng bản ghi rơi vào Quarantine")
    message: str = Field(
        "Phát hiện 15 nến vượt ngưỡng biên độ trần sàn bất thường",
        description="Thông điệp chi tiết về sự cố",
    )


class AlertTestResponse(BaseModel):
    status: str = Field("SUCCESS", description="Trạng thái phân phối: SUCCESS, SIMULATED, THROTTLED")
    latency_ms: float = Field(..., description="Thời gian thực thi gửi tin nhắn (< 500ms)")
    recipient_chat_id: Optional[str] = None
    delivered_message: str
    is_simulated: bool = False
