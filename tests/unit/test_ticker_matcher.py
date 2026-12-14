"""Kiểm thử đơn vị nhận diện mã ngân hàng từ nội dung và tiêu đề tin tức.

Tuân thủ TDD & SPEC-INGEST-003 v6.0:
- Nhận diện toàn bộ 27 ngân hàng Việt Nam (HOSE, HNX, UPCoM).
- Phủ 3 tầng danh xưng: Ticker, Tên thương mại, Tên pháp lý.
- Bảo vệ ranh giới từ (Word Boundary Protection), không nhận diện nhầm chuỗi con.
"""

import pytest
from src.layer2_silver_curation.news_nlp.ticker_matcher import TickerMatcher


@pytest.fixture
def matcher():
    return TickerMatcher()


def test_match_by_ticker_symbol(matcher):
    """Kiểm tra nhận diện trực tiếp bằng mã cổ phiếu."""
    text = "Cổ phiếu VCB và CTG đồng loạt tăng kịch trần trong phiên hôm nay."
    tickers = matcher.extract_tickers(title=text, content="")
    assert "VCB" in tickers
    assert "CTG" in tickers


def test_match_by_brand_name(matcher):
    """Kiểm tra nhận diện bằng tên thương mại phổ biến."""
    title = "Vietcombank công bố lợi nhuận trước thuế quý 3 đạt kỷ lục"
    content = "Bên cạnh đó Techcombank và MB Bank cũng ghi nhận tăng trưởng tín dụng tích cực."
    tickers = matcher.extract_tickers(title=title, content=content)
    assert "VCB" in tickers
    assert "TCB" in tickers
    assert "MBB" in tickers


def test_match_by_legal_name(matcher):
    """Kiểm tra nhận diện bằng tên pháp lý đầy đủ."""
    title = "Ngân hàng TMCP Đầu tư và Phát triển Việt Nam phát hành trái phiếu"
    tickers = matcher.extract_tickers(title=title, content="")
    assert "BID" in tickers


def test_word_boundary_no_false_positive(matcher):
    """Kiểm tra chống nhận diện nhầm chuỗi con (Word Boundary)."""
    # Không được nhận diện ACB trong 'cacban', hay SHB trong 'dashboard'
    text = "Hệ thống dashboard cập nhật cacban quản trị và cacbacthay."
    tickers = matcher.extract_tickers(title=text, content="")
    assert "ACB" not in tickers
    assert "SHB" not in tickers


def test_identify_primary_ticker(matcher):
    """Kiểm tra xác định mã ngân hàng chủ đạo (Primary Ticker)."""
    title = "Vietcombank (VCB) dẫn đầu ngành với tỷ lệ nợ xấu thấp nhất"
    content = "Vietcombank tiếp tục mở rộng quy mô. VCB ghi nhận lợi nhuận cao. Khác với ACB chỉ có vài chi nhánh."
    primary = matcher.match_primary_ticker(title=title, content=content)
    assert primary == "VCB"


def test_coverage_27_banks(matcher):
    """Kiểm tra hỗ trợ đầy đủ 27 ngân hàng."""
    all_banks = matcher.get_supported_tickers()
    assert len(all_banks) == 27
    expected = {
        "VCB", "BID", "CTG", "TCB", "MBB", "VPB", "ACB", "STB", "HDB", "SHB",
        "LPB", "TPB", "VIB", "MSB", "OCB", "SSB", "EIB", "BAB", "NVB", "BVB",
        "ABB", "NAB", "VBB", "KLB", "PGB", "SGB", "VAB"
    }
    assert set(all_banks) == expected
