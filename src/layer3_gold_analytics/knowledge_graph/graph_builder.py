"""Knowledge Graph Builder, TCTD 2024 Threshold Engine & NetworkX Metrics (SPEC_25).

@spec F:/DA2/dac-ta-ky-thuat/SPEC_25_HYBRID_KNOWLEDGE_GRAPH_NEO4J_GDS_SPEC.md
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import networkx as nx
import pandas as pd

from src.layer3_gold_analytics.knowledge_graph.entity_resolver import (
    EntityResolutionResult,
    _clean_text,
    extract_org_from_position,
    is_state_or_regulator,
    normalize_enterprise_name,
    normalize_person_name,
    resolve_entities,
    strip_person_honorifics,
)

STATE_EXEMPT_BANKS: frozenset[str] = frozenset({"BID", "CTG", "VCB", "MBB"})
STRATEGIC_FOREIGN_EXEMPT: Tuple[str, ...] = (
    "sumitomo mitsui",
    "smbc",
    "mufg",
    "mizuho",
    "aia",
    "commonwealth bank",
    "standard chartered",
    "ocbc",
    "uob",
    "united overseas",
    "hanabank",
    "shinhan",
    "kookmin",
    "woori",
    "anz",
    "bnp paribas",
    "austrade",
    "ifc",
)


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any, default: int = 0) -> int:
    f = _safe_float(val)
    return int(f) if f is not None else default


def _edge_hash(src: str, dst: str, etype: str, rel_label: str, bank: str) -> str:
    raw = f"{src}|{dst}|{etype}|{rel_label}|{bank}"
    return "E:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _normalize_board_group(raw_bg: Any) -> str:
    val = _clean_text(raw_bg).upper()
    if val in {"HDQT", "BKS", "BDH", "CBTT"}:
        return val
    if "HĐQT" in val or "HDQT" in val:
        return "HDQT"
    if "KIỂM SOÁT" in val or "BKS" in val:
        return "BKS"
    if "ĐIỀU HÀNH" in val or "GIÁM ĐỐC" in val or "KẾ TOÁN" in val:
        return "BDH"
    return "OTHER" if val else "NONE"


def compute_tctd_2024_compliance(
    ownership_1pct_df: pd.DataFrame,
    resolver: EntityResolutionResult,
) -> pd.DataFrame:
    """Evaluate 1% / 5% / 10% / 15% ceilings under Vietnam Law on Credit Institutions 2024."""
    cols = [
        "symbol",
        "as_of_date",
        "shareholder_node_id",
        "shareholder_name",
        "entity_type",
        "is_state_or_strategic_exempt",
        "pct_direct",
        "pct_related",
        "pct_total_group",
        "threshold_applied",
        "alert_level",
        "source_url",
        "source_name",
    ]
    if ownership_1pct_df is None or ownership_1pct_df.empty:
        return pd.DataFrame(columns=cols)

    records: List[Dict[str, Any]] = []
    for row in ownership_1pct_df.to_dict("records"):
        sym = _clean_text(row.get("symbol")).upper()
        name = _clean_text(row.get("shareholder_name"))
        if not sym or not name:
            continue
        etype = _clean_text(row.get("entity_type")).upper() or "ORGANIZATION"
        if etype == "INDIVIDUAL":
            nid = resolver.resolve_person(sym, name, _clean_text(row.get("shareholder_code")))
        else:
            nid = resolver.resolve_org(name, entity_hint="FUND" if etype == "FUND" else "")

        pct_direct = _safe_float(row.get("pct_direct"))
        pct_related = _safe_float(row.get("pct_related"))
        pct_group = _safe_float(row.get("pct_total_group"))
        if pct_group is None and pct_direct is not None:
            pct_group = pct_direct + (pct_related or 0.0)

        norm_low = normalize_enterprise_name(name)
        is_state = (sym in STATE_EXEMPT_BANKS and (is_state_or_regulator(name) or "viettel" in norm_low or "tập đoàn công nghiệp" in norm_low or "scic" in norm_low))
        is_strategic = any(tok in norm_low for tok in STRATEGIC_FOREIGN_EXEMPT)
        is_exempt = bool(is_state or is_strategic)

        direct_val = pct_direct or 0.0
        group_val = pct_group if pct_group is not None else direct_val

        threshold_applied = "1%"
        alert_level = "OK"

        if etype == "INDIVIDUAL":
            if direct_val > 5.0:
                threshold_applied = "5%"
                alert_level = "BREACH_EXEMPT_STATE" if is_exempt else "BREACH_REVIEW"
            elif group_val > 15.0:
                threshold_applied = "15%"
                alert_level = "BREACH_EXEMPT_STATE" if is_exempt else "BREACH_REVIEW"
            elif direct_val >= 4.5 or group_val >= 13.5:
                threshold_applied = "5%" if direct_val >= 4.5 else "15%"
                alert_level = "WARNING_NEAR_LIMIT"
            elif direct_val >= 1.0 or group_val >= 1.0:
                threshold_applied = "1%"
                alert_level = "DISCLOSURE_1PCT"
        else:
            if group_val > 15.0:
                threshold_applied = "15%"
                alert_level = "BREACH_EXEMPT_STATE" if is_exempt else "BREACH_REVIEW"
            elif direct_val > 10.0:
                threshold_applied = "10%"
                alert_level = "BREACH_EXEMPT_STATE" if is_exempt else "BREACH_REVIEW"
            elif direct_val >= 9.0 or group_val >= 13.5:
                threshold_applied = "10%" if direct_val >= 9.0 else "15%"
                alert_level = "WARNING_NEAR_LIMIT"
            elif direct_val >= 1.0 or group_val >= 1.0:
                threshold_applied = "1%"
                alert_level = "DISCLOSURE_1PCT"

        records.append(
            {
                "symbol": sym,
                "as_of_date": _clean_text(row.get("as_of_date")),
                "shareholder_node_id": nid,
                "shareholder_name": name,
                "entity_type": etype,
                "is_state_or_strategic_exempt": is_exempt,
                "pct_direct": pct_direct,
                "pct_related": pct_related,
                "pct_total_group": pct_group,
                "threshold_applied": threshold_applied,
                "alert_level": alert_level,
                "source_url": _clean_text(row.get("source_url")),
                "source_name": _clean_text(row.get("source_name")),
            }
        )

    df = pd.DataFrame(records, columns=cols)
    if not df.empty:
        df = df.sort_values(["symbol", "pct_total_group", "pct_direct"], ascending=[True, False, False], na_position="last").reset_index(drop=True)
    return df


class GovernanceGraphBuilder:
    """Assembles the 5 canonical Gold Knowledge Graph tables from SPEC_24 curated sources."""

    def __init__(
        self,
        banks: pd.DataFrame,
        insiders: pd.DataFrame,
        related: pd.DataFrame,
        transactions: pd.DataFrame,
        leadership: pd.DataFrame,
        ownership_1pct: pd.DataFrame,
        subsidiaries: pd.DataFrame,
        dim_ownership: Optional[pd.DataFrame] = None,
    ) -> None:
        self.tables: Dict[str, pd.DataFrame] = {
            "banks": banks if banks is not None else pd.DataFrame(),
            "insiders": insiders if insiders is not None else pd.DataFrame(),
            "related": related if related is not None else pd.DataFrame(),
            "transactions": transactions if transactions is not None else pd.DataFrame(),
            "leadership": leadership if leadership is not None else pd.DataFrame(),
            "ownership_1pct": ownership_1pct if ownership_1pct is not None else pd.DataFrame(),
            "subsidiaries": subsidiaries if subsidiaries is not None else pd.DataFrame(),
            "dim_ownership": dim_ownership if dim_ownership is not None else pd.DataFrame(),
        }
        self.resolver: EntityResolutionResult = resolve_entities(self.tables)
        self.now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def build_all(
        self,
    ) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        nodes: Dict[str, Dict[str, Any]] = {}
        edges_agg: Dict[str, Dict[str, Any]] = {}
        years_by_node: Dict[str, Set[int]] = {}
        banks_by_node: Dict[str, Set[str]] = {}
        non_leaf_flags: Set[str] = set()
        leader_flags: Set[str] = set()
        shareholder_1pct_flags: Set[str] = set()

        def _ensure_node(
            node_id: str,
            node_label: str,
            display_name: str,
            normalized_name: str,
            primary_symbol: str,
            board_group: str = "NONE",
            current_position: str = "",
        ) -> Dict[str, Any]:
            rec = nodes.get(node_id)
            if rec is None:
                rec = {
                    "node_id": node_id,
                    "node_label": node_label,
                    "display_name": display_name,
                    "normalized_name": normalized_name,
                    "primary_symbol": primary_symbol,
                    "board_group": board_group,
                    "current_position": current_position,
                    "is_current_leader": False,
                    "is_shareholder_1pct": False,
                    "is_hairball_leaf": False,
                    "tx_count": 0,
                    "tx_net_shares": 0.0,
                    "tx_latest_date": "",
                    "banks_connected_count": 1,
                    "pagerank_score": 0.0,
                    "betweenness_score": 0.0,
                    "leiden_community_id": 0,
                    "scc_component_id": 0,
                    "first_year": 2026,
                    "last_year": 2010,
                    "metrics_engine": "PYTHON_NETWORKX",
                    "id_masked": "",
                    "_built_at": self.now_utc,
                }
                nodes[node_id] = rec
            else:
                if current_position and not rec["current_position"]:
                    rec["current_position"] = current_position
                if rec["board_group"] in ("NONE", "OTHER") and board_group not in ("NONE", "OTHER"):
                    rec["board_group"] = board_group
            return rec

        def _touch_year(nid: str, yr: int) -> None:
            if 2005 <= yr <= 2030:
                years_by_node.setdefault(nid, set()).add(yr)

        def _touch_bank(nid: str, sym: str) -> None:
            if sym and sym != "SECTOR":
                banks_by_node.setdefault(nid, set()).add(sym)

        def _add_edge(
            source_id: str,
            target_id: str,
            edge_type: str,
            bank_symbol: str,
            relationship_label: str,
            shares: Optional[float],
            pct: Optional[float],
            weight: float,
            year: int,
            source_table: str,
            source_url: str = "",
        ) -> None:
            if not source_id or not target_id or source_id == target_id:
                return
            lbl = _clean_text(relationship_label) or edge_type
            eid = _edge_hash(source_id, target_id, edge_type, lbl, bank_symbol)
            ex = edges_agg.get(eid)
            if ex is None:
                edges_agg[eid] = {
                    "edge_id": eid,
                    "source_id": source_id,
                    "target_id": target_id,
                    "edge_type": edge_type,
                    "bank_symbol": bank_symbol,
                    "relationship_label": lbl,
                    "shares_latest": shares,
                    "ownership_pct_latest": pct,
                    "weight": float(weight),
                    "years": {year} if 2005 <= year <= 2030 else set(),
                    "max_year": year,
                    "source_table": source_table,
                    "source_url": (
                        _clean_text(source_url)
                        if _clean_text(source_url).lower().startswith(("http://", "https://"))
                        else ""
                    ),
                }
            else:
                if 2005 <= year <= 2030:
                    ex["years"].add(year)
                if year >= ex["max_year"]:
                    ex["max_year"] = year
                    if shares is not None:
                        ex["shares_latest"] = shares
                    if pct is not None:
                        ex["ownership_pct_latest"] = pct
                    if weight > ex["weight"]:
                        ex["weight"] = float(weight)
                    if source_url:
                        ex["source_url"] = _clean_text(source_url)
            _touch_year(source_id, year)
            _touch_year(target_id, year)
            _touch_bank(source_id, bank_symbol)
            _touch_bank(target_id, bank_symbol)

        # 1. Bank Nodes (27 canonical banks)
        for row in self.tables["banks"].to_dict("records"):
            sym = _clean_text(row.get("ticker")).upper()
            if not sym or sym == "SECTOR":
                continue
            disp = _clean_text(row.get("brand_name")) or _clean_text(row.get("legal_name_vi")) or sym
            nid = f"BANK:{sym}"
            _ensure_node(nid, "BANK", f"{sym} — {disp}", normalize_enterprise_name(disp), sym)
            _touch_bank(nid, sym)
            non_leaf_flags.add(nid)

        # 2. Leadership Directory (Current executive/board anchor)
        for row in self.tables["leadership"].to_dict("records"):
            sym = _clean_text(row.get("symbol")).upper()
            if not sym or sym == "SECTOR":
                continue
            nid = self.resolver.resolve_person(sym, row.get("full_name"), _clean_text(row.get("ceo_code")))
            if not nid:
                continue
            pmeta = self.resolver.person_meta.get(nid, {})
            bg = _normalize_board_group(row.get("board_group"))
            pos = _clean_text(row.get("position"))
            _ensure_node(
                nid,
                "PERSON",
                pmeta.get("display_name") or strip_person_honorifics(row.get("full_name")),
                pmeta.get("normalized_name") or normalize_person_name(row.get("full_name")),
                pmeta.get("primary_symbol") or sym,
                board_group=bg,
                current_position=pos,
            )
            leader_flags.add(nid)
            non_leaf_flags.add(nid)
            _add_edge(nid, f"BANK:{sym}", "INSIDER_OF", sym, pos or "Ban lãnh đạo", None, None, 3.5, 2025, "gold.leadership_directory")

        # 3. Silver Governance Insiders (2010–2026 Appendix I)
        for row in self.tables["insiders"].to_dict("records"):
            sym = _clean_text(row.get("symbol")).upper()
            if not sym or sym == "SECTOR":
                continue
            nid = self.resolver.resolve_person(sym, row.get("full_name"))
            if not nid:
                continue
            yr = _safe_int(row.get("fiscal_year"), 2025)
            pmeta = self.resolver.person_meta.get(nid, {})
            bg = _normalize_board_group(row.get("board_group"))
            pos = _clean_text(row.get("position"))
            _ensure_node(
                nid,
                "PERSON",
                pmeta.get("display_name") or strip_person_honorifics(row.get("full_name")),
                pmeta.get("normalized_name") or normalize_person_name(row.get("full_name")),
                pmeta.get("primary_symbol") or sym,
                board_group=bg,
                current_position=pos,
            )
            if yr >= 2025:
                leader_flags.add(nid)
            non_leaf_flags.add(nid)
            sh = _safe_float(row.get("shares_end"))
            pct = _safe_float(row.get("ownership_pct_end"))
            wt = max(pct or 0.0, 3.0)
            _add_edge(nid, f"BANK:{sym}", "INSIDER_OF", sym, pos or bg, sh, pct, wt, yr, "silver.governance_insiders")

        # 4. Subsidiaries
        for row in self.tables["subsidiaries"].to_dict("records"):
            sym = _clean_text(row.get("symbol")).upper()
            if not sym:
                continue
            oid = self.resolver.resolve_org(row.get("company_name"))
            if not oid or oid == f"BANK:{sym}":
                continue
            ometa = self.resolver.org_meta.get(oid, {})
            _ensure_node(
                oid,
                ometa.get("node_label", "ENTERPRISE"),
                ometa.get("display_name") or _clean_text(row.get("company_name")),
                ometa.get("normalized_name") or normalize_enterprise_name(row.get("company_name")),
                sym,
            )
            non_leaf_flags.add(oid)
            pct = _safe_float(row.get("ownership_pct"))
            rel = _clean_text(row.get("relation_type")) or "Công ty con / liên kết"
            _add_edge(f"BANK:{sym}", oid, "SUBSIDIARY_OF", sym, rel, None, pct, max((pct or 50.0) / 10.0, 3.0), 2025, "gold.dim_subsidiaries")

        # 5. Related Parties (Appendix II: 2010–2026)
        for row in self.tables["related"].to_dict("records"):
            sym = _clean_text(row.get("symbol")).upper()
            if not sym or sym == "SECTOR":
                continue
            yr = _safe_int(row.get("fiscal_year"), 2025)
            in_id = self.resolver.resolve_person(sym, row.get("insider_name"))
            if in_id:
                im = self.resolver.person_meta.get(in_id, {})
                _ensure_node(
                    in_id,
                    "PERSON",
                    im.get("display_name") or strip_person_honorifics(row.get("insider_name")),
                    im.get("normalized_name") or normalize_person_name(row.get("insider_name")),
                    im.get("primary_symbol") or sym,
                )
                non_leaf_flags.add(in_id)
                _touch_bank(in_id, sym)
                _touch_year(in_id, yr)

            etype = _clean_text(row.get("entity_type")).upper()
            rel_txt = _clean_text(row.get("relationship"))
            rel_pos_org = _clean_text(row.get("related_position_org"))
            sh = _safe_float(row.get("shares_end"))
            pct = _safe_float(row.get("ownership_pct_end"))

            if etype == "ENTERPRISE":
                oid = self.resolver.resolve_org(row.get("related_entity_name"))
                if not oid:
                    continue
                om = self.resolver.org_meta.get(oid, {})
                if oid.startswith("BANK:"):
                    non_leaf_flags.add(oid)
                else:
                    _ensure_node(
                        oid,
                        om.get("node_label", "ENTERPRISE"),
                        om.get("display_name") or _clean_text(row.get("related_entity_name")),
                        om.get("normalized_name") or normalize_enterprise_name(row.get("related_entity_name")),
                        sym,
                    )
                    non_leaf_flags.add(oid)
                src = in_id or f"BANK:{sym}"
                wt = max(pct or 0.0, 2.0)
                _add_edge(src, oid, "RELATED_ORG", sym, rel_txt or rel_pos_org or "Tổ chức liên quan", sh, pct, wt, yr, "silver.governance_related_parties")
                if (sh and sh > 0) or (pct and pct > 0):
                    _add_edge(oid, f"BANK:{sym}", "HOLDS_SHARES", sym, "Sở hữu cổ phần", sh, pct, max(pct or 0.5, 1.0), yr, "silver.governance_related_parties")
            else:
                rid = self.resolver.resolve_person(sym, row.get("related_entity_name"))
                if not rid:
                    continue
                rm = self.resolver.person_meta.get(rid, {})
                _ensure_node(
                    rid,
                    "PERSON",
                    rm.get("display_name") or strip_person_honorifics(row.get("related_entity_name")),
                    rm.get("normalized_name") or normalize_person_name(row.get("related_entity_name")),
                    rm.get("primary_symbol") or sym,
                    current_position=rel_pos_org,
                )
                has_shares = (sh is not None and sh > 0) or (pct is not None and pct > 0)
                org_from_pos = extract_org_from_position(rel_pos_org)
                if has_shares:
                    non_leaf_flags.add(rid)
                    _add_edge(rid, f"BANK:{sym}", "HOLDS_SHARES", sym, "Người liên quan nắm giữ CP", sh, pct, max(pct or 0.5, 1.0), yr, "silver.governance_related_parties")
                if org_from_pos:
                    non_leaf_flags.add(rid)
                    oid_pos = self.resolver.resolve_org(org_from_pos)
                    if oid_pos:
                        om = self.resolver.org_meta.get(oid_pos, {})
                        _ensure_node(
                            oid_pos,
                            om.get("node_label", "ENTERPRISE"),
                            om.get("display_name") or org_from_pos,
                            om.get("normalized_name") or normalize_enterprise_name(org_from_pos),
                            sym,
                        )
                        non_leaf_flags.add(oid_pos)
                        _add_edge(rid, oid_pos, "RELATED_ORG", sym, rel_pos_org or "Chức vụ liên quan", None, None, 2.0, yr, "silver.governance_related_parties")

                if in_id and rid != in_id:
                    _add_edge(in_id, rid, "RELATED_FAMILY", sym, rel_txt or "Người có liên quan", sh, pct, 1.0, yr, "silver.governance_related_parties")

        # 6. >= 1% Ownership Disclosures & TCTD Compliance
        comp_df = compute_tctd_2024_compliance(self.tables["ownership_1pct"], self.resolver)
        if not comp_df.empty:
            for row in comp_df.to_dict("records"):
                sym = row["symbol"]
                nid = row["shareholder_node_id"]
                if not nid:
                    continue
                as_of = _clean_text(row.get("as_of_date"))
                yr = _safe_int(as_of[:4], 2025) if len(as_of) >= 4 else 2025
                if row["entity_type"] == "INDIVIDUAL":
                    pm = self.resolver.person_meta.get(nid, {})
                    _ensure_node(
                        nid,
                        "PERSON",
                        pm.get("display_name") or strip_person_honorifics(row["shareholder_name"]),
                        pm.get("normalized_name") or normalize_person_name(row["shareholder_name"]),
                        pm.get("primary_symbol") or sym,
                    )
                else:
                    om = self.resolver.org_meta.get(nid, {})
                    _ensure_node(
                        nid,
                        om.get("node_label", "ENTERPRISE"),
                        om.get("display_name") or row["shareholder_name"],
                        om.get("normalized_name") or normalize_enterprise_name(row["shareholder_name"]),
                        sym,
                    )
                shareholder_1pct_flags.add(nid)
                non_leaf_flags.add(nid)
                pct = row.get("pct_direct") if row.get("pct_direct") is not None else row.get("pct_total_group")
                _add_edge(
                    nid,
                    f"BANK:{sym}",
                    "OWNS_1PCT",
                    sym,
                    f"Cổ đông >=1% ({row['alert_level']})",
                    None,
                    _safe_float(pct),
                    max(_safe_float(pct) or 1.0, 1.0),
                    yr,
                    "gold.ownership_1pct_disclosures",
                    source_url=row.get("source_url", ""),
                )

        # 7. Transaction Overlay (4,060 real insider transactions)
        tx_by_node: Dict[str, Dict[str, Any]] = {}
        bank_tx_counts: Dict[str, int] = {}
        for row in self.tables["transactions"].to_dict("records"):
            sym = _clean_text(row.get("symbol")).upper()
            if not sym or sym == "SECTOR":
                continue
            bank_tx_counts[sym] = bank_tx_counts.get(sym, 0) + 1
            nid = self.resolver.resolve_person(sym, row.get("trader_name"))
            if not nid:
                continue
            pm = self.resolver.person_meta.get(nid, {})
            _ensure_node(
                nid,
                "PERSON",
                pm.get("display_name") or strip_person_honorifics(row.get("trader_name")),
                pm.get("normalized_name") or normalize_person_name(row.get("trader_name")),
                pm.get("primary_symbol") or sym,
            )
            non_leaf_flags.add(nid)
            yr = _safe_int(row.get("fiscal_year"), 2025)
            _touch_year(nid, yr)
            _touch_bank(nid, sym)
            sb = _safe_float(row.get("shares_before")) or 0.0
            sa = _safe_float(row.get("shares_after")) or 0.0
            net = sa - sb if (row.get("shares_before") is not None and row.get("shares_after") is not None) else 0.0
            dt = _clean_text(row.get("transaction_date"))
            agg = tx_by_node.setdefault(nid, {"cnt": 0, "net": 0.0, "latest": ""})
            agg["cnt"] += 1
            agg["net"] += net
            if dt > agg["latest"]:
                agg["latest"] = dt
            _add_edge(
                nid,
                f"BANK:{sym}",
                "TRANSACTED_IN",
                sym,
                _clean_text(row.get("reason")) or "Giao dịch nội bộ",
                sa if sa > 0 else None,
                _safe_float(row.get("ownership_pct_after")),
                1.5,
                yr,
                "silver.governance_transactions",
            )

        # 8. Finalize Node attributes (anti-hairball flag, banks_connected_count, year span, tx overlay)
        for nid, rec in nodes.items():
            rec["is_current_leader"] = nid in leader_flags
            rec["is_shareholder_1pct"] = nid in shareholder_1pct_flags
            bset = banks_by_node.get(nid, set())
            rec["banks_connected_count"] = max(1, len(bset))
            if len(bset) > 1 and rec["node_label"] != "BANK":
                rec["primary_symbol"] = "MULTI"
            elif len(bset) == 1 and rec["node_label"] != "BANK":
                rec["primary_symbol"] = next(iter(bset))

            yset = years_by_node.get(nid, set())
            if yset:
                rec["first_year"] = min(yset)
                rec["last_year"] = max(yset)
            else:
                rec["first_year"] = 2025
                rec["last_year"] = 2025

            txa = tx_by_node.get(nid)
            if txa:
                rec["tx_count"] = int(txa["cnt"])
                rec["tx_net_shares"] = round(float(txa["net"]), 2)
                rec["tx_latest_date"] = txa["latest"]

            is_pure_family = (
                rec["node_label"] == "PERSON"
                and not rec["is_current_leader"]
                and not rec["is_shareholder_1pct"]
                and rec["tx_count"] == 0
                and nid not in non_leaf_flags
                and len(bset) <= 1
            )
            rec["is_hairball_leaf"] = bool(is_pure_family)

        nodes_df = pd.DataFrame(list(nodes.values()))
        edges_rows: List[Dict[str, Any]] = []
        for ex in edges_agg.values():
            yrs = sorted(ex["years"]) if ex["years"] else [2025]
            edges_rows.append(
                {
                    "edge_id": ex["edge_id"],
                    "source_id": ex["source_id"],
                    "target_id": ex["target_id"],
                    "edge_type": ex["edge_type"],
                    "bank_symbol": ex["bank_symbol"],
                    "relationship_label": ex["relationship_label"],
                    "shares_latest": ex["shares_latest"],
                    "ownership_pct_latest": ex["ownership_pct_latest"],
                    "weight": ex["weight"],
                    "valid_from_year": yrs[0],
                    "valid_to_year": yrs[-1],
                    "years_json": json.dumps(yrs),
                    "source_table": ex["source_table"],
                    "source_url": ex["source_url"],
                }
            )
        edges_df = pd.DataFrame(edges_rows)

        pct_sum_by_node: Dict[str, float] = {}
        for ex in edges_rows:
            if ex["edge_type"] in ("OWNS_1PCT", "HOLDS_SHARES") and ex["ownership_pct_latest"] is not None:
                pct_sum_by_node[ex["source_id"]] = pct_sum_by_node.get(ex["source_id"], 0.0) + float(ex["ownership_pct_latest"])

        # 9. Cross-Bank Bridge table (initial before GDS metrics)
        cross_rows: List[Dict[str, Any]] = []
        for nid, rec in nodes.items():
            if rec["node_label"] == "BANK":
                continue
            bset = sorted(banks_by_node.get(nid, set()))
            if len(bset) < 2:
                continue
            btype = (
                "FUND_MULTI_BANK"
                if rec["node_label"] == "FUND"
                else (
                    "PERSON_CONFIRMED_BRIDGE"
                    if rec["node_label"] == "PERSON"
                    else "INSTITUTION_MULTI_BANK"
                )
            )
            pct_sum = pct_sum_by_node.get(nid, 0.0)
            cross_rows.append(
                {
                    "entity_node_id": nid,
                    "display_name": rec["display_name"],
                    "node_label": rec["node_label"],
                    "bridge_type": btype,
                    "banks_count": len(bset),
                    "banks_json": json.dumps(bset),
                    "total_reported_pct_sum": round(pct_sum, 4),
                    "scc_component_id": 0,
                    "is_cycle": False,
                    "cycle_path_json": "[]",
                    "betweenness_score": 0.0,
                    "confidence_tier": self.resolver.person_confidence_by_id.get(nid, "HIGH_CODE_OR_ORG"),
                }
            )
        cross_df = pd.DataFrame(
            cross_rows,
            columns=[
                "entity_node_id", "display_name", "node_label", "bridge_type",
                "banks_count", "banks_json", "total_reported_pct_sum",
                "scc_component_id", "is_cycle", "cycle_path_json",
                "betweenness_score", "confidence_tier",
            ],
        )

        # 10. Per-bank summary table (ALL aggregate per bank)
        bank_syms = sorted(
            {_clean_text(r.get("ticker")).upper() for r in self.tables["banks"].to_dict("records") if _clean_text(r.get("ticker")).upper() not in ("", "SECTOR")}
        )
        bm_rows: List[Dict[str, Any]] = []
        for sym in bank_syms:
            sub_e = edges_df[edges_df["bank_symbol"] == sym] if not edges_df.empty else pd.DataFrame()
            sub_node_ids = set(sub_e["source_id"]).union(set(sub_e["target_id"])) if not sub_e.empty else {f"BANK:{sym}"}
            sub_nodes = nodes_df[nodes_df["node_id"].isin(sub_node_ids)] if not nodes_df.empty else pd.DataFrame()
            hidden_cnt = int(sub_nodes["is_hairball_leaf"].sum()) if not sub_nodes.empty else 0
            total_cnt = len(sub_nodes)
            comp_alerts = (
                int(comp_df[(comp_df["symbol"] == sym) & (comp_df["alert_level"].isin(["WARNING_NEAR_LIMIT", "BREACH_REVIEW"]))].shape[0])
                if not comp_df.empty
                else 0
            )
            bm_rows.append(
                {
                    "symbol": sym,
                    "fiscal_year": "ALL",
                    "total_nodes": total_cnt,
                    "core_nodes": total_cnt - hidden_cnt,
                    "hidden_family_nodes": hidden_cnt,
                    "total_edges": len(sub_e),
                    "insiders_count": int(sub_nodes["is_current_leader"].sum()) if not sub_nodes.empty else 0,
                    "shareholders_1pct_count": int(sub_nodes["is_shareholder_1pct"].sum()) if not sub_nodes.empty else 0,
                    "subsidiaries_count": int((sub_e["edge_type"] == "SUBSIDIARY_OF").sum()) if not sub_e.empty else 0,
                    "cross_bank_bridges_count": int((sub_nodes["banks_connected_count"] >= 2).sum()) if not sub_nodes.empty else 0,
                    "top_community_id": 0,
                    "max_pagerank_node_id": f"BANK:{sym}",
                    "max_pagerank_name": sym,
                    "tctd_alert_count": comp_alerts,
                    "insider_tx_count": bank_tx_counts.get(sym, 0),
                    "metrics_engine": "PYTHON_NETWORKX",
                }
            )
        bank_metrics_df = pd.DataFrame(bm_rows)
        return nodes_df, edges_df, bank_metrics_df, cross_df, comp_df


def compute_fallback_networkx_metrics(
    nodes_df: pd.DataFrame,
    edges_df: pd.DataFrame,
    bank_metrics_df: pd.DataFrame,
    cross_df: pd.DataFrame,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compute PageRank, Betweenness, Louvain Communities and SCC cycles purely in Python."""
    if nodes_df is None or nodes_df.empty:
        return nodes_df, bank_metrics_df, cross_df

    nodes_out = nodes_df.copy()
    bm_out = bank_metrics_df.copy()
    cross_out = cross_df.copy()

    g_undir = nx.Graph()
    g_dir = nx.DiGraph()
    for nid in nodes_out["node_id"]:
        g_undir.add_node(nid)
        g_dir.add_node(nid)

    if edges_df is not None and not edges_df.empty:
        for e in edges_df.to_dict("records"):
            s, t = e["source_id"], e["target_id"]
            w = float(e.get("weight") or 1.0)
            if g_undir.has_edge(s, t):
                g_undir[s][t]["weight"] = max(g_undir[s][t]["weight"], w)
            else:
                g_undir.add_edge(s, t, weight=w)
            if not g_dir.has_edge(s, t):
                g_dir.add_edge(s, t, weight=w)

    if g_undir.number_of_edges() > 0:
        try:
            pr = nx.pagerank(g_undir, alpha=0.85, max_iter=200, tol=1e-4, weight="weight")
        except nx.PowerIterationFailedConvergence:
            pr = nx.pagerank(g_undir, alpha=0.85, max_iter=500, tol=1e-2, weight="weight")
    else:
        pr = {n: 1.0 / len(nodes_out) for n in nodes_out["node_id"]}
    n_count = g_undir.number_of_nodes()
    k_sample = None if n_count <= 400 else min(64, n_count)
    bw = nx.betweenness_centrality(g_undir, k=k_sample, seed=42)

    comm_map: Dict[str, int] = {}
    if g_undir.number_of_edges() > 0:
        comms = nx.community.louvain_communities(g_undir, weight="weight", seed=42)
        for cid, members in enumerate(comms, start=1):
            for m in members:
                comm_map[m] = cid

    scc_map: Dict[str, int] = {}
    cycle_nodes: Set[str] = set()
    cycle_paths: Dict[str, List[str]] = {}
    for sid, comp in enumerate(nx.strongly_connected_components(g_dir), start=1):
        for m in comp:
            scc_map[m] = sid
        if len(comp) >= 2:
            sub_comp = [m for m in comp if not str(m).startswith("REGULATOR:")]
            if len(sub_comp) >= 2:
                for m in sub_comp:
                    cycle_nodes.add(m)
                    cycle_paths[m] = sorted(sub_comp)[:6]

    nodes_out["pagerank_score"] = nodes_out["node_id"].map(lambda x: round(float(pr.get(x, 0.0)), 8))
    nodes_out["betweenness_score"] = nodes_out["node_id"].map(lambda x: round(float(bw.get(x, 0.0)), 8))
    nodes_out["leiden_community_id"] = nodes_out["node_id"].map(lambda x: int(comm_map.get(x, 0)))
    nodes_out["scc_component_id"] = nodes_out["node_id"].map(lambda x: int(scc_map.get(x, 0)))
    nodes_out["metrics_engine"] = "PYTHON_NETWORKX"

    node_pr = dict(zip(nodes_out["node_id"], nodes_out["pagerank_score"]))
    node_name = dict(zip(nodes_out["node_id"], nodes_out["display_name"]))
    node_comm = dict(zip(nodes_out["node_id"], nodes_out["leiden_community_id"]))

    if not bm_out.empty and edges_df is not None and not edges_df.empty:
        for idx, row in bm_out.iterrows():
            sym = row["symbol"]
            sub_e = edges_df[edges_df["bank_symbol"] == sym]
            nids = set(sub_e["source_id"]).union(set(sub_e["target_id"]))
            if nids:
                best_nid = max(nids, key=lambda x: node_pr.get(x, 0.0))
                bm_out.at[idx, "max_pagerank_node_id"] = best_nid
                bm_out.at[idx, "max_pagerank_name"] = node_name.get(best_nid, sym)
                bm_out.at[idx, "top_community_id"] = node_comm.get(f"BANK:{sym}", 0)
            bm_out.at[idx, "metrics_engine"] = "PYTHON_NETWORKX"

    if not cross_out.empty:
        cross_out["betweenness_score"] = cross_out["entity_node_id"].map(lambda x: round(float(bw.get(x, 0.0)), 8))
        cross_out["scc_component_id"] = cross_out["entity_node_id"].map(lambda x: int(scc_map.get(x, 0)))
        cross_out["is_cycle"] = cross_out["entity_node_id"].map(lambda x: x in cycle_nodes)
        cross_out["cycle_path_json"] = cross_out["entity_node_id"].map(lambda x: json.dumps(cycle_paths.get(x, [])))
        cross_out = cross_out.sort_values(["banks_count", "betweenness_score"], ascending=[False, False]).reset_index(drop=True)

    return nodes_out, bm_out, cross_out
