"""Unit tests for the Robust NLP Pipeline (TDD Protocol).

Kiểm thử toàn diện các yêu cầu nâng cấp:
1. Fallback Content: Xử lý bài rỗng content (ghép title + summary), gán cờ text_source.
2. Signal Stratification (Phân tầng 3 Cấp Tín hiệu):
   - Tier 1: DIRECT (Mã ở tiêu đề / dominant > 50%)
   - Tier 2: ANALYTICAL (Bài dài đa ngân hàng, phân tích sâu từng đoạn)
   - Tier 3: MACRO (Bài vĩ mô chính sách nhắc > 4 ngân hàng ngang nhau)
3. Expectation Gap: Phát hiện cấu trúc "mục tiêu tăng nhưng thực tế hụt hơi" -> NEGATIVE.
4. Negation Inversion: "không ghi nhận nợ xấu gia tăng" -> POSITIVE.
5. Clarification: "bác bỏ tin đồn thất thiệt" -> NEUTRAL / MINH BẠCH.
6. Aspect-Based Clause Splitting: Tách vế đối lập giữa các ngân hàng trong cùng 1 bài.
7. Non-linear Tanh Mapping: Chuẩn hóa 5 mức cảm xúc tài chính.
"""

import pytest
from src.layer2_silver_curation.news_nlp.simhash_deduplicator import (
    RobustNlpPipeline,
    SignalTier,
    ProcessedArticle,
)


@pytest.fixture
def pipeline():
    return RobustNlpPipeline()


def test_empty_content_fallback_logic(pipeline):
    """Bài báo rỗng content nhưng có title + summary phải được fallback an toàn."""
    article = {
        "article_id": "test_empty_01",
        "title": "Vietcombank (VCB) công bố lợi nhuận kỷ lục quý 3",
        "summary": "Lợi nhuận trước thuế của Vietcombank đạt hơn 12.000 tỷ đồng, tăng trưởng tín dụng bứt phá.",
        "content": "",  # Rỗng content
        "source": "cafef.archive"
    }

    results = pipeline.process_single_article(article)
    assert len(results) > 0
    res = results[0]
    assert res.ticker == "VCB"
    assert res.text_source == "TITLE_AND_SUMMARY_FALLBACK"
    assert res.sentiment_label in ["POSITIVE", "VERY_POSITIVE"]
    assert res.sentiment_score > 0.2


def test_signal_tier_1_direct(pipeline):
    """Bài báo có ticker ở tiêu đề và chiếm đa số nội dung -> Tier 1 Direct."""
    article = {
        "article_id": "test_tier1_01",
        "title": "Techcombank (TCB) bứt phá mạnh mẽ trong quý 3 nhờ CASA vượt trội",
        "summary": "Techcombank tiếp tục ghi nhận kết quả kinh doanh khởi sắc.",
        "content": """
        Ngân hàng TMCP Kỹ thương Việt Nam (Techcombank - TCB) vừa công bố kết quả kinh doanh quý 3.
        Lợi nhuận trước thuế của Techcombank đạt mức bứt phá. Tỷ lệ CASA tiếp tục duy trì đà tăng trưởng ấn tượng.
        Đại diện Techcombank cho biết chiến lược ngân hàng số tiếp tục đem lại hiệu quả bền vững.
        """,
        "source": "vietnambiz"
    }

    results = pipeline.process_single_article(article)
    assert len(results) == 1
    res = results[0]
    assert res.ticker == "TCB"
    assert res.signal_tier == SignalTier.TIER_1_DIRECT
    assert res.signal_weight == 1.0
    assert res.sentiment_label in ["POSITIVE", "VERY_POSITIVE"]


def test_signal_tier_2_analytical_deep_dive(pipeline):
    """Bài phân tích dài nhiều ngân hàng nhưng có đoạn phân tích sâu về VPB và HDB -> Tier 2."""
    article = {
        "article_id": "test_tier2_01",
        "title": "Toàn cảnh bức tranh nợ xấu và lợi nhuận ngành ngân hàng sau 9 tháng",
        "summary": "Bức tranh kinh doanh ngành ngân hàng có sự phân hóa mạnh mẽ giữa các nhóm quy mô.",
        "content": """
        Mặt bằng lãi suất duy trì ở mức thấp giúp các ngân hàng tối ưu hóa chi phí vốn trong 9 tháng đầu năm.
        
        Tại VPBank (VPB), áp lực trích lập dự phòng rủi ro gia tăng khiến lợi nhuận sụt giảm mạnh. Nợ xấu nhóm 5 có xu hướng tăng tại FE Credit khiến chi phí tín dụng bào mòn lãi ròng.
        
        Ngược lại, HDBank (HDB) duy trì tăng trưởng tín dụng bứt phá và kiểm soát nợ xấu ở mức an toàn. Lợi nhuận trước thuế của HDBank tăng trưởng khả quan so với cùng kỳ.
        
        Nhìn chung, xu hướng phân hóa chất lượng tài sản sẽ tiếp tục kéo dài sang năm tới.
        """,
        "source": "cafef.archive"
    }

    results = pipeline.process_single_article(article)
    # Phải bắt được cả VPB và HDB với Tier 2
    tickers = {r.ticker: r for r in results}
    assert "VPB" in tickers
    assert "HDB" in tickers
    
    assert tickers["VPB"].signal_tier == SignalTier.TIER_2_ANALYTICAL
    assert tickers["VPB"].signal_weight == 0.75
    assert tickers["VPB"].sentiment_score < -0.15  # VPB áp lực nợ xấu sụt giảm
    
    assert tickers["HDB"].signal_tier == SignalTier.TIER_2_ANALYTICAL
    assert tickers["HDB"].signal_weight == 0.75
    assert tickers["HDB"].sentiment_score > 0.15   # HDB tăng trưởng bứt phá


def test_signal_tier_3_macro_policy(pipeline):
    """Bài viết vĩ mô NHNN nhắc đến quá nhiều ngân hàng ngang nhau -> Tier 3 Macro."""
    article = {
        "article_id": "test_tier3_01",
        "title": "Ngân hàng Nhà nước chỉ đạo kiểm soát chặt chẽ tăng trưởng tín dụng",
        "summary": "NHNN yêu cầu các tổ chức tín dụng tập trung vốn cho sản xuất kinh doanh.",
        "content": """
        Thống đốc Ngân hàng Nhà nước vừa có văn bản yêu cầu các ngân hàng thương mại bao gồm
        Vietcombank, VietinBank, BIDV, Agribank, Techcombank, MB, VPBank, ACB và Sacombank
        nghiêm túc thực hiện chỉ tiêu tín dụng được giao và kiểm soát nợ xấu toàn ngành.
        """,
        "source": "vneconomy"
    }

    results = pipeline.process_single_article(article)
    # Không được gán nhầm cho từng mã cổ phiếu đơn lẻ, mà gán cho SECTOR MACRO
    assert len(results) == 1
    res = results[0]
    assert res.ticker == "SECTOR"
    assert res.signal_tier == SignalTier.TIER_3_MACRO
    assert res.signal_weight == 0.5


def test_expectation_gap_inversion(pipeline):
    """Kế hoạch tăng trưởng bứt phá nhưng thực tế hụt hơi -> Phải ra NEGATIVE."""
    article = {
        "article_id": "test_exp_gap_01",
        "title": "Ngân hàng ACB đặt mục tiêu lợi nhuận tăng 20% nhưng chỉ đạt 5%, hụt hơi so với kế hoạch",
        "summary": "ACB công bố kết quả quý 3 không đạt như kỳ vọng của ban điều hành.",
        "content": "Dù đặt kế hoạch lợi nhuận bứt phá kỷ lục, ACB quý này sụt giảm mạnh và không hoàn thành chỉ tiêu đề ra.",
        "source": "vietstock"
    }

    results = pipeline.process_single_article(article)
    assert len(results) > 0
    res = results[0]
    assert res.ticker == "ACB"
    assert res.sentiment_score < -0.15
    assert res.sentiment_label in ["NEGATIVE", "VERY_NEGATIVE"]


def test_negation_inversion_complex(pipeline):
    """Không nợ xấu gia tăng và chưa có rủi ro trích lập -> Phải ra POSITIVE."""
    article = {
        "article_id": "test_neg_01",
        "title": "Vietcombank kiểm soát tốt, không ghi nhận nợ xấu gia tăng",
        "summary": "Chất lượng tài sản của Vietcombank được giữ vững.",
        "content": "Ngân hàng Vietcombank duy trì an toàn vốn cao, không có nợ xấu tăng và chưa có rủi ro trích lập đột biến.",
        "source": "cafef.archive"
    }

    results = pipeline.process_single_article(article)
    assert len(results) > 0
    res = results[0]
    assert res.ticker == "VCB"
    assert res.sentiment_score > 0.15
    assert res.sentiment_label in ["POSITIVE", "VERY_POSITIVE"]


def test_rumor_and_clarification(pipeline):
    """Bác bỏ tin đồn thất thiệt về thanh tra -> Triệt tiêu điểm âm, ra NEUTRAL/TÍCH CỰC MINH BẠCH."""
    article = {
        "article_id": "test_rumor_01",
        "title": "Vietcombank chính thức bác bỏ tin đồn thất thiệt về việc bị xử phạt vi phạm quy định",
        "summary": "Đại diện ngân hàng khẳng định các thông tin lan truyền trên mạng xã hội là hoàn toàn bịa đặt.",
        "content": "Vietcombank thông báo hoạt động của ngân hàng diễn ra bình thường và bác bỏ tin đồn bị thanh tra sai phạm.",
        "source": "cafef.event"
    }

    results = pipeline.process_single_article(article)
    assert len(results) > 0
    res = results[0]
    assert res.ticker == "VCB"
    # Không được để bị âm vì từ "vi phạm" hay "thanh tra sai phạm"
    assert res.sentiment_score >= -0.10
    assert res.sentiment_label in ["NEUTRAL", "POSITIVE"]
