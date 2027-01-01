"""Thu thập Hồ sơ Sở hữu, Cổ đông lớn, Giao dịch Nội bộ & Công ty con 100% THẬT.

Nguồn dữ liệu công khai:
- Cổ đông / Cơ cấu sở hữu: CafeF `CoCauSoHuu.ashx`
- Giao dịch cổ đông nội bộ & người liên quan: CafeF `GDCoDong.ashx`
- Công ty con & liên kết: Simplize `api2.simplize.vn/api/company/sub-company/{SYM}`
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests

from src.layer1_bronze_ingestion.market_collector import ALL_BANKING_SYMBOLS

logger = logging.getLogger(__name__)


def _parse_dotnet_date(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    m = re.search(r"/Date\((\d+)\)/", str(raw))
    if m:
        ts_ms = int(m.group(1))
        return datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
    s = str(raw).strip()
    if re.match(r"^\d{2}/\d{2}/\d{4}$", s):
        return datetime.strptime(s, "%d/%m/%Y").strftime("%Y-%m-%d")
    return s[:10] if len(s) >= 10 else None


def _parse_vn_number(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    # CafeF uses '.' as thousand separator for AssetVolume ("10.116") and ',' as decimal ("0,0" or "23,54")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") >= 1:
        parts = s.split(".")
        if all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)
    try:
        return float(s)
    except ValueError:
        return None


class OwnershipCollector:
    """Thu thập dữ liệu Sở hữu, Cổ đông lớn, Giao dịch nội bộ và Công ty con."""

    def __init__(self, timeout: int = 15, delay: float = 0.15):
        self.timeout = timeout
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Referer": "https://cafef.vn/du-lieu.chn",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        })

    def fetch_shareholders(self, symbol: str) -> List[Dict[str, Any]]:
        sym = symbol.upper().strip()
        url = f"https://cafef.vn/du-lieu/Ajax/PageNew/CoCauSoHuu.ashx?Symbol={sym}"
        out: List[Dict[str, Any]] = []
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
            status_code, payload = safe_http_get_json(self.session, url, timeout=self.timeout)
            if status_code != 200 or not isinstance(payload, dict):
                return out
            items = (payload.get("Data") or {}).get("CoDongSoHuu") or []
            for item in items:
                name = (item.get("Name") or "").strip()
                if not name:
                    continue
                code = (item.get("Code") or "").strip()
                vol = _parse_vn_number(item.get("AssetVolume")) or 0.0
                pct = _parse_vn_number(item.get("AssetRate")) or 0.0
                out.append({
                    "symbol": sym,
                    "shareholder_code": code,
                    "shareholder_name": name,
                    "shares_held": vol,
                    "ownership_pct": pct,
                    "updated_date": _parse_dotnet_date(item.get("UpdatedDate")) or "",
                    "data_tier": "REAL_API",
                })
        except Exception as exc:
            logger.warning("[%s] Lỗi tải CoCauSoHuu: %s", sym, exc)
        return out

    @staticmethod
    def _strip_honorific(raw_name: str) -> str:
        s = (raw_name or "").strip()
        for prefix in ("Ông ", "Bà ", "Ông/Bà ", "Mr. ", "Ms. ", "Mrs. "):
            if s.startswith(prefix):
                return s[len(prefix) :].strip()
        return s

    def fetch_leadership(self, symbol: str) -> List[Dict[str, Any]]:
        """Thu thập danh sách Ban Lãnh Đạo (HĐQT, Ban TGĐ, BKS, CBTT) từ CafeF ListCeo."""
        sym = symbol.upper().strip()
        url = f"https://cafef.vn/du-lieu/Ajax/PageNew/ListCeo.ashx?Symbol={sym}&PositionGroup=0"
        out: List[Dict[str, Any]] = []
        seen: set[Tuple[str, str, str]] = set()
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
            status_code, payload = safe_http_get_json(self.session, url, timeout=self.timeout)
            if status_code != 200 or not isinstance(payload, dict):
                return out
            groups = payload.get("Data") or []
            if not isinstance(groups, list):
                return out
            for grp in groups:
                group_name = (grp.get("GroupName") or "").strip()
                for item in grp.get("values") or []:
                    raw_name = (item.get("Name") or "").strip()
                    if not raw_name:
                        continue
                    ceo_code = (item.get("CeoCode") or "").strip()
                    pos = (item.get("Position") or "").strip()
                    dedup = (ceo_code or raw_name, pos, group_name)
                    if dedup in seen:
                        continue
                    seen.add(dedup)
                    schools = item.get("CeoSchools") or []
                    out.append({
                        "symbol": sym,
                        "ceo_code": ceo_code,
                        "full_name": self._strip_honorific(raw_name),
                        "raw_name": raw_name,
                        "position": pos,
                        "board_group": group_name,
                        "position_order": int(item.get("PositionOrder") or 0),
                        "age": int(item.get("old") or 0),
                        "schools_json": json.dumps(schools, ensure_ascii=False) if schools else "[]",
                        "detail_url": (item.get("LinkCeoDetail") or "").strip(),
                        "is_current": True,
                        "source_name": "CAFEF_LIST_CEO",
                        "data_tier": "REAL_API",
                    })
        except Exception as exc:
            logger.warning("[%s] Lỗi tải ListCeo: %s", sym, exc)
        return out

    def fetch_insider_trades(self, symbol: str, page_size: int = 20) -> List[Dict[str, Any]]:
        sym = symbol.upper().strip()
        url = (
            f"https://cafef.vn/du-lieu/Ajax/PageNew/DataHistory/GDCoDong.ashx"
            f"?Symbol={sym}&StartDate=&EndDate=&PageIndex=1&PageSize={page_size}"
        )
        out: List[Dict[str, Any]] = []
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
            status_code, payload = safe_http_get_json(self.session, url, timeout=self.timeout)
            if status_code != 200 or not isinstance(payload, dict):
                return out
            items = (payload.get("Data") or {}).get("Data") or []
            for item in items:
                person = (item.get("TransactionMan") or "").strip()
                if not person:
                    continue
                buy_real = float(item.get("RealBuyVolume") or 0.0)
                sell_real = float(item.get("RealSellVolume") or 0.0)
                buy_plan = float(item.get("PlanBuyVolume") or 0.0)
                sell_plan = float(item.get("PlanSellVolume") or 0.0)
                action = "MUA" if (buy_real > 0 or buy_plan > 0) and (sell_real == 0 and sell_plan == 0) else (
                    "BÁN" if (sell_real > 0 or sell_plan > 0) and (buy_real == 0 and buy_plan == 0) else "KHÁC"
                )
                out.append({
                    "symbol": sym,
                    "insider_name": person,
                    "position": (item.get("TransactionManPosition") or "").strip(),
                    "action": action,
                    "plan_volume": buy_plan if action == "MUA" else sell_plan,
                    "executed_volume": buy_real if action == "MUA" else sell_real,
                    "shares_after": float(item.get("VolumeAfterTransaction") or 0.0),
                    "ownership_pct_after": round(float(item.get("TyLeSoHuu") or 0.0), 4),
                    "published_date": _parse_dotnet_date(item.get("PublishedDate")) or "",
                    "execution_date": _parse_dotnet_date(item.get("RealEndDate") or item.get("PlanEndDate")) or "",
                    "data_tier": "REAL_API",
                })
        except Exception as exc:
            logger.warning("[%s] Lỗi tải GDCoDong: %s", sym, exc)
        return out

    def fetch_subsidiaries(self, symbol: str) -> List[Dict[str, Any]]:
        sym = symbol.upper().strip()
        url = f"https://api2.simplize.vn/api/company/sub-company/{sym}"
        out: List[Dict[str, Any]] = []
        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
            status_code, payload = safe_http_get_json(
                self.session,
                url,
                timeout=self.timeout,
                headers={"Referer": "https://simplize.vn/"},
            )
            if status_code != 200 or not isinstance(payload, dict):
                return out
            items = payload.get("data") or []
            for item in items:
                cname = (item.get("companyName") or "").strip()
                if not cname:
                    continue
                out.append({
                    "symbol": sym,
                    "company_name": cname,
                    "relation_type": (item.get("type") or "SUBSIDIARY").strip(),
                    "ownership_pct": float(item.get("ratio") or 0.0),
                    "charter_capital_vnd": float(item.get("capital") or 0.0),
                    "data_tier": "REAL_API",
                })
        except Exception as exc:
            logger.warning("[%s] Lỗi tải sub-company Simplize: %s", sym, exc)
        return out

    def collect_and_materialize(
        self,
        gold_facts_dir: Path,
        symbols: Optional[List[str]] = None,
        gold_dimensions_dir: Optional[Path] = None,
        bronze_dir: Optional[Path] = None,
    ) -> Tuple[int, int, int]:
        target_syms = [s.upper().strip() for s in (symbols or ALL_BANKING_SYMBOLS)]
        sh_rows: List[Dict[str, Any]] = []
        ins_rows: List[Dict[str, Any]] = []
        sub_rows: List[Dict[str, Any]] = []
        lead_rows: List[Dict[str, Any]] = []

        for sym in target_syms:
            sh_rows.extend(self.fetch_shareholders(sym))
            ins_rows.extend(self.fetch_insider_trades(sym))
            sub_rows.extend(self.fetch_subsidiaries(sym))
            lead_rows.extend(self.fetch_leadership(sym))
            if self.delay > 0:
                time.sleep(self.delay)

        gold_facts_dir.mkdir(parents=True, exist_ok=True)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        batch_id = f"batch_own_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"

        def _write_pq(rows: List[Dict[str, Any]], target: Path) -> int:
            if not rows:
                return 0
            target.parent.mkdir(parents=True, exist_ok=True)
            df = pd.DataFrame(rows)
            df["_ingested_at"] = now_utc
            tmp = target.with_suffix(".tmp.parquet")
            df.to_parquet(tmp, index=False, compression="zstd")
            tmp.replace(target)
            return len(df)

        c1 = _write_pq(sh_rows, gold_facts_dir / "gold_dim_ownership.parquet")
        c2 = _write_pq(ins_rows, gold_facts_dir / "gold_fact_insider_trades.parquet")
        c3 = _write_pq(sub_rows, gold_facts_dir / "gold_dim_subsidiaries.parquet")

        if gold_dimensions_dir is not None and lead_rows:
            _write_pq(lead_rows, gold_dimensions_dir / "gold_leadership_directory.parquet")

        if bronze_dir is not None and lead_rows:
            bronze_rows = []
            for r in lead_rows:
                row = dict(r)
                row["ingestion_id"] = str(uuid.uuid4())
                row["batch_id"] = batch_id
                bronze_rows.append(row)
            _write_pq(bronze_rows, bronze_dir / "bronze_leadership_directory.parquet")

        logger.info(
            "Materialized ownership: %d shareholders, %d insider trades, %d subsidiaries, %d leadership",
            c1, c2, c3, len(lead_rows),
        )
        return c1, c2, c3
