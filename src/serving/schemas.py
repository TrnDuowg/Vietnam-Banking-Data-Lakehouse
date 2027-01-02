"""Pydantic V2 Schemas for Banking Lakehouse Serving API (FastAPI & Decoupled Frontend).

@spec: dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md

Đặc tả hợp đồng dữ liệu chuẩn hóa:
- Đảm bảo typing nghiêm ngặt cho Frontend SPA (React / TypeScript).
- Chuyển đổi an toàn từ DuckDB / SQLite / Parquet sang JSON / Arrow.
"""

from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, Field


class ProblemDetails(BaseModel):
    """RFC 7807 Problem Details for HTTP APIs (RFC 7807 & RFC 9457)."""
    type: str = "about:blank"
    title: str
    status: int
    detail: Optional[str] = None
    instance: Optional[str] = None
    code: Optional[str] = None
    timestamp: Optional[str] = None
    fieldErrors: Optional[Dict[str, List[str]]] = None


class HealthResponse(BaseModel):
    """Thông tin trạng thái và đo lường độ trễ SLA của hệ thống."""
    status: str = "healthy"
    version: str = "1.0.0"
    duckdb_sla_ms: float
    total_banks: int = 27
    total_market_bars: int
    data_tier: str = "GOLD_SERVING"


class SectorPulseResponse(BaseModel):
    """Nhịp đập và độ rộng toàn ngành ngân hàng phiên mới nhất."""
    avg_return_1d: float
    advancers: int
    decliners: int
    unchanged: int
    total_volume_m: float
    est_turnover_ty: float
    median_pb: Optional[float] = None
    median_pe: Optional[float] = None
    top_roe_bank: str
    top_roe_val: Optional[float] = None
    top_nim_bank: str
    top_nim_val: Optional[float] = None
    total_assets_k_ty: float
    lead_direction: str
    median_roe: Optional[float] = None
    high_roe_banks_count: Optional[int] = None
    provision_coverage_ratio: Optional[float] = None
    provision_to_loans: Optional[float] = None
    avg_ldr: Optional[float] = None
    avg_equity_ratio: Optional[float] = None
    bctc_period: Optional[str] = None
    market_period: Optional[str] = None



class BankLeaderboardItem(BaseModel):
    """Bản ghi chỉ số tài chính định lượng của 1 ngân hàng trong Leaderboard."""
    symbol: str
    bank_name: str
    exchange: str
    segment: str  # BIG4, TOP_PRIVATE, MID_SMALL
    close: float
    open: float
    high: Optional[float] = None
    low: Optional[float] = None
    daily_change_pct: float
    change_1w_pct: Optional[float] = None
    change_1m_pct: Optional[float] = None
    volume: float
    pe: Optional[float] = None
    pb: Optional[float] = None
    roe: Optional[float] = None
    roa: Optional[float] = None
    nim: Optional[float] = None
    ldr: Optional[float] = None
    total_assets: Optional[float] = None
    equity: Optional[float] = None
    net_profit: Optional[float] = None
    net_profit_ttm: Optional[float] = None
    quant_score: Optional[float] = None
    quant_rating: Optional[str] = None
    latest_date: str
    casa: Optional[float] = None
    casa_period: Optional[str] = None
    is_casa_carried_forward: Optional[bool] = None
    npl: Optional[float] = None
    npl_period: Optional[str] = None
    is_npl_carried_forward: Optional[bool] = None
    llr: Optional[float] = None
    car: Optional[float] = None
    car_period: Optional[str] = None
    is_car_carried_forward: Optional[bool] = None
    cir: Optional[float] = None
    market_cap: Optional[float] = None
    sparkline_30d: Optional[List[float]] = None
    foreign_net_10d: Optional[float] = None


class MoverItem(BaseModel):
    """Dòng cổ phiếu trong danh mục Top Movers."""
    symbol: str
    bank_name: str
    close: float
    metric_val: float
    metric_str: str


class MoversResponse(BaseModel):
    """Danh mục Top Gainers, Losers và Volume Leaders."""
    gainers: List[MoverItem]
    losers: List[MoverItem]
    volume_leaders: List[MoverItem]


class HistoricalPerformanceResponse(BaseModel):
    """Chuỗi so sánh hiệu suất tăng trưởng lũy kế Base 100."""
    symbols: List[str]
    start_date: str
    data: List[Dict[str, Any]]


class TechnicalBarItem(BaseModel):
    """Nến kỹ thuật và chỉ báo theo chuẩn TradingView Lightweight Charts."""
    time: Union[str, int] = Field(..., description="Thời gian nến: YYYY-MM-DD (Daily) hoặc Unix timestamp giây (Intraday)")
    open: float
    high: float
    low: float
    close: float
    volume: float
    vwap: Optional[float] = None
    bb_upper: Optional[float] = None
    bb_middle: Optional[float] = None
    bb_lower: Optional[float] = None
    volatility_20: Optional[float] = None


class TechnicalBarsResponse(BaseModel):
    """Phản hồi nến và chỉ báo kỹ thuật của 1 ngân hàng."""
    symbol: str
    timeframe: str
    latency_ms: float
    count: int
    bars: List[TechnicalBarItem]


class NewsArticleItem(BaseModel):
    """Bản ghi bài báo tài chính sạch từ tầng Silver."""
    article_id: str
    symbol: str
    published_at: str
    title: str
    summary: Optional[str] = None
    source: str
    url: str
    image_url: Optional[str] = None
    sentiment_score: float
    sentiment_label: str
    entity_salience_score: float
    banking_topic_code: Optional[str] = None
    cmis_score: float = 0.0
    related_symbols: Optional[List[str]] = None
    ml_topic_pred: Optional[str] = None
    ml_noise_prob: Optional[float] = None
    ml_impact_class: Optional[str] = None
    ml_predicted_car_bps: Optional[float] = None


class NewsTopicSummaryItem(BaseModel):
    """Tổng hợp dữ liệu theo chuyên mục tin tức metadata chuẩn MDM."""
    topic_code: str
    topic_name_vi: str
    topic_name_en: str
    impact_weight: float
    article_count: int
    avg_sentiment: float
    top_article_id: Optional[str] = None
    top_article_title: Optional[str] = None


class NewsTaxonomySummaryResponse(BaseModel):
    """Phản hồi tổng hợp cây danh mục tin tức và thống kê bài viết."""
    total_articles: int
    symbol: Optional[str] = None
    topics: List[NewsTopicSummaryItem]


class NewsFeedResponse(BaseModel):
    """Danh sách tin tức tài chính có phân trang."""
    total_count: int
    limit: int
    offset: int
    articles: List[NewsArticleItem]


class BreakingNewsItem(BaseModel):
    """Mục tin tức nóng mới nhất cho dải băng Ticker (SPEC-NEWS-013)."""
    article_id: str
    symbol: str
    title: str
    url: str
    publish_time_str: str
    published_at: str
    sentiment_score: float
    sentiment_label: str
    cmis_score: float = 0.0


class BreakingNewsResponse(BaseModel):
    """Danh sách tin nóng thời gian thực."""
    total: int
    items: List[BreakingNewsItem]


class TrendingNewsItem(BaseModel):
    """Bài báo đọc nhiều nhất xếp hạng theo Recency Decay & Entity Salience (SPEC-NEWS-013)."""
    article_id: str
    symbol: str
    title: str
    summary: Optional[str] = None
    source: str
    url: str
    image_url: Optional[str] = None
    published_at: str
    sentiment_score: float
    sentiment_label: str
    entity_salience_score: float
    trending_score: float
    cmis_score: float = 0.0


class TrendingNewsResponse(BaseModel):
    """Danh sách bài báo đọc nhiều nhất."""
    total: int
    items: List[TrendingNewsItem]


class EventStudyPointItem(BaseModel):
    """Một điểm dữ liệu phản ứng giá cổ phiếu tại phiên tương đối tau trong [-2, +2]."""
    tau: int = Field(..., description="Phiên giao dịch tương đối so với ngày t0 (-2, -1, 0, 1, 2)")
    label: str = Field(..., description="Nhãn hiển thị trên trục hoành: 't-2', 't-1', 't0 (Tin ra)', 't+1', 't+2'")
    ar_pct: float = Field(..., description="Lợi suất bất thường AR tại phiên tau (đơn vị %, làm tròn 3 chữ số)")
    car_pct: float = Field(..., description="Lợi suất bất thường tích lũy CAR từ t-2 đến phiên tau (đơn vị %, làm tròn 3 chữ số)")


class RelatedIrFilingItem(BaseModel):
    """Tài liệu PDF công bố thông tin chính thức của ngân hàng gần ngày đăng bài báo nhất."""
    filing_id: str
    symbol: str
    title: str
    publish_date: str
    category_code: str
    source_url: Optional[str] = None


class ArticleEventStudyResponse(BaseModel):
    """Kết quả phân tích kinh tế lượng Event Study CAR[-2, +2] cho một bài báo cụ thể."""
    article_id: str
    symbol: str
    has_event_study: bool = Field(..., description="True nếu bài báo gắn với mã ngân hàng và đủ cửa sổ giao dịch [-120, +2]")
    unavailable_reason: Optional[str] = Field(None, description="Lý do học thuật nếu has_event_study=False")
    trading_date_t0: Optional[str] = None
    cmis_score: float = 0.0
    sentiment_score: float = 0.0
    topic_code: str = "CREDIT_DEPOSIT_RATES"
    source_domain: str = "CAFEF"
    alpha: Optional[float] = None
    beta: Optional[float] = None
    r_squared: Optional[float] = None
    sigma_epsilon: Optional[float] = None
    car_minus2_plus2_pct: Optional[float] = None
    car_minus1_plus1_pct: Optional[float] = None
    car_0_plus2_pct: Optional[float] = None
    t_stat: Optional[float] = None
    is_severe_negative: bool = False
    series: List[EventStudyPointItem] = []
    related_filings: List[RelatedIrFilingItem] = []


class NewsEventStudyBucketItem(BaseModel):
    """Thống kê CAR trung bình theo từng phân vị điểm tác động truyền thông CMIS."""
    bucket_code: str = Field(..., description="SEVERE_NEGATIVE | MODERATE_NEGATIVE | NEUTRAL | POSITIVE")
    bucket_label: str
    event_count: int
    mean_car_0_plus2_pct: float
    mean_car_minus2_plus2_pct: float


class NewsEventStudySummaryResponse(BaseModel):
    """Báo cáo tổng hợp kiểm định giả thuyết Cảnh báo sớm (Early Warning Hypothesis) toàn ngành."""
    total_events_analyzed: int
    severe_negative_threshold: float = -60.0
    severe_negative_count: int
    mean_car_0_plus2_pct: float
    mean_car_minus1_plus1_pct: float
    mean_car_minus2_plus2_pct: float
    std_car_0_plus2_pct: float
    t_statistic: float
    p_value: float
    h0_rejected: bool
    buckets: List[NewsEventStudyBucketItem]


class NewsMlTopicUpliftItem(BaseModel):
    """Kết quả kiểm định tác động giá CAR(0, +2) theo từng chủ đề ML (SPEC_21)."""
    topic_code: str
    n_events: int
    top10_mean_car_bps: float
    bot10_mean_car_bps: float
    spread_bps: float
    t_stat: float
    p_value: float
    fdr_q_value: float
    is_significant_fdr: bool


class NewsMlCalibrationSummaryResponse(BaseModel):
    """Tổng hợp hiệu năng phân loại Phễu 1 và kiểm định Phễu 2 theo từng chủ đề trên Locked Test >= 2025."""
    model_version: str
    funnel1_label_source: str
    funnel1_test_macro_f1: float
    funnel1_test_mcc: float
    n_articles_total: int
    n_fact_scored: int
    symbol: Optional[str] = None
    symbol_scored_count: Optional[int] = None
    symbol_pos_count: Optional[int] = None
    symbol_neg_count: Optional[int] = None
    symbol_noise_count: Optional[int] = None
    topics: List[NewsMlTopicUpliftItem]


class FinancialRatioItem(BaseModel):
    """Tỷ số tài chính Point-in-Time theo quý và bộ chỉ số CAMELS chuẩn hóa."""
    symbol: str
    year: int
    quarter: int
    period_str: str
    equity: Optional[float] = None
    total_assets: Optional[float] = None
    customer_deposits: Optional[float] = None
    customer_loans: Optional[float] = None
    net_profit: Optional[float] = None
    net_interest_income: Optional[float] = None
    roe: Optional[float] = None
    roa: Optional[float] = None
    nim: Optional[float] = None
    ldr: Optional[float] = None
    equity_ratio: Optional[float] = None
    cir: Optional[float] = None
    provision_to_loans: Optional[float] = None
    pb: Optional[float] = None
    pe: Optional[float] = None
    eps: Optional[float] = None
    bvps: Optional[float] = None
    casa: Optional[float] = None
    npl: Optional[float] = None
    llr: Optional[float] = None
    car: Optional[float] = None
    is_car_carried_forward: Optional[bool] = None
    is_npl_carried_forward: Optional[bool] = None
    confidence_score: Optional[float] = None
    confidence_badge: Optional[str] = None
    publish_date: Optional[str] = None


class FinancialRatiosHistoryResponse(BaseModel):
    """Chuỗi lịch sử 19 năm tỷ số tài chính."""
    symbol: str
    count: int
    ratios: List[FinancialRatioItem]


class BankProfileResponse(BaseModel):
    """Hồ sơ thông tin tổng quan doanh nghiệp ngân hàng."""
    symbol: str
    bank_name: str
    exchange: str
    segment: str
    founded_year: Optional[int] = None
    headquarters: Optional[str] = None
    website: Optional[str] = None
    employees: Optional[str] = None
    charter_capital_ty: Optional[float] = None
    description: Optional[str] = None


class TrendingTopicItem(BaseModel):
    """Chủ đề thị trường xu hướng kèm số lượng tin động từ CSDL."""
    topic: str
    tag: str
    keyword: str
    count: int
    code: Optional[str] = None


class QuantFactorBreakdown(BaseModel):
    """Mô hình xếp hạng đa nhân tố định lượng (Multi-Factor Quant Model) từ Lakehouse."""
    symbol: str
    composite_score: Optional[float] = None
    rating: str
    value_rank: Optional[float] = None
    quality_rank: Optional[float] = None
    momentum_rank: Optional[float] = None
    stability_rank: Optional[float] = None
    pe: Optional[float] = None
    pb: Optional[float] = None
    roe: Optional[float] = None
    nim: Optional[float] = None


class FinancialFilingItem(BaseModel):
    """Thông tin tệp PDF BCTC và ý kiến kiểm toán chuẩn VSA từ Lakehouse."""
    file_id: str
    year: int
    period: str
    file_name: str
    file_size: str
    sha256: str
    auditor: str
    opinion: str
    publish_date: Optional[str] = None
    source_url: Optional[str] = None
    ocr_pages_count: Optional[int] = None
    evidence_snippet: Optional[str] = None


class FinancialFilingsResponse(BaseModel):
    """Danh mục hồ sơ công bố PDF của ngân hàng."""
    symbol: str
    count: int
    filings: List[FinancialFilingItem]


class BankCamelsRecord(BaseModel):
    symbol: str
    sbv_tier_group: Optional[str] = None
    sbv_tier_label_vi: Optional[str] = None
    year: int
    quarter: int
    fiscal_period: Optional[str] = None
    roe: Optional[float] = None
    roa: Optional[float] = None
    nim: Optional[float] = None
    ldr: Optional[float] = None
    equity_ratio: Optional[float] = None
    cir: Optional[float] = None
    provision_to_loans: Optional[float] = None
    casa: Optional[float] = None
    npl: Optional[float] = None
    llr: Optional[float] = None
    car: Optional[float] = None
    is_car_carried_forward: Optional[bool] = None
    is_npl_carried_forward: Optional[bool] = None
    confidence_score: Optional[float] = None
    confidence_badge: Optional[str] = None
    publish_date: Optional[str] = None


class BankCamelsResponse(BaseModel):
    symbol: str
    schema_source: str = "gold.fact_camels_ratios"
    count: int
    records: List[BankCamelsRecord]


class SectorBenchmarkItem(BaseModel):
    sbv_tier_group: str
    bank_group: str
    year: int
    quarter: int
    bank_count: int
    avg_roe: Optional[float] = None
    median_roe: Optional[float] = None
    avg_roa: Optional[float] = None
    avg_nim: Optional[float] = None
    avg_ldr: Optional[float] = None
    avg_cir: Optional[float] = None
    avg_provision_to_loans: Optional[float] = None
    avg_equity_ratio: Optional[float] = None


class SectorBenchmarksResponse(BaseModel):
    schema_source: str = "gold.banking_group_benchmarks"
    count: int
    benchmarks: List[SectorBenchmarkItem]


class CamelsMetricTraceItem(BaseModel):
    """Vết kiểm toán nguồn gốc chỉ tiêu CAMELS đối chiếu trực tiếp vào trang BCTC OCR."""
    metric_code: str
    metric_name: str
    value: Optional[float] = None
    unit: str = "%"
    fiscal_year: int
    file_id: Optional[str] = None
    file_name: Optional[str] = None
    auditor_name: Optional[str] = None
    audit_opinion: Optional[str] = None
    source_page: Optional[int] = None
    ocr_confidence: Optional[float] = None
    evidence_snippet: Optional[str] = None
    extraction_mode: Optional[str] = None


class BankAuditLineageResponse(BaseModel):
    """Hồ sơ truy xuất nguồn gốc BCTC & 75,239 trang OCR của ngân hàng."""
    symbol: str
    total_ocr_pages: int
    latest_auditor: Optional[str] = None
    latest_opinion: Optional[str] = None
    latest_fiscal_year: Optional[int] = None
    camels_traces: List[CamelsMetricTraceItem]
    filing_traces: List[Dict[str, Any]]



class FinancialStatementRowItem(BaseModel):
    """Dòng chỉ tiêu trong Báo cáo tài chính chi tiết đa kỳ."""
    item_code: str
    item_name: str
    values: Dict[str, Optional[float]]
    hierarchy_level: Optional[int] = 1
    parent_code: Optional[str] = None
    is_summary: Optional[bool] = False
    display_order: Optional[int] = None


class FinancialStatementsPivotResponse(BaseModel):
    """Bảng Pivot Table Báo cáo tài chính đa kỳ từ DuckDB Lakehouse."""
    symbol: str
    report_type: str
    period_type: str
    periods: List[str]
    rows: List[FinancialStatementRowItem]


class ValuationBandItem(BaseModel):
    """Điểm dữ liệu trong chuỗi định giá Valuation Band."""
    period: str
    year: int
    quarter: int
    pb: float
    equity: float
    roe: Optional[float] = None


class ValuationBandResponse(BaseModel):
    """Dải định giá P/B lịch sử đa kỳ kèm trung bình và độ lệch chuẩn."""
    symbol: str
    mean_pb: float
    std_pb: float
    current_pb: float
    upper_2sigma: float
    upper_1sigma: float
    lower_1sigma: float
    lower_2sigma: float
    history: List[ValuationBandItem]


class BenchmarkMetric(BaseModel):
    """Tứ phân vị ngành của một chỉ số tài chính (Min, Q1, Median, Q3, Max)."""
    min: float
    q1: float
    median: float
    q3: float
    max: float


class MarketBenchmarksResponse(BaseModel):
    """Bản đồ phân vị và tứ phân vị toàn ngành ngân hàng phục vụ Bullet chart."""
    total_banks: int
    as_of_date: str
    metrics: Dict[str, BenchmarkMetric]


class RecentSessionItem(BaseModel):
    """Chi tiết phiên giao dịch kỹ thuật phục vụ bảng 10 phiên gần nhất."""
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    daily_change_pct: float
    log_return: float
    vwap: Optional[float] = None
    bb_upper: Optional[float] = None
    bb_middle: Optional[float] = None
    bb_lower: Optional[float] = None
    volatility_20: Optional[float] = None
    data_tier: str = "GOLD_SERVING"


class RecentSessionsResponse(BaseModel):
    """Danh sách các phiên giao dịch gần nhất của ngân hàng."""
    symbol: str
    sessions: List[RecentSessionItem]


class DrawdownResponse(BaseModel):
    """Chuỗi đo lường sụt giảm tối đa từ đỉnh (Underwater Drawdown) nhiều mã."""
    symbols: List[str]
    start_date: str
    data: List[Dict[str, Any]]


class CorrelationMatrixResponse(BaseModel):
    """Ma trận tương quan Pearson hệ số lợi suất ngày giữa các mã ngân hàng."""
    symbols: List[str]
    matrix: List[List[float]]


class IncomeBreakdownItem(BaseModel):
    """Bản ghi cơ cấu thu nhập và tăng trưởng BCTC theo kỳ."""
    period: str
    year: int
    quarter: int
    nii: float
    fee_income: float
    other_income: float
    toi: float
    opex: float
    provision: float
    net_profit: float
    loans: Optional[float] = None
    deposits: Optional[float] = None
    ldr: Optional[float] = None
    roe: Optional[float] = None


class IncomeBreakdownResponse(BaseModel):
    """Chuỗi cơ cấu thu nhập, chi phí và tăng trưởng phục vụ Combo và Stacked chart."""
    symbol: str
    data: List[IncomeBreakdownItem]


class AssetQualityBankItem(BaseModel):
    """Chỉ số rủi ro và chất lượng tài sản của 1 ngân hàng."""
    symbol: str
    bank_name: str
    exchange: str
    segment: str
    loans: float
    deposits: float
    loan_loss_reserve: float
    equity: float
    total_assets: float
    npl: float
    llr: float
    ldr: float
    equity_ratio: float
    risk_quadrant: str
    is_alert: bool


class AssetQualityResponse(BaseModel):
    """Dữ liệu chất lượng tài sản và rủi ro toàn ngành ngân hàng."""
    as_of_period: str
    total_banks: int
    banks: List[AssetQualityBankItem]
    summary: Dict[str, Any]


class MonthlySentimentItem(BaseModel):
    """Thống kê sắc thái tin tức theo tháng."""
    month: str
    positive: int
    neutral: int
    negative: int
    total: int


class SourceShareItem(BaseModel):
    """Tỷ trọng nguồn tin bài báo chí."""
    source: str
    count: int
    percentage: float


class NewsAnalyticsResponse(BaseModel):
    """Phân tích thống kê tin tức chuyên sâu theo thời gian và nguồn báo."""
    monthly_sentiment: List[MonthlySentimentItem]
    source_shares: List[SourceShareItem]


# ==============================================================================
# MACRO & SOVEREIGN YIELD SCHEMAS
# ==============================================================================

class MacroDailyRecord(BaseModel):
    """Bản ghi chỉ tiêu kinh tế vĩ mô và lợi suất trái phiếu chính phủ theo ngày."""
    date: str
    date_key: int
    vn01y: Optional[float] = None
    vn02y: Optional[float] = None
    vn03y: Optional[float] = None
    vn05y: Optional[float] = None
    vn10y: Optional[float] = None
    yield_slope_10_2: Optional[float] = None
    is_yield_inverted: Optional[bool] = False
    vn02y_source_tier: Optional[str] = None
    vn02y_locf_lag_days: Optional[int] = 0
    is_stale_slope: Optional[bool] = False
    slope_confidence: Optional[str] = "HIGH"
    refinancing_rate: Optional[float] = None
    discount_rate: Optional[float] = None
    omo_rate: Optional[float] = None
    interbank_on: Optional[float] = None
    interbank_1w: Optional[float] = None
    interbank_1m: Optional[float] = None
    interbank_3m: Optional[float] = None
    cpi_yoy: Optional[float] = None
    cpi_mom: Optional[float] = None
    m2_growth_yoy: Optional[float] = None
    credit_growth_ytd: Optional[float] = None
    usd_vnd_central: Optional[float] = None
    usd_vnd_vcb_sell: Optional[float] = None
    usd_vnd_spread: Optional[float] = None
    macro_regime_label: Optional[str] = None
    year: Optional[int] = None
    quarter: Optional[int] = None
    month: Optional[int] = None
    is_trading_day: Optional[int] = None


class MacroIndicatorsResponse(BaseModel):
    """Phản hồi danh sách chỉ tiêu vĩ mô phục vụ Macro & Yield Cockpit."""
    total_records: int
    records: List[MacroDailyRecord]
    latest: Optional[MacroDailyRecord] = None
    selected_indicators: Optional[List[str]] = None


class YieldCurveTenorPoint(BaseModel):
    """Điểm kỳ hạn trên đường cong lợi suất TPCP."""
    tenor: str          # '1Y', '2Y', '3Y', '5Y', '10Y'
    tenor_years: float  # 1.0, 2.0, 3.0, 5.0, 10.0
    yield_pct: Optional[float] = None
    source_tier: str    # 'OUTRIGHT_MATCH', 'HNX_SPOT_CURVE', 'LOCF_FALLBACK'


class YieldCurveResponse(BaseModel):
    """Đường cong lợi suất Trái phiếu Chính phủ Việt Nam tại một ngày giao dịch."""
    date: str
    curve: List[YieldCurveTenorPoint]
    slope_10_2: Optional[float] = None
    is_inverted: bool
    slope_confidence: str  # 'HIGH', 'MEDIUM', 'LOW', 'INVALID'
    regime: str            # 'EXPANSION', 'CONTRACTION', 'NEUTRAL'


class MacroKpiItem(BaseModel):
    """Thẻ KPI vĩ mô tổng hợp."""
    indicator_code: str
    indicator_name: str
    current_value: Optional[float] = None
    unit: str
    delta_value: Optional[float] = None
    delta_pct: Optional[float] = None
    status_badge: str  # 'Nới lỏng' / 'Thắt chặt' / 'Ổn định' / 'Cảnh báo' / 'Chưa công bố'


class MacroKpisResponse(BaseModel):
    """Bộ 4 thẻ KPI vĩ mô cốt lõi."""
    as_of_date: str
    kpis: List[MacroKpiItem]


class MacroCacheInvalidationResponse(BaseModel):
    """Phản hồi trạng thái làm sạch bộ nhớ cache vĩ mô."""
    status: str = "ok"
    invalidated_keys: int
    timestamp: str


# ==============================================================================
# HỆ THỐNG 1 NÂNG CẤP: KLINECHARTS & FACTOR IC SCHEMAS
# ==============================================================================

class KLineBarItem(BaseModel):
    """Bản ghi nến chuẩn format KLineCharts (timestamp epoch milliseconds)."""
    timestamp: int = Field(..., description="Epoch milliseconds (epoch ms)")
    open: float = Field(..., description="Giá mở cửa")
    high: float = Field(..., description="Giá cao nhất")
    low: float = Field(..., description="Giá thấp nhất")
    close: float = Field(..., description="Giá đóng cửa")
    volume: float = Field(..., description="Khối lượng giao dịch")
    turnover: Optional[float] = Field(None, description="Giá trị giao dịch (VND)")
    vwap: Optional[float] = Field(None, description="Volume Weighted Average Price")
    bb_upper: Optional[float] = Field(None, description="Bollinger Band Trên")
    bb_middle: Optional[float] = Field(None, description="Bollinger Band Giữa")
    bb_lower: Optional[float] = Field(None, description="Bollinger Band Dưới")
    is_anomaly: Optional[int] = Field(0, description="Cờ cảnh báo nến bất thường")


class KLineResponse(BaseModel):
    """Phản hồi chuỗi nến phục vụ trực tiếp bộ máy vẽ Canvas 60 FPS KLineCharts."""
    symbol: str
    timeframe: str
    count: int
    latency_ms: float
    bars: List[KLineBarItem]


class DailyICItem(BaseModel):
    """Bản ghi hệ số tương quan hạng Rank IC tại một ngày giao dịch."""
    date: str
    ic: float
    bank_count: int


class FactorICResponse(BaseModel):
    """Phản hồi kết quả nghiên cứu nhân tố (Rank IC) không Lookahead Bias qua DuckDB SQL."""
    factor: str
    forward_days: int
    start_year: int
    end_year: int
    mean_ic: float
    ic_std: float
    ic_ir: float
    positive_ic_pct: float
    total_dates: int
    zero_lookahead_verified: bool
    daily_ic_series: List[DailyICItem]
    latency_ms: float


class BankDividendHistoryItem(BaseModel):
    """Bản ghi chi trả cổ tức tiền mặt & cổ phiếu theo từng niên độ tài chính."""
    year: int
    cash_rate: Optional[float] = None
    stock_rate: Optional[float] = None
    total_rate: Optional[float] = None
    filing_name: Optional[str] = None
    filing_category: Optional[str] = None


class BankDividendHistoryResponse(BaseModel):
    """Chuỗi lịch sử chi trả cổ tức chi tiết của một mã ngân hàng."""
    symbol: str
    count: int
    history: List[BankDividendHistoryItem]


class DividendRankingItem(BaseModel):
    """Bản ghi xếp hạng tỷ lệ cổ tức mới nhất trong nhóm ngân hàng."""
    symbol: str
    bank_name: str
    latest_year: int
    latest_cash_rate: float
    latest_stock_rate: float
    total_rate: float
    history_count: int


class DividendRankingResponse(BaseModel):
    """Bảng xếp hạng cổ tức tiền mặt & cổ phiếu toàn ngành ngân hàng."""
    count: int
    ranking: List[DividendRankingItem]









# ==============================================================================
# SPEC_19: Exhaustive Technical Analysis Verification Lab Schemas
# ==============================================================================

class TaSchoolItem(BaseModel):
    """Mô tả một trong 10 trường phái phân tích kỹ thuật chuẩn hóa."""
    school_id: str
    code: str
    name_en: str
    name_vi: str
    expected_count: int
    core_reference: str


class TaModelMetadataItem(BaseModel):
    """Siêu dữ liệu định nghĩa một mô hình phân tích kỹ thuật (1/65)."""
    model_id: str
    school_id: str
    school_code: str
    school_name_en: str
    school_name_vi: str
    name: str
    name_vi: str
    category: str
    formula_summary: str
    default_params: Dict[str, Any]
    param_grid: List[Dict[str, Any]]
    literature_ref: str
    warmup_bars: int
    is_causal: bool = True
    requires_cross_stock: bool = False
    description_vi: str
    pitfalls_vi: str
    tags: List[str] = Field(default_factory=list)


class TaRegistryResponse(BaseModel):
    """Danh mục 10 trường phái và 65 mô hình TA kiểm chứng nhân quả."""
    total_models: int
    schools: List[TaSchoolItem]
    models: List[TaModelMetadataItem]


class TaScorecardRowItem(BaseModel):
    """Kết quả kiểm chứng thực nghiệm và kiểm định đa giả thuyết cho một mô hình."""
    symbol: str
    timeframe: str
    horizon: int
    regime: str
    model_id: str
    school_id: str
    school_code: str
    name_vi: str
    n_bars: int
    last_bar_time: Optional[str] = None
    last_signal: int
    n_signals: int
    n_trades: int
    n_blocked_microstructure: int
    win_rate: float
    bear_warning_accuracy: float
    gross_mean_return: float
    net_mean_return: float
    net_median_return: float
    expectancy_bps: float
    payoff_ratio: float
    profit_factor: float
    sharpe_annualized: float
    max_drawdown: float
    buy_hold_return: float
    excess_vs_bh: float
    spa_vs_bh_pvalue: float
    spa_vs_cash_pvalue: float
    mcs_pvalue: float
    in_mcs_90: bool
    raw_hac_tstat: float
    raw_hac_pvalue: float
    fdr_q_value: float
    pi0_estimate: float
    cscv_pbo: float
    verdict_badge: str


class TaConsensusDriverItem(BaseModel):
    """Mô hình đóng góp chính trong hộp trắng đồng thuận phiên gần nhất."""
    model_id: str
    name_vi: str
    verdict_badge: str
    sharpe: float
    fdr_q_value: float
    expectancy_bps: float


class TaConsensusSchoolItem(BaseModel):
    """Phân bổ tín hiệu và số mô hình vượt kiểm định theo từng trường phái."""
    school_id: str
    school_code: str
    school_name_vi: str
    bullish: int
    bearish: int
    neutral: int
    verified_survivors: int


class TaConsensusBannerModel(BaseModel):
    """Bảng đồng thuận có trọng số chống bẫy số đông (Anti-Snooping Banner)."""
    symbol: str
    timeframe: str
    horizon: int
    total_models: int
    bullish_count: int
    bearish_count: int
    neutral_count: int
    verified_bullish_count: int
    verified_bearish_count: int
    verified_weighted_score: float
    regime_label: str
    consensus_label_vi: str
    summary_vi: str
    school_breakdown: List[TaConsensusSchoolItem]
    top_bullish_drivers: List[TaConsensusDriverItem]
    top_bearish_drivers: List[TaConsensusDriverItem]


class TaScorecardResponse(BaseModel):
    """Tổng hợp Scorecard 65 mô hình và hộp trắng đồng thuận cho một ngân hàng."""
    symbol: str
    timeframe: str
    horizon: int
    regime: str
    total_rows: int
    verified_survivors: int
    marginal_edges: int
    snooping_noise: int
    insufficient_data: int
    consensus: TaConsensusBannerModel
    rows: List[TaScorecardRowItem]


class TaCompareModelStats(BaseModel):
    """Thống kê so sánh cho từng mô hình trong cặp đối chứng Diebold-Mariano."""
    model_id: str
    name_vi: str
    n_trades: int
    win_rate: float
    expectancy_bps: float
    sharpe_annualized: float
    max_drawdown: float
    total_net_return: float


class TaCompareCurvePoint(BaseModel):
    """Điểm đường cong vốn chuẩn hóa (base 100) cho cặp mô hình vs Buy-and-Hold."""
    bar_time: str
    equity_a: float
    equity_b: float
    equity_bh: float


class TaCompareResponse(BaseModel):
    """Kết quả kiểm định Diebold-Mariano HAC giữa hai mô hình TA trên dữ liệu thực."""
    symbol: str
    timeframe: str
    horizon: int
    model_a: TaCompareModelStats
    model_b: TaCompareModelStats
    buy_hold_return: float
    dm_stat: float
    p_value: float
    mean_diff_bps: float
    hac_lag: int
    n_obs: int
    verdict: str
    verdict_vi: str
    equity_curve: List[TaCompareCurvePoint]


class TaRrgItem(BaseModel):
    """Tọa độ JdK Relative Rotation Graph cho một cổ phiếu ngân hàng."""
    timeframe: str
    symbol: str
    bar_time: str
    rs_ratio: float
    rs_momentum: float
    quadrant: str
    relative_return_20d: float
    trail: List[Dict[str, Any]]


class TaLeadLagItem(BaseModel):
    """Quan hệ dẫn dắt Big-4 trễ k phiên tới ngân hàng theo sau."""
    timeframe: str
    leader: str
    follower: str
    lag: int
    correlation: float
    predictive_beta: float
    t_stat: float
    n_obs: int


class TaPairSpreadItem(BaseModel):
    """Tín hiệu chênh lệch log-ratio Bollinger Z-score cho cặp ngân hàng."""
    timeframe: str
    symbol_a: str
    symbol_b: str
    correlation: float
    current_zscore: float
    signal_direction: str
    mean_reversion_hit_rate_5d: float
    n_events: int


class TaCrossStockResponse(BaseModel):
    """Tổng hợp phân tích liên cổ phiếu 27 ngân hàng (RRG, Big-4 Lead-Lag, Pairs)."""
    timeframe: str
    rrg: List[TaRrgItem]
    lead_lag: List[TaLeadLagItem]
    pair_spreads: List[TaPairSpreadItem]


class TaStudioEvaluateRequest(BaseModel):
    """Yêu cầu kiểm thử công thức tùy chỉnh trong AST Sandbox (Scenario 3)."""
    symbol: str = Field(..., description="Mã cổ phiếu ngân hàng (e.g. VCB, BID)")
    timeframe: str = Field(default="1D")
    horizon: int = Field(default=5, ge=1, le=60)
    cost_bps: float = Field(default=35.0, ge=0.0, le=200.0)
    formula_expr: str = Field(..., min_length=3, max_length=512)
    param_grid: Dict[str, List[Union[int, float]]] = Field(default_factory=dict)


class TaStudioGridRow(BaseModel):
    """Kết quả chi tiết cho một cấu hình tham số trong ma trận lưới AST."""
    params: Dict[str, Union[int, float]]
    n_trades: int
    win_rate: float
    expectancy_bps: float
    sharpe_annualized: float
    max_drawdown: float


class TaStudioEvaluateResponse(BaseModel):
    """Kết quả đánh giá Scenario 3 Formula Sandbox với Hansen SPA & CSCV PBO."""
    formula_expr: str
    symbol: str
    timeframe: str
    horizon: int
    n_grid_evaluated: int
    best_params: Dict[str, Union[int, float]]
    n_trades: int
    win_rate: float
    expectancy_bps: float
    sharpe_annualized: float
    max_drawdown: float
    spa_p_value: float
    cscv_pbo: float
    verdict: str
    elapsed_ms: float
    grid_results: List[TaStudioGridRow]


class TaForecastModelRow(BaseModel):
    """Chỉ số Walk-Forward & phân phối dự báo của một mô hình chuỗi thời gian (SPEC_20)."""
    symbol: str
    timeframe: str
    horizon: int
    model_id: str
    model_name_vi: str
    n_oos_evals: int
    rmse_bps: float
    mae_bps: float
    directional_accuracy: float
    pinball_loss_bps: float
    coverage_80: float
    dm_stat_vs_rw: float
    dm_pvalue_vs_rw: float
    beats_random_walk: bool
    last_close: float
    pred_return_median_bps: float
    pred_price_q10: float
    pred_price_q25: float
    pred_price_q50: float
    pred_price_q75: float
    pred_price_q90: float
    expected_vol_annualized: float
    vol_regime: str
    last_bar_time: str


class TaForecastPathPointItem(BaseModel):
    """Điểm lịch sử và dải Fan Chart 50%/80% hiệu chuẩn ACI."""
    symbol: str
    timeframe: str
    horizon: int
    model_id: str
    step_index: int
    bar_label: str
    actual_close: Optional[float] = None
    oos_pred_close: Optional[float] = None
    q10: Optional[float] = None
    q25: Optional[float] = None
    q50: Optional[float] = None
    q75: Optional[float] = None
    q90: Optional[float] = None


class TaForecastResponse(BaseModel):
    """Tổng hợp kết quả dự báo Walk-Forward, Fan Chart và đối chứng Random Walk."""
    symbol: str
    timeframe: str
    horizon: int
    selected_model_id: str
    models: List[TaForecastModelRow]
    fan_chart: List[TaForecastPathPointItem]


class KgNodeItem(BaseModel):
    """Đỉnh trong Đồ thị Tri thức Quản trị & Sở hữu Ngân hàng (SPEC_25)."""
    node_id: str
    node_label: str
    display_name: str
    normalized_name: str
    primary_symbol: str
    board_group: str = "NONE"
    current_position: str = ""
    is_current_leader: bool = False
    is_shareholder_1pct: bool = False
    is_hairball_leaf: bool = False
    banks_connected_count: int = 1
    tx_count: int = 0
    tx_net_shares: float = 0.0
    tx_latest_date: str = ""
    pagerank_score: float = 0.0
    betweenness_score: float = 0.0
    leiden_community_id: int = 0
    scc_component_id: int = 0
    first_year: int = 2025
    last_year: int = 2025
    metrics_engine: str = "PYTHON_NETWORKX"


class KgEdgeItem(BaseModel):
    """Cạnh có hướng và phân rã thời gian trong Knowledge Graph (SPEC_25)."""
    edge_id: str
    source_id: str
    target_id: str
    edge_type: str
    bank_symbol: str
    relationship_label: str
    shares_latest: Optional[float] = None
    ownership_pct_latest: Optional[float] = None
    weight: float = 1.0
    valid_from_year: int = 2025
    valid_to_year: int = 2025
    years_json: str = "[]"
    source_table: str = ""
    source_url: str = ""


class KgCrossBridgeItem(BaseModel):
    """Thực thể cầu nối xuất hiện ở >= 2 ngân hàng hoặc nằm trong chu trình sở hữu."""
    entity_node_id: str
    display_name: str
    node_label: str
    bridge_type: str
    banks_count: int
    banks_json: str
    total_reported_pct_sum: float = 0.0
    scc_component_id: int = 0
    is_cycle: bool = False
    cycle_path_json: str = "[]"
    betweenness_score: float = 0.0
    confidence_tier: str = "HIGH_CODE_OR_ORG"


class KgLeidenCommunitySummary(BaseModel):
    """Tóm tắt cụm cộng đồng Leiden trong toàn hệ thống 27 ngân hàng."""
    community_id: int
    node_count: int
    bank_symbols: List[str]
    top_entity_name: str


class KgTctdComplianceItem(BaseModel):
    """Kiểm tra ngưỡng sở hữu 1% / 5% / 10% / 15% theo Luật Các TCTD 2024."""
    symbol: str
    as_of_date: str
    shareholder_node_id: str
    shareholder_name: str
    entity_type: str
    is_state_or_strategic_exempt: bool
    pct_direct: Optional[float] = None
    pct_related: Optional[float] = None
    pct_total_group: Optional[float] = None
    threshold_applied: str
    alert_level: str
    source_url: str = ""
    source_name: str = ""


class KgGraphStats(BaseModel):
    """Thống kê mật độ đồ thị & thông tin ẩn chống rối (Anti-Hairball)."""
    visible_nodes: int
    visible_edges: int
    hidden_family_nodes: int = 0
    total_historical_nodes: int = 0
    total_bridges: int = 0
    tctd_alert_count: int = 0
    metrics_engine: str = "PYTHON_NETWORKX"


class KgOverviewResponse(BaseModel):
    """Phản hồi cho chế độ Toàn hệ thống 27 ngân hàng & cầu nối liên thông."""
    year: int
    min_banks: int
    include_state_orgs: bool
    nodes: List[KgNodeItem]
    edges: List[KgEdgeItem]
    cross_bank_bridges: List[KgCrossBridgeItem]
    leiden_communities: List[KgLeidenCommunitySummary]
    stats: KgGraphStats


class KgBankGraphResponse(BaseModel):
    """Phản hồi subgraph quản trị & sở hữu cho 1 ngân hàng cụ thể."""
    symbol: str
    year: int
    include_zero_share_relatives: bool
    include_transactions_only: bool
    board_group: str
    nodes: List[KgNodeItem]
    edges: List[KgEdgeItem]
    stats: KgGraphStats


class KgExpandResponse(BaseModel):
    """Phản hồi bung láng giềng 1-hop (bao gồm người thân 0 cổ phần)."""
    center_node_id: str
    year: int
    nodes: List[KgNodeItem]
    edges: List[KgEdgeItem]


class KgComplianceResponse(BaseModel):
    """Bảng kiểm tra Luật TCTD 2024 & xếp hạng cầu nối sở hữu chéo."""
    symbol: str
    alert_level: str
    compliance_rows: List[KgTctdComplianceItem]
    cross_bank_bridges: List[KgCrossBridgeItem]


class KgInsiderTransactionItem(BaseModel):
    """Giao dịch cổ phiếu nội bộ liên quan tới thực thể."""
    symbol: str
    trader_name: str
    relationship: str = ""
    shares_before: Optional[float] = None
    shares_after: Optional[float] = None
    ownership_pct_after: Optional[float] = None
    transaction_date: str = ""
    reason: str = ""


class KgNodeDetailResponse(BaseModel):
    """Hồ sơ chi tiết của một đỉnh trong Graph Node Inspector Drawer."""
    node: KgNodeItem
    edges: List[KgEdgeItem]
    compliance_records: List[KgTctdComplianceItem]
    recent_transactions: List[KgInsiderTransactionItem]
