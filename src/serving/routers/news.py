"""Financial News & Media Intelligence Domain Router for Banking Lakehouse Serving Engine.

@spec: dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
"""

import sys
from typing import List, Optional
from fastapi import APIRouter, Request, Query, Path, HTTPException
from src.serving.routers.dependencies import RATE_LIMIT_HEAVY_QUERY, limiter

from src.serving.schemas import (
    NewsFeedResponse,
    NewsArticleItem,
    TrendingTopicItem,
    NewsAnalyticsResponse,
    BreakingNewsResponse,
    BreakingNewsItem,
    TrendingNewsResponse,
    TrendingNewsItem,
    ArticleEventStudyResponse,
    NewsEventStudySummaryResponse,
    NewsTaxonomySummaryResponse,
    NewsMlCalibrationSummaryResponse,
)
from src.serving.components.data_loader import (
    ALL_BANK_SYMBOLS,
    load_news_feed,
    load_trending_topics,
    load_news_analytics,
    load_breaking_news,
    load_trending_news,
    load_article_event_study,
    load_news_event_study_summary,
    load_news_taxonomy_summary,
    load_news_ml_calibration_summary,
)

router = APIRouter(tags=["News"])


@router.get("/api/news", response_model=NewsFeedResponse)
@router.get("/api/v1/news", response_model=NewsFeedResponse)
@limiter.limit(RATE_LIMIT_HEAVY_QUERY)
def get_news(
    request: Request,
    symbol: Optional[str] = Query(None, description="Lọc theo mã CK hoặc ALL"),
    sentiment: Optional[str] = Query(None, description="POSITIVE, NEGATIVE, NEUTRAL, ALL"),
    search: Optional[str] = Query(None, max_length=150, description="Từ khóa tìm kiếm"),
    search_mode: Optional[str] = Query("all", description="Chế độ tìm kiếm: all, news, ticker, leadership"),
    include_macro: bool = Query(False, description="Bao gồm tin vĩ mô toàn ngành (SECTOR) khi lọc theo mã"),
    topic: Optional[str] = Query(None, description="Lọc theo mã chủ đề MDM"),
    date_range: Optional[str] = Query(None, description="Khoảng thời gian: 7D, 30D, 90D, 1Y, ALL"),
    limit: int = Query(24, ge=1, le=100),
    offset: int = Query(0, ge=0, le=50000),
):
    """Lấy danh sách tin tức tài chính thuần túy từ Tầng Gold Lakehouse."""
    rows, total_count = load_news_feed(
        symbol=symbol,
        sentiment_filter=sentiment,
        search_query=search,
        search_mode=search_mode,
        include_macro=include_macro,
        topic=topic,
        date_range=date_range,
        limit=limit,
        offset=offset,
    )

    articles = [
        NewsArticleItem(
            article_id=str(r["article_id"]),
            symbol=str(r["symbol"]) if r.get("symbol") else "SECTOR",
            published_at=str(r["published_at"]),
            title=str(r["title"]),
            summary=str(r["summary"]) if r.get("summary") else None,
            source=str(r["source"]),
            url=str(r["url"]),
            image_url=str(r["image_url"]) if r.get("image_url") else None,
            sentiment_score=round(float(r["sentiment_score"]), 2) if r.get("sentiment_score") is not None else 0.0,
            sentiment_label=str(r.get("sentiment_label") or "NEUTRAL"),
            entity_salience_score=round(float(r["entity_salience_score"]), 2) if r.get("entity_salience_score") is not None else 0.0,
            banking_topic_code=str(r.get("banking_topic_code") or "CREDIT_DEPOSIT_RATES"),
            cmis_score=round(float(r.get("cmis_score") or 0.0), 2),
            related_symbols=[str(s) for s in r.get("related_symbols", []) if s],
            ml_topic_pred=str(r["ml_topic_pred"]) if r.get("ml_topic_pred") is not None else None,
            ml_noise_prob=round(float(r["ml_noise_prob"]), 4) if r.get("ml_noise_prob") is not None else None,
            ml_impact_class=str(r["ml_impact_class"]) if r.get("ml_impact_class") is not None else None,
            ml_predicted_car_bps=round(float(r["ml_predicted_car_bps"]), 1) if r.get("ml_predicted_car_bps") is not None else None,
        )
        for r in rows
    ]

    return NewsFeedResponse(
        total_count=total_count,
        limit=limit,
        offset=offset,
        articles=articles,
    )


@router.get("/api/v1/news/breaking", response_model=BreakingNewsResponse)
@router.get("/api/news/breaking", response_model=BreakingNewsResponse)
def get_breaking_news(limit: int = Query(10, ge=1, le=50)):
    """Lấy danh sách tin tức nóng mới nhất cho dải băng Ticker Tape (SPEC-13)."""
    items = load_breaking_news(limit=limit)
    return BreakingNewsResponse(
        total=len(items),
        items=[BreakingNewsItem(**item) for item in items],
    )


@router.get("/api/v1/news/taxonomy-summary", response_model=NewsTaxonomySummaryResponse)
def get_news_taxonomy_summary(
    symbol: Optional[str] = Query(None, description="Lọc theo mã CK hoặc ALL"),
):
    """Tổng hợp dữ liệu theo 6 chuyên mục MDM kèm số lượng bài báo và điểm tâm lý bình quân."""
    return load_news_taxonomy_summary(symbol=symbol)


@router.get("/api/v1/news/trending", response_model=TrendingNewsResponse)
@router.get("/api/news/trending", response_model=TrendingNewsResponse)
def get_trending_news(limit: int = Query(8, ge=1, le=30)):
    """Lấy danh sách bài báo đọc nhiều nhất xếp hạng theo Recency Decay & Entity Salience (SPEC-13)."""
    items = load_trending_news(limit=limit)
    return TrendingNewsResponse(
        total=len(items),
        items=[TrendingNewsItem(**item) for item in items],
    )


@router.get("/api/v1/news/trending-topics", response_model=List[TrendingTopicItem])
@router.get("/api/news/trending-topics", response_model=List[TrendingTopicItem])
def get_trending_topics(request: Request):
    """Lấy danh mục chủ đề tin tức nổi bật kèm số lượng bài viết động từ CSDL Lakehouse."""
    topics = load_trending_topics(limit=4)
    return [TrendingTopicItem(**t) for t in topics]


@router.get("/api/v1/news/analytics", response_model=NewsAnalyticsResponse)
@router.get("/api/news/analytics", response_model=NewsAnalyticsResponse)
def get_news_analytics(request: Request):
    """Lấy phân tích sắc thái tin tức theo tháng và tỷ trọng nguồn báo phục vụ NewsPage."""
    data = load_news_analytics()
    return NewsAnalyticsResponse(**data)


# QUY TẮC BẮT BUỘC: Đăng ký /event-study/summary TRƯỚC /event-study/{article_id}
@router.get("/api/v1/news/event-study/summary", response_model=NewsEventStudySummaryResponse)
@router.get("/api/news/event-study/summary", response_model=NewsEventStudySummaryResponse)
def get_news_event_study_summary(
    symbol: Optional[str] = Query(
        None,
        description="Mã ngân hàng trong 27 mã hợp lệ (VD: VCB, TCB) hoặc ALL",
    ),
):
    """Tổng hợp thống kê kiểm định Event Study CAR[-2, +2] và giả thuyết Cảnh báo sớm CMIS."""
    clean_sym: Optional[str] = None
    if symbol is not None and symbol.strip() != "":
        upper_sym = symbol.strip().upper()
        if upper_sym != "ALL":
            if upper_sym not in ALL_BANK_SYMBOLS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Mã ngân hàng '{symbol}' không hợp lệ cho kiểm định Event Study. Chỉ chấp nhận ALL hoặc 1 trong 27 mã ngân hàng niêm yết.",
                )
            clean_sym = upper_sym

    summary_data = load_news_event_study_summary(symbol=clean_sym)
    return NewsEventStudySummaryResponse(**summary_data)


@router.get("/api/v1/news/ml-calibration-summary", response_model=NewsMlCalibrationSummaryResponse)
@router.get("/api/news/ml-calibration-summary", response_model=NewsMlCalibrationSummaryResponse)
def get_news_ml_calibration_summary(
    symbol: Optional[str] = Query(
        None,
        description="Mã ngân hàng trong 27 mã hợp lệ, SECTOR, hoặc ALL",
    ),
):
    """Tổng hợp kết quả phân loại tin tức ML (Phễu 1) và kiểm định CAR theo chủ đề có hiệu chỉnh FDR (Phễu 2)."""
    clean_sym: Optional[str] = None
    if symbol is not None and symbol.strip() != "":
        upper_sym = symbol.strip().upper()
        valid_symbols = {"ALL", "SECTOR"} | set(ALL_BANK_SYMBOLS)
        if upper_sym not in valid_symbols:
            raise HTTPException(
                status_code=400,
                detail=f"Mã tham chiếu '{symbol}' không hợp lệ cho thống kê ML. Chấp nhận ALL, SECTOR hoặc 27 mã ngân hàng.",
            )
        if upper_sym != "ALL":
            clean_sym = upper_sym
    return NewsMlCalibrationSummaryResponse(**load_news_ml_calibration_summary(symbol=clean_sym))


@router.get("/api/v1/news/event-study/{article_id}", response_model=ArticleEventStudyResponse)
@router.get("/api/news/event-study/{article_id}", response_model=ArticleEventStudyResponse)
def get_article_event_study(
    article_id: str = Path(..., min_length=1, max_length=128, description="Định danh bài báo"),
    symbol: Optional[str] = Query(
        None,
        description="Mã ngân hàng ưu tiên khi bài báo nhắc tới nhiều ngân hàng (ALL, SECTOR, hoặc 27 mã ngân hàng)",
    ),
):
    """Truy xuất chuỗi phản ứng giá cổ phiếu AR/CAR[-2, +2], thông số OLS và tài liệu PDF đối chứng cho 1 bài báo."""
    clean_sym: Optional[str] = None
    if symbol is not None and symbol.strip() != "":
        upper_sym = symbol.strip().upper()
        valid_symbols = {"ALL", "SECTOR"} | set(ALL_BANK_SYMBOLS)
        if upper_sym not in valid_symbols:
            raise HTTPException(
                status_code=400,
                detail=f"Mã tham chiếu '{symbol}' không hợp lệ. Chấp nhận ALL, SECTOR hoặc 27 mã ngân hàng.",
            )
        if upper_sym != "ALL":
            clean_sym = upper_sym

    result = load_article_event_study(article_id=article_id.strip(), symbol=clean_sym)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Không tìm thấy bài báo với article_id='{article_id}' trong Lakehouse.",
        )
    return ArticleEventStudyResponse(**result)
