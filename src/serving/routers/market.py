"""Market, Technical and Quantitative Pricing Domain Router."""

import re
import numpy as np
import pandas as pd
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Request, Query, HTTPException, Path
from src.serving.routers.dependencies import RATE_LIMIT_HEAVY_QUERY, limiter

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _safe_float(val: Any, digits: Optional[int] = None) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(num):
        return None
    return round(num, digits) if digits is not None else num


from datetime import date as _dt_date


def _validate_iso_date(date_str: Optional[str], field_name: str = "start_date") -> str:
    if not date_str or not _ISO_DATE_RE.match(date_str.strip()):
        raise HTTPException(
            status_code=422,
            detail=f"Tham số '{field_name}' phải đúng định dạng YYYY-MM-DD (nhận được: '{date_str}').",
        )
    cleaned = date_str.strip()
    try:
        _dt_date.fromisoformat(cleaned)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"Tham số '{field_name}' không phải ngày hợp lệ: '{date_str}'.",
        )
    return cleaned

from src.serving.schemas import (
    SectorPulseResponse,
    BankLeaderboardItem,
    MoverItem,
    MoversResponse,
    HistoricalPerformanceResponse,
    TechnicalBarItem,
    TechnicalBarsResponse,
    KLineResponse,
    KLineBarItem,
    FactorICResponse,
    DailyICItem,
    BankProfileResponse,
    QuantFactorBreakdown,
    MarketBenchmarksResponse,
    RecentSessionsResponse,
    DrawdownResponse,
    CorrelationMatrixResponse,
    BankCamelsResponse,
    SectorBenchmarksResponse,
)
from src.layer2_silver_curation.dq_gate_curator import BANK_EXCHANGE_MAP
from src.serving.components.data_loader import (
    load_leaderboard_data,
    load_historical_performance,
    load_technical_bars,
    load_kline_bars,
    compute_factor_rank_ic,
    load_bank_profile,
    load_market_benchmarks,
    load_recent_sessions,
    load_drawdown_series,
    load_correlation_matrix,
    load_investor_flow,
    load_bank_ownership,
    load_market_index_series,
    compute_beta_1y,
    get_duckdb_client,
    ALL_BANK_SYMBOLS,
    BANK_FULL_NAMES,
)
from src.serving.routers.dependencies import (
    VALID_TICKER_REGEX,
    BIG4_SYMBOLS,
    TOP_PRIVATE_SYMBOLS,
)

router = APIRouter(tags=["Market"])

@router.get("/api/market/sector-pulse", response_model=SectorPulseResponse, tags=["Market"])

def get_sector_pulse(request: Request):

    """Lấy nhịp đập và độ rộng thị trường toàn ngành 27 ngân hàng."""

    df = load_leaderboard_data()

    if df.empty:

        raise HTTPException(status_code=500, detail="Không có dữ liệu Tầng Gold.")



    # Thay thế vô cực thành NaN để tuân thủ chuẩn JSON RFC 8259

    df = df.replace([np.inf, -np.inf], np.nan)



    total = len(df)

    adv = int((df["daily_change_pct"] > 0.05).sum())

    dec = int((df["daily_change_pct"] < -0.05).sum())

    unch = total - adv - dec

    avg_ret_val = df["daily_change_pct"].mean()

    avg_ret = float(avg_ret_val) if pd.notna(avg_ret_val) else 0.0



    tot_vol_m = float(df["volume"].sum() / 1e6)

    est_turn_ty = float((df["volume"] * df["close"]).sum() / 1e6)

    

    pb_series = df["pb"].dropna()
    med_pb = round(float(pb_series.median()), 2) if not pb_series.empty and pd.notna(pb_series.median()) else None
    pe_series = df["pe"].dropna()
    med_pe = round(float(pe_series.median()), 1) if not pe_series.empty and pd.notna(pe_series.median()) else None

    valid_roe = df.dropna(subset=["roe"])
    top_roe_row = valid_roe.loc[valid_roe["roe"].idxmax()] if not valid_roe.empty else None
    top_roe_bank = str(top_roe_row["symbol"]) if top_roe_row is not None else "—"
    top_roe_val = _safe_float(top_roe_row["roe"], 1) if top_roe_row is not None else None
    med_roe = _safe_float(valid_roe["roe"].median(), 1) if not valid_roe.empty else None
    high_roe_cnt = int((valid_roe["roe"] >= 18.0).sum()) if not valid_roe.empty else None

    valid_nim = df.dropna(subset=["nim"])
    top_nim_row = valid_nim.loc[valid_nim["nim"].idxmax()] if not valid_nim.empty else None
    top_nim_bank = str(top_nim_row["symbol"]) if top_nim_row is not None else "—"
    top_nim_val = _safe_float(top_nim_row["nim"], 2) if top_nim_row is not None else None

    tot_assets_k = float(df["total_assets"].sum() / 1e12)

    tot_llr = float(df["loan_loss_reserve"].dropna().abs().sum()) if "loan_loss_reserve" in df.columns else 0.0
    tot_loans = float(df["customer_loans"].dropna().sum()) if "customer_loans" in df.columns else 0.0
    prov_to_loans = round((tot_llr * 100.0 / tot_loans), 2) if tot_loans > 0 else None

    llr_series = df["llr"].dropna() if "llr" in df.columns else pd.Series(dtype=float)
    avg_llr = round(float(llr_series.median()), 1) if not llr_series.empty and pd.notna(llr_series.median()) else None

    ldr_clean = df["ldr"].dropna() if "ldr" in df.columns else pd.Series(dtype=float)
    avg_ldr = round(float(ldr_clean.mean()), 1) if not ldr_clean.empty and pd.notna(ldr_clean.mean()) else None
    eq_clean = df["equity_ratio"].dropna() if "equity_ratio" in df.columns else pd.Series(dtype=float)
    avg_eq = round(float(eq_clean.mean()), 1) if not eq_clean.empty and pd.notna(eq_clean.mean()) else None

    bctc_period = None
    if "year" in df.columns and "quarter" in df.columns:
        valid_periods = df.dropna(subset=["year", "quarter"]).copy()
        if not valid_periods.empty:
            valid_periods["_sort_key"] = valid_periods["year"].astype(int) * 10 + valid_periods["quarter"].astype(int)
            latest_period_row = valid_periods.loc[valid_periods["_sort_key"].idxmax()]
            yr = int(latest_period_row["year"])
            q = int(latest_period_row["quarter"])
            bctc_period = f"TTM Q{q}/{yr}" if q in (1, 2, 3, 4) else f"TTM FY{yr}"

    market_period = None
    if "latest_date" in df.columns:
        valid_dates = df["latest_date"].dropna().astype(str)
        if not valid_dates.empty:
            max_date = max(d[:10] for d in valid_dates if len(d) >= 10)
            if max_date:
                market_period = f"EOD {max_date}"

    if avg_ret >= 0.05:
        lead_dir = "TĂNG (Tích cực)" if adv >= dec else "PHÂN HÓA (Kéo trụ)"
    elif avg_ret <= -0.05:
        lead_dir = "GIẢM (Áp lực bán)" if dec >= adv else "PHÂN HÓA (Đè trụ)"
    else:
        lead_dir = "CÂN BẰNG (Giằng co)"

    return SectorPulseResponse(
        avg_return_1d=round(avg_ret, 2),
        advancers=adv,
        decliners=dec,
        unchanged=unch,
        total_volume_m=round(tot_vol_m, 1),
        est_turnover_ty=round(est_turn_ty, 0),
        median_pb=med_pb,
        median_pe=med_pe,
        top_roe_bank=top_roe_bank,
        top_roe_val=top_roe_val,
        top_nim_bank=top_nim_bank,
        top_nim_val=top_nim_val,
        total_assets_k_ty=round(tot_assets_k, 1),
        lead_direction=lead_dir,
        median_roe=med_roe,
        high_roe_banks_count=high_roe_cnt,
        provision_coverage_ratio=avg_llr,
        provision_to_loans=prov_to_loans,
        avg_ldr=avg_ldr,
        avg_equity_ratio=avg_eq,
        bctc_period=bctc_period,
        market_period=market_period
    )





@router.get("/api/market/leaderboard", response_model=List[BankLeaderboardItem], tags=["Market"])
@limiter.limit(RATE_LIMIT_HEAVY_QUERY)
def get_leaderboard(

    request: Request,

    segment: Optional[str] = Query(None, description="Lọc theo phân khúc: ALL, BIG4, TOP_PRIVATE, MID_SMALL"),

    search: Optional[str] = Query(None, description="Tìm kiếm theo mã CK hoặc tên ngân hàng")

):

    """Lấy danh sách 27 ngân hàng với đầy đủ chỉ số định giá và hiệu quả sinh lời."""

    df = load_leaderboard_data()

    if df.empty:

        return []



    # Gán phân khúc

    def assign_segment(sym):

        if sym in BIG4_SYMBOLS:

            return "BIG4"

        elif sym in TOP_PRIVATE_SYMBOLS:

            return "TOP_PRIVATE"

        return "MID_SMALL"



    df["segment"] = df["symbol"].apply(assign_segment)



    if segment and segment != "ALL":

        df = df[df["segment"] == segment]



    if search and search.strip():

        kw = search.strip().upper()

        df = df[df["symbol"].str.contains(kw, na=False, regex=False) | df["bank_name"].str.upper().str.contains(kw, na=False, regex=False)]

    # Compute real 1W (5 trading days) and 1M (22 trading days) % returns from gold.fact_market_bars
    horizon_chg_map: Dict[str, Dict[str, Optional[float]]] = {}
    try:
        client = get_duckdb_client()
        horizon_rows = client.query_dict(
            """
            WITH ranked AS (
                SELECT
                    symbol,
                    CASE WHEN close > 500.0 THEN close ELSE close * 1000.0 END AS close_vnd,
                    ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date_id DESC) AS rn
                FROM gold.fact_market_bars
                WHERE timeframe = '1D' AND close IS NOT NULL AND close > 0
            )
            SELECT
                symbol,
                MAX(CASE WHEN rn = 1 THEN close_vnd END) AS c0,
                MAX(CASE WHEN rn = 6 THEN close_vnd END) AS c5,
                MAX(CASE WHEN rn = 23 THEN close_vnd END) AS c22
            FROM ranked
            WHERE rn IN (1, 6, 23)
            GROUP BY symbol
            """
        )
        for hr in horizon_rows:
            sym = str(hr["symbol"])
            c0, c5, c22 = hr.get("c0"), hr.get("c5"), hr.get("c22")
            w1 = round(((c0 / c5) - 1.0) * 100.0, 2) if c0 and c5 and c5 > 0 else None
            m1 = round(((c0 / c22) - 1.0) * 100.0, 2) if c0 and c22 and c22 > 0 else None
            horizon_chg_map[sym] = {"1w": w1, "1m": m1}
    except Exception:
        horizon_chg_map = {}

    items = []
    for _, r in df.iterrows():
        close_v = _safe_float(r.get("close"))
        open_v = _safe_float(r.get("open"))
        chg_v = _safe_float(r.get("daily_change_pct"), 2)
        vol_v = _safe_float(r.get("volume"))
        if close_v is None or open_v is None:
            continue
        sym_str = str(r["symbol"])
        h_chgs = horizon_chg_map.get(sym_str, {})
        items.append(BankLeaderboardItem(
            symbol=sym_str,
            bank_name=str(r["bank_name"]),
            exchange=str(r["exchange"]),
            segment=str(r["segment"]),
            close=close_v,
            open=open_v,
            high=_safe_float(r.get("high"), 2),
            low=_safe_float(r.get("low"), 2),
            daily_change_pct=chg_v if chg_v is not None else 0.0,
            change_1w_pct=h_chgs.get("1w"),
            change_1m_pct=h_chgs.get("1m"),
            volume=vol_v if vol_v is not None else 0.0,
            pe=_safe_float(r.get("pe"), 2),
            pb=_safe_float(r.get("pb"), 2),
            roe=_safe_float(r.get("roe"), 2),
            roa=_safe_float(r.get("roa"), 2),
            nim=_safe_float(r.get("nim"), 2),
            ldr=_safe_float(r.get("ldr"), 2),
            total_assets=_safe_float(r.get("total_assets"), 1),
            equity=_safe_float(r.get("equity"), 1),
            net_profit=_safe_float(r.get("net_profit"), 1),
            net_profit_ttm=_safe_float(r.get("net_profit_ttm"), 1),
            quant_score=_safe_float(r.get("quant_score"), 1),
            quant_rating=str(r["quant_rating"]) if pd.notna(r.get("quant_rating")) else None,
            latest_date=str(r["latest_date"]),
            casa=_safe_float(r.get("casa"), 2),
            casa_period=str(r["casa_period"]) if pd.notna(r.get("casa_period")) else None,
            is_casa_carried_forward=(
                bool(r["is_casa_carried_forward"])
                if pd.notna(r.get("is_casa_carried_forward"))
                else None
            ),
            npl=_safe_float(r.get("npl"), 2),
            npl_period=str(r["npl_period"]) if pd.notna(r.get("npl_period")) else None,
            is_npl_carried_forward=(
                bool(r["is_npl_carried_forward"])
                if pd.notna(r.get("is_npl_carried_forward"))
                else None
            ),
            llr=_safe_float(r.get("llr"), 2),
            car=_safe_float(r.get("car"), 2),
            car_period=str(r["car_period"]) if pd.notna(r.get("car_period")) else None,
            is_car_carried_forward=(
                bool(r["is_car_carried_forward"])
                if pd.notna(r.get("is_car_carried_forward"))
                else None
            ),
            cir=_safe_float(r.get("cir"), 2),
            market_cap=_safe_float(r.get("market_cap_est_ty"), 1),
            sparkline_30d=r["sparkline_30d"] if isinstance(r.get("sparkline_30d"), list) else None,
            foreign_net_10d=_safe_float(r.get("foreign_net_10d"), 2),
        ))
    return items

@router.get("/api/market/movers", response_model=MoversResponse, tags=["Market"])
def get_movers(request: Request):
    """Lấy danh mục Top 3 Tăng giá (Gainers), Giảm giá (Losers) và Thanh khoản (Volume)."""
    df = load_leaderboard_data().replace([np.inf, -np.inf], np.nan)
    if df.empty:
        return MoversResponse(gainers=[], losers=[], volume_leaders=[])

    df_valid = df.dropna(subset=["close", "daily_change_pct", "volume"])
    gainers_df = df_valid.sort_values(by="daily_change_pct", ascending=False).head(3)
    losers_df = df_valid.sort_values(by="daily_change_pct", ascending=True).head(3)
    volume_df = df_valid.sort_values(by="volume", ascending=False).head(3)

    gainers = [
        MoverItem(
            symbol=str(r["symbol"]),
            bank_name=str(r["bank_name"]),
            close=_safe_float(r["close"]) or 0.0,
            metric_val=_safe_float(r["daily_change_pct"], 2) or 0.0,
            metric_str=f"{'+' if float(r['daily_change_pct']) >= 0 else ''}{float(r['daily_change_pct']):.2f}%"
        ) for _, r in gainers_df.iterrows()
    ]
    losers = [
        MoverItem(
            symbol=str(r["symbol"]),
            bank_name=str(r["bank_name"]),
            close=_safe_float(r["close"]) or 0.0,
            metric_val=_safe_float(r["daily_change_pct"], 2) or 0.0,
            metric_str=f"{float(r['daily_change_pct']):.2f}%"
        ) for _, r in losers_df.iterrows()
    ]
    volume_leaders = [
        MoverItem(
            symbol=str(r["symbol"]),
            bank_name=str(r["bank_name"]),
            close=_safe_float(r["close"]) or 0.0,
            metric_val=_safe_float(r["volume"]) or 0.0,
            metric_str=f"{float(r['volume'])/1e6:.1f}M"
        ) for _, r in volume_df.iterrows()
    ]
    return MoversResponse(gainers=gainers, losers=losers, volume_leaders=volume_leaders)





@router.get("/api/market/history", response_model=HistoricalPerformanceResponse, tags=["Market"])

def get_historical_performance(

    request: Request,

    symbols: str = Query("VCB,BID,CTG", description="Danh sách mã cách nhau bởi dấu phẩy"),

    start_date: str = Query("2026-01-01", description="Mốc thời gian bắt đầu (YYYY-MM-DD)")

):

    """Lấy chuỗi Base 100 tăng trưởng lũy kế của nhiều mã cổ phiếu."""

    symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]

    if not symbol_list:

        symbol_list = ["VCB", "BID", "CTG"]

    elif len(symbol_list) > 27:

        raise HTTPException(status_code=400, detail="Chỉ được yêu cầu tối đa 27 mã ngân hàng.")



    for s in symbol_list:
        if not VALID_TICKER_REGEX.match(s):
            raise HTTPException(status_code=400, detail=f"Mã symbol '{s}' không hợp lệ.")
    clean_start = _validate_iso_date(start_date, "start_date")

    df = load_historical_performance(symbol_list, start_date=clean_start)
    if df.empty:
        return HistoricalPerformanceResponse(symbols=symbol_list, start_date=clean_start, data=[])

    df["time"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d")
    df = df.drop(columns=["timestamp"], errors="ignore")

    records = df.replace({np.nan: None}).to_dict(orient="records")
    return HistoricalPerformanceResponse(
        symbols=symbol_list,
        start_date=clean_start,
        data=records
    )





@router.get("/api/technical/bars/{symbol}", response_model=TechnicalBarsResponse, tags=["Technical"])

def get_technical_bars_data(

    request: Request,

    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB)"),

    timeframe: str = Query("1D", description="Khung thời gian (1D, 1H, 5m)"),

    limit: int = Query(1000, ge=10, le=6000, description="Số nến tối đa (hỗ trợ tới 6.000 nến)")

):

    """Lấy chuỗi nến OHLCV và chỉ báo Tầng Gold chuẩn TradingView qua DuckDB."""

    clean_sym = symbol.strip().upper()

    try:

        df_bars, latency_ms = load_technical_bars(symbol=clean_sym, timeframe=timeframe, limit=limit)

    except ValueError as ve:

        raise HTTPException(status_code=400, detail=str(ve))

    except Exception:

        raise HTTPException(status_code=500, detail="Lỗi truy vấn dữ liệu nến.")



    if df_bars.empty:

        raise HTTPException(status_code=404, detail=f"Không tìm thấy nến của {clean_sym}")



    df = df_bars.copy()
    is_daily = timeframe.strip().upper() in ("1D", "1W")
    if is_daily:
        df["time"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d")
    else:
        ts_series = pd.to_datetime(df["timestamp"])
        if ts_series.dt.tz is None:
            ts_series = ts_series.dt.tz_localize("Asia/Ho_Chi_Minh")
        df["time"] = ts_series.map(lambda t: int(t.timestamp())).astype(int)

    # Đảm bảo duy nhất theo time và sắp xếp strictly ascending theo chuẩn TradingView
    df = df.drop_duplicates(subset=["time"]).sort_values("time", ascending=True)

    # Vectorized round cho các chỉ báo kỹ thuật
    for col in ["vwap", "bb_upper", "bb_middle", "bb_lower"]:
        if col in df.columns:
            df[col] = df[col].round(2)
    if "volatility_20" in df.columns:
        df["volatility_20"] = df["volatility_20"].round(4)

    feature_cols = [
        "time", "open", "high", "low", "close", "volume",
        "vwap", "bb_upper", "bb_middle", "bb_lower", "volatility_20"
    ]
    available_cols = [c for c in feature_cols if c in df.columns]
    records = df[available_cols].replace({np.nan: None}).to_dict(orient="records")
    bars = [TechnicalBarItem(**r) for r in records]



    return TechnicalBarsResponse(

        symbol=clean_sym,

        timeframe=timeframe,

        latency_ms=latency_ms,

        count=len(bars),

        bars=bars

    )

@router.get("/api/v1/market/kline/{symbol}", response_model=KLineResponse, tags=["KLineCharts"])
def get_kline_bars_data(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB)"),
    timeframe: str = Query("1D", description="Khung thời gian (1D, 1H, 5m)"),
    limit: int = Query(1000, ge=10, le=6000, description="Số nến tối đa"),
    to_timestamp: Optional[int] = Query(None, description="Mốc epoch ms phân trang quá khứ (Infinite Scroll)"),
):
    """Chuỗi nến OHLCV chuẩn hóa 100% epoch milliseconds cho bộ máy Canvas KLineCharts 60 FPS."""
    clean_sym = symbol.strip().upper()
    try:
        bars, latency_ms = load_kline_bars(
            symbol=clean_sym,
            timeframe=timeframe,
            limit=limit,
            to_timestamp=to_timestamp,
        )
    except ValueError as ve:
        err_msg = str(ve)
        if "Mã ngân hàng không hợp lệ" in err_msg:
            raise HTTPException(status_code=404, detail=err_msg)
        raise HTTPException(status_code=400, detail=err_msg)
    except Exception:
        raise HTTPException(status_code=500, detail="Lỗi truy vấn dữ liệu nến KLine.")

    if not bars and to_timestamp is None:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy nến của {clean_sym}")

    return KLineResponse(
        symbol=clean_sym,
        timeframe=timeframe.strip().upper(),
        count=len(bars),
        latency_ms=latency_ms,
        bars=[KLineBarItem(**b) for b in bars],
    )


@router.get("/api/v1/quant/factor-ic", response_model=FactorICResponse, tags=["Quant Analytics"])
def get_factor_rank_ic_data(
    request: Request,
    factor: str = Query("nim", description="Tên chỉ tiêu tài chính (nim, casa, npl, roe, roa, cir, car, pb, pe, ldr, llr)"),
    forward_days: int = Query(5, ge=1, le=60, description="Kỳ hạn sinh lời tương lai T+N ngày"),
    start_year: int = Query(2021, ge=2005, le=2026, description="Năm bắt đầu"),
    end_year: int = Query(2026, ge=2005, le=2027, description="Năm kết thúc"),
):
    """Tính toán tương quan hạng Rank IC vector hóa qua DuckDB ASOF JOIN bảo đảm Zero Lookahead Bias."""
    try:
        result, latency_ms = compute_factor_rank_ic(
            factor=factor,
            forward_days=forward_days,
            start_year=start_year,
            end_year=end_year,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception:
        raise HTTPException(status_code=500, detail="Lỗi tính toán Factor IC.")

    return FactorICResponse(
        factor=result["factor"],
        forward_days=result["forward_days"],
        start_year=result["start_year"],
        end_year=result["end_year"],
        mean_ic=result["mean_ic"],
        ic_std=result["ic_std"],
        ic_ir=result["ic_ir"],
        positive_ic_pct=result["positive_ic_pct"],
        total_dates=result["total_dates"],
        zero_lookahead_verified=result["zero_lookahead_verified"],
        daily_ic_series=[DailyICItem(**item) for item in result["daily_ic_series"]],
        latency_ms=latency_ms,
    )








@router.get("/api/market/bank/{symbol}/profile", response_model=BankProfileResponse, tags=["Market"])

def get_bank_profile(

    request: Request,

    symbol: str = Path(..., description="Mã ngân hàng")

):

    """Lấy thông tin hồ sơ doanh nghiệp chuẩn hóa từ bảng CSDL silver_bank_profiles (đầy đủ 27 ngân hàng)."""

    clean_sym = symbol.strip().upper()

    profile = load_bank_profile(clean_sym)

    if profile:

        return BankProfileResponse(

            symbol=clean_sym,

            bank_name=profile["bank_name"],

            exchange=profile["exchange"],

            segment=profile["segment"],

            founded_year=int(profile["founded_year"]) if profile.get("founded_year") is not None else None,

            headquarters=profile.get("headquarters"),

            website=profile.get("website"),

            employees=str(profile["employees"]) if profile.get("employees") and str(profile["employees"]).upper() != "N/A" else None,

            charter_capital_ty=float(profile["charter_capital_ty"]) if profile.get("charter_capital_ty") is not None else None,

            description=profile.get("description")

        )



    # Nếu không có trong silver_bank_profiles nhưng thuộc danh mục 27 ngân hàng hợp lệ

    if clean_sym in BANK_FULL_NAMES:

        exchange = BANK_EXCHANGE_MAP.get(clean_sym, "HOSE")

        bank_name = BANK_FULL_NAMES[clean_sym]

        segment = "BIG4" if clean_sym in BIG4_SYMBOLS else ("TOP_PRIVATE" if clean_sym in TOP_PRIVATE_SYMBOLS else "MID_SMALL")

        return BankProfileResponse(

            symbol=clean_sym,

            bank_name=bank_name,

            exchange=exchange,

            segment=segment,

            founded_year=None,

            headquarters=None,

            website=None,

            employees=None,

            charter_capital_ty=None,

            description=f"{bank_name} là ngân hàng thương mại niêm yết trên thị trường tài chính Việt Nam."

        )



    raise HTTPException(status_code=404, detail=f"Không tìm thấy hồ sơ cho ngân hàng '{clean_sym}'.")





@router.get("/api/market/bank/{symbol}/quant-factors", response_model=QuantFactorBreakdown, tags=["Market"])

def get_bank_quant_factors(

    request: Request,

    symbol: str = Path(..., description="Mã ngân hàng")

):

    """Lấy kết quả mô hình định lượng đa yếu tố (Multi-Factor Quant Model) từ Lakehouse."""

    clean_sym = symbol.strip().upper()

    df = load_leaderboard_data()

    row = df[df["symbol"] == clean_sym]

    if row.empty:

        raise HTTPException(status_code=404, detail=f"Không tìm thấy mã {clean_sym} trong danh mục 27 ngân hàng.")

    r = row.iloc[0]

    return QuantFactorBreakdown(
        symbol=clean_sym,
        composite_score=float(r["quant_score"]) if pd.notna(r.get("quant_score")) else None,
        rating=str(r["quant_rating"]) if pd.notna(r.get("quant_rating")) else "Chưa xếp hạng",
        value_rank=float(r["value_rank"]) if pd.notna(r.get("value_rank")) else None,
        quality_rank=float(r["quality_rank"]) if pd.notna(r.get("quality_rank")) else None,
        momentum_rank=float(r["momentum_rank"]) if pd.notna(r.get("momentum_rank")) else None,
        stability_rank=float(r["stability_rank"]) if pd.notna(r.get("stability_rank")) else None,
        pe=float(r["pe"]) if pd.notna(r.get("pe")) else None,
        pb=float(r["pb"]) if pd.notna(r.get("pb")) else None,
        roe=float(r["roe"]) if pd.notna(r.get("roe")) else None,
        nim=float(r["nim"]) if pd.notna(r.get("nim")) else None,
    )







@router.get("/api/market/benchmarks", response_model=MarketBenchmarksResponse, tags=["Market Data"])

def get_market_benchmarks(request: Request):

    """Lấy bản đồ tứ phân vị ngành (Min, Q1, Median, Q3, Max) phục vụ Bullet benchmark chart."""

    data = load_market_benchmarks()

    return MarketBenchmarksResponse(**data)





@router.get("/api/technical/recent-sessions/{symbol}", response_model=RecentSessionsResponse, tags=["Technical"])

def get_recent_sessions(

    request: Request,

    symbol: str = Path(..., description="Mã cổ phiếu ngân hàng (ví dụ: TCB)"),

    limit: int = Query(10, ge=1, le=50, description="Số phiên giao dịch gần nhất cần lấy")

):

    """Lấy N phiên giao dịch kỹ thuật gần nhất phục vụ bảng 10 phiên trên SymbolAnalysisPage."""

    clean_sym = symbol.strip().upper()

    if not VALID_TICKER_REGEX.match(clean_sym):

        raise HTTPException(status_code=400, detail="Mã cổ phiếu không hợp lệ")

    sessions = load_recent_sessions(clean_sym, limit=limit)

    return RecentSessionsResponse(symbol=clean_sym, sessions=sessions)





@router.get("/api/market/drawdown", response_model=DrawdownResponse, tags=["Market Data"])

def get_drawdown(

    request: Request,

    symbols: str = Query("VCB,BID,CTG,TCB", max_length=256, description="Danh sách mã cổ phiếu phân cách bằng dấu phẩy"),

    start_date: str = Query("2023-01-01", description="Ngày bắt đầu chuỗi phân tích")

):

    """Lấy chuỗi mức sụt giảm tối đa từ đỉnh lũy kế (Underwater Drawdown) phục vụ PeerComparisonPage."""

    sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if len(sym_list) > 27:
        raise HTTPException(status_code=400, detail="Chỉ được yêu cầu tối đa 27 mã ngân hàng.")
    sym_list = list(dict.fromkeys(sym_list))

    for s in sym_list:

        if not VALID_TICKER_REGEX.match(s):

            raise HTTPException(status_code=400, detail=f"Mã {s} không hợp lệ")

    data = load_drawdown_series(sym_list, start_date=_validate_iso_date(start_date, "start_date"))

    return DrawdownResponse(**data)





@router.get("/api/market/correlation-matrix", response_model=CorrelationMatrixResponse, tags=["Market Data"])

def get_correlation_matrix(

    request: Request,

    symbols: Optional[str] = Query(None, max_length=256, description="Danh sách mã cần tính ma trận (mặc định toàn bộ 27 ngân hàng)"),

    start_date: str = Query("2023-01-01", description="Ngày bắt đầu mẫu dữ liệu")

):

    """Lấy ma trận tương quan Pearson hệ số lợi suất ngày phục vụ Correlation Heatmap."""

    sym_list = None

    if symbols:

        sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
        if len(sym_list) > 27:
            raise HTTPException(status_code=400, detail="Chỉ được yêu cầu tối đa 27 mã ngân hàng.")
        sym_list = list(dict.fromkeys(sym_list))

        for s in sym_list:

            if not VALID_TICKER_REGEX.match(s):

                raise HTTPException(status_code=400, detail=f"Mã {s} không hợp lệ")

    data = load_correlation_matrix(symbols=sym_list, start_date=_validate_iso_date(start_date, "start_date"))

    return CorrelationMatrixResponse(**data)







@router.get("/api/banks/{symbol}/camels", response_model=BankCamelsResponse, tags=["Banking CAMELS & MDM"])
@router.get("/api/v1/banks/{symbol}/camels", response_model=BankCamelsResponse, tags=["Banking CAMELS & MDM"])
def get_bank_camels_ratios(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB,ACB,MBB)"),
    limit: int = Query(40, ge=1, le=200),
):
    """Truy vấn trực tiếp `gold.fact_camels_ratios` trả về bộ chỉ số sức khỏe tài chính CAMELS theo quý."""
    clean_sym = symbol.strip().upper()
    if not VALID_TICKER_REGEX.match(clean_sym):
        raise HTTPException(status_code=400, detail="Mã cổ phiếu ngân hàng không hợp lệ")
    client = get_duckdb_client()
    rows = client.query_dict(
        """
        SELECT
            symbol, sbv_tier_group, sbv_tier_label_vi, year, quarter, fiscal_period,
            roe, roa, nim, ldr, equity_ratio, cir, provision_to_loans,
            casa, npl, llr, car,
            is_car_carried_forward, is_npl_carried_forward,
            confidence_score, confidence_badge,
            CAST(publish_date AS VARCHAR) AS publish_date
        FROM gold.fact_camels_ratios
        WHERE symbol = ?
        ORDER BY year DESC, quarter DESC
        LIMIT ?
        """,
        [clean_sym, limit],
    )
    return BankCamelsResponse(
        symbol=clean_sym,
        schema_source="gold.fact_camels_ratios",
        count=len(rows),
        records=rows,
    )


@router.get("/api/sector/benchmarks", response_model=SectorBenchmarksResponse, tags=["Banking CAMELS & MDM"])
@router.get("/api/v1/sector/benchmarks", response_model=SectorBenchmarksResponse, tags=["Banking CAMELS & MDM"])
def get_banking_sector_benchmarks(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
):
    """Truy vấn trực tiếp `gold.banking_group_benchmarks` trả về chuẩn trung bình/trung vị 3 nhóm ngân hàng NHNN."""
    client = get_duckdb_client()
    rows = client.query_dict(
        """
        SELECT
            sbv_tier_group, bank_group, year, quarter, bank_count,
            avg_roe, median_roe, avg_roa, avg_nim, avg_ldr,
            avg_cir, avg_provision_to_loans, avg_equity_ratio
        FROM gold.banking_group_benchmarks
        ORDER BY year DESC, quarter DESC, sbv_tier_group
        LIMIT ?
        """,
        [limit],
    )
    return SectorBenchmarksResponse(
        schema_source="gold.banking_group_benchmarks",
        count=len(rows),
        benchmarks=rows,
    )


_HERO_HORIZON_DAYS: Dict[str, Optional[int]] = {
    "1W": 7,
    "1M": 22,
    "3M": 66,
    "1Y": 252,
    "ALL": None,
}


@router.get("/api/market/sector-cap-history", tags=["Market & Technical"])
def get_sector_cap_history(
    horizon: str = Query("1M", description="Khung thời gian: 1W, 1M, 3M, 1Y, ALL"),
):
    """Chuỗi vốn hóa thực tế toàn ngành 27 ngân hàng (Tỷ VNĐ) tính từ gold.fact_market_bars và mdm.banks."""
    norm_horizon = horizon.strip().upper()
    if norm_horizon not in _HERO_HORIZON_DAYS:
        raise HTTPException(
            status_code=422,
            detail=f"Tham số 'horizon' không hợp lệ: '{horizon}'. Hỗ trợ: 1W, 1M, 3M, 1Y, ALL.",
        )

    client = get_duckdb_client()
    rows = client.query_dict(
        """
        WITH daily_caps AS (
            SELECT
                CAST(f.date_id AS VARCHAR) AS trade_date,
                COUNT(DISTINCT f.symbol) AS bank_count,
                SUM(
                    (CASE WHEN f.close > 500.0 THEN f.close ELSE f.close * 1000.0 END)
                    * (b.charter_capital_billion_vnd * 1e9 / 10000.0)
                    / 1e9
                ) AS market_cap_ty
            FROM gold.fact_market_bars f
            JOIN mdm.banks b ON f.symbol = b.ticker
            WHERE f.timeframe = '1D'
              AND f.close IS NOT NULL
              AND f.close > 0
              AND b.charter_capital_billion_vnd IS NOT NULL
              AND b.charter_capital_billion_vnd > 0
            GROUP BY f.date_id
            HAVING COUNT(DISTINCT f.symbol) >= 20
            ORDER BY f.date_id ASC
        )
        SELECT trade_date, bank_count, ROUND(market_cap_ty, 0) AS market_cap_ty
        FROM daily_caps
        ORDER BY trade_date ASC
        """
    )

    limit_days = _HERO_HORIZON_DAYS[norm_horizon]
    if limit_days is not None and len(rows) > limit_days:
        rows = rows[-limit_days:]

    first_date = str(rows[0]["trade_date"])[:10] if rows else None
    last_date = str(rows[-1]["trade_date"])[:10] if rows else None
    change_pct: Optional[float] = None
    advancers = 0
    decliners = 0
    unchanged = 0
    if len(rows) >= 2 and float(rows[0]["market_cap_ty"]) > 0:
        first_cap = float(rows[0]["market_cap_ty"])
        last_cap = float(rows[-1]["market_cap_ty"])
        change_pct = round(((last_cap / first_cap) - 1.0) * 100.0, 2)

        breadth_rows = client.query_dict(
            """
            SELECT
                f1.symbol,
                (CASE WHEN f2.close > 500.0 THEN f2.close ELSE f2.close * 1000.0 END)
                / NULLIF(CASE WHEN f1.close > 500.0 THEN f1.close ELSE f1.close * 1000.0 END, 0) - 1.0 AS ret
            FROM gold.fact_market_bars f1
            JOIN gold.fact_market_bars f2
              ON f1.symbol = f2.symbol AND f1.timeframe = '1D' AND f2.timeframe = '1D'
            WHERE CAST(f1.date_id AS VARCHAR) = ?
              AND CAST(f2.date_id AS VARCHAR) = ?
              AND f1.close > 0 AND f2.close > 0
            """,
            [first_date, last_date],
        )
        for br in breadth_rows:
            ret = br.get("ret")
            if ret is None:
                continue
            pct = float(ret) * 100.0
            if pct > 0.05:
                advancers += 1
            elif pct < -0.05:
                decliners += 1
            else:
                unchanged += 1

    if limit_days is None and len(rows) > 180:
        # Downsample evenly for ALL while always preserving the latest observation
        step = max(1, len(rows) // 180)
        sampled = rows[::step]
        if sampled[-1]["trade_date"] != rows[-1]["trade_date"]:
            sampled.append(rows[-1])
        rows = sampled

    return {
        "horizon": norm_horizon,
        "count": len(rows),
        "change_pct": change_pct,
        "advancers": advancers,
        "decliners": decliners,
        "unchanged": unchanged,
        "points": [
            {
                "date": str(r["trade_date"])[:10],
                "market_cap_ty": float(r["market_cap_ty"]),
                "bank_count": int(r["bank_count"]),
            }
            for r in rows
        ],
    }


@router.get("/api/v1/market/bank/{symbol}/investor-flow", tags=["Market"])
@router.get("/api/market/bank/{symbol}/investor-flow", tags=["Market"])
def get_bank_investor_flow(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB, TCB)"),
    limit: int = Query(30, ge=1, le=120),
):
    """Lấy chuỗi dòng tiền Khối ngoại & Tự doanh EOD cho 1 mã ngân hàng."""
    clean_sym = symbol.strip().upper()
    if not VALID_TICKER_REGEX.match(clean_sym):
        raise HTTPException(status_code=400, detail="Mã cổ phiếu ngân hàng không hợp lệ.")
    rows = load_investor_flow(clean_sym, limit=limit)
    return {
        "symbol": clean_sym,
        "count": len(rows),
        "data": rows,
    }


@router.get("/api/v1/market/bank/{symbol}/ownership", tags=["Market"])
@router.get("/api/market/bank/{symbol}/ownership", tags=["Market"])
def get_bank_ownership(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB, TCB)"),
):
    """Lấy cơ cấu cổ đông lớn, giao dịch nội bộ và danh sách công ty con/liên kết."""
    clean_sym = symbol.strip().upper()
    if not VALID_TICKER_REGEX.match(clean_sym):
        raise HTTPException(status_code=400, detail="Mã cổ phiếu ngân hàng không hợp lệ.")
    return load_bank_ownership(clean_sym)


@router.get("/api/v1/market/indices", tags=["Market"])
@router.get("/api/market/indices", tags=["Market"])
def get_market_indices(
    request: Request,
    symbols: str = Query("VNINDEX,VN30,VNFINLEAD", max_length=256, description="Danh sách chỉ số cách nhau bởi dấu phẩy"),
    start_date: str = Query("2023-01-01", description="Ngày bắt đầu YYYY-MM-DD"),
):
    """Lấy chuỗi điểm chỉ số thị trường (VNINDEX, VN30, VNFINLEAD) phục vụ so sánh benchmark."""
    clean_start = _validate_iso_date(start_date, "start_date")
    idx_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if len(idx_list) > 27:
        raise HTTPException(status_code=400, detail="Tối đa 27 mã chỉ số mỗi truy vấn.")
    for sym in idx_list:
        if not VALID_TICKER_REGEX.match(sym):
            raise HTTPException(status_code=400, detail=f"Mã chỉ số không hợp lệ: {sym}")
    series_map = load_market_index_series(idx_list, start_date=clean_start)
    return {
        "start_date": clean_start,
        "indices": series_map,
    }


@router.get("/api/v1/market/bank/{symbol}/beta", tags=["Market"])
@router.get("/api/market/bank/{symbol}/beta", tags=["Market"])
def get_bank_beta(
    request: Request,
    symbol: str = Path(..., description="Mã ngân hàng (VD: VCB, TCB)"),
):
    """Tính Beta 1Y (252 phiên) của mã ngân hàng so với VN-Index."""
    clean_sym = symbol.strip().upper()
    if not VALID_TICKER_REGEX.match(clean_sym):
        raise HTTPException(status_code=400, detail="Mã cổ phiếu ngân hàng không hợp lệ.")
    beta_val = compute_beta_1y(clean_sym)
    return {
        "symbol": clean_sym,
        "benchmark": "VNINDEX",
        "beta_1y": beta_val,
    }



