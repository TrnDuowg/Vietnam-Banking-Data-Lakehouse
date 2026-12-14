"""Kiểm thử đơn vị Mô hình Phễu Lai Entity Salience và Khử trùng lặp SimHash 64-bit.

Tuân thủ TDD & DATA_SOURCES_AND_INGESTION_SPEC.md v6.0 (Mục 3.3.5 & 3.3.6):
1. Tính toán Entity Salience Score theo 4 đặc trưng: Position, Frequency, Dispersion, Co-occurrence.
2. Gán nhãn định lượng `is_quant_relevant = True` khi Salience >= 0.45.
3. Loại bỏ tin rác SEO / Tag spam chân trang (Salience < 0.45).
4. Phân tích vai trò cú pháp SVO (Subject of Financial Action).
5. Thuật toán SimHash 64-bit phát hiện trùng lặp bài báo sao chép (Near-duplicate >= 85%).
"""

import pytest
from src.layer2_silver_curation.news_nlp.entity_salience_filter import EntitySalienceFilter, SimHash64


@pytest.fixture
def filter_engine():
    return EntitySalienceFilter(threshold=0.45)


def test_high_salience_relevant_article(filter_engine):
    """Bài báo phân tích tài chính chuyên sâu về Vietcombank (VCB) phải đạt Salience cao (>= 0.45)."""
    title = "Vietcombank (VCB) bứt phá lợi nhuận quý 3, CASA duy trì vị thế số 1"
    content = """
    Ngân hàng TMCP Ngoại thương Việt Nam (Vietcombank - VCB) vừa công bố kết quả kinh doanh quý 3/2026.
    Theo đó, lợi nhuận trước thuế của Vietcombank đạt hơn 12.000 tỷ đồng, tăng trưởng tín dụng đạt 10.5%.
    Tỷ lệ tiền gửi không kỳ hạn (CASA) của VCB tiếp tục dẫn đầu toàn ngành ở mức 39%.
    Đại diện ban lãnh đạo Vietcombank cho biết chất lượng tài sản được kiểm soát chặt chẽ với tỷ lệ nợ xấu dưới 1%.
    """
    result = filter_engine.evaluate_article(title=title, content=content, ticker="VCB")

    assert result["ticker"] == "VCB"
    assert result["salience_score"] >= 0.45
    assert result["is_quant_relevant"] is True
    assert result["features"]["f_position"] >= 0.8
    assert result["features"]["f_cooc"] >= 0.5


def test_low_salience_seo_spam_article(filter_engine):
    """Bài báo về bất động sản gắn tag #VCB ở chân trang phải bị loại (Salience < 0.45, is_quant_relevant=False)."""
    title = "Thị trường bất động sản vùng ven sôi động dịp cuối năm"
    content = """
    Hàng loạt dự án đất nền tại vùng ven đang thu hút dòng tiền của các nhà đầu tư cá nhân.
    Nhiều chuyên gia nhận định phân khúc nhà ở thực vẫn giữ thanh khoản tốt. Giá bán tiếp tục xu hướng đi ngang.
    Người mua nhà cần cẩn trọng tìm hiểu pháp lý dự án trước khi xuống tiền đặt cọc.
    Từ khóa liên quan: #batdongsan #datnen #vang #VCB #chungkhoan
    """
    result = filter_engine.evaluate_article(title=title, content=content, ticker="VCB")

    assert result["salience_score"] < 0.45
    assert result["is_quant_relevant"] is False
    assert result["filter_stage"] in ["REJECTED_HEURISTIC", "REJECTED_SALIENCE"]


def test_svo_subject_boost(filter_engine):
    """Ngân hàng đóng vai trò Chủ ngữ hành động tài chính được cộng điểm SVO."""
    title = "BIDV ký kết hợp đồng tài trợ vốn tín dụng xanh 5.000 tỷ đồng"
    content = "Ngân hàng BIDV chủ động cấp hạn mức tín dụng tài trợ cho các dự năng lượng tái tạo."
    
    score_with_svo = filter_engine.calculate_salience(title, content, "BID")
    assert score_with_svo >= 0.45


def test_simhash_near_duplicate_detection():
    """Kiểm tra thuật toán SimHash 64-bit phát hiện bài sao chép liên báo (Syndication >= 80%)."""
    # Bản tin gốc CafeF
    text_cafef = """
    Vietcombank vừa công bố nghị quyết Hội đồng quản trị về việc chi trả cổ tức bằng tiền mặt tỷ lệ 18.1%.
    Ngày đăng ký cuối cùng để thực hiện quyền là ngày 25/10/2026. Thời gian thanh toán dự kiến vào ngày 15/11/2026.
    Tổng số tiền Vietcombank dự kiến chi trả đợt này lên tới hơn 10.000 tỷ đồng từ nguồn lợi nhuận giữ lại.
    """
    
    # Bản tin Vietstock dẫn lại thông cáo (Syndicated Copy kèm header portal)
    text_vietstock = """
    (Vietstock) - Vietcombank vừa công bố nghị quyết Hội đồng quản trị về việc chi trả cổ tức bằng tiền mặt tỷ lệ 18.1%.
    Theo thông báo, ngày đăng ký cuối cùng để thực hiện quyền là ngày 25/10/2026 và thời gian thanh toán là ngày 15/11/2026.
    Tổng số tiền Vietcombank chi trả đợt này ước tính hơn 10.000 tỷ đồng từ nguồn lợi nhuận giữ lại.
    """
    
    # Bài báo hoàn toàn khác về thị trường vàng SJC
    text_unrelated = """
    Giá vàng SJC hôm nay tăng mạnh thêm 500 nghìn đồng mỗi lượng theo đà phục hồi của giá vàng thế giới.
    Các doanh nghiệp kinh doanh vàng đồng loạt điều chỉnh tăng giá niêm yết trong phiên giao dịch sáng nay.
    """

    simhash_calc = SimHash64()
    hash_cafef = simhash_calc.compute_hash(text_cafef)
    hash_vietstock = simhash_calc.compute_hash(text_vietstock)
    hash_unrelated = simhash_calc.compute_hash(text_unrelated)

    # 1. Trùng lặp liên báo phải có độ tương đồng >= 0.80
    sim_duplicated = simhash_calc.similarity(hash_cafef, hash_vietstock)
    assert sim_duplicated >= 0.80
    assert simhash_calc.is_near_duplicate(hash_cafef, hash_vietstock, threshold=0.80) is True

    # 2. Hai bài khác hẳn nhau phải có độ tương đồng thấp (< 0.60)
    sim_unrelated = simhash_calc.similarity(hash_cafef, hash_unrelated)
    assert sim_unrelated < 0.60
    assert simhash_calc.is_near_duplicate(hash_cafef, hash_unrelated, threshold=0.80) is False


def test_crime_blotter_scam_penalty_hard_veto(filter_engine):
    """Tin an ninh trật tự, lừa đảo chuyển tiền, cây ATM phải bị Quyền phủ quyết cứng (Hard Veto) loại bỏ hoàn toàn."""
    title = "Công an TP.HCM cảnh báo thủ đoạn lừa đảo chiếm đoạt tiền qua tài khoản Vietcombank"
    content = """
    Công an quận 1 đang điều tra vụ việc đối tượng lừa đảo qua mạng chiếm đoạt 500 triệu đồng.
    Nạn nhân bị dẫn dụ chuyển tiền vào tài khoản Vietcombank rồi kẻ gian nhanh chóng rút sạch tiền tại cây ATM.
    Cơ quan công an khuyến cáo người dân không cung cấp mã OTP và cảnh giác với các chiêu trò lừa đảo chuyển khoản.
    """
    result = filter_engine.evaluate_article(title=title, content=content, ticker="VCB")

    assert result["is_quant_relevant"] is False
    assert result["salience_score"] == 0.0
    assert result["filter_stage"] == "REJECTED_CRIME_BLOTTER"
    assert result["features"]["crime_penalty"] == -0.60


def test_crime_blotter_leadership_exemption(filter_engine):
    """Án điểm liên quan trực tiếp đến nhân sự lãnh đạo ngân hàng được miễn trừ phạt án điểm vì là thông tin trọng yếu."""
    title = "Khởi tố vụ án, bắt tạm giam cựu Chủ tịch HĐQT ngân hàng do sai phạm tín dụng"
    content = """
    Cơ quan Cảnh sát điều tra Bộ Công an đã ra quyết định khởi tố vụ án, bắt tạm giam nguyên Chủ tịch HĐQT ngân hàng.
    Hành vi vi phạm quy định về cho vay trong hoạt động của các tổ chức tín dụng gây thiệt hại nghiêm trọng hàng nghìn tỷ đồng lợi nhuận.
    Ngân hàng khẳng định hoạt động kinh doanh, tăng trưởng tín dụng và thanh khoản vẫn được duy trì ổn định.
    """
    result = filter_engine.evaluate_article(title=title, content=content, ticker="BID")

    # Được miễn trừ phạt án điểm (crime_penalty == 0.0)
    assert result["features"]["crime_penalty"] == 0.0
    assert result["filter_stage"] != "REJECTED_CRIME_BLOTTER"


def test_multi_word_vietnamese_sliding_window_cooccurrence(filter_engine):
    """Kiểm tra cửa sổ trượt đồng xuất hiện (+/- 10 từ) nhận diện chuẩn xác các cụm từ đa âm tiết tiếng Việt."""
    title = "MB Bank ghi nhận tăng trưởng mạnh"
    content = "Ngân hàng MB Bank vừa ghi nhận kết quả lợi nhuận trước thuế quý 3 tăng trưởng vượt bậc nhờ quản trị nợ xấu tốt."
    result = filter_engine.evaluate_article(title=title, content=content, ticker="MBB")

    assert result["ticker"] == "MBB"
    assert result["features"]["f_cooc"] >= 0.50
    assert result["is_quant_relevant"] is True


def test_consumer_pr_myshop_penalty_hard_veto(filter_engine):
    """Tin PR tiếp thị bán lẻ / phần mềm MyShop / hộ kinh doanh phải bị Quyền phủ quyết cứng loại bỏ tuyệt đối."""
    title = "Con đường MyShop và việc số hóa toàn trình cho khách hàng Hộ kinh doanh của KienlongBank"
    content = """
    KienlongBank vừa ra mắt giải pháp MyShop hỗ trợ hộ kinh doanh chuyển đổi số.
    Khách hàng cài đặt MyShop sẽ được tặng gói tài khoản và ưu đãi miễn phí giao dịch thanh toán QR.
    Chương trình áp dụng cho chuỗi cửa hàng và hộ kinh doanh trên toàn quốc.
    """
    result = filter_engine.evaluate_article(title=title, content=content, ticker="KLB")

    assert result["is_quant_relevant"] is False
    assert result["salience_score"] == 0.0
    assert result["filter_stage"] == "REJECTED_CONSUMER_PR"
    assert result["features"]["pr_penalty"] == -0.70


def test_consumer_pr_entertainment_artists_penalty(filter_engine):
    """Tin tài trợ giải trí, nghệ sĩ, bộ sưu tập thiết kế thẻ phải bị loại bỏ."""
    title = "Vietcombank đồng đầu tư Quán Nhà Haha, đưa dàn nghệ sĩ lên bộ sưu tập thiết kế thẻ độc quyền"
    content = "Vietcombank ra mắt thẻ thanh toán mới hợp tác cùng dàn nghệ sĩ với nhiều voucher mua sắm hấp dẫn."
    result = filter_engine.evaluate_article(title=title, content=content, ticker="VCB")

    assert result["is_quant_relevant"] is False
    assert result["salience_score"] == 0.0
    assert result["filter_stage"] == "REJECTED_CONSUMER_PR"


def test_administrative_notice_rejected(filter_engine):
    """Thông báo hành chính, thay đổi địa điểm PGD, khai trương chi nhánh phải bị loại bỏ."""
    title = "Thông báo thay đổi địa điểm hoạt động Phòng giao dịch Tô Hiệu – Ngân hàng TMCP Sài Gòn – Hà Nội (SHB)"
    content = "SHB trân trọng thông báo về việc thay đổi địa điểm hoạt động của phòng giao dịch nhằm nâng cao chất lượng phục vụ."
    result = filter_engine.evaluate_article(title=title, content=content, ticker="SHB")

    assert result["is_quant_relevant"] is False
    assert result["salience_score"] == 0.0
    assert result["filter_stage"] == "REJECTED_CONSUMER_PR"


def test_non_quant_article_rejected(filter_engine):
    """Bài viết chỉ nhắc tên ngân hàng bâng quơ không có bất kỳ chỉ dấu tài chính / chứng khoán nào phải bị loại bỏ."""
    title = "Trải nghiệm du lịch khám phá mùa thu cùng bạn bè"
    content = "Chúng tôi dừng chân tại một thị trấn nhỏ và nhìn thấy một chi nhánh của Ngân hàng Quân Đội ven đường."
    result = filter_engine.evaluate_article(title=title, content=content, ticker="MBB")

    assert result["is_quant_relevant"] is False
    assert result["salience_score"] == 0.0
    assert result["filter_stage"] == "REJECTED_NON_QUANT"

