"""Macroeconomic Domain Router for Banking Lakehouse Serving Engine."""

from datetime import datetime, timezone
import re
from typing import Optional
from fastapi import APIRouter, Request, Query, HTTPException, Depends

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _validate_iso_date_param(date_str: Optional[str], field_name: str = "date") -> Optional[str]:
    if not date_str:
        return None
    clean = date_str.strip()
    if not _ISO_DATE_RE.match(clean):
        raise HTTPException(
            status_code=422,
            detail=f"Tham số '{field_name}' phải đúng định dạng YYYY-MM-DD (nhận được: '{date_str}').",
        )
    return clean

from src.serving.schemas import (
    MacroIndicatorsResponse,
    MacroCacheInvalidationResponse,
    YieldCurveResponse,
    MacroKpisResponse,
)
from src.serving.components.data_loader import (
    load_macro_indicators,
    invalidate_macro_cache,
    load_yield_curve,
    load_macro_kpis,
)
from src.serving.routers.dependencies import verify_admin_key

router = APIRouter(tags=["Macro"])


@router.get("/api/macro/indicators", response_model=MacroIndicatorsResponse)
@router.get("/api/v1/macro/indicators", response_model=MacroIndicatorsResponse)
def get_macro_indicators(
    request: Request,
    start_date: Optional[str] = Query(None, description="Ngày bắt đầu (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Ngày kết thúc (YYYY-MM-DD)"),
    indicators: Optional[str] = Query(None, description="Danh sách chỉ tiêu phân cách bằng dấu phẩy (vd: vn10y,usd_vnd_central)"),
    limit: int = Query(252, ge=1, le=10000, description="Số phiên tối đa"),
):
    """Lấy chuỗi lịch sử chỉ tiêu vĩ mô từ bảng gold.fact_macro_daily."""
    clean_start = _validate_iso_date_param(start_date, "start_date")
    clean_end = _validate_iso_date_param(end_date, "end_date")
    try:
        data = load_macro_indicators(
            start_date=clean_start,
            end_date=clean_end,
            indicators=indicators,
            limit=limit,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    return MacroIndicatorsResponse(**data)


@router.post("/api/macro/cache/invalidate", response_model=MacroCacheInvalidationResponse)
@router.post("/api/v1/macro/cache/invalidate", response_model=MacroCacheInvalidationResponse)
def invalidate_macro_cache_endpoint(admin_key: str = Depends(verify_admin_key)):
    """Xóa chủ động bộ nhớ cache của các dịch vụ dữ liệu vĩ mô (phục vụ đồng bộ sau ETL, yêu cầu Admin API Key)."""
    invalidated_keys = invalidate_macro_cache()
    return MacroCacheInvalidationResponse(
        status="ok",
        invalidated_keys=invalidated_keys,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/api/macro/yield-curve", response_model=YieldCurveResponse)
@router.get("/api/v1/macro/yield-curve", response_model=YieldCurveResponse)
def get_yield_curve(
    request: Request,
    date: Optional[str] = Query(None, description="Ngày giao dịch (YYYY-MM-DD, mặc định phiên gần nhất)"),
):
    """Lấy cấu trúc đường cong lợi suất TPCP Việt Nam (1Y, 2Y, 3Y, 5Y, 10Y) và độ dốc Slope 10-2."""
    clean_date = _validate_iso_date_param(date, "date")
    data = load_yield_curve(as_of_date=clean_date)
    return YieldCurveResponse(**data)


@router.get("/api/macro/kpis", response_model=MacroKpisResponse)
@router.get("/api/v1/macro/kpis", response_model=MacroKpisResponse)
def get_macro_kpis(request: Request):
    """Lấy bộ 4 thẻ KPI vĩ mô cốt lõi từ bảng gold.fact_macro_daily."""
    data = load_macro_kpis()
    return MacroKpisResponse(**data)
