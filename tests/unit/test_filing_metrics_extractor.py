"""Unit tests for hardened OCR CASA, NPL, and CAR extraction and false-positive rejection."""

from __future__ import annotations

import duckdb
import pytest


@pytest.mark.parametrize(
    "text",
    [
        "Ty 1e CASA binh quan Cai thien hang nam, phan dau dat 25% - 30% vao nam 2030",
        "Ty le CASA Cai thien hang nam, den nam 2030 dat 25%",
        "KPI: 3 Gan CASA Yeu cau duy tri so du de huong uu dai CASA +20%",
        "NCB dat ke hoach tong huy dong khach hang va CASA tang truong lan lurot 20% va 33% so voi cuoi nam 2025",
        "Ké hoach huy dong khach hang va ty le CASA tang lan luot 23,2% va 56,0% so voi cuoi nam 2024",
        "5 Tiền gửi không kỳ hạn (CASA) 7.586 11.473 151% 23%",
        "khong ky han 3.887 11.473 151% 7.586 JHANG (CASA) MAI CO PHAN 890 949 59 1608%",
        "7 CASA 4.888 6.075 1.187 24%",
        "quy mô CASA bình quân tăng trưởng 24,8% so với năm 2023",
        "so du CASA tang 37% N/N.",
        "CASA), trong do phan khuc khach hang ca nhan tang 30,8%",
        "CASA, kỳ vọng tăng 15%",
        "nâng tỷ lệ tiền gửi không kỳ hạn (CASA) trên 30%",
    ],
)
def test_casa_rejects_targets_growth_and_truncated_percents(text: str):
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page(text, fiscal_year=2025)
    assert res["casa"] is None, f"False positive CASA extracted from: {text!r} -> {res['casa']}"


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "toc do tang truong CASA cao nhat Viet Nam. Tỷ trọng CASA/tổng nguồn vốn huy động đạt 25,5%, cải thiện tích cực so với cuối năm 2024 (24,8%);",
            25.5,
        ),
        (
            "tỷ lệ CASA được cải thiện mạnh từ 20% vào cuối năm 2022 lên 22,5% tại thời điểm 31/12/2023",
            22.5,
        ),
        ("nâng CASA từ 15,8% lên mức 16,7%.", 16.7),
        ("#1 ty le CASA, 40,9% - ket qua dat duoc nho so du CASA lap ky luc", 40.9),
        ("♦Tỷ lệ CASA 40% Dẫn đầu ngành", 40.0),
        (
            "leading to an increase in CASA ratio from 34.5% in 2019 to 46.1% in 2020, which was highest",
            46.1,
        ),
        (
            "Hoàn thành 102% kế hoạch lợi nhuận. Tiền gửi không kỳ hạn: CASA Tỷ lệ CASA 40,1% 228.674 Smartbank",
            40.1,
        ),
        ("CASA Tỷ lệ CASA 40,1% 228.674 Smartbank", 40.1),
        ("the proportion of CASA remained at 25% of the total deposit", 25.0),
    ],
)
def test_casa_extracts_verified_realized_ratios(text: str, expected: float):
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page(text, fiscal_year=2025)
    assert res["casa"] is not None, f"Missed valid CASA in: {text!r}"
    assert res["casa"][0] == pytest.approx(expected)


@pytest.mark.parametrize(
    "text",
    [
        "Tỷ lệ nợ xấu duy trì dưới 2%",
        "Tỷ lệ nợ xấu < 3%",
        "NPL) ratio has always been controlled below 3%",
        "npl≦1,5%",
        "tỷ lệ nợ xấu ngành ngân hàng giảm mạnh từ 17%",
        "tỷ lệ nợ xấu của toàn ngành đã tăng đến 3,6%",
        "Tỷ lệ nợ xấu của HD Saison đạt 5,2%",
        "Tỷ lệ nợ xấu 2 % 0,90 1,09 1,60 0,51",
        "Tỷ lệ nợ xấu: Kiểm soát dưới 3,0%",
        "Tỷ lệ nợ xấu kiểm soát mức <= 3%",
        "Tỷ lệ nợ xấu kiểm soát dưới hoặc bằng 2,5%",
        "Tỷ lệ nợ xấu duy trì dưới hoặc bằng 2,5%",
        "dhdcd lao la 1,5% va npl 2018 ぬ1,2%",
        "Tỷ lệ nợ xấu/dư nợ tín dụng theo Thông tư 11 %",
        "tỷ lệ bao phủ nợ xấu đạt 174,7%",
    ],
)
def test_npl_rejects_caps_industry_subsidiary_and_footnotes(text: str):
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page(text, fiscal_year=2025)
    assert res["npl"] is None, f"False positive NPL extracted from: {text!r} -> {res['npl']}"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("tỷ lệ nợ xấu nội bảng 0,97%", 0.97),
        ("Tỷ lệ nợ xấu kiểm soát chặt ở mức 0,96%", 0.96),
        ("Tỷ lệ nợ xấu tại 31/12/2025: 5,09%.", 5.09),
        ("Ty le ng nhom 3-5 (NPL) dugc kiem soat tot, giamxuong 1,17% so voi murc 1,19% nam truoc.", 1.17),
        ("The NPL ratio decreased from 2.77% in 2023 to 2.69% in 2024", 2.69),
        ("Tỷ lệ nợ xấu năm 2025 giảm còn 0,97%, và tỷ lệ bao phủ nợ xấu nâng lên 114%", 0.97),
    ],
)
def test_npl_extracts_verified_realized_ratios(text: str, expected: float):
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page(text, fiscal_year=2025)
    assert res["npl"] is not None, f"Missed valid NPL in: {text!r}"
    assert res["npl"][0] == pytest.approx(expected)


@pytest.mark.parametrize(
    "text",
    [
        "tuân thủ chuẩn mực Basel II và luôn vượt xa mức quy định tối thiểu 8%",
        "CAR Cai thien hang nam, phan dau dat 10,7%",
        "Tỷ lệ an toàn vốn tối thiểu (CAR) của cả hệ thống tổ chức tín dụng đạt 12,1%",
        "the minimum required Tier 1 CAR and overall CAR are 6% and 8%, respectively.",
        "Duy trì tỷ lệ an toàn vốn tối thiểu (CAR) 8%.",
        "Ngân hàng bắt buộc duy trì tỷ lệ an toàn vốn tối thiểu (CAR) 9%.",
        "CAR >15%",
        "duy trì hệ số an toàn vốn (CAR) ở mức từ 12-13% trong suốt năm 2023-2024",
        'Ty le an toan von (CAR) T6i thil" 9% (tuAn thri Basel II)',
        "Ty le an toan von t5i ttrl6u (CAR) 8%",
        "he so an toan von (CAR) cao TI'36 hcm 10%",
        "CAR cap 1 9,28%",
        "Ty le an toan von cap 1 rieng le (CAR) 11,07%",
        "toalr von neng le (CAR) .ra. r y lg an toan von cap r rieng le >8% 14,9% 17,2%",
        "todn v6n ri6ng 16 (cAR) T! lQ an toan v6n cAp I ri6ng 16 15,9% 14,0%",
        "od.,n v6n ri6ng 16 (CAR) Tj lQ an toan v6n c6p I ri6ng ld 14,9% 17,2% 15,5%",
        "toan v6n ri6ng 16 (CAR) C6 C6 C6 C6 >gyo 14,9% t7,2% 15,5%",
        "11 Tuan thi 16,37% Ty le an toan von 13,61% 20,3%",
        "he so an toan von (CAR) 8%",
    ],
)
def test_car_rejects_regulatory_floors_targets_system_and_ranges(text: str):
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page(text, fiscal_year=2025)
    assert res["car"] is None, f"False positive CAR extracted from: {text!r} -> {res['car']}"


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Tỷ lệ an toàn vốn CAR hợp nhất đạt 9,57%.", 9.57),
        ("Tỷ lệ an toàn vốn (CAR) đạt 12,3% – cao hơn đáng kể so với mức tối thiểu", 12.3),
        ("Tỷ lệ an toàn vốn (CAR) hợp nhất đạt 12,66% và CAR riêng lẻ đạt 12,54%", 12.66),
        ("Tỷ lệ an toàn vốn tối thiểu   13,89%", 13.89),
        ("the capital adequacy ratio (car) reached about 12.5% (exceeding the minimum level of 8%)", 12.5),
        ("1.3 CAR 11.19% 10.10% -1.09%", 11.19),
        (
            "den het nam 2019, ty le an toan von hop nhat va an toan von cap 1 dat lan luot o muc 10,91% va 9,66%.",
            10.91,
        ),
    ],
)
def test_car_extracts_verified_realized_ratios(text: str, expected: float):
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page(text, fiscal_year=2025)
    assert res["car"] is not None, f"Missed valid CAR in: {text!r}"
    assert res["car"][0] == pytest.approx(expected)


def test_doc_type_priority_prefers_audited_and_annual_report_over_agm(tmp_path):
    """AUDITED_FINANCIAL_STATEMENTS and ANNUAL_REPORT must beat AGM_RESOLUTION for the same bank-year."""
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_filings_camels_metrics,
    )

    ocr_pq = tmp_path / "ocr.parquet"
    out_pq = tmp_path / "out.parquet"
    con = duckdb.connect()
    try:
        con.execute(
            """
            CREATE TABLE pages (
                symbol VARCHAR, fiscal_year INTEGER, doc_type VARCHAR,
                page_number INTEGER, file_id VARCHAR, page_text VARCHAR
            );
            INSERT INTO pages VALUES
                ('TCB', 2025, 'AGM_RESOLUTION', 1, 'agm_1', 'Tỷ lệ CASA đạt 39,5%'),
                ('TCB', 2025, 'ANNUAL_REPORT', 5, 'ar_1', 'Tỷ lệ CASA đạt 40,9%'),
                ('TCB', 2025, 'AUDITED_FINANCIAL_STATEMENTS', 10, 'afs_1', 'Tỷ lệ nợ xấu nội bảng 1,12%');
            """
        )
        con.execute(f"COPY pages TO '{ocr_pq.as_posix()}' (FORMAT PARQUET);")
    finally:
        con.close()

    rows = extract_filings_camels_metrics(ocr_pages_path=ocr_pq, output_path=out_pq)
    assert len(rows) == 1
    assert rows[0]["casa_pct"] == pytest.approx(40.9)
    assert rows[0]["casa_page"] == 5
    assert rows[0]["casa_file_id"] == "ar_1"
    assert rows[0]["npl_pct"] == pytest.approx(1.12)
    assert rows[0]["npl_page"] == 10
    assert rows[0]["npl_file_id"] == "afs_1"


def test_empty_ocr_scan_writes_empty_typed_parquet(tmp_path):
    """Rerunning with zero matches must overwrite any stale output with an empty typed Parquet."""
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_filings_camels_metrics,
    )

    ocr_pq = tmp_path / "empty_ocr.parquet"
    out_pq = tmp_path / "stale_out.parquet"
    out_pq.write_bytes(b"stale")
    con = duckdb.connect()
    try:
        con.execute(
            """
            CREATE TABLE pages (
                symbol VARCHAR, fiscal_year INTEGER, doc_type VARCHAR,
                page_number INTEGER, file_id VARCHAR, page_text VARCHAR
            );
            INSERT INTO pages VALUES ('VCB', 2025, 'AGM_RESOLUTION', 1, 'f1', 'No metric keywords here');
            """
        )
        con.execute(f"COPY pages TO '{ocr_pq.as_posix()}' (FORMAT PARQUET);")
    finally:
        con.close()

    rows = extract_filings_camels_metrics(ocr_pages_path=ocr_pq, output_path=out_pq)
    assert rows == []
    check = duckdb.connect()
    try:
        assert check.execute(f"SELECT COUNT(*) FROM read_parquet('{out_pq.as_posix()}')").fetchone()[0] == 0
    finally:
        check.close()


def test_ineq_word_boundary_does_not_reject_substrings():
    """Words ending in 'over' or 'hon' must not falsely trigger inequality rejection."""
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page("Tỷ lệ nợ xấu rollover 1,25%", fiscal_year=2025)
    assert res["npl"] is not None
    assert res["npl"][0] == pytest.approx(1.25)


@pytest.mark.parametrize(
    "text,fiscal_year,metric,expected",
    [
        (
            "Chi tieu 31/12/2020 31/12/2025 CAGR 2025-2020 5 Tỷ lệ nợ xấu 0,83% 2,15%",
            2026,
            "npl",
            2.15,
        ),
        (
            "CHỈ TIÊU NĂM 2024 NĂM 2025 % TĂNG/ GIẢM NĂM 2025 SO VỚI NĂM 2024 "
            "Tỷ lệ nợ xấu/Tổng dư nợ 19,54% 8,63% -10,91%",
            2025,
            "npl",
            8.63,
        ),
        (
            "TT Chỉ tiêu 2014 2015 2016 2017 2018 CAGR 6 Tỷ lệ nợ xấu 2,73% 1,61% 1,32% 1,20% 1,33%",
            2019,
            "npl",
            1.33,
        ),
        (
            "Các chỉ tiêu trong 5 năm 2023 2022 2021 2020 2019 23/19 Tỷ lệ nợ xấu 2,79% 2,41% 2,11% 2,29% 2,03%",
            2024,
            "npl",
            2.79,
        ),
        (
            "Chỉ tiêu Năm 2024 Kế hoạch năm 2025 Giá trị +/- 4. Tỷ lệ nợ xấu 2,53% 1,99% -0,54%",
            2025,
            "npl",
            2.53,
        ),
        (
            "Stt Chỉ tiêu Năm 2021 Năm 2022 Năm 2023 Năm 2024 10.2 Tỷ lệ an toàn vốn CAR 12,29% 14,64% 13,43% 12,41%",
            2025,
            "car",
            12.41,
        ),
        (
            "Chi tieu Nam 2024 Nam 2025 ting/giam Ty le an toan von CAR 13,33% 11,87% -1,46%",
            2026,
            "car",
            11.87,
        ),
        (
            "Khoản mục 31/12/2023 31/12/2024 31/12/2025 Tỷ lệ an toàn vốn (CAR) 11,33% 11,90% 13,27%",
            2026,
            "car",
            13.27,
        ),
        (
            "Unit: Billion VND Indications 2024 2023 2022 2021 Capital Adequacy Ratio 11.90% 11.33% 13.15% 10.86%",
            2025,
            "car",
            11.90,
        ),
        (
            "Chỉ tiêu Thực hiện 2019 Thực hiện 2020 Kế hoạch 2020 9 Tỷ lệ an toàn vốn tối thiểu 13,89% 12,24%",
            2021,
            "car",
            12.24,
        ),
        (
            "IX. CÁC CHỈ TIÊU TÀI CHÍNH DỰ KIẾN SAU PHÁT HÀNH STT Chỉ tiêu 31/12/2022 31/12/2023 Tăng/Giảm "
            "8 Tỷ lệ an toàn vốn tối thiểu (CAR) theo Thông tư 41: + Tỷ lệ an toàn vốn tối thiểu riêng lẻ 8,90% 11,76% 2,86%",
            2023,
            "car",
            8.90,
        ),
        (
            "Chỉ tiêu 31/12/2023 31/12/2022 31/12/2021 Tỷ lệ nợ xấu/dư nợ tín dụng theo Thông tư 11 % 1,00% 1,08% 1,14%",
            2023,
            "npl",
            1.00,
        ),
        (
            "Chỉ tiêu 31/12/2023 31/12/2022 Tỷ lệ nợ xấu theo Thông tư 2 % 1,00% 1,08%",
            2023,
            "npl",
            1.00,
        ),
        (
            "Chỉ tiêu 31/12/2021 31/12/2022 31/12/2023 Kế hoạch 31/12/2024 Tỷ lệ nợ xấu 1,10% 1,20% 1,30% 1,00%",
            2024,
            "npl",
            1.30,
        ),
        (
            "Chỉ tiêu KH 2023 Thực hiện 2024 Tỷ lệ nợ xấu 2,00% 1,45%",
            2024,
            "npl",
            1.45,
        ),
        (
            "Bảng chất lượng tín dụng, 2015 –2017 Khoản mục Năm 2015 Năm 2016 Năm 2017 "
            "Tỷ lệ nợ xấu 0,66% 0,70% 1,08%",
            2018,
            "npl",
            1.08,
        ),
        (
            "No. Indicators 2024 2025 % increase/decrease 1.3 CAR 11.19% 10.10% -1.09%",
            2025,
            "car",
            10.10,
        ),
    ],
)
def test_multi_year_table_picks_newest_realized_column(
    text: str, fiscal_year: int, metric: str, expected: float
):
    from src.layer2_silver_curation.filings_ocr.filing_metrics_extractor import (
        extract_metrics_from_page,
    )

    res = extract_metrics_from_page(text, fiscal_year=fiscal_year)
    assert res[metric] is not None, f"Missed {metric} in: {text!r}"
    assert res[metric][0] == pytest.approx(expected)
