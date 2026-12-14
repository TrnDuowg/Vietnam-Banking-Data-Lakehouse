"""Banking Domain Event Taxonomy for News Articles & IR Legal Filings.

Populates:
- `data/01_reference_mdm/taxonomy/mdm_banking_news_topics.parquet`
- `data/01_reference_mdm/taxonomy/mdm_ir_filing_categories.parquet`
"""

from typing import Any, Dict, List


_BANKING_NEWS_TOPICS: List[Dict[str, Any]] = [
    {
        "topic_code": "SBV_MONETARY_POLICY",
        "topic_name_vi": "Chính sách Tiền tệ & Điều hành NHNN",
        "topic_name_en": "SBV Monetary Policy & Central Bank Operations",
        "impact_weight": 0.85,
        "keywords": "ngân hàng nhà nước,nhnn,tín phiếu,omo,lãi suất điều hành,tỷ giá trung tâm,dự trữ bắt buộc,room tín dụng,thông tư nhnn",
    },
    {
        "topic_code": "ASSET_QUALITY_NPL",
        "topic_name_vi": "Chất lượng Tài sản, Nợ xấu & Xử lý TSĐB",
        "topic_name_en": "Asset Quality, NPL & Collateral Recovery",
        "impact_weight": 1.00,
        "keywords": "nợ xấu,npl,nợ nhóm 3,nợ nhóm 4,nợ nhóm 5,trích lập dự phòng,bao phủ nợ xấu,llr,tài sản đảm bảo,thu giữ nợ,đấu giá khoản nợ,vamc",
    },
    {
        "topic_code": "EARNINGS_CAPITAL_DIVIDEND",
        "topic_name_vi": "KQKD, Tăng vốn & Chia Cổ tức",
        "topic_name_en": "Earnings, Capital Raising & Dividends",
        "impact_weight": 1.00,
        "keywords": "lợi nhuận trước thuế,lợi nhuận sau thuế,báo cáo tài chính,cổ tức,tăng vốn điều lệ,phát hành riêng lẻ,cổ phiếu thưởng,car,hệ số an toàn vốn,bán vốn ngoại",
    },
    {
        "topic_code": "CREDIT_DEPOSIT_RATES",
        "topic_name_vi": "Tăng trưởng Tín dụng, Huy động & Lãi suất",
        "topic_name_en": "Credit Growth, Deposits, CASA & Interest Rates",
        "impact_weight": 0.90,
        "keywords": "lãi suất tiết kiệm,lãi suất huy động,lãi suất cho vay,tăng trưởng tín dụng,trái phiếu ngân hàng,casa,nim,biên lãi ròng,gói tín dụng",
    },
    {
        "topic_code": "GOVERNANCE_EXECUTIVE_LEGAL",
        "topic_name_vi": "Quản trị Thượng tầng, ĐHĐCĐ & Pháp lý",
        "topic_name_en": "Corporate Governance, AGM/BOD & Legal Compliance",
        "impact_weight": 0.95,
        "keywords": "đại hội đồng cổ đông,đhđcđ,hội đồng quản trị,hđqt,chủ tịch hđqt,tổng giám đốc,bổ nhiệm,miễn nhiệm,cổ đông lớn,thanh tra,vi phạm",
    },
    {
        "topic_code": "DIGITAL_RETAIL_ECOSYSTEM",
        "topic_name_vi": "Ngân hàng Số, Bancassurance & Hệ sinh thái",
        "topic_name_en": "Digital Banking, Bancassurance & Subsidiary Ecosystem",
        "impact_weight": 0.70,
        "keywords": "ngân hàng số,chuyển đổi số,ekyc,bancassurance,bảo hiểm,thẻ tín dụng,fe credit,hd saison,mcredit",
    },
]

_IR_FILING_CATEGORIES: List[Dict[str, Any]] = [
    {
        "category_code": "FINANCIAL_REPORT",
        "category_name_vi": "Báo cáo Tài chính (Kiểm toán / Soát xét / Quý)",
        "raw_doc_type_aliases": "financial_statement,bctc,audited_financials,quarterly_financials",
        "ocr_priority_tier": 1,
    },
    {
        "category_code": "AGM_RESOLUTION",
        "category_name_vi": "Văn kiện & Nghị quyết Đại hội đồng cổ đông (ĐHĐCĐ)",
        "raw_doc_type_aliases": "agm,agm_resolution,dhdcd,nghi_quyet_dhdcd",
        "ocr_priority_tier": 1,
    },
    {
        "category_code": "BOD_RESOLUTION",
        "category_name_vi": "Nghị quyết & Quyết định Hội đồng Quản trị (HĐQT)",
        "raw_doc_type_aliases": "bod,bod_resolution,hdqt,nghi_quyet_hdqt",
        "ocr_priority_tier": 2,
    },
    {
        "category_code": "CORPORATE_GOVERNANCE",
        "category_name_vi": "Báo cáo Tình hình Quản trị Ngân hàng (6 tháng & Năm)",
        "raw_doc_type_aliases": "corporate_governance,bcqt,governance_report",
        "ocr_priority_tier": 2,
    },
    {
        "category_code": "ANNUAL_REPORT",
        "category_name_vi": "Báo cáo Thường niên & Công bố Basel II/III",
        "raw_doc_type_aliases": "annual_report,bctn,basel_disclosure",
        "ocr_priority_tier": 2,
    },
    {
        "category_code": "OTHER_DISCLOSURE",
        "category_name_vi": "Công bố Thông tin Bất thường & Khác",
        "raw_doc_type_aliases": "other,cbtt,insider_trading,explanation",
        "ocr_priority_tier": 3,
    },
]


def get_mdm_banking_news_topics_records() -> List[Dict[str, Any]]:
    """Return canonical banking news topic taxonomy records."""
    return list(_BANKING_NEWS_TOPICS)


def get_mdm_ir_filing_categories_records() -> List[Dict[str, Any]]:
    """Return canonical IR legal filing category taxonomy records."""
    return list(_IR_FILING_CATEGORIES)


def classify_banking_news_topic(title: str, summary: str = "") -> str:
    """Classify a banking news article into one of the 6 canonical banking domain topics."""
    text = f"{title or ''} {summary or ''}".lower()

    # Priority order: NPL/Risk -> SBV Monetary Policy -> Governance -> Earnings -> Credit/Rates -> Digital
    priority_order = [
        "ASSET_QUALITY_NPL",
        "SBV_MONETARY_POLICY",
        "GOVERNANCE_EXECUTIVE_LEGAL",
        "EARNINGS_CAPITAL_DIVIDEND",
        "CREDIT_DEPOSIT_RATES",
        "DIGITAL_RETAIL_ECOSYSTEM",
    ]
    topic_map = {t["topic_code"]: t["keywords"].split(",") for t in _BANKING_NEWS_TOPICS}

    best_topic = "CREDIT_DEPOSIT_RATES"
    best_hits = 0
    for code in priority_order:
        kws = topic_map[code]
        hits = sum(1 for kw in kws if kw.strip() and kw.strip() in text)
        if hits > best_hits:
            best_hits = hits
            best_topic = code
    return best_topic
