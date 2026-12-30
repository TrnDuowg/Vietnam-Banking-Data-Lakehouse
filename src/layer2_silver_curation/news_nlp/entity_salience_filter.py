"""Mô hình Phễu Lai Lọc Rác Định lượng (Entity Salience Filter) & Khử trùng lặp SimHash 64-bit.

Tuân thủ nghiêm ngặt DATA_SOURCES_AND_INGESTION_SPEC.md v6.0 (Mục 3.3.4, 3.3.5, 3.3.6) & Bẫy 1, Bẫy 3:
1. Thuật toán SimHash 64-bit khử trùng lặp bản sao liên báo (Near-Duplicate Syndication >= 85%).
2. Mô hình Phễu Lai (Cascade Hybrid):
    - Tầng 1: Heuristic Fast-Filter (Vị trí, Tần suất, Độ phân bổ, Đồng xuất hiện từ khóa tài chính).
    - Tầng 2: Phân tích vai trò Cú pháp SVO (Ngân hàng là Chủ ngữ của hành động tài chính).
3. Gán cờ `is_quant_relevant = True` với ngưỡng Salience Score >= 0.45 để loại bỏ tag rác SEO.
"""

import re
import math
import hashlib
from typing import List, Dict, Any, Optional, Set, Tuple
from src.layer2_silver_curation.news_nlp.ticker_matcher import TickerMatcher, BANK_METADATA_REGISTRY


# Tập từ khóa hành động tài chính (SVO Action Verbs)
FINANCIAL_ACTION_VERBS = [
    "công bố", "bứt phá", "đạt", "ghi nhận", "tăng trưởng", "ký kết", 
    "phát hành", "chi trả", "thông qua", "bổ nhiệm", "giảm", "tăng", 
    "mở rộng", "trích lập", "bán", "mua", "thoái vốn", "chào bán", "phê duyệt"
]

# Tập từ khóa chỉ số và nghiệp vụ định lượng tài chính ngân hàng
QUANT_METRIC_KEYWORDS = [
    "lợi nhuận", "lãi ròng", "nợ xấu", "tín dụng", "tiền gửi", "casa", 
    "nim", "lãi suất", "trích lập dự phòng", "cổ tức", "đhcđ", "đại hội cổ đông", 
    "tăng vốn", "trái phiếu", "car", "tổng tài sản", "doanh thu", "hđqt", 
    "bctc", "kết quả kinh doanh", "báo cáo tài chính", "quy mô", "thanh khoản"
]

# Từ khóa nhận diện rác SEO/Tag chân trang
SEO_TAG_INDICATORS = [
    "từ khóa liên quan", "tag:", "tags:", "thẻ:", "chủ đề:", "#"
]

_HTML_PREFIX_STICKY_RE = re.compile(
    r"^(TRỰC TIẾP|TIN NÓNG|VIDEO|ẢNH|PHOTO|INFOGRAPHIC)\s*(?=[A-ZĐÁÀẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬÉÈẺẼẸÊẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÚÙỦŨỤƯỨỪỬỮỰÝỲỶỸỴ0-9])"
)
_SECTOR_WIDE_TITLE_RE = re.compile(
    r"(top\s*\d+\s*ngân hàng|28\s*ngân hàng|27\s*ngân hàng|các\s*ngân hàng|toàn\s*ngành\s*ngân hàng|hệ thống\s*ngân hàng|nhóm\s*ngân hàng|big\s*4)",
    re.IGNORECASE,
)


def clean_news_headline(text: Optional[str]) -> str:
    """Loại bỏ tiền tố HTML dính chữ (TRỰC TIẾP..., VIDEO..., ẢNH...) khỏi tiêu đề/tóm tắt."""
    if not text:
        return ""
    cleaned = _HTML_PREFIX_STICKY_RE.sub("", str(text).strip())
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def is_sector_wide_headline(title: str, matched_tickers: Optional[List[str]] = None) -> bool:
    """Trả về True nếu bài báo đề cập >= 3 ngân hàng hoặc mang tính tổng hợp toàn ngành."""
    if matched_tickers and len(set(matched_tickers)) >= 3:
        return True
    return bool(_SECTOR_WIDE_TITLE_RE.search(title or ""))

VIETNAMESE_STOPWORDS = {
    "vừa", "về", "việc", "bằng", "với", "là", "để", "vào", "lên", "tới", 
    "hơn", "từ", "cho", "này", "các", "của", "được", "có", "ở", "do", 
    "và", "sẽ", "đã", "khi", "những", "sau", "trước", "như", "theo"
}

# Từ khóa nhận diện tin an ninh trật tự / án điểm / lừa đảo chuyển tiền
CRIME_INCIDENT_BLACKLIST = [
    "công an", "lừa đảo", "chiếm đoạt", "cây atm", "chuyển khoản nhầm",
    "rơi tiền", "xác minh giao dịch", "tạm giam", "đánh bạc", "đối tượng",
    "khởi tố vụ án", "bắt giữ", "bắt giam"
]

CORE_LEADERSHIP_EXEMPTIONS = [
    "chủ tịch", "hđqt", "tổng giám đốc", "nguyên chủ tịch", "lãnh đạo", "ban điều hành"
]

# Danh sách đen nhận diện tin PR tiếp thị bán lẻ / tiêu dùng / giải trí / thủ tục hành chính
CONSUMER_PR_BLACKLIST = [
    "myshop", "khuyến mại", "khuyến mãi", "mở thẻ nhận", "mở thẻ tặng", "trúng thưởng", 
    "tri ân khách hàng", "giải chạy", "marathon", "trao quà", "từ thiện", "hộ kinh doanh", 
    "gói tài khoản", "ưu đãi lãi suất vay", "bốc thăm", "quà tặng", "lễ hội", "roadshow", 
    "chuỗi cửa hàng", "chương trình ưu đãi", "cẩm nang", "mẹo chi tiêu", "mua sắm", 
    "shopping", "hoàn tiền", "voucher", "cashback", "quán nhà haha", "bộ sưu tập thiết kế thẻ", 
    "nghệ sĩ", "chương trình âm nhạc", "concert", "sao kê từ thiện", "thay đổi địa điểm hoạt động",
    "khai trương phòng giao dịch", "khai trương chi nhánh", "thông báo nghỉ lễ", "lịch nghỉ tết",
    "thông báo giao dịch", "chấm dứt hoạt động phòng giao dịch", "vinh danh thương hiệu mạnh",
    "thương hiệu tiêu biểu", "nơi làm việc tốt nhất", "top 100 nơi làm việc"
]

# Tập từ khóa chỉ dấu thị trường vốn & định lượng tài chính chứng khoán bắt buộc
FINANCIAL_EQUITY_INDICATORS = [
    "lợi nhuận", "lãi ròng", "nợ xấu", "tín dụng", "tiền gửi", "casa", "nim", "lãi suất", 
    "dự phòng", "cổ tức", "đhcđ", "đại hội", "tăng vốn", "trái phiếu", "car", "tổng tài sản", 
    "doanh thu", "hđqt", "chủ tịch", "tổng giám đốc", "bctc", "kết quả kinh doanh", 
    "báo cáo tài chính", "thanh khoản", "tự doanh", "khối ngoại", "mua ròng", "bán ròng", 
    "thị giá", "cổ phiếu", "vn-index", "vnindex", "định giá", "p/e", "p/b", "vốn hóa", 
    "tăng trưởng", "khoản vay", "huy động vốn", "phát hành", "thoái vốn", "sáp nhập", "m&a", 
    "jbic", "ifc", "adb", "xếp hạng tín nhiệm", "moody", "s&p", "fitch", "ngân hàng nhà nước", 
    "nhnn", "room tín dụng", "nguồn vốn", "tài trợ", "cắt lỗ", "chốt lời", "khuyến nghị"
]


class SimHash64:
    """Thuật toán SimHash 64-bit phát hiện văn bản tương đồng (Near-Duplicate Syndication)."""

    def __init__(self, f_bits: int = 64):
        self.f_bits = f_bits

    def _extract_features(self, text: str) -> Dict[str, int]:
        """Trích xuất unigrams và bigrams loại bỏ từ dừng và đếm tần suất làm trọng số."""
        cleaned = re.sub(r"[^\w\sà-ỹÀ-Ỹ]", " ", text.lower())
        words = [w for w in cleaned.split() if len(w) > 1 and w not in VIETNAMESE_STOPWORDS]
        if not words:
            return {}

        features: Dict[str, int] = {}
        # 1. Unigrams
        for w in words:
            features[w] = features.get(w, 0) + 1

        # 2. Bigrams
        for i in range(len(words) - 1):
            bi = f"{words[i]}_{words[i+1]}"
            features[bi] = features.get(bi, 0) + 1

        return features

    def compute_hash(self, text: str) -> int:
        """Tính toán mã băm SimHash 64-bit có trọng số tần suất."""
        features = self._extract_features(text)
        if not features:
            return 0

        v = [0] * self.f_bits
        for feature, weight in features.items():
            # Băm MD5 lấy 64-bit đầu
            md5_digest = hashlib.md5(feature.encode("utf-8")).digest()
            h64 = int.from_bytes(md5_digest[:8], byteorder="big")

            for i in range(self.f_bits):
                if (h64 >> i) & 1:
                    v[i] += weight
                else:
                    v[i] -= weight

        fingerprint = 0
        for i in range(self.f_bits):
            if v[i] > 0:
                fingerprint |= (1 << i)

        return fingerprint

    def hamming_distance(self, hash1: int, hash2: int) -> int:
        """Tính khoảng cách Hamming giữa hai mã SimHash 64-bit."""
        x = hash1 ^ hash2
        return bin(x).count("1")

    def similarity(self, hash1: int, hash2: int) -> float:
        """Tính độ tương đồng chuẩn hóa giữa hai mã SimHash [0.0 -> 1.0]."""
        dist = self.hamming_distance(hash1, hash2)
        return 1.0 - (dist / float(self.f_bits))

    def is_near_duplicate(self, hash1: int, hash2: int, threshold: float = 0.85) -> bool:
        """Kiểm tra hai bài báo có phải bản sao chép liên trang hay không."""
        return self.similarity(hash1, hash2) >= threshold


class EntitySalienceFilter:
    """Mô hình Phễu Lai tính toán Entity Salience Score và sàng lọc tin tức định lượng."""

    def __init__(self, threshold: float = 0.45):
        self.threshold = threshold
        self.ticker_matcher = TickerMatcher()
        self.simhash = SimHash64()

    def _calculate_position_feature(self, title: str, content: str, ticker: str) -> float:
        """F_position: Vị trí xuất hiện đầu tiên của thực thể [0.0 -> 1.0]."""
        # 1. Có trong tiêu đề -> Điểm tối đa 1.0
        title_mentions = self.ticker_matcher.extract_tickers(title=title)
        if ticker in title_mentions:
            return 1.0

        if not content:
            return 0.0

        # 2. Tìm vị trí xuất hiện đầu tiên trong body
        content_lower = content.lower()
        earliest_pos = len(content_lower)
        regex_list = self.ticker_matcher._patterns.get(ticker, [])
        for r in regex_list:
            m = r.search(content_lower)
            if m and m.start() < earliest_pos:
                earliest_pos = m.start()

        if earliest_pos == len(content_lower):
            return 0.0

        ratio = earliest_pos / float(len(content_lower))
        if ratio <= 0.15:
            return 0.85
        elif ratio <= 0.40:
            return 0.60
        elif ratio <= 0.70:
            return 0.35
        else:
            return 0.10

    def _calculate_frequency_feature(self, content: str, ticker: str) -> float:
        """F_frequency: Tần suất nhắc đến thực thể ngân hàng so với tổng từ."""
        if not content:
            return 0.0
        words = content.split()
        total_words = len(words)
        if total_words == 0:
            return 0.0

        counts = self.ticker_matcher.count_ticker_mentions(content).get(ticker, 0)
        if counts == 0:
            return 0.0

        # Chuẩn hóa logarit để không bị chi phối bởi độ dài bài viết
        log_scale = max(1.0, math.log2(total_words))
        norm_freq = (counts / log_scale) * 1.8
        return min(1.0, max(0.0, norm_freq))

    def _calculate_dispersion_feature(self, content: str, ticker: str) -> float:
        """F_dispersion: Độ phân bổ các lần nhắc xuyên suốt các đoạn văn."""
        if not content:
            return 0.0
        paragraphs = [p.strip() for p in content.split("\n") if len(p.strip()) > 30]
        if not paragraphs:
            return 0.2

        mention_paras = 0
        patterns = self.ticker_matcher._patterns.get(ticker, [])
        for p in paragraphs:
            p_lower = p.lower()
            if any(pat.search(p_lower) for pat in patterns):
                mention_paras += 1

        return min(1.0, mention_paras / float(len(paragraphs)))

    def _calculate_cooccurrence_feature(self, content: str, ticker: str) -> float:
        """F_cooc: Mức độ đồng xuất hiện với từ khóa tài chính định lượng trong cửa sổ hẹp (+/- 10 từ)."""
        if not content:
            return 0.0
        content_lower = content.lower()

        # Kiểm tra sự xuất hiện của các từ khóa tài chính
        found_metrics = [k for k in QUANT_METRIC_KEYWORDS if k in content_lower]
        if not found_metrics:
            return 0.0
        metric_score = min(1.0, len(found_metrics) / 4.0)

        # Tách token để tính khoảng cách cửa sổ trượt hẹp
        words = content_lower.split()
        if not words:
            return 0.0

        meta = BANK_METADATA_REGISTRY.get(ticker, {})
        bank_terms = [ticker.lower()] + [b.lower() for b in meta.get("brand_names", [])] + [l.lower() for l in meta.get("legal_names", [])]

        # Tìm các vị trí xuất hiện của ngân hàng (hỗ trợ cả cụm từ đa âm tiết như 'mb bank', 'quân đội')
        bank_indices = []
        for term in bank_terms:
            if not term:
                continue
            for match in re.finditer(rf"(?<!\w){re.escape(term)}(?!\w)", content_lower):
                idx = len(content_lower[:match.start()].split())
                bank_indices.append(idx)
        bank_indices = sorted(list(set(bank_indices)))
        if not bank_indices:
            return 0.2 * metric_score

        # Tìm các vị trí xuất hiện của từ khóa tài chính (hỗ trợ cụm từ đa âm tiết như 'lợi nhuận', 'nợ xấu')
        metric_indices = []
        for metric in found_metrics:
            if not metric:
                continue
            for match in re.finditer(rf"(?<!\w){re.escape(metric)}(?!\w)", content_lower):
                idx = len(content_lower[:match.start()].split())
                metric_indices.append(idx)
        metric_indices = sorted(list(set(metric_indices)))
        if not metric_indices:
            return 0.2 * metric_score

        # Kiểm tra khoảng cách hẹp <= 10 từ và không chứa từ bổ nghĩa tiêu cực
        negative_modifiers = {"phi pháp", "lừa đảo", "bất chính", "chiếm đoạt", "đối tượng"}
        valid_cooc_count = 0
        for b_idx in bank_indices:
            for m_idx in metric_indices:
                dist = abs(b_idx - m_idx)
                if dist <= 10:
                    start_w = min(b_idx, m_idx)
                    end_w = max(b_idx, m_idx) + 1
                    window_text = " ".join(words[start_w:end_w])
                    if not any(neg in window_text for neg in negative_modifiers):
                        valid_cooc_count += 1
                        break

        cooc_ratio = min(1.0, valid_cooc_count / float(max(1, len(bank_indices))))
        return 0.5 * metric_score + 0.5 * cooc_ratio

    def _check_svo_subject_role(self, title: str, content: str, ticker: str) -> float:
        """Phân tích vai trò Cú pháp SVO: Ngân hàng có là Chủ ngữ hành động hay không?"""
        combined = f"{title}\n{content}"
        meta = BANK_METADATA_REGISTRY.get(ticker, {})
        names = [ticker.lower()] + meta.get("brand_names", [])

        # Kiểm tra pattern: <Tên ngân hàng> + [từ đệm] + <Hành động tài chính>
        verbs_pattern = "|".join([re.escape(v) for v in FINANCIAL_ACTION_VERBS])
        for name in names:
            pattern = rf"(?:\b){re.escape(name)}\s+(?:vừa\s+|đã\s+|tiếp tục\s+|chủ động\s+)?({verbs_pattern})"
            if re.search(pattern, combined, re.IGNORECASE):
                return 0.15  # Tăng điểm nếu là Chủ ngữ hành động

        return 0.0

    def _detect_seo_spam_penalty(self, content: str, ticker: str) -> float:
        """Phát hiện bài viết rác SEO: Chỉ nhắc thực thể ở các dòng hashtag chân trang."""
        if not content:
            return 0.0
        lines = [line.strip().lower() for line in content.split("\n") if line.strip()]
        if not lines:
            return 0.0

        # Kiểm tra 2 dòng cuối bài
        tail_lines = " ".join(lines[-2:])
        body_lines = " ".join(lines[:-2]) if len(lines) > 2 else ""

        ticker_in_tail = ticker in self.ticker_matcher.extract_tickers(content=tail_lines)
        ticker_in_body = ticker in self.ticker_matcher.extract_tickers(content=body_lines)

        # Nếu chỉ có ở đuôi bài kèm chỉ dấu hashtag
        if ticker_in_tail and not ticker_in_body:
            if any(ind in tail_lines for ind in SEO_TAG_INDICATORS):
                return -0.30  # Phạt nặng bài SEO Spam

        return 0.0

    def _detect_crime_blotter_penalty(self, title: str, content: str) -> float:
        """Phạt cực nặng các tin án điểm, lừa đảo chuyển khoản, nhặt tiền cây ATM."""
        combined_lower = f"{title}\n{content}".lower()
        title_lower = title.lower()

        # Kiểm tra nếu tiêu đề hoặc nội dung chứa từ khóa hình sự / an ninh trật tự
        has_crime = any(k in title_lower for k in CRIME_INCIDENT_BLACKLIST) or (
            sum(1 for k in CRIME_INCIDENT_BLACKLIST if k in combined_lower) >= 2
        )
        if has_crime:
            # Miễn trừ nếu là án lớn liên quan trực tiếp đến nhân sự lãnh đạo ngân hàng
            has_leadership = any(k in title_lower for k in CORE_LEADERSHIP_EXEMPTIONS)
            if not has_leadership:
                return -0.60  # Phạt nặng triệt tiêu hoàn toàn điểm định lượng
        return 0.0

    def _detect_consumer_pr_penalty(self, title: str, content: str) -> float:
        """Phát hiện bài viết PR tiếp thị tiêu dùng / bán lẻ / thủ tục hành chính không phục vụ đầu tư."""
        from src.layer2_silver_curation.news_nlp.news_rules import classify_noise_reason

        title_lower = (title or "").lower()
        combined_lower = f"{title_lower}\n{(content or '').lower()}"

        # 1. Kiểm tra qua lõi dùng chung `news_rules.py` (Single Source of Truth) + blacklist lịch sử
        noise_reason = classify_noise_reason(title or "", content or "")
        is_unified_pr = noise_reason in {
            "CONSUMER_PR_MARKETING_NOISE",
            "DAILY_FX_RATE_TABLE_SPAM",
            "DAILY_DEPOSIT_RATE_TABLE_SPAM",
        }
        has_pr_title = any(kw in title_lower for kw in CONSUMER_PR_BLACKLIST)
        pr_matches_count = sum(1 for kw in CONSUMER_PR_BLACKLIST if kw in combined_lower)

        if is_unified_pr or has_pr_title or pr_matches_count >= 2:
            # Miễn trừ nếu tiêu đề có các sự kiện vốn trọng yếu (chỉ áp dụng khi không phải spam bảng lãi suất/tỷ giá ngày)
            if noise_reason in {"DAILY_FX_RATE_TABLE_SPAM", "DAILY_DEPOSIT_RATE_TABLE_SPAM"}:
                return -0.70
            major_capital_exemptions = [
                "bctc", "kết quả kinh doanh", "báo cáo tài chính", "lợi nhuận", "cổ tức",
                "tăng vốn", "phát hành", "thoái vốn", "triệu usd", "tỷ usd", "m&a"
            ]
            has_major_event = any(ex in title_lower for ex in major_capital_exemptions)
            if not has_major_event:
                return -0.70  # Phạt phủ quyết bài viết PR bán lẻ / tiếp thị tiêu dùng
        return 0.0

    def _check_financial_equity_relevance(self, title: str, content: str) -> bool:
        """Kiểm tra bài viết có chứa chỉ dấu tài chính / chứng khoán định lượng cốt lõi hay không."""
        combined_lower = f"{title or ''}\n{content or ''}".lower()
        return any(ind in combined_lower for ind in FINANCIAL_EQUITY_INDICATORS)

    def calculate_salience(self, title: str, content: str, ticker: str) -> float:
        """Tính toán Entity Salience Score cho một mã ngân hàng cụ thể."""
        f_pos = self._calculate_position_feature(title, content, ticker)
        f_freq = self._calculate_frequency_feature(content, ticker)
        f_disp = self._calculate_dispersion_feature(content, ticker)
        f_cooc = self._calculate_cooccurrence_feature(content, ticker)

        # Công thức chuẩn hóa trọng số
        base_score = 0.35 * f_pos + 0.25 * f_freq + 0.20 * f_disp + 0.20 * f_cooc

        # Tầng 2: SVO Boost, SEO Spam Penalty, Crime Blotter Penalty và PR Penalty
        svo_boost = self._check_svo_subject_role(title, content, ticker)
        seo_penalty = self._detect_seo_spam_penalty(content, ticker)
        crime_penalty = self._detect_crime_blotter_penalty(title, content)
        pr_penalty = self._detect_consumer_pr_penalty(title, content)
        has_equity_indicator = self._check_financial_equity_relevance(title, content)

        # Quyền phủ quyết cứng (Hard Veto): Án điểm, SEO spam hoặc PR tiêu dùng loại bỏ trực tiếp về 0.0
        if crime_penalty < 0 or seo_penalty < 0 or pr_penalty < 0 or not has_equity_indicator:
            return 0.0

        final_score = base_score + svo_boost
        return max(0.0, min(1.0, round(final_score, 4)))

    def evaluate_article(self, title: str, content: str, ticker: Optional[str] = None) -> Dict[str, Any]:
        """Đánh giá toàn diện bài viết qua Phễu Lai.
        
        Returns:
            Dict chứa kết quả chấm điểm, cờ `is_quant_relevant` và chi tiết đặc trưng.
        """
        title = title or ""
        content = content or ""

        # Nếu chưa chỉ định ticker, tìm Primary Ticker
        target_ticker = ticker or self.ticker_matcher.match_primary_ticker(title, content)
        if not target_ticker:
            return {
                "ticker": None,
                "salience_score": 0.0,
                "is_quant_relevant": False,
                "filter_stage": "REJECTED_NO_TICKER",
                "features": {}
            }

        f_pos = self._calculate_position_feature(title, content, target_ticker)
        f_freq = self._calculate_frequency_feature(content, target_ticker)
        f_disp = self._calculate_dispersion_feature(content, target_ticker)
        f_cooc = self._calculate_cooccurrence_feature(content, target_ticker)
        svo_boost = self._check_svo_subject_role(title, content, target_ticker)
        seo_penalty = self._detect_seo_spam_penalty(content, target_ticker)
        crime_penalty = self._detect_crime_blotter_penalty(title, content)
        pr_penalty = self._detect_consumer_pr_penalty(title, content)
        has_equity_indicator = self._check_financial_equity_relevance(title, content)

        raw_score = 0.35 * f_pos + 0.25 * f_freq + 0.20 * f_disp + 0.20 * f_cooc

        # Quyền phủ quyết (Hard Veto): Án điểm, SEO Spam, PR Tiếp thị tiêu dùng hoặc Phi tài chính bị loại bỏ tuyệt đối
        if crime_penalty < 0:
            is_relevant = False
            salience_score = 0.0
            stage = "REJECTED_CRIME_BLOTTER"
        elif seo_penalty < 0:
            is_relevant = False
            salience_score = 0.0
            stage = "REJECTED_HEURISTIC"
        elif pr_penalty < 0:
            is_relevant = False
            salience_score = 0.0
            stage = "REJECTED_CONSUMER_PR"
        elif not has_equity_indicator:
            is_relevant = False
            salience_score = 0.0
            stage = "REJECTED_NON_QUANT"
        else:
            final_score = raw_score + svo_boost
            salience_score = max(0.0, min(1.0, round(final_score, 4)))
            is_relevant = salience_score >= self.threshold
            stage = "PASSED_SILVER" if is_relevant else "REJECTED_SALIENCE"

        return {
            "ticker": target_ticker,
            "salience_score": salience_score,
            "is_quant_relevant": is_relevant,
            "filter_stage": stage,
            "features": {
                "f_position": round(f_pos, 4),
                "f_frequency": round(f_freq, 4),
                "f_dispersion": round(f_disp, 4),
                "f_cooc": round(f_cooc, 4),
                "svo_boost": round(svo_boost, 4),
                "seo_penalty": round(seo_penalty, 4),
                "crime_penalty": round(crime_penalty, 4),
                "pr_penalty": round(pr_penalty, 4),
                "has_equity_indicator": has_equity_indicator
            }
        }

