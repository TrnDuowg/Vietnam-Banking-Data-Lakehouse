"""Financial Statements, Filings & Corporate Governance Domain Router."""

import io
import pandas as pd
from typing import List
from fastapi import APIRouter, Request, Path, Query, HTTPException
from fastapi.responses import StreamingResponse

from src.serving.schemas import (
    FinancialRatioItem,
    FinancialRatiosHistoryResponse,
    FinancialFilingItem,
    FinancialFilingsResponse,
    BankAuditLineageResponse,
    FinancialStatementRowItem,
    FinancialStatementsPivotResponse,
    ValuationBandResponse,
    IncomeBreakdownResponse,
    DividendRankingItem,
    DividendRankingResponse,
    BankDividendHistoryItem,
    BankDividendHistoryResponse,
)
from src.serving.components.data_loader import (
    load_quarterly_ratios_history,
    load_bank_filings,
    load_bank_audit_lineage,
    load_financial_statements_pivot,
    load_valuation_band_data,
    load_income_breakdown,
    load_dividend_ranking,
    load_bank_dividend_history,
    ALL_BANK_SYMBOLS,
)
from src.serving.routers.dependencies import RATE_LIMIT_EXPORT, VALID_TICKER_REGEX, limiter

router = APIRouter(tags=["Financials"])


def _ensure_valid_symbol(symbol: str) -> str:
    clean = symbol.strip().upper()
    if not VALID_TICKER_REGEX.match(clean):
        raise HTTPException(status_code=400, detail="Mã cổ phiếu ngân hàng không hợp lệ")
    return clean


@router.get("/api/financials/{symbol}/ratios", response_model=FinancialRatiosHistoryResponse)
@router.get("/api/financials/ratios-history/{symbol}", response_model=FinancialRatiosHistoryResponse)
def get_financial_ratios(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng"),
    period_type: str = Query("QUARTERLY", pattern="^(QUARTERLY|YEARLY)$", description="Kỳ báo cáo: QUARTERLY (Quý Q1..Q4) hoặc YEARLY (Năm FY)"),
):
    """Lấy chuỗi tỷ số tài chính 19 năm Point-in-Time kèm đầy đủ chỉ số CAMELS từ Gold Lakehouse."""
    clean_sym = _ensure_valid_symbol(symbol)
    df = load_quarterly_ratios_history(clean_sym, period_type=period_type)
    if df.empty:
        return FinancialRatiosHistoryResponse(symbol=clean_sym, count=0, ratios=[])

    ratios = []
    for _, r in df.iterrows():
        ratios.append(FinancialRatioItem(
            symbol=clean_sym,
            year=int(r["year"]),
            quarter=int(r["quarter"]),
            period_str=str(r.get("period_str", f"Q{r['quarter']}/{r['year']}")),
            equity=float(r["equity"]) if pd.notna(r.get("equity")) else None,
            total_assets=float(r["total_assets"]) if pd.notna(r.get("total_assets")) else None,
            customer_deposits=float(r["customer_deposits"]) if pd.notna(r.get("customer_deposits")) else None,
            customer_loans=float(r["customer_loans"]) if pd.notna(r.get("customer_loans")) else None,
            net_profit=float(r["net_profit"]) if pd.notna(r.get("net_profit")) else None,
            net_interest_income=float(r["net_interest_income"]) if pd.notna(r.get("net_interest_income")) else None,
            roe=round(float(r["roe"]), 2) if pd.notna(r.get("roe")) else None,
            roa=round(float(r["roa"]), 2) if pd.notna(r.get("roa")) else None,
            nim=round(float(r["nim"]), 2) if pd.notna(r.get("nim")) else None,
            ldr=round(float(r["ldr"]), 2) if pd.notna(r.get("ldr")) else None,
            equity_ratio=round(float(r["equity_ratio"]), 2) if pd.notna(r.get("equity_ratio")) else None,
            cir=round(float(r["cir"]), 2) if pd.notna(r.get("cir")) else None,
            provision_to_loans=round(float(r["provision_to_loans"]), 2) if pd.notna(r.get("provision_to_loans")) else None,
            pb=round(float(r["pb"]), 2) if pd.notna(r.get("pb")) else None,
            pe=round(float(r["pe"]), 2) if pd.notna(r.get("pe")) else None,
            eps=round(float(r["eps"]), 1) if pd.notna(r.get("eps")) else None,
            bvps=round(float(r["bvps"]), 1) if pd.notna(r.get("bvps")) else None,
            casa=round(float(r["casa"]), 2) if pd.notna(r.get("casa")) else None,
            npl=round(float(r["npl"]), 2) if pd.notna(r.get("npl")) else None,
            llr=round(float(r["llr"]), 1) if pd.notna(r.get("llr")) else None,
            car=round(float(r["car"]), 2) if pd.notna(r.get("car")) else None,
            is_car_carried_forward=bool(r["is_car_carried_forward"]) if pd.notna(r.get("is_car_carried_forward")) else False,
            is_npl_carried_forward=bool(r["is_npl_carried_forward"]) if pd.notna(r.get("is_npl_carried_forward")) else False,
            confidence_score=round(float(r["confidence_score"]), 2) if pd.notna(r.get("confidence_score")) else None,
            confidence_badge=str(r["confidence_badge"]) if pd.notna(r.get("confidence_badge")) else None,
            publish_date=str(r["publish_date"]) if pd.notna(r.get("publish_date")) else None,
        ))

    return FinancialRatiosHistoryResponse(symbol=clean_sym, count=len(ratios), ratios=ratios)


@router.get("/api/financials/{symbol}/filings", response_model=FinancialFilingsResponse)
@router.get("/api/financials/filings/{symbol}", response_model=FinancialFilingsResponse)
@router.get("/api/filings/{symbol}", response_model=FinancialFilingsResponse)
def get_bank_filings(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng"),
    limit: int = Query(20, ge=1, le=50, description="Số lượng tệp PDF trả về"),
    offset: int = Query(0, ge=0, le=500, description="Vị trí bắt đầu phân trang"),
):
    """Lấy danh mục tệp gốc PDF BCTC và ý kiến kiểm toán độc lập VSA từ Lakehouse."""
    clean_sym = _ensure_valid_symbol(symbol)
    rows = load_bank_filings(clean_sym, limit=limit, offset=offset)
    filings = [FinancialFilingItem(**r) for r in rows]
    return FinancialFilingsResponse(
        symbol=clean_sym,
        count=len(filings),
        filings=filings,
    )


@router.get("/api/filings/{symbol}/audit-lineage", response_model=BankAuditLineageResponse)
@router.get("/api/financials/{symbol}/audit-lineage", response_model=BankAuditLineageResponse)
def get_bank_audit_lineage(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB)"),
):
    """Truy xuất toàn bộ hồ sơ vết kiểm toán BCTC & OCR của ngân hàng."""
    clean_sym = _ensure_valid_symbol(symbol)
    return load_bank_audit_lineage(clean_sym)


@router.get("/api/financials/{symbol}/statements", response_model=FinancialStatementsPivotResponse)
def get_financial_statements(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB)"),
    report_type: str = Query("BS", pattern="^(BS|IS|CF|CDTS|KQKD|LCTT)$", description="Loại báo cáo: BS (CĐKT), IS (KQKD) hoặc CF (LCTT)"),
    period_type: str = Query("YEARLY", pattern="^(YEARLY|QUARTERLY)$", description="Kỳ báo cáo: YEARLY (Năm) hoặc QUARTERLY (Quý)"),
    limit_periods: int = Query(8, ge=1, le=20, description="Số kỳ gần nhất cần lấy"),
):
    """Lấy bảng Pivot BCTC đa kỳ chi tiết từ DuckDB Lakehouse phục vụ FinancialStatementsPage."""
    clean_sym = _ensure_valid_symbol(symbol)
    df_pivot = load_financial_statements_pivot(
        symbol=clean_sym,
        report_type=report_type.strip().upper(),
        period_type=period_type.strip().upper(),
        limit_periods=limit_periods,
    )
    if df_pivot.empty:
        return FinancialStatementsPivotResponse(
            symbol=clean_sym,
            report_type=report_type,
            period_type=period_type,
            periods=[],
            rows=[],
        )

    periods = [c for c in df_pivot.columns if c not in ["item_code", "item_name", "hierarchy_level", "display_order"]]
    rows = []
    for _, r in df_pivot.iterrows():
        row_values = {}
        for p in periods:
            val = r.get(p)
            row_values[p] = float(val) if pd.notna(val) else None

        h_level = int(r.get("hierarchy_level", 2)) if pd.notna(r.get("hierarchy_level")) else 2
        d_order = int(r.get("display_order", 9999)) if pd.notna(r.get("display_order")) else None
        name_str = str(r["item_name"])
        is_summary = (h_level == 1) or any(k in name_str.upper() for k in ["TỔNG", "LỢI NHUẬN", "VỐN CHỦ SỞ HỮU"])

        rows.append(FinancialStatementRowItem(
            item_code=str(r["item_code"]),
            item_name=name_str,
            values=row_values,
            hierarchy_level=h_level,
            is_summary=is_summary,
            display_order=d_order,
        ))

    return FinancialStatementsPivotResponse(
        symbol=clean_sym,
        report_type=report_type,
        period_type=period_type,
        periods=periods,
        rows=rows,
    )


@router.get("/api/financials/{symbol}/valuation-band", response_model=ValuationBandResponse)
def get_valuation_band(
    request: Request,
    symbol: str = Path(..., description="Mã cổ phiếu ngân hàng (ví dụ: TCB, VCB)"),
):
    """Lấy chuỗi dải định giá Valuation Band (P/B lịch sử +-1sigma, +-2sigma) phục vụ SymbolAnalysisPage."""
    clean_sym = symbol.strip().upper()
    if not VALID_TICKER_REGEX.match(clean_sym):
        raise HTTPException(status_code=400, detail="Mã cổ phiếu không hợp lệ")
    data = load_valuation_band_data(clean_sym)
    if not data:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy dữ liệu Valuation Band cho {clean_sym}")
    return ValuationBandResponse(**data)


@router.get("/api/financials/{symbol}/income-breakdown", response_model=IncomeBreakdownResponse)
def get_income_breakdown(
    request: Request,
    symbol: str = Path(..., description="Mã cổ phiếu ngân hàng (ví dụ: TCB)"),
):
    """Lấy chuỗi cơ cấu thu nhập, chi phí và tăng trưởng phục vụ Combo Chart và 100% Stacked Bar."""
    clean_sym = symbol.strip().upper()
    if not VALID_TICKER_REGEX.match(clean_sym):
        raise HTTPException(status_code=400, detail="Mã cổ phiếu không hợp lệ")
    items = load_income_breakdown(clean_sym)
    return IncomeBreakdownResponse(symbol=clean_sym, data=items)


@router.get("/api/v1/dividends/ranking", response_model=DividendRankingResponse)
@router.get("/api/dividends/ranking", response_model=DividendRankingResponse)
def get_dividend_ranking(request: Request):
    """Lấy bảng xếp hạng tỷ lệ cổ tức tiền mặt & cổ phiếu mới nhất toàn ngành ngân hàng."""
    ranking_data = load_dividend_ranking()
    items = [DividendRankingItem(**r) for r in ranking_data]
    return DividendRankingResponse(
        count=len(items),
        ranking=items,
    )


@router.get("/api/v1/dividends/{symbol}", response_model=BankDividendHistoryResponse)
@router.get("/api/dividends/{symbol}", response_model=BankDividendHistoryResponse)
def get_bank_dividend_history(
    request: Request,
    symbol: str = Path(..., description="Mã cổ phiếu ngân hàng (3 ký tự)"),
):
    """Lấy chuỗi lịch sử chi trả cổ tức tiền mặt & cổ phiếu qua các niên độ của ngân hàng."""
    clean_sym = symbol.strip().upper()
    if clean_sym not in ALL_BANK_SYMBOLS:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy mã ngân hàng {clean_sym}")

    history_data = load_bank_dividend_history(clean_sym)
    items = [BankDividendHistoryItem(**r) for r in history_data]
    return BankDividendHistoryResponse(
        symbol=clean_sym,
        count=len(items),
        history=items,
    )


@router.get("/api/financials/{symbol}/export.xlsx")
@limiter.limit(RATE_LIMIT_EXPORT)
def export_financials_xlsx(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB)"),
    period_type: str = Query("QUARTERLY", pattern="^(YEARLY|QUARTERLY)$"),
    limit_periods: int = Query(12, ge=1, le=20),
):
    """Xuất bộ BCTC & Tỷ số CAMELS đa sheet ra tệp Excel (.xlsx) chuẩn định dạng."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    clean_sym = _ensure_valid_symbol(symbol)
    wb = openpyxl.Workbook()
    # Remove default sheet
    wb.remove(wb.active)

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(name="IBM Plex Sans", size=10, bold=True, color="FFFFFF")
    summary_font = Font(name="IBM Plex Sans", size=10, bold=True)
    body_font = Font(name="IBM Plex Sans", size=10)

    def _style_sheet(ws, num_cols: int):
        ws.freeze_panes = "B2"
        for col_idx in range(1, num_cols + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center" if col_idx > 1 else "left", vertical="center")
        ws.column_dimensions["A"].width = 48
        for col_idx in range(2, num_cols + 1):
            col_letter = openpyxl.utils.get_column_letter(col_idx)
            ws.column_dimensions[col_letter].width = 16

    # Sheet 1: Ty_So_CAMELS
    df_ratios = load_quarterly_ratios_history(clean_sym, period_type=period_type)
    ws_camels = wb.create_sheet(title="Ty_So_CAMELS")
    if not df_ratios.empty:
        cols_keep = [
            ("period_str", "Kỳ"),
            ("roe", "ROE (%)"),
            ("roa", "ROA (%)"),
            ("nim", "NIM (%)"),
            ("ldr", "LDR (%)"),
            ("cir", "CIR (%)"),
            ("casa", "CASA (%)"),
            ("npl", "NPL (%)"),
            ("llr", "LLR (%)"),
            ("car", "CAR (%)"),
            ("pb", "P/B (x)"),
            ("pe", "P/E (x)"),
            ("total_assets", "Tổng tài sản"),
            ("equity", "Vốn CSH"),
            ("net_profit", "LNST"),
        ]
        avail = [(k, lbl) for k, lbl in cols_keep if k in df_ratios.columns]
        ws_camels.append([lbl for _, lbl in avail])
        for _, r in df_ratios.head(limit_periods).iterrows():
            ws_camels.append([
                str(r[k]) if k == "period_str" else (round(float(r[k]), 2) if pd.notna(r[k]) else None)
                for k, _ in avail
            ])
        _style_sheet(ws_camels, len(avail))
        ws_camels.column_dimensions["A"].width = 14
    else:
        ws_camels.append(["Kỳ", "Chưa có dữ liệu"])

    # Sheets 2-4: BS, IS, CF
    for rtype, sname in [
        ("BS", "Can_Doi_Ke_Toan"),
        ("IS", "Ket_Qua_Kinh_Doanh"),
        ("CF", "Luu_Chuyen_Tien_Te"),
    ]:
        ws = wb.create_sheet(title=sname)
        df_p = load_financial_statements_pivot(
            symbol=clean_sym,
            report_type=rtype,
            period_type=period_type,
            limit_periods=limit_periods,
        )
        if df_p.empty:
            ws.append(["Chỉ tiêu", "Chưa có dữ liệu"])
            ws.column_dimensions["A"].width = 48
            continue
        periods = [c for c in df_p.columns if c not in ["item_code", "item_name", "hierarchy_level", "display_order"]]
        ws.append(["Chỉ tiêu (tỷ VND)"] + periods)
        for row_idx, (_, r) in enumerate(df_p.iterrows(), start=2):
            name_str = str(r["item_name"])
            if name_str and name_str[0] in ("=", "+", "-", "@", "\t", "\r"):
                name_str = "'" + name_str
            h_level = int(r.get("hierarchy_level", 2)) if pd.notna(r.get("hierarchy_level")) else 2
            vals = []
            for p in periods:
                v = r.get(p)
                if pd.notna(v):
                    vf = float(v)
                    # Convert VND -> Billion VND for readability when raw > 1e6
                    vals.append(round(vf / 1e9, 2) if abs(vf) > 1e6 else round(vf, 2))
                else:
                    vals.append(None)
            ws.append([name_str] + vals)
            is_sum = (h_level == 1) or any(k in name_str.upper() for k in ["TỔNG", "LỢI NHUẬN", "VỐN CHỦ SỞ HỮU"])
            for c_i in range(1, len(periods) + 2):
                cell = ws.cell(row=row_idx, column=c_i)
                cell.font = summary_font if is_sum else body_font
                if c_i > 1 and cell.value is not None:
                    cell.number_format = "#,##0.00"
        _style_sheet(ws, len(periods) + 1)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"{clean_sym}_BCTC_{period_type}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
