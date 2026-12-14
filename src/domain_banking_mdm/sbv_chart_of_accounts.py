"""SBV Chart of Accounts (COA) & Financial Item Alias Registry for Vietnamese Banks.

Standardizes all financial statement line items according to State Bank of Vietnam (SBV)
Circular 49/2014/TT-NHNN & Circular 27/2021/TT-NHNN.
Also resolves the 6 legacy `CDTS`/`KQKD` items into canonical `BS_*` and `IS_*` codes.
"""

import re
from typing import Any, Dict, List, Tuple
import duckdb

# Explicit mapping for the 6 legacy CDTS / KQKD items to unify into canonical BS/IS items
LEGACY_ITEM_CODE_MAPPING: Dict[Tuple[str, str], str] = {
    ("CDTS", "ASSETS_TOTAL"): "BS_21c590d125",       # TỔNG TÀI SẢN CÓ
    ("CDTS", "CHARTER_CAPITAL"): "BS_7952e6e5cc",    # a.Vốn điều lệ
    ("CDTS", "CUSTOMER_DEPOSITS"): "BS_44e3331dd6",  # III.Tiền gửi của khách hàng
    ("CDTS", "LOANS_TO_CUSTOMERS"): "BS_71d1924f81", # VI.Cho vay khách hàng
    ("KQKD", "NET_INTEREST_INCOME"): "IS_b56f30c58a",# I. Thu nhập lãi thuần
    ("KQKD", "PROFIT_AFTER_TAX"): "IS_283c5e7416",   # XIII. Lợi nhuận sau thuế
    ("CDTS", "DEMAND_DEPOSITS"): "BS_DEMAND_DEPOSITS", # Tiền gửi không kỳ hạn
    ("CDTS", "SPECIAL_DEPOSITS"): "BS_SPECIAL_PURPOSE_DEPOSITS", # Tiền gửi vốn chuyên dùng
    ("CDTS", "SAVINGS_DEMAND"): "BS_SAVINGS_DEMAND", # Tiền gửi tiết kiệm không kỳ hạn
    ("NOTES", "NPL_GROUP_3"): "BS_NPL_SUBSTANDARD_G3", # Nợ dưới tiêu chuẩn (Nhóm 3)
    ("NOTES", "NPL_GROUP_4"): "BS_NPL_DOUBTFUL_G4",    # Nợ nghi ngờ (Nhóm 4)
    ("NOTES", "NPL_GROUP_5"): "BS_NPL_LOSS_G5",        # Nợ có khả năng mất vốn (Nhóm 5)
    ("NOTES", "CAR_BASEL2"): "NOTE_CAR_BASEL2",        # Hệ số an toàn vốn CAR Thông tư 41
}

# Key CAMELS & Banking Metric Roles for core SBV Chart of Accounts items
BANKING_METRIC_ROLES: Dict[str, str] = {
    "BS_21c590d125": "ASSETS_TOTAL",
    "BS_0fde3876a5": "EARNING_ASSET_SBV_DEPOSITS",
    "BS_46c2b80e12": "EARNING_ASSET_INTERBANK_NET",
    "BS_a39274ca6a": "EARNING_ASSET_TRADING_SECURITIES",
    "BS_71d1924f81": "CUSTOMER_LOANS_NET",
    "BS_c87cc77b51": "EARNING_ASSET_CUSTOMER_LOANS_GROSS",
    "BS_ccc2a44531": "LOAN_LOSS_RESERVE_CUSTOMER",
    "BS_de63c964fe": "EARNING_ASSET_INVESTMENT_SECURITIES",
    "BS_b760f3c1c6": "FUNDING_SBV_AND_GOVT",
    "BS_6d3e633b54": "FUNDING_INTERBANK",
    "BS_44e3331dd6": "CUSTOMER_DEPOSITS",
    "BS_DEMAND_DEPOSITS": "CASA_DEMAND_DEPOSITS",
    "BS_SPECIAL_PURPOSE_DEPOSITS": "CASA_SPECIAL_PURPOSE_DEPOSITS",
    "BS_SAVINGS_DEMAND": "CASA_SAVINGS_DEMAND",
    "BS_NPL_SUBSTANDARD_G3": "NPL_GROUP_3_SUBSTANDARD",
    "BS_NPL_DOUBTFUL_G4": "NPL_GROUP_4_DOUBTFUL",
    "BS_NPL_LOSS_G5": "NPL_GROUP_5_LOSS",
    "NOTE_CAR_BASEL2": "REGULATORY_CAR_BASEL2",
    "BS_80d4cc3e55": "FUNDING_VALUABLE_PAPERS",
    "BS_a57776eda1": "LIABILITIES_TOTAL",
    "BS_1dd052ade7": "EQUITY_TOTAL",
    "BS_7952e6e5cc": "CHARTER_CAPITAL",
    "BS_b091d07702": "RETAINED_EARNINGS",
    "IS_815fda31f1": "INTEREST_INCOME_GROSS",
    "IS_6322084330": "INTEREST_EXPENSE",
    "IS_b56f30c58a": "NET_INTEREST_INCOME",
    "IS_38a20fab12": "NET_FEE_AND_COMMISSION_INCOME",
    "IS_e93fe268b5": "NET_FX_TRADING_INCOME",
    "IS_6d8d84308b": "NET_TRADING_SECURITIES_INCOME",
    "IS_689c9bf533": "NET_INVESTMENT_SECURITIES_INCOME",
    "IS_8e0ab9e0c4": "NET_OTHER_OPERATING_INCOME",
    "IS_fc8d5c95e1": "CAPITAL_CONTRIBUTION_DIVIDEND_INCOME",
    "IS_621e354977": "TOTAL_OPERATING_INCOME_TOI",
    "IS_59778aa7a7": "OPERATING_EXPENSE_OPEX",
    "IS_cbfb7fa884": "PPOP_PRE_PROVISION_PROFIT",
    "IS_4bf8af29ed": "PROVISION_EXPENSE_CREDIT_RISK",
    "IS_400b58ecce": "PROFIT_BEFORE_TAX",
    "IS_283c5e7416": "PROFIT_AFTER_TAX",
    "IS_377c3c7c55": "NET_PROFIT_PARENT_SHAREHOLDERS",
    "IS_f2285a40a2": "BASIC_EPS",
}

_ROMAN_PREFIX_RE = re.compile(r"^(I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII|XIII|XIV|XV)\b", re.I)
_NUMBER_PREFIX_RE = re.compile(r"^(\d+)\.")
_LETTER_PREFIX_RE = re.compile(r"^([a-g])\.")


def infer_hierarchy_level(item_name: str) -> int:
    """Infer SBV accounting hierarchy level (1, 2, or 3) from standard item naming."""
    clean = item_name.strip()
    if clean.upper().startswith("TỔNG "):
        return 1
    if _ROMAN_PREFIX_RE.match(clean):
        return 1
    if _NUMBER_PREFIX_RE.match(clean):
        return 2
    if _LETTER_PREFIX_RE.match(clean) or clean.startswith("-"):
        return 3
    return 2


def map_report_type_to_component(report_type: str) -> str:
    """Map raw report_type ('BS', 'IS', 'CF', 'CDTS', 'KQKD') to canonical component_type."""
    rt = report_type.strip().upper()
    if rt in ("BS", "CDTS", "BALANCE_SHEET"):
        return "BALANCE_SHEET"
    if rt in ("IS", "KQKD", "INCOME_STATEMENT"):
        return "INCOME_STATEMENT"
    if rt in ("CF", "CASH_FLOW"):
        return "CASH_FLOW"
    return "NOTES"


def build_sbv_coa_and_aliases_from_duckdb(
    dconn: duckdb.DuckDBPyConnection,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Build canonical `mdm_sbv_chart_of_accounts` and `mdm_financial_item_aliases` from DuckDB."""
    # Hỗ trợ nạp trực tiếp từ operational SQLite database
    try:
        from config.paths import SQLITE_OPERATIONAL_PATH
        esc_sqlite = str(SQLITE_OPERATIONAL_PATH).replace("\\", "/")
        dconn.execute("INSTALL sqlite; LOAD sqlite;")
        dconn.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE, READ_ONLY);")
    except Exception:
        pass

    try:
        rows = dconn.execute(
            """
            SELECT report_type, item_code, item_name, count(*) AS row_cnt
            FROM sqlite_db.financial_statements
            GROUP BY 1, 2, 3
            ORDER BY 1, 2, 4 DESC, 3 ASC
            """
        ).fetchall()
    except Exception:
        try:
            rows = dconn.execute(
                """
                SELECT report_type, item_code, item_name, count(*) AS row_cnt
                FROM main.financial_statements
                GROUP BY 1, 2, 3
                ORDER BY 1, 2, 4 DESC, 3 ASC
                """
            ).fetchall()
        except Exception:
            rows = dconn.execute(
                """
                SELECT component_type AS report_type, raw_item_code AS item_code, raw_item_label AS item_name, count(*) AS row_cnt
                FROM bronze.financial_statements
                GROUP BY 1, 2, 3
                ORDER BY 1, 2, 4 DESC, 3 ASC
                """
            ).fetchall()

    coa_by_code: Dict[str, Dict[str, Any]] = {}
    aliases: List[Dict[str, Any]] = []
    seen_alias_keys: set[Tuple[str, str]] = set()

    order_counter = 1
    for raw_rt, raw_code, raw_name, _ in rows:
        key = (raw_rt, raw_code)
        if key in seen_alias_keys:
            continue
        seen_alias_keys.add(key)
        if key in LEGACY_ITEM_CODE_MAPPING:
            canonical_code = LEGACY_ITEM_CODE_MAPPING[key]
        else:
            canonical_code = raw_code

        comp_type = map_report_type_to_component(raw_rt)
        statement_group_vi = {
            "BALANCE_SHEET": "Bảng cân đối kế toán (CĐKT)",
            "INCOME_STATEMENT": "Báo cáo kết quả hoạt động kinh doanh (KQKD)",
            "CASH_FLOW": "Báo cáo lưu chuyển tiền tệ (LCTT)",
        }.get(comp_type, "Thuyết minh & Ngoài bảng")

        if canonical_code not in coa_by_code and key not in LEGACY_ITEM_CODE_MAPPING:
            coa_by_code[canonical_code] = {
                "canonical_item_code": canonical_code,
                "component_type": comp_type,
                "statement_group_vi": statement_group_vi,
                "standard_name_vi": raw_name.strip(),
                "hierarchy_level": infer_hierarchy_level(raw_name),
                "banking_metric_role": BANKING_METRIC_ROLES.get(
                    canonical_code, "DETAIL_LINE_ITEM"
                ),
                "display_order": order_counter,
                "standard_unit": "BILLION_VND",
            }
            order_counter += 1

        aliases.append(
            {
                "raw_report_type": raw_rt,
                "raw_item_code": raw_code,
                "raw_item_label": raw_name,
                "canonical_item_code": canonical_code,
                "component_type": comp_type,
                "is_legacy_remapped": key in LEGACY_ITEM_CODE_MAPPING,
            }
        )

    coa_list = sorted(coa_by_code.values(), key=lambda x: x["display_order"])
    return coa_list, aliases
