"""Deterministic Entity Resolution & Anti-False-Bridge Resolver (SPEC_25).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

_PERSON_PREFIX_RE = re.compile(
    r"^(?:ông|bà|anh|chị|em|cô|chú|bác|mr\.?|ms\.?|mrs\.?|dr\.?|gs\.?|pgs\.?|ts\.?|ths\.?)\s+",
    re.I,
)
_CORP_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcông\s+ty\s+trách\s+nhiệm\s+hữu\s+hạn\s+một\s+thành\s+viên\b", re.I), "cty tnhh mtv"),
    (re.compile(r"\bcông\s+ty\s+tnhh\s+một\s+thành\s+viên\b", re.I), "cty tnhh mtv"),
    (re.compile(r"\btnhh\s+mtv\b", re.I), "cty tnhh mtv"),
    (re.compile(r"\bcông\s+ty\s+trách\s+nhiệm\s+hữu\s+hạn\b", re.I), "cty tnhh"),
    (re.compile(r"\bcông\s+ty\s+tnhh\b", re.I), "cty tnhh"),
    (re.compile(r"\bcông\s+ty\s+cổ\s+phần\b", re.I), "ctcp"),
    (re.compile(r"\bngân\s+hàng\s+thương\s+mại\s+cổ\s+phần\b", re.I), "nhtmcp"),
    (re.compile(r"\bngân\s+hàng\s+tmcp\b", re.I), "nhtmcp"),
    (re.compile(r"\btổng\s+công\s+ty\s+cổ\s+phần\b", re.I), "tổng ctcp"),
    (re.compile(r"\btổng\s+ctcp\b", re.I), "tổng ctcp"),
)

_FUND_KEYWORDS: Tuple[str, ...] = (
    "fund",
    "quỹ đầu tư",
    "quỹ mở",
    "quỹ thành viên",
    "etf",
    "investments limited",
    "investment trust",
    "dragon capital",
    "pyn elite",
    "baillie gifford",
)

_STATE_REGULATOR_KEYWORDS: Tuple[str, ...] = (
    "ngân hàng nhà nước",
    "state bank of vietnam",
    "sbv",
    "scic",
    "tổng công ty đầu tư và kinh doanh vốn nhà nước",
    "tổng cty đầu tư và kinh doanh vốn nhà nước",
    "ủy ban chứng khoán",
    "ubcknn",
    "văn phòng thành ủy",
    "bộ tài chính",
    "kho bạc nhà nước",
    "bảo hiểm xã hội",
)

_GENERIC_PUBLIC_ORGS: frozenset[str] = frozenset({
    "REGULATOR:SBV",
    "REGULATOR:SCIC",
    "hiệp hội ngân hàng",
    "liên đoàn bóng đá",
    "vff",
    "công đoàn",
    "hội chữ thập đỏ",
})


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and math.isnan(val):
        return ""
    s = str(val).strip()
    return " ".join(s.split()) if s else ""


@lru_cache(maxsize=65536)
def _strip_person_honorifics_str(text: str) -> str:
    for _ in range(3):
        updated = _PERSON_PREFIX_RE.sub("", text).strip()
        if updated == text:
            break
        text = updated
    return text


def strip_person_honorifics(raw: Any) -> str:
    text = _clean_text(raw)
    return _strip_person_honorifics_str(text) if text else ""


@lru_cache(maxsize=65536)
def _normalize_person_name_str(text: str) -> str:
    stripped = _strip_person_honorifics_str(text).lower()
    stripped = re.sub(r"\([^)]*\)", " ", stripped)
    stripped = re.sub(r"[,\.;:\"'`]+", " ", stripped)
    return " ".join(stripped.split())


def normalize_person_name(raw: Any) -> str:
    text = _clean_text(raw)
    return _normalize_person_name_str(text) if text else ""


@lru_cache(maxsize=65536)
def _normalize_enterprise_name_str(text: str) -> str:
    low = text.lower()
    for pat, repl in _CORP_PATTERNS:
        low = pat.sub(repl, low)
    low = re.sub(r"[,\.;:\"'`]+", " ", low)
    return " ".join(low.split())


def normalize_enterprise_name(raw: Any) -> str:
    text = _clean_text(raw)
    return _normalize_enterprise_name_str(text) if text else ""


def is_state_or_regulator(raw_name: Any) -> bool:
    norm = normalize_enterprise_name(raw_name)
    if not norm:
        return False
    if "công đoàn" in norm or "chi đoàn" in norm or "bệnh viện" in norm:
        return False
    return any(kw in norm for kw in _STATE_REGULATOR_KEYWORDS)


@lru_cache(maxsize=65536)
def _extract_org_from_position_str(text: str) -> str:
    m = re.search(r"\b(?:tại|ở|của)\s+(.+)$", text, flags=re.I)
    if m:
        candidate = m.group(1).strip(" .;-")
        if len(candidate) >= 4:
            return candidate
    low = text.lower()
    if any(tok in low for tok in ("ctcp", "công ty", "tập đoàn", "ngân hàng", "tổng ", "tnhh", "quỹ", "fund", "corp", "ltd", "bank")):
        return text
    return ""


def extract_org_from_position(raw_pos: Any) -> str:
    """Extract referenced organization name from strings like 'Giám đốc tại CTCP Alpha Tech'."""
    text = _clean_text(raw_pos)
    return _extract_org_from_position_str(text) if text else ""


def _short_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _canonical_org_spec(raw_name: Any, entity_hint: str = "") -> Tuple[str, str, str]:
    """Return (node_id, node_label, display_name) for canonicalized organizations/funds/regulators."""
    display = _clean_text(raw_name)
    norm = normalize_enterprise_name(display)
    if not norm:
        return "", "ENTERPRISE", ""

    if ("ngân hàng nhà nước" in norm or re.search(r"\bsbv\b", norm)) and not any(
        bad in norm for bad in ("công đoàn", "chi đoàn", "học viện", "thời báo", "tạp chí")
    ):
        return "REGULATOR:SBV", "REGULATOR", "Ngân hàng Nhà nước Việt Nam (SBV)"

    if "tổng công ty đầu tư và kinh doanh vốn nhà nước" in norm or "tổng cty đầu tư và kinh doanh vốn nhà nước" in norm or re.search(r"\bscic\b", norm):
        return "REGULATOR:SCIC", "REGULATOR", "Tổng Công ty Đầu tư và Kinh doanh Vốn Nhà nước (SCIC)"

    if "sumitomo mitsui banking" in norm or re.search(r"\bsmbc\b", norm):
        return "ORG:SMBC_GLOBAL", "ENTERPRISE", "Sumitomo Mitsui Banking Corporation (SMBC)"

    if "pyn elite fund" in norm:
        return "FUND:PYN_ELITE", "FUND", "PYN Elite Fund (Non-Ucits)"

    if "vietnam enterprise investments" in norm or re.search(r"\bveil\b", norm):
        return "FUND:VEIL_DRAGON_CAPITAL", "FUND", "Vietnam Enterprise Investments Limited (VEIL)"

    if is_state_or_regulator(display):
        return f"REGULATOR:{_short_hash(norm)}", "REGULATOR", display

    if any(fk in norm for fk in _FUND_KEYWORDS) and not norm.startswith(("ctcp ", "cty tnhh ")):
        return f"FUND:{_short_hash(norm)}", "FUND", display

    if entity_hint.upper() == "FUND":
        return f"FUND:{_short_hash(norm)}", "FUND", display

    return f"ORG:{_short_hash(norm)}", "ENTERPRISE", display


@dataclass
class EntityResolutionResult:
    """Resolved deterministic entity lookup maps across all 27 banks."""

    person_id_by_bank_name: Dict[Tuple[str, str], str] = field(default_factory=dict)
    person_id_by_code: Dict[str, str] = field(default_factory=dict)
    person_meta: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    org_id_by_norm: Dict[str, str] = field(default_factory=dict)
    org_meta: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    person_confidence_by_id: Dict[str, str] = field(default_factory=dict)

    def resolve_org(self, raw_name: Any, entity_hint: str = "") -> str:
        norm = normalize_enterprise_name(raw_name)
        if not norm:
            return ""
        if norm in self.org_id_by_norm:
            return self.org_id_by_norm[norm]
        nid, label, disp = _canonical_org_spec(raw_name, entity_hint=entity_hint)
        if nid:
            self.org_id_by_norm[norm] = nid
            self.org_meta.setdefault(
                nid,
                {"node_id": nid, "node_label": label, "display_name": disp, "normalized_name": norm},
            )
        return nid

    def resolve_person(self, symbol: str, raw_name: Any, code: str = "") -> str:
        clean_code = _clean_text(code)
        if clean_code and clean_code in self.person_id_by_code:
            return self.person_id_by_code[clean_code]
        norm = normalize_person_name(raw_name)
        sym = _clean_text(symbol).upper()
        if not norm:
            return ""
        if (sym, norm) in self.person_id_by_bank_name:
            return self.person_id_by_bank_name[(sym, norm)]
        nid = f"PERSON:{sym}:{_short_hash(f'{sym}|{norm}')}"
        self.person_id_by_bank_name[(sym, norm)] = nid
        self.person_meta.setdefault(
            nid,
            {
                "node_id": nid,
                "node_label": "PERSON",
                "display_name": strip_person_honorifics(raw_name) or _clean_text(raw_name),
                "normalized_name": norm,
                "primary_symbol": sym,
                "banks": {sym} if sym else set(),
            },
        )
        return nid


def _valid_year(val: Any) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    try:
        yr = int(float(val))
        return yr if 1920 <= yr <= 2020 else None
    except (TypeError, ValueError):
        return None


def resolve_entities(tables: Dict[str, pd.DataFrame]) -> EntityResolutionResult:
    """Resolve organization aliases globally and person entities strictly with corroborating evidence."""
    result = EntityResolutionResult()

    banks_df = tables.get("banks", pd.DataFrame())
    known_bank_aliases: Dict[str, str] = {}
    if not banks_df.empty and "ticker" in banks_df.columns:
        for row in banks_df.to_dict("records"):
            tk = _clean_text(row.get("ticker")).upper()
            if not tk or tk == "SECTOR":
                continue
            for col in ("brand_name", "legal_name_vi"):
                bn = normalize_enterprise_name(row.get(col))
                if bn:
                    known_bank_aliases[bn] = f"BANK:{tk}"

    def _register_org(raw_name: Any, hint: str = "") -> str:
        norm = normalize_enterprise_name(raw_name)
        if not norm:
            return ""
        if norm in known_bank_aliases:
            nid = known_bank_aliases[norm]
            result.org_id_by_norm[norm] = nid
            return nid
        return result.resolve_org(raw_name, entity_hint=hint)

    # 1. Pre-register all organizations / subsidiaries / 1pct institutions globally
    related_df = tables.get("related", pd.DataFrame())
    related_records = related_df.to_dict("records") if not related_df.empty else []
    for r in related_records:
        etype = _clean_text(r.get("entity_type")).upper()
        if etype == "ENTERPRISE":
            _register_org(r.get("related_entity_name"))
        else:
            org_from_pos = extract_org_from_position(r.get("related_position_org"))
            if org_from_pos:
                _register_org(org_from_pos)

    ownership_1pct_df = tables.get("ownership_1pct", pd.DataFrame())
    ownership_records = ownership_1pct_df.to_dict("records") if not ownership_1pct_df.empty else []
    for r in ownership_records:
        etype = _clean_text(r.get("entity_type")).upper()
        if etype != "INDIVIDUAL":
            _register_org(r.get("shareholder_name"), hint="FUND" if etype == "FUND" else "")

    sub_df = tables.get("subsidiaries", pd.DataFrame())
    if not sub_df.empty:
        for r in sub_df.to_dict("records"):
            _register_org(r.get("company_name"))

    # 2. Collect bank-scoped person profiles + corroborating evidence (code, birth_year, shared non-generic ORG)
    pair_evidence: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def _ensure_pair(sym: str, norm_name: str, disp: str) -> Dict[str, Any]:
        return pair_evidence.setdefault(
            (sym, norm_name),
            {
                "symbol": sym,
                "norm_name": norm_name,
                "display_name": disp,
                "codes": set(),
                "birth_years": set(),
                "orgs": set(),
                "is_1pct": False,
                "is_leader": False,
            },
        )

    insiders_df = tables.get("insiders", pd.DataFrame())
    if not insiders_df.empty:
        for r in insiders_df.to_dict("records"):
            sym = _clean_text(r.get("symbol")).upper()
            norm = normalize_person_name(r.get("full_name"))
            if not sym or not norm:
                continue
            ev = _ensure_pair(sym, norm, strip_person_honorifics(r.get("full_name")))
            ev["is_leader"] = True
            by = _valid_year(r.get("birth_year"))
            if by is not None:
                ev["birth_years"].add(by)

    leadership_df = tables.get("leadership", pd.DataFrame())
    if not leadership_df.empty:
        for r in leadership_df.to_dict("records"):
            sym = _clean_text(r.get("symbol")).upper()
            norm = normalize_person_name(r.get("full_name"))
            if not sym or not norm:
                continue
            ev = _ensure_pair(sym, norm, strip_person_honorifics(r.get("full_name")))
            ev["is_leader"] = True
            code = _clean_text(r.get("ceo_code"))
            if code:
                ev["codes"].add(code)

    for r in ownership_records:
        if _clean_text(r.get("entity_type")).upper() != "INDIVIDUAL":
            continue
        sym = _clean_text(r.get("symbol")).upper()
        norm = normalize_person_name(r.get("shareholder_name"))
        if not sym or not norm:
            continue
        ev = _ensure_pair(sym, norm, strip_person_honorifics(r.get("shareholder_name")))
        ev["is_1pct"] = True
        code = _clean_text(r.get("shareholder_code"))
        if code:
            ev["codes"].add(code)

    for r in related_records:
        sym = _clean_text(r.get("symbol")).upper()
        if not sym:
            continue
        in_norm = normalize_person_name(r.get("insider_name"))
        etype = _clean_text(r.get("entity_type")).upper()
        if in_norm and etype == "ENTERPRISE":
            oid = _register_org(r.get("related_entity_name"))
            if oid and oid not in _GENERIC_PUBLIC_ORGS and not oid.startswith("REGULATOR:") and not oid.startswith("BANK:"):
                ev = _ensure_pair(sym, in_norm, strip_person_honorifics(r.get("insider_name")))
                ev["orgs"].add(oid)
        elif etype == "PERSON":
            rel_norm = normalize_person_name(r.get("related_entity_name"))
            if rel_norm:
                ev_rel = _ensure_pair(sym, rel_norm, strip_person_honorifics(r.get("related_entity_name")))
                org_pos = extract_org_from_position(r.get("related_position_org"))
                if org_pos:
                    oid = _register_org(org_pos)
                    if oid and oid not in _GENERIC_PUBLIC_ORGS and not oid.startswith("REGULATOR:") and not oid.startswith("BANK:"):
                        ev_rel["orgs"].add(oid)

    # 3. Union-Find ONLY across pairs that share E1 (CafeF code), E2 (name + birth_year + org/1pct), or E3 (name + shared non-generic ORG)
    keys = sorted(pair_evidence.keys())
    parent: Dict[Tuple[str, str], Tuple[str, str]] = {k: k for k in keys}
    merge_conf: Dict[Tuple[str, str], str] = {}

    def _find(x: Tuple[str, str]) -> Tuple[str, str]:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: Tuple[str, str], b: Tuple[str, str], conf: str) -> None:
        ra, rb = _find(a), _find(b)
        if ra == rb:
            return
        if ra > rb:
            ra, rb = rb, ra
        parent[rb] = ra
        merge_conf[ra] = conf

    # E1: Exact shared CafeF code
    by_code: Dict[str, List[Tuple[str, str]]] = {}
    by_name: Dict[str, List[Tuple[str, str]]] = {}
    for k in keys:
        ev = pair_evidence[k]
        for cd in ev["codes"]:
            by_code.setdefault(cd, []).append(k)
        by_name.setdefault(k[1], []).append(k)

    for cd, members in by_code.items():
        if len(members) > 1:
            base = members[0]
            for other in members[1:]:
                _union(base, other, "HIGH_CODE_OR_ORG")

    # E2 & E3: Compare only same normalized_name entries across banks with corroborating evidence
    for _, members in by_name.items():
        if len(members) < 2:
            continue
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                ka, kb = members[i], members[j]
                ea, eb = pair_evidence[ka], pair_evidence[kb]
                if ea["symbol"] == eb["symbol"]:
                    _union(ka, kb, "HIGH_CODE_OR_ORG")
                    continue
                shared_orgs = ea["orgs"] & eb["orgs"]
                if shared_orgs:
                    _union(ka, kb, "HIGH_CODE_OR_ORG")
                    continue
                shared_years = ea["birth_years"] & eb["birth_years"]
                if shared_years and (shared_orgs or ea["is_1pct"] or eb["is_1pct"] or (ea["is_leader"] and eb["is_leader"])):
                    # Require E2: matching birth_year AND either org/1pct corroboration (wait: Spec says leader+birth_year+org or >=1pct)
                    if shared_orgs or ea["is_1pct"] or eb["is_1pct"]:
                        _union(ka, kb, "MEDIUM_DOB_MATCH")

    # Materialize canonical PERSON IDs per connected component
    groups: Dict[Tuple[str, str], List[Tuple[str, str]]] = {}
    for k in keys:
        groups.setdefault(_find(k), []).append(k)

    for root, members in groups.items():
        banks_set = sorted({pair_evidence[m]["symbol"] for m in members})
        all_codes = sorted({c for m in members for c in pair_evidence[m]["codes"]})
        norm_name = pair_evidence[root]["norm_name"]
        disp = pair_evidence[root]["display_name"]
        if len(banks_set) > 1:
            nid = (
                f"PERSON:CODE_{all_codes[0]}"
                if all_codes
                else f"PERSON:MULTI:{_short_hash(f'{norm_name}|{banks_set}')}"
            )
            primary_sym = "MULTI"
        else:
            sym = banks_set[0]
            nid = f"PERSON:{sym}:{_short_hash(f'{sym}|{norm_name}')}"
            primary_sym = sym

        conf = merge_conf.get(root, "HIGH_CODE_OR_ORG")
        result.person_meta[nid] = {
            "node_id": nid,
            "node_label": "PERSON",
            "display_name": disp,
            "normalized_name": norm_name,
            "primary_symbol": primary_sym,
            "banks": set(banks_set),
        }
        result.person_confidence_by_id[nid] = conf
        for m in members:
            result.person_id_by_bank_name[m] = nid
            for cd in pair_evidence[m]["codes"]:
                result.person_id_by_code[cd] = nid

    return result
