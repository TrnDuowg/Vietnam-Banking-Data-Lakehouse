"""Thu thập Dòng tiền Khối ngoại (NĐTNN) và Tự doanh EOD 100% THẬT từ CafeF API.

Dữ liệu thu thập cho 27 mã ngân hàng:
- NĐTNN: `GDKhoiNgoai.ashx` (KLMua, KLBan, KLGDRong, GtMua, GtBan, GTDGRong, RoomConLai, DangSoHuu)
- Tự doanh: `GDTuDoanh.ashx` (KLcpMua, KlcpBan, GtMua, GtBan -> Tự doanh ròng)
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import requests

from src.layer1_bronze_ingestion.market_collector import ALL_BANKING_SYMBOLS

logger = logging.getLogger(__name__)


def _parse_vn_date(date_str: str) -> Optional[str]:
    """Chuyển đổi DD/MM/YYYY sang YYYY-MM-DD."""
    if not date_str:
        return None
    s = str(date_str).strip()
    try:
        return datetime.strptime(s, "%d/%m/%Y").strftime("%Y-%m-%d")
    except ValueError:
        if len(s) >= 10 and s[4] == "-":
            return s[:10]
        return None


class InvestorFlowCollector:
    """Thu thập dữ liệu EOD dòng tiền Khối ngoại & Tự doanh cho 27 ngân hàng."""

    def __init__(self, timeout: int = 15, delay: float = 0.15):
        self.timeout = timeout
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Referer": "https://cafef.vn/du-lieu.chn",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
        })

    def fetch_foreign_flow(self, symbol: str, page_size: int = 30) -> List[Dict[str, Any]]:
        sym = symbol.upper().strip()
        url = (
            f"https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/GDKhoiNgoai.ashx"
            f"?Symbol={sym}&StartDate=&EndDate=&PageIndex=1&PageSize={page_size}"
        )
        rows_out: List[Dict[str, Any]] = []
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
            status_code, payload = safe_http_get_json(self.session, url, timeout=self.timeout)
            if status_code != 200 or not isinstance(payload, dict):
                return rows_out
            items = (payload.get("Data") or {}).get("Data") or []
            for item in items:
                d_iso = _parse_vn_date(item.get("Ngay", ""))
                if not d_iso:
                    continue
                rows_out.append({
                    "symbol": sym,
                    "trading_date": d_iso,
                    "foreign_buy_vol": float(item.get("KLMua") or 0.0),
                    "foreign_sell_vol": float(item.get("KLBan") or 0.0),
                    "foreign_net_vol": float(item.get("KLGDRong") or 0.0),
                    "foreign_buy_val": float(item.get("GtMua") or 0.0),
                    "foreign_sell_val": float(item.get("GtBan") or 0.0),
                    "foreign_net_val": float(item.get("GTDGRong") or 0.0),
                    "foreign_room_remaining": float(item.get("RoomConLai") or 0.0),
                    "foreign_ownership_pct": float(item.get("DangSoHuu") or 0.0),
                })
        except Exception as exc:
            logger.warning("[%s] Lỗi tải GDKhoiNgoai: %s", sym, exc)
        return rows_out

    def fetch_proprietary_flow(self, symbol: str, page_size: int = 30) -> List[Dict[str, Any]]:
        sym = symbol.upper().strip()
        url = (
            f"https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/GDTuDoanh.ashx"
            f"?Symbol={sym}&StartDate=&EndDate=&PageIndex=1&PageSize={page_size}"
        )
        rows_out: List[Dict[str, Any]] = []
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
            status_code, payload = safe_http_get_json(self.session, url, timeout=self.timeout)
            if status_code != 200 or not isinstance(payload, dict):
                return rows_out
            data_obj = (payload.get("Data") or {}).get("Data") or {}
            items = data_obj.get("ListDataTudoanh") or []
            for item in items:
                d_iso = _parse_vn_date(item.get("Date", ""))
                if not d_iso:
                    continue
                buy_vol = float(item.get("KLcpMua") or 0.0)
                sell_vol = float(item.get("KlcpBan") or 0.0)
                buy_val = float(item.get("GtMua") or 0.0)
                sell_val = float(item.get("GtBan") or 0.0)
                rows_out.append({
                    "symbol": sym,
                    "trading_date": d_iso,
                    "prop_buy_vol": buy_vol,
                    "prop_sell_vol": sell_vol,
                    "prop_net_vol": buy_vol - sell_vol,
                    "prop_buy_val": buy_val,
                    "prop_sell_val": sell_val,
                    "prop_net_val": buy_val - sell_val,
                })
        except Exception as exc:
            logger.warning("[%s] Lỗi tải GDTuDoanh: %s", sym, exc)
        return rows_out

    def collect_all_flows(
        self,
        symbols: Optional[List[str]] = None,
        page_size: int = 30,
    ) -> pd.DataFrame:
        target_syms = [s.upper().strip() for s in (symbols or ALL_BANKING_SYMBOLS)]
        all_foreign: List[Dict[str, Any]] = []
        all_prop: List[Dict[str, Any]] = []

        for sym in target_syms:
            all_foreign.extend(self.fetch_foreign_flow(sym, page_size=page_size))
            all_prop.extend(self.fetch_proprietary_flow(sym, page_size=page_size))
            if self.delay > 0:
                time.sleep(self.delay)

        df_f = pd.DataFrame(all_foreign)
        df_p = pd.DataFrame(all_prop)

        if df_f.empty and df_p.empty:
            return pd.DataFrame()

        if df_f.empty:
            merged = df_p
            for col in (
                "foreign_buy_vol", "foreign_sell_vol", "foreign_net_vol",
                "foreign_buy_val", "foreign_sell_val", "foreign_net_val",
                "foreign_room_remaining", "foreign_ownership_pct",
            ):
                merged[col] = 0.0
        elif df_p.empty:
            merged = df_f
            for col in (
                "prop_buy_vol", "prop_sell_vol", "prop_net_vol",
                "prop_buy_val", "prop_sell_val", "prop_net_val",
            ):
                merged[col] = 0.0
        else:
            merged = pd.merge(df_f, df_p, on=["symbol", "trading_date"], how="outer")
            num_cols = [c for c in merged.columns if c not in ("symbol", "trading_date")]
            merged[num_cols] = merged[num_cols].fillna(0.0)

        merged["data_tier"] = "REAL_API"
        merged["_ingested_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        merged = merged.sort_values(["symbol", "trading_date"], ascending=[True, False]).reset_index(drop=True)
        return merged

    def materialize_gold_parquet(
        self,
        output_path: Path,
        symbols: Optional[List[str]] = None,
        page_size: int = 30,
    ) -> int:
        df = self.collect_all_flows(symbols=symbols, page_size=page_size)
        if df.empty:
            return 0
        output_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = output_path.with_suffix(".tmp.parquet")
        df.to_parquet(tmp_path, index=False, compression="zstd")
        tmp_path.replace(output_path)
        logger.info("Materialized gold_fact_investor_flow: %d rows -> %s", len(df), output_path)
        return len(df)
