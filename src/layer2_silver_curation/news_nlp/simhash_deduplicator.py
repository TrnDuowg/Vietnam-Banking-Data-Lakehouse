"""Mô hình Xử lý Ngôn ngữ Tự nhiên Định lượng Tài chính Chuyên sâu (Robust NLP Pipeline v2).

Đặc tả kỹ thuật cấp Enterprise Lakehouse:
1. Fallback Content & Audit Envelope: Tự động ghép Title + Summary cho các bài rỗng content.
2. Signal Stratification (Phân tầng 3 Cấp Tín hiệu):
   - Tier 1: DIRECT (Trọng số 1.0) - Ticker ở tiêu đề hoặc chiếm > 50% tần suất.
   - Tier 2: ANALYTICAL DEEP-DIVE (Trọng số 0.75) - Bài dài phân tích ngành, cắt lát theo từng đoạn.
   - Tier 3: MACRO / INDUSTRY (Trọng số 0.50) - Vĩ mô chính sách, nhắc >= 4 ngân hàng ngang nhau.
   - QUARANTINE: Lọc tin rác phi tài chính (án điểm công an, lừa đảo thẻ, khuyến mại).
3. Động cơ Ngữ nghĩa & Kỳ vọng (Expectation Gap & Clause Splitting):
   - Nhận diện "Kế hoạch tăng nhưng thực tế hụt hơi" -> Ghi đè NEGATIVE.
   - Đảo ngược phủ định: "không ghi nhận nợ xấu gia tăng" -> POSITIVE.
   - Minh bạch hóa tin đồn: "bác bỏ tin đồn thất thiệt" -> NEUTRAL / MINH BẠCH.
   - Phân đoạn đối kháng (Clause Splitting): Cắt vế đối lập giữa các ngân hàng trong cùng 1 câu/đoạn.
4. Chuẩn hóa hàm phi tuyến Tanh và phân vị 5 mức nhãn cảm xúc giải thích được.
"""

import re
import math
import logging
from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any, Set

from src.layer2_silver_curation.news_nlp.ticker_matcher import BANK_METADATA_REGISTRY
from src.layer2_silver_curation.news_nlp.entity_salience_filter import (
    CRIME_INCIDENT_BLACKLIST,
    CORE_LEADERSHIP_EXEMPTIONS,
    CONSUMER_PR_BLACKLIST,
    FINANCIAL_EQUITY_INDICATORS
)
from src.layer2_silver_curation.news_nlp.sentiment_scorer import (
    BANKING_POSITIVE_LEXICON,
    BANKING_NEGATIVE_LEXICON,
    NEGATION_WORDS,
    INTENSIFIERS
)

logger = logging.getLogger(__name__)


class SignalTier(str, Enum):
    TIER_1_DIRECT = "TIER_1_DIRECT"              # Tín hiệu trực tiếp (Tiêu đề hoặc >50% bài)
    TIER_2_ANALYTICAL = "TIER_2_ANALYTICAL"      # Tín hiệu phân tích chuyên sâu từng đoạn
    TIER_3_MACRO = "TIER_3_MACRO"                # Tín hiệu vĩ mô toàn ngành (>= 4 ngân hàng)
    QUARANTINE = "QUARANTINE"                    # Rác phi tài chính / PR tiêu dùng


@dataclass
class ProcessedArticle:
    article_id: str
    ticker: str
    signal_tier: str
    signal_weight: float
    text_source: str
    sentiment_score: float
    sentiment_label: str
    sentiment_confidence: float
    activated_keywords: List[str] = field(default_factory=list)
    expectation_flag: str = "NORMAL"
    context_snippet: str = ""


# Cụm từ nhận diện Kế hoạch / Kỳ vọng
PLAN_TARGET_INDICATORS = [
    "đặt mục tiêu", "kế hoạch", "dự kiến", "phấn đấu", "hướng tới", 
    "đặt chỉ tiêu", "kỳ vọng", "đề ra mục tiêu"
]

# Cụm từ liên từ chuyển ý nghịch đảo
CONTRAST_CONJUNCTIONS = [
    "nhưng", "tuy nhiên", "song", "ngược lại", "ở chiều ngược lại", 
    "trái lại", "trong khi đó", "mặc dù", "dù", "cho dù", "thế nhưng", "tuy thế"
]

# Cụm từ nhận diện Kết quả hụt hơi / Không đạt
UNDERPERFORMANCE_INDICATORS = [
    "chỉ đạt", "sụt giảm", "sụt giảm mạnh", "hụt hơi", "thấp hơn", "không hoàn thành", 
    "chưa hoàn thành", "chưa đạt", "không đạt", "kém kỳ vọng", "thua lỗ", "đi lùi", "bào mòn"
]

# Cụm từ nhận diện Tin đồn và Bác bỏ
RUMOR_INDICATORS = [
    "tin đồn", "thông tin thất thiệt", "thông tin sai sự thật", "bịa đặt", "lan truyền trên mạng"
]
CLARIFICATION_INDICATORS = [
    "bác bỏ", "khẳng định không", "làm rõ", "không có căn cứ", "bình thường", "bác tin đồn"
]


class RobustNlpPipeline:
    """Động cơ xử lý ngôn ngữ tự nhiên định lượng tài chính đa tầng thế hệ mới."""

    def __init__(self):
        # Biên dịch regex cho 27 ngân hàng
        self.bank_regex_map: Dict[str, List[re.Pattern]] = {}
        for ticker, meta in BANK_METADATA_REGISTRY.items():
            patterns = []
            # Ticker
            patterns.append(re.compile(r"\b" + re.escape(ticker) + r"\b", re.IGNORECASE))
            # Brand names
            for b in meta.get("brand_names", []):
                patterns.append(re.compile(r"\b" + re.escape(b) + r"\b", re.IGNORECASE))
            # Legal names
            for l in meta.get("legal_names", []):
                patterns.append(re.compile(r"\b" + re.escape(l) + r"\b", re.IGNORECASE))
            self.bank_regex_map[ticker] = patterns

        # Sắp xếp từ khóa lexicons theo độ dài giảm dần
        sorted_pos = sorted(BANKING_POSITIVE_LEXICON.keys(), key=len, reverse=True)
        sorted_neg = sorted(BANKING_NEGATIVE_LEXICON.keys(), key=len, reverse=True)
        self.pos_patterns = [(p, re.compile(r"\b" + re.escape(p) + r"\b", re.IGNORECASE), BANKING_POSITIVE_LEXICON[p]) for p in sorted_pos]
        self.neg_patterns = [(p, re.compile(r"\b" + re.escape(p) + r"\b", re.IGNORECASE), BANKING_NEGATIVE_LEXICON[p]) for p in sorted_neg]

    def _resolve_text(self, article: Dict[str, Any]) -> Tuple[str, str, str]:
        """Giải quyết an toàn Fallback Content và Audit Envelope (Điểm mù 1,003 bài rỗng)."""
        title = (article.get("title") or "").strip()
        summary = (article.get("summary") or "").strip()
        content = (article.get("content") or "").strip()

        if len(content) >= 50:
            return title, content, "FULL_BODY"
        elif summary:
            fallback = f"{title}. {summary}" if title else summary
            return title, fallback, "TITLE_AND_SUMMARY_FALLBACK"
        else:
            return title, title, "TITLE_ONLY_FALLBACK"

    def _is_quarantine(self, title: str, text: str) -> bool:
        """Kiểm tra tin rác phi tài chính (án điểm công an, lừa đảo thẻ ATM, khuyến mại)."""
        combined = f"{title} {text}".lower()

        # 1. Kiểm tra án điểm công an trừ khi có lãnh đạo cốt cán
        has_crime = any(kw in combined for kw in CRIME_INCIDENT_BLACKLIST)
        has_leadership = any(kw in combined for kw in CORE_LEADERSHIP_EXEMPTIONS)
        if has_crime and not has_leadership:
            return True

        # 2. Kiểm tra PR tiếp thị bán lẻ / quà tặng / giải chạy
        has_pr = any(kw in combined for kw in CONSUMER_PR_BLACKLIST)
        has_equity = any(kw in combined for kw in FINANCIAL_EQUITY_INDICATORS)
        if has_pr and not has_equity:
            return True

        return False

    def _detect_bank_mentions(self, text: str) -> Dict[str, int]:
        """Đếm số lần xuất hiện của từng ngân hàng trong văn bản."""
        mentions: Dict[str, int] = {}
        for ticker, patterns in self.bank_regex_map.items():
            count = 0
            for pat in patterns:
                count += len(pat.findall(text))
            if count > 0:
                mentions[ticker] = count
        return mentions

    def _extract_bank_paragraphs(self, full_text: str, ticker: str) -> List[str]:
        """Trích xuất các đoạn văn bản (paragraphs) đề cập sâu đến ngân hàng mục tiêu."""
        paragraphs = [p.strip() for p in full_text.split("\n") if len(p.strip()) > 30]
        if not paragraphs:
            # Fallback tách theo 2 câu một
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", full_text) if len(s.strip()) > 20]
            paragraphs = [" ".join(sentences[i:i+2]) for i in range(0, len(sentences), 2)]

        matched_paras: List[str] = []
        patterns = self.bank_regex_map.get(ticker, [])
        for p in paragraphs:
            if any(pat.search(p) for pat in patterns):
                matched_paras.append(p)
        return matched_paras

    def _check_expectation_gap(self, text: str) -> bool:
        """Nhận diện cấu trúc Expectation Gap: Kế hoạch tăng nhưng thực tế hụt hơi."""
        text_lower = text.lower()
        has_plan = any(kw in text_lower for kw in PLAN_TARGET_INDICATORS)
        has_contrast = any(kw in text_lower for kw in CONTRAST_CONJUNCTIONS)
        has_underperformance = any(kw in text_lower for kw in UNDERPERFORMANCE_INDICATORS)

        return (has_plan and has_contrast and has_underperformance) or \
               (has_contrast and has_underperformance and any(w in text_lower for w in ["kế hoạch", "chỉ tiêu", "mục tiêu", "kỳ vọng"]))

    def _check_rumor_clarification(self, text: str) -> bool:
        """Nhận diện cấu trúc đính chính / bác bỏ tin đồn thất thiệt."""
        text_lower = text.lower()
        has_rumor = any(kw in text_lower for kw in RUMOR_INDICATORS)
        has_clarification = any(kw in text_lower for kw in CLARIFICATION_INDICATORS)
        return has_rumor and has_clarification

    def _score_sentiment_core(self, text: str, ticker: Optional[str] = None) -> Tuple[float, str, float, List[str], str]:
        """Lõi chấm điểm cảm xúc định lượng phi tuyến với Rule Engine ngữ nghĩa."""
        text_lower = text.lower()

        # 1. Kiểm tra Đính chính tin đồn (Rumor Clarification)
        if self._check_rumor_clarification(text):
            return 0.05, "NEUTRAL", 0.85, ["bác bỏ tin đồn thất thiệt"], "RUMOR_CLARIFIED"

        # 2. Kiểm tra Kỳ vọng hụt hơi (Expectation Gap Overridden)
        if self._check_expectation_gap(text):
            return -0.72, "NEGATIVE", 0.90, ["kế hoạch hụt hơi so với thực tế"], "EXPECTATION_GAP_OVERRIDDEN"

        # 3. Phân tách mệnh đề đối lập nếu có
        # Nếu có vế đối lập ("trong khi đó, ngược lại"), tách và chỉ tính vế thuộc về ticker
        eval_text = text_lower
        if ticker:
            contrast_split = re.split(r"(?:trong khi đó|ngược lại|ở chiều ngược lại|trái lại)", text_lower)
            if len(contrast_split) > 1:
                ticker_patterns = self.bank_regex_map.get(ticker, [])
                for part in contrast_split:
                    if any(pat.search(part) for pat in ticker_patterns):
                        eval_text = part
                        break

        # 4. Quét từ khóa Positive và Negative
        pos_score = 0.0
        neg_score = 0.0
        activated: List[str] = []

        tokens = eval_text.split()
        
        # Quét tích cực
        for phrase, pat, weight in self.pos_patterns:
            matches = list(pat.finditer(eval_text))
            for m in matches:
                # Kiểm tra phủ định trong vòng 3 từ trước đó
                start_idx = m.start()
                pre_text = eval_text[max(0, start_idx - 35):start_idx]
                has_negation = any(neg in pre_text for neg in NEGATION_WORDS)
                if has_negation:
                    # Phủ định điều tích cực -> biến thành âm nhẹ
                    neg_score += weight * 0.75
                    activated.append(f"không_{phrase}")
                else:
                    pos_score += weight
                    activated.append(phrase)

        # Quét tiêu cực
        for phrase, pat, weight in self.neg_patterns:
            matches = list(pat.finditer(eval_text))
            for m in matches:
                start_idx = m.start()
                pre_text = eval_text[max(0, start_idx - 35):start_idx]
                has_negation = any(neg in pre_text for neg in NEGATION_WORDS)
                if has_negation:
                    # Phủ định điều tiêu cực ("không nợ xấu tăng", "chưa có rủi ro") -> biến thành dương
                    pos_score += abs(weight) * 0.85
                    activated.append(f"không_{phrase}")
                else:
                    neg_score += abs(weight)
                    activated.append(phrase)

        # 5. Tính toán điểm phi tuyến Tanh
        raw_diff = pos_score - neg_score
        if not activated:
            return 0.0, "NEUTRAL", 0.50, [], "NORMAL"

        # Hàm tanh với nhiệt độ tau = 2.2
        norm_score = math.tanh(raw_diff / 2.2)
        norm_score = round(max(-1.0, min(1.0, norm_score)), 3)

        # Phân vị nhãn cảm xúc
        if norm_score >= 0.45:
            label = "VERY_POSITIVE" if norm_score >= 0.60 else "POSITIVE"
        elif norm_score <= -0.45:
            label = "VERY_NEGATIVE" if norm_score <= -0.60 else "NEGATIVE"
        elif norm_score > 0.15:
            label = "POSITIVE"
        elif norm_score < -0.15:
            label = "NEGATIVE"
        else:
            label = "NEUTRAL"

        confidence = round(min(0.95, 0.55 + 0.1 * len(activated)), 2)
        flag = "NEGATION_INVERTED" if any(a.startswith("không_") for a in activated) else "NORMAL"

        return norm_score, label, confidence, activated, flag

    def process_single_article(self, article: Dict[str, Any]) -> List[ProcessedArticle]:
        """Xử lý toàn diện một bài báo theo kiến trúc 3-Tier Signal Stratification."""
        article_id = str(article.get("article_id") or article.get("_id") or "unknown")
        title, full_text, text_source = self._resolve_text(article)

        # 1. Kiểm tra lọc rác phi tài chính
        if self._is_quarantine(title, full_text):
            return []

        # 2. Đếm số lượng ngân hàng xuất hiện trong toàn bài và trong tiêu đề
        title_mentions = self._detect_bank_mentions(title)
        body_mentions = self._detect_bank_mentions(full_text)

        total_banks_found = len(body_mentions)
        if total_banks_found == 0:
            return []

        results: List[ProcessedArticle] = []

        # 3. Phân tầng tín hiệu:
        max_bank_freq = max(body_mentions.values()) if body_mentions else 0
        total_freq = sum(body_mentions.values())
        # Chỉ coi là áp đảo TIER 1 khi chỉ có duy nhất 1 ngân hàng HOẶC chiếm >= 75% tần suất bài viết
        is_overwhelming = (total_banks_found == 1) or ((max_bank_freq / total_freq) >= 0.75 and total_freq >= 3)

        # TRƯỜNG HỢP A: TIER 3 - MACRO / INDUSTRY (>= 4 ngân hàng, không có mã nào áp đảo)
        if total_banks_found >= 4 and not is_overwhelming and not title_mentions:
            eval_text = f"{title}. {full_text}" if title else full_text
            score, label, conf, keywords, flag = self._score_sentiment_core(eval_text)
            results.append(ProcessedArticle(
                article_id=article_id,
                ticker="SECTOR",
                signal_tier=SignalTier.TIER_3_MACRO,
                signal_weight=0.50,
                text_source=text_source,
                sentiment_score=score,
                sentiment_label=label,
                sentiment_confidence=conf,
                activated_keywords=keywords,
                expectation_flag=flag,
                context_snippet=full_text[:300]
            ))
            return results

        # TRƯỜNG HỢP B: TIER 1 - DIRECT (Có ở tiêu đề HOẶC áp đảo >= 75% tần suất)
        processed_tickers: Set[str] = set()

        if title_mentions:
            for ticker in title_mentions.keys():
                eval_text = f"{title}. {full_text}" if title else full_text
                score, label, conf, keywords, flag = self._score_sentiment_core(eval_text, ticker=ticker)
                results.append(ProcessedArticle(
                    article_id=article_id,
                    ticker=ticker,
                    signal_tier=SignalTier.TIER_1_DIRECT,
                    signal_weight=1.00,
                    text_source=text_source,
                    sentiment_score=score,
                    sentiment_label=label,
                    sentiment_confidence=conf,
                    activated_keywords=keywords,
                    expectation_flag=flag,
                    context_snippet=full_text[:300]
                ))
                processed_tickers.add(ticker)
        elif is_overwhelming:
            dominant_ticker = max(body_mentions, key=body_mentions.get)
            eval_text = f"{title}. {full_text}" if title else full_text
            score, label, conf, keywords, flag = self._score_sentiment_core(eval_text, ticker=dominant_ticker)
            results.append(ProcessedArticle(
                article_id=article_id,
                ticker=dominant_ticker,
                signal_tier=SignalTier.TIER_1_DIRECT,
                signal_weight=1.00,
                text_source=text_source,
                sentiment_score=score,
                sentiment_label=label,
                sentiment_confidence=conf,
                activated_keywords=keywords,
                expectation_flag=flag,
                context_snippet=full_text[:300]
            ))
            processed_tickers.add(dominant_ticker)

        # TRƯỜNG HỢP C: TIER 2 - ANALYTICAL DEEP-DIVE (Các ngân hàng còn lại được phân tích sâu trong đoạn)
        for ticker, count in body_mentions.items():
            if ticker in processed_tickers:
                continue

            # Chỉ nhận nếu nhắc đến >= 2 lần hoặc có đoạn văn bản chuyên biệt >= 100 ký tự
            paras = self._extract_bank_paragraphs(full_text, ticker)
            if not paras:
                continue

            combined_para_text = " ".join(paras)
            if len(combined_para_text) < 80:
                continue

            # Chấm điểm riêng trên đoạn văn phân tích của ngân hàng đó
            score, label, conf, keywords, flag = self._score_sentiment_core(combined_para_text, ticker=ticker)
            results.append(ProcessedArticle(
                article_id=article_id,
                ticker=ticker,
                signal_tier=SignalTier.TIER_2_ANALYTICAL,
                signal_weight=0.75,
                text_source=text_source,
                sentiment_score=score,
                sentiment_label=label,
                sentiment_confidence=conf,
                activated_keywords=keywords,
                expectation_flag=flag,
                context_snippet=combined_para_text[:300]
            ))

        return results
