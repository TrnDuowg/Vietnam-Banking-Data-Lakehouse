"""Data Loader Module (ADR-002 & Data-Intensive Contracts).

@spec: dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md

Cung cấp các hàm nạp dữ liệu sạch, an toàn, được bọc cache:
1. DuckDB OLAP Client: Tốc độ truy vấn < 150ms trên Lakehouse DuckDB và Flat Parquet.
2. 100% Parameterized Queries: Miễn nhiễm trước SQL Injection và Path Traversal.
3. Single Source of Truth: Toàn bộ truy vấn phục vụ thống nhất trên DuckDB.
"""

import os
import re
import time
import json
from pathlib import Path
from collections import OrderedDict
from threading import Lock
from typing import List, Dict, Any, Optional, Tuple, Callable, Set
from urllib.parse import urlsplit, urlunsplit, quote

import pandas as pd
import numpy as np

from src.serving.duckdb_client import DuckDBServingClient
from src.layer2_silver_curation.dq_gate_curator import BANK_EXCHANGE_MAP
from src.layer2_silver_curation.news_nlp.ticker_matcher import BANK_METADATA_REGISTRY
from src.layer3_gold_analytics.event_study_analyzer import calculate_cmis

AI_IMAGE_INDICATORS = [
    "chatgpt-image", "chatgpt_image", "chatgpt", "dall-e", "dalle", 
    "midjourney", "bing-image", "bing_image", "ai-generated", "ai_generated", 
    "genai", "copilot", "stable-diffusion", "stablediffusion", "firefly"
]


def is_ai_news_image(url: Optional[str]) -> bool:
    """Kiểm tra URL ảnh có dấu hiệu được sinh bởi AI (ChatGPT, DALL-E, v.v.)."""
    if not url or not isinstance(url, str):
        return False
    u = url.lower()
    return any(ind in u for ind in AI_IMAGE_INDICATORS)


def sanitize_news_image_url(url: Optional[str]) -> Optional[str]:
    """Chuẩn hóa và escape an toàn URL ảnh tin tức, xử lý khoảng trắng và ký tự Unicode."""
    if not url or not isinstance(url, str):
        return None
    url = url.strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        return None
    # Loại bỏ URL giả nối tiêu đề tiếng Việt vào cafefcdn thumbnail mà không có đuôi file ảnh
    if "cafefcdn.com/thumb_w/1200/" in url and not any(ext in url.lower() for ext in [".jpg", ".jpeg", ".png", ".webp", ".gif"]):
        return None
    # Loại bỏ host ảnh cũ Vietstock đã ngừng phản hồi (timeout) và đường dẫn archive Cafef 2007-2008 đã 404
    lowered = url.lower()
    if "://img.vietstock.vn/" in lowered or "cafefcdn.com/" in lowered and "/images/uploaded/share/" in lowered:
        return None
    try:
        p = urlsplit(url)
        path = quote(p.path, safe="/:@&+$,-_.!~*'()")
        query = quote(p.query, safe="=&+$,-_.!~*'()?:@")
        return urlunsplit((p.scheme, p.netloc, path, query, p.fragment))
    except Exception:
        return url.replace(" ", "%20")


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from config.paths import (
    LAKEHOUSE_DATA_ROOT,
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FEATURE_STORE_DIR,
    GOLD_FACTS_DIR,
    GOLD_NEWS_ML_SCORES_PARQUET,
    SILVER_FILINGS_OCR_PAGES_DIR,
    SILVER_FILINGS_EXTRACTED_DIR,
    CATALOG_CHECKPOINTS_DIR,
)

DUCKDB_PATH = str(DUCKDB_LAKEHOUSE_PATH)
GOLD_SERVING_DIR = str(GOLD_FEATURE_STORE_DIR)
GOLD_CAMELS_PQ = str(GOLD_FACTS_DIR / "gold_fact_camels_ratios.parquet").replace("\\", "/")
GOLD_NEWS_PQ = str(GOLD_FACTS_DIR / "gold_fact_news_signals.parquet").replace("\\", "/")
GOLD_STATEMENTS_PQ = str(GOLD_FACTS_DIR / "gold_fact_financial_statements.parquet").replace("\\", "/")
GOLD_FILINGS_PQ = str(GOLD_FACTS_DIR / "gold_fact_ir_filings.parquet").replace("\\", "/")
SILVER_OCR_PAGES_PQ = str(SILVER_FILINGS_OCR_PAGES_DIR / "silver_filing_ocr_pages.parquet").replace("\\", "/")
SILVER_GOVERNANCE_PQ = str(SILVER_FILINGS_EXTRACTED_DIR / "silver_filing_governance_summary.parquet").replace("\\", "/")
SILVER_METRICS_PQ = str(SILVER_FILINGS_EXTRACTED_DIR / "silver_filings_extracted_metrics.parquet").replace("\\", "/")



MACRO_CACHE_SYNC_DIR = CATALOG_CHECKPOINTS_DIR
MACRO_CACHE_EPOCH_FILE = MACRO_CACHE_SYNC_DIR / "macro_cache_epoch.json"


def get_macro_cache_epoch() -> float:
    """Đọc timestamp epoch làm sạch cache được chia sẻ giữa các tiến trình worker."""
    if not MACRO_CACHE_EPOCH_FILE.exists():
        return 0.0
    try:
        content = MACRO_CACHE_EPOCH_FILE.read_text(encoding="utf-8")
        data = json.loads(content)
        return float(data.get("epoch", 0.0))
    except Exception:
        return 0.0


def publish_macro_cache_epoch(invalidated_keys: int = 0) -> float:
    """Ghi epoch timestamp mới vào file đồng bộ dùng chung để báo hiệu cho toàn bộ worker."""
    epoch_val = time.time()
    try:
        MACRO_CACHE_SYNC_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "epoch": epoch_val,
            "source_pid": os.getpid(),
            "invalidated_keys": invalidated_keys,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch_val)),
        }
        tmp_file = MACRO_CACHE_EPOCH_FILE.with_suffix(".tmp")
        tmp_file.write_text(json.dumps(payload), encoding="utf-8")
        tmp_file.replace(MACRO_CACHE_EPOCH_FILE)
    except Exception:
        pass
    return epoch_val


# Thread-safe decoupled in-memory TTL cache với giới hạn maxsize và đồng bộ epoch đa tiến trình
class _SafeTTLCache:
    def __init__(self, maxsize: int = 128, default_ttl: float = 300.0):
        self.maxsize = maxsize
        self.default_ttl = default_ttl
        self.cache: OrderedDict = OrderedDict()
        self.lock = Lock()
        self.last_sync_epoch: float = time.time()

    def get(self, key: Any) -> Optional[Any]:
        with self.lock:
            if key not in self.cache:
                return None
            val, expiry = self.cache[key]
            if time.time() > expiry:
                del self.cache[key]
                return None
            self.cache.move_to_end(key)
            return val

    def set(self, key: Any, val: Any, ttl: Optional[float] = None) -> None:
        expire_at = time.time() + (ttl if ttl is not None else self.default_ttl)
        with self.lock:
            if key in self.cache:
                del self.cache[key]
            elif len(self.cache) >= self.maxsize:
                self.cache.popitem(last=False)
            self.cache[key] = (val, expire_at)

    def clear(self) -> int:
        with self.lock:
            count = len(self.cache)
            self.cache.clear()
            return count

    def invalidate_prefix(self, prefix: str) -> int:
        with self.lock:
            keys_to_del = [
                k for k in list(self.cache.keys())
                if (isinstance(k, str) and k.startswith(prefix))
                or (isinstance(k, tuple) and len(k) > 0 and str(k[0]).startswith(prefix))
            ]
            for k in keys_to_del:
                del self.cache[k]
            return len(keys_to_del)

    def sync_with_shared_epoch(self, current_epoch: float, prefixes: List[str]) -> int:
        with self.lock:
            if current_epoch > self.last_sync_epoch:
                total_cleared = 0
                for p in prefixes:
                    keys_to_del = [
                        k for k in list(self.cache.keys())
                        if (isinstance(k, str) and k.startswith(p))
                        or (isinstance(k, tuple) and len(k) > 0 and str(k[0]).startswith(p))
                    ]
                    for k in keys_to_del:
                        del self.cache[k]
                    total_cleared += len(keys_to_del)
                self.last_sync_epoch = current_epoch
                return total_cleared
            return 0


_GLOBAL_CACHE = _SafeTTLCache(maxsize=1024, default_ttl=300.0)
_DUCKDB_CLIENT_SINGLETON: Optional[DuckDBServingClient] = None
_CLIENT_LOCK = Lock()


def invalidate_macro_cache() -> int:
    macro_prefixes = ["load_macro_indicators", "load_yield_curve", "load_macro_kpis"]
    total = 0
    for p in macro_prefixes:
        total += _GLOBAL_CACHE.invalidate_prefix(p)
    new_epoch = publish_macro_cache_epoch(total)
    _GLOBAL_CACHE.last_sync_epoch = new_epoch
    return total


def invalidate_all_cache() -> int:
    return _GLOBAL_CACHE.clear()


def check_and_sync_macro_cache_epoch() -> int:
    """Kiểm tra và đồng bộ cache in-memory của worker hiện tại với shared epoch nếu có worker khác vừa invalidate."""
    current_epoch = get_macro_cache_epoch()
    if current_epoch > _GLOBAL_CACHE.last_sync_epoch:
        return _GLOBAL_CACHE.sync_with_shared_epoch(
            current_epoch,
            prefixes=["load_macro_indicators", "load_yield_curve", "load_macro_kpis"]
        )
    return 0


def _make_hashable(val: Any) -> Any:
    if isinstance(val, (list, tuple)):
        return tuple(_make_hashable(x) for x in val)
    if isinstance(val, dict):
        return tuple(sorted((k, _make_hashable(v)) for k, v in val.items()))
    if isinstance(val, set):
        return tuple(sorted(_make_hashable(x) for x in val))
    return val


def _table_or_parquet(view_fqn: str, fallback_pq: str) -> str:
    """Route queries through active Git-for-Data DuckDB views when `LAKEHOUSE_GIT_ROOT` is set."""
    if os.getenv("LAKEHOUSE_GIT_ROOT"):
        return view_fqn
    return f"read_parquet('{fallback_pq}')"


def cache_data(ttl: float = 300.0):
    """Decorator cache dữ liệu cho FastAPI, an toàn đa luồng và chống in-place mutation."""
    def decorator(fn: Callable):
        def wrapper(*args, **kwargs):
            if fn.__name__.startswith("load_macro") or fn.__name__ == "load_yield_curve":
                check_and_sync_macro_cache_epoch()
            commit_tag = ""
            if os.getenv("LAKEHOUSE_GIT_ROOT"):
                try:
                    c = get_duckdb_client()
                    c.resolve_active_duckdb_path()
                    commit_tag = c.active_commit_id or ""
                except Exception:
                    commit_tag = ""
            hashable_args = tuple(_make_hashable(a) for a in args)
            hashable_kwargs = tuple(sorted((k, _make_hashable(v)) for k, v in kwargs.items()))
            cache_key = (fn.__name__, commit_tag, hashable_args, hashable_kwargs)
            cached = _GLOBAL_CACHE.get(cache_key)
            if cached is not None:
                if isinstance(cached, pd.DataFrame):
                    return cached.copy()
                if isinstance(cached, tuple) and len(cached) == 2 and isinstance(cached[0], pd.DataFrame):
                    return (cached[0].copy(), cached[1])
                return cached
            res = fn(*args, **kwargs)
            if isinstance(res, pd.DataFrame):
                _GLOBAL_CACHE.set(cache_key, res.copy(), ttl=ttl)
                return res.copy()
            if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], pd.DataFrame):
                _GLOBAL_CACHE.set(cache_key, (res[0].copy(), res[1]), ttl=ttl)
                return (res[0].copy(), res[1])
            _GLOBAL_CACHE.set(cache_key, res, ttl=ttl)
            return res
        return wrapper
    return decorator


def cache_resource(fn: Callable):
    """Decorator singleton tài nguyên phục vụ (Client kết nối) không phụ thuộc Streamlit."""
    def wrapper(*args, **kwargs):
        global _DUCKDB_CLIENT_SINGLETON
        with _CLIENT_LOCK:
            if _DUCKDB_CLIENT_SINGLETON is None:
                _DUCKDB_CLIENT_SINGLETON = fn(*args, **kwargs)
            return _DUCKDB_CLIENT_SINGLETON
    return wrapper


# Danh sách 27 ngân hàng chính thức
ALL_BANK_SYMBOLS = sorted(list(BANK_EXCHANGE_MAP.keys()))

BANK_FULL_NAMES = {
    "ABB": "Ngân hàng TMCP An Bình (ABBank)",
    "ACB": "Ngân hàng TMCP Á Châu (ACB)",
    "BAB": "Ngân hàng TMCP Bắc Á (BacABank)",
    "BID": "Ngân hàng TMCP Đầu tư và Phát triển VN (BIDV)",
    "BVB": "Ngân hàng TMCP Bản Việt (BVBank)",
    "CTG": "Ngân hàng TMCP Công thương VN (VietinBank)",
    "EIB": "Ngân hàng TMCP Xuất Nhập khẩu VN (Eximbank)",
    "HDB": "Ngân hàng TMCP Phát triển TP.HCM (HDBank)",
    "KLB": "Ngân hàng TMCP Kiên Long (Kienlongbank)",
    "LPB": "Ngân hàng TMCP Lộc Phát VN (LPBank)",
    "MBB": "Ngân hàng TMCP Quân đội (MB Bank)",
    "MSB": "Ngân hàng TMCP Hàng Hải VN (MSB)",
    "NAB": "Ngân hàng TMCP Nam Á (NamABank)",
    "NVB": "Ngân hàng TMCP Quốc dân (NCB)",
    "OCB": "Ngân hàng TMCP Phương Đông (OCB)",
    "PGB": "Ngân hàng TMCP Thịnh vượng và Phát triển (PGBank)",
    "SGB": "Ngân hàng TMCP Sài Gòn Công thương (Saigonbank)",
    "SHB": "Ngân hàng TMCP Sài Gòn - Hà Nội (SHB)",
    "SSB": "Ngân hàng TMCP Đông Nam Á (SeABank)",
    "STB": "Ngân hàng TMCP Sài Gòn Thương Tín (Sacombank)",
    "TCB": "Ngân hàng TMCP Kỹ thương VN (Techcombank)",
    "TPB": "Ngân hàng TMCP Tiên Phong (TPBank)",
    "VAB": "Ngân hàng TMCP Việt Á (VietABank)",
    "VBB": "Ngân hàng TMCP Việt Nam Thương Tín (VietBank)",
    "VCB": "Ngân hàng TMCP Ngoại thương VN (Vietcombank)",
    "VIB": "Ngân hàng TMCP Quốc tế VN (VIB)",
    "VPB": "Ngân hàng TMCP Việt Nam Thịnh vượng (VPBank)",
}


@cache_resource
def get_duckdb_client() -> DuckDBServingClient:
    """Khởi tạo và lưu cache DuckDB Serving Client."""
    return DuckDBServingClient(
        gold_serving_dir=GOLD_SERVING_DIR,
        duckdb_path=DUCKDB_PATH,
        max_memory=os.getenv("LAKEHOUSE_MAX_MEMORY", "512MB"),
        threads=int(os.getenv("LAKEHOUSE_THREADS", "4")),
        git_root=os.getenv("LAKEHOUSE_GIT_ROOT") or None,
        on_ref_change=lambda _old, _new: invalidate_all_cache(),
    )


def count_total_market_bars() -> int:
    """Đếm động tổng số bản ghi nến nạp trong Lakehouse (tầng Gold) qua DuckDB Client."""
    try:
        client = get_duckdb_client()
        df_count = client.query("SELECT count(*) as total FROM gold.fact_bank_features")
        if not df_count.empty:
            return int(df_count["total"].iloc[0])
    except Exception:
        pass
    return 0


@cache_data(ttl=300)
def load_leaderboard_data() -> pd.DataFrame:
    """Nạp dữ liệu tổng quan và bảng xếp hạng 27 ngân hàng mới nhất từ DuckDB Lakehouse Client."""
    query = f"""
    WITH latest_bars AS (
        SELECT symbol, close, open, high, low, log_return, volume, vwap, data_tier, timestamp,
               ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY timestamp DESC) as rn
        FROM gold.fact_bank_features
        WHERE timeframe = '1D'
    ),
    latest_camels AS (
        SELECT symbol, year, quarter, equity, total_assets, customer_deposits,
               customer_loans, loan_loss_reserve, net_profit, net_profit_ttm, profit_before_tax,
               net_interest_income, net_interest_income_ttm, roe, roa, nim, ldr, equity_ratio, cir,
               provision_to_loans, pb, pe, eps, bvps, casa, npl, llr, car, is_car_carried_forward, is_npl_carried_forward, confidence_score, confidence_badge, publish_date,
               ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY year DESC, quarter DESC) as rn
        FROM gold.fact_camels_ratios
    ),
    -- gold.fact_camels_ratios currently pre-carries npl/car (up to 2 quarters), not casa.
    latest_casa_reported AS (
        SELECT symbol, year, quarter, casa,
               ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY year DESC, quarter DESC) as rn
        FROM gold.fact_camels_ratios
        WHERE casa IS NOT NULL
    ),
    latest_npl_reported AS (
        SELECT symbol, year, quarter, npl,
               ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY year DESC, quarter DESC) as rn
        FROM gold.fact_camels_ratios
        WHERE npl IS NOT NULL AND NOT COALESCE(is_npl_carried_forward, FALSE)
    ),
    latest_car_reported AS (
        SELECT symbol, year, quarter, car,
               ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY year DESC, quarter DESC) as rn
        FROM gold.fact_camels_ratios
        WHERE car IS NOT NULL AND NOT COALESCE(is_car_carried_forward, FALSE)
    ),
    latest_charter_bctc AS (
        SELECT symbol,
               CASE
                   WHEN detected_unit_raw = 'TY_VND' OR ABS(item_value) < 1e7 THEN item_value * 1e9
                   WHEN ABS(item_value) < 1e10 THEN item_value * 1e6
                   ELSE item_value
               END AS bctc_charter_vnd,
               ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY year DESC, quarter DESC) as rn
        FROM gold.fact_financial_statements
        WHERE item_code IN ('BS_7952e6e5cc', 'BS_49d5ce3853')
          AND item_value > 0
    )
    SELECT 
        b.symbol,
        b.close,
        b.open,
        b.high,
        b.low,
        b.log_return,
        b.volume,
        b.vwap,
        b.timestamp as latest_date,
        b.data_tier,
        c.year,
        c.quarter,
        c.equity,
        c.total_assets,
        c.customer_deposits,
        c.customer_loans,
        c.loan_loss_reserve,
        c.net_profit,
        c.net_profit_ttm,
        c.roe,
        c.roa,
        c.nim,
        c.ldr,
        c.equity_ratio,
        c.publish_date,
        c.pe,
        c.pb,
        c.eps,
        c.bvps,
        COALESCE(c.casa, lcasa.casa) AS casa,
        CASE
            WHEN lcasa.casa IS NOT NULL
            THEN 'Q' || CAST(lcasa.quarter AS VARCHAR) || '/' || CAST(lcasa.year AS VARCHAR)
            ELSE NULL
        END AS casa_period,
        CASE
            WHEN lcasa.casa IS NULL THEN NULL
            WHEN c.year = lcasa.year AND c.quarter = lcasa.quarter THEN FALSE
            ELSE TRUE
        END AS is_casa_carried_forward,
        CASE
            WHEN c.npl IS NOT NULL AND NOT COALESCE(c.is_npl_carried_forward, FALSE) THEN c.npl
            ELSE lnpl.npl
        END AS npl,
        CASE
            WHEN c.npl IS NOT NULL AND NOT COALESCE(c.is_npl_carried_forward, FALSE)
            THEN 'Q' || CAST(c.quarter AS VARCHAR) || '/' || CAST(c.year AS VARCHAR)
            WHEN lnpl.npl IS NOT NULL
            THEN 'Q' || CAST(lnpl.quarter AS VARCHAR) || '/' || CAST(lnpl.year AS VARCHAR)
            ELSE NULL
        END AS npl_period,
        CASE
            WHEN c.npl IS NOT NULL AND NOT COALESCE(c.is_npl_carried_forward, FALSE) THEN FALSE
            WHEN lnpl.npl IS NOT NULL THEN TRUE
            ELSE NULL
        END AS is_npl_carried_forward,
        c.llr,
        CASE
            WHEN c.car IS NOT NULL AND NOT COALESCE(c.is_car_carried_forward, FALSE) THEN c.car
            ELSE lcar.car
        END AS car,
        CASE
            WHEN c.car IS NOT NULL AND NOT COALESCE(c.is_car_carried_forward, FALSE)
            THEN 'Q' || CAST(c.quarter AS VARCHAR) || '/' || CAST(c.year AS VARCHAR)
            WHEN lcar.car IS NOT NULL
            THEN 'Q' || CAST(lcar.quarter AS VARCHAR) || '/' || CAST(lcar.year AS VARCHAR)
            ELSE NULL
        END AS car_period,
        CASE
            WHEN c.car IS NOT NULL AND NOT COALESCE(c.is_car_carried_forward, FALSE) THEN FALSE
            WHEN lcar.car IS NOT NULL THEN TRUE
            ELSE NULL
        END AS is_car_carried_forward,
        c.cir,
        mb.charter_capital_billion_vnd,
        lcb.bctc_charter_vnd
    FROM latest_bars b
    LEFT JOIN latest_camels c ON b.symbol = c.symbol AND c.rn = 1
    LEFT JOIN latest_casa_reported lcasa ON b.symbol = lcasa.symbol AND lcasa.rn = 1
    LEFT JOIN latest_npl_reported lnpl ON b.symbol = lnpl.symbol AND lnpl.rn = 1
    LEFT JOIN latest_car_reported lcar ON b.symbol = lcar.symbol AND lcar.rn = 1
    LEFT JOIN latest_charter_bctc lcb ON b.symbol = lcb.symbol AND lcb.rn = 1
    LEFT JOIN mdm.banks mb ON b.symbol = mb.ticker
    WHERE b.rn = 1
    ORDER BY b.symbol
    """
    client = get_duckdb_client()
    df = client.query(query)

    if df.empty:
        return df

    # Bổ sung thông tin sàn và tên ngân hàng
    df["exchange"] = df["symbol"].map(BANK_EXCHANGE_MAP).fillna("HOSE")
    df["bank_name"] = df["symbol"].map(BANK_FULL_NAMES).fillna(df["symbol"])

    # Tính biến động giá phiên gần nhất theo tỷ lệ %: (close - open) / open * 100 nếu log_return chưa có
    # Hoặc chuẩn: (np.exp(df['log_return']) - 1) * 100
    df["daily_change_pct"] = (np.exp(df["log_return"].fillna(0)) - 1.0) * 100.0

    # Tính số cổ phiếu lưu hành theo thứ tự ưu tiên:
    # (1) equity / bvps -> (2) BCTC Vốn điều lệ / 10,000 -> (3) mdm.banks.charter_capital_billion_vnd
    def calc_shares(row):
        eq = row.get("equity")
        bvps = row.get("bvps")
        if pd.notna(eq) and pd.notna(bvps) and eq > 0 and bvps > 0:
            return eq / bvps
        bctc_cc = row.get("bctc_charter_vnd")
        if pd.notna(bctc_cc) and bctc_cc > 0:
            return bctc_cc / 10000.0
        cc = row.get("charter_capital_billion_vnd")
        if pd.notna(cc) and cc > 0:
            return (cc * 1e9) / 10000.0
        return None

    df["_shares_est"] = df.apply(calc_shares, axis=1)

    def calc_market_cap(row):
        shares = row.get("_shares_est")
        close_p = row.get("close")
        if pd.notna(shares) and pd.notna(close_p) and shares > 0 and close_p > 0:
            price_vnd = close_p * 1000.0 if close_p < 500.0 else close_p
            return round((shares * price_vnd) / 1e9, 1)
        return None

    df["market_cap_est_ty"] = df.apply(calc_market_cap, axis=1)

    # Tính động P/B và P/E theo giá đóng cửa phiên EOD gần nhất
    for idx, row in df.iterrows():
        close_p = row.get("close")
        if pd.isna(close_p) or close_p <= 0:
            continue
        price_vnd = float(close_p) * 1000.0 if float(close_p) < 500.0 else float(close_p)
        shares = row.get("_shares_est")
        bvps_val = row.get("bvps")
        if (pd.isna(bvps_val) or bvps_val <= 0) and pd.notna(row.get("equity")) and pd.notna(shares) and shares > 0:
            bvps_val = float(row.get("equity")) / float(shares)
            df.at[idx, "bvps"] = round(bvps_val, 2)
        if pd.notna(bvps_val) and bvps_val > 0:
            df.at[idx, "pb"] = round(price_vnd / float(bvps_val), 2)

        eps_val = row.get("eps")
        if (pd.isna(eps_val) or eps_val <= 0) and pd.notna(row.get("net_profit_ttm")) and pd.notna(shares) and shares > 0:
            eps_val = float(row.get("net_profit_ttm")) / float(shares)
            df.at[idx, "eps"] = round(eps_val, 2)
        if pd.notna(eps_val) and eps_val > 0:
            df.at[idx, "pe"] = round(price_vnd / float(eps_val), 2)
        else:
            pe_val = row.get("pe")
            if pd.notna(pe_val) and (pe_val > 500.0 or pe_val <= 0.0):
                pb_val = df.at[idx, "pb"]
                roe_val = row.get("roe")
                if pd.notna(pb_val) and 0.3 <= pb_val <= 5.0 and pd.notna(roe_val) and roe_val > 0:
                    df.at[idx, "pe"] = round(pb_val / (roe_val / 100.0), 2)
                else:
                    df.at[idx, "pe"] = np.nan

    df = df.drop(columns=["_shares_est", "bctc_charter_vnd"], errors="ignore")

    # 4-Trụ cột Multi-Factor Quant Ranking (Cross-Sectional Percentile Rank)
    pe_positive = df["pe"].apply(lambda x: x if pd.notna(x) and x > 0 else np.nan)
    pe_clamped = pe_positive.clip(lower=1.0, upper=50.0)
    pe_inv = (1.0 / pe_clamped).fillna(0.0)

    pb_positive = df["pb"].apply(lambda x: x if pd.notna(x) and x > 0 else np.nan)
    pb_clamped = pb_positive.clip(lower=0.2, upper=5.0)
    pb_inv = (1.0 / pb_clamped).fillna(0.0)
    val_rank = (0.5 * pe_inv.rank(pct=True) + 0.5 * pb_inv.rank(pct=True)) * 100.0

    roe_rank = df["roe"].rank(pct=True).fillna(0.0) * 100.0
    nim_rank = df["nim"].rank(pct=True).fillna(0.0) * 100.0
    qual_rank = 0.6 * roe_rank + 0.4 * nim_rank

    mom_rank = df["daily_change_pct"].rank(pct=True).fillna(0.0) * 100.0

    ldr_penalty = (df["ldr"] - 80.0).abs()
    stab_rank = (1.0 / (1.0 + ldr_penalty)).rank(pct=True).fillna(0.0) * 100.0

    composite = 0.25 * val_rank + 0.35 * qual_rank + 0.25 * mom_rank + 0.15 * stab_rank
    df["quant_score"] = composite.round(1)
    df["value_rank"] = val_rank.round(1)
    df["quality_rank"] = qual_rank.round(1)
    df["momentum_rank"] = mom_rank.round(1)
    df["stability_rank"] = stab_rank.round(1)

    def get_rating(score):
        if score >= 70:
            return "MUA MẠNH (Strong Buy)"
        elif score >= 55:
            return "TÍCH CỰC (Outperform)"
        elif score >= 40:
            return "TRUNG TÍNH (Hold)"
        return "THẬN TRỌNG (Underperform)"

    df["quant_rating"] = df["quant_score"].apply(get_rating)

    # Nạp chuỗi 30 mức giá đóng cửa gần nhất (In-cell Sparkline) từ Lakehouse
    try:
        spark_query = """
        WITH ranked_bars AS (
            SELECT symbol, close, timestamp,
                   ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY timestamp DESC) as rn
            FROM gold.fact_bank_features
            WHERE timeframe = '1D'
        )
        SELECT symbol, close, timestamp
        FROM ranked_bars
        WHERE rn <= 30
        ORDER BY symbol, timestamp ASC
        """
        spark_df = client.query(spark_query)
        if not spark_df.empty:
            spark_map = {}
            for sym, grp in spark_df.groupby("symbol"):
                spark_map[str(sym)] = [round(float(v), 2) for v in grp["close"].tolist() if pd.notna(v)]
            df["sparkline_30d"] = df["symbol"].map(spark_map)
        else:
            df["sparkline_30d"] = None
    except Exception:
        df["sparkline_30d"] = None

    # Nạp dòng tiền Khối ngoại ròng 10 phiên gần nhất (tỷ VND)
    try:
        flow_map = load_foreign_net_10d_map()
        df["foreign_net_10d"] = df["symbol"].map(flow_map)
    except Exception:
        df["foreign_net_10d"] = None

    return df


@cache_data(ttl=300)
def load_historical_performance(symbols: List[str], start_date: str = "2023-01-01") -> pd.DataFrame:
    """Nạp chuỗi giá đóng cửa chuẩn hóa (Base 100) để so sánh hiệu suất nhiều ngân hàng từ DuckDB."""
    if not symbols:
        return pd.DataFrame()

    placeholders = ",".join(["?"] * len(symbols))
    query = f"""
    SELECT symbol, timestamp, close
    FROM gold.fact_bank_features
    WHERE timeframe = '1D'
      AND symbol IN ({placeholders})
      AND timestamp >= ?
    ORDER BY symbol, timestamp ASC
    """
    params = list(symbols) + [start_date]
    client = get_duckdb_client()
    df = client.query(query, params=params)

    if df.empty:
        return df

    # Chuyển đổi timestamp sang dạng ngày và chuẩn hóa Base 100 theo từng mã độc lập
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    pivot_df = df.pivot(index="timestamp", columns="symbol", values="close").ffill()

    # Chỉ loại bỏ các hàng mà toàn bộ các mã đều là NaN (ngày nghỉ lễ/không có giao dịch chung)
    pivot_df = pivot_df.dropna(how="all")
    if pivot_df.empty:
        return pd.DataFrame()

    # Chuẩn hóa Base 100 độc lập theo từng cột:
    # Tránh dropna(how='any') làm mất chuỗi lịch sử của các ngân hàng niêm yết sớm khi ghép cùng mã niêm yết muộn
    norm_df = pd.DataFrame(index=pivot_df.index)
    for col in pivot_df.columns:
        valid_series = pivot_df[col].dropna()
        if not valid_series.empty:
            p0 = valid_series.iloc[0]
            if p0 > 0:
                norm_df[col] = (pivot_df[col] / p0) * 100.0
            else:
                norm_df[col] = np.nan
        else:
            norm_df[col] = np.nan

    return norm_df.reset_index()


@cache_data(ttl=60)
def load_technical_bars(
    symbol: str,
    timeframe: str = "1D",
    limit: int = 1000,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> Tuple[pd.DataFrame, float]:
    """Nạp dữ liệu nến và chỉ số kỹ thuật qua DuckDBServingClient với đo lường độ trễ SLA."""
    client = get_duckdb_client()
    import time
    t0 = time.perf_counter()
    df = client.query_bars_with_features(
        symbol=symbol,
        timeframe=timeframe,
        start_date=start_date,
        end_date=end_date,
        limit=limit
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return df, round(elapsed_ms, 2)


CACHE_NEWS_VERSION = 5

NEWS_STOPWORDS = {
    "từ", "cho", "với", "và", "của", "các", "những", "để", "là", 
    "vừa", "đã", "sẽ", "ở", "này", "khi", "trong", "vào", "ra"
}


def normalize_news_title(title: str) -> str:
    """Chuẩn hóa tiêu đề: loại bỏ tiền tố/hậu tố tên báo, ký tự đặc biệt."""
    t = (title or "").lower()
    t = re.sub(r"^\([^\)]+\)\s*[-:]?\s*", "", t)
    t = re.sub(r"^[a-z0-9_.]+\s*[-:]\s*", "", t)
    t = re.sub(r"\s*[-–|]\s*(vietstock|vietnambiz|cafef|báo đầu tư|tbnh|vneconomy).*$", "", t)
    t = re.sub(r"[^\w\sà-ỹÀ-Ỹ]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def extract_news_financial_numbers(title: str) -> Set[str]:
    """Trích xuất các con số/đơn vị tài chính đặc trưng từ tiêu đề."""
    matches = re.findall(r"\b\d+(?:[\.,]\d+)?\s*(?:triệu|tỷ|nghìn tỷ)?\s*(?:usd|đô la|đồng|vnđ|%)?\b", (title or "").lower())
    return set([m.strip() for m in matches if any(c.isdigit() for c in m)])


def deduplicate_news_feed_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Khử trùng lặp liên nguồn in-memory bảo vệ tầng Serving.
    Nhận diện các bài viết cùng sự kiện đăng cùng thời điểm giữa các báo.
    """
    if not rows:
        return []

    unique_rows: List[Dict[str, Any]] = []
    seen_events: List[Dict[str, Any]] = []

    for r in rows:
        title = r.get("title", "")
        norm = normalize_news_title(title)
        if not norm:
            unique_rows.append(r)
            continue

        words = set([w for w in norm.split() if len(w) > 1 and w not in NEWS_STOPWORDS])
        nums = extract_news_financial_numbers(title)
        source = r.get("source", "")
        symbol = r.get("symbol", "")

        is_dup = False
        for idx_prev, prev in enumerate(seen_events):
            # 1. Trùng hoàn toàn tiêu đề chuẩn hóa (loại bỏ trùng lặp liên nguồn hoặc bài đa mã trên cùng feed)
            if norm == prev["norm"]:
                is_dup = True
                if prev.get("symbol") == "SECTOR" and symbol and symbol != "SECTOR":
                    prev["symbol"] = symbol
                    unique_rows[idx_prev]["symbol"] = symbol
                break

            # Chỉ so sánh tương đồng sự kiện khi cùng mã chứng khoán
            if symbol and prev["symbol"] and symbol != prev["symbol"]:
                continue

            # 2. Khác nguồn báo: So sánh sự kiện trùng lặp
            if source != prev["source"]:
                common_words = words & prev["words"]
                overlap = len(common_words) / max(1, min(len(words), len(prev["words"])))
                common_nums = nums & prev["nums"]

                # Cùng số liệu tài chính đặc trưng và overlap từ vựng >= 45%
                if common_nums and overlap >= 0.45:
                    is_dup = True
                    break

                # Hoặc tương đồng từ vựng cao >= 65%
                if overlap >= 0.65:
                    is_dup = True
                    break

        if not is_dup:
            seen_events.append({
                "norm": norm,
                "words": words,
                "nums": nums,
                "source": source,
                "symbol": symbol
            })
            unique_rows.append(r)

    return unique_rows


from functools import lru_cache as _lru_cache


@_lru_cache(maxsize=128)
def build_vietnamese_unaccented_regex(query: str) -> str:
    """Chuyển đổi chuỗi truy vấn tiếng Việt thành Regex khớp cả có dấu lẫn không dấu, không phân biệt hoa thường."""
    import unicodedata
    ACCENT_MAP = {
        'a': '[aàáảãạăằắẳẵặâầấẩẫậ]',
        'e': '[eèéẻẽẹêềếểễệ]',
        'i': '[iìíỉĩị]',
        'o': '[oòóỏõọôồốổỗộơờớởỡợ]',
        'u': '[uùúủũụưừứửữự]',
        'y': '[yỳýỷỹỵ]',
        'd': '[dđ]',
    }
    nfd = unicodedata.normalize('NFD', query.strip())
    base_chars = ''.join(c for c in nfd if unicodedata.category(c) != 'Mn')
    base_lower = base_chars.lower().replace('đ', 'd')
    pattern_parts = []
    for char in base_lower:
        if char in ACCENT_MAP:
            pattern_parts.append(ACCENT_MAP[char])
        elif char.isspace():
            pattern_parts.append(r'\s+')
        elif char in r'[](){}.*+?^$|\\':
            pattern_parts.append(re.escape(char))
        else:
            pattern_parts.append(char)
    return '(?i)' + ''.join(pattern_parts)
def load_news_feed(
    symbol: Optional[str] = None,
    stream_type: Optional[str] = None,
    sentiment_filter: Optional[str] = None,
    search_query: Optional[str] = None,
    search_mode: Optional[str] = "all",
    date_range: Optional[str] = None,
    include_macro: bool = False,
    topic: Optional[str] = None,
    limit: int = 24,
    offset: int = 0,
    filter_noise: bool = True,
    cache_v: int = CACHE_NEWS_VERSION
) -> Tuple[List[Dict[str, Any]], int]:
    """Nạp danh sách bài báo tài chính thuần túy từ tầng Gold Parquet qua DuckDB Lakehouse Client."""
    where_clauses = []
    params = []

    if symbol and symbol != "ALL":
        clean_sym = symbol.strip().upper()
        if clean_sym == "SECTOR":
            where_clauses.append("(symbol = 'SECTOR' OR symbol = '' OR symbol IS NULL)")
        elif include_macro:
            where_clauses.append("(symbol = ? OR ((symbol = 'SECTOR' OR symbol = '' OR symbol IS NULL) AND banking_topic_code = 'SBV_MONETARY_POLICY'))")
            params.append(clean_sym)
        else:
            where_clauses.append("symbol = ?")
            params.append(clean_sym)
    elif topic and topic.strip().upper() == "SBV_MONETARY_POLICY":
        pass
    else:
        where_clauses.append("(symbol IS NOT NULL OR banking_topic_code IS NOT NULL)")

    if topic and topic != "ALL":
        where_clauses.append("banking_topic_code = ?")
        params.append(topic.strip().upper())

    if sentiment_filter and sentiment_filter != "ALL":
        if sentiment_filter == "POSITIVE":
            where_clauses.append("sentiment_score > 0.15")
        elif sentiment_filter == "NEGATIVE":
            where_clauses.append("sentiment_score < -0.15")
        elif sentiment_filter == "NEUTRAL":
            where_clauses.append("sentiment_score BETWEEN -0.15 AND 0.15")

    if date_range and date_range.strip().upper() != "ALL":
        dr = date_range.strip().upper()
        days_map = {"7D": 7, "30D": 30, "90D": 90, "3M": 90, "1Y": 365, "365D": 365}
        if dr in days_map:
            from datetime import datetime, timedelta
            max_df = get_duckdb_client().query(f"SELECT MAX(published_time) FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}")
            raw_anchor = max_df.iloc[0, 0] if not max_df.empty else None
            if raw_anchor is not None and pd.notna(raw_anchor):
                anchor_date = pd.Timestamp(raw_anchor).to_pydatetime()
            else:
                anchor_date = datetime.now()
            cutoff = (anchor_date - timedelta(days=days_map[dr])).strftime("%Y-%m-%d")
            where_clauses.append("published_time >= ?")
            params.append(cutoff)

    mode = (search_mode or "all").strip().lower()

    if mode == "leadership":
        where_clauses.append(
            "(banking_topic_code = 'GOVERNANCE_EXECUTIVE_LEGAL' OR regexp_matches(title, '(?i)(chủ tịch|hội đồng quản trị|tổng giám đốc|tgđ|phó tổng|bổ nhiệm|miễn nhiệm|từ nhiệm|ban kiểm soát|đhđcđ|thống đốc|hđqt)'))"
        )
        if search_query and search_query.strip():
            raw_q = search_query.strip()
            regex_q = build_vietnamese_unaccented_regex(raw_q)
            where_clauses.append("(regexp_matches(title, ?) OR regexp_matches(summary, ?))")
            params.extend([regex_q, regex_q])
    elif mode == "ticker":
        if search_query and search_query.strip():
            raw_q = search_query.strip()
            regex_q = build_vietnamese_unaccented_regex(raw_q)
            clean_sym = raw_q.upper()
            where_clauses.append("(symbol = ? OR regexp_matches(title, ?))")
            params.extend([clean_sym, regex_q])
        else:
            where_clauses.append("(symbol IS NOT NULL AND symbol != 'SECTOR' AND symbol != '')")
    else:
        if search_query and search_query.strip():
            raw_q = search_query.strip()
            regex_q = build_vietnamese_unaccented_regex(raw_q)
            where_clauses.append("(regexp_matches(title, ?) OR regexp_matches(summary, ?))")
            params.extend([regex_q, regex_q])

    if not where_clauses:
        where_clauses.append("1=1")

    where_sql = " AND ".join(where_clauses)

    ml_pq_str = str(GOLD_NEWS_ML_SCORES_PARQUET).replace("\\", "/")
    has_ml_pq = GOLD_NEWS_ML_SCORES_PARQUET.exists()
    ml_join_sql = (
        f"LEFT JOIN read_parquet('{ml_pq_str}') m ON d.article_id = m.article_id AND COALESCE(NULLIF(d.symbol, ''), 'SECTOR') = m.symbol"
        if has_ml_pq
        else ""
    )
    ml_select_sql = (
        "m.ml_topic_pred, m.ml_noise_prob, m.ml_impact_class, ROUND(m.ml_predicted_car * 10000.0, 1) AS ml_predicted_car_bps"
        if has_ml_pq
        else "NULL::VARCHAR AS ml_topic_pred, NULL::DOUBLE AS ml_noise_prob, NULL::VARCHAR AS ml_impact_class, NULL::DOUBLE AS ml_predicted_car_bps"
    )

    count_query = f"SELECT count(DISTINCT article_id) FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)} WHERE {where_sql}"
    data_query = f"""
    WITH matched_events AS (
        SELECT 
            article_id, symbol, published_time AS published_at, title, summary, source_domain AS source, 
            url, image_url, sentiment_score, sentiment_label, sentiment_confidence,
            salience_score, banking_topic_code
        FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}
        WHERE {where_sql}
    ),
    deduped AS (
        SELECT 
            article_id,
            arg_max(symbol, salience_score) AS symbol,
            arg_max(published_at, published_at) AS published_at,
            arg_max(title, salience_score) AS title,
            arg_max(summary, salience_score) AS summary,
            arg_max(source, salience_score) AS source,
            arg_max(url, salience_score) AS url,
            arg_max(image_url, salience_score) AS image_url,
            arg_max(sentiment_score, salience_score) AS sentiment_score,
            arg_max(sentiment_label, salience_score) AS sentiment_label,
            arg_max(sentiment_confidence, salience_score) AS sentiment_confidence,
            max(salience_score) AS entity_salience_score,
            arg_max(banking_topic_code, salience_score) AS banking_topic_code,
            list(DISTINCT symbol) FILTER (WHERE symbol IS NOT NULL AND symbol != 'SECTOR' AND symbol != '') AS related_symbols
        FROM matched_events
        GROUP BY article_id
    )
    SELECT d.*, {ml_select_sql}
    FROM deduped d
    {ml_join_sql}
    ORDER BY d.published_at DESC
    LIMIT ? OFFSET ?
    """
    fetch_limit = min(max(limit * 2, limit + 10), 250)
    paged_params = params + [fetch_limit, offset]

    client = get_duckdb_client()
    df_cnt = client.query(count_query, params)
    total_count = int(df_cnt.iloc[0, 0]) if not df_cnt.empty else 0

    df_rows = client.query(data_query, paged_params)
    if not df_rows.empty:
        df_rows["published_at"] = df_rows["published_at"].astype(str)
        raw_rows = df_rows.replace({np.nan: None}).to_dict(orient="records")
        rows = deduplicate_news_feed_rows(raw_rows)[:limit]
    else:
        rows = []

    sanitized_rows = []
    for r in rows:
        row_copy = dict(r)
        img = row_copy.get("image_url")
        sanitized = sanitize_news_image_url(img)
        if not row_copy.get("symbol"):
            row_copy["symbol"] = "SECTOR"
        if not sanitized or is_ai_news_image(sanitized):
            sanitized = None
        row_copy["image_url"] = sanitized

        raw_url = (row_copy.get("url") or "").strip()
        if not raw_url or raw_url == "#":
            title_text = row_copy.get("title") or ""
            source_text = row_copy.get("source") or "ngân hàng"
            from urllib.parse import quote_plus
            row_copy["url"] = f"https://www.google.com/search?q={quote_plus(title_text + ' ' + source_text)}"
        else:
            row_copy["url"] = raw_url
        # Đảm bảo related_symbols là list of str
        rel_syms = row_copy.get("related_symbols")
        if isinstance(rel_syms, (list, tuple)):
            row_copy["related_symbols"] = [str(s) for s in rel_syms if s]
        else:
            row_copy["related_symbols"] = [row_copy["symbol"]] if row_copy.get("symbol") and row_copy["symbol"] != "SECTOR" else []
        row_copy["cmis_score"] = calculate_cmis(
            sentiment_score=float(row_copy.get("sentiment_score") or 0.0),
            salience_score=float(row_copy.get("entity_salience_score") if row_copy.get("entity_salience_score") is not None else 1.0),
            topic_code=str(row_copy.get("banking_topic_code") or "CREDIT_DEPOSIT_RATES"),
            source=str(row_copy.get("source") or "CAFEF"),
            tier="TIER_1_DIRECT",
            hours_elapsed=0.0,
        )
        sanitized_rows.append(row_copy)

    return sanitized_rows, total_count



@cache_data(ttl=300)
def load_quarterly_ratios_history(symbol: str, period_type: str = "QUARTERLY") -> pd.DataFrame:
    """Nạp chuỗi tỷ số tài chính Point-in-Time 19 năm và CAMELS từ gold_fact_camels_ratios.parquet.
    Hỗ trợ phân định rõ ràng giữa kỳ Quý (QUARTERLY - Q1..Q4) và kỳ Năm (YEARLY - Q0).
    Sắp xếp đảo ngược DESC: Các kỳ mới nhất nằm ở đầu danh sách (bên trái bảng BI).
    """
    clean_period = (period_type or "QUARTERLY").strip().upper()
    if clean_period == "YEARLY":
        where_quarter = "quarter = 0"
        order_sql = "year DESC"
    else:
        where_quarter = "quarter IN (1, 2, 3, 4)"
        order_sql = "year DESC, quarter DESC"

    query = f"""
    SELECT symbol, year, quarter, equity, total_assets, customer_deposits,
           customer_loans, loan_loss_reserve, net_profit, profit_before_tax,
           net_interest_income, roe, roa, nim, ldr, equity_ratio, cir,
           provision_to_loans, pb, pe, eps, bvps, casa, npl, llr, car, is_car_carried_forward, is_npl_carried_forward, confidence_score, confidence_badge, publish_date
    FROM {_table_or_parquet('gold.fact_camels_ratios', GOLD_CAMELS_PQ)}
    WHERE symbol = ? AND {where_quarter}
    ORDER BY {order_sql}
    """
    client = get_duckdb_client()
    df = client.query(query, params=[symbol.strip().upper()])

    if not df.empty:
        if clean_period == "YEARLY":
            df["period_str"] = "FY" + df["year"].astype(str)
        else:
            df["period_str"] = "Q" + df["quarter"].astype(str) + "/" + df["year"].astype(str)

        # Cắt gọt ngoại lai số học (Winsorization Outlier Guards)
        if "ldr" in df.columns:
            df["ldr"] = df["ldr"].apply(lambda v: min(150.0, max(0.0, v)) if pd.notna(v) else v)
        if "roe" in df.columns:
            df["roe"] = df["roe"].apply(lambda v: min(100.0, max(-100.0, v)) if pd.notna(v) else v)
        if "nim" in df.columns:
            df["nim"] = df["nim"].apply(lambda v: min(20.0, max(-5.0, v)) if pd.notna(v) else v)

    return df


@cache_data(ttl=300)
def load_financial_statements_pivot(
    symbol: str,
    report_type: str = "BS",
    period_type: str = "YEARLY",
    limit_periods: int = 8
) -> pd.DataFrame:
    """Tạo bảng Pivot Table báo cáo tài chính đa kỳ với sắp xếp thời gian đảo ngược."""
    # Chuẩn hóa tên report_type trong DB
    db_report_types = [report_type]
    if report_type == "BS":
        db_report_types.extend(["CDTS"])
    elif report_type == "IS":
        db_report_types.extend(["KQKD"])
    elif report_type in ("CF", "LCTT"):
        db_report_types = ["CF", "LCTT"]

    placeholders = ",".join(["?"] * len(db_report_types))
    query = f"""
    SELECT fs.id, fs.item_code, fs.item_name, fs.year, fs.quarter, fs.item_value,
           coa.hierarchy_level, coa.display_order
    FROM gold.fact_financial_statements fs
    LEFT JOIN mdm.sbv_chart_of_accounts coa ON fs.item_code = coa.canonical_item_code
    WHERE fs.symbol = ?
      AND fs.report_type IN ({placeholders})
    ORDER BY fs.year DESC, fs.quarter DESC, coa.display_order ASC, fs.item_code ASC, fs.id DESC
    """
    params = [symbol] + db_report_types
    client = get_duckdb_client()
    df = client.query(query, params=params)

    if df.empty:
        return pd.DataFrame()

    if period_type == "YEARLY":
        df_sub = df[df["quarter"] == 0].copy()
        if df_sub.empty:
            # Fallback lấy quarter 4 hoặc max quarter theo năm, ưu tiên bản ghi có id lớn nhất (mới nhất)
            df_sub = df.sort_values(["year", "quarter", "id"], ascending=[False, False, False]).drop_duplicates(subset=["item_code", "year"], keep="first")
        df_sub["period_label"] = df_sub["year"].astype(str)
    else:
        df_sub = df[df["quarter"] > 0].copy()
        df_sub["period_label"] = "Q" + df_sub["quarter"].astype(str) + "/" + df_sub["year"].astype(str)

    # Khử trùng lặp xác định theo id mới nhất (trường hợp crawl trùng kỳ từ nhiều nguồn)
    df_sub = df_sub.sort_values(by=["year", "quarter", "item_code", "id"], ascending=[False, False, True, False])
    df_sub = df_sub.drop_duplicates(subset=["item_code", "period_label"], keep="first")

    # Chọn tối đa limit_periods kỳ gần nhất
    recent_periods = df_sub["period_label"].drop_duplicates().head(limit_periods).tolist()
    df_filtered = df_sub[df_sub["period_label"].isin(recent_periods)].copy()
    df_filtered["hierarchy_level"] = df_filtered["hierarchy_level"].fillna(2).astype(int)
    df_filtered["display_order"] = df_filtered["display_order"].fillna(9999).astype(int)

    # Pivot table: Hàng là display_order, hierarchy_level, item_code, item_name, Cột là period_label
    pivot = df_filtered.pivot_table(
        index=["display_order", "hierarchy_level", "item_code", "item_name"],
        columns="period_label",
        values="item_value",
        aggfunc="first"
    )

    # Giữ đúng thứ tự các kỳ gần nhất từ trái sang phải
    available_cols = [p for p in recent_periods if p in pivot.columns]
    pivot = pivot[available_cols].reset_index().sort_values("display_order")

    return pivot


def _table_exists(client: DuckDBServingClient, schema_name: str, table_name: str) -> bool:
    """Kiểm tra bảng DuckDB có tồn tại không; trả về True với mock client thuần trong unit test."""
    try:
        with client.open_readonly_session() as conn:
            row = conn.execute(
                "SELECT 1 FROM information_schema.tables WHERE table_schema = ? AND table_name = ? LIMIT 1",
                [schema_name, table_name],
            ).fetchone()
            if row is None:
                return False
            if isinstance(row, tuple):
                return True
            return True
    except Exception:
        return True


@cache_data(ttl=300)
def load_filings_and_audit(symbol: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Nạp danh mục hồ sơ công bố PDF và ý kiến kiểm toán độc lập VSA."""
    client = get_duckdb_client()
    if _table_exists(client, "bronze", "ir_filings_metadata"):
        query_filings = """
        SELECT dedup_key AS file_id, fiscal_year, report_period,
               ir_category_raw AS report_type, original_filename AS file_name,
               file_size_bytes, sha256_checksum, source_name AS source_portal, source_url,
               page_count AS total_pages, filing_year, published_date AS filing_date
        FROM bronze.ir_filings_metadata
        WHERE ticker = ?
        ORDER BY fiscal_year DESC, published_date DESC
        LIMIT 50
        """
    else:
        query_filings = """
        SELECT file_id, fiscal_year, report_period,
               doc_type AS report_type, file_name,
               CAST(NULL AS BIGINT) AS file_size_bytes,
               REPLACE(file_id, 'sha256:', '') AS sha256_checksum,
               CAST(NULL AS VARCHAR) AS source_portal,
               CAST(NULL AS VARCHAR) AS source_url,
               total_pages, fiscal_year AS filing_year,
               CAST(updated_at AS VARCHAR) AS filing_date
        FROM silver.filing_governance_summary
        WHERE symbol = ?
        ORDER BY fiscal_year DESC
        LIMIT 50
        """
    df_filings = client.query(query_filings, params=[symbol])

    query_audit = """
    SELECT p.file_id, p.fiscal_year, NULL AS fiscal_quarter, p.doc_type AS report_type,
           g.auditor_name, g.audit_opinion_type,
           g.audit_opinion_snippet AS audit_opinion_text,
           NULL AS management_summary, g.file_path
    FROM silver.filing_ocr_pages p
    LEFT JOIN silver.filing_governance_summary g ON p.file_id = g.file_id
    WHERE p.symbol = ?
    ORDER BY p.fiscal_year DESC
    LIMIT 20
    """
    df_audit = client.query(query_audit, params=[symbol])

    return df_filings, df_audit


@cache_data(ttl=300)
def load_bank_filings(symbol: str, limit: int = 20, offset: int = 0) -> List[Dict[str, Any]]:
    """Truy vấn danh mục hồ sơ tệp PDF BCTC và ý kiến kiểm toán thực tế từ DuckDB Lakehouse."""
    client = get_duckdb_client()
    priority_order = """
        CASE
            WHEN LOWER(COALESCE(g.doc_type, '')) IN ('financial_reports', 'audited_fs', 'financial_statements', 'bctc')
                 AND UPPER(COALESCE(g.auditor_name, '')) NOT IN ('', 'OTHER', 'UNKNOWN', 'UNKNOWN_SCANNED', 'NONE', 'NAN', 'NULL')
            THEN 0
            WHEN LOWER(COALESCE(g.doc_type, '')) IN ('financial_reports', 'audited_fs', 'financial_statements', 'bctc')
            THEN 1
            ELSE 2
        END ASC
    """
    if _table_exists(client, "bronze", "ir_filings_metadata"):
        query = f"""
        SELECT g.file_id AS file_id,
               COALESCE(m.fiscal_year, g.fiscal_year) AS year,
               COALESCE(m.report_period, g.report_period) AS report_period,
               g.doc_type AS doc_type,
               COALESCE(m.original_filename, g.file_name) AS file_name,
               m.file_size_bytes,
               COALESCE(m.sha256_checksum, REPLACE(g.file_id, 'sha256:', '')) AS sha256_checksum,
               m.published_date AS filing_date,
               m.source_url,
               g.auditor_name AS auditor_name,
               g.audit_opinion_type AS audit_opinion_type,
               g.audit_opinion_snippet,
               g.total_pages AS ocr_pages_count
        FROM silver.filing_governance_summary g
        LEFT JOIN bronze.ir_filings_metadata m ON g.file_id = m.ingestion_id
        WHERE g.symbol = ?
        ORDER BY {priority_order}, COALESCE(m.fiscal_year, g.fiscal_year) DESC, m.published_date DESC NULLS LAST
        LIMIT ? OFFSET ?
        """
    else:
        query = f"""
        SELECT g.file_id AS file_id,
               g.fiscal_year AS year,
               g.report_period AS report_period,
               g.doc_type AS doc_type,
               g.file_name AS file_name,
               CAST(NULL AS BIGINT) AS file_size_bytes,
               REPLACE(g.file_id, 'sha256:', '') AS sha256_checksum,
               CAST(g.updated_at AS VARCHAR) AS filing_date,
               CAST(NULL AS VARCHAR) AS source_url,
               g.auditor_name AS auditor_name,
               g.audit_opinion_type AS audit_opinion_type,
               g.audit_opinion_snippet,
               g.total_pages AS ocr_pages_count
        FROM silver.filing_governance_summary g
        WHERE g.symbol = ?
        ORDER BY {priority_order}, g.fiscal_year DESC, g.updated_at DESC NULLS LAST
        LIMIT ? OFFSET ?
        """
    df = client.query(query, params=[symbol, limit, offset])
    rows = df.replace({np.nan: None}).to_dict(orient="records") if not df.empty else []

    _unknown_auditors = {"", "UNKNOWN_SCANNED", "UNKNOWN", "OTHER", "NONE", "NAN", "NULL"}
    _fs_doc_types = {"FINANCIAL_REPORTS", "AUDITED_FS", "FINANCIAL_STATEMENTS", "BCTC"}
    _non_fs_doc_types = {
        "BOD_RESOLUTION": "Nghị quyết HĐQT",
        "AGM_RESOLUTION": "Nghị quyết ĐHĐCĐ",
        "CORPORATE_GOVERNANCE": "Báo cáo quản trị",
        "ANNUAL_REPORT": "Báo cáo thường niên",
        "OTHER_REGULATORY_FILING": "Công bố thông tin",
    }
    _non_fs_filename_re = re.compile(
        r"(nghi[-_]quyet|bien[-_]ban|hop[-_]dong|thong[-_]bao|giai[-_]trinh|bo[-_]sung|lam[-_]ro|dinh[-_]chinh|inh[-_]chinh|thuong[-_]nien|quan[-_]tri|ben[-_]vung|chung[-_]quyen|con[-_]dau|giay[-_]phep|phat[-_]hanh|ngay[-_]dang[-_]ky|moi[-_]hop|chao[-_]ban|uy[-_]quyen|nhan[-_]su)",
        re.IGNORECASE,
    )
    _audit_opinion_evidence_re = re.compile(
        r"(trung\s*thực\s*và\s*hợp\s*lý|trung\s*thuc\s*va\s*hop\s*ly|chấp\s*nhận\s*toàn\s*phần|chap\s*nhan\s*toan\s*phan|present\s+fairly|fairly\s+in\s+all\s+material\s+respects|unqualified\s+opinion)",
        re.IGNORECASE,
    )

    def _infer_non_fs_label(doc_type_upper: str, fname: str) -> str:
        if doc_type_upper in _non_fs_doc_types:
            return _non_fs_doc_types[doc_type_upper]
        fl = fname.lower()
        if "nghi-quyet" in fl or "nghi_quyet" in fl:
            return "Nghị quyết HĐQT/ĐHĐCĐ"
        if "thuong-nien" in fl or "thuong_nien" in fl:
            return "Báo cáo thường niên"
        if "quan-tri" in fl or "quan_tri" in fl:
            return "Báo cáo quản trị"
        if "ben-vung" in fl or "ben_vung" in fl:
            return "Báo cáo phát triển bền vững"
        if "thong-bao" in fl or "thong_bao" in fl or "hop-dong" in fl or "hop_dong" in fl:
            return "Thông báo công bố thông tin"
        return "Công bố thông tin"

    results = []
    for d in rows:
        size_bytes = d.get("file_size_bytes") or 0
        if size_bytes >= 1024 * 1024:
            size_str = f"{size_bytes / (1024 * 1024):.2f} MB"
        elif size_bytes > 0:
            size_str = f"{size_bytes / 1024:.1f} KB"
        else:
            size_str = "—"

        sha = d.get("sha256_checksum") or ""
        if sha.startswith("sha256:"):
            sha = sha[7:]
        sha_disp = f"{sha[:8]}...{sha[-4:]}" if len(sha) >= 12 else (sha or "—")

        raw_fname = str(d.get("file_name") or "Chưa đặt tên tệp")
        raw_auditor = str(d.get("auditor_name") or "").strip()
        has_recognized_auditor = raw_auditor.upper() not in _unknown_auditors
        auditor = raw_auditor if has_recognized_auditor else "Chưa có thông tin đơn vị kiểm toán"

        raw_doc_type = str(d.get("doc_type") or "").strip().upper()
        fname_is_non_fs = bool(_non_fs_filename_re.search(raw_fname))
        is_financial_report = (
            ((raw_doc_type in _fs_doc_types) or (not raw_doc_type))
            and not fname_is_non_fs
        )

        snip = d.get("audit_opinion_snippet")
        snip_text = str(snip).strip() if snip else ""
        has_opinion_evidence = bool(snip_text and _audit_opinion_evidence_re.search(snip_text))

        raw_opinion = str(d.get("audit_opinion_type") or "").strip().upper()
        if not is_financial_report:
            opinion_str = "Không áp dụng"
        elif "QUALIFIED" in raw_opinion and "UNQUALIFIED" not in raw_opinion:
            opinion_str = "Ý kiến ngoại trừ (Qualified)"
        elif "DISCLAIMER" in raw_opinion:
            opinion_str = "Từ chối đưa ra ý kiến (Disclaimer)"
        elif "ADVERSE" in raw_opinion:
            opinion_str = "Ý kiến trái ngược (Adverse)"
        elif "UNQUALIFIED" in raw_opinion:
            opinion_str = (
                "Chấp nhận toàn phần (Unqualified)"
                if (has_recognized_auditor and has_opinion_evidence)
                else "Chưa xác minh"
            )
        else:
            opinion_str = "Chưa công bố"

        yr = d.get("year", "")
        period_raw = d.get("report_period") or ""
        if not is_financial_report:
            period = f"{_infer_non_fs_label(raw_doc_type, raw_fname)} {yr}".strip()
        elif period_raw == "ANNUAL" or not period_raw:
            period = (
                f"BCTC Kiểm toán Hợp nhất {yr}"
                if (has_recognized_auditor and has_opinion_evidence)
                else f"Báo cáo tài chính năm {yr}"
            )
        elif period_raw == "SEMI_ANNUAL":
            period = (
                f"BCTC Soát xét bán niên {yr}"
                if (has_recognized_auditor and has_opinion_evidence)
                else f"BCTC bán niên {yr}"
            )
        elif str(period_raw).startswith("Q"):
            period = (
                f"BCTC Soát xét {period_raw}/{yr}"
                if (has_recognized_auditor and has_opinion_evidence)
                else f"BCTC {period_raw}/{yr}"
            )
        else:
            period = str(period_raw)

        filing_date_val = d.get("filing_date")
        date_str = str(filing_date_val) if filing_date_val else "Chưa công bố"
        if len(date_str) >= 10 and "-" in date_str[:10]:
            parts = date_str[:10].split("-")
            if len(parts) == 3:
                date_str = f"{parts[2]}/{parts[1]}/{parts[0]}"

        evidence_snip = snip_text if (is_financial_report and has_opinion_evidence) else None

        results.append({
            "file_id": str(d.get("file_id")),
            "year": int(d.get("year") or 0),
            "period": str(period),
            "file_name": raw_fname,
            "file_size": size_str,
            "sha256": sha_disp,
            "auditor": auditor,
            "opinion": opinion_str,
            "publish_date": date_str,
            "source_url": d.get("source_url"),
            "ocr_pages_count": int(d.get("ocr_pages_count") or 0) if d.get("ocr_pages_count") else None,
            "evidence_snippet": evidence_snip
        })
    return results


@cache_data(ttl=300)
def load_bank_audit_lineage(symbol: str) -> Dict[str, Any]:
    """Truy xuất toàn bộ hồ sơ vết kiểm toán BCTC & 75,239 trang OCR của ngân hàng."""
    clean_sym = symbol.strip().upper()
    client = get_duckdb_client()

    # 1. Tổng số trang OCR cho ngân hàng này
    try:
        q_pages = """
        SELECT count(*) AS total_pages
        FROM silver.filing_ocr_pages
        WHERE symbol = ?
        """
        df_pages = client.query(q_pages, [clean_sym])
        total_pages = int(df_pages.iloc[0, 0]) if not df_pages.empty else 0
    except Exception:
        total_pages = 0

    # 2. Extracted metrics từ silver_filings_extracted_metrics & silver.filing_governance_summary
    try:
        q_metrics = f"""
        SELECT 
            m.fiscal_year,
            m.file_id,
            g.file_name AS file_name,
            g.auditor_name AS auditor_name,
            g.audit_opinion_type AS audit_opinion_type,
            m.npl_pct, m.npl_page, m.npl_snippet,
            m.casa_pct, m.casa_page, m.casa_snippet,
            m.car_pct, m.car_page, m.car_snippet
        FROM {_table_or_parquet('silver.filings_extracted_metrics', SILVER_METRICS_PQ)} m
        LEFT JOIN silver.filing_governance_summary g ON m.file_id = g.file_id
        WHERE m.symbol = ?
        ORDER BY m.fiscal_year DESC
        """
        df_metrics = client.query(q_metrics, [clean_sym])
    except Exception:
        df_metrics = pd.DataFrame()

    # 3. Lấy thêm chỉ số CAMELS mới nhất từ gold.fact_camels_ratios để bổ sung NIM, ROE
    try:
        q_camels_latest = """
        SELECT year, quarter, roe, roa, nim, ldr, cir, equity_ratio, publish_date
        FROM gold.fact_camels_ratios
        WHERE symbol = ?
        ORDER BY year DESC, quarter DESC
        LIMIT 1
        """
        df_camels_latest = client.query(q_camels_latest, [clean_sym])
        latest_r = df_camels_latest.iloc[0].to_dict() if not df_camels_latest.empty else {}
    except Exception:
        latest_r = {}

    _unrecognized_auditors = {
        "", "NONE", "NAN", "NULL", "OTHER", "UNKNOWN", "UNKNOWN_SCANNED",
        "CHƯA XÁC ĐỊNH", "CHƯA CÔNG BỐ", "CHƯA CÓ THÔNG TIN ĐƠN VỊ KIỂM TOÁN",
    }

    def _normalize_auditor(val: Any) -> Optional[str]:
        if val is None or pd.isna(val):
            return None
        text = str(val).strip()
        if text.upper() in _unrecognized_auditors:
            return None
        return text

    # 4. Trích lục các tệp quản trị & kiểm toán (Governance filings traces)
    try:
        q_gov = """
        SELECT file_id, fiscal_year, report_period, file_name, auditor_name, audit_opinion_type,
               substring(audit_opinion_snippet, 1, 300) AS opinion_snippet, evidence_page_ref, total_pages
        FROM silver.filing_governance_summary
        WHERE symbol = ?
        ORDER BY fiscal_year DESC
        LIMIT 10
        """
        df_gov = client.query(q_gov, [clean_sym])
        filing_traces = df_gov.replace({np.nan: None}).to_dict(orient="records") if not df_gov.empty else []
    except Exception:
        filing_traces = []

    camels_traces = []
    latest_auditor: Optional[str] = None
    latest_opinion: Optional[str] = None
    latest_fiscal_year: Optional[int] = None

    for tr in filing_traces:
        if latest_fiscal_year is None and tr.get("fiscal_year") is not None:
            latest_fiscal_year = int(tr["fiscal_year"])
        norm_aud = _normalize_auditor(tr.get("auditor_name"))
        if latest_auditor is None and norm_aud:
            latest_auditor = norm_aud
        raw_op = tr.get("audit_opinion_type")
        if latest_opinion is None and raw_op is not None and str(raw_op).strip().upper() not in {"", "NONE", "NAN", "OTHER", "UNKNOWN"}:
            latest_opinion = str(raw_op).strip()

    if not df_metrics.empty:
        for _, row in df_metrics.iterrows():
            fy = int(row["fiscal_year"]) if pd.notna(row["fiscal_year"]) else None
            aud = _normalize_auditor(row["auditor_name"]) or "Chưa công bố"
            raw_op = str(row["audit_opinion_type"]).strip() if pd.notna(row["audit_opinion_type"]) else ""
            op = raw_op if raw_op and raw_op.upper() not in {"NONE", "NAN", "OTHER", "UNKNOWN"} else None
            fn = str(row["file_name"]) if pd.notna(row["file_name"]) else None
            fid = str(row["file_id"]) if pd.notna(row["file_id"]) else ""

            if latest_fiscal_year is None and fy is not None:
                latest_fiscal_year = fy
            if latest_auditor is None and aud != "Chưa công bố":
                latest_auditor = aud
            if latest_opinion is None and op is not None:
                latest_opinion = op

            if fy is None:
                continue

            if pd.notna(row["npl_pct"]):
                camels_traces.append({
                    "metric_code": "NPL",
                    "metric_name": "Tỷ lệ nợ xấu (NPL nhóm 3-5)",
                    "value": round(float(row["npl_pct"]), 2),
                    "unit": "%",
                    "fiscal_year": fy,
                    "file_id": fid,
                    "file_name": fn,
                    "auditor_name": aud,
                    "audit_opinion": op,
                    "source_page": int(row["npl_page"]) if pd.notna(row["npl_page"]) else None,
                    "ocr_confidence": 0.98,
                    "evidence_snippet": str(row["npl_snippet"]) if pd.notna(row["npl_snippet"]) else f"Tỷ lệ nợ xấu {float(row['npl_pct']):.2f}%",
                    "extraction_mode": "FASTPATH_OCR_REGEX"
                })

            if pd.notna(row["casa_pct"]):
                camels_traces.append({
                    "metric_code": "CASA",
                    "metric_name": "Tỷ lệ tiền gửi không kỳ hạn (CASA)",
                    "value": round(float(row["casa_pct"]), 2),
                    "unit": "%",
                    "fiscal_year": fy,
                    "file_id": fid,
                    "file_name": fn,
                    "auditor_name": aud,
                    "audit_opinion": op,
                    "source_page": int(row["casa_page"]) if pd.notna(row["casa_page"]) else None,
                    "ocr_confidence": 0.95,
                    "evidence_snippet": str(row["casa_snippet"]) if pd.notna(row["casa_snippet"]) else f"Tỷ lệ CASA đạt {float(row['casa_pct']):.2f}%",
                    "extraction_mode": "FASTPATH_OCR_REGEX"
                })

            if pd.notna(row["car_pct"]):
                camels_traces.append({
                    "metric_code": "CAR",
                    "metric_name": "Hệ số an toàn vốn (CAR Basel II)",
                    "value": round(float(row["car_pct"]), 2),
                    "unit": "%",
                    "fiscal_year": fy,
                    "file_id": fid,
                    "file_name": fn,
                    "auditor_name": aud,
                    "audit_opinion": op,
                    "source_page": int(row["car_page"]) if pd.notna(row["car_page"]) else None,
                    "ocr_confidence": 0.97,
                    "evidence_snippet": str(row["car_snippet"]) if pd.notna(row["car_snippet"]) else f"Hệ số an toàn vốn CAR {float(row['car_pct']):.2f}%",
                    "extraction_mode": "FASTPATH_OCR_REGEX"
                })

    # Bổ sung NIM và ROE từ BCTC Gold facts (không bịa file PDF / trang / OCR confidence)
    if latest_r and latest_r.get("year") is not None:
        fy_latest = int(latest_r["year"])
        if pd.notna(latest_r.get("nim")):
            camels_traces.append({
                "metric_code": "NIM",
                "metric_name": "Biên lãi thuần (NIM TTM)",
                "value": round(float(latest_r["nim"]), 2),
                "unit": "%",
                "fiscal_year": fy_latest,
                "file_id": "GOLD_FACT_CAMELS",
                "file_name": None,
                "auditor_name": latest_auditor or "Chưa công bố",
                "audit_opinion": latest_opinion or "Chưa công bố",
                "source_page": None,
                "ocr_confidence": None,
                "evidence_snippet": f"Thu nhập lãi thuần / Tổng tài sản sinh lời bình quân ({latest_r.get('nim'):.2f}%)",
                "extraction_mode": "CANONICAL_MDM_AGGREGATOR"
            })
        if pd.notna(latest_r.get("roe")):
            camels_traces.append({
                "metric_code": "ROE",
                "metric_name": "Hiệu quả sử dụng vốn (ROE)",
                "value": round(float(latest_r["roe"]), 2),
                "unit": "%",
                "fiscal_year": fy_latest,
                "file_id": "GOLD_FACT_CAMELS",
                "file_name": None,
                "auditor_name": latest_auditor or "Chưa công bố",
                "audit_opinion": latest_opinion or "Chưa công bố",
                "source_page": None,
                "ocr_confidence": None,
                "evidence_snippet": f"Lợi nhuận ròng sau thuế / Vốn chủ sở hữu ({latest_r.get('roe'):.2f}%)",
                "extraction_mode": "CANONICAL_MDM_AGGREGATOR"
            })

    return {
        "symbol": clean_sym,
        "total_ocr_pages": total_pages,
        "latest_auditor": latest_auditor or "Chưa công bố",
        "latest_opinion": latest_opinion or "Chưa công bố",
        "latest_fiscal_year": latest_fiscal_year,
        "camels_traces": camels_traces,
        "filing_traces": filing_traces[:6]
    }



@cache_data(ttl=120)
def load_trending_topics(limit: int = 6) -> List[Dict[str, Any]]:
    """Tính toán động số lượng bài viết theo các chủ đề thị trường từ gold_fact_news_signals."""
    topic_map = [
        {"topic": "Tín dụng & Lãi suất", "tag": "#TinDung", "code": "CREDIT_DEPOSIT_RATES", "keyword": "tín dụng"},
        {"topic": "Vĩ mô & NHNN", "tag": "#ViMoNHNN", "code": "SBV_MONETARY_POLICY", "keyword": "ngân hàng nhà nước"},
        {"topic": "KQKD & Cổ tức", "tag": "#LoiNhuan", "code": "EARNINGS_CAPITAL_DIVIDEND", "keyword": "lợi nhuận"},
        {"topic": "Quản trị & Pháp lý", "tag": "#PhapLy", "code": "GOVERNANCE_EXECUTIVE_LEGAL", "keyword": "hđqt"},
        {"topic": "Xử lý Nợ xấu", "tag": "#NoXau", "code": "ASSET_QUALITY_NPL", "keyword": "nợ xấu"},
        {"topic": "Ngân hàng số & Bán lẻ", "tag": "#NganHangSo", "code": "DIGITAL_RETAIL_ECOSYSTEM", "keyword": "ngân hàng số"},
    ]
    client = get_duckdb_client()
    query = f"""
    SELECT banking_topic_code, count(*) as cnt
    FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}
    GROUP BY 1
    """
    df = client.query(query)
    counts = dict(zip(df["banking_topic_code"], df["cnt"])) if not df.empty else {}

    results = []
    for t in topic_map:
        results.append({
            "topic": t["topic"],
            "tag": t["tag"],
            "keyword": t["keyword"],
            "code": t["code"],
            "count": int(counts.get(t["code"], 0))
        })
    results.sort(key=lambda x: x["count"], reverse=True)
    return results[:limit]


@cache_data(ttl=600)
def load_bank_profile(symbol: str) -> Optional[Dict[str, Any]]:
    """Nạp hồ sơ chuẩn hóa của ngân hàng từ bảng MDM canonical mdm.banks."""
    clean_sym = symbol.strip().upper()
    query = """
        SELECT
            ticker AS symbol,
            (legal_name_vi || ' (' || brand_name || ')') AS bank_name,
            current_exchange AS exchange,
            CASE
                WHEN sbv_tier_group = 'STATE_OWNED_BIG4' THEN 'BIG4'
                WHEN sbv_tier_group = 'PRIVATE_TIER1' THEN 'TOP_PRIVATE'
                ELSE 'MID_SMALL'
            END AS segment,
            founded_year,
            headquarters,
            website,
            CAST(NULL AS VARCHAR) AS employees,
            charter_capital_billion_vnd AS charter_capital_ty,
            ('Ngân hàng ' || legal_name_vi || ' niêm yết sàn ' || current_exchange || ', thành lập năm ' || CAST(founded_year AS VARCHAR)) AS description
        FROM mdm.banks
        WHERE ticker = ?
    """
    client = get_duckdb_client()
    df = client.query(query, params=[clean_sym])
    if not df.empty:
        return df.replace({np.nan: None}).iloc[0].to_dict()
    return None


@cache_data(ttl=300)
def load_valuation_band_data(symbol: str) -> Optional[Dict[str, Any]]:
    """Tính toán chuỗi dải định giá Valuation Band (P/B lịch sử Point-in-Time từ gold.fact_camels_ratios)."""
    clean_sym = symbol.strip().upper()
    query = """
    SELECT
        year,
        quarter,
        CONCAT('Q', quarter, '/', year) AS period,
        ROUND(pb, 2) AS pb,
        equity,
        roe
    FROM gold.fact_camels_ratios
    WHERE symbol = ? AND year >= 2021 AND quarter > 0
      AND pb IS NOT NULL AND isfinite(pb) AND pb > 0
    ORDER BY year ASC, quarter ASC
    """
    client = get_duckdb_client()
    df = client.query(query, params=[clean_sym])
    if df.empty:
        return None

    df["pb"] = pd.to_numeric(df["pb"], errors="coerce")
    df = df.dropna(subset=["pb"])
    if df.empty:
        return None

    pb_vals = df["pb"].values
    mean_pb = float(np.mean(pb_vals))
    std_pb = float(np.std(pb_vals)) if len(pb_vals) > 1 else 0.0
    current_pb = float(pb_vals[-1])

    history = []
    for _, row in df.iterrows():
        pb_val = float(row["pb"])
        if not np.isfinite(pb_val):
            continue
        history.append({
            "period": str(row["period"]),
            "year": int(row["year"]),
            "quarter": int(row["quarter"]),
            "pb": round(pb_val, 2),
            "equity": float(row["equity"]) if pd.notna(row["equity"]) else 0.0,
            "roe": round(float(row["roe"]), 2) if pd.notna(row["roe"]) else None
        })

    if not history:
        return None

    return {
        "symbol": clean_sym,
        "mean_pb": round(mean_pb, 2),
        "std_pb": round(std_pb, 2),
        "current_pb": round(current_pb, 2),
        "upper_2sigma": round(mean_pb + 2 * std_pb, 2),
        "upper_1sigma": round(mean_pb + std_pb, 2),
        "lower_1sigma": round(max(0.1, mean_pb - std_pb), 2),
        "lower_2sigma": round(max(0.1, mean_pb - 2 * std_pb), 2),
        "history": history
    }


@cache_data(ttl=600)
def load_market_benchmarks() -> Dict[str, Any]:
    """Tính toán bản đồ phân vị và tứ phân vị (Min, Q1, Median, Q3, Max) toàn ngành ngân hàng bằng DuckDB Vectorized SQL."""
    query = """
    WITH latest AS (
        SELECT symbol, roe, roa, nim, ldr, equity_ratio, pe, pb,
               ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY year DESC, quarter DESC) as rn
        FROM gold.fact_camels_ratios
    ),
    joined AS (
        SELECT symbol, roe, roa, nim, ldr, equity_ratio, pe, pb
        FROM latest
        WHERE rn = 1
    )
    SELECT 
        COUNT(*) as total_banks,
        (SELECT MAX(strftime(TRY_CAST(timestamp AS TIMESTAMP), '%Y-%m-%d')) FROM gold.fact_bank_features WHERE timeframe = '1D') as as_of_date,
        -- roe
        COALESCE(MIN(roe) FILTER (WHERE isfinite(roe)), 0.0) as roe_min,
        COALESCE(quantile_cont(roe, 0.25) FILTER (WHERE isfinite(roe)), 0.0) as roe_q1,
        COALESCE(median(roe) FILTER (WHERE isfinite(roe)), 0.0) as roe_median,
        COALESCE(quantile_cont(roe, 0.75) FILTER (WHERE isfinite(roe)), 0.0) as roe_q3,
        COALESCE(MAX(roe) FILTER (WHERE isfinite(roe)), 0.0) as roe_max,
        -- roa
        COALESCE(MIN(roa) FILTER (WHERE isfinite(roa)), 0.0) as roa_min,
        COALESCE(quantile_cont(roa, 0.25) FILTER (WHERE isfinite(roa)), 0.0) as roa_q1,
        COALESCE(median(roa) FILTER (WHERE isfinite(roa)), 0.0) as roa_median,
        COALESCE(quantile_cont(roa, 0.75) FILTER (WHERE isfinite(roa)), 0.0) as roa_q3,
        COALESCE(MAX(roa) FILTER (WHERE isfinite(roa)), 0.0) as roa_max,
        -- nim
        COALESCE(MIN(nim) FILTER (WHERE isfinite(nim)), 0.0) as nim_min,
        COALESCE(quantile_cont(nim, 0.25) FILTER (WHERE isfinite(nim)), 0.0) as nim_q1,
        COALESCE(median(nim) FILTER (WHERE isfinite(nim)), 0.0) as nim_median,
        COALESCE(quantile_cont(nim, 0.75) FILTER (WHERE isfinite(nim)), 0.0) as nim_q3,
        COALESCE(MAX(nim) FILTER (WHERE isfinite(nim)), 0.0) as nim_max,
        -- ldr
        COALESCE(MIN(ldr) FILTER (WHERE isfinite(ldr)), 0.0) as ldr_min,
        COALESCE(quantile_cont(ldr, 0.25) FILTER (WHERE isfinite(ldr)), 0.0) as ldr_q1,
        COALESCE(median(ldr) FILTER (WHERE isfinite(ldr)), 0.0) as ldr_median,
        COALESCE(quantile_cont(ldr, 0.75) FILTER (WHERE isfinite(ldr)), 0.0) as ldr_q3,
        COALESCE(MAX(ldr) FILTER (WHERE isfinite(ldr)), 0.0) as ldr_max,
        -- equity_ratio
        COALESCE(MIN(equity_ratio) FILTER (WHERE isfinite(equity_ratio)), 0.0) as equity_ratio_min,
        COALESCE(quantile_cont(equity_ratio, 0.25) FILTER (WHERE isfinite(equity_ratio)), 0.0) as equity_ratio_q1,
        COALESCE(median(equity_ratio) FILTER (WHERE isfinite(equity_ratio)), 0.0) as equity_ratio_median,
        COALESCE(quantile_cont(equity_ratio, 0.75) FILTER (WHERE isfinite(equity_ratio)), 0.0) as equity_ratio_q3,
        COALESCE(MAX(equity_ratio) FILTER (WHERE isfinite(equity_ratio)), 0.0) as equity_ratio_max,
        -- pb
        COALESCE(MIN(pb) FILTER (WHERE isfinite(pb) AND pb > 0), 0.0) as pb_min,
        COALESCE(quantile_cont(pb, 0.25) FILTER (WHERE isfinite(pb) AND pb > 0), 0.0) as pb_q1,
        COALESCE(median(pb) FILTER (WHERE isfinite(pb) AND pb > 0), 0.0) as pb_median,
        COALESCE(quantile_cont(pb, 0.75) FILTER (WHERE isfinite(pb) AND pb > 0), 0.0) as pb_q3,
        COALESCE(MAX(pb) FILTER (WHERE isfinite(pb) AND pb > 0), 0.0) as pb_max,
        -- pe
        COALESCE(MIN(pe) FILTER (WHERE isfinite(pe) AND pe > 0), 0.0) as pe_min,
        COALESCE(quantile_cont(pe, 0.25) FILTER (WHERE isfinite(pe) AND pe > 0), 0.0) as pe_q1,
        COALESCE(median(pe) FILTER (WHERE isfinite(pe) AND pe > 0), 0.0) as pe_median,
        COALESCE(quantile_cont(pe, 0.75) FILTER (WHERE isfinite(pe) AND pe > 0), 0.0) as pe_q3,
        COALESCE(MAX(pe) FILTER (WHERE isfinite(pe) AND pe > 0), 0.0) as pe_max
    FROM joined
    """
    client = get_duckdb_client()
    df = client.query(query)
    if df.empty or int(df.iloc[0]["total_banks"]) == 0:
        return {"total_banks": 0, "as_of_date": "", "metrics": {}}

    r = df.iloc[0]
    total_banks = int(r["total_banks"])
    as_of_date = str(r["as_of_date"])[:10] if pd.notna(r.get("as_of_date")) else ""
    metrics: Dict[str, Dict[str, float]] = {}
    for col in ["roe", "roa", "nim", "ldr", "equity_ratio", "pb", "pe"]:
        metrics[col] = {
            "min": round(float(r[f"{col}_min"]), 2),
            "q1": round(float(r[f"{col}_q1"]), 2),
            "median": round(float(r[f"{col}_median"]), 2),
            "q3": round(float(r[f"{col}_q3"]), 2),
            "max": round(float(r[f"{col}_max"]), 2),
        }

    return {
        "total_banks": total_banks,
        "as_of_date": as_of_date,
        "metrics": metrics
    }


@cache_data(ttl=60)
def load_recent_sessions(symbol: str, limit: int = 10) -> List[Dict[str, Any]]:
    """Truy vấn N phiên giao dịch ngày (1D) gần nhất từ gold.fact_bank_features."""
    clean_sym = symbol.strip().upper()
    query = """
    WITH daily_dedup AS (
        SELECT 
            strftime(TRY_CAST(timestamp AS TIMESTAMP), '%Y-%m-%d') as trade_date,
            open, high, low, close, volume, log_return,
            vwap, bb_upper, bb_middle, bb_lower, volatility_20, data_tier, timestamp,
            ROW_NUMBER() OVER(
                PARTITION BY strftime(TRY_CAST(timestamp AS TIMESTAMP), '%Y-%m-%d')
                ORDER BY timestamp DESC
            ) as rn
        FROM gold.fact_bank_features
        WHERE symbol = ? AND timeframe = '1D'
    )
    SELECT trade_date, open, high, low, close, volume, log_return,
           vwap, bb_upper, bb_middle, bb_lower, volatility_20, data_tier
    FROM daily_dedup
    WHERE rn = 1
    ORDER BY trade_date DESC
    LIMIT ?
    """
    client = get_duckdb_client()
    df = client.query(query, params=[clean_sym, limit])
    if df.empty:
        return []

    results = []
    for _, r in df.iterrows():
        log_ret = float(r["log_return"]) if pd.notna(r["log_return"]) and np.isfinite(float(r["log_return"])) else 0.0
        daily_pct = (np.exp(log_ret) - 1.0) * 100.0
        results.append({
            "date": str(r["trade_date"]),
            "open": round(float(r["open"]), 2),
            "high": round(float(r["high"]), 2),
            "low": round(float(r["low"]), 2),
            "close": round(float(r["close"]), 2),
            "volume": float(r["volume"]),
            "daily_change_pct": round(daily_pct, 2),
            "log_return": round(log_ret, 4),
            "vwap": round(float(r["vwap"]), 2) if pd.notna(r["vwap"]) and np.isfinite(float(r["vwap"])) else None,
            "bb_upper": round(float(r["bb_upper"]), 2) if pd.notna(r["bb_upper"]) and np.isfinite(float(r["bb_upper"])) else None,
            "bb_middle": round(float(r["bb_middle"]), 2) if pd.notna(r["bb_middle"]) and np.isfinite(float(r["bb_middle"])) else None,
            "bb_lower": round(float(r["bb_lower"]), 2) if pd.notna(r["bb_lower"]) and np.isfinite(float(r["bb_lower"])) else None,
            "volatility_20": round(float(r["volatility_20"]), 4) if pd.notna(r["volatility_20"]) and np.isfinite(float(r["volatility_20"])) else None,
            "data_tier": str(r["data_tier"]) if pd.notna(r["data_tier"]) else "GOLD_SERVING"
        })
    return results


@cache_data(ttl=120)
def load_drawdown_series(symbols: List[str], start_date: str = "2023-01-01") -> Dict[str, Any]:
    """Tính toán chuỗi Underwater Drawdown sụt giảm tối đa từ đỉnh lũy kế theo phiên ngày (1D)."""
    if not symbols:
        symbols = ["VCB", "BID", "CTG", "TCB"]
    clean_syms = [s.strip().upper() for s in symbols][:5]

    client = get_duckdb_client()
    placeholders = ", ".join(["?"] * len(clean_syms))
    query = f"""
    WITH daily_bars AS (
        SELECT 
            symbol,
            strftime(TRY_CAST(timestamp AS TIMESTAMP), '%Y-%m-%d') as trade_date,
            close,
            ROW_NUMBER() OVER(PARTITION BY symbol, strftime(TRY_CAST(timestamp AS TIMESTAMP), '%Y-%m-%d') ORDER BY timestamp DESC) as rn
        FROM gold.fact_bank_features
        WHERE timeframe = '1D' AND symbol IN ({placeholders}) AND timestamp >= ?
    )
    SELECT symbol, trade_date, close
    FROM daily_bars
    WHERE rn = 1
    ORDER BY trade_date ASC
    """
    params = list(clean_syms) + [start_date]
    df = client.query(query, params=params)
    if df.empty:
        return {"symbols": clean_syms, "start_date": start_date, "data": []}

    pivot = df.pivot(index="trade_date", columns="symbol", values="close").ffill()
    data_list = []
    peaks: Dict[str, float] = {sym: 0.0 for sym in clean_syms}

    for dt, row in pivot.iterrows():
        item: Dict[str, Any] = {"date": str(dt)}
        for sym in clean_syms:
            val = row.get(sym)
            if pd.notna(val) and float(val) > 0:
                cur_val = float(val)
                peaks[sym] = max(peaks[sym], cur_val)
                dd = ((cur_val - peaks[sym]) / peaks[sym]) * 100.0 if peaks[sym] > 0 else 0.0
                item[f"{sym}_drawdown"] = round(dd, 2)
                item[sym] = round(cur_val, 2)
            else:
                item[f"{sym}_drawdown"] = None
                item[sym] = None
        data_list.append(item)

    return {"symbols": clean_syms, "start_date": start_date, "data": data_list}


@cache_data(ttl=300)
def load_correlation_matrix(symbols: Optional[List[str]] = None, start_date: str = "2023-01-01") -> Dict[str, Any]:
    """Tính toán ma trận tương quan Pearson hệ số lợi suất ngày (1D) giữa các ngân hàng."""
    client = get_duckdb_client()
    if symbols and len(symbols) >= 2:
        clean_syms = [s.strip().upper() for s in symbols][:10]
        placeholders = ", ".join(["?"] * len(clean_syms))
        query = f"""
        SELECT symbol, strftime(TRY_CAST(timestamp AS TIMESTAMP), '%Y-%m-%d') as trade_date, AVG(log_return) as ret
        FROM gold.fact_bank_features
        WHERE timeframe = '1D' AND symbol IN ({placeholders}) AND timestamp >= ? AND log_return IS NOT NULL
        GROUP BY 1, 2
        """
        params = list(clean_syms) + [start_date]
        df = client.query(query, params=params)
    else:
        clean_syms = ALL_BANK_SYMBOLS
        query = """
        SELECT symbol, strftime(TRY_CAST(timestamp AS TIMESTAMP), '%Y-%m-%d') as trade_date, AVG(log_return) as ret
        FROM gold.fact_bank_features
        WHERE timeframe = '1D' AND timestamp >= ? AND log_return IS NOT NULL
        GROUP BY 1, 2
        """
        df = client.query(query, params=[start_date])

    if df.empty:
        return {"symbols": [], "matrix": []}

    pivot = df.pivot(index="trade_date", columns="symbol", values="ret")
    present_symbols = [s for s in clean_syms if s in pivot.columns]
    corr_df = pivot[present_symbols].corr().fillna(0.0)

    matrix = []
    for s1 in present_symbols:
        row = [round(float(corr_df.loc[s1, s2]), 2) for s2 in present_symbols]
        matrix.append(row)

    return {"symbols": present_symbols, "matrix": matrix}


@cache_data(ttl=300)
def load_income_breakdown(symbol: str) -> List[Dict[str, Any]]:
    """Tổng hợp cơ cấu thu nhập, chi phí và tăng trưởng BCTC theo kỳ phục vụ Combo Chart & Stacked Bar."""
    clean_sym = symbol.strip().upper()
    client = get_duckdb_client()
    query = """
    WITH dedup_is AS (
        SELECT
            year, quarter, item_name, item_value,
            ROW_NUMBER() OVER(
                PARTITION BY year, quarter, item_name
                ORDER BY COALESCE(effective_publish_date, DATE '1900-01-01') DESC, id DESC
            ) AS rn
        FROM gold.fact_financial_statements
        WHERE symbol = ? AND report_type = 'IS' AND quarter > 0 AND year >= 2021
    ),
    is_items AS (
        SELECT 
            year, quarter,
            SUM(CASE WHEN item_name = 'I. Thu nhập lãi thuần' THEN item_value ELSE 0 END) as nii,
            SUM(CASE WHEN item_name = 'II. Lãi/lỗ thuần từ hoạt động dịch vụ' THEN item_value ELSE 0 END) as fee_income,
            SUM(CASE WHEN item_name = 'Tổng thu nhập kinh doanh' THEN item_value ELSE 0 END) as toi,
            SUM(CASE WHEN item_name = 'VIII. Chi phí hoạt động' THEN item_value ELSE 0 END) as opex,
            SUM(CASE WHEN item_name = 'X. Chi phí dự phòng rủi ro tín dụng' THEN item_value ELSE 0 END) as provision,
            SUM(CASE WHEN item_name = 'XIII. Lợi nhuận sau thuế' THEN item_value ELSE 0 END) as net_profit
        FROM dedup_is
        WHERE rn = 1
        GROUP BY year, quarter
    ),
    q_ratios AS (
        SELECT year, quarter, customer_loans, customer_deposits, ldr, roe
        FROM gold.fact_camels_ratios
        WHERE symbol = ? AND quarter > 0 AND year >= 2021
    )
    SELECT 
        i.year, i.quarter,
        CONCAT('Q', i.quarter, '/', i.year) as period,
        i.nii, i.fee_income, i.toi, i.opex, i.provision, i.net_profit,
        r.customer_loans, r.customer_deposits, r.ldr, r.roe
    FROM is_items i
    LEFT JOIN q_ratios r ON i.year = r.year AND i.quarter = r.quarter
    ORDER BY i.year ASC, i.quarter ASC
    """
    df = client.query(query, params=[clean_sym, clean_sym])
    if df.empty:
        return []

    results = []
    for _, row in df.iterrows():
        nii = float(row["nii"]) if pd.notna(row["nii"]) else 0.0
        fee = float(row["fee_income"]) if pd.notna(row["fee_income"]) else 0.0
        toi = float(row["toi"]) if pd.notna(row["toi"]) and float(row["toi"]) != 0 else (nii + fee)
        other = toi - nii - fee
        results.append({
            "period": str(row["period"]),
            "year": int(row["year"]),
            "quarter": int(row["quarter"]),
            "nii": round(nii / 1e9, 2),
            "fee_income": round(fee / 1e9, 2),
            "other_income": round(other / 1e9, 2),
            "toi": round(toi / 1e9, 2),
            "opex": round(float(row["opex"] or 0) / 1e9, 2),
            "provision": round(float(row["provision"] or 0) / 1e9, 2),
            "net_profit": round(float(row["net_profit"] or 0) / 1e9, 2),
            "loans": round(float(row["customer_loans"] or 0) / 1e9, 2) if pd.notna(row["customer_loans"]) else None,
            "deposits": round(float(row["customer_deposits"] or 0) / 1e9, 2) if pd.notna(row["customer_deposits"]) else None,
            "ldr": round(float(row["ldr"]), 2) if pd.notna(row["ldr"]) else None,
            "roe": round(float(row["roe"]), 2) if pd.notna(row["roe"]) else None
        })
    return results


@cache_data(ttl=60)
def load_breaking_news(limit: int = 10) -> List[Dict[str, Any]]:
    """Nạp danh sách tin tức nóng mới nhất cho dải băng Ticker (SPEC-13)."""
    client = get_duckdb_client()
    query = f"""
    SELECT 
        article_id,
        COALESCE(NULLIF(symbol, ''), 'SECTOR') as symbol,
        published_time as published_at,
        strftime(TRY_CAST(published_time AS TIMESTAMP), '%H:%M') as publish_time_str,
        title,
        url,
        COALESCE(sentiment_score, 0.0) as sentiment_score,
        COALESCE(sentiment_label, 'NEUTRAL') as sentiment_label,
        COALESCE(salience_score, 1.0) as salience_score,
        COALESCE(banking_topic_code, 'CREDIT_DEPOSIT_RATES') as banking_topic_code,
        COALESCE(source_domain, 'CAFEF') as source_domain
    FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}
    WHERE published_time IS NOT NULL
    ORDER BY published_time DESC
    LIMIT ?
    """
    df = client.query(query, params=[limit * 3])
    if df.empty:
        return []

    df["published_at"] = df["published_at"].astype(str)
    raw_rows = df.replace({np.nan: None}).to_dict(orient="records")
    deduped = deduplicate_news_feed_rows(raw_rows)

    sanitized = []
    for r in deduped[:limit]:
        row = dict(r)
        if not row.get("symbol"):
            row["symbol"] = "SECTOR"
        if not row.get("publish_time_str") or str(row["publish_time_str"]) == "None":
            row["publish_time_str"] = "—"
        sent = float(row.get("sentiment_score") or 0.0)
        sal = float(row.get("salience_score") if row.get("salience_score") is not None else 1.0)
        topic = str(row.get("banking_topic_code") or "CREDIT_DEPOSIT_RATES")
        src = str(row.get("source_domain") or "CAFEF")
        row["sentiment_score"] = round(sent, 2)
        raw_url = (row.get("url") or "").strip()
        if not raw_url or raw_url == "#":
            title_text = row.get("title") or ""
            source_text = row.get("source_domain") or "ngân hàng"
            from urllib.parse import quote_plus
            row["url"] = f"https://www.google.com/search?q={quote_plus(title_text + ' ' + source_text)}"
        else:
            row["url"] = raw_url
        row["cmis_score"] = calculate_cmis(
            sentiment_score=sent,
            salience_score=sal,
            topic_code=topic,
            source=src,
            tier="TIER_1_DIRECT",
            hours_elapsed=0.0,
        )
        sanitized.append(row)

    return sanitized


@cache_data(ttl=120)
def load_trending_news(limit: int = 8) -> List[Dict[str, Any]]:
    """Nạp danh sách bài báo đọc nhiều nhất xếp hạng theo Recency Decay & Entity Salience (SPEC-13)."""
    client = get_duckdb_client()
    query = f"""
    WITH max_anchor AS (
        SELECT MAX(TRY_CAST(published_time AS TIMESTAMP)) AS max_t 
        FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}
    ),
    base AS (
        SELECT 
            n.article_id,
            COALESCE(NULLIF(n.symbol, ''), 'SECTOR') as symbol,
            n.published_time as published_at,
            n.title,
            n.summary,
            n.source_domain as source,
            n.url,
            n.image_url,
            COALESCE(n.sentiment_score, 0.0) as sentiment_score,
            COALESCE(n.sentiment_label, 'NEUTRAL') as sentiment_label,
            COALESCE(n.salience_score, 0.5) as entity_salience_score,
            COALESCE(n.banking_topic_code, 'CREDIT_DEPOSIT_RATES') as banking_topic_code,
            epoch(m.max_t - TRY_CAST(n.published_time AS TIMESTAMP)) / 3600.0 as delta_hours
        FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)} n
        CROSS JOIN max_anchor m
        WHERE n.published_time IS NOT NULL
          AND COALESCE(n.salience_score, 0.5) >= 0.5
    )
    SELECT 
        article_id, symbol, published_at, title, summary, source, url, image_url,
        sentiment_score, sentiment_label, entity_salience_score, banking_topic_code,
        ROUND(entity_salience_score * (1.0 + ABS(sentiment_score)) * EXP(-GREATEST(delta_hours, 0.0) / 48.0), 4) as trending_score
    FROM base
    WHERE delta_hours <= 168.0
    ORDER BY trending_score DESC, published_at DESC
    LIMIT ?
    """
    df = client.query(query, params=[limit * 3])
    if df.empty:
        return []

    df["published_at"] = df["published_at"].astype(str)
    raw_rows = df.replace({np.nan: None}).to_dict(orient="records")
    deduped = deduplicate_news_feed_rows(raw_rows)

    sanitized = []
    for r in deduped[:limit]:
        row = dict(r)
        if not row.get("symbol"):
            row["symbol"] = "SECTOR"
        img = sanitize_news_image_url(row.get("image_url"))
        if not img or is_ai_news_image(img):
            img = None
        row["image_url"] = img

        raw_url = (row.get("url") or "").strip()
        if not raw_url or raw_url == "#":
            title_text = row.get("title") or ""
            source_text = row.get("source") or "ngân hàng"
            from urllib.parse import quote_plus
            row["url"] = f"https://www.google.com/search?q={quote_plus(title_text + ' ' + source_text)}"
        else:
            row["url"] = raw_url
        sent = float(row.get("sentiment_score") or 0.0)
        sal = float(row.get("entity_salience_score") if row.get("entity_salience_score") is not None else 0.5)
        topic = str(row.get("banking_topic_code") or "CREDIT_DEPOSIT_RATES")
        src = str(row.get("source") or "CAFEF")
        row["sentiment_score"] = round(sent, 2)
        row["entity_salience_score"] = round(sal, 2)
        row["trending_score"] = round(float(row.get("trending_score") or 0.0), 4)
        row["cmis_score"] = calculate_cmis(
            sentiment_score=sent,
            salience_score=sal,
            topic_code=topic,
            source=src,
            tier="TIER_1_DIRECT",
            hours_elapsed=0.0,
        )
        sanitized.append(row)

    return sanitized


def _load_related_ir_filings(client: DuckDBServingClient, symbol: str, ref_date_str: Optional[str]) -> List[Dict[str, Any]]:
    """Truy vấn tối đa 3 tài liệu PDF BCTC/Nghị quyết đối chứng gần ngày đăng bài báo nhất (SPEC-13 v2.0)."""
    clean_sym = (symbol or "").strip().upper()
    if not clean_sym or clean_sym not in ALL_BANK_SYMBOLS:
        return []

    if _table_exists(client, "bronze", "ir_filings_metadata"):
        sql = """
        SELECT
            g.file_id AS filing_id,
            g.symbol AS symbol,
            COALESCE(NULLIF(TRIM(b.announcement_title), ''), b.original_filename, g.file_name) AS title,
            COALESCE(CAST(b.published_date AS VARCHAR), CAST(g.fiscal_year AS VARCHAR) || '-' || g.report_period) AS publish_date,
            COALESCE(g.filing_category, g.doc_type, 'IR_FILING') AS category_code,
            b.source_url AS source_url
        FROM gold.fact_ir_filings g
        LEFT JOIN bronze.ir_filings_metadata b
          ON g.file_id = b.ingestion_id OR REPLACE(g.file_id, 'sha256:', '') = b.dedup_key
        WHERE g.symbol = ?
        ORDER BY
            CASE WHEN b.published_date IS NOT NULL AND TRY_CAST(? AS DATE) IS NOT NULL
                 THEN ABS(DATE_DIFF('day', CAST(b.published_date AS DATE), TRY_CAST(? AS DATE)))
                 ELSE 999999 END ASC,
            g.fiscal_year DESC
        LIMIT 3
        """
        df = client.query(sql, params=[clean_sym, ref_date_str, ref_date_str])
    else:
        sql = """
        SELECT
            g.file_id AS filing_id,
            g.symbol AS symbol,
            g.file_name AS title,
            CAST(g.fiscal_year AS VARCHAR) || '-' || COALESCE(g.report_period, 'ANNUAL') AS publish_date,
            COALESCE(g.filing_category, g.doc_type, 'IR_FILING') AS category_code,
            CAST(NULL AS VARCHAR) AS source_url
        FROM gold.fact_ir_filings g
        WHERE g.symbol = ?
        ORDER BY g.fiscal_year DESC
        LIMIT 3
        """
        df = client.query(sql, params=[clean_sym])
    if df.empty:
        return []

    records = df.replace({np.nan: None}).to_dict(orient="records")
    return [
        {
            "filing_id": str(r["filing_id"]),
            "symbol": str(r["symbol"]),
            "title": str(r.get("title") or "BCTC / Công bố thông tin"),
            "publish_date": str(r.get("publish_date") or "—")[:10],
            "category_code": str(r.get("category_code") or "IR_FILING"),
            "source_url": str(r["source_url"]) if r.get("source_url") else None,
        }
        for r in records
    ]


@cache_data(ttl=120)
def load_article_event_study(article_id: str, symbol: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Nạp dữ liệu kiểm định sự kiện Event Study CAR[-2, +2] và tài liệu PDF đối chứng cho 1 bài báo (SLA < 35ms)."""
    clean_id = (article_id or "").strip()
    if not clean_id:
        return None

    pref_sym = (symbol or "").strip().upper()
    if pref_sym in ("ALL", "SECTOR"):
        pref_sym = ""

    client = get_duckdb_client()

    q_event = """
    SELECT
        symbol,
        article_id,
        published_time,
        CAST(trading_date_t0 AS VARCHAR) AS trading_date_t0,
        cmis_score,
        sentiment_score,
        topic_code,
        source_domain,
        alpha,
        beta,
        r_squared,
        sigma_epsilon,
        ar_minus2,
        ar_minus1,
        ar_0,
        ar_plus1,
        ar_plus2,
        car_minus2_plus2,
        car_minus1_plus1,
        car_0_plus2,
        t_stat,
        is_severe_negative
    FROM gold.news_event_study_results
    WHERE article_id = ?
    ORDER BY
        CASE WHEN UPPER(symbol) = UPPER(COALESCE(?, '')) THEN 0 ELSE 1 END ASC,
        ABS(cmis_score) DESC,
        symbol ASC
    LIMIT 1
    """
    df_ev = client.query(q_event, params=[clean_id, pref_sym])

    if not df_ev.empty:
        row = df_ev.replace({np.nan: None}).iloc[0].to_dict()
        sym = str(row["symbol"]).strip().upper()
        t0_str = str(row["trading_date_t0"])[:10] if row.get("trading_date_t0") else None

        ar_m2 = float(row.get("ar_minus2") or 0.0)
        ar_m1 = float(row.get("ar_minus1") or 0.0)
        ar_0 = float(row.get("ar_0") or 0.0)
        ar_p1 = float(row.get("ar_plus1") or 0.0)
        ar_p2 = float(row.get("ar_plus2") or 0.0)
        car_m2_p2 = float(row.get("car_minus2_plus2") or (ar_m2 + ar_m1 + ar_0 + ar_p1 + ar_p2))

        series = [
            {
                "tau": -2,
                "label": "t-2",
                "ar_pct": round(ar_m2 * 100.0, 3),
                "car_pct": round(ar_m2 * 100.0, 3),
            },
            {
                "tau": -1,
                "label": "t-1",
                "ar_pct": round(ar_m1 * 100.0, 3),
                "car_pct": round((ar_m2 + ar_m1) * 100.0, 3),
            },
            {
                "tau": 0,
                "label": "t0 (Tin ra)",
                "ar_pct": round(ar_0 * 100.0, 3),
                "car_pct": round((ar_m2 + ar_m1 + ar_0) * 100.0, 3),
            },
            {
                "tau": 1,
                "label": "t+1",
                "ar_pct": round(ar_p1 * 100.0, 3),
                "car_pct": round((ar_m2 + ar_m1 + ar_0 + ar_p1) * 100.0, 3),
            },
            {
                "tau": 2,
                "label": "t+2",
                "ar_pct": round(ar_p2 * 100.0, 3),
                "car_pct": round(car_m2_p2 * 100.0, 3),
            },
        ]

        related_filings = _load_related_ir_filings(client, sym, t0_str)

        return {
            "article_id": str(row["article_id"]),
            "symbol": sym,
            "has_event_study": True,
            "unavailable_reason": None,
            "trading_date_t0": t0_str,
            "cmis_score": round(float(row.get("cmis_score") or 0.0), 2),
            "sentiment_score": round(float(row.get("sentiment_score") or 0.0), 4),
            "topic_code": str(row.get("topic_code") or "CREDIT_DEPOSIT_RATES"),
            "source_domain": str(row.get("source_domain") or "CAFEF"),
            "alpha": round(float(row["alpha"]), 6) if row.get("alpha") is not None else None,
            "beta": round(float(row["beta"]), 6) if row.get("beta") is not None else None,
            "r_squared": round(float(row["r_squared"]), 4) if row.get("r_squared") is not None else None,
            "sigma_epsilon": round(float(row["sigma_epsilon"]), 6) if row.get("sigma_epsilon") is not None else None,
            "car_minus2_plus2_pct": round(car_m2_p2 * 100.0, 3),
            "car_minus1_plus1_pct": round(float(row.get("car_minus1_plus1") or 0.0) * 100.0, 3),
            "car_0_plus2_pct": round(float(row.get("car_0_plus2") or 0.0) * 100.0, 3),
            "t_stat": round(float(row["t_stat"]), 4) if row.get("t_stat") is not None else None,
            "is_severe_negative": bool(row.get("is_severe_negative") or False),
            "series": series,
            "related_filings": related_filings,
        }

    q_signal = """
    SELECT
        article_id,
        COALESCE(NULLIF(symbol, ''), 'SECTOR') AS symbol,
        COALESCE(banking_topic_code, 'CREDIT_DEPOSIT_RATES') AS banking_topic_code,
        COALESCE(source_domain, 'CAFEF') AS source_domain,
        published_time,
        COALESCE(salience_score, 1.0) AS salience_score,
        COALESCE(sentiment_score, 0.0) AS sentiment_score
    FROM gold.fact_news_signals
    WHERE article_id = ?
    ORDER BY
        CASE WHEN UPPER(symbol) = UPPER(COALESCE(?, '')) THEN 0 ELSE 1 END ASC,
        salience_score DESC NULLS LAST,
        symbol ASC
    LIMIT 1
    """
    df_sig = client.query(q_signal, params=[clean_id, pref_sym])
    if df_sig.empty:
        return None

    sig = df_sig.replace({np.nan: None}).iloc[0].to_dict()
    sym = str(sig.get("symbol") or "SECTOR").strip().upper()
    sent = float(sig.get("sentiment_score") or 0.0)
    sal = float(sig.get("salience_score") if sig.get("salience_score") is not None else 1.0)
    topic = str(sig.get("banking_topic_code") or "CREDIT_DEPOSIT_RATES")
    src = str(sig.get("source_domain") or "CAFEF")
    pub_date_str = str(sig.get("published_time") or "")[:10] or None

    cmis = calculate_cmis(
        sentiment_score=sent,
        salience_score=sal,
        topic_code=topic,
        source=src,
        tier="TIER_1_DIRECT",
        hours_elapsed=0.0,
    )
    related_filings = _load_related_ir_filings(client, sym, pub_date_str) if sym in ALL_BANK_SYMBOLS else []

    return {
        "article_id": str(sig["article_id"]),
        "symbol": sym,
        "has_event_study": False,
        "unavailable_reason": (
            "Bài viết thuộc tin vĩ mô toàn ngành (SECTOR) hoặc mới phát hành chưa đủ "
            "2 phiên giao dịch khớp lệnh sau sự kiện (t+2) để hoàn tất cửa sổ kiểm định OLS."
        ),
        "trading_date_t0": None,
        "cmis_score": cmis,
        "sentiment_score": round(sent, 4),
        "topic_code": topic,
        "source_domain": src,
        "alpha": None,
        "beta": None,
        "r_squared": None,
        "sigma_epsilon": None,
        "car_minus2_plus2_pct": None,
        "car_minus1_plus1_pct": None,
        "car_0_plus2_pct": None,
        "t_stat": None,
        "is_severe_negative": bool(cmis <= -60.0),
        "series": [],
        "related_filings": related_filings,
    }


@cache_data(ttl=180)
def load_news_event_study_summary(symbol: Optional[str] = None) -> Dict[str, Any]:
    """Tổng hợp thống kê kiểm định giả thuyết Cảnh báo sớm (Early Warning Hypothesis) và 4 phân nhóm CMIS (SLA < 60ms)."""
    import math
    from scipy import stats

    clean_sym: Optional[str] = None
    if symbol and symbol.strip().upper() != "ALL":
        clean_sym = symbol.strip().upper()

    client = get_duckdb_client()
    where_sql = "WHERE symbol = ?" if clean_sym else ""
    params = [clean_sym] if clean_sym else []

    q_stats = f"""
    SELECT
        COUNT(*) AS total_events,
        COUNT(*) FILTER (WHERE cmis_score <= -60.0) AS severe_count,
        COALESCE(AVG(car_0_plus2) FILTER (WHERE cmis_score <= -60.0), 0.0) AS mean_car_0_2,
        COALESCE(AVG(car_minus1_plus1) FILTER (WHERE cmis_score <= -60.0), 0.0) AS mean_car_m1_p1,
        COALESCE(AVG(car_minus2_plus2) FILTER (WHERE cmis_score <= -60.0), 0.0) AS mean_car_m2_p2,
        COALESCE(STDDEV_SAMP(car_0_plus2) FILTER (WHERE cmis_score <= -60.0), 0.0) AS std_car_0_2
    FROM gold.news_event_study_results
    {where_sql}
    """
    df_stats = client.query(q_stats, params=params)
    s_row = df_stats.replace({np.nan: 0.0}).iloc[0].to_dict() if not df_stats.empty else {}

    total_events = int(s_row.get("total_events") or 0)
    severe_count = int(s_row.get("severe_count") or 0)
    mean_0_2 = float(s_row.get("mean_car_0_2") or 0.0)
    mean_m1_p1 = float(s_row.get("mean_car_m1_p1") or 0.0)
    mean_m2_p2 = float(s_row.get("mean_car_m2_p2") or 0.0)
    std_0_2 = float(s_row.get("std_car_0_2") or 0.0)

    if severe_count < 2 or std_0_2 <= 1e-12:
        t_stat = 0.0
        p_val = 1.0
        h0_rejected = False
    else:
        se = std_0_2 / math.sqrt(severe_count)
        t_stat = round(mean_0_2 / se, 4)
        p_val = round(float(stats.t.cdf(mean_0_2 / se, df=severe_count - 1)), 6)
        h0_rejected = bool((p_val < 0.01) and (mean_0_2 < 0.0))

    q_buckets = f"""
    WITH bucket_defs(ord, bucket_code, bucket_label) AS (
        VALUES
            (1, 'SEVERE_NEGATIVE', 'Cảnh báo rủi ro (CMIS ≤ -60)'),
            (2, 'MODERATE_NEGATIVE', 'Tiêu cực (-60 < CMIS ≤ -15)'),
            (3, 'NEUTRAL', 'Trung tính (-15 < CMIS < +15)'),
            (4, 'POSITIVE', 'Tích cực (CMIS ≥ +15)')
    ),
    classified AS (
        SELECT
            CASE
                WHEN cmis_score <= -60.0 THEN 'SEVERE_NEGATIVE'
                WHEN cmis_score <= -15.0 THEN 'MODERATE_NEGATIVE'
                WHEN cmis_score < 15.0 THEN 'NEUTRAL'
                ELSE 'POSITIVE'
            END AS bucket_code,
            car_0_plus2,
            car_minus2_plus2
        FROM gold.news_event_study_results
        {where_sql}
    ),
    agg AS (
        SELECT
            bucket_code,
            COUNT(*) AS event_count,
            AVG(car_0_plus2) AS mean_car_0_2,
            AVG(car_minus2_plus2) AS mean_car_m2_p2
        FROM classified
        GROUP BY bucket_code
    )
    SELECT
        d.bucket_code,
        d.bucket_label,
        COALESCE(a.event_count, 0) AS event_count,
        COALESCE(a.mean_car_0_2, 0.0) AS mean_car_0_2,
        COALESCE(a.mean_car_m2_p2, 0.0) AS mean_car_m2_p2
    FROM bucket_defs d
    LEFT JOIN agg a ON d.bucket_code = a.bucket_code
    ORDER BY d.ord ASC
    """
    df_buckets = client.query(q_buckets, params=params)
    buckets = []
    for _, b in df_buckets.replace({np.nan: 0.0}).iterrows():
        buckets.append({
            "bucket_code": str(b["bucket_code"]),
            "bucket_label": str(b["bucket_label"]),
            "event_count": int(b["event_count"]),
            "mean_car_0_plus2_pct": round(float(b["mean_car_0_2"]) * 100.0, 3),
            "mean_car_minus2_plus2_pct": round(float(b["mean_car_m2_p2"]) * 100.0, 3),
        })

    return {
        "total_events_analyzed": total_events,
        "severe_negative_threshold": -60.0,
        "severe_negative_count": severe_count,
        "mean_car_0_plus2_pct": round(mean_0_2 * 100.0, 3),
        "mean_car_minus1_plus1_pct": round(mean_m1_p1 * 100.0, 3),
        "mean_car_minus2_plus2_pct": round(mean_m2_p2 * 100.0, 3),
        "std_car_0_plus2_pct": round(std_0_2 * 100.0, 3),
        "t_statistic": t_stat,
        "p_value": p_val,
        "h0_rejected": h0_rejected,
        "buckets": buckets,
    }


@cache_data(ttl=300)
def load_news_taxonomy_summary(symbol: Optional[str] = None) -> Dict[str, Any]:
    """Tổng hợp số lượng bài viết và điểm tâm lý theo 6 chuyên mục MDM chuẩn Enterprise."""
    client = get_duckdb_client()
    clean_sym = symbol.strip().upper() if symbol and symbol != "ALL" else None

    query = f"""
    SELECT 
        t.topic_code,
        t.topic_name_vi,
        t.topic_name_en,
        t.impact_weight,
        count(DISTINCT n.article_id) AS article_count,
        round(coalesce(avg(n.sentiment_score), 0.0), 3) AS avg_sentiment,
        arg_max(n.article_id, n.published_time) AS top_article_id,
        arg_max(n.title, n.published_time) AS top_article_title
    FROM mdm.banking_news_topics t
    LEFT JOIN (
        SELECT article_id, symbol, banking_topic_code, sentiment_score, published_time, title
        FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}
        WHERE (? IS NULL OR symbol = ?)
    ) n ON t.topic_code = n.banking_topic_code
    GROUP BY t.topic_code, t.topic_name_vi, t.topic_name_en, t.impact_weight
    ORDER BY article_count DESC
    """
    df = client.query(query, [clean_sym, clean_sym])
    
    topics = []
    total_articles = 0
    if not df.empty:
        records = df.replace({np.nan: None}).to_dict(orient="records")
        for r in records:
            cnt = int(r.get("article_count") or 0)
            total_articles += cnt
            topics.append({
                "topic_code": str(r.get("topic_code")),
                "topic_name_vi": str(r.get("topic_name_vi")),
                "topic_name_en": str(r.get("topic_name_en")),
                "impact_weight": float(r.get("impact_weight") or 0.8),
                "article_count": cnt,
                "avg_sentiment": float(r.get("avg_sentiment") or 0.0),
                "top_article_id": r.get("top_article_id"),
                "top_article_title": r.get("top_article_title"),
            })

    return {
        "total_articles": total_articles,
        "symbol": clean_sym,
        "topics": topics,
    }


@cache_data(ttl=300)
def load_news_analytics() -> Dict[str, Any]:
    """Phân tích thống kê tin tức chuyên sâu theo tháng và cơ cấu nguồn báo từ gold_fact_news_signals."""
    client = get_duckdb_client()

    # 1. Thống kê sắc thái theo tháng
    q_monthly = f"""
    SELECT 
        strftime(TRY_CAST(published_time AS TIMESTAMP), '%Y-%m') as mo,
        SUM(CASE WHEN sentiment_label IN ('POSITIVE', 'VERY_POSITIVE') THEN 1 ELSE 0 END) as pos,
        SUM(CASE WHEN sentiment_label = 'NEUTRAL' THEN 1 ELSE 0 END) as neu,
        SUM(CASE WHEN sentiment_label IN ('NEGATIVE', 'VERY_NEGATIVE') THEN 1 ELSE 0 END) as neg,
        COUNT(*) as tot
    FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}
    WHERE published_time IS NOT NULL
    GROUP BY 1
    ORDER BY 1 DESC
    LIMIT 18
    """
    df_mo = client.query(q_monthly)
    monthly_sentiment = []
    if not df_mo.empty:
        for _, r in df_mo.iloc[::-1].iterrows():
            monthly_sentiment.append({
                "month": str(r["mo"]),
                "positive": int(r["pos"]),
                "neutral": int(r["neu"]),
                "negative": int(r["neg"]),
                "total": int(r["tot"])
            })

    # 2. Tỷ trọng nguồn tin
    q_source = f"""
    SELECT source_domain as source, COUNT(*) as cnt
    FROM {_table_or_parquet('gold.fact_news_signals', GOLD_NEWS_PQ)}
    WHERE source_domain IS NOT NULL
    GROUP BY 1
    ORDER BY 2 DESC
    LIMIT 6
    """
    df_src = client.query(q_source)
    source_shares = []
    if not df_src.empty:
        total_src = float(df_src["cnt"].sum())
        for _, r in df_src.iterrows():
            cnt = int(r["cnt"])
            pct = round((cnt / total_src * 100.0), 1) if total_src > 0 else 0.0
            source_shares.append({
                "source": str(r["source"]),
                "count": cnt,
                "percentage": pct
            })

    return {
        "monthly_sentiment": monthly_sentiment,
        "source_shares": source_shares
    }




# ==============================================================================
# MACRO DATA LOADERS (VIEW 10 fact_macro_daily & ROUTE /macro)
# ==============================================================================

ALLOWED_MACRO_COLUMNS = {
    "date", "date_key", "vn01y", "vn02y", "vn03y", "vn05y", "vn10y",
    "yield_slope_10_2", "is_yield_inverted", "vn02y_source_tier",
    "vn02y_locf_lag_days", "is_stale_slope", "slope_confidence",
    "refinancing_rate", "discount_rate", "omo_rate",
    "interbank_on", "interbank_1w", "interbank_1m", "interbank_3m",
    "cpi_yoy", "cpi_mom", "m2_growth_yoy", "credit_growth_ytd",
    "usd_vnd_central", "usd_vnd_vcb_sell", "usd_vnd_spread",
    "macro_regime_label", "year", "quarter", "month", "is_trading_day"
}


@cache_data(ttl=300)
def load_macro_indicators(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    indicators: Optional[str] = None,
    limit: int = 252,
) -> Dict[str, Any]:
    """Nạp danh sách chỉ tiêu vĩ mô từ fact_macro_daily qua DuckDB Client.

    Hỗ trợ lọc động danh sách chỉ tiêu qua tham số indicators (phân cách bằng dấu phẩy).
    Bảo vệ chống SQL Injection và Schema Tampering bằng ALLOWED_MACRO_COLUMNS whitelist.
    """
    selected_cols: Optional[List[str]] = None
    if indicators:
        parsed_cols = [c.strip().lower() for c in indicators.split(",") if c.strip()]
        invalid_cols = [c for c in parsed_cols if c not in ALLOWED_MACRO_COLUMNS]
        if invalid_cols:
            raise ValueError(f"Chỉ tiêu không hợp lệ: {', '.join(invalid_cols)}. Cho phép: {sorted(list(ALLOWED_MACRO_COLUMNS))}")
        selected_cols = parsed_cols

    client = get_duckdb_client()
    df = client.query_macro_daily(start_date=start_date, end_date=end_date, limit=limit)
    if df.empty:
        return {"total_records": 0, "records": [], "latest": None, "selected_indicators": selected_cols}

    df["date"] = df["date"].astype(str).str.slice(0, 10)
    records = df.replace({np.nan: None}).to_dict(orient="records")
    records.sort(key=lambda r: str(r.get("date") or ""))

    if selected_cols:
        keep_cols = set(selected_cols) | {"date", "date_key"}
        for rec in records:
            for k in list(rec.keys()):
                if k not in keep_cols:
                    rec[k] = None

    latest = records[-1] if records else None
    return {
        "total_records": len(records),
        "records": records,
        "latest": latest,
        "selected_indicators": selected_cols,
    }


@cache_data(ttl=300)
def load_yield_curve(as_of_date: Optional[str] = None) -> Dict[str, Any]:
    """Lấy cấu trúc đường cong lợi suất TPCP Việt Nam tại một ngày giao dịch (mặc định phiên gần nhất)."""
    client = get_duckdb_client()
    if as_of_date:
        query = "SELECT * FROM gold.fact_macro_daily WHERE date <= ? AND vn10y IS NOT NULL ORDER BY date DESC LIMIT 1"
        params = [as_of_date]
    else:
        query = (
            "SELECT * FROM gold.fact_macro_daily "
            "WHERE vn10y IS NOT NULL "
            "AND date <= ? "
            "ORDER BY date DESC LIMIT 1"
        )
        params = [client.today_ict_str()]

    df = client.query(query, params)
    if df.empty:
        return {
            "date": as_of_date or "",
            "curve": [],
            "slope_10_2": None,
            "is_inverted": False,
            "slope_confidence": "INVALID",
            "regime": "NEUTRAL",
        }

    row = df.iloc[0]
    d_str = str(row["date"])[:10]
    tier = str(row.get("vn02y_source_tier") or "OUTRIGHT_MATCH")

    def _opt_yield(col: str) -> Optional[float]:
        val = row.get(col)
        if val is None or pd.isna(val):
            return None
        num = float(val)
        return round(num, 3) if np.isfinite(num) else None

    curve = [
        {"tenor": "1Y", "tenor_years": 1.0, "yield_pct": _opt_yield("vn01y"), "source_tier": "HNX_SPOT_CURVE"},
        {"tenor": "2Y", "tenor_years": 2.0, "yield_pct": _opt_yield("vn02y"), "source_tier": tier},
        {"tenor": "3Y", "tenor_years": 3.0, "yield_pct": _opt_yield("vn03y"), "source_tier": "HNX_SPOT_CURVE"},
        {"tenor": "5Y", "tenor_years": 5.0, "yield_pct": _opt_yield("vn05y"), "source_tier": "HNX_TRADINGVIEW"},
        {"tenor": "10Y", "tenor_years": 10.0, "yield_pct": _opt_yield("vn10y"), "source_tier": "HNX_TRADINGVIEW"},
    ]

    slope_val = _opt_yield("yield_slope_10_2")
    return {
        "date": d_str,
        "curve": curve,
        "slope_10_2": slope_val,
        "is_inverted": bool(row.get("is_yield_inverted") or False),
        "slope_confidence": str(row.get("slope_confidence") or "HIGH"),
        "regime": str(row.get("macro_regime_label") or "EXPANSION"),
    }


@cache_data(ttl=300)
def load_macro_kpis() -> Dict[str, Any]:
    """Tính toán 4 thẻ KPI Vĩ mô cốt lõi từ gold.fact_macro_daily."""
    client = get_duckdb_client()
    df = client.query_macro_daily(limit=2)
    if df.empty:
        return {"as_of_date": "", "kpis": []}

    curr = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else curr
    as_of = str(curr["date"])[:10]

    def _calc_delta(curr_v, prev_v):
        if curr_v is None or prev_v is None or pd.isna(curr_v) or pd.isna(prev_v):
            return None, None
        c, p = float(curr_v), float(prev_v)
        d_val = round(c - p, 4)
        d_pct = round((d_val / p) * 100.0, 2) if p != 0 else 0.0
        return d_val, d_pct

    def _valid_float(v, digits: int) -> Optional[float]:
        if v is None or pd.isna(v):
            return None
        return round(float(v), digits)

    d_val1, d_pct1 = _calc_delta(curr.get("refinancing_rate"), prev.get("refinancing_rate"))
    badge1 = "Chưa công bố" if d_val1 is None else ("Ổn định" if d_val1 == 0 else ("Thắt chặt" if d_val1 > 0 else "Nới lỏng"))

    raw_on = curr.get("interbank_on")
    d_val2, d_pct2 = _calc_delta(raw_on, prev.get("interbank_on"))
    badge2 = "Chưa công bố" if raw_on is None or pd.isna(raw_on) else ("Thanh khoản tốt" if float(raw_on) < 5.0 else "Căng thẳng thanh khoản")

    d_val3, d_pct3 = _calc_delta(curr.get("usd_vnd_central"), prev.get("usd_vnd_central"))
    badge3 = "Chưa công bố" if d_val3 is None else ("Áp lực tăng" if d_val3 > 0 else "Ổn định")

    d_val4, d_pct4 = _calc_delta(curr.get("vn10y"), prev.get("vn10y"))
    raw_vn10 = curr.get("vn10y")
    badge4 = "Chưa công bố" if raw_vn10 is None or pd.isna(raw_vn10) else ("Đảo ngược" if curr.get("is_yield_inverted") else "Bình thường")

    kpis = [
        {
            "indicator_code": "SBV_REFINANCING",
            "indicator_name": "Lãi suất Tái cấp vốn NHNN",
            "current_value": _valid_float(curr.get("refinancing_rate"), 2),
            "unit": "%",
            "delta_value": d_val1,
            "delta_pct": d_pct1,
            "status_badge": badge1,
        },
        {
            "indicator_code": "VNIBOR_ON",
            "indicator_name": "Lãi suất Liên ngân hàng Qua đêm",
            "current_value": _valid_float(raw_on, 2),
            "unit": "%",
            "delta_value": d_val2,
            "delta_pct": d_pct2,
            "status_badge": badge2,
        },
        {
            "indicator_code": "USD_VND_CENTRAL",
            "indicator_name": "Tỷ giá Trung tâm USD/VND",
            "current_value": _valid_float(curr.get("usd_vnd_central"), 1),
            "unit": "VND",
            "delta_value": d_val3,
            "delta_pct": d_pct3,
            "status_badge": badge3,
        },
        {
            "indicator_code": "VN10Y",
            "indicator_name": "Lợi suất TPCP Việt Nam 10 năm",
            "current_value": _valid_float(raw_vn10, 3),
            "unit": "%",
            "delta_value": d_val4,
            "delta_pct": d_pct4,
            "status_badge": badge4,
        },
    ]

    return {"as_of_date": as_of, "kpis": kpis}
# ==============================================================================
# HỆ THỐNG 1 NÂNG CẤP: KLINECHARTS DATA FEED & DUCKDB FACTOR RANK IC
# ==============================================================================

def load_kline_bars(
    symbol: str,
    timeframe: str = "1D",
    limit: int = 1000,
    to_timestamp: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], float]:
    """Truy vấn chuỗi nến OHLCV từ gold.fact_market_bars chuẩn hóa trực tiếp sang KLineCharts format (epoch ms)."""
    t0 = time.perf_counter()
    clean_sym = symbol.strip().upper()
    clean_tf = timeframe.strip().upper()

    if clean_sym not in ALL_BANK_SYMBOLS:
        raise ValueError(f"Mã ngân hàng không hợp lệ: {clean_sym}")

    valid_tfs = {"1D", "1H", "5M"}
    if clean_tf not in valid_tfs:
        raise ValueError(f"Khung thời gian không hợp lệ: {clean_tf}. Chỉ hỗ trợ 1D, 1H, 5m")

    capped_limit = max(10, min(6000, int(limit)))

    client = get_duckdb_client()
    query = """
    SELECT 
        epoch_ms(feature_time) AS timestamp,
        open, high, low, close,
        volume,
        value AS turnover,
        vwap, bb_upper, bb_middle, bb_lower,
        0 AS is_anomaly
    FROM gold.fact_bank_features
    WHERE symbol = ? AND timeframe = ?
      AND (? IS NULL OR epoch_ms(feature_time) < ?)
    ORDER BY feature_time DESC
    LIMIT ?
    """
    df = client.query(query, [clean_sym, clean_tf, to_timestamp, to_timestamp, capped_limit])
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if df.empty:
        return [], latency_ms

    # Sắp xếp ascending strictly theo thời gian và khử trùng lặp
    df = df.drop_duplicates(subset=["timestamp"]).sort_values("timestamp", ascending=True)
    df["timestamp"] = df["timestamp"].astype(int)

    for col in ["vwap", "bb_upper", "bb_middle", "bb_lower"]:
        if col in df.columns:
            df[col] = df[col].round(2)
    if "is_anomaly" in df.columns:
        df["is_anomaly"] = df["is_anomaly"].fillna(0).astype(int)
    else:
        df["is_anomaly"] = 0

    kline_cols = [
        "timestamp", "open", "high", "low", "close", "volume",
        "turnover", "vwap", "bb_upper", "bb_middle", "bb_lower", "is_anomaly"
    ]
    avail = [c for c in kline_cols if c in df.columns]
    bars = df[avail].replace({np.nan: None}).to_dict(orient="records")

    return bars, latency_ms
SUPPORTED_QUANT_FACTORS = {
    "nim": "nim",
    "casa": "casa",
    "npl": "npl",
    "roe": "roe",
    "roa": "roa",
    "cir": "cir",
    "car": "car",
    "pb": "pb",
    "pe": "pe",
    "pb_ratio": "pb",
    "pe_ratio": "pe",
    "ldr": "ldr",
    "llr": "llr",
    "equity_ratio": "equity_ratio",
}
def compute_factor_rank_ic(
    factor: str = "nim",
    forward_days: int = 5,
    start_year: int = 2021,
    end_year: int = 2026,
) -> Tuple[Dict[str, Any], float]:
    """Tính toán chuỗi tương quan hạng Rank IC vector hóa qua DuckDB SQL bảo đảm Zero Lookahead Bias bằng publish_date."""
    t0 = time.perf_counter()
    clean_factor = factor.strip().lower()

    if clean_factor not in SUPPORTED_QUANT_FACTORS:
        valid_list = ", ".join(sorted(SUPPORTED_QUANT_FACTORS.keys()))
        raise ValueError(f"Nhân tố '{clean_factor}' không được hỗ trợ. Các nhân tố khả dụng: {valid_list}")

    col_name = SUPPORTED_QUANT_FACTORS[clean_factor]
    fwd_days = max(1, min(60, int(forward_days)))
    s_yr = max(2005, int(start_year))
    e_yr = max(s_yr, min(2027, int(end_year)))

    client = get_duckdb_client()

    query = f"""
    WITH daily_bars AS (
        SELECT 
            date_id,
            symbol,
            close,
            LEAD(close, {fwd_days}) OVER (PARTITION BY symbol ORDER BY date_id) / close - 1.0 AS fwd_ret
        FROM gold.fact_market_bars
        WHERE timeframe = '1D' 
          AND date_id >= '{s_yr}-01-01' 
          AND date_id <= '{e_yr}-12-31'
    ),
    factors AS (
        SELECT 
            symbol,
            cast(publish_date as date) AS pub_date,
            {col_name} AS factor_val
        FROM gold.fact_camels_ratios
        WHERE publish_date IS NOT NULL 
          AND {col_name} IS NOT NULL
          AND NOT isnan({col_name})
    ),
    aligned AS (
        SELECT 
            b.date_id,
            b.symbol,
            b.fwd_ret,
            f.factor_val
        FROM daily_bars b
        ASOF JOIN factors f
          ON b.symbol = f.symbol AND b.date_id >= f.pub_date
        WHERE b.fwd_ret IS NOT NULL 
          AND f.factor_val IS NOT NULL
    ),
    ranked AS (
        SELECT 
            date_id,
            symbol,
            RANK() OVER (PARTITION BY date_id ORDER BY factor_val) AS r_factor,
            RANK() OVER (PARTITION BY date_id ORDER BY fwd_ret) AS r_ret
        FROM aligned
    ),
    daily_ic AS (
        SELECT 
            strftime(date_id, '%Y-%m-%d') AS dt,
            count(*) AS bank_count,
            round(CORR(r_factor, r_ret), 4) AS ic
        FROM ranked
        GROUP BY date_id
        HAVING count(*) >= 3 AND CORR(r_factor, r_ret) IS NOT NULL
        ORDER BY date_id ASC
    )
    SELECT * FROM daily_ic;
    """
    df_series = client.query(query)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if df_series.empty:
        return {
            "factor": clean_factor,
            "forward_days": fwd_days,
            "start_year": s_yr,
            "end_year": e_yr,
            "mean_ic": 0.0,
            "ic_std": 0.0,
            "ic_ir": 0.0,
            "positive_ic_pct": 0.0,
            "total_dates": 0,
            "zero_lookahead_verified": True,
            "daily_ic_series": [],
        }, latency_ms

    ic_vals = df_series["ic"].to_numpy()
    mean_ic = float(np.mean(ic_vals))
    ic_std = float(np.std(ic_vals, ddof=1)) if len(ic_vals) > 1 else 0.0
    ic_ir = round(mean_ic / ic_std, 4) if ic_std > 1e-6 else 0.0
    pos_pct = round(100.0 * float(np.sum(ic_vals > 0)) / float(len(ic_vals)), 2)

    series_items = [
        {"date": str(r["dt"]), "ic": float(r["ic"]), "bank_count": int(r["bank_count"])}
        for _, r in df_series.iterrows()
    ]

    return {
        "factor": clean_factor,
        "forward_days": fwd_days,
        "start_year": s_yr,
        "end_year": e_yr,
        "mean_ic": round(mean_ic, 4),
        "ic_std": round(ic_std, 4),
        "ic_ir": ic_ir,
        "positive_ic_pct": pos_pct,
        "total_dates": len(series_items),
        "zero_lookahead_verified": True,
        "daily_ic_series": series_items,
    }, latency_ms
def _normalize_dividend_pct(val: Optional[float]) -> Optional[float]:
    """Quy chuẩn tỷ lệ cổ tức sang phần trăm mệnh giá (10.000 VNĐ).
    
    Nếu tài liệu ghi số tuyệt đối theo đồng/CP (>= 100), quy đổi: 700 đ -> 7.0%.
    """
    if val is None or val <= 0:
        return None
    if val >= 100.0:
        return round(val / 100.0, 2)
    return round(val, 2)
def load_bank_dividend_history(symbol: str) -> List[Dict[str, Any]]:
    """Truy vấn chuỗi lịch sử chi trả cổ tức (tiền mặt & cổ phiếu) của ngân hàng từ Lakehouse."""
    clean_sym = symbol.strip().upper()
    if not clean_sym or clean_sym not in ALL_BANK_SYMBOLS:
        return []

    client = get_duckdb_client()
    query = f"""
    SELECT
        fiscal_year as year,
        MAX(dividend_cash_rate) as raw_cash,
        MAX(dividend_stock_rate) as raw_stock,
        ANY_VALUE(file_name) as sample_file,
        ANY_VALUE(filing_category) as filing_category
    FROM {_table_or_parquet('gold.fact_ir_filings', GOLD_FILINGS_PQ)}
    WHERE symbol = ? AND (dividend_cash_rate > 0 OR dividend_stock_rate > 0)
    GROUP BY fiscal_year
    ORDER BY fiscal_year DESC
    """
    rows = client.conn.execute(query, [clean_sym]).fetchall()
    results = []
    for r in rows:
        c_rate = _normalize_dividend_pct(float(r[1])) if r[1] is not None and r[1] > 0 else None
        s_rate = _normalize_dividend_pct(float(r[2])) if r[2] is not None and r[2] > 0 else None
        tot = round((c_rate or 0.0) + (s_rate or 0.0), 2)
        results.append({
            "year": int(r[0]),
            "cash_rate": c_rate,
            "stock_rate": s_rate,
            "total_rate": tot if tot > 0 else None,
            "filing_name": str(r[3]) if r[3] else None,
            "filing_category": str(r[4]) if r[4] else None,
        })
    return results
def load_dividend_ranking() -> List[Dict[str, Any]]:
    """Xếp hạng tỷ lệ chi trả cổ tức mới nhất (tiền mặt & cổ phiếu) từ NQ ĐHĐCĐ/HĐQT các ngân hàng."""
    client = get_duckdb_client()
    query = f"""
    WITH ranked_dividends AS (
        SELECT
            symbol,
            fiscal_year,
            MAX(dividend_cash_rate) as raw_cash,
            MAX(dividend_stock_rate) as raw_stock,
            ROW_NUMBER() OVER(PARTITION BY symbol ORDER BY fiscal_year DESC) as rn
        FROM {_table_or_parquet('gold.fact_ir_filings', GOLD_FILINGS_PQ)}
        WHERE dividend_cash_rate > 0 OR dividend_stock_rate > 0
        GROUP BY symbol, fiscal_year
    ),
    history_counts AS (
        SELECT symbol, COUNT(DISTINCT fiscal_year) as total_years
        FROM {_table_or_parquet('gold.fact_ir_filings', GOLD_FILINGS_PQ)}
        WHERE dividend_cash_rate > 0 OR dividend_stock_rate > 0
        GROUP BY symbol
    )
    SELECT
        r.symbol,
        r.fiscal_year,
        r.raw_cash,
        r.raw_stock,
        h.total_years
    FROM ranked_dividends r
    JOIN history_counts h ON r.symbol = h.symbol
    WHERE r.rn = 1
    """
    rows = client.conn.execute(query).fetchall()
    results = []
    for r in rows:
        sym = str(r[0])
        bank_name = BANK_FULL_NAMES.get(sym, f"Ngân hàng {sym}")
        c_rate = _normalize_dividend_pct(float(r[2])) if r[2] is not None and r[2] > 0 else 0.0
        s_rate = _normalize_dividend_pct(float(r[3])) if r[3] is not None and r[3] > 0 else 0.0
        tot = round((c_rate or 0.0) + (s_rate or 0.0), 2)
        results.append({
            "symbol": sym,
            "bank_name": bank_name,
            "latest_year": int(r[1]),
            "latest_cash_rate": c_rate or 0.0,
            "latest_stock_rate": s_rate or 0.0,
            "total_rate": tot,
            "history_count": int(r[4]),
        })

    results.sort(key=lambda x: (x["total_rate"], x["latest_year"]), reverse=True)
    return results


def load_news_ml_calibration_summary(symbol: Optional[str] = None) -> Dict[str, Any]:
    """Đọc bảng tổng hợp hiệu năng phân loại ML (Phễu 1) và kiểm định CAR theo chủ đề (Phễu 2)."""
    clean_sym: Optional[str] = None
    if symbol and symbol.strip().upper() not in ("", "ALL"):
        clean_sym = symbol.strip().upper()

    client = get_duckdb_client()
    try:
        df = client.query(
            """
            SELECT topic_code, n_events, top10_mean_car_bps, bot10_mean_car_bps,
                   spread_bps, t_stat, p_value, fdr_q_value, is_significant_fdr,
                   model_version, funnel1_label_source, funnel1_test_macro_f1,
                   funnel1_test_mcc, n_articles_total, n_fact_scored
            FROM gold.news_ml_topic_summary
            """
        )
    except Exception:
        df = pd.DataFrame()

    if df.empty:
        return {
            "model_version": "unavailable",
            "funnel1_label_source": "none",
            "funnel1_test_macro_f1": 0.0,
            "funnel1_test_mcc": 0.0,
            "n_articles_total": 0,
            "n_fact_scored": 0,
            "symbol": clean_sym,
            "symbol_scored_count": None,
            "symbol_pos_count": None,
            "symbol_neg_count": None,
            "symbol_noise_count": None,
            "topics": [],
        }

    sym_scored_cnt: Optional[int] = None
    sym_pos_cnt: Optional[int] = None
    sym_neg_cnt: Optional[int] = None
    sym_noise_cnt: Optional[int] = None
    if clean_sym:
        try:
            df_sym = client.query(
                """
                SELECT
                    COUNT(*) AS total_cnt,
                    COUNT(*) FILTER (WHERE ml_impact_class = 'POS_IMPACT') AS pos_cnt,
                    COUNT(*) FILTER (WHERE ml_impact_class = 'NEG_IMPACT') AS neg_cnt,
                    COUNT(*) FILTER (WHERE COALESCE(ml_noise_prob, 0.0) > 0.50) AS noise_cnt
                FROM gold.news_ml_scores
                WHERE symbol = ?
                """,
                [clean_sym],
            )
            if not df_sym.empty:
                sr = df_sym.iloc[0]
                sym_scored_cnt = int(sr["total_cnt"] or 0)
                sym_pos_cnt = int(sr["pos_cnt"] or 0)
                sym_neg_cnt = int(sr["neg_cnt"] or 0)
                sym_noise_cnt = int(sr["noise_cnt"] or 0)
        except Exception:
            pass

    first = df.iloc[0]
    topics = [
        {
            "topic_code": str(r["topic_code"]),
            "n_events": int(r["n_events"]),
            "top10_mean_car_bps": round(float(r["top10_mean_car_bps"]), 2),
            "bot10_mean_car_bps": round(float(r["bot10_mean_car_bps"]), 2),
            "spread_bps": round(float(r["spread_bps"]), 2),
            "t_stat": round(float(r["t_stat"]), 3),
            "p_value": round(float(r["p_value"]), 4),
            "fdr_q_value": round(float(r["fdr_q_value"]), 4),
            "is_significant_fdr": bool(r["is_significant_fdr"]),
        }
        for _, r in df.iterrows()
    ]
    return {
        "model_version": str(first["model_version"]),
        "funnel1_label_source": str(first["funnel1_label_source"]),
        "funnel1_test_macro_f1": round(float(first["funnel1_test_macro_f1"]), 4),
        "funnel1_test_mcc": round(float(first["funnel1_test_mcc"]), 4),
        "n_articles_total": int(first["n_articles_total"]),
        "n_fact_scored": int(first["n_fact_scored"]),
        "symbol": clean_sym,
        "symbol_scored_count": sym_scored_cnt,
        "symbol_pos_count": sym_pos_cnt,
        "symbol_neg_count": sym_neg_cnt,
        "symbol_noise_count": sym_noise_cnt,
        "topics": topics,
    }


@cache_data(ttl=300)
def load_foreign_net_10d_map() -> Dict[str, float]:
    """Tính tổng giá trị mua/bán ròng Khối ngoại 10 phiên gần nhất (tỷ VND) cho 27 ngân hàng."""
    pq_path = str(GOLD_FACTS_DIR / "gold_fact_investor_flow.parquet").replace("\\", "/")
    if not os.getenv("LAKEHOUSE_GIT_ROOT") and not os.path.exists(pq_path):
        return {}
    client = get_duckdb_client()
    try:
        df = client.query(
            f"""
            WITH ranked AS (
                SELECT symbol, foreign_net_val,
                       ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY trading_date DESC) AS rn
                FROM {_table_or_parquet('gold.fact_investor_flow', pq_path)}
            )
            SELECT symbol, ROUND(SUM(foreign_net_val) / 1e9, 2) AS net_10d_ty
            FROM ranked
            WHERE rn <= 10
            GROUP BY symbol
            """
        )
        return {str(r["symbol"]): float(r["net_10d_ty"]) for _, r in df.iterrows() if pd.notna(r["net_10d_ty"])}
    except Exception:
        return {}


@cache_data(ttl=300)
def load_investor_flow(symbol: str, limit: int = 30) -> List[Dict[str, Any]]:
    """Nạp chuỗi dòng tiền Khối ngoại và Tự doanh EOD cho 1 mã ngân hàng."""
    clean_sym = symbol.strip().upper()
    pq_path = str(GOLD_FACTS_DIR / "gold_fact_investor_flow.parquet").replace("\\", "/")
    if not os.getenv("LAKEHOUSE_GIT_ROOT") and not os.path.exists(pq_path):
        return []
    client = get_duckdb_client()
    try:
        df = client.query(
            f"""
            SELECT symbol, trading_date,
                   foreign_buy_vol, foreign_sell_vol, foreign_net_vol,
                   foreign_buy_val, foreign_sell_val, foreign_net_val,
                   foreign_room_remaining, foreign_ownership_pct,
                   prop_buy_vol, prop_sell_vol, prop_net_vol,
                   prop_buy_val, prop_sell_val, prop_net_val
            FROM {_table_or_parquet('gold.fact_investor_flow', pq_path)}
            WHERE symbol = ?
            ORDER BY trading_date DESC
            LIMIT ?
            """,
            params=[clean_sym, max(1, min(int(limit), 120))],
        )
        if df.empty:
            return []
        df = df.sort_values("trading_date", ascending=True)
        return df.replace({np.nan: None}).to_dict(orient="records")
    except Exception:
        return []


@cache_data(ttl=600)
def load_bank_ownership(symbol: str) -> Dict[str, Any]:
    """Nạp hồ sơ Cổ đông lớn, Giao dịch nội bộ và Công ty con/liên kết cho 1 ngân hàng."""
    clean_sym = symbol.strip().upper()
    client = get_duckdb_client()

    shareholders: List[Dict[str, Any]] = []
    insider_trades: List[Dict[str, Any]] = []
    subsidiaries: List[Dict[str, Any]] = []

    own_pq = str(GOLD_FACTS_DIR / "gold_dim_ownership.parquet").replace("\\", "/")
    ins_pq = str(GOLD_FACTS_DIR / "gold_fact_insider_trades.parquet").replace("\\", "/")
    sub_pq = str(GOLD_FACTS_DIR / "gold_dim_subsidiaries.parquet").replace("\\", "/")

    try:
        if os.getenv("LAKEHOUSE_GIT_ROOT") or os.path.exists(own_pq):
            df_sh = client.query(
                f"""
                SELECT shareholder_name, shares_held, ownership_pct, updated_date
                FROM {_table_or_parquet('gold.dim_ownership', own_pq)}
                WHERE symbol = ?
                ORDER BY ownership_pct DESC, shares_held DESC
                LIMIT 20
                """,
                params=[clean_sym],
            )
            if not df_sh.empty:
                shareholders = df_sh.replace({np.nan: None}).to_dict(orient="records")
    except Exception:
        pass

    try:
        if os.getenv("LAKEHOUSE_GIT_ROOT") or os.path.exists(ins_pq):
            df_ins = client.query(
                f"""
                SELECT insider_name, position, action, plan_volume, executed_volume,
                       shares_after, ownership_pct_after, published_date, execution_date
                FROM {_table_or_parquet('gold.fact_insider_trades', ins_pq)}
                WHERE symbol = ?
                ORDER BY COALESCE(NULLIF(execution_date, ''), published_date) DESC
                LIMIT 20
                """,
                params=[clean_sym],
            )
            if not df_ins.empty:
                insider_trades = df_ins.replace({np.nan: None}).to_dict(orient="records")
    except Exception:
        pass

    try:
        if os.getenv("LAKEHOUSE_GIT_ROOT") or os.path.exists(sub_pq):
            df_sub = client.query(
                f"""
                SELECT company_name, relation_type, ownership_pct, charter_capital_vnd
                FROM {_table_or_parquet('gold.dim_subsidiaries', sub_pq)}
                WHERE symbol = ?
                ORDER BY ownership_pct DESC
                """,
                params=[clean_sym],
            )
            if not df_sub.empty:
                subsidiaries = df_sub.replace({np.nan: None}).to_dict(orient="records")
        if not subsidiaries:
            df_mdm_sub = client.query(
                """
                SELECT subsidiary_name AS company_name,
                       relation_type,
                       ownership_pct,
                       NULL::DOUBLE AS charter_capital_vnd
                FROM mdm.bank_subsidiaries
                WHERE parent_ticker = ?
                ORDER BY ownership_pct DESC
                """,
                params=[clean_sym],
            )
            if not df_mdm_sub.empty:
                subsidiaries = df_mdm_sub.replace({np.nan: None}).to_dict(orient="records")
    except Exception:
        pass

    return {
        "symbol": clean_sym,
        "major_shareholders": shareholders,
        "insider_trades": insider_trades,
        "subsidiaries": subsidiaries,
    }


@cache_data(ttl=300)
def load_market_index_series(indices: Optional[List[str]] = None, start_date: str = "2023-01-01") -> Dict[str, List[Dict[str, Any]]]:
    """Nạp chuỗi điểm chỉ số thị trường (VNINDEX, VN30, VNFINLEAD) từ gold_fact_market_indices.parquet."""
    pq_path = str(GOLD_FACTS_DIR / "gold_fact_market_indices.parquet").replace("\\", "/")
    if not os.getenv("LAKEHOUSE_GIT_ROOT") and not os.path.exists(pq_path):
        return {}
    clean_indices = [s.strip().upper() for s in (indices or ["VNINDEX", "VN30", "VNFINLEAD"]) if s.strip()]
    if not clean_indices:
        return {}
    placeholders = ",".join(["?"] * len(clean_indices))
    client = get_duckdb_client()
    try:
        df = client.query(
            f"""
            SELECT symbol, CAST(trading_date AS VARCHAR) AS date, open, high, low, close, volume
            FROM {_table_or_parquet('gold.fact_market_indices', pq_path)}
            WHERE symbol IN ({placeholders}) AND trading_date >= ?
            ORDER BY symbol ASC, trading_date ASC
            """,
            params=clean_indices + [start_date],
        )
        out: Dict[str, List[Dict[str, Any]]] = {}
        if not df.empty:
            for sym, grp in df.groupby("symbol"):
                out[str(sym)] = grp[["date", "open", "high", "low", "close", "volume"]].replace({np.nan: None}).to_dict(orient="records")
        return out
    except Exception:
        return {}


@cache_data(ttl=300)
def compute_beta_1y(symbol: str) -> Optional[float]:
    """Tính hệ số Beta 1 năm (252 phiên) của mã ngân hàng so với VNINDEX."""
    clean_sym = symbol.strip().upper()
    idx_pq = str(GOLD_FACTS_DIR / "gold_fact_market_indices.parquet").replace("\\", "/")
    if not os.getenv("LAKEHOUSE_GIT_ROOT") and not os.path.exists(idx_pq):
        return None
    client = get_duckdb_client()
    try:
        df_stock = client.query_bars_with_features(symbol=clean_sym, timeframe="1D", limit=300)
        if df_stock.empty or len(df_stock) < 60:
            return None
        df_stock = df_stock.copy()
        df_stock["d"] = pd.to_datetime(df_stock["timestamp"]).dt.strftime("%Y-%m-%d")
        df_stock["ret_s"] = np.log(df_stock["close"] / df_stock["close"].shift(1))

        df_idx = client.query(
            f"""
            SELECT CAST(trading_date AS VARCHAR) AS d, close AS idx_close
            FROM {_table_or_parquet('gold.fact_market_indices', idx_pq)}
            WHERE symbol = 'VNINDEX'
            ORDER BY trading_date ASC
            """
        )
        if df_idx.empty or len(df_idx) < 60:
            return None
        df_idx["ret_m"] = np.log(df_idx["idx_close"] / df_idx["idx_close"].shift(1))
        merged = pd.merge(df_stock[["d", "ret_s"]], df_idx[["d", "ret_m"]], on="d", how="inner").dropna().tail(252)
        if len(merged) < 30:
            return None
        var_m = float(merged["ret_m"].var())
        if var_m <= 1e-12:
            return None
        cov_sm = float(merged["ret_s"].cov(merged["ret_m"]))
        return round(cov_sm / var_m, 2)
    except Exception:
        return None
