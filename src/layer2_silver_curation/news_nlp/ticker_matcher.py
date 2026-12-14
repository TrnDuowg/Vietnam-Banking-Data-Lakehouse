"""Nhận diện mã cổ phiếu ngân hàng trong tiêu đề và nội dung bài báo.

Tuân thủ Hợp đồng dữ liệu và Đặc tả DATA_SOURCES_AND_INGESTION_SPEC.md v6.0:
- Hỗ trợ toàn diện 27 ngân hàng niêm yết tại Việt Nam (17 HOSE, 2 HNX, 8 UPCoM).
- Áp dụng ma trận nhận diện 3 tầng danh xưng:
    1. Mã cổ phiếu (Ticker): VCB, CTG, BID, TCB, MBB...
    2. Tên thương mại (Brand name): Vietcombank, VietinBank, Techcombank, MB Bank...
    3. Tên pháp lý (Legal name): Ngân hàng TMCP Ngoại thương Việt Nam...
- Sử dụng Regular Expression với Word Boundary Protection chống nhận diện nhầm chuỗi con.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple


# Từ điển chuẩn hóa 27 ngân hàng Việt Nam
BANK_METADATA_REGISTRY: Dict[str, Dict[str, Any]] = {
    "VCB": {
        "brand_names": ["vietcombank", "vcb"],
        "legal_names": ["ngân hàng tmcp ngoại thương việt nam", "ngân hàng ngoại thương việt nam", "ngân hàng ngoại thương"]
    },
    "BID": {
        "brand_names": ["bidv", "bid"],
        "legal_names": ["ngân hàng tmcp đầu tư và phát triển việt nam", "ngân hàng đầu tư và phát triển việt nam", "ngân hàng đầu tư và phát triển"]
    },
    "CTG": {
        "brand_names": ["vietinbank", "ctg"],
        "legal_names": ["ngân hàng tmcp công thương việt nam", "ngân hàng công thương việt nam", "ngân hàng công thương"]
    },
    "TCB": {
        "brand_names": ["techcombank", "tcb"],
        "legal_names": ["ngân hàng tmcp kỹ thương việt nam", "ngân hàng kỹ thương việt nam", "ngân hàng kỹ thương"]
    },
    "MBB": {
        "brand_names": ["mbbank", "mb bank", "mbb"],
        "legal_names": ["ngân hàng tmcp quân đội", "ngân hàng quân đội"]
    },
    "VPB": {
        "brand_names": ["vpbank", "vp bank", "vpb"],
        "legal_names": ["ngân hàng tmcp việt nam thịnh vượng", "ngân hàng việt nam thịnh vượng"]
    },
    "ACB": {
        "brand_names": ["acb"],
        "legal_names": ["ngân hàng tmcp á châu", "ngân hàng á châu"]
    },
    "STB": {
        "brand_names": ["sacombank", "stb"],
        "legal_names": ["ngân hàng tmcp sài gòn thương tín", "ngân hàng sài gòn thương tín"]
    },
    "HDB": {
        "brand_names": ["hdbank", "hd bank", "hdb"],
        "legal_names": ["ngân hàng tmcp phát triển tp.hcm", "ngân hàng tmcp phát triển thành phố hồ chí minh"]
    },
    "SHB": {
        "brand_names": ["shb"],
        "legal_names": ["ngân hàng tmcp sài gòn - hà nội", "ngân hàng tmcp sài gòn hà nội", "ngân hàng sài gòn hà nội"]
    },
    "LPB": {
        "brand_names": ["lpbank", "lpb", "lienvietpostbank", "lộc phát việt nam"],
        "legal_names": ["ngân hàng tmcp lộc phát việt nam", "ngân hàng tmcp bưu điện liên việt"]
    },
    "TPB": {
        "brand_names": ["tpbank", "tp bank", "tpb"],
        "legal_names": ["ngân hàng tmcp tiên phong", "ngân hàng tiên phong"]
    },
    "VIB": {
        "brand_names": ["vib"],
        "legal_names": ["ngân hàng tmcp quốc tế việt nam", "ngân hàng quốc tế việt nam"]
    },
    "MSB": {
        "brand_names": ["msb", "maritime bank"],
        "legal_names": ["ngân hàng tmcp hàng hải việt nam", "ngân hàng hàng hải việt nam"]
    },
    "OCB": {
        "brand_names": ["ocb"],
        "legal_names": ["ngân hàng tmcp phương đông", "ngân hàng phương đông"]
    },
    "SSB": {
        "brand_names": ["seabank", "sea bank", "ssb"],
        "legal_names": ["ngân hàng tmcp đông nam á", "ngân hàng đông nam á"]
    },
    "EIB": {
        "brand_names": ["eximbank", "eib"],
        "legal_names": ["ngân hàng tmcp xuất nhập khẩu việt nam", "ngân hàng xuất nhập khẩu việt nam"]
    },
    "BAB": {
        "brand_names": ["bac a bank", "baca bank", "bab"],
        "legal_names": ["ngân hàng tmcp bắc á", "ngân hàng bắc á"]
    },
    "NVB": {
        "brand_names": ["ncb", "nvb", "navibank"],
        "legal_names": ["ngân hàng tmcp quốc dân", "ngân hàng quốc dân"]
    },
    "NAB": {
        "brand_names": ["nam a bank", "nama bank", "nab"],
        "legal_names": ["ngân hàng tmcp nam á", "ngân hàng nam á"]
    },
    "BVB": {
        "brand_names": ["bvbank", "bản việt", "bvb", "vietcapital bank"],
        "legal_names": ["ngân hàng tmcp bản việt", "ngân hàng bản việt"]
    },
    "ABB": {
        "brand_names": ["abbank", "ab bank", "abb"],
        "legal_names": ["ngân hàng tmcp an bình", "ngân hàng an bình"]
    },
    "VBB": {
        "brand_names": ["vietbank", "viet bank", "vbb"],
        "legal_names": ["ngân hàng tmcp việt nam thương tín", "ngân hàng việt nam thương tín"]
    },
    "KLB": {
        "brand_names": ["kienlongbank", "kiên long bank", "klb"],
        "legal_names": ["ngân hàng tmcp kiên long", "ngân hàng kiên long"]
    },
    "PGB": {
        "brand_names": ["pgbank", "pg bank", "pgb", "thịnh vượng và phát triển"],
        "legal_names": ["ngân hàng tmcp thịnh vượng và phát triển", "ngân hàng tmcp xăng dầu petrolimex"]
    },
    "SGB": {
        "brand_names": ["saigonbank", "saigon bank", "sgb"],
        "legal_names": ["ngân hàng tmcp sài gòn công thương", "ngân hàng sài gòn công thương"]
    },
    "VAB": {
        "brand_names": ["viet a bank", "vieta bank", "vab"],
        "legal_names": ["ngân hàng tmcp việt á", "ngân hàng việt á"]
    }
}


class TickerMatcher:
    """Nhận diện thực thể mã cổ phiếu ngân hàng trong văn bản tài chính."""

    def __init__(self):
        self._patterns: Dict[str, List[re.Pattern]] = {}
        self._compile_patterns()

    def _compile_patterns(self):
        """Biên dịch Regular Expressions với Word Boundary Protection."""
        for ticker, data in BANK_METADATA_REGISTRY.items():
            patterns = []
            # 1. Ticker pattern: Chỉ khớp khi là từ độc lập hoặc trong ngoặc đơn
            ticker_regex = rf"(?:\b|(?<=[^a-zA-Z0-9]))({re.escape(ticker)})(?=\b|(?=[^a-zA-Z0-9]))"
            patterns.append(re.compile(ticker_regex, re.IGNORECASE))

            # 2. Brand names patterns
            for brand in data.get("brand_names", []):
                brand_regex = rf"(?:\b|(?<=[^a-zA-Z0-9à-ỹÀ-Ỹ]))({re.escape(brand)})(?=\b|(?=[^a-zA-Z0-9à-ỹÀ-Ỹ]))"
                patterns.append(re.compile(brand_regex, re.IGNORECASE))

            # 3. Legal names patterns
            for legal in data.get("legal_names", []):
                legal_regex = rf"(?:\b|(?<=[^a-zA-Z0-9à-ỹÀ-Ỹ]))({re.escape(legal)})(?=\b|(?=[^a-zA-Z0-9à-ỹÀ-Ỹ]))"
                patterns.append(re.compile(legal_regex, re.IGNORECASE))

            self._patterns[ticker] = patterns

    def get_supported_tickers(self) -> List[str]:
        """Trả về danh sách 27 mã ngân hàng được hỗ trợ."""
        return list(BANK_METADATA_REGISTRY.keys())

    def extract_tickers(self, title: str = "", content: str = "") -> List[str]:
        """Trích xuất tất cả các mã ngân hàng được đề cập trong tiêu đề hoặc nội dung.
        
        Args:
            title: Tiêu đề bài viết.
            content: Nội dung hoặc tóm tắt bài viết.
            
        Returns:
            Danh sách các mã ngân hàng độc nhất tìm thấy.
        """
        combined_text = f"{title or ''} {content or ''}".strip()
        if not combined_text:
            return []

        text_lower = combined_text.lower()
        matched = []
        for ticker, regex_list in self._patterns.items():
            data = BANK_METADATA_REGISTRY[ticker]
            if not (ticker.lower() in text_lower or any(b in text_lower for b in data.get("brand_names", [])) or any(l in text_lower for l in data.get("legal_names", []))):
                continue
            for p in regex_list:
                if p.search(combined_text):
                    matched.append(ticker)
                    break
        return matched

    def count_ticker_mentions(self, text: str) -> Dict[str, int]:
        """Đếm số lần xuất hiện của từng mã ngân hàng trong văn bản."""
        if not text:
            return {}
        text_lower = text.lower()
        counts = {}
        for ticker, regex_list in self._patterns.items():
            data = BANK_METADATA_REGISTRY[ticker]
            if not (ticker.lower() in text_lower or any(b in text_lower for b in data.get("brand_names", [])) or any(l in text_lower for l in data.get("legal_names", []))):
                continue
            total = sum(len(p.findall(text)) for p in regex_list)
            if total > 0:
                counts[ticker] = total
        return counts

    def match_primary_ticker(self, title: str = "", content: str = "") -> Optional[str]:
        """Xác định mã ngân hàng chủ đạo của bài viết (Primary Ticker).
        
        Ưu tiên:
        1. Xuất hiện trong tiêu đề (Trọng số $\times 3$).
        2. Tần suất xuất hiện nhiều nhất trong toàn văn.
        """
        title = title or ""
        content = content or ""
        
        title_counts = self.count_ticker_mentions(title)
        content_counts = self.count_ticker_mentions(content)

        scores: Dict[str, float] = {}
        all_tickers = set(title_counts.keys()).union(set(content_counts.keys()))
        if not all_tickers:
            return None

        for t in all_tickers:
            scores[t] = title_counts.get(t, 0) * 3.0 + content_counts.get(t, 0) * 1.0

        # Lấy ticker có điểm số cao nhất
        sorted_scores = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return sorted_scores[0][0] if sorted_scores else None
