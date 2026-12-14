"""Động cơ Chấm điểm Cảm xúc Tài chính NLP Hybrid Lexicon cho 23.935 Bài báo (TASK-HYB-02).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1:
1. Động cơ Banking Domain Lexicon Booster tiếng Việt chuyên sâu có trọng số.
2. Aspect-Based Context Window (phòng thủ Bẫy 2: Multi-Ticker Sentiment Bias Trap).
3. Xử lý từ phủ định ("không", "chưa"), từ cường hóa ("kỷ lục", "đột biến") và từ nghịch đảo.
4. Tính toán sentiment_score [-1.0, 1.0], sentiment_label, sentiment_confidence.
5. Cung cấp tính giải thích được (Explainable AI) qua danh sách từ khóa kích hoạt.
6. Hiệu năng cao: hoàn tất 23.935 bài báo dưới 30 giây, tiêu thụ dưới 150 MB RAM máy trạm.
"""

import os
import re
import math
import sqlite3
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any, Set
from src.layer2_silver_curation.news_nlp.ticker_matcher import BANK_METADATA_REGISTRY

logger = logging.getLogger(__name__)

# =====================================================================
# TỪ ĐIỂN TÀI CHÍNH NGÂN HÀNG VIỆT NAM (BANKING DOMAIN LEXICON)
# =====================================================================

BANKING_POSITIVE_LEXICON: Dict[str, float] = {
    # Nhóm Tăng trưởng & Doanh thu
    "tăng trưởng tín dụng bứt phá": 0.95,
    "tăng trưởng tín dụng": 0.75,
    "lợi nhuận bứt phá": 0.90,
    "lợi nhuận kỷ lục": 1.00,
    "lãi kỷ lục": 1.00,
    "lợi nhuận vượt kế hoạch": 0.90,
    "vượt kế hoạch lợi nhuận": 0.90,
    "vượt kế hoạch": 0.75,
    "vượt chỉ tiêu": 0.75,
    "kết quả kinh doanh khởi sắc": 0.80,
    "lãi ròng tăng mạnh": 0.85,
    "lãi ròng tăng": 0.65,
    "lãi lớn": 0.75,
    "doanh thu tăng mạnh": 0.75,
    
    # Nhóm Quản trị Rủi ro & Dự phòng
    "hoàn nhập dự phòng": 0.90,
    "hoàn nhập": 0.70,
    "giảm nợ xấu": 0.85,
    "nợ xấu giảm sâu": 0.90,
    "nợ xấu giảm": 0.80,
    "kiểm soát tốt nợ xấu": 0.80,
    "chất lượng tài sản cải thiện": 0.80,
    "chất lượng tài sản tốt": 0.75,
    "bao phủ nợ xấu cao": 0.80,
    "tỷ lệ bao phủ nợ xấu tăng": 0.85,
    
    # Nhóm Nguồn vốn & Chỉ số ngành
    "tăng casa": 0.80,
    "casa tăng": 0.80,
    "casa dẫn đầu": 0.85,
    "mở rộng nim": 0.80,
    "nim tăng": 0.75,
    "nới room tín dụng": 0.80,
    "nâng room": 0.75,
    "được cấp thêm room": 0.80,
    "chia cổ tức tiền mặt": 0.85,
    "chia cổ tức": 0.65,
    "trả cổ tức": 0.65,
    "tăng vốn thành công": 0.80,
    "tăng vốn điều lệ": 0.70,
    "nâng vốn": 0.65,
    
    # Nhóm Xếp hạng & An toàn vốn
    "đạt chuẩn basel iii": 0.90,
    "đạt chuẩn basel ii": 0.80,
    "nâng hạng tín nhiệm": 0.85,
    "xếp hạng tín nhiệm cao": 0.80,
    "an toàn vốn cao": 0.75,
    "hút vốn ngoại": 0.75,
    "bán vốn cho đối tác chiến lược": 0.80,
    
    # Từ ngữ tích cực bổ trợ
    "bứt phá": 0.65,
    "tăng trưởng": 0.50,
    "khả quan": 0.50,
    "tích cực": 0.50,
    "ổn định": 0.35,
    "phát triển mạnh": 0.60
}

BANKING_NEGATIVE_LEXICON: Dict[str, float] = {
    # Nhóm Rủi ro Nợ xấu
    "nợ xấu tăng vọt": -1.00,
    "nợ xấu tăng mạnh": -0.90,
    "nợ xấu tăng": -0.75,
    "nợ nhóm 5 tăng": -0.95,
    "nợ nhóm 5": -0.85,
    "nợ nhóm 4": -0.75,
    "nợ nhóm 3": -0.65,
    "nợ có khả năng mất vốn": -0.95,
    "nợ dưới tiêu chuẩn": -0.70,
    "nợ nghi ngờ": -0.80,
    "áp lực nợ xấu": -0.75,
    
    # Nhóm Trích lập & Chi phí rủi ro
    "trích lập dự phòng đột biến": -0.90,
    "trích lập dự phòng lớn": -0.85,
    "trích lập lớn": -0.75,
    "tăng trích lập dự phòng": -0.75,
    "chi phí dự phòng rủi ro tăng vọt": -0.90,
    "dự phòng rủi ro tăng": -0.70,
    "bào mòn lợi nhuận": -0.85,
    
    # Nhóm Vi phạm Pháp lý & Sai phạm
    "thanh tra sai phạm": -0.95,
    "bị thanh tra": -0.80,
    "khởi tố": -1.00,
    "bị khởi tố": -1.00,
    "bắt tạm giam": -1.00,
    "sai phạm nghiêm trọng": -0.95,
    "vi phạm quy định": -0.80,
    "xử phạt vi phạm": -0.80,
    "bị phạt": -0.70,
    
    # Nhóm Suy giảm Lợi nhuận & Chỉ số
    "lợi nhuận sụt giảm mạnh": -0.90,
    "lợi nhuận sụt giảm": -0.75,
    "lỗ ròng": -0.95,
    "thua lỗ": -0.90,
    "suy giảm nim": -0.80,
    "nim thu hẹp": -0.75,
    "casa sụt giảm": -0.75,
    "sụt giảm huy động": -0.70,
    "vi phạm tỷ lệ an toàn vốn": -0.90,
    "hạ bậc tín nhiệm": -0.85,
    "cảnh báo rủi ro": -0.70,
    
    # Từ ngữ tiêu cực bổ trợ
    "khó khăn": -0.40,
    "sụt giảm": -0.50,
    "bất lợi": -0.50,
    "nguy cơ": -0.50,
    "áp lực": -0.45,
    "tiêu cực": -0.50
}

# Tập từ phủ định (inverts sentiment)
NEGATION_WORDS: Set[str] = {
    "không", "chưa", "chẳng", "không có", "không còn", "tránh", "ngăn chặn", "kiểm soát được"
}

# Tập từ cường hóa (intensifiers)
INTENSIFIERS: Dict[str, float] = {
    "kỷ lục": 1.4,
    "đột biến": 1.35,
    "bứt phá": 1.3,
    "vượt bậc": 1.3,
    "mạnh mẽ": 1.25,
    "rất": 1.2,
    "nghiêm trọng": 1.4,
    "tăng vọt": 1.35,
    "nặng nề": 1.35,
    "sâu": 1.25
}


@dataclass
class SentimentResult:
    score: float
    label: str  # 'POSITIVE', 'NEUTRAL', 'NEGATIVE'
    confidence: float
    activated_keywords: List[Tuple[str, float]] = field(default_factory=list)


class BankingSentimentScorer:
    """Động cơ tính điểm cảm xúc tài chính ngân hàng Việt Nam chuyên sâu."""

    def __init__(self):
        # Biên dịch regex tìm kiếm cụm từ ngữ nghĩa
        # Sắp xếp các cụm từ dài lên trước để match tham lam (greedy match)
        sorted_pos = sorted(BANKING_POSITIVE_LEXICON.keys(), key=len, reverse=True)
        sorted_neg = sorted(BANKING_NEGATIVE_LEXICON.keys(), key=len, reverse=True)
        self.pos_patterns = [(p, re.compile(r"\b" + re.escape(p) + r"\b", re.IGNORECASE)) for p in sorted_pos]
        self.neg_patterns = [(p, re.compile(r"\b" + re.escape(p) + r"\b", re.IGNORECASE)) for p in sorted_neg]

    def _extract_context_window(self, text: str, target_ticker: Optional[str]) -> str:
        """Trích xuất cửa sổ ngữ cảnh +-2 câu bao quanh mã ngân hàng mục tiêu (Aspect-Based).
        
        Áp dụng Clause Segmentation khi có liên từ tương phản và loại bỏ nhiễm chéo từ đối thủ (Bẫy 2).
        """
        if not target_ticker:
            return text

        target_ticker_upper = target_ticker.upper()
        target_aliases = {target_ticker.lower()}
        meta = BANK_METADATA_REGISTRY.get(target_ticker_upper)
        if meta and isinstance(meta, dict):
            for b in meta.get("brand_names", []):
                target_aliases.add(b.lower())
            for l in meta.get("legal_names", []):
                target_aliases.add(l.lower())

        # Danh sách định danh của các ngân hàng đối thủ
        other_bank_aliases: Set[str] = set()
        for tk, bmeta in BANK_METADATA_REGISTRY.items():
            if tk != target_ticker_upper:
                other_bank_aliases.add(tk.lower())
                if isinstance(bmeta, dict):
                    for b in bmeta.get("brand_names", []):
                        if len(b) > 2:
                            other_bank_aliases.add(b.lower())

        # Tách văn bản thành các câu độc lập
        raw_sentences = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", text) if s.strip()]
        if not raw_sentences:
            return text

        matched_indices: List[int] = []
        for idx, s in enumerate(raw_sentences):
            s_lower = s.lower()
            if any(alias in s_lower for alias in target_aliases):
                matched_indices.append(idx)

        if not matched_indices:
            # Không tìm thấy trực tiếp trong câu -> trả về 5 câu đầu (tiêu đề + mở bài)
            return " ".join(raw_sentences[:5])

        contrast_pattern = re.compile(
            r"(?<=\s)(?:trong khi đó|trong khi|ở chiều ngược lại|ngược lại|trái lại)(?=[,\s])",
            re.IGNORECASE,
        )

        refined_sentences: List[str] = []
        for idx in matched_indices:
            s = raw_sentences[idx]
            s_lower = s.lower()
            has_other = any(re.search(r"\b" + re.escape(o) + r"\b", s_lower) for o in other_bank_aliases)
            if has_other and contrast_pattern.search(s):
                clauses = contrast_pattern.split(s)
                target_clauses = [c for c in clauses if any(a in c.lower() for a in target_aliases)]
                if target_clauses:
                    refined_sentences.append(" ".join(target_clauses))
                else:
                    refined_sentences.append(s)
            else:
                refined_sentences.append(s)

        # Mở rộng cửa sổ lân cận +-2 câu, loại bỏ các câu nói riêng về ngân hàng đối thủ
        selected_neighbor_indices: Set[int] = set()
        for idx in matched_indices:
            for offset in (-2, -1, 1, 2):
                target_idx = idx + offset
                if 0 <= target_idx < len(raw_sentences) and target_idx not in matched_indices:
                    neigh_s = raw_sentences[target_idx].lower()
                    has_other_bank = any(re.search(r"\b" + re.escape(o) + r"\b", neigh_s) for o in other_bank_aliases)
                    if not has_other_bank:
                        selected_neighbor_indices.add(target_idx)

        all_parts = refined_sentences + [raw_sentences[i] for i in sorted(selected_neighbor_indices)]
        return " ".join(all_parts)

    def score_text(self, text: str, target_ticker: Optional[str] = None) -> SentimentResult:
        """Tính điểm cảm xúc cho một đoạn văn bản theo ticker mục tiêu."""
        if not text or not text.strip():
            return SentimentResult(score=0.0, label="NEUTRAL", confidence=0.0)

        # 1. Trích xuất cửa sổ ngữ cảnh Aspect-Based
        window_text = self._extract_context_window(text, target_ticker)
        window_lower = window_text.lower()

        raw_scores: List[float] = []
        activated: List[Tuple[str, float]] = []

        # 2. Quét từ khóa Tích cực
        for phrase, pattern in self.pos_patterns:
            for match in pattern.finditer(window_lower):
                base_val = BANKING_POSITIVE_LEXICON[phrase]
                start_pos = match.start()
                
                # Kiểm tra tiền ngữ 50 ký tự phía trước (từ phủ định / từ cường hóa)
                prefix = window_lower[max(0, start_pos - 40):start_pos]
                multiplier = 1.0
                
                # Phủ định -> Đảo chiều cảm xúc
                if any(neg in prefix for neg in NEGATION_WORDS):
                    multiplier = -0.75
                # Cường hóa -> Tăng cường độ
                for intens, factor in INTENSIFIERS.items():
                    if intens in prefix:
                        multiplier *= factor
                        break

                final_val = base_val * multiplier
                raw_scores.append(final_val)
                activated.append((phrase, round(final_val, 3)))

        # 3. Quét từ khóa Tiêu cực
        for phrase, pattern in self.neg_patterns:
            for match in pattern.finditer(window_lower):
                base_val = BANKING_NEGATIVE_LEXICON[phrase]
                start_pos = match.start()
                prefix = window_lower[max(0, start_pos - 40):start_pos]
                multiplier = 1.0

                # Phủ định tiêu cực -> Chuyển thành trung tính hoặc hơi tích cực
                if any(neg in prefix for neg in NEGATION_WORDS):
                    multiplier = -0.5
                for intens, factor in INTENSIFIERS.items():
                    if intens in prefix:
                        multiplier *= factor
                        break

                final_val = base_val * multiplier
                raw_scores.append(final_val)
                activated.append((phrase, round(final_val, 3)))

        # 4. Tính điểm chuẩn hóa Bounded [-1.0, 1.0]
        if not raw_scores:
            return SentimentResult(score=0.0, label="NEUTRAL", confidence=0.2)

        n = len(raw_scores)
        sum_score = sum(raw_scores)
        
        # Bounded normalization qua hyperbolic tangent tanh
        scaled_sum = sum_score / max(1.0, math.sqrt(n))
        normalized_score = math.tanh(scaled_sum)
        normalized_score = round(max(-1.0, min(1.0, normalized_score)), 4)

        # 5. Phân loại nhãn theo ngưỡng cắt tiêu chuẩn
        if normalized_score > 0.15:
            label = "POSITIVE"
        elif normalized_score < -0.15:
            label = "NEGATIVE"
        else:
            label = "NEUTRAL"

        # 6. Tính độ tin cậy [0.0, 1.0]
        confidence = min(1.0, 0.40 + 0.50 * abs(normalized_score) + 0.10 * min(1.0, n / 4.0))
        confidence = round(confidence, 3)

        return SentimentResult(
            score=normalized_score,
            label=label,
            confidence=confidence,
            activated_keywords=activated
        )

    def score_batch(self, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Chấm điểm danh sách bài báo theo lô."""
        results: List[Dict[str, Any]] = []
        for r in records:
            title = str(r.get("title", ""))
            content = str(r.get("content", ""))
            summary = str(r.get("summary", ""))
            full_text = f"{title}. {summary}. {content}"
            ticker = r.get("primary_ticker") or r.get("symbol")

            res = self.score_text(full_text, target_ticker=ticker)
            item = dict(r)
            item["sentiment_score"] = res.score
            item["sentiment_label"] = res.label
            item["sentiment_confidence"] = res.confidence
            results.append(item)
        return results

    def run_scoring_pipeline(self, db_path: Optional[str] = None, limit: Optional[int] = None, batch_size: int = 5000) -> Dict[str, Any]:
        """Chạy pipeline chấm điểm 23.935 bài báo định lượng và cập nhật vào SQLite news."""
        if db_path is None:
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            db_path = os.path.join(project_root, "data", "_catalog_and_state", "operational_db", "banking_database.sqlite")

        conn = sqlite3.connect(db_path)
        cur = conn.cursor()

        # Kiểm tra và thêm cột nếu chưa có trong bảng news
        cur.execute("PRAGMA table_info(news)")
        cols = {row[1] for row in cur.fetchall()}
        for new_col in ["sentiment_score REAL", "sentiment_label TEXT", "sentiment_confidence REAL"]:
            col_name = new_col.split()[0]
            if col_name not in cols:
                cur.execute(f"ALTER TABLE news ADD COLUMN {new_col}")
        conn.commit()

        # Đọc các bài báo chuẩn định lượng is_quant_relevant = 1
        query = "SELECT _id, title, summary, content, primary_ticker FROM news WHERE is_quant_relevant = 1"
        if limit:
            cur.execute(query + " LIMIT ?", (int(limit),))
        else:
            cur.execute(query)
        rows = cur.fetchall()

        logger.info("Bắt đầu chấm điểm cảm xúc cho %d bài báo chuẩn định lượng...", len(rows))
        records = [
            {"_id": r[0], "title": r[1] or "", "summary": r[2] or "", "content": r[3] or "", "primary_ticker": r[4]}
            for r in rows
        ]

        scored_records = self.score_batch(records)

        # Cập nhật theo batch vào SQLite
        update_tuples = [
            (s["sentiment_score"], s["sentiment_label"], s["sentiment_confidence"], s["_id"])
            for s in scored_records
        ]

        cur.executemany("""
            UPDATE news 
            SET sentiment_score = ?, sentiment_label = ?, sentiment_confidence = ?
            WHERE _id = ?
        """, update_tuples)
        conn.commit()
        conn.close()

        # Thống kê phân bổ kết quả
        pos_cnt = sum(1 for s in scored_records if s["sentiment_label"] == "POSITIVE")
        neg_cnt = sum(1 for s in scored_records if s["sentiment_label"] == "NEGATIVE")
        neu_cnt = sum(1 for s in scored_records if s["sentiment_label"] == "NEUTRAL")

        metrics = {
            "total_scored": len(scored_records),
            "positive_count": pos_cnt,
            "negative_count": neg_cnt,
            "neutral_count": neu_cnt,
            "positive_pct": round(pos_cnt / len(scored_records) * 100, 2) if scored_records else 0.0,
            "negative_pct": round(neg_cnt / len(scored_records) * 100, 2) if scored_records else 0.0,
            "neutral_pct": round(neu_cnt / len(scored_records) * 100, 2) if scored_records else 0.0,
        }
        logger.info("Hoàn tất chấm điểm: %s", metrics)
        return metrics


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    scorer = BankingSentimentScorer()
    print("BankingSentimentScorer initialized successfully.")
