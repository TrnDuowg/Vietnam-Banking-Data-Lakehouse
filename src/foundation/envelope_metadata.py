"""Two-Tier Raw Metadata Contracts & Deterministic Dedup Key Generators (SPEC-META-006).

Implements:
- Layer 1: Universal Envelope Metadata (`EnvelopeMetadata`) mandatory for all ingested entities.
- Layer 2A: Market Bars Raw Metadata (`BronzeMarketBarRecord`)
- Layer 2B: Financial News Raw Metadata (`BronzeNewsRecord`)
- Layer 2C: IR & Legal Filings PDF Raw Metadata (`BronzeFilingMetadataRecord`)
- Layer 2D: Financial Statements Raw Metadata (`BronzeFinancialItemRecord`)
"""

import datetime
import hashlib
import re
import uuid
from typing import List, Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

VALID_27_BANK_TICKERS = frozenset(
    {
        "ABB",
        "ACB",
        "BAB",
        "BID",
        "BVB",
        "CTG",
        "EIB",
        "HDB",
        "KLB",
        "LPB",
        "MBB",
        "MSB",
        "NAB",
        "NVB",
        "OCB",
        "PGB",
        "SGB",
        "SHB",
        "SSB",
        "STB",
        "TCB",
        "TPB",
        "VAB",
        "VBB",
        "VCB",
        "VIB",
        "VPB",
    }
)


def compute_sha256_hex(payload: str | bytes) -> str:
    """Compute 64-character hex SHA-256 digest."""
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def compute_md5_hex(payload: str | bytes) -> str:
    """Compute 32-character hex MD5 digest."""
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return hashlib.md5(payload).hexdigest()


def compute_market_dedup_key(
    source_name: str,
    ticker: str,
    resolution: str,
    bar_timestamp_utc: str,
) -> str:
    """Compute deterministic natural key hash for a market bar."""
    canonical = f"{source_name.strip().upper()}|{ticker.strip().upper()}|{resolution.strip()}|{bar_timestamp_utc.strip()}"
    return compute_sha256_hex(canonical)


def compute_news_dedup_key(source_name: str, source_article_id: str) -> str:
    """Compute deterministic natural key hash for a news article."""
    canonical = f"{source_name.strip().upper()}|{source_article_id.strip()}"
    return compute_sha256_hex(canonical)


def compute_filing_dedup_key(sha256_checksum: str) -> str:
    """Return the binary SHA-256 checksum of the PDF file as its dedup key."""
    clean = sha256_checksum.replace("sha256:", "").strip().lower()
    if len(clean) == 64:
        return clean
    return compute_sha256_hex(clean)


def compute_financial_dedup_key(
    source_name: str,
    ticker: str,
    fiscal_year: int,
    fiscal_period: str,
    report_scope: str,
    audit_type: str,
    component_type: str,
    raw_item_label: str,
) -> str:
    """Compute deterministic natural key hash for a financial statement line item."""
    canonical = (
        f"{source_name.strip().upper()}|{ticker.strip().upper()}|{int(fiscal_year)}|"
        f"{fiscal_period.strip().upper()}|{report_scope.strip().upper()}|"
        f"{audit_type.strip().upper()}|{component_type.strip().upper()}|"
        f"{raw_item_label.strip()}"
    )
    return compute_sha256_hex(canonical)


# Regex patterns for extracting native source_article_id from Vietnamese financial portals
_CAFEF_ID_RE = re.compile(r"-(\d{8,22})\.chn", re.IGNORECASE)
_BAODAUTU_ID_RE = re.compile(r"-(d\d{4,12})\.html?", re.IGNORECASE)
_VIETNAMBIZ_ID_RE = re.compile(r"-(\d{10,22})\.htm", re.IGNORECASE)
_VIETSTOCK_ID_RE = re.compile(r"/(\d{5,15})\.htm", re.IGNORECASE)
_TRAILING_NUM_RE = re.compile(r"-(\d{5,22})\.(?:htm|html|chn|vn)", re.IGNORECASE)


def extract_source_article_id(source_name: str, url: str) -> str:
    """Extract the publisher's native article ID from the article URL."""
    if not url:
        return "UNKNOWN_ARTICLE_ID"
    src = (source_name or "").upper()
    if "CAFEF" in src or "cafef.vn" in url:
        m = _CAFEF_ID_RE.search(url)
        if m:
            return m.group(1)
    if "BAODAUTU" in src or "baodautu.vn" in url:
        m = _BAODAUTU_ID_RE.search(url)
        if m:
            return m.group(1)
    if "VIETNAMBIZ" in src or "vietnambiz.vn" in url:
        m = _VIETNAMBIZ_ID_RE.search(url)
        if m:
            return m.group(1)
    if "VIETSTOCK" in src or "vietstock.vn" in url:
        m = _VIETSTOCK_ID_RE.search(url)
        if m:
            return m.group(1)

    m_any = _TRAILING_NUM_RE.search(url)
    if m_any:
        return m_any.group(1)

    parsed = urlparse(url)
    slug = parsed.path.rstrip("/").split("/")[-1]
    slug = re.sub(r"\.(htm|html|chn)$", "", slug, flags=re.IGNORECASE)
    return slug or compute_md5_hex(url)[:16]


class EnvelopeMetadata(BaseModel):
    """Layer 1: Universal System Envelope Metadata (10 Mandatory Fields per SPEC-META-006)."""

    model_config = ConfigDict(extra="forbid")

    ingestion_id: str = Field(
        default_factory=lambda: str(uuid.uuid4()),
        description="Unique event UUID v4 generated at collection time.",
    )
    dedup_key: str = Field(
        min_length=32,
        max_length=64,
        description="Deterministic SHA-256 natural key hash (or binary checksum) for idempotency.",
    )
    batch_id: str = Field(
        min_length=3,
        description="Execution job run identifier for batch rollback & lineage.",
    )
    target_scope: str = Field(
        min_length=2,
        description="Collection target parameter (e.g. 'VCB', 'BANKING_SECTOR', 'MACRO_SBV').",
    )
    source_name: str = Field(
        min_length=2,
        description="Canonical data vendor / publisher name.",
    )
    source_url: str = Field(
        min_length=4,
        description="Full URL / API endpoint / download link where data originated.",
    )
    ingested_at: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        description="UTC ISO-8601 timestamp when record touched local storage.",
    )
    raw_storage_path: str = Field(
        min_length=3,
        description="Relative path or S3 URI to physical file in 02_bronze_raw/.",
    )
    checksum_md5: str = Field(
        min_length=32,
        max_length=32,
        description="32-character hex MD5 digest of raw file or canonical payload.",
    )
    http_status: int = Field(
        ge=100,
        le=399,
        default=200,
        description="HTTP status code returned during collection (200, 206, 304).",
    )
    ingested_by: str = Field(
        default="system_collector",
        description="Identifier of the agent, worker host, or service account executing the ingestion.",
    )
    schema_version: str = Field(
        default="v2.0",
        description="SemVer of the ingestion contract specification (e.g. 'v2.0').",
    )
    execution_host: Optional[str] = Field(
        default=None,
        description="Hostname or container ID where the collection job was executed.",
    )


class BronzeMarketBarRecord(EnvelopeMetadata):
    """Layer 2A: Raw Market Bar Metadata & Payload Contract."""

    ticker: str = Field(min_length=3, max_length=3)
    exchange: Literal["HOSE", "HNX", "UPCOM"]
    resolution: Literal["1D", "1H", "30m", "15m", "5m", "1W", "1m"]
    trading_date: datetime.date
    bar_timestamp_raw: str = Field(min_length=1)
    bar_timestamp_utc: str = Field(min_length=10)
    data_vendor_adjusted: bool
    adjustment_type: Literal[
        "RAW_UNADJUSTED",
        "SPLIT_ONLY",
        "TOTAL_RETURN_ADJUSTED",
        "VENDOR_DEFAULT_ADJUSTED",
    ]
    currency: Literal["VND", "1000_VND"]
    open_raw: float
    high_raw: float
    low_raw: float
    close_raw: float
    volume_raw: int
    value_raw: Optional[float] = None
    data_tier: Optional[str] = "REAL_API"

    @field_validator("ticker")
    @classmethod
    def validate_bank_ticker(cls, v: str) -> str:
        v_up = v.strip().upper()
        if v_up not in VALID_27_BANK_TICKERS:
            raise ValueError(f"Ticker '{v}' is not in the 27 Vietnamese commercial banks.")
        return v_up


class BronzeNewsRecord(EnvelopeMetadata):
    """Layer 2B: Raw Financial News Article Metadata & Payload Contract."""

    source_article_id: str = Field(min_length=1)
    published_at_raw: str = Field(min_length=4)
    published_at_utc: str = Field(min_length=10)
    title: str = Field(min_length=1)
    category_tag: Optional[str] = None
    author_raw: Optional[str] = None
    tagged_tickers: List[str] = Field(default_factory=list)
    summary_raw: Optional[str] = None
    content_raw: Optional[str] = None
    image_url_raw: Optional[str] = None

    @field_validator("tagged_tickers", mode="before")
    @classmethod
    def parse_tagged_tickers_json(cls, v: object) -> List[str]:
        if v is None:
            return []
        if isinstance(v, list):
            return [str(x) for x in v]
        if isinstance(v, str):
            import json
            s = v.strip()
            if not s:
                return []
            if s.startswith("["):
                try:
                    parsed = json.loads(s)
                    if isinstance(parsed, list):
                        return [str(x) for x in parsed]
                except Exception:
                    pass
            return [x.strip() for x in s.split(",") if x.strip()]
        return []


class BronzeFilingMetadataRecord(EnvelopeMetadata):
    """Layer 2C: Raw IR & Legal Filing PDF Metadata Contract."""

    ticker: str = Field(min_length=3, max_length=3)
    announcement_title: str = Field(min_length=1)
    ir_category_raw: Optional[str] = None
    published_date: datetime.date
    original_filename: str = Field(min_length=1)
    file_size_bytes: int = Field(gt=0)
    mime_type: str = Field(default="application/pdf")
    page_count: int = Field(ge=0)
    sha256_checksum: str = Field(min_length=64, max_length=64)
    fiscal_year: Optional[int] = None
    filing_year: Optional[int] = None
    report_period: Optional[str] = None
    is_text_based: Optional[int] = None

    @field_validator("ticker")
    @classmethod
    def validate_bank_ticker(cls, v: str) -> str:
        v_up = v.strip().upper()
        if v_up not in VALID_27_BANK_TICKERS:
            raise ValueError(f"Ticker '{v}' is not in the 27 Vietnamese commercial banks.")
        return v_up


class BronzeFinancialItemRecord(EnvelopeMetadata):
    """Layer 2D: Raw Financial Statement Line Item Metadata & Payload Contract."""

    ticker: str = Field(min_length=3, max_length=3)
    fiscal_year: int = Field(ge=2000, le=2035)
    fiscal_period: Literal["Q1", "Q2", "Q3", "Q4", "6M", "FY"]
    published_date: Optional[datetime.date] = None
    report_scope: Literal["CONSOLIDATED", "SEPARATE"]
    audit_type: Literal[
        "UNAUDITED",
        "REVIEWED",
        "AUDITED",
        "UNKNOWN_SOURCE_DEFAULT",
    ]
    unit_raw: Literal["VND", "THOUSAND_VND", "MILLION_VND", "BILLION_VND"]
    data_format: Literal["JSON", "HTML_TABLE", "XLSX", "CSV", "PDF_TABLE"]
    component_type: Literal[
        "BALANCE_SHEET",
        "INCOME_STATEMENT",
        "CASH_FLOW",
        "OFF_BALANCE_SHEET",
        "NOTES",
    ]
    raw_item_code: Optional[str] = None
    raw_item_label: str = Field(min_length=1)
    display_order: Optional[int] = None
    raw_item_value: float

    @field_validator("ticker")
    @classmethod
    def validate_bank_ticker(cls, v: str) -> str:
        v_up = v.strip().upper()
        if v_up not in VALID_27_BANK_TICKERS:
            raise ValueError(f"Ticker '{v}' is not in the 27 Vietnamese commercial banks.")
        return v_up
