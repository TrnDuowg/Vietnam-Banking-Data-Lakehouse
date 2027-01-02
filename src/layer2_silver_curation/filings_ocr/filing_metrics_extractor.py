"""Filing Metrics Extractor (NPL, CASA, CAR) from Silver Filing OCR Pages.

Extracts auditable regulatory and CAMELS indicators from verified text/OCR pages
with strict context validation, target/growth/floor exclusion, canonical doc_type
priority, and full evidence lineage (zero data fabrication).

Outputs:
- `data/03_silver_curated/validated/ir_filings_extracted/silver_filings_extracted_metrics.parquet`
"""

from __future__ import annotations

import logging
import os
import re
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import duckdb
import pyarrow as pa

from config.paths import (
    SILVER_FILINGS_EXTRACTED_DIR,
    SILVER_FILINGS_OCR_PAGES_DIR,
)

logger = logging.getLogger("lakehouse.filing_metrics_extractor")

EXTRACTED_METRICS_PARQUET: Path = (
    SILVER_FILINGS_EXTRACTED_DIR / "silver_filings_extracted_metrics.parquet"
)
OCR_PAGES_PARQUET: Path = (
    SILVER_FILINGS_OCR_PAGES_DIR / "silver_filing_ocr_pages.parquet"
)

_NUM_TOKEN = r"(?<![\d.,])(\d{1,2}(?:[.,]\d{1,2})?)\s*%"

_P_CASA_CAND = re.compile(
    r"(?:ty\s*le\s*(?:tien\s*gui\s*khong\s*ky\s*han\s*)?\(?casa\)?(?:\s*/\s*[^\d%]{1,35})?|"
    r"ty\s*trong\s*(?:tien\s*gui\s*khong\s*ky\s*han\s*)?\(?casa\)?(?:\s*/\s*[^\d%]{1,35})?|"
    r"casa\s*ratio|ty\s*le\s*tien\s*gui\s*khong\s*ky\s*han|ty\s*trong\s*tien\s*gui\s*khong\s*ky\s*han|"
    r"proportion\s+of\s+casa|\bcasa\b(?:\s*/\s*[^\d%]{1,35})?)"
    r"([^%]{0,60}?)" + _NUM_TOKEN
)
_P_NPL_CAND = re.compile(
    r"(?:ty\s*le\s*no\s*xau(?:\s*(?:noi\s*bang|hop\s*nhat|rieng\s*le|cho\s*vay\s*khach\s*hang|tren\s*tong\s*du\s*no[^\d%]{0,20}|/\s*tong\s*du\s*no[^\d%]{0,15}|/\s*du\s*no))?|"
    r"no\s*xau\s*/\s*(?:tong\s*)?du\s*no|"
    r"ty\s*le\s*(?:no|ng)\s*nhom\s*3\s*(?:den|-|–)\s*5(?:\s*\(?npl\)?)?|"
    r"ty\s*le\s*npl|npl\s*ratio|\bnpl\b(?:\s*ratio)?)"
    r"([^%]{0,60}?)" + _NUM_TOKEN
)
_P_CAR_CAND = re.compile(
    r"(?:ty\s*le\s*an\s*toan\s*von(?:\s*toi\s*thieu)?(?:\s*\(?car\)?)?(?:\s*(?:hop\s*nhat|rieng\s*le|theo\s*(?:thong\s*tu\s*41|tt\s*41|basel\s*ii)))?|"
    r"he\s*so\s*an\s*toan\s*von(?:\s*\(?car\)?)?(?:\s*(?:hop\s*nhat|rieng\s*le|basel\s*ii))?|"
    r"he\s*so\s*car(?:\s*(?:hop\s*nhat|rieng\s*le|basel\s*ii))?|"
    r"capital\s*adequacy\s*ratio(?:\s*\(?car\)?)?|"
    r"\bcar\b(?:\s*(?:hop\s*nhat|rieng\s*le|ratio|basel\s*ii))?)"
    r"([^%]{0,60}?)" + _NUM_TOKEN
)

_SENTENCE_SPLIT_RE = re.compile(r"(?<![\d])[.;!?]\s+")

_RE_TARGET = re.compile(
    r"\b(?:phan\s*dau|muc\s*tieu|ky\s*vong|dinh\s*huong|du\s*kien|chi\s*tieu|kpi|de\s*ra|"
    r"target(?:ed|s)?|goal|plan(?:s|ned)?|expect(?:ed|s)?|aim(?:s|ing)?|forecast|projected)\b|"
    r"(?<!vuot )(?<!hoan thanh )(?<!dat )\bke\s*hoach\b|"
    r"(?:nam\s*203\d|den\s*nam\s*20\d\d|giai\s*doan\s*20\d\d)"
)
_RE_TABLE_NON_PLAN_TARGET = re.compile(
    r"\b(?:phan\s*dau|muc\s*tieu|ky\s*vong|dinh\s*huong|kpi|de\s*ra|"
    r"target(?:ed|s)?|goal|aim(?:s|ing)?)\b|"
    r"(?:nam\s*203\d|den\s*nam\s*20\d\d|giai\s*doan\s*20\d\d)"
)
_RE_BEAT_PLAN_PHRASE = re.compile(
    r"\b(?:vuot|hoan\s*thanh|dat)\s+(?:(?:\d{1,3}(?:[.,]\d{1,2})?\s*%\s+))?(?:ke\s*hoach|kh)\b"
)
_RE_FUTURE_TARGET_POST = re.compile(r"(?:vao\s*nam\s*20\d\d|den\s*nam\s*20\d\d|nam\s*203\d)")
_RE_GROWTH_IN_GAP_OR_PRE = re.compile(
    r"(?:tang\s*truong|tang\s*lan\s*luot|tang\s*them|tang\s+\d|giam\s+\d|"
    r"\btang\s*$|\bgiam\s*$|grew\s+by|growth\b|increase[sd]?\s+by|\bup\s+\d|\bdown\s+\d|"
    r"\+\s*$|\-\s*$)"
)
_RE_GROWTH_POST = re.compile(r"^\s*(?:yoy|\(yoy\))")
_RE_INEQ_BEFORE_NUM = re.compile(
    r"(?:\b(?:duoi\s*hoac\s*bang|duoi|tren|khong\s*vuot(?:\s*qua)?|khong\s*qua|khong\s*cao\s*hon|khong\s*thap\s*hon|"
    r"toi\s*da|(?<!an toan von )toi\s*thieu|vuot\s*(?:xa\s*)?(?:muc\s*)?(?:nguong|muc\s*quy\s*dinh)?|"
    r"quanh\s*nguong|sap\s*xi|xap\s*xi|khoang|hon|(?:ti['’]?36|tt\s*36)\s+hcm|below|under|over|above|"
    r"not\s+exceed|exceeding|less\s+than|more\s+than|at\s+least|at\s+most|"
    r"minimum(?:\s+required)?|maximum)\b|<=|>=|≤|≥|≦|≧|<|>|\+)\s*$"
)
_RE_RANGE_AROUND_NUM = re.compile(r"^\s*(?:-|–|—)\s*\d{1,2}(?:[.,]\d{1,2})?\s*%")
_RE_RANGE_BEFORE_NUM = re.compile(r"(?:tu\s*\d{1,2}\s*(?:-|–|—)\s*$|\d{1,2}\s*(?:-|–|—)\s*$)")
_RE_FROM_TO_POST = re.compile(
    r"^\s*(?:(?:vao\s*)?(?:cuoi\s*)?nam\s*\d{4}|in\s*\d{4})?\s*"
    r"(?:len|xuong|con|to)\s*(?:muc\s*)?(?<![\d.,])(\d{1,2}(?:[.,]\d{1,2})?)\s*%"
)
_RE_TRANSITION_WITHOUT_DEST = re.compile(r"^\s*(?:len|xuong|ve|to)\s+\d")
_RE_NON_BANK_SCOPE = re.compile(
    r"(?:toan\s*nganh|nganh\s*ngan\s*hang|ca\s*he\s*thong|he\s*thong\s*to\s*chuc\s*tin\s*dung|"
    r"he\s*thong\s*tctd|cac\s*nhtm|trung\s*binh\s*nganh|"
    r"hd\s*saison|hdsaison|fe\s*credit|fecredit|mcredit|mc\s*credit|home\s*credit|"
    r"shb\s*finance|shbfinance|mb\s*shin|vietcredit|"
    r"banking\s*sector|banking\s*industry|whole\s*system|system-wide)"
)
_RE_BIG_AMOUNT_IN_GAP = re.compile(r"\b\d{1,3}(?:[.,]\d{3})+\b")
_RE_FOOTNOTE_DIGIT_PCT = re.compile(r"^\s*\d\s+%")
_RE_CAR_FLOOR_GAP = re.compile(
    r"(?:quy\s*dinh|thong\s*tu\s*41|tt\s*41|tt41|circular\s*41|tuan\s*thu|bat\s*buoc\s*duy\s*tri|"
    r"t6i\s*thi|t5i\s*ttr|t0i\s*thi|"
    r"minimum\s+required|overall\s+car\s+are|tier\s*1\s*car\s+and\s+overall)"
)
_RE_CAR_TIER1 = re.compile(r"\b(?:c[a6]p\s*(?:1|i|r|l)|cip\s*1|tier\s*1)\b")
_RE_CAR_COMBINED_FIRST = re.compile(
    r"(?:hop\s*nhat|rieng\s*le)\s+va\s+(?:ty\s*le\s*)?(?:an\s*toan\s*von\s*)?cap\s*(?:1|i)\b.*lan\s*luot"
)
_RE_NEXT_ROW_PCT = re.compile(r"^[ \t]{1,8}(\d{1,2}(?:[.,]\d{1,2})?)\s*%")
_RE_HDR_NOISE_YEARS = re.compile(
    r"(?:nguon\s*:\s*bctc[^.;]{0,120}|20\d{2}\s*/\s*20\d{2}|"
    r"20\d{2}\s*(?:-|–|—)\s*20\d{2}|"
    r"so\s*voi\s*(?:cuoi\s*)?(?:nam\s*)?20\d{2}|"
    r"(?:tang\s*/?\s*giam|\+/-)\s*(?:nam\s*)?20\d{2}|"
    r"(?:tt|thong\s*tu|nd|nghi\s*dinh|qd|quyet\s*dinh)\s*\.?\s*\d+\s*/\s*20\d{2}|"
    r"\b\d{1,2}/(?:0[1-9]|1[0-2])/20\d{2}\b)"
)
_RE_STATUTORY_BEFORE_NUM = re.compile(
    r"(?:thong\s*tu|tt|nghi\s*dinh|nd|quyet\s*dinh|qd|nhom|chuong|dvt)\s*$"
)
_RE_CAR_OCR_SHIFTED_PRE = re.compile(r"tuan\s*thi\s+\d{1,2}[.,]\d+\s*%")
_RE_HDR_REALIZED_DATE_YEAR = re.compile(r"(?:31/12|30/09|30/06|31/03|29/12)/(20[0-3]\d)\b")
_RE_HDR_YEAR_TOKEN = re.compile(r"(?<![/\d])(20[0-3]\d)(?![/\d])")
_RE_HDR_PLAN_KW = re.compile(r"\b(?:ke\s*hoach|kh|plan(?:ned)?|du\s*kien|forecast|projected|target)\b")
_RE_HDR_POST_ISSUE_FORECAST = re.compile(r"du\s*kien\s*sau\s*phat\s*hanh")
_RE_CJK_GARBAGE = re.compile(r"[\u3000-\u30ff\u4e00-\u9fff]")
_DOC_ORDER_SQL = """
    CASE doc_type
        WHEN 'AUDITED_FINANCIAL_STATEMENTS' THEN 1
        WHEN 'ANNUAL_REPORT' THEN 2
        WHEN 'FINANCIAL_EXPLANATION' THEN 3
        WHEN 'OTHER_REGULATORY_FILING' THEN 4
        WHEN 'IR_LINK_DISCLOSURE' THEN 5
        WHEN 'CORPORATE_GOVERNANCE' THEN 6
        WHEN 'AGM_RESOLUTION' THEN 7
        WHEN 'BOD_RESOLUTION' THEN 8
        ELSE 9
    END
"""

_METRIC_BOUNDS: Dict[str, Tuple[float, float]] = {
    "npl": (0.1, 25.0),
    "casa": (5.0, 65.0),
    "car": (6.0, 25.0),
}

_METRIC_PATTERNS: Dict[str, re.Pattern[str]] = {
    "npl": _P_NPL_CAND,
    "casa": _P_CASA_CAND,
    "car": _P_CAR_CAND,
}


def fold_vietnamese_ascii(text: str) -> str:
    """Fold Vietnamese diacritics to lowercase ASCII while keeping sentence punctuation intact."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", replaced)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def _current_sentence_prefix(folded: str, start_idx: int, max_lookback: int = 55) -> str:
    raw = folded[max(0, start_idx - max_lookback) : start_idx]
    parts = _SENTENCE_SPLIT_RE.split(raw)
    return parts[-1] if parts else raw


def _current_sentence_suffix(folded: str, end_idx: int, max_lookahead: int = 75) -> str:
    raw = folded[end_idx : end_idx + max_lookahead]
    parts = _SENTENCE_SPLIT_RE.split(raw)
    return parts[0] if parts else raw


def _parse_pct(num_str: str) -> float:
    return float(num_str.replace(",", "."))


def _extract_table_row_pcts(
    folded: str,
    first_val: float,
    first_end: int,
) -> List[Tuple[float, int]]:
    """Collect consecutive unsigned percentage columns following a matched table cell."""
    cols: List[Tuple[float, int]] = [(first_val, first_end)]
    cursor = first_end
    for _ in range(6):
        m_next = _RE_NEXT_ROW_PCT.match(folded[cursor : cursor + 16])
        if not m_next:
            break
        cols.append((_parse_pct(m_next.group(1)), cursor + m_next.end()))
        cursor += m_next.end()
    return cols


def _sanitize_header_for_years(raw_header: str) -> str:
    """Keep quarter/year-end column dates at exact offsets while blanking statutory/comparison years."""
    cleaned = _RE_HDR_REALIZED_DATE_YEAR.sub(
        lambda m: " " * (len(m.group(0)) - len(m.group(1))) + m.group(1),
        raw_header,
    )
    return _RE_HDR_NOISE_YEARS.sub(lambda m: " " * len(m.group(0)), cleaned)


def _find_latest_realized_column_idx(
    folded: str,
    match_start: int,
    fiscal_year: int,
) -> Optional[int]:
    """Infer the column index of the newest realized year from the nearest table header."""
    win_start = max(0, match_start - 1800)
    raw_header = folded[win_start:match_start]
    sanitized = _sanitize_header_for_years(raw_header)
    tokens: List[Tuple[int, int, int]] = [
        (m.start(), m.end(), int(m.group(1))) for m in _RE_HDR_YEAR_TOKEN.finditer(sanitized)
    ]
    if len(tokens) < 2:
        return None

    # Group nearby year tokens into header clusters; pick the last cluster with >= 2 distinct years.
    clusters: List[List[Tuple[int, int, int]]] = [[tokens[0]]]
    for tok in tokens[1:]:
        if tok[0] - clusters[-1][-1][1] <= 55:
            clusters[-1].append(tok)
        else:
            clusters.append([tok])

    chosen: Optional[List[Tuple[int, int, int]]] = None
    for cl in reversed(clusters):
        if len({t[2] for t in cl}) >= 2:
            chosen = cl
            break
    if chosen is None:
        return None

    is_post_issue_forecast = bool(
        _RE_HDR_POST_ISSUE_FORECAST.search(raw_header[max(0, chosen[0][0] - 120) : chosen[0][0]])
    )
    realized_candidates: List[Tuple[int, int]] = []
    for idx, (t_start, _t_end, yr) in enumerate(chosen):
        lead_start = max(0, t_start - 22, chosen[idx - 1][1] if idx > 0 else 0)
        lead = raw_header[lead_start:t_start]
        is_plan = bool(_RE_HDR_PLAN_KW.search(lead))
        if is_post_issue_forecast and fiscal_year > 0 and yr >= fiscal_year:
            is_plan = True
        if not is_plan and (fiscal_year <= 0 or yr <= fiscal_year):
            realized_candidates.append((idx, yr))

    if not realized_candidates:
        return None
    best_idx, _best_yr = max(realized_candidates, key=lambda pair: (pair[1], -pair[0]))
    return best_idx


def _resolve_table_column_value(
    row_cols: List[Tuple[float, int]],
    col_idx: Optional[int],
    val: float,
    low_bound: float,
    high_bound: float,
    start_end: int,
) -> Optional[Tuple[float, int]]:
    """Select the newest realized column when the match sits inside a multi-year table row."""
    if len(row_cols) < 2 or col_idx is None:
        return (val, start_end)
    if col_idx >= len(row_cols):
        return None
    selected_val, selected_end = row_cols[col_idx]
    if not (low_bound <= selected_val <= high_bound):
        return None
    return (selected_val, selected_end)


def _evaluate_candidate(
    metric: str,
    orig_flat: str,
    folded: str,
    match: re.Match[str],
    fiscal_year: int = 0,
) -> Optional[Tuple[float, str]]:
    gap = match.group(1)
    val = _parse_pct(match.group(2))
    low_bound, high_bound = _METRIC_BOUNDS[metric]

    sent_pre = _current_sentence_prefix(folded, match.start())
    sent_post = _current_sentence_suffix(folded, match.end())
    pre_to_num = sent_pre + folded[match.start() : match.start(2)]
    local_ctx = f"{sent_pre}{match.group(0)}{sent_post}"

    # 1. Global target, future-year, scope, OCR-garbage, and inequality exclusions
    if _RE_CJK_GARBAGE.search(local_ctx):
        return None
    if _RE_NON_BANK_SCOPE.search(local_ctx):
        return None
    if _RE_INEQ_BEFORE_NUM.search(pre_to_num):
        return None
    # Skip statutory numbers preceding a unit column (e.g. "theo Thông tư 11 % 1,00% 1,08%").
    active_end = match.end()
    skipped_statutory = False
    if _RE_STATUTORY_BEFORE_NUM.search(pre_to_num):
        m_after = re.match(r"^[ \t]+" + _NUM_TOKEN, folded[match.end() : match.end() + 18])
        if not m_after:
            return None
        val = _parse_pct(m_after.group(1))
        active_end = match.end() + m_after.end()
        sent_post = _current_sentence_suffix(folded, active_end)
        skipped_statutory = True
    pre_for_target = _RE_BEAT_PLAN_PHRASE.sub("", pre_to_num)
    # In multi-year comparative tables, column headers like "Chỉ tiêu | Thực hiện 2024 | Kế hoạch 2025"
    # appear right before row labels; defer column-level plan filtering to the header resolver.
    row_cols_preview = _extract_table_row_pcts(folded, val, active_end)
    col_idx_preview = (
        _find_latest_realized_column_idx(folded, match.start(), fiscal_year)
        if len(row_cols_preview) >= 2
        else None
    )
    target_re = _RE_TABLE_NON_PLAN_TARGET if col_idx_preview is not None else _RE_TARGET
    if target_re.search(pre_for_target) or _RE_FUTURE_TARGET_POST.search(sent_post):
        return None
    if _RE_RANGE_AROUND_NUM.search(sent_post) or _RE_RANGE_BEFORE_NUM.search(gap):
        return None

    # 2. Reject multi-column numeric tables (amount deltas -> YoY growth / completion % column)
    if _RE_BIG_AMOUNT_IN_GAP.search(gap):
        return None

    # 3. Reject footnote superscript digit preceding bare '%' followed by decimal column (e.g. "Tỷ lệ nợ xấu 2 % 0,90")
    if (
        not skipped_statutory
        and _RE_FOOTNOTE_DIGIT_PCT.search(folded[match.start(2) - 1 : match.end()])
        and re.search(r"^\s+\d+[.,]\d+", sent_post)
    ):
        return None

    # 4. Promote "from X% [in YYYY] to Y%" / "từ X% lên|xuống|còn Y%" to realized end-value Y%
    promoted_end = active_end
    m_to = _RE_FROM_TO_POST.search(sent_post)
    if m_to:
        dest_val = _parse_pct(m_to.group(1))
        if not (low_bound <= dest_val <= high_bound):
            return None
        val = dest_val
        promoted_end = active_end + m_to.end()
    elif _RE_TRANSITION_WITHOUT_DEST.search(sent_post):
        return None
    elif not (low_bound <= val <= high_bound):
        return None

    # 5. Growth-rate & delta exclusions
    if _RE_GROWTH_IN_GAP_OR_PRE.search(gap) or _RE_GROWTH_POST.search(sent_post):
        return None
    if metric == "casa":
        if re.search(
            r"(?:tang\s*truong|tang\s*lan|tang\s*tu|tang\b|giam\b|grew|growth|ky\s*vong|"
            r"ke\s*hoach|phan\s*dau|phi\b|lai\s*suat|ca\s*nhan|ban\s*le|so\s*du)",
            gap,
        ):
            return None
        if re.search(r"(?:tang\s*truong|tang\s*lan|grew|growth|so\s*du)\s*$", sent_pre):
            return None
    elif metric == "npl":
        if "bao phu" in sent_pre or "bao phu" in gap or "coverage" in local_ctx or "llr" in sent_pre:
            return None
        if re.search(r"(?:xu\s*ly|thu\s*hoi|trich\s*lap)\s*$", sent_pre):
            return None
        # Reject regulatory/target ceiling phrasing ("kiểm soát dưới 3%", "duy trì tối đa 1,5%"), while keeping "kiểm soát ở mức 0,96%"
        if re.search(r"(?:kiem\s*soat|duy\s*tri|dam\s*bao|giu|(?<!\bo\s)muc)\s*$", pre_to_num):
            return None
        if val in (2.0, 3.0) and re.search(r"(?:quy\s*dinh|tran\s*nhnn|nhnn\s*quy\s*dinh|duoi|<=|≤|≦|<)", local_ctx):
            return None
    elif metric == "car":
        if not _RE_CAR_COMBINED_FIRST.search(match.group(0)):
            if _RE_CAR_TIER1.search(gap) or _RE_CAR_TIER1.search(sent_pre[-25:]):
                return None
        if _RE_CAR_OCR_SHIFTED_PRE.search(sent_pre):
            return None
        if re.search(r">\s*(?:[89ge]|[0-9]{1,2})\s*(?:yo|o/o|%)", gap):
            return None
        if _RE_CAR_FLOOR_GAP.search(sent_pre) or _RE_CAR_FLOOR_GAP.search(gap):
            return None
        # Bare regulatory minimum "tối thiểu (CAR) 8%" or "8%" table column without explicit realized verb
        if val in (6.0, 8.0, 9.0) and re.search(
            r"(?:toi\s*thieu|quy\s*dinh|thong\s*tu|circular|tuan\s*thu|duy\s*tri\s*ty\s*le\s*an\s*toan\s*von\s*toi\s*thieu|minimum|required|overall\s+car)",
            local_ctx,
        ):
            return None
        if val == 8.0 and not re.search(r"\b(?:dat|o\s*muc|la|hop\s*nhat|rieng\s*le|reached|at)\b", gap):
            return None

    # 6. Resolve newest realized year column for multi-year comparative tables (when not already promoted)
    if not m_to:
        resolved = _resolve_table_column_value(
            row_cols_preview, col_idx_preview, val, low_bound, high_bound, active_end
        )
        if resolved is None:
            return None
        val, promoted_end = resolved

    # Build readable evidence snippet from original text when character lengths align
    if len(orig_flat) == len(folded):
        snip_start = max(0, match.start() - 20)
        snip_end = min(len(orig_flat), promoted_end + 25)
        snippet = orig_flat[snip_start:snip_end].strip()
    else:
        snip_start = max(0, match.start() - 20)
        snip_end = min(len(folded), promoted_end + 25)
        snippet = folded[snip_start:snip_end].strip()

    return (val, snippet[:240])


def extract_metrics_from_page(
    text: str,
    fiscal_year: int = 0,
) -> Dict[str, Optional[Tuple[float, str]]]:
    """Extract at most one verified (value, snippet) per metric (npl, casa, car) from one page."""
    results: Dict[str, Optional[Tuple[float, str]]] = {"npl": None, "casa": None, "car": None}
    if not text or not str(text).strip():
        return results

    orig_flat = re.sub(r"\s+", " ", str(text)).strip()
    folded = fold_vietnamese_ascii(orig_flat)

    keyword_checks = (
        ("npl", ("no xau", "npl", "nhom 3")),
        ("casa", ("casa", "khong ky han")),
        ("car", ("car", "an toan von", "capital adequacy")),
    )
    for metric, kws in keyword_checks:
        if not any(kw in folded for kw in kws):
            continue
        pattern = _METRIC_PATTERNS[metric]
        for match in pattern.finditer(folded):
            evaluated = _evaluate_candidate(
                metric, orig_flat, folded, match, fiscal_year=fiscal_year
            )
            if evaluated is not None:
                results[metric] = evaluated
                break

    return results


def _write_parquet_atomic(conn: duckdb.DuckDBPyConnection, arrow_tbl: pa.Table, out_file: Path) -> None:
    out_file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".metrics_", suffix=".parquet", dir=str(out_file.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        conn.register("extracted_records_df", arrow_tbl)
        esc_tmp = str(tmp_path).replace("\\", "/").replace("'", "''")
        conn.execute(
            f"""
            COPY (SELECT * FROM extracted_records_df ORDER BY symbol, fiscal_year)
            TO '{esc_tmp}' (FORMAT PARQUET, COMPRESSION ZSTD);
            """
        )
        os.replace(tmp_path, out_file)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def extract_filings_camels_metrics(
    ocr_pages_path: Optional[Path] = None,
    output_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Scan verified OCR filing pages in canonical authority order and export NPL, CASA, and CAR."""
    input_file = ocr_pages_path or OCR_PAGES_PARQUET
    out_file = output_path or EXTRACTED_METRICS_PARQUET

    if not input_file.exists():
        logger.warning("OCR pages parquet not found at %s", input_file)
        return []

    conn = duckdb.connect()
    try:
        esc_input = str(input_file).replace("\\", "/").replace("'", "''")
        query = f"""
            SELECT symbol, fiscal_year, doc_type, page_number, file_id, page_text
            FROM read_parquet('{esc_input}')
            WHERE lower(page_text) LIKE '%nợ xấu%'
               OR lower(page_text) LIKE '%no xau%'
               OR lower(page_text) LIKE '%npl%'
               OR lower(page_text) LIKE '%casa%'
               OR lower(page_text) LIKE '%car%'
               OR lower(page_text) LIKE '%an toàn vốn%'
               OR lower(page_text) LIKE '%an toan von%'
               OR lower(page_text) LIKE '%capital adequacy%'
               OR lower(page_text) LIKE '%không kỳ hạn%'
               OR lower(page_text) LIKE '%khong ky han%'
               OR lower(page_text) LIKE '%nhóm 3%'
               OR lower(page_text) LIKE '%nhom 3%'
            ORDER BY
                symbol,
                fiscal_year,
                {_DOC_ORDER_SQL},
                page_number ASC
        """
        rows = conn.execute(query).fetchall()
        metrics_by_bank_year: Dict[Tuple[str, int], Dict[str, Any]] = {}

        for sym, yr, _doc_t, page, fid, text in rows:
            key = (sym, yr)
            if key not in metrics_by_bank_year:
                metrics_by_bank_year[key] = {
                    "symbol": sym,
                    "fiscal_year": yr,
                    "npl_pct": None,
                    "npl_page": None,
                    "npl_snippet": None,
                    "npl_file_id": None,
                    "casa_pct": None,
                    "casa_page": None,
                    "casa_snippet": None,
                    "casa_file_id": None,
                    "car_pct": None,
                    "car_page": None,
                    "car_snippet": None,
                    "car_file_id": None,
                    "file_id": None,
                }

            rec = metrics_by_bank_year[key]
            if (
                rec["npl_pct"] is not None
                and rec["casa_pct"] is not None
                and rec["car_pct"] is not None
            ):
                continue

            found = extract_metrics_from_page(text, fiscal_year=int(yr or 0))
            for metric in ("npl", "casa", "car"):
                val_col = f"{metric}_pct"
                if rec[val_col] is None and found[metric] is not None:
                    val, snippet = found[metric]
                    rec[val_col] = val
                    rec[f"{metric}_page"] = page
                    rec[f"{metric}_snippet"] = snippet
                    rec[f"{metric}_file_id"] = fid
                    if rec["file_id"] is None:
                        rec["file_id"] = fid

        records = list(metrics_by_bank_year.values())
        arrow_tbl = import_pandas_or_dict_records(records)
        _write_parquet_atomic(conn, arrow_tbl, out_file)
        logger.info("Successfully exported %d filing metrics to %s", len(records), out_file)
        return records
    finally:
        conn.close()


def import_pandas_or_dict_records(records: List[Dict[str, Any]]) -> pa.Table:
    """Convert extracted metric dicts into an explicit PyArrow table."""
    schema = pa.schema(
        [
            ("symbol", pa.string()),
            ("fiscal_year", pa.int64()),
            ("npl_pct", pa.float64()),
            ("npl_page", pa.int64()),
            ("npl_snippet", pa.string()),
            ("npl_file_id", pa.string()),
            ("casa_pct", pa.float64()),
            ("casa_page", pa.int64()),
            ("casa_snippet", pa.string()),
            ("casa_file_id", pa.string()),
            ("car_pct", pa.float64()),
            ("car_page", pa.int64()),
            ("car_snippet", pa.string()),
            ("car_file_id", pa.string()),
            ("file_id", pa.string()),
        ]
    )
    return pa.Table.from_pylist(records, schema=schema)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    results = extract_filings_camels_metrics()
    print(f"Extracted {len(results)} metrics records.")
