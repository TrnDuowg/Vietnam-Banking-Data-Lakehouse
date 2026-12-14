"""Unit tests for the Hybrid Banking Domain Sentiment Scorer (TASK-HYB-02).

Follows TDD protocol:
1. Test positive sentiment scoring with banking domain terms.
2. Test negative sentiment scoring with banking risk terms.
3. Test neutral reporting text.
4. Test negation modifiers ("không", "chưa") and intensifiers ("kỷ lục", "đột biến").
5. Test aspect-based context window scoring for multi-ticker articles.
6. Test explainability (activated keywords and confidence).
"""

import pytest
from src.layer2_silver_curation.news_nlp.sentiment_scorer import (
    BankingSentimentScorer,
    SentimentResult,
    BANKING_POSITIVE_LEXICON,
    BANKING_NEGATIVE_LEXICON,
)


@pytest.fixture
def scorer():
    return BankingSentimentScorer()


def test_positive_banking_sentiment(scorer):
    text = "Vietcombank ghi nhận tăng trưởng tín dụng bứt phá, hoàn nhập dự phòng và lợi nhuận vượt kế hoạch năm 2024."
    res = scorer.score_text(text, target_ticker="VCB")
    
    assert res.score > 0.25
    assert res.label == "POSITIVE"
    assert res.confidence >= 0.5
    assert len(res.activated_keywords) > 0


def test_negative_banking_sentiment(scorer):
    text = "Ngân hàng đối mặt nguy cơ nợ xấu tăng vọt, nợ nhóm 5 tăng mạnh, phải trích lập dự phòng lớn khiến lợi nhuận sụt giảm."
    res = scorer.score_text(text)
    
    assert res.score < -0.25
    assert res.label == "NEGATIVE"
    assert res.confidence >= 0.5
    assert len(res.activated_keywords) > 0


def test_neutral_sentiment(scorer):
    text = "Ngân hàng TMCP Quân đội tổ chức phiên họp thường niên theo kế hoạch tại trụ sở chính."
    res = scorer.score_text(text)
    
    assert -0.15 <= res.score <= 0.15
    assert res.label == "NEUTRAL"


def test_negation_modifier(scorer):
    # "không nợ xấu", "không bị thanh tra" should not be scored as negative
    text = "Ngân hàng kiểm soát chặt chẽ, không có nợ xấu tăng và không bị thanh tra sai phạm."
    res = scorer.score_text(text)
    assert res.score >= 0.0  # Negation neutralizes or turns positive


def test_intensifier_boost(scorer):
    normal_text = "Lợi nhuận ngân hàng tăng trưởng khả quan."
    boosted_text = "Lợi nhuận ngân hàng tăng trưởng bứt phá kỷ lục vượt bậc."
    
    res_normal = scorer.score_text(normal_text)
    res_boosted = scorer.score_text(boosted_text)
    
    assert res_boosted.score > res_normal.score


def test_aspect_based_multi_ticker_scoring(scorer):
    # One article mentions VCB (positive) and NVB (negative)
    article = (
        "Vietcombank (VCB) vừa công bố kết quả kinh doanh quý 3 với lợi nhuận bứt phá vượt kế hoạch và nợ xấu giảm mạnh. "
        "Trong khi đó, ở chiều ngược lại, NCB (NVB) gặp nhiều khó khăn khi nợ xấu tăng mạnh và phải trích lập dự phòng đột biến."
    )
    
    res_vcb = scorer.score_text(article, target_ticker="VCB")
    res_nvb = scorer.score_text(article, target_ticker="NVB")
    
    assert res_vcb.score > 0.15
    assert res_vcb.label == "POSITIVE"
    
    assert res_nvb.score < -0.15
    assert res_nvb.label == "NEGATIVE"


def test_batch_scoring_records(scorer):
    records = [
        {"article_id": "1", "title": "VCB lãi lớn", "content": "Tăng trưởng tín dụng cao.", "primary_ticker": "VCB"},
        {"article_id": "2", "title": "Áp lực nợ xấu", "content": "Nợ xấu tăng mạnh trích lập lớn.", "primary_ticker": "NVB"},
    ]
    scored = scorer.score_batch(records)
    
    assert len(scored) == 2
    assert scored[0]["sentiment_label"] == "POSITIVE"
    assert scored[1]["sentiment_label"] == "NEGATIVE"
    assert "sentiment_score" in scored[0]
    assert "sentiment_confidence" in scored[0]
