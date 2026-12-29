"""CLI Stage 21: Lightweight Incremental Daily Sync (Local & Azure VM).

Updates serving Parquet layers and materialized DuckDB tables directly without
requiring the 22.6 GB raw PDF archive or 1.2 GB operational SQLite DB:
- Stage 0: Extend `mdm.vn_trading_calendar` & `gold.dim_date` to `2027-05-31`.
- Stage 1: Forward-sync `1D`, `1H`, `15m` OHLCV for 27 banks, resample `1W` from `1D`,
           and sync `VNINDEX`, `VN30`, `VNFINLEAD`.
- Stage 2: Forward-sync `gold.fact_investor_flow` (foreign & proprietary flows).
- Stage 3: Fetch RSS & VnEconomy news, dedupe, tag bank/sector/topic, quarantine noise.
- Stage 4: Update `gold.fact_macro_daily` & `silver.macro_daily_aligned` via VCB JSON API
           (fallback Yahoo Finance `VND=X`) and Wichart interbank rates.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import types
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import duckdb
import pandas as pd
import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MARKET_INDICES = ["VNINDEX", "VN30", "VNFINLEAD"]

CALENDAR_TARGET_END = date(2027, 5, 31)
FIXED_VN_HOLIDAYS_2027 = {
    date(2027, 1, 1),
    date(2027, 4, 30),
    date(2027, 5, 1),
}
VCB_JSON_FX_URL = "https://www.vietcombank.com.vn/api/exchangerates?date="
YAHOO_FX_URL = "https://query1.finance.yahoo.com/v8/finance/chart/VND=X?range=1mo&interval=1d"
WICHART_LSLNH_URL = "https://api.wichart.vn/vietnambiz/vi-mo?name=lslnh"
NOISE_KEYWORDS = (
    "giá vàng",
    "xổ số",
    "vietlott",
    "trúng số",
    "công an bắt",
    "tín dụng đen",
    "án mạng",
    "tai nạn giao thông",
    "bóng đá",
    "showbiz",
    "khuyến mại",
    "giảm giá sốc",
    "mở thẻ nhận quà",
    "nghệ sĩ",
    "casino",
    "phòng không",
    "ukraine",
    "crimea",
    "boeing",
    "quả dại",
)
_CONSUMER_PR_RE = re.compile(
    r"(đặc quyền|khuyến mãi|khuyến mại|mở thẻ nhận|mở thẻ tặng|trúng thưởng|trúng iphone|"
    r"bốc thăm|voucher|hoàn tiền|cashback|quà tặng|quà tết|bạc ép vỉ|mùa lễ hội|"
    r"giải thưởng danh giá|vinh danh\b.*\bhạng mục|thương hiệu mạnh|nơi làm việc tốt nhất|"
    r"tri ân khách hàng|giải chạy|marathon|từ thiện|concert|chương trình âm nhạc|"
    r"giáng sinh tại|hoà nhịp cùng nghệ thuật|hòa nhịp cùng nghệ thuật|ra mắt chương trình|"
    r"hộ kinh doanh|chủ hộ kinh doanh|contact center|trải nghiệm thanh toán số|"
    r"chuyến xe ngân hàng|ra mắt thẻ tín dụng|bộ sưu tập thiết kế thẻ|"
    r"phòng chờ\b.*\bsân bay|fchoice awards|để vote\b|\bbình chọn tại\b|"
    r"được tôn vinh tại|học trường đại học nào|tốt nghiệp trường|"
    r"xếp hạng ngân hàng mạnh nhất|mừng sinh nhật|khách hàng may mắn|"
    r"trúng vàng|tặng vé\b|vé xem\b|cuộc thi sáng tác|tổ chức cuộc thi|"
    r"hoa hậu|golf invitational|ngày vía thần tài)",
    re.IGNORECASE,
)
_CRIME_OFFTOPIC_RE = re.compile(
    r"(\bcông an bắt\b|\bán mạng\b|\bbác tin cướp\b|\bcướp ngân hàng\b|\bđối tượng dùng súng\b|"
    r"\bđối tượng cướp\b|\btạm giam\b|\blừa đảo chuyển tiền\b|\brơi tiền\b|\bchuyển khoản nhầm\b|"
    r"\btai nạn giao thông\b|\bxổ số\b|\bvietlott\b|\btrúng số\b|\bbóng đá\b|"
    r"\bshowbiz\b|\bnghệ sĩ\b|\bcasino\b|\bphòng không\b|\bukraine\b|\bcrimea\b|"
    r"\bmáy bay rơi\b|\bboeing\b|\bquả dại\b)",
    re.IGNORECASE,
)
_LEADERSHIP_EXEMPTION_RE = re.compile(
    r"\b(chủ tịch|hđqt|tổng giám đốc|nguyên chủ tịch|ban điều hành|thống đốc|phó thống đốc|nhnn|ngân hàng nhà nước|kiểm soát|nghiêm cấm|rửa tiền)\b",
    re.IGNORECASE,
)
_GOLD_CRYPTO_RE = re.compile(
    r"(\bgiá vàng\b|\bvàng miếng\b|\bsjc\b|\bvàng trong nước\b|\bbitcoin\b|\bcrypto\b|\btiền ảo\b)",
    re.IGNORECASE,
)
_CRYPTO_REGULATORY_EXEMPTION_RE = re.compile(
    r"\b(nhnn|ngân hàng nhà nước|thống đốc|phó thống đốc|rửa tiền|vamc)\b",
    re.IGNORECASE,
)
_REAL_ESTATE_PROMO_RE = re.compile(
    r"\b(chào bán shophouse|mở bán căn hộ|bán biệt thự|mở bán chung cư|đất nền)\b",
    re.IGNORECASE,
)
_NPL_SEIZURE_EXEMPTION_RE = re.compile(
    r"\b(thu giữ|phát mại|thu hồi nợ|xử lý nợ|nợ xấu|khoản nợ|rao bán|đấu giá tài sản|tài sản đảm bảo)\b",
    re.IGNORECASE,
)
_DAILY_FX_TABLE_RE = re.compile(
    r"\btỷ giá\s+(nhân dân tệ|won|aud|eur|jpy|gbp|bảng anh|đô la|ngoại tệ|yên nhật|bath|baht|ringgit|rupee|frăng)\b.*\b(ngày|hôm nay)\b",
    re.IGNORECASE,
)
_DAILY_DEPOSIT_RATE_TABLE_RE = re.compile(
    r"("
    r"\blãi suất\s+(?:ngân hàng|huy động|tiết kiệm|tiền gửi|gửi tiết kiệm)(?:\s+hôm nay)?\s+(?:ngày\s+)?\d{1,2}/\d{1,2}\b"
    r"|\blãi suất\b.*\bngày\s+\d{1,2}/\d{1,2}\b"
    r"|\bngày\s+\d{1,2}/\d{1,2},?\s+gửi\s+(?:dưới|từ)\b"
    r"|\bgửi\s+(?:dưới|từ)\b.*\bkỳ hạn\b.*\btại\b"
    r"|\bquán quân lãi suất\b"
    r")",
    re.IGNORECASE,
)
BANKING_TITLE_PATTERNS = [
    re.compile(
        r"\b(ngân hàng|nhnn|sbv|tctd|tín dụng|nợ xấu|npl|trích lập dự phòng|tỷ giá usd|"
        r"thanh khoản|tiền gửi|huy động|lãi suất điều hành|lãi suất cho vay|lãi suất huy động|"
        r"lãi suất tiết kiệm|lãi suất liên ngân hàng|tái cấp vốn|tín phiếu|omo|room tín dụng|"
        r"basel|lạm phát|chính sách tiền tệ|trái phiếu chính phủ|chứng khoán hóa|casa|nim|cir|ldr|car|"
        r"cổ phiếu ngân hàng|cổ đông ngân hàng|ngân hàng số|mobile banking|e-banking|vietqr|napas|"
        r"quỹ tín dụng|agribank|big\s*4|ngân hàng trung ương|fed|fomc|ecb|boj|cpi)\b",
        re.IGNORECASE,
    ),
]
# Keep legacy name exported in case external scripts import it
BANKING_RELEVANCE_PATTERNS = BANKING_TITLE_PATTERNS
BANK_BRAND_ALIASES = {
    "vietcombank": "VCB",
    "vietcom bank": "VCB",
    "bidv": "BID",
    "vietinbank": "CTG",
    "vietin bank": "CTG",
    "techcombank": "TCB",
    "techcom bank": "TCB",
    "mbbank": "MBB",
    "mb bank": "MBB",
    "ngân hàng quân đội": "MBB",
    "vpbank": "VPB",
    "vp bank": "VPB",
    "acb": "ACB",
    "sacombank": "STB",
    "sacom bank": "STB",
    "hdbank": "HDB",
    "hd bank": "HDB",
    "shb": "SHB",
    "lpbank": "LPB",
    "lienvietpostbank": "LPB",
    "tpbank": "TPB",
    "tp bank": "TPB",
    "vib": "VIB",
    "msb": "MSB",
    "ocb": "OCB",
    "seabank": "SSB",
    "sea bank": "SSB",
    "eximbank": "EIB",
    "exim bank": "EIB",
    "bac a bank": "BAB",
    "bắc á bank": "BAB",
    "ncb": "NVB",
    "bvbank": "BVB",
    "bv bank": "BVB",
    "abbank": "ABB",
    "ab bank": "ABB",
    "nam a bank": "NAB",
    "vietbank": "VBB",
    "viet bank": "VBB",
    "kienlongbank": "KLB",
    "kien long bank": "KLB",
    "pgbank": "PGB",
    "pg bank": "PGB",
    "saigonbank": "SGB",
    "saigon bank": "SGB",
    "vietabank": "VAB",
    "viet a bank": "VAB",
}


def _normalize_news_url(url: str) -> str:
    raw = str(url or "").strip()
    if raw.startswith("https://vneconomy.vn") and not raw.startswith("https://vneconomy.vn/"):
        raw = "https://vneconomy.vn/" + raw[len("https://vneconomy.vn"):].lstrip("/")
    elif raw.startswith("http://vneconomy.vn") and not raw.startswith("http://vneconomy.vn/"):
        raw = "https://vneconomy.vn/" + raw[len("http://vneconomy.vn"):].lstrip("/")
    elif raw.startswith("/"):
        raw = urljoin("https://vneconomy.vn/", raw)
    return raw


def _detect_bank_tickers_strict(title: str, text: str, bank_set: set[str]) -> List[str]:
    low = f"{title} {text}".lower()
    found: List[str] = []
    for alias, sym in BANK_BRAND_ALIASES.items():
        if sym in bank_set and re.search(rf"\b{re.escape(alias)}\b", low):
            if sym not in found:
                found.append(sym)
    # Match standalone uppercase ticker codes in original title (including 'MB' -> 'MBB')
    if "MBB" in bank_set and re.search(r"(?<![A-Za-zÀ-ỹ])MB(?![A-Za-zÀ-ỹ])", title):
        if "MBB" not in found:
            found.append("MBB")
    for tok in re.findall(r"(?<![A-Za-zÀ-ỹ])[A-Z]{3}(?![A-Za-zÀ-ỹ])", title):
        if tok in bank_set and tok not in found:
            found.append(tok)
    return found


def _normalize_title_key(title: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", str(title or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_live_prefix(text: str) -> str:
    return re.sub(r"\bTRỰC TIẾP(?=[A-ZÀ-Ỹ])", "TRỰC TIẾP ", str(text or ""))


def _classify_noise_reason(title: str, summary: str = "") -> Optional[str]:
    t = _normalize_live_prefix(title).strip()
    t_low = t.lower()
    if _CONSUMER_PR_RE.search(t):
        return "CONSUMER_PR_MARKETING_NOISE"
    if _CRIME_OFFTOPIC_RE.search(t) and not _LEADERSHIP_EXEMPTION_RE.search(t):
        return "CRIME_BLOTTER_NO_FINANCIAL_CONTEXT"
    if _GOLD_CRYPTO_RE.search(t) and not _CRYPTO_REGULATORY_EXEMPTION_RE.search(t):
        return "NON_BANKING_ASSET_NOISE"
    if _REAL_ESTATE_PROMO_RE.search(t) and not _NPL_SEIZURE_EXEMPTION_RE.search(t):
        return "NON_BANKING_ASSET_NOISE"
    if _DAILY_FX_TABLE_RE.search(t):
        return "DAILY_FX_RATE_TABLE_SPAM"
    if _DAILY_DEPOSIT_RATE_TABLE_RE.search(t):
        return "DAILY_DEPOSIT_RATE_TABLE_SPAM"
    if any(p.search(t) for p in BANKING_TITLE_PATTERNS):
        return None
    # Note: callers passing no tickers should rely on _is_banking_relevant
    if any(nk in t_low for nk in NOISE_KEYWORDS) and not _NPL_SEIZURE_EXEMPTION_RE.search(t):
        return "NOISE_FILTER_CLI21"
    return "NOT_BANKING_RELATED_CLI21"


def _is_banking_relevant(title: str, summary: str, detected_title_tickers: List[str]) -> bool:
    reason = _classify_noise_reason(title, summary)
    if reason is None:
        return True
    if reason == "NOT_BANKING_RELATED_CLI21" and detected_title_tickers:
        return True
    return False
EXCHANGE_LIMIT_MAP = {
    "HOSE": 0.07,
    "HNX": 0.10,
    "UPCOM": 0.15,
}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_parquet_atomic(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(path)


def _article_id_from_url(url: str) -> str:
    clean = str(url or "").strip().lower()
    return hashlib.md5(clean.encode("utf-8")).hexdigest()


def _domain_from_url(url: str) -> str:
    try:
        host = urlparse(str(url or "")).netloc.lower()
        return host.removeprefix("www.") or "unknown"
    except Exception:
        return "unknown"


def _infer_topic_code(title: str, summary: str) -> str:
    t_low = _normalize_live_prefix(title).lower()
    s_low = str(summary or "").lower()
    rules = (
        ("ASSET_QUALITY_NPL", r"\b(nợ xấu|thu hồi nợ|trích lập|dự phòng|npl|xử lý nợ|tài sản đảm bảo|phát mại|thu giữ|khoản nợ|rao bán)\b"),
        ("DIGITAL_RETAIL_ECOSYSTEM", r"\b(ngân hàng số|e-banking|mobile banking|thanh toán số|tài chính số|công ty ai|samsung pay|garmin pay|apple pay|trí tuệ nhân tạo|chuyển đổi số|core thẻ|thanh toán trực tuyến|vietqr|qr code|napas|fintech|tấn công mạng)\b"),
        ("GOVERNANCE_EXECUTIVE_LEGAL", r"\b(chủ tịch|tổng giám đốc|kế toán trưởng|hđqt|nhân sự|bổ nhiệm|miễn nhiệm|thôi việc|đhcđ|đhđcđ|giấy phép|văn phòng đại diện|trụ sở|khởi tố|pháp lý|xử phạt|thanh tra|thoái vốn)\b"),
        ("CREDIT_DEPOSIT_RATES", r"\b(lãi suất cho vay|lãi suất huy động|lãi suất tiết kiệm|room tín dụng|giảm lãi suất|tăng lãi suất)\b"),
        ("SBV_MONETARY_POLICY", r"\b(ngân hàng nhà nước|nhnn|lãi suất điều hành|tỷ giá|tín phiếu|omo|bơm\b.*\btỷ|hút ròng|sbv|fed|fomc|ecb|boj|lạm phát|cpi|chính sách tiền tệ|ngân hàng trung ương|quỹ tín dụng|hoán đổi ngoại tệ)\b"),
        ("EARNINGS_CAPITAL_DIVIDEND", r"\b(cổ tức|tăng vốn|lợi nhuận|bctc|kết quả kinh doanh|phát hành thêm|esop|mua lại|vay hợp vốn|khối ngoại|tự doanh|cổ phiếu|cổ đông|định giá|p/e|p/b)\b"),
    )
    for code, pat in rules:
        if re.search(pat, t_low):
            return code
    for code, pat in rules:
        if re.search(pat, s_low):
            return code
    return "CREDIT_DEPOSIT_RATES"


def _data_paths(data_root: Path) -> Dict[str, Path]:
    return {
        "duckdb": data_root / "banking_lakehouse.duckdb",
        "mdm_banks": data_root / "01_reference_mdm" / "entities" / "mdm_banks.parquet",
        "mdm_calendar": data_root / "01_reference_mdm" / "calendar" / "mdm_vn_trading_calendar.parquet",
        "dim_date": data_root / "04_gold_analytical" / "star_schema" / "dimensions" / "gold_dim_date.parquet",
        "silver_bars": data_root / "03_silver_curated" / "validated" / "market_bars_clean" / "silver_market_bars_clean.parquet",
        "gold_bars": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_bars.parquet",
        "gold_features": data_root / "04_gold_analytical" / "quant_feature_store" / "gold_fact_bank_features.parquet",
        "gold_indices": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_indices.parquet",
        "gold_flow": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_investor_flow.parquet",
        "silver_news": data_root / "03_silver_curated" / "validated" / "news_curated" / "silver_news_articles_enriched.parquet",
        "gold_news": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        "quarantine_news": data_root / "03_silver_curated" / "quarantine" / "quarantine_news_articles.parquet",
        "silver_macro": data_root / "03_silver_curated" / "validated" / "silver_macro_daily_aligned.parquet",
        "gold_macro": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_macro_daily.parquet",
    }


def _build_calendar_rows(start_dt: date, end_dt: date, dow_col: str) -> pd.DataFrame:
    rows = []
    cur = start_dt
    while cur <= end_dt:
        iso_dow = cur.isoweekday()  # 1=Mon..7=Sun
        is_wknd = 1 if iso_dow >= 6 else 0
        is_holiday = cur in FIXED_VN_HOLIDAYS_2027
        is_trading = 0 if (is_wknd or is_holiday) else 1
        status = "WEEKEND_CLOSED" if is_wknd else ("HOLIDAY_CLOSED" if is_holiday else "OPEN_TRADING_DAY")
        q = (cur.month - 1) // 3 + 1
        rows.append(
            {
                "date_id": cur,
                "year": cur.year,
                "quarter": q,
                "month": cur.month,
                "week_of_year": int(cur.isocalendar()[1]),
                "day_of_month": cur.day,
                dow_col: iso_dow,
                "quarter_label": f"{cur.year}-Q{q}",
                "month_label": f"{cur.year}-{cur.month:02d}",
                "is_trading_day": is_trading,
                "is_weekend": is_wknd,
                "session_status": status,
            }
        )
        cur += timedelta(days=1)
    return pd.DataFrame(rows)


def extend_calendars(paths: Dict[str, Path], target_end: date = CALENDAR_TARGET_END) -> Dict[str, int]:
    added: Dict[str, int] = {"mdm_calendar_added": 0, "dim_date_added": 0}
    for key, dow_col, out_key in (
        ("mdm_calendar", "day_of_week_iso", "mdm_calendar_added"),
        ("dim_date", "day_of_week", "dim_date_added"),
    ):
        pq_path = paths[key]
        df = pd.read_parquet(pq_path)
        existing_dates = pd.to_datetime(df["date_id"]).dt.date
        max_dt = existing_dates.max()
        if max_dt >= target_end:
            continue
        new_rows = _build_calendar_rows(max_dt + timedelta(days=1), target_end, dow_col)
        new_rows = new_rows[list(df.columns)]
        new_rows["date_id"] = pd.to_datetime(new_rows["date_id"]).dt.date
        merged = pd.concat([df, new_rows], ignore_index=True)
        merged["date_id"] = pd.to_datetime(merged["date_id"]).dt.date
        merged = merged.drop_duplicates(subset=["date_id"], keep="last").sort_values("date_id").reset_index(drop=True)
        _write_parquet_atomic(merged, pq_path)
        added[out_key] = len(merged) - len(df)
    return added


def _normalize_bar_units(df_raw: pd.DataFrame, exchange_map: Dict[str, str], timeframe: str) -> pd.DataFrame:
    df = df_raw.copy()
    for col in ("open", "high", "low", "close"):
        vals = pd.to_numeric(df[col], errors="coerce")
        is_raw_vnd = vals > 500.0
        df[f"{col}_vnd"] = vals.where(is_raw_vnd, vals * 1000.0)
        df[col] = (vals / 1000.0).where(is_raw_vnd, vals)
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).astype("int64")
    df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d %H:%M:%S")
    df["symbol"] = df["symbol"].astype(str).str.upper()
    df["ticker"] = df["symbol"]
    df["timeframe"] = timeframe
    df["resolution"] = timeframe
    df["exchange"] = df["symbol"].map(exchange_map).fillna("HOSE")
    df["daily_price_limit_pct"] = df["exchange"].map(EXCHANGE_LIMIT_MAP).fillna(0.07)
    df["trading_date"] = pd.to_datetime(df["timestamp"]).dt.date
    df["bar_time"] = pd.to_datetime(df["timestamp"])
    df["date_id"] = df["trading_date"]
    df["value"] = (df["close"] * df["volume"]) / 1_000_000.0
    df["is_anomaly"] = 0
    df["data_tier"] = "REAL_API"
    ingested_at = _now_iso()
    df["_ingested_at"] = ingested_at
    df["_source"] = "ENTRADE_API"
    df["_source_url"] = "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"
    df["_pipeline_version"] = "cli_21_v1"
    df["_payload_hash"] = [
        hashlib.md5(f"{s}|{tf}|{ts}|{c}|{v}".encode("utf-8")).hexdigest()
        for s, tf, ts, c, v in zip(df["symbol"], df["timeframe"], df["timestamp"], df["close"], df["volume"])
    ]
    df["_id"] = [
        hashlib.md5(f"{s}|{tf}|{ts}".encode("utf-8")).hexdigest()
        for s, tf, ts in zip(df["symbol"], df["timeframe"], df["timestamp"])
    ]
    return df


def resample_weekly_from_daily(df_daily: pd.DataFrame) -> pd.DataFrame:
    """Resample 1W OHLCV bars from 1D bars using Monday 15:00:00 convention."""
    if df_daily.empty:
        return pd.DataFrame()
    d = df_daily.copy()
    d["_dt"] = pd.to_datetime(d["timestamp"])
    d["_week_mon"] = d["_dt"].dt.normalize() - pd.to_timedelta(d["_dt"].dt.weekday, unit="D")
    d = d.sort_values(["symbol", "_dt"])

    agg = (
        d.groupby(["symbol", "_week_mon"], as_index=False)
        .agg(
            ticker=("ticker", "first"),
            exchange=("exchange", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            open_vnd=("open_vnd", "first"),
            high_vnd=("high_vnd", "max"),
            low_vnd=("low_vnd", "min"),
            close_vnd=("close_vnd", "last"),
            volume=("volume", "sum"),
            daily_price_limit_pct=("daily_price_limit_pct", "last"),
            data_tier=("data_tier", "last"),
        )
    )
    agg["timeframe"] = "1W"
    agg["resolution"] = "1W"
    agg["bar_time"] = agg["_week_mon"] + pd.Timedelta(hours=15)
    agg["timestamp"] = agg["bar_time"].dt.strftime("%Y-%m-%d %H:%M:%S")
    agg["trading_date"] = agg["_week_mon"].dt.date
    agg["date_id"] = agg["trading_date"]
    agg["value"] = (agg["close"] * agg["volume"]) / 1_000_000.0
    agg["is_anomaly"] = 0
    ingested_at = _now_iso()
    agg["_ingested_at"] = ingested_at
    agg["_source"] = "RESAMPLED_FROM_1D"
    agg["_source_url"] = "internal://resample/1D->1W"
    agg["_pipeline_version"] = "cli_21_v1"
    agg["_payload_hash"] = [
        hashlib.md5(f"{s}|1W|{ts}|{c}|{v}".encode("utf-8")).hexdigest()
        for s, ts, c, v in zip(agg["symbol"], agg["timestamp"], agg["close"], agg["volume"])
    ]
    agg["_id"] = [
        hashlib.md5(f"{s}|1W|{ts}".encode("utf-8")).hexdigest()
        for s, ts in zip(agg["symbol"], agg["timestamp"])
    ]
    return agg.drop(columns=["_week_mon"])


def _load_collector_module(rel_path: str, module_name: str):
    """Load a collector file directly to bypass package `__init__.py` eager imports."""
    pkg_name = "src.layer1_bronze_ingestion"
    if pkg_name not in sys.modules:
        pkg_stub = types.ModuleType(pkg_name)
        pkg_stub.__path__ = [str(REPO_ROOT / "src" / "layer1_bronze_ingestion")]
        sys.modules[pkg_name] = pkg_stub
    mod_path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(module_name, mod_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module {module_name} from {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def sync_market_bars_and_indices(
    paths: Dict[str, Path],
    symbols: List[str],
    exchange_map: Dict[str, str],
    skip_fetch: bool = False,
) -> Dict[str, int]:
    stats = {"bars_added": 0, "indices_added": 0, "bars_1w_updated": 0}
    if skip_fetch:
        return stats

    mc_mod = _load_collector_module("src/layer1_bronze_ingestion/market_collector.py", "da2_market_collector_standalone")
    mc = mc_mod.MarketCollector(timeout=15, max_retries=3)
    today_str = date.today().strftime("%Y-%m-%d")

    silver_df = pd.read_parquet(paths["silver_bars"])
    gold_df = pd.read_parquet(paths["gold_bars"])
    old_gold_len = len(gold_df)

    silver_cols = list(silver_df.columns)
    gold_cols = list(gold_df.columns)

    new_frames: List[pd.DataFrame] = []
    for tf in ("1D", "1H", "15m"):
        tf_rows = gold_df[gold_df["timeframe"] == tf]
        if not tf_rows.empty:
            max_dt = pd.to_datetime(tf_rows["bar_time"]).max().date()
            start_dt = max(max_dt - timedelta(days=2), date.today() - timedelta(days=90))
        else:
            start_dt = date.today() - timedelta(days=90)
        start_str = start_dt.strftime("%Y-%m-%d")
        print(f"  [MARKET] Fetching {tf} from {start_str} to {today_str} ({len(symbols)} banks)...")

        tf_fetched = 0
        for sym in symbols:
            try:
                raw = mc.fetch_bars(sym, start_str, today_str, timeframe=tf)
                if raw is not None and not raw.empty:
                    norm = _normalize_bar_units(raw, exchange_map, tf)
                    new_frames.append(norm)
                    tf_fetched += len(norm)
            except Exception as exc:
                print(f"    [WARN] {sym} {tf} failed: {exc}")
            time.sleep(0.05)
        print(f"  [MARKET] {tf}: fetched {tf_fetched:,} raw bars")

    if new_frames:
        incoming = pd.concat(new_frames, ignore_index=True)
        # Merge silver
        silver_merged = pd.concat([silver_df, incoming[silver_cols]], ignore_index=True)
        silver_merged["timestamp"] = pd.to_datetime(silver_merged["timestamp"]).dt.strftime("%Y-%m-%d %H:%M:%S")
        silver_merged = silver_merged.drop_duplicates(subset=["symbol", "timeframe", "timestamp"], keep="last")

        # Merge gold
        gold_merged = pd.concat([gold_df, incoming[gold_cols]], ignore_index=True)
        gold_merged["bar_time"] = pd.to_datetime(gold_merged["bar_time"])
        gold_merged = gold_merged.drop_duplicates(subset=["symbol", "timeframe", "bar_time"], keep="last")

        # Resample 1W from updated 1D bars (overwrite weeks from 2026-09-28 onward so all recent 1W stay consistent with 1D)
        d1_silver = silver_merged[silver_merged["timeframe"] == "1D"].copy()
        w1_resampled = resample_weekly_from_daily(d1_silver)
        if not w1_resampled.empty:
            cutoff_mon = pd.Timestamp("2026-09-28")
            w1_recent = w1_resampled[w1_resampled["bar_time"] >= cutoff_mon]
            stats["bars_1w_updated"] = len(w1_recent)

            silver_merged = silver_merged[
                ~((silver_merged["timeframe"] == "1W") & (pd.to_datetime(silver_merged["timestamp"]) >= cutoff_mon))
            ]
            silver_merged = pd.concat([silver_merged, w1_recent[silver_cols]], ignore_index=True)
            silver_merged = silver_merged.drop_duplicates(subset=["symbol", "timeframe", "timestamp"], keep="last")

            gold_merged = gold_merged[
                ~((gold_merged["timeframe"] == "1W") & (pd.to_datetime(gold_merged["bar_time"]) >= cutoff_mon))
            ]
            gold_merged = pd.concat([gold_merged, w1_recent[gold_cols]], ignore_index=True)
            gold_merged = gold_merged.drop_duplicates(subset=["symbol", "timeframe", "bar_time"], keep="last")

        silver_merged = silver_merged.sort_values(["symbol", "timeframe", "timestamp"]).reset_index(drop=True)
        gold_merged = gold_merged.sort_values(["symbol", "timeframe", "bar_time"]).reset_index(drop=True)

        _write_parquet_atomic(silver_merged, paths["silver_bars"])
        _write_parquet_atomic(gold_merged, paths["gold_bars"])
        stats["bars_added"] = len(gold_merged) - old_gold_len
        print(f"  [MARKET] Updated bars: {old_gold_len:,} -> {len(gold_merged):,} ({stats['bars_added']:+,})")

    # Benchmark indices
    idx_df = pd.read_parquet(paths["gold_indices"])
    old_idx_len = len(idx_df)
    max_idx_dt = pd.to_datetime(idx_df["trading_date"]).max().date()
    idx_start_str = (max_idx_dt - timedelta(days=5)).strftime("%Y-%m-%d")
    idx_frames = []
    for idx_code in MARKET_INDICES:
        try:
            raw_idx = mc.fetch_index_bars(idx_code, start_date=idx_start_str, end_date=today_str, timeframe="1D")
            if raw_idx is not None and not raw_idx.empty:
                raw_idx = raw_idx.copy()
                raw_idx["trading_date"] = pd.to_datetime(raw_idx["timestamp"]).dt.strftime("%Y-%m-%d")
                raw_idx["data_tier"] = "REAL_API"
                idx_frames.append(raw_idx[list(idx_df.columns)])
        except Exception as exc:
            print(f"    [WARN] index {idx_code} failed: {exc}")
    if idx_frames:
        idx_merged = pd.concat([idx_df] + idx_frames, ignore_index=True)
        idx_merged = idx_merged.drop_duplicates(subset=["symbol", "timeframe", "trading_date"], keep="last")
        idx_merged = idx_merged.sort_values(["symbol", "trading_date"]).reset_index(drop=True)
        _write_parquet_atomic(idx_merged, paths["gold_indices"])
        stats["indices_added"] = len(idx_merged) - old_idx_len
        print(f"  [INDICES] Updated: {old_idx_len:,} -> {len(idx_merged):,} ({stats['indices_added']:+,})")

    return stats


def sync_investor_flow(paths: Dict[str, Path], symbols: List[str], skip_fetch: bool = False) -> Dict[str, int]:
    if skip_fetch:
        return {"flow_added": 0}
    flow_df = pd.read_parquet(paths["gold_flow"])
    old_len = len(flow_df)
    if_mod = _load_collector_module("src/layer1_bronze_ingestion/investor_flow_collector.py", "da2_investor_flow_standalone")
    col = if_mod.InvestorFlowCollector(timeout=15, delay=0.12)
    new_df = col.collect_all_flows(symbols=symbols, page_size=20)
    if new_df is not None and not new_df.empty:
        new_df = new_df.copy()
        for c in flow_df.columns:
            if c not in new_df.columns:
                new_df[c] = None
        new_df = new_df[list(flow_df.columns)]
        merged = pd.concat([flow_df, new_df], ignore_index=True)
        merged = merged.drop_duplicates(subset=["symbol", "trading_date"], keep="last")
        merged = merged.sort_values(["symbol", "trading_date"]).reset_index(drop=True)
        _write_parquet_atomic(merged, paths["gold_flow"])
        added = len(merged) - old_len
        print(f"  [FLOW] Updated: {old_len:,} -> {len(merged):,} ({added:+,})")
        return {"flow_added": added}
    return {"flow_added": 0}


def sync_news(paths: Dict[str, Path], symbols: List[str], skip_fetch: bool = False) -> Dict[str, int]:
    if skip_fetch:
        return {"news_added": 0, "news_quarantined": 0}

    silver_df = pd.read_parquet(paths["silver_news"])
    gold_df = pd.read_parquet(paths["gold_news"])
    quar_df = pd.read_parquet(paths["quarantine_news"])

    seen_ids = set(silver_df["article_id"].astype(str)).union(set(quar_df["article_id"].astype(str)))
    seen_titles = {_normalize_title_key(t) for t in silver_df["title"].astype(str) if _normalize_title_key(t)}
    old_gold_len = len(gold_df)
    old_quar_len = len(quar_df)

    nc_mod = _load_collector_module("src/layer1_bronze_ingestion/news_collector.py", "da2_news_collector_standalone")
    CAFEF_RSS_ENDPOINTS = nc_mod.CAFEF_RSS_ENDPOINTS
    crawler = nc_mod.NewsCrawler(timeout=15, max_retries=2)
    raw_items: List[Dict[str, Any]] = []
    for tag, rss_url in CAFEF_RSS_ENDPOINTS:
        try:
            items = crawler.fetch_rss_feed(rss_url, source_tag=tag)
            raw_items.extend(items or [])
        except Exception as exc:
            print(f"    [WARN] RSS {tag} failed: {exc}")
    try:
        vneco_items = crawler.crawl_vneconomy_banking(max_pages=1)
        raw_items.extend(vneco_items or [])
    except Exception as exc:
        print(f"    [WARN] VnEconomy failed: {exc}")

    bank_set = set(s.upper() for s in symbols)
    silver_new: List[Dict[str, Any]] = []
    gold_new: List[Dict[str, Any]] = []
    quar_new: List[Dict[str, Any]] = []
    now_str = _now_iso()

    for it in raw_items:
        url = _normalize_news_url(it.get("url") or it.get("link") or "")
        title = str(it.get("title") or "").strip()
        if not url or not title:
            continue
        aid = _article_id_from_url(url)
        if aid in seen_ids:
            continue
        seen_ids.add(aid)

        summary = str(it.get("summary") or it.get("description") or "").strip()
        content = str(it.get("content") or summary).strip()
        pub_raw = str(it.get("published_at") or "").strip()
        pub_dt = pd.to_datetime(pub_raw, errors="coerce")
        if pd.isna(pub_dt):
            pub_dt = pd.Timestamp.now()
        pub_str = pub_dt.strftime("%Y-%m-%d %H:%M:%S")
        pub_date = pub_dt.date()

        src_domain = _domain_from_url(url)
        src_name = src_domain.split(".")[0]
        img = str(it.get("image_url") or "")
        title_key = _normalize_title_key(title)
        if title_key and title_key in seen_titles:
            quar_new.append(
                {
                    "article_id": aid,
                    "symbol": "SECTOR",
                    "published_at": pub_str,
                    "title": title,
                    "summary": summary,
                    "url": url,
                    "source": src_domain,
                    "image_url": img,
                    "salience_score": 0.1,
                    "quarantine_reason": "CROSS_SOURCE_DUPLICATE",
                    "quarantined_at": now_str,
                }
            )
            continue

        title_tickers = _detect_bank_tickers_strict(title, "", bank_set)
        detected = title_tickers or _detect_bank_tickers_strict(title, summary, bank_set)

        if not _is_banking_relevant(title, summary, title_tickers):
            q_reason = _classify_noise_reason(title, summary) or "NOT_BANKING_RELATED_CLI21"
            quar_new.append(
                {
                    "article_id": aid,
                    "symbol": title_tickers[0] if title_tickers else "SECTOR",
                    "published_at": pub_str,
                    "title": title,
                    "summary": summary,
                    "url": url,
                    "source": src_domain,
                    "image_url": img,
                    "salience_score": 0.1,
                    "quarantine_reason": q_reason,
                    "quarantined_at": now_str,
                }
            )
            continue

        if title_key:
            seen_titles.add(title_key)

        primary = detected[0] if detected else "SECTOR"
        inferred = ",".join(detected) if detected else "SECTOR"
        topic = _infer_topic_code(title, summary)
        stream = crawler.classify_stream(title, summary)
        salience = 0.8 if detected else 0.55

        silver_new.append(
            {
                "article_id": aid,
                "title": title,
                "published_at": pub_str,
                "published_date": pub_date,
                "summary": summary,
                "content": content,
                "url": url,
                "source": src_name,
                "source_domain": src_domain,
                "image_url": img,
                "stream_type": stream,
                "inferred_tickers": inferred,
                "primary_ticker": primary,
                "banking_topic_code": topic,
                "salience_score": salience,
                "is_quant_relevant": 1,
                "simhash_64": hashlib.md5(title.lower().encode("utf-8")).hexdigest()[:16],
                "sentiment_score": 0.0,
                "sentiment_label": "NEUTRAL",
                "sentiment_confidence": 0.5,
                "_ingested_at": now_str,
            }
        )
        gold_new.append(
            {
                "article_id": aid,
                "symbol": primary,
                "inferred_tickers": inferred,
                "banking_topic_code": topic,
                "title": title,
                "published_time": pub_dt.to_pydatetime().replace(tzinfo=None),
                "date_id": pub_date,
                "summary": summary,
                "content": content,
                "url": url,
                "source_domain": src_domain,
                "image_url": img,
                "stream_type": stream,
                "salience_score": salience,
                "is_quant_relevant": 1,
                "sentiment_score": 0.0,
                "sentiment_label": "NEUTRAL",
                "sentiment_confidence": 0.5,
            }
        )

    if silver_new:
        s_merged = pd.concat([silver_df, pd.DataFrame(silver_new)[list(silver_df.columns)]], ignore_index=True)
        s_merged = s_merged.drop_duplicates(subset=["article_id"], keep="last")
        _write_parquet_atomic(s_merged, paths["silver_news"])
    if gold_new:
        g_merged = pd.concat([gold_df, pd.DataFrame(gold_new)[list(gold_df.columns)]], ignore_index=True)
        g_merged = g_merged.drop_duplicates(subset=["article_id", "symbol"], keep="last")
        _write_parquet_atomic(g_merged, paths["gold_news"])
    if quar_new:
        q_merged = pd.concat([quar_df, pd.DataFrame(quar_new)[list(quar_df.columns)]], ignore_index=True)
        q_merged = q_merged.drop_duplicates(subset=["article_id"], keep="last")
        _write_parquet_atomic(q_merged, paths["quarantine_news"])

    print(f"  [NEWS] Added gold: +{len(gold_new):,} ({old_gold_len:,} -> {old_gold_len + len(gold_new):,}) | quarantine: +{len(quar_new):,} ({old_quar_len:,} -> {old_quar_len + len(quar_new):,})")
    return {"news_added": len(gold_new), "news_quarantined": len(quar_new)}


def _fetch_yahoo_vnd_series(timeout: int = 10) -> List[Tuple[str, float]]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    series: List[Tuple[str, float]] = []
    try:
        resp = requests.get(YAHOO_FX_URL, headers=headers, timeout=timeout)
        if resp.status_code == 200:
            res = resp.json()["chart"]["result"][0]
            ts_list = res.get("timestamp", [])
            closes = res["indicators"]["quote"][0].get("close", [])
            by_date: Dict[str, float] = {}
            for ts, val in zip(ts_list, closes):
                if val is not None and float(val) > 10000:
                    dt_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                    by_date[dt_str] = round(float(val), 1)
            series = sorted(by_date.items(), key=lambda x: x[0])
    except Exception as exc:
        print(f"    [WARN] Yahoo VND=X failed: {exc}")
    return series


def _fetch_vcb_json_usd_sell(timeout: int = 10) -> Tuple[Optional[str], Optional[float], str]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    try:
        resp = requests.get(VCB_JSON_FX_URL, headers=headers, timeout=timeout)
        if resp.status_code == 200:
            payload = resp.json()
            for row in payload.get("Data", []):
                if str(row.get("currencyCode", "")).upper() == "USD":
                    sell = float(str(row.get("sell", "")).replace(",", ""))
                    dt_raw = str(payload.get("Date") or payload.get("UpdatedDate") or "")[:10]
                    if re.match(r"^\d{4}-\d{2}-\d{2}$", dt_raw) and sell > 10000:
                        return dt_raw, sell, "VCB_JSON_API"
    except Exception as exc:
        print(f"    [WARN] VCB JSON API failed: {exc}")

    # Fallback: Yahoo Finance VND=X
    yahoo_series = _fetch_yahoo_vnd_series(timeout=timeout)
    if yahoo_series:
        dt_str, val = yahoo_series[-1]
        return dt_str, round(val, 2), "YAHOO_VND_X"
    return None, None, "NONE"


def _fetch_wichart_interbank_on(timeout: int = 10) -> Optional[float]:
    try:
        resp = requests.get(WICHART_LSLNH_URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=timeout)
        if resp.status_code == 200:
            payload = resp.json()
            idx_vals = payload.get("titleIndex") or []
            if idx_vals:
                val = float(str(idx_vals[0]).replace(",", "."))
                if 0.0 <= val <= 40.0:
                    return val
    except Exception as exc:
        print(f"    [WARN] Wichart LSLNH failed: {exc}")
    return None


def sync_macro(paths: Dict[str, Path], target_end: date = CALENDAR_TARGET_END, skip_fetch: bool = False) -> Dict[str, Any]:
    silver_df = pd.read_parquet(paths["silver_macro"])
    gold_df = pd.read_parquet(paths["gold_macro"])
    old_gold_len = len(gold_df)

    fx_date, fx_sell, fx_source = (None, None, "SKIPPED")
    yahoo_series: List[Tuple[str, float]] = []
    fx_central = None
    ib_on = None
    if not skip_fetch:
        fx_date, fx_sell, fx_source = _fetch_vcb_json_usd_sell()
        yahoo_series = _fetch_yahoo_vnd_series()
        if yahoo_series:
            fx_central = yahoo_series[-1][1]
        ib_on = _fetch_wichart_interbank_on()
        print(f"  [MACRO] FX_SELL={fx_sell} ({fx_source} @ {fx_date}) | FX_CENTRAL={fx_central} (Yahoo) | Interbank O/N={ib_on}")

    # Extend rows through target_end (2027-05-31) by forward-filling last known values
    silver_df["date"] = pd.to_datetime(silver_df["date"]).dt.strftime("%Y-%m-%d")
    gold_df["date"] = pd.to_datetime(gold_df["date"]).dt.strftime("%Y-%m-%d")

    max_macro_dt = pd.to_datetime(gold_df["date"]).max().date()
    added_rows = 0
    if max_macro_dt < target_end:
        cal_df = pd.read_parquet(paths["mdm_calendar"])
        cal_df["date_id"] = pd.to_datetime(cal_df["date_id"]).dt.date
        cal_map = cal_df.set_index("date_id")["is_trading_day"].to_dict()

        last_s = silver_df.sort_values("date").iloc[-1].to_dict()
        last_g = gold_df.sort_values("date").iloc[-1].to_dict()
        ext_s, ext_g = [], []
        cur = max_macro_dt + timedelta(days=1)
        now_str = _now_iso()
        while cur <= target_end:
            d_str = cur.strftime("%Y-%m-%d")
            rs = dict(last_s)
            rs["date"] = d_str
            rs["_aligned_at"] = now_str
            ext_s.append(rs)

            rg = dict(last_g)
            rg["date"] = d_str
            rg["date_key"] = int(cur.strftime("%Y%m%d"))
            rg["year"] = cur.year
            rg["quarter"] = (cur.month - 1) // 3 + 1
            rg["month"] = cur.month
            rg["is_trading_day"] = int(cal_map.get(cur, 1 if cur.isoweekday() <= 5 else 0))
            ext_g.append(rg)
            cur += timedelta(days=1)

        silver_df = pd.concat([silver_df, pd.DataFrame(ext_s)[list(silver_df.columns)]], ignore_index=True)
        gold_df = pd.concat([gold_df, pd.DataFrame(ext_g)[list(gold_df.columns)]], ignore_index=True)
        added_rows = len(ext_g)

    # Update fetched FX / interbank values and recompute spread consistently
    min_fx_touch = None
    if yahoo_series:
        recent_yahoo = [(d, v) for d, v in yahoo_series if d >= "2026-12-14"]
        if recent_yahoo:
            min_fx_touch = recent_yahoo[0][0]
            for d_str, val in recent_yahoo:
                for df in (silver_df, gold_df):
                    m = df["date"] == d_str
                    if m.any():
                        df.loc[m, "usd_vnd_central"] = val
            last_y_date, last_y_val = recent_yahoo[-1]
            for df in (silver_df, gold_df):
                m_fut = df["date"] >= last_y_date
                if m_fut.any():
                    df.loc[m_fut, "usd_vnd_central"] = last_y_val

    if fx_date and fx_sell is not None:
        min_fx_touch = fx_date if (min_fx_touch is None or fx_date < min_fx_touch) else min_fx_touch
        for df in (silver_df, gold_df):
            m = df["date"] >= fx_date
            if m.any():
                df.loc[m, "usd_vnd_vcb_sell"] = fx_sell

    if min_fx_touch is not None:
        now_str = _now_iso()
        silver_m = silver_df["date"] >= min_fx_touch
        if silver_m.any():
            silver_df.loc[silver_m, "usd_vnd_spread"] = silver_df.loc[silver_m, "usd_vnd_vcb_sell"] - silver_df.loc[silver_m, "usd_vnd_central"]
            silver_df.loc[silver_m, "_aligned_at"] = now_str
        gold_m = gold_df["date"] >= min_fx_touch
        if gold_m.any():
            gold_df.loc[gold_m, "usd_vnd_spread"] = gold_df.loc[gold_m, "usd_vnd_vcb_sell"] - gold_df.loc[gold_m, "usd_vnd_central"]

    today_str = date.today().strftime("%Y-%m-%d")
    if ib_on is not None:
        for df in (silver_df, gold_df):
            m = df["date"] >= today_str
            if m.any():
                df.loc[m, "interbank_on"] = ib_on

    silver_df = silver_df.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
    gold_df = gold_df.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
    _write_parquet_atomic(silver_df, paths["silver_macro"])
    _write_parquet_atomic(gold_df, paths["gold_macro"])
    print(f"  [MACRO] Updated: {old_gold_len:,} -> {len(gold_df):,} ({added_rows:+,} calendar extension rows)")
    return {"macro_rows_added": added_rows, "fx_source": fx_source, "fx_date": fx_date, "fx_sell": fx_sell, "fx_central": fx_central, "interbank_on": ib_on}


def sync_bank_features(paths: Dict[str, Path]) -> Dict[str, int]:
    """Synchronize `gold.fact_bank_features` with updated `gold.fact_market_bars` and macro."""
    feat_path = paths["gold_features"]
    old_df = pd.read_parquet(feat_path)
    old_len = len(old_df)
    cols = list(old_df.columns)

    bars_df = pd.read_parquet(paths["gold_bars"])
    # Find bars missing from features (or in recent 1W/1D/1H/15m overlap)
    cutoff_map = {
        "1D": pd.Timestamp("2026-12-12"),
        "1W": pd.Timestamp("2026-09-28"),
        "1H": pd.Timestamp("2026-10-07"),
        "15m": pd.Timestamp("2026-10-03"),
    }
    keep_mask = pd.Series(True, index=old_df.index)
    old_ts = pd.to_datetime(old_df["timestamp"])
    for tf, cut in cutoff_map.items():
        keep_mask &= ~((old_df["timeframe"] == tf) & (old_ts >= cut))
    retained = old_df.loc[keep_mask].copy()

    # Latest fundamental snapshot per symbol from existing features
    fund_cols = [
        "year", "quarter", "equity", "total_assets", "customer_deposits", "customer_loans",
        "loan_loss_reserve", "net_profit", "net_profit_ttm", "profit_before_tax",
        "net_interest_income", "net_interest_income_ttm", "roe", "roa", "nim", "ldr",
        "equity_ratio", "publish_time", "auditor_name", "audit_opinion_type", "is_big4_audited",
    ]
    latest_fund = (
        old_df.sort_values("timestamp")
        .groupby("symbol", as_index=False)[fund_cols]
        .last()
    )

    macro_df = pd.read_parquet(paths["gold_macro"])
    macro_latest = macro_df.sort_values("date").iloc[-1]
    macro_map = {
        "vn10y_yield": float(macro_latest["vn10y"]) if pd.notna(macro_latest.get("vn10y")) else None,
        "yield_slope_10_2": float(macro_latest["yield_slope_10_2"]) if pd.notna(macro_latest.get("yield_slope_10_2")) else None,
        "is_yield_inverted": bool(macro_latest["is_yield_inverted"]) if pd.notna(macro_latest.get("is_yield_inverted")) else False,
        "slope_confidence": macro_latest.get("slope_confidence"),
        "refinancing_rate": float(macro_latest["refinancing_rate"]) if pd.notna(macro_latest.get("refinancing_rate")) else None,
        "interbank_on": float(macro_latest["interbank_on"]) if pd.notna(macro_latest.get("interbank_on")) else None,
        "usd_vnd_central": float(macro_latest["usd_vnd_central"]) if pd.notna(macro_latest.get("usd_vnd_central")) else None,
    }

    now_tz = pd.Timestamp.now(tz="Asia/Saigon")
    new_frames: List[pd.DataFrame] = []
    bars_df["bar_time"] = pd.to_datetime(bars_df["bar_time"])

    for tf, cut in cutoff_map.items():
        # Include 30 extra bars prior to cutoff for accurate rolling indicators
        tf_bars = bars_df[bars_df["timeframe"] == tf].sort_values(["symbol", "bar_time"]).copy()
        if tf_bars.empty:
            continue
        hist_window = tf_bars[tf_bars["bar_time"] >= (cut - pd.Timedelta(days=60))].copy()
        if hist_window.empty:
            continue
        g = hist_window.groupby("symbol", group_keys=False)
        hist_window["log_return"] = g["close"].apply(lambda s: (s / s.shift(1)).apply(lambda x: float("nan") if pd.isna(x) or x <= 0 else __import__("math").log(x)))
        hist_window["volatility_20"] = g["log_return"].apply(lambda s: s.rolling(20, min_periods=5).std() * (252.0 ** 0.5))
        tp = (hist_window["high"] + hist_window["low"] + hist_window["close"]) / 3.0
        hist_window["_tpv"] = tp * hist_window["volume"]
        hist_window["vwap"] = g["_tpv"].apply(lambda s: s.rolling(20, min_periods=1).sum()) / g["volume"].apply(lambda s: s.rolling(20, min_periods=1).sum()).replace(0, float("nan"))
        hist_window["bb_middle"] = g["close"].apply(lambda s: s.rolling(20, min_periods=5).mean())
        bb_std = g["close"].apply(lambda s: s.rolling(20, min_periods=5).std())
        hist_window["bb_upper"] = hist_window["bb_middle"] + 2.0 * bb_std
        hist_window["bb_lower"] = hist_window["bb_middle"] - 2.0 * bb_std
        hist_window["bb_bandwidth"] = (hist_window["bb_upper"] - hist_window["bb_lower"]) / hist_window["bb_middle"].replace(0, float("nan"))

        recent = hist_window[hist_window["bar_time"] >= cut].drop(columns=["_tpv"]).copy()
        if recent.empty:
            continue
        recent["feature_time"] = recent["bar_time"]
        recent["timestamp"] = recent["bar_time"]
        recent["date_id"] = pd.to_datetime(recent["date_id"]).dt.date
        recent["news_count_7d"] = 0.0
        recent["sentiment_score_weighted"] = None
        recent["sentiment_confidence_avg"] = None
        recent["_calculated_at"] = now_tz
        for mk, mv in macro_map.items():
            recent[mk] = mv
        recent = recent.merge(latest_fund, on="symbol", how="left")
        new_frames.append(recent[cols])

    if new_frames:
        merged = pd.concat([retained] + new_frames, ignore_index=True)
        merged["timestamp"] = pd.to_datetime(merged["timestamp"])
        merged = merged.drop_duplicates(subset=["symbol", "timeframe", "timestamp"], keep="last")
        merged = merged.sort_values(["symbol", "timeframe", "timestamp"]).reset_index(drop=True)
        _write_parquet_atomic(merged, feat_path)
        added = len(merged) - old_len
        print(f"  [FEATURES] Updated gold.fact_bank_features: {old_len:,} -> {len(merged):,} ({added:+,})")
        return {"features_added": added}
    return {"features_added": 0}


def materialize_updated_tables_to_duckdb(paths: Dict[str, Path], materialize_all_updated: bool = False) -> None:
    dconn = duckdb.connect(str(paths["duckdb"]))
    dconn.execute("SET max_memory = '1024MB';")
    dconn.execute("SET threads = 2;")
    dconn.execute("SET preserve_insertion_order = false;")
    try:
        # Local DuckDB uses VIEWs pointing to Parquet except gold.fact_macro_daily (BASE TABLE)
        # VM DuckDB uses self-contained BASE TABLEs for all updated tables.
        targets = [
            ("mdm", "vn_trading_calendar", paths["mdm_calendar"]),
            ("gold", "dim_date", paths["dim_date"]),
            ("silver", "market_bars_clean", paths["silver_bars"]),
            ("gold", "fact_market_bars", paths["gold_bars"]),
            ("gold", "fact_bank_features", paths["gold_features"]),
            ("gold", "fact_market_indices", paths["gold_indices"]),
            ("gold", "fact_investor_flow", paths["gold_flow"]),
            ("silver", "news_articles_enriched", paths["silver_news"]),
            ("gold", "fact_news_signals", paths["gold_news"]),
            ("quarantine", "news_articles", paths["quarantine_news"]),
            ("silver", "macro_daily_aligned", paths["silver_macro"]),
            ("gold", "fact_macro_daily", paths["gold_macro"]),
        ]
        for sch, tbl, pq_path in targets:
            esc = pq_path.as_posix()
            if materialize_all_updated or (sch == "gold" and tbl == "fact_macro_daily"):
                row = dconn.execute(
                    "SELECT table_type FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
                    [sch, tbl],
                ).fetchone()
                if row is not None:
                    if row[0] == "VIEW":
                        dconn.execute(f"DROP VIEW IF EXISTS {sch}.{tbl};")
                    else:
                        dconn.execute(f"DROP TABLE IF EXISTS {sch}.{tbl};")
                dconn.execute(f"CREATE TABLE {sch}.{tbl} AS SELECT * FROM read_parquet('{esc}');")
    finally:
        dconn.close()


def verify_integrity(paths: Dict[str, Path], prev_counts: Dict[str, int], prev_size: int, materialize_duckdb: bool = False) -> Dict[str, Any]:
    errors: List[str] = []
    db_path = paths["duckdb"]
    if not db_path.exists():
        return {"ok": False, "errors": [f"Missing DuckDB file: {db_path}"]}
    cur_size = db_path.stat().st_size
    if prev_size > 0 and cur_size < int(prev_size * 0.90):
        errors.append(f"DuckDB shrank unexpectedly: {cur_size} < 90% of {prev_size}")

    con = duckdb.connect(str(db_path), read_only=True)
    new_counts: Dict[str, int] = {}
    try:
        banks_cnt = con.execute("SELECT count(*) FROM mdm.banks").fetchone()[0]
        if banks_cnt != 28:
            errors.append(f"Expected mdm.banks == 28, got {banks_cnt}")

        check_tables = [
            ("gold.fact_market_bars", "symbol", "bar_time"),
            ("gold.fact_market_indices", "symbol", "trading_date"),
            ("gold.fact_investor_flow", "symbol", "trading_date"),
            ("gold.fact_news_signals", "article_id", "date_id"),
            ("gold.fact_macro_daily", "date", "date_key"),
            ("mdm.vn_trading_calendar", "date_id", "year"),
        ]
        for full, pk1, pk2 in check_tables:
            cnt = con.execute(f"SELECT count(*) FROM {full}").fetchone()[0]
            new_counts[full] = cnt
            prev = prev_counts.get(full, 0)
            if cnt < prev:
                errors.append(f"Row regression on {full}: {cnt} < {prev}")
            n_null = con.execute(f"SELECT count(*) FROM {full} WHERE {pk1} IS NULL OR {pk2} IS NULL").fetchone()[0]
            if n_null > 0:
                errors.append(f"NULL PKs in {full} ({pk1}/{pk2}): {n_null}")

        if materialize_duckdb:
            bad_views = con.execute("""
                SELECT table_schema || '.' || table_name
                FROM information_schema.tables
                WHERE table_type = 'VIEW'
                  AND (table_schema || '.' || table_name) IN (
                      'gold.fact_market_bars', 'gold.fact_market_indices',
                      'gold.fact_investor_flow', 'gold.fact_news_signals',
                      'gold.fact_macro_daily', 'mdm.vn_trading_calendar'
                  )
            """).fetchall()
            if bad_views:
                errors.append(f"Expected BASE TABLEs after materialization, got VIEWs: {[r[0] for r in bad_views]}")
    finally:
        con.close()

    return {"ok": len(errors) == 0, "errors": errors, "counts": new_counts, "db_size_bytes": cur_size}


def main() -> int:
    parser = argparse.ArgumentParser(description="Lightweight Incremental Daily Sync for DA2 Lakehouse")
    parser.add_argument("--data-root", type=str, default=os.getenv("LAKEHOUSE_DATA_ROOT", r"F:\DA2\storage\data"))
    parser.add_argument("--skip-fetch", action="store_true")
    parser.add_argument("--materialize-duckdb", action="store_true")
    parser.add_argument("--summary-json", type=str, default="")
    args = parser.parse_args()

    t0 = time.time()
    data_root = Path(args.data_root)
    paths = _data_paths(data_root)

    con_pre = duckdb.connect(str(paths["duckdb"]), read_only=True)
    prev_size = paths["duckdb"].stat().st_size
    prev_counts = {}
    for tbl in (
        "gold.fact_market_bars",
        "gold.fact_market_indices",
        "gold.fact_investor_flow",
        "gold.fact_news_signals",
        "gold.fact_macro_daily",
        "mdm.vn_trading_calendar",
    ):
        prev_counts[tbl] = con_pre.execute(f"SELECT count(*) FROM {tbl}").fetchone()[0]
    banks_df = con_pre.execute("SELECT ticker, current_exchange FROM mdm.banks WHERE ticker != 'SECTOR' ORDER BY ticker").fetchdf()
    con_pre.close()

    symbols = [str(s).upper() for s in banks_df["ticker"].tolist()]
    exchange_map = {str(r["ticker"]).upper(): str(r["current_exchange"]).upper() for _, r in banks_df.iterrows()}

    print("=" * 72)
    print(f"CLI 21: INCREMENTAL SYNC | root={data_root} | banks={len(symbols)} | materialize={args.materialize_duckdb}")
    print("=" * 72)

    s0 = extend_calendars(paths)
    s1 = sync_market_bars_and_indices(paths, symbols, exchange_map, skip_fetch=args.skip_fetch)
    s2 = sync_investor_flow(paths, symbols, skip_fetch=args.skip_fetch)
    s3 = sync_news(paths, symbols, skip_fetch=args.skip_fetch)
    s4 = sync_macro(paths, skip_fetch=args.skip_fetch)
    s5 = sync_bank_features(paths)

    materialize_updated_tables_to_duckdb(paths, materialize_all_updated=args.materialize_duckdb)
    gate = verify_integrity(paths, prev_counts, prev_size, materialize_duckdb=args.materialize_duckdb)

    summary = {
        "status": "ok" if gate["ok"] else "failed",
        "finished_at": _now_iso(),
        "duration_sec": round(time.time() - t0, 2),
        "stage0_calendar": s0,
        "stage1_market": s1,
        "stage2_flow": s2,
        "stage3_news": s3,
        "stage4_macro": s4,
        "stage5_features": s5,
        "total_new_rows": (
            s0["mdm_calendar_added"]
            + s1["bars_added"]
            + s1["indices_added"]
            + s2["flow_added"]
            + s3["news_added"]
            + s4["macro_rows_added"]
        ),
        "integrity_gate": gate,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.summary_json:
        out_p = Path(args.summary_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    return 0 if gate["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
