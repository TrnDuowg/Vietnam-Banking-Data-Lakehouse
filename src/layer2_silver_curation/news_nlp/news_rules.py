"""Unified banking news filtering, normalization, ticker tagging, and MDM topic rules.

Single source of truth shared by `cli_02_ingest_bronze_core.py`,
`cli_05_curate_silver_all.py`, `cli_06_curate_domain_signals.py`,
`news_gold_curator.py`, and `cli_15_vm_daily_incremental_sync.py`. Reuses
`BANK_METADATA_REGISTRY` from `ticker_matcher.py` and preserves zero-pyspark
runtime compatibility.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Set
from urllib.parse import urljoin

import pandas as pd

from src.layer2_silver_curation.news_nlp.ticker_matcher import BANK_METADATA_REGISTRY

# Build flat alias -> ticker map from canonical MDM registry (plus explicit short aliases)
def _build_bank_brand_aliases() -> Dict[str, str]:
    aliases: Dict[str, str] = {}
    for sym, meta in BANK_METADATA_REGISTRY.items():
        for name in meta.get("brand_names", ()):
            low = name.strip().lower()
            if len(low) >= 4 or low in {"acb", "shb", "vib", "msb", "ocb", "ncb"}:
                aliases[low] = sym
    aliases.update(
        {
            "vietcom bank": "VCB",
            "vietin bank": "CTG",
            "techcom bank": "TCB",
            "mb bank": "MBB",
            "ngân hàng quân đội": "MBB",
            "vp bank": "VPB",
            "sacom bank": "STB",
            "hd bank": "HDB",
            "tp bank": "TPB",
            "sea bank": "SSB",
            "exim bank": "EIB",
            "bắc á bank": "BAB",
            "bv bank": "BVB",
            "ab bank": "ABB",
            "viet bank": "VBB",
            "kien long bank": "KLB",
            "pg bank": "PGB",
            "pgbank": "PGB",
            "saigon bank": "SGB",
            "viet a bank": "VAB",
        }
    )
    return aliases


BANK_BRAND_ALIASES: Dict[str, str] = _build_bank_brand_aliases()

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
    r"hoa hậu|golf invitational|ngày vía thần tài|myshop|"
    r"lịch nghỉ tết|thông báo nghỉ lễ|thay đổi địa điểm hoạt động|"
    r"khai trương phòng giao dịch|khai trương chi nhánh)",
    re.IGNORECASE,
)

_CRIME_OFFTOPIC_RE = re.compile(
    r"(\bcông an bắt\b|\bán mạng\b|\bbác tin cướp\b|\bcướp ngân hàng\b|\bđối tượng dùng súng\b|"
    r"\bđối tượng cướp\b|\btạm giam\b|\blừa đảo chuyển tiền\b|\blừa đảo qua mạng\b|"
    r"\bchiếm đoạt tài sản\b|\bcây atm\b|\bmạo danh công an\b|\bnhặt được tiền\b|"
    r"\brơi tiền\b|\bchuyển khoản nhầm\b|\bđánh bạc\b|"
    r"\btai nạn giao thông\b|\bxổ số\b|\bvietlott\b|\btrúng số\b|\bbóng đá\b|"
    r"\bshowbiz\b|\bnghệ sĩ\b|\bcasino\b|\bphòng không\b|\bukraine\b|\bcrimea\b|"
    r"\bmáy bay rơi\b|\bboeing\b|\bquả dại\b)",
    re.IGNORECASE,
)

_LEADERSHIP_EXEMPTION_RE = re.compile(
    r"\b(chủ tịch|hđqt|tổng giám đốc|nguyên chủ tịch|ban điều hành|thống đốc|"
    r"phó thống đốc|nhnn|ngân hàng nhà nước|kiểm soát|nghiêm cấm|rửa tiền|"
    r"vạn thịnh phát|scb)\b",
    re.IGNORECASE,
)

_GOLD_CRYPTO_RE = re.compile(
    r"(\bgiá vàng\b|\bvàng miếng\b|\bvàng nhẫn\b|\bvàng thế giới\b|\bsjc\b|"
    r"\bvàng trong nước\b|\bdoji\b|\bbảo tín minh châu\b|\bthị trường vàng\b|"
    r"\bbitcoin\b|\bcrypto\b|\btiền ảo\b)",
    re.IGNORECASE,
)

_CRYPTO_REGULATORY_EXEMPTION_RE = re.compile(
    r"\b(nhnn|ngân hàng nhà nước|thống đốc|phó thống đốc|rửa tiền|vamc)\b",
    re.IGNORECASE,
)

_COMMODITY_NON_BANK_RE = re.compile(
    r"(\bgiá xăng\b|\bgiá dầu\b|\bgiá heo hơi\b|\bgiá cà phê\b|\bthị trường lúa gạo\b)",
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
        r"quỹ tín dụng|agribank|big\s*4|ngân hàng trung ương|fed|fomc|ecb|boj|cpi|vạn thịnh phát)\b",
        re.IGNORECASE,
    ),
]

TOPIC_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "ASSET_QUALITY_NPL",
        re.compile(
            r"\b(nợ xấu|nợ nhóm [345]|thu hồi nợ|trích lập|dự phòng|bao phủ nợ xấu|"
            r"llr|npl|xử lý nợ|tài sản đảm bảo|phát mại|thu giữ|đấu giá khoản nợ|"
            r"khoản nợ|rao bán|vamc|thông tư 02)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "DIGITAL_RETAIL_ECOSYSTEM",
        re.compile(
            r"\b(ngân hàng số|e-banking|mobile banking|app ngân hàng|thanh toán số|"
            r"tài chính số|công ty ai|samsung pay|garmin pay|apple pay|qr pay|"
            r"trí tuệ nhân tạo|chuyển đổi số|ekyc|sinh trắc học|khuôn mặt|"
            r"bancassurance|bảo hiểm|core thẻ|thanh toán trực tuyến|"
            r"thanh toán không tiền mặt|vietqr|qr code|napas|fintech|tấn công mạng)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "GOVERNANCE_EXECUTIVE_LEGAL",
        re.compile(
            r"\b(chủ tịch|tổng giám đốc|kế toán trưởng|hđqt|hội đồng quản trị|"
            r"nhân sự|bổ nhiệm|miễn nhiệm|thôi việc|đhcđ|đhđcđ|đại hội đồng cổ đông|"
            r"giấy phép|văn phòng đại diện|trụ sở|khởi tố|sai phạm|pháp lý|xử phạt|"
            r"thanh tra|thoái vốn|vạn thịnh phát|scb)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "CREDIT_DEPOSIT_RATES",
        re.compile(
            r"\b(lãi suất cho vay|lãi suất huy động|lãi suất tiết kiệm|"
            r"cho vay khách hàng|dư nợ tín dụng|room tín dụng|gói tín dụng|"
            r"giảm lãi suất|tăng lãi suất|casa|nim|biên lãi ròng)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SBV_MONETARY_POLICY",
        re.compile(
            r"\b(ngân hàng nhà nước|nhnn|lãi suất điều hành|tỷ giá|tín phiếu|omo|"
            r"dự trữ bắt buộc|lãi suất liên ngân hàng|bơm thanh khoản|bơm\b.*\btỷ|"
            r"hút ròng|sbv|fed|fomc|ecb|boj|lạm phát|cpi|chính sách tiền tệ|"
            r"ngân hàng trung ương|quỹ tín dụng|hoán đổi ngoại tệ|thông tư nhnn)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "EARNINGS_CAPITAL_DIVIDEND",
        re.compile(
            r"\b(cổ tức|tăng vốn|lợi nhuận|báo lãi|lãi trước thuế|lãi ròng|"
            r"bctc|báo cáo tài chính|kết quả kinh doanh|kqkd|phát hành thêm|"
            r"phát hành riêng lẻ|cổ phiếu thưởng|esop|mua lại|bán vốn|"
            r"vay hợp vốn|khối ngoại|tự doanh|cổ phiếu|cổ đông|định giá|"
            r"hệ số an toàn vốn|p/e|p/b)\b",
            re.IGNORECASE,
        ),
    ),
)


_SYNTHETIC_IMG_EXT_RE = re.compile(r"\.(?:jpg|jpeg|png|webp|gif)(?:\?|#|$)", re.IGNORECASE)
_SQL_PREFIX_RE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*\.)?$")


def normalize_news_url(url: object) -> str:
    """Fix malformed relative, scheme-glued VnEconomy, and double-host CafeF URLs."""
    if not url or not isinstance(url, str):
        return ""
    raw = url.strip()
    if raw.startswith("https://s.cafef.vn//cafef.vn/"):
        raw = "https://cafef.vn/" + raw[len("https://s.cafef.vn//cafef.vn/") :]
    elif raw.startswith("http://s.cafef.vn//cafef.vn/"):
        raw = "http://cafef.vn/" + raw[len("http://s.cafef.vn//cafef.vn/") :]
    elif raw.startswith("https://vneconomy.vn") and len(raw) > 20 and raw[20] not in "/.:":
        raw = "https://vneconomy.vn/" + raw[len("https://vneconomy.vn") :].lstrip("/")
    elif raw.startswith("http://vneconomy.vn") and len(raw) > 19 and raw[19] not in "/.:":
        raw = "http://vneconomy.vn/" + raw[len("http://vneconomy.vn") :].lstrip("/")
    elif raw.startswith("/"):
        raw = urljoin("https://vneconomy.vn/", raw)
    return raw


def sanitize_news_image_url_value(url: Optional[str]) -> Optional[str]:
    """Return normalized image URL, or None for empty/non-http/synthetic CafeF placeholders."""
    if not url or not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned.lower().startswith(("http://", "https://")):
        return None
    if "cafefcdn.com/thumb_w/1200/" in cleaned.lower() and not _SYNTHETIC_IMG_EXT_RE.search(cleaned):
        return None
    return cleaned


def sql_resolved_news_url(prefix: str = "") -> str:
    """DuckDB SQL expression resolving `url` -> `_source_url` -> `source_url` and normalizing bad hosts."""
    if not _SQL_PREFIX_RE.match(prefix):
        raise ValueError(f"Invalid SQL table prefix: {prefix!r}")
    u = (
        f"COALESCE("
        f"NULLIF(TRIM(CAST({prefix}url AS VARCHAR)), ''), "
        f"NULLIF(TRIM(CAST({prefix}_source_url AS VARCHAR)), ''), "
        f"NULLIF(TRIM(CAST({prefix}source_url AS VARCHAR)), '')"
        f")"
    )
    return (
        "CASE "
        f"WHEN {u} LIKE 'https://s.cafef.vn//cafef.vn/%' THEN 'https://cafef.vn/' || substr({u}, 30) "
        f"WHEN {u} LIKE 'http://s.cafef.vn//cafef.vn/%' THEN 'http://cafef.vn/' || substr({u}, 29) "
        f"WHEN {u} LIKE 'https://vneconomy.vn%' AND length({u}) > 20 "
        f"AND substr({u}, 21, 1) NOT IN ('/', '.', ':') "
        f"THEN 'https://vneconomy.vn/' || ltrim(substr({u}, 21), '/') "
        f"WHEN {u} LIKE 'http://vneconomy.vn%' AND length({u}) > 19 "
        f"AND substr({u}, 20, 1) NOT IN ('/', '.', ':') "
        f"THEN 'http://vneconomy.vn/' || ltrim(substr({u}, 20), '/') "
        f"WHEN {u} LIKE '/%' THEN 'https://vneconomy.vn' || {u} "
        f"ELSE {u} END"
    )


def sql_sanitized_image_url(col_expr: str) -> str:
    """DuckDB SQL expression dropping synthetic `cafefcdn.com/thumb_w/1200/<title>` image placeholders."""
    c = f"NULLIF(TRIM(CAST({col_expr} AS VARCHAR)), '')"
    return (
        "CASE "
        f"WHEN {c} IS NULL OR NOT (LOWER({c}) LIKE 'http://%' OR LOWER({c}) LIKE 'https://%') THEN NULL "
        f"WHEN LOWER({c}) LIKE '%cafefcdn.com/thumb_w/1200/%' "
        f"AND NOT regexp_matches(LOWER({c}), '\\.(jpg|jpeg|png|webp|gif)(\\?|#|$)') THEN NULL "
        f"ELSE {c} END"
    )


def normalize_title_key(title: str) -> str:
    """Lowercase alphanumeric title key for exact/near deduplication."""
    cleaned = re.sub(r"[^\w\s]", " ", str(title or "").lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_live_prefix(text: str) -> str:
    """Insert missing space after sticky `TRỰC TIẾP` prefix in scraped headlines."""
    return re.sub(r"\bTRỰC TIẾP(?=[A-ZÀ-Ỹ])", "TRỰC TIẾP ", str(text or ""))


def strip_headline_prefix(text: str) -> str:
    """Strip editorial media prefixes (`TRỰC TIẾP`, `VIDEO`, `ẢNH`, etc.)."""
    return re.sub(
        r"^(TRỰC TIẾP|TIN NÓNG|VIDEO|ẢNH|PHOTO|INFOGRAPHIC)[:\s-]*",
        "",
        str(text or "").strip(),
    ).strip()


def detect_bank_tickers_strict(title: str, text: str, bank_set: Set[str]) -> List[str]:
    """Match banking tickers strictly via MDM brand aliases and uppercase ticker tokens."""
    low = f"{title} {text}".lower()
    found: List[str] = []
    for alias, sym in BANK_BRAND_ALIASES.items():
        if sym in bank_set and re.search(rf"\b{re.escape(alias)}\b", low):
            if sym not in found:
                found.append(sym)
    if "MBB" in bank_set and re.search(r"(?<![A-Za-zÀ-ỹ])MB(?![A-Za-zÀ-ỹ])", title):
        if "MBB" not in found:
            found.append("MBB")
    for tok in re.findall(r"(?<![A-Za-zÀ-ỹ])[A-Z]{3}(?![A-Za-zÀ-ỹ])", title):
        if tok in bank_set and tok not in found:
            found.append(tok)
    return found


def classify_noise_reason(title: str, summary: str = "") -> Optional[str]:
    """Return quarantine reason string for noise articles, or None if headline matches banking rules."""
    t = normalize_live_prefix(title).strip()
    t_low = t.lower()
    full_low = f"{t} {summary}".lower()

    if _CONSUMER_PR_RE.search(t):
        return "CONSUMER_PR_MARKETING_NOISE"
    if _CRIME_OFFTOPIC_RE.search(t) and not _LEADERSHIP_EXEMPTION_RE.search(t):
        return "CRIME_BLOTTER_NO_FINANCIAL_CONTEXT"
    if _GOLD_CRYPTO_RE.search(t) and not _CRYPTO_REGULATORY_EXEMPTION_RE.search(t):
        return "NON_BANKING_ASSET_NOISE"
    if _COMMODITY_NON_BANK_RE.search(t) and "ngân hàng" not in full_low and "tín dụng" not in full_low:
        return "NON_BANKING_ASSET_NOISE"
    if _REAL_ESTATE_PROMO_RE.search(t) and not _NPL_SEIZURE_EXEMPTION_RE.search(t):
        return "NON_BANKING_ASSET_NOISE"
    if _DAILY_FX_TABLE_RE.search(t):
        return "DAILY_FX_RATE_TABLE_SPAM"
    if _DAILY_DEPOSIT_RATE_TABLE_RE.search(t):
        return "DAILY_DEPOSIT_RATE_TABLE_SPAM"
    if any(p.search(t) for p in BANKING_TITLE_PATTERNS):
        return None
    if any(nk in t_low for nk in NOISE_KEYWORDS) and not _NPL_SEIZURE_EXEMPTION_RE.search(t):
        return "NOISE_FILTER_CLI21"
    return "NOT_BANKING_RELATED_CLI21"


def is_banking_relevant(title: str, summary: str, detected_title_tickers: List[str]) -> bool:
    """Return True if article passes noise filter and is banking/macro relevant."""
    reason = classify_noise_reason(title, summary)
    if reason is None:
        return True
    if reason == "NOT_BANKING_RELATED_CLI21" and detected_title_tickers:
        return True
    return False


def infer_topic_code(title: str, summary: str = "", symbol: str = "") -> str:
    """Classify article into one of the 6 canonical MDM banking news topics."""
    t_low = normalize_live_prefix(title).lower()
    s_low = str(summary or "").lower()
    for code, pat in TOPIC_RULES:
        if pat.search(t_low):
            return code
    for code, pat in TOPIC_RULES:
        if pat.search(s_low):
            return code
    if symbol == "SECTOR":
        return "SBV_MONETARY_POLICY"
    return "CREDIT_DEPOSIT_RATES"


def classify_news_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Apply unified `noise_reason` and `topic_code` classification to a news DataFrame."""
    out = df.copy()
    if out.empty:
        out["noise_reason"] = pd.Series(dtype="object")
        out["topic_code"] = pd.Series(dtype="object")
        return out

    titles = out["title"].fillna("").astype(str).tolist()
    summaries = out["summary"].fillna("").astype(str).tolist() if "summary" in out.columns else [""] * len(out)
    symbols = out["symbol"].fillna("").astype(str).tolist() if "symbol" in out.columns else [""] * len(out)

    noise_reasons: List[Optional[str]] = []
    topic_codes: List[str] = []
    for t, s, sym in zip(titles, summaries, symbols):
        reason = classify_noise_reason(t, s)
        # Keep bank-specific headlines that only failed the generic banking-keyword check
        if reason == "NOT_BANKING_RELATED_CLI21" and sym and sym != "SECTOR":
            reason = None
        noise_reasons.append(reason)
        topic_codes.append(infer_topic_code(t, s, symbol=sym))

    out["noise_reason"] = noise_reasons
    out["topic_code"] = topic_codes
    return out
