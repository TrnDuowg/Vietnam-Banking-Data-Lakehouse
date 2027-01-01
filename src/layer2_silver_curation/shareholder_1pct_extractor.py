"""Chuẩn hóa và hợp nhất công bố Cổ đông sở hữu >= 1% vốn điều lệ (Điều 49 Luật TCTD 2024).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_24_GOVERNANCE_OWNERSHIP_DATA_COVERAGE_SPEC.md
Nguồn hợp nhất 100% thật (Zero-Synthetic):
1. CafeF CoCauSoHuu.ashx (gold_dim_ownership.parquet với ownership_pct >= 1.0 kèm shareholder_code)
2. Tệp PDF công bố danh sách >= 1% (doc_type=shareholders_1pct trong 02_bronze_raw/ir_filings_pdf)
3. Bài báo chuyên đề công bố danh sách >= 1% từ 07/2024 trong silver.news_articles_enriched
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import pandas as pd
from pydantic import BaseModel, Field

from src.layer2_silver_curation.filings_ocr.gemini_vision_extractor import (
    DEFAULT_MODEL_CASCADE,
    GeminiKeyPool,
)

logger = logging.getLogger("lakehouse.shareholder_1pct")


class Disclosed1PctRow(BaseModel):
    shareholder_name: str = Field(description="Họ tên cá nhân hoặc tên đầy đủ tổ chức sở hữu từ 1% vốn điều lệ trở lên.")
    entity_type: Literal["PERSON", "ORGANIZATION"] = Field(description="PERSON nếu là cá nhân; ORGANIZATION nếu là tổ chức/quỹ/NHNN.")
    shares_direct: Optional[float] = Field(None, description="Số lượng cổ phần sở hữu trực tiếp (cổ phiếu).")
    pct_direct: Optional[float] = Field(None, description="Tỷ lệ sở hữu trực tiếp (% vốn điều lệ, VD: 4.96).")
    shares_related: Optional[float] = Field(None, description="Tổng số cổ phần của người có liên quan (nếu văn bản nêu rõ).")
    pct_related: Optional[float] = Field(None, description="Tỷ lệ sở hữu của người có liên quan (% vốn điều lệ, nếu có).")
    shares_total_group: Optional[float] = Field(None, description="Tổng cổ phần cổ đông và người có liên quan.")
    pct_total_group: Optional[float] = Field(None, description="Tổng tỷ lệ (%) cổ đông và người có liên quan.")


class Shareholder1PctDocumentSchema(BaseModel):
    symbol: str = Field(description="Mã ngân hàng (3 chữ cái).")
    as_of_date: Optional[str] = Field(None, description="Ngày chốt danh sách hoặc ngày công bố YYYY-MM-DD.")
    shareholders: List[Disclosed1PctRow] = Field(default_factory=list)


def normalize_entity_key(symbol: str, name: str, code: str = "", entity_type: str = "ORGANIZATION") -> str:
    clean_code = (code or "").strip()
    if clean_code:
        return f"CODE:{clean_code}"
    norm = re.sub(r"\s+", " ", (name or "").strip().lower())
    prefix = "P1PCT" if entity_type == "PERSON" else "O1PCT"
    scope = symbol.upper().strip() if entity_type == "PERSON" else "GLOBAL"
    return f"{prefix}:{hashlib.sha256(f'{scope}|{norm}'.encode('utf-8')).hexdigest()[:20]}"


def infer_entity_type(name: str, code: str = "") -> str:
    c = (code or "").upper().strip()
    if c.startswith("CEO_"):
        return "PERSON"
    low = (name or "").lower()
    org_kw = (
        "công ty",
        "cong ty",
        "tập đoàn",
        "tap doan",
        "ngân hàng",
        "ngan hang",
        "bank",
        "quỹ",
        "quy ",
        "fund",
        "tổng công ty",
        "tổng cty",
        "bảo hiểm",
        "chứng khoán",
        "ctcp",
        "tnhh",
        "ltd",
        "llc",
        "corp",
        "inc",
        "plc",
        "limited",
        "investment",
        "capital",
        "holdings",
        "nhà nước",
        "scic",
        "công đoàn",
        "bưu điện",
        "viettel",
        "mizuho",
        "smbc",
        "mufg",
        "hana",
        "gic",
        "prudential",
    )
    if any(k in low for k in org_kw):
        return "ORGANIZATION"
    return "PERSON"


FAST_MODEL_CASCADE = ["gemini-3.5-flash-lite", "gemini-3-flash-preview", "gemini-3.5-flash", "gemini-3.6-flash"]


def fetch_article_full_text(url: str, timeout: int = 15, max_bytes: int = 2 * 1024 * 1024) -> str:
    """Tải nội dung toàn bài từ URL bài báo với kiểm tra SSRF, redirect và giới hạn dung lượng."""
    if not url or not url.startswith(("http://", "https://")):
        return ""
    try:
        import requests
        from bs4 import BeautifulSoup
        from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes

        with requests.Session() as sess:
            sess.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
            status_code, raw_bytes, ctype = safe_http_get_bytes(
                sess, url, timeout=timeout, max_bytes=max_bytes, max_redirects=0
            )
        if status_code != 200 or not raw_bytes:
            return ""
        if ctype and "html" not in ctype.lower() and "text/" not in ctype.lower():
            return ""
        soup = BeautifulSoup(raw_bytes, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
        table_rows = [tr.get_text(" | ", strip=True) for tr in soup.find_all("tr")]
        body = "\n".join(x for x in paragraphs + table_rows if len(x) > 15)
        return body[:14000]
    except Exception:
        return ""


class Shareholder1PctExtractor:
    """Trích xuất & chuẩn hóa danh sách cổ đông >= 1% từ 3 nguồn thực tế."""

    def __init__(self, key_pool: Optional[GeminiKeyPool] = None, request_timeout_sec: float = 45.0):
        self.key_pool = key_pool
        self.request_timeout_sec = request_timeout_sec

    def from_ownership_dataframe(self, own_df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Trích xuất các cổ đông >= 1% từ CafeF CoCauSoHuu (đã giữ shareholder_code)."""
        if own_df is None or own_df.empty:
            return []
        rows: List[Dict[str, Any]] = []
        sub = own_df[own_df["ownership_pct"].fillna(0.0) >= 1.0]
        for _, r in sub.iterrows():
            sym = str(r.get("symbol") or "").upper().strip()
            name = str(r.get("shareholder_name") or "").strip()
            code = str(r.get("shareholder_code") or "").strip()
            if not sym or not name:
                continue
            etype = infer_entity_type(name, code)
            s_key = normalize_entity_key(sym, name, code, etype)
            pct = float(r.get("ownership_pct") or 0.0)
            shares = float(r.get("shares_held") or 0.0)
            rows.append(
                {
                    "symbol": sym,
                    "as_of_date": str(r.get("updated_date") or "").strip(),
                    "shareholder_key": s_key,
                    "shareholder_code": code,
                    "shareholder_name": name,
                    "entity_type": etype,
                    "shares_direct": shares if shares > 0 else None,
                    "pct_direct": round(pct, 4),
                    "shares_related": None,
                    "pct_related": None,
                    "shares_total_group": None,
                    "pct_total_group": None,
                    "source_url": f"https://cafef.vn/du-lieu/Ajax/PageNew/CoCauSoHuu.ashx?Symbol={sym}",
                    "source_name": "CAFEF_COCAU_SOHUU",
                    "data_tier": "REAL_API",
                }
            )
        return rows

    def extract_from_text_with_gemini(
        self,
        symbol: str,
        published_date: str,
        title: str,
        content: str,
        source_url: str,
        source_name: str,
    ) -> List[Dict[str, Any]]:
        """Trích xuất bảng cổ đông >= 1% & người liên quan từ nội dung CBTT/bài báo thật."""
        text_body = (content or "").strip()
        if len(text_body) < 500 and source_url.startswith("http"):
            fetched = fetch_article_full_text(source_url)
            if len(fetched) > len(text_body):
                text_body = fetched
        if not text_body or len(text_body) < 80:
            return []
        if self.key_pool is None:
            self.key_pool = GeminiKeyPool()

        from google import genai
        from google.genai import types
        import httpx

        prompt = (
            f"Ngân hàng mục tiêu: {symbol}. Ngày bài viết/công bố: {published_date}.\n"
            f"Tiêu đề: {title}\n\n"
            "Nhiệm vụ: Trích xuất CHÍNH XÁC danh sách cổ đông sở hữu từ 1% vốn điều lệ trở lên "
            "(và tỷ lệ/số cổ phần của người có liên quan nếu văn bản nêu rõ) từ đoạn văn bản bên dưới.\n"
            "QUY TẮC: Chỉ trích xuất con số và tên THỰC TẾ có trong văn bản. Không suy đoán, không tự cộng trừ nếu không chắc.\n\n"
            f"VĂN BẢN:\n{text_body[:12000]}"
        )

        for attempt in range(1, 3):
            key = self.key_pool.get_next_key()
            try:
                client = genai.Client(
                    api_key=key,
                    http_options=types.HttpOptions(
                        timeout=int(self.request_timeout_sec * 1000),
                        client_args={"timeout": httpx.Timeout(self.request_timeout_sec, connect=15.0)},
                    ),
                )
                for model_name in FAST_MODEL_CASCADE:
                    ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
                    try:
                        try:
                            cfg_kw: Dict[str, Any] = {
                                "response_mime_type": "application/json",
                                "response_schema": Shareholder1PctDocumentSchema,
                            }
                            if "3-flash" in model_name and hasattr(types, "ThinkingConfig"):
                                cfg_kw["thinking_config"] = types.ThinkingConfig(thinking_level="LOW")
                            fut = ex.submit(
                                client.models.generate_content,
                                model=model_name,
                                contents=prompt,
                                config=types.GenerateContentConfig(**cfg_kw),
                            )
                            inter = fut.result(timeout=self.request_timeout_sec + 5.0)
                        finally:
                            ex.shutdown(wait=False, cancel_futures=True)
                        parsed = Shareholder1PctDocumentSchema.model_validate(json.loads(inter.text))
                        out: List[Dict[str, Any]] = []
                        as_of = parsed.as_of_date or published_date
                        for item in parsed.shareholders:
                            if not item.shareholder_name.strip():
                                continue
                            if (item.pct_direct or 0.0) < 1.0 and (item.pct_total_group or 0.0) < 1.0:
                                continue
                            s_key = normalize_entity_key(symbol, item.shareholder_name, "", item.entity_type)
                            out.append(
                                {
                                    "symbol": symbol.upper().strip(),
                                    "as_of_date": as_of,
                                    "shareholder_key": s_key,
                                    "shareholder_code": "",
                                    "shareholder_name": item.shareholder_name.strip(),
                                    "entity_type": item.entity_type,
                                    "shares_direct": item.shares_direct,
                                    "pct_direct": item.pct_direct,
                                    "shares_related": item.shares_related,
                                    "pct_related": item.pct_related,
                                    "shares_total_group": item.shares_total_group,
                                    "pct_total_group": item.pct_total_group,
                                    "source_url": source_url,
                                    "source_name": source_name,
                                    "data_tier": "REAL_DISCLOSURE_ARTICLE",
                                }
                            )
                        return out
                    except Exception as m_err:
                        logger.warning("[%s] 1pct article model %s err: %s", symbol, model_name, str(m_err)[:100])
                        continue
            except Exception as exc:
                if "429" in str(exc) or "503" in str(exc):
                    self.key_pool.mark_rate_limited(key, cooldown_seconds=60)
                time.sleep(1.5)
        return []

    def build_merged_table(self, rows: List[Dict[str, Any]]) -> pd.DataFrame:
        """Hợp nhất và khử trùng các bản ghi cổ đông >= 1% theo (symbol, shareholder_name_norm, source_name, as_of_date)."""
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        cols = [
            "symbol",
            "as_of_date",
            "shareholder_key",
            "shareholder_code",
            "shareholder_name",
            "entity_type",
            "shares_direct",
            "pct_direct",
            "shares_related",
            "pct_related",
            "shares_total_group",
            "pct_total_group",
            "source_url",
            "source_name",
            "data_tier",
            "_ingested_at",
        ]
        if not rows:
            return pd.DataFrame(columns=cols)
        df = pd.DataFrame(rows)
        df["_name_norm"] = df["shareholder_name"].astype(str).str.lower().str.replace(r"\s+", " ", regex=True).str.strip()
        df = df.drop_duplicates(subset=["symbol", "_name_norm", "source_name", "as_of_date"], keep="first")
        df = df.drop(columns=["_name_norm"])
        df["_ingested_at"] = now_utc
        return df.sort_values(["symbol", "pct_direct"], ascending=[True, False], na_position="last").reset_index(drop=True)
