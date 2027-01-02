"""Unit tests for lightweight incremental sync (`cli_15_vm_daily_incremental_sync`)."""

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from apps.data_pipelines.cli_15_vm_daily_incremental_sync import (
    _build_calendar_rows,
    resample_weekly_from_daily,
    verify_integrity,
)


def test_build_calendar_rows_marks_weekends_and_fixed_holidays():
    df = _build_calendar_rows(date(2027, 1, 1), date(2027, 1, 4), dow_col="day_of_week_iso")
    assert len(df) == 4
    by_dt = df.set_index("date_id")
    # 2027-01-01 is Friday (fixed holiday)
    assert by_dt.loc[date(2027, 1, 1), "is_trading_day"] == 0
    assert by_dt.loc[date(2027, 1, 1), "session_status"] == "HOLIDAY_CLOSED"
    # 2027-01-02 & 03 are Sat/Sun
    assert by_dt.loc[date(2027, 1, 2), "is_weekend"] == 1
    assert by_dt.loc[date(2027, 1, 3), "session_status"] == "WEEKEND_CLOSED"
    # 2027-01-04 is Monday trading day
    assert by_dt.loc[date(2027, 1, 4), "is_trading_day"] == 1
    assert by_dt.loc[date(2027, 1, 4), "day_of_week_iso"] == 1


def test_resample_weekly_from_daily_uses_monday_15h_and_ohlcv_rules():
    df_daily = pd.DataFrame(
        [
            {
                "symbol": "VCB", "ticker": "VCB", "exchange": "HOSE",
                "timestamp": "2026-12-14 09:00:00",
                "open": 48.0, "high": 49.0, "low": 47.5, "close": 48.2,
                "open_vnd": 48000.0, "high_vnd": 49000.0, "low_vnd": 47500.0, "close_vnd": 48200.0,
                "volume": 1000, "daily_price_limit_pct": 0.07, "data_tier": "REAL_API",
            },
            {
                "symbol": "VCB", "ticker": "VCB", "exchange": "HOSE",
                "timestamp": "2026-12-18 09:00:00",
                "open": 47.1, "high": 47.8, "low": 46.5, "close": 46.7,
                "open_vnd": 47100.0, "high_vnd": 47800.0, "low_vnd": 46500.0, "close_vnd": 46700.0,
                "volume": 2500, "daily_price_limit_pct": 0.07, "data_tier": "REAL_API",
            },
        ]
    )
    w = resample_weekly_from_daily(df_daily)
    assert len(w) == 1
    row = w.iloc[0]
    assert row["timeframe"] == "1W"
    assert row["timestamp"] == "2026-12-14 15:00:00"
    assert row["open"] == 48.0
    assert row["high"] == 49.0
    assert row["low"] == 46.5
    assert row["close"] == 46.7
    assert row["volume"] == 3500


def _create_fixture_db(db_path: Path, bank_count: int = 28, bar_count: int = 2, null_sym: bool = False):
    con = duckdb.connect(str(db_path))
    con.execute("CREATE SCHEMA mdm; CREATE SCHEMA gold;")
    con.execute("CREATE TABLE mdm.banks AS SELECT CASE WHEN i = 0 THEN 'VCB' ELSE 'B' || i END AS ticker FROM range(" + str(bank_count) + ") t(i);")
    if null_sym:
        con.execute("CREATE TABLE gold.fact_market_bars AS SELECT CAST(NULL AS VARCHAR) AS symbol, TIMESTAMP '2026-12-18 09:00:00' AS bar_time;")
    else:
        con.execute(f"CREATE TABLE gold.fact_market_bars AS SELECT 'VCB' AS symbol, TIMESTAMP '2026-12-18 09:00:00' + INTERVAL (i) DAY AS bar_time FROM range({bar_count}) t(i);")
    con.execute("CREATE TABLE gold.fact_market_indices AS SELECT 'VNINDEX' AS symbol, '2026-12-18' AS trading_date;")
    con.execute("CREATE TABLE gold.fact_investor_flow AS SELECT 'VCB' AS symbol, '2026-12-17' AS trading_date;")
    con.execute("CREATE TABLE gold.fact_news_signals AS SELECT 'a1' AS article_id, DATE '2026-12-19' AS date_id;")
    con.execute("CREATE TABLE gold.fact_macro_daily AS SELECT '2026-12-19' AS date, 20261219 AS date_key;")
    con.execute("CREATE TABLE mdm.vn_trading_calendar AS SELECT DATE '2027-05-31' AS date_id, 2027 AS year;")
    con.close()


def test_integrity_gate_passes_and_catches_regressions_and_nulls(tmp_path: Path):
    db_ok = tmp_path / "ok.duckdb"
    _create_fixture_db(db_ok, bank_count=28, bar_count=5)
    res_ok = verify_integrity({"duckdb": db_ok}, {"gold.fact_market_bars": 5}, db_ok.stat().st_size, materialize_duckdb=True)
    assert res_ok["ok"] is True

    # Row regression blocked
    res_reg = verify_integrity({"duckdb": db_ok}, {"gold.fact_market_bars": 10}, 0, materialize_duckdb=True)
    assert res_reg["ok"] is False
    assert any("Row regression" in e for e in res_reg["errors"])

    # Wrong mdm.banks count blocked
    db_bad_banks = tmp_path / "bad_banks.duckdb"
    _create_fixture_db(db_bad_banks, bank_count=27, bar_count=5)
    res_banks = verify_integrity({"duckdb": db_bad_banks}, {}, 0, materialize_duckdb=True)
    assert res_banks["ok"] is False
    assert any("mdm.banks == 28" in e for e in res_banks["errors"])

    # NULL PK blocked
    db_null = tmp_path / "null_pk.duckdb"
    _create_fixture_db(db_null, bank_count=28, null_sym=True)
    res_null = verify_integrity({"duckdb": db_null}, {}, 0, materialize_duckdb=True)
    assert res_null["ok"] is False
    assert any("NULL PKs" in e for e in res_null["errors"])


def test_strict_news_filter_blocks_leaked_pr_offtopic_and_keeps_real_banking():
    from apps.data_pipelines.cli_15_vm_daily_incremental_sync import (
        _detect_bank_tickers_strict,
        _infer_topic_code,
        _is_banking_relevant,
        _classify_noise_reason,
    )

    bank_set = {"VCB", "BID", "CTG", "TCB", "MBB", "VPB", "ACB", "STB", "SHB", "TPB", "ABB", "MSB", "NVB"}

    should_reject = [
        ("Techcom Life ra mắt chương trình đặc quyền 'sống trọn'", "Ưu đãi khách hàng Techcombank"),
        ("Mastercard vinh danh VPBank ở 14 hạng mục giải thưởng danh giá", "Giải thưởng ngân hàng"),
        ("Vikki Digital Bank mang đến trải nghiệm thanh toán số đa tiện ích mùa lễ hội", "Ưu đãi mùa lễ hội"),
        ("Sacombank-SBJ đưa bạc ép vỉ phục vụ nhu cầu quà Tết", "Quà Tết"),
        ("Giáng sinh tại Techcombank: Khi bản sắc Việt hoà nhịp cùng nghệ thuật", "Sự kiện cuối năm"),
        ("Khách hàng ACB liên tiếp trúng iPhone 18 Pro Max, hơn nửa tỷ đồng", "Chương trình khuyến mại"),
        ("MSB ra mắt thẻ tín dụng dành cho chủ hộ kinh doanh", "Gói ưu đãi cho hộ kinh doanh"),
        ("Với 5 tỷ đồng, CEO công ty quản lý quỹ ưu tiên tới 90% cho một kênh đầu tư", "Chứng khoán, gửi tiết kiệm ngân hàng"),
        ("Dragon Capital dự báo bất ngờ về chứng khoán năm 2027", "Lãi suất và dòng tiền"),
        ("VN-Index mất 70 điểm trong tuần, khối ngoại chi hơn 8.000 tỷ đồng mua vào", "Nhóm cổ phiếu ngân hàng điều chỉnh"),
        ("Ông Đặng Lê Nguyên Vũ chào bán shophouse tại Thành phố Cà phê: Lãi suất 0%", "Hỗ trợ vay"),
        ("Nga tính vay Trung Quốc 12 tỷ USD xây tuyến đường sắt dài 2.300 km", "Khoản vay nước ngoài"),
        ("Xử phạt Chứng khoán Capital", "UBCKNN xử phạt"),
        ("Người Mỹ bất ngờ mạnh tay mua sắm cuối năm", "Tiêu dùng Mỹ"),
        ("Vàng trong nước đồng loạt đứng giá sau nhịp tăng mạnh", "Giá vàng SJC hôm nay"),
        ("Bitcoin dự báo đối mặt năm 2027 nhiều thách thức", "Thị trường crypto"),
        ("Tỷ giá nhân dân tệ ngày 28/2: Tăng tại nhiều ngân hàng", "Cập nhật tỷ giá ngoại tệ"),
        ("Tỷ giá won Hàn Quốc hôm nay 15/2: Phần lớn giảm", "Tỷ giá ngoại tệ"),
        ("Ngày 24/12, gửi dưới 1 tỷ đồng kỳ hạn 12 tháng tại MB, VPBank, Techcombank", "So sánh lãi suất gửi tiết kiệm"),
        ("Lãi suất Agribank ngày 25/12: Gửi kỳ hạn nào được hưởng lãi suất cao nhất?", "Biểu lãi suất ngày"),
        ("Lãi suất ngân hàng 28/12 tại MB, VPBank, Techcombank", "Cập nhật biểu lãi suất"),
        ("TRỰC TIẾPLãi suất ngân hàng hôm nay 14/12 Big4 Vietcombank, BIDV, Agribank và VietinBank giữ mức nào?", "Lãi suất Big4"),
        ("Lãi suất ngân hàng hôm nay 4/10 Big4, HDBank, MB Bank, Sacombank đồng loạt đứng yên", "Cập nhật lãi suất"),
        ("Lãi suất ngân hàng hôm nay 30/9/2026: Chứng chỉ tiền gửi Big4 cao nhất 7,5%/năm", "Lãi suất tiết kiệm"),
    ]
    for title, summary in should_reject:
        tickers = _detect_bank_tickers_strict(title, "", bank_set)
        assert not _is_banking_relevant(title, summary, tickers), f"Should reject: {title}"
        assert _classify_noise_reason(title, summary) is not None, f"Expected noise reason for: {title}"

    should_keep = [
        ("Ngân hàng Nhà nước dự kiến bơm thêm gần 24.500 tỷ đồng cho hệ thống ngân hàng", "OMO"),
        ("ABBank đặt cọc gần 1.300 tỷ đồng cho Geleximco để thuê trụ sở mới trong 36 năm", "Thông tin doanh nghiệp"),
        ('Cổ đông SHB đón "song hỷ": Cổ phiếu mua thêm được giao dịch từ 30/12, cổ tức bằng cổ phiếu', "SHB tăng vốn"),
        ("MB được cấp giấy phép thành lập ngân hàng thành viên tại Trung tâm tài chính", "MBB mở rộng"),
        ("Công ty quản lý quỹ gần 19 năm tuổi được TPBank mua lại: Chính thức đổi tên", "M&A ngân hàng"),
        ("Ba ngân hàng lớn sắp dùng gần 38.000 tỷ đồng để trả cổ tức", "VCB, BID, CTG"),
        ("Tự doanh CTCK gom hơn 200 tỷ đồng tại 2 cổ phiếu ngân hàng phiên cuối tuần", "Dòng tiền"),
        ("Hơn 10 triệu tỷ đồng tiền gửi của dân và thông điệp của Thủ tướng", "Huy động vốn"),
        ("Agribank, VietinBank, Vietcombank, BIDV rao bán nhiều nhà đất giá trị lớn để thu hồi nợ", "Xử lý nợ xấu"),
        ("Ngân hàng thu giữ nhiều xe sang, biệt thự để xử lý nợ xấu", "Tài sản đảm bảo"),
        ("Từ 10/2/2027: Quỹ tín dụng nhân dân sẽ bị trừ điểm, hạ bậc xếp hạng", "NHNN"),
        ("Bốn bài toán đau đầu của các ngân hàng trung ương năm 2027", "Fed, ECB, BoJ"),
        ("NCB sẽ tài trợ vốn cho dự án Đầu tư xây dựng tuyến đường kết nối Sân bay Gia Bình với Thủ đô Hà Nội", "Tài trợ dự án"),
        ("Kiểm soát, nghiêm cấm việc dùng tài khoản, thẻ ngân hàng, ví điện tử để chuyển tiền cờ bạc, cá độ bóng đá", "Tuân thủ phòng chống rửa tiền"),
        ("TRỰC TIẾPNgân hàng muốn Kho bạc Nhà nước báo trước 31 ngày khi rút tiền, vì sao vậy?", "Thanh khoản"),
        ("BIDV giảm giá sốc khoản nợ hơn 500 tỷ đồng để xử lý nợ xấu", "Thu hồi nợ"),
        ("NHNN cảnh báo rủi ro rửa tiền từ bitcoin và tiền ảo", "Chính sách NHNN"),
        ("NHNN thúc các ngân hàng công bố lãi suất cho vay trước 1/4", "Chính sách lãi suất cho vay"),
        ("Ngân hàng Nhà nước giảm lãi suất điều hành lần thứ 4, áp dụng từ 19/6", "Lãi suất điều hành"),
        ("Ngân hàng Nhà nước hạ lãi suất điều hành lần 3 trong năm 2023, áp dụng từ 25/5", "Lãi suất điều hành"),
        ("Ngân hàng Nhà nước giảm loạt lãi suất điều hành từ 3/4", "Chính sách tiền tệ"),
        ("Ngân hàng Nhà nước giảm loạt lãi suất điều hành kể từ 15/3", "Chính sách tiền tệ"),
    ]
    for title, summary in should_keep:
        tickers = _detect_bank_tickers_strict(title, "", bank_set)
        assert _is_banking_relevant(title, summary, tickers), f"False positive drop on: {title}"

    for extra_reject in [
        ("Thêm một phòng chờ đẳng cấp tại Sân bay Quốc tế Đà Nẵng", "Đặc quyền thẻ"),
        ("Chỉ còn 24 giờ để vote tại FChoice Awards 2026: một ngân hàng bứt phá", "Bình chọn"),
        ("Techcombank được tôn vinh tại ACGS20 và VNCG50 năm 2026", "Giải thưởng"),
        ("Chủ tịch Tập đoàn Vingroup, Hòa Phát, Techcombank, VPBank học trường đại học nào?", "Đời sống"),
        ("ACB Golf Invitational 2026: Một năm hiện thực hóa cam kết", "Sự kiện thể thao"),
        ("Khách hàng may mắn 'đón lộc' hơn 686 triệu đồng từ BIDV", "Trúng thưởng"),
    ]:
        tickers = _detect_bank_tickers_strict(extra_reject[0], "", bank_set)
        assert not _is_banking_relevant(extra_reject[0], extra_reject[1], tickers), f"Should reject: {extra_reject[0]}"

    assert _infer_topic_code("Ngân hàng Nhà nước dự kiến bơm thêm 24.500 tỷ đồng", "OMO") == "SBV_MONETARY_POLICY"
    assert _infer_topic_code("Cổ đông SHB đón song hỷ: trả cổ tức bằng cổ phiếu", "") == "EARNINGS_CAPITAL_DIVIDEND"
    assert _infer_topic_code("ABBank đặt cọc 1.300 tỷ để thuê trụ sở mới", "Cổ phiếu ABB tăng giá") == "GOVERNANCE_EXECUTIVE_LEGAL"
    assert _infer_topic_code("BIDV mở rộng thanh toán số với Samsung Pay và Garmin Pay", "") == "DIGITAL_RETAIL_ECOSYSTEM"
    assert _infer_topic_code("Fundiin cùng ngân hàng SinoPac phát triển giải pháp tài chính số", "") == "DIGITAL_RETAIL_ECOSYSTEM"
    assert _infer_topic_code("Vietcombank rao bán nhiều nhà đất để thu hồi nợ", "") == "ASSET_QUALITY_NPL"
    assert _infer_topic_code("NHNN yêu cầu các ngân hàng giảm lãi suất cho vay", "") == "CREDIT_DEPOSIT_RATES"
    assert "PGB" in _detect_bank_tickers_strict("PG Bank muốn dừng sáp nhập vào HDBank", "", {"PGB", "HDB"})
    assert "HDB" in _detect_bank_tickers_strict("PG Bank muốn dừng sáp nhập vào HDBank", "", {"PGB", "HDB"})


def test_cli_15_and_cli_06_share_single_src_core_without_importlib_hacks():
    cli15_path = Path(__file__).resolve().parents[2] / "apps" / "data_pipelines" / "cli_15_vm_daily_incremental_sync.py"
    cli06_path = Path(__file__).resolve().parents[2] / "apps" / "data_pipelines" / "cli_06_curate_domain_signals.py"
    cli03_path = Path(__file__).resolve().parents[2] / "apps" / "data_pipelines" / "cli_03_ingest_domain_feeds.py"
    news_curator_path = Path(__file__).resolve().parents[2] / "src" / "layer2_silver_curation" / "news_nlp" / "news_gold_curator.py"

    cli15_src = cli15_path.read_text(encoding="utf-8")
    cli06_src = cli06_path.read_text(encoding="utf-8")
    cli03_src = cli03_path.read_text(encoding="utf-8")
    news_curator_src = news_curator_path.read_text(encoding="utf-8")

    # Zero importlib hacks or duplicated rule constants in cli_15
    assert "_load_collector_module" not in cli15_src
    assert "_CONSUMER_PR_RE" not in cli15_src
    assert "_DAILY_DEPOSIT_RATE_TABLE_RE" not in cli15_src
    assert "BANK_BRAND_ALIASES" not in cli15_src
    assert "EXCHANGE_LIMIT_MAP" not in cli15_src
    assert "append_bronze_parquet_idempotent" in cli15_src
    assert "evaluate_staging_dq_gate" in cli15_src
    assert "compute_incremental_bank_features" in cli15_src
    assert len(cli15_src.splitlines()) < 750

    # Strict ingest vs curate separation and shared core imports
    assert "from src.layer2_silver_curation.news_nlp.news_rules import" in news_curator_src
    assert "MacroCollector" in cli03_src
    assert "MacroCollector" not in cli06_src
    assert "def curate_silver_macro_from_bronze" not in cli06_src
    assert "from src.layer2_silver_curation.macro_curator import" in cli06_src


def test_cli_21_compute_incremental_bank_features_pure_python_no_sqlite():
    from src.layer3_gold_analytics.feature_store_builder import compute_incremental_bank_features

    bars = pd.DataFrame(
        [
            {
                "symbol": "VCB", "timeframe": "1D", "date_id": date(2026, 12, d),
                "bar_time": pd.Timestamp(2026, 12, d, 15, 0),
                "open": 90.0 + d * 0.1, "high": 91.0 + d * 0.1, "low": 89.0 + d * 0.1,
                "close": 90.5 + d * 0.1, "volume": 100000 + d * 1000,
            }
            for d in range(1, 20)
        ]
    )
    existing = bars.head(10).copy()
    existing["feature_time"] = existing["bar_time"]
    existing["timestamp"] = existing["bar_time"]
    existing["log_return"] = 0.0
    existing["volatility_20"] = 0.1
    existing["vwap"] = existing["close"]
    existing["bb_middle"] = existing["close"]
    existing["bb_upper"] = existing["close"] + 1
    existing["bb_lower"] = existing["close"] - 1
    existing["bb_bandwidth"] = 0.02
    existing["news_count_7d"] = 0.0
    existing["sentiment_score_weighted"] = None
    existing["sentiment_confidence_avg"] = None
    existing["_calculated_at"] = pd.Timestamp.now(tz="Asia/Saigon")
    existing["year"] = 2026
    existing["quarter"] = 3
    existing["roe"] = 0.2
    existing["interbank_on"] = 4.0
    macro = pd.DataFrame([{"date": "2026-12-19", "vn10y": 3.0, "yield_slope_10_2": 0.8, "is_yield_inverted": False, "slope_confidence": "HIGH", "refinancing_rate": 4.5, "interbank_on": 4.1, "usd_vnd_central": 24300.0}])

    merged, added = compute_incremental_bank_features(existing, bars, macro, cutoff_map={"1D": pd.Timestamp("2026-12-11")})
    assert added == 9
    assert len(merged) == 19
    assert pd.notna(merged.iloc[-1]["log_return"])
    assert pd.notna(merged.iloc[-1]["vwap"])
    assert merged.iloc[-1]["interbank_on"] == 4.1


def test_sync_news_coerces_timestamp_date_id_to_date32_without_arrow_error(tmp_path: Path, monkeypatch):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from apps.data_pipelines import cli_15_vm_daily_incremental_sync as cli15

    paths = cli15._data_paths(tmp_path)
    for k in ("bronze_news", "silver_news", "gold_news", "quarantine_news"):
        paths[k].parent.mkdir(parents=True, exist_ok=True)

    # Seed existing Gold & Silver parquet with drifted timestamp[us] date columns (reproducing 2027-01-02 VM failure)
    silver_existing = pd.DataFrame(
        [
            {
                "article_id": "old1",
                "title": "Vietcombank cong bo ket qua kinh doanh quy 4",
                "published_at": "2026-12-30 09:00:00",
                "published_date": pd.Timestamp("2026-12-30"),
                "summary": "Loi nhuan ngan hang",
                "content": "Loi nhuan ngan hang",
                "url": "https://cafef.vn/old-vcb.chn",
                "source": "cafef",
                "source_domain": "cafef.vn",
                "image_url": "",
                "stream_type": "FINANCIAL_NEWS",
                "inferred_tickers": "VCB",
                "primary_ticker": "VCB",
                "banking_topic_code": "EARNINGS_CAPITAL_DIVIDEND",
                "salience_score": 0.8,
                "is_quant_relevant": 1,
                "simhash_64": "0123456789abcdef",
                "sentiment_score": 0.2,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.8,
                "_ingested_at": "2026-12-30T09:00:00Z",
            }
        ]
    )
    silver_table = pa.Table.from_pandas(silver_existing, preserve_index=False)
    silver_idx = silver_table.schema.get_field_index("published_date")
    silver_table = silver_table.set_column(silver_idx, "published_date", silver_table.column(silver_idx).cast(pa.timestamp("us")))
    pq.write_table(silver_table, paths["silver_news"])

    gold_existing = pd.DataFrame(
        [
            {
                "article_id": "old1",
                "symbol": "VCB",
                "inferred_tickers": "VCB",
                "banking_topic_code": "EARNINGS_CAPITAL_DIVIDEND",
                "title": "Vietcombank cong bo ket qua kinh doanh quy 4",
                "published_time": pd.Timestamp("2026-12-30 09:00:00"),
                "date_id": pd.Timestamp("2026-12-30"),
                "summary": "Loi nhuan ngan hang",
                "content": "Loi nhuan ngan hang",
                "url": "https://cafef.vn/old-vcb.chn",
                "source_domain": "cafef.vn",
                "image_url": "",
                "stream_type": "FINANCIAL_NEWS",
                "salience_score": 0.8,
                "is_quant_relevant": 1,
                "sentiment_score": 0.2,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.8,
            }
        ]
    )
    gold_table = pa.Table.from_pandas(gold_existing, preserve_index=False)
    date_idx = gold_table.schema.get_field_index("date_id")
    gold_table = gold_table.set_column(date_idx, "date_id", gold_table.column(date_idx).cast(pa.timestamp("us")))
    pq.write_table(gold_table, paths["gold_news"])

    pd.DataFrame(
        columns=[
            "article_id", "symbol", "published_at", "title", "summary", "url",
            "source", "image_url", "salience_score", "quarantine_reason", "quarantined_at",
        ]
    ).to_parquet(paths["quarantine_news"], index=False)

    monkeypatch.setattr(cli15, "CAFEF_RSS_ENDPOINTS", [("cafef_banking", "https://cafef.vn/test.rss")])
    monkeypatch.setattr(
        cli15.NewsCrawler,
        "fetch_rss_feed",
        lambda self, rss_url, source_tag="": [
            {
                "url": "https://cafef.vn/vcb-tang-von-2027.chn",
                "title": "Vietcombank trinh phuong an tang von dieu le nam 2027",
                "summary": "VCB du kien chia co tuc bang co phieu",
                "published_at": "2027-01-02 08:30:00",
                "image_url": "",
            }
        ],
    )
    monkeypatch.setattr(cli15.NewsCrawler, "crawl_vneconomy_banking", lambda self, max_pages=1: [])

    # Enforce out-of-core execution: sync_news must NOT load full-text Parquet via pd.read_parquet
    real_read_parquet = pd.read_parquet

    def _forbid_news_pandas_load(p, *args, **kwargs):
        if any(name in str(p) for name in ("silver_news", "gold_fact_news", "quarantine_news")):
            raise AssertionError(f"sync_news loaded full-text parquet into Pandas RAM: {p}")
        return real_read_parquet(p, *args, **kwargs)

    monkeypatch.setattr(pd, "read_parquet", _forbid_news_pandas_load)

    res = cli15.sync_news(paths, ["VCB"], skip_fetch=False)
    monkeypatch.setattr(pd, "read_parquet", real_read_parquet)
    assert res["news_added"] == 1

    gold_out_pf = pq.ParquetFile(paths["gold_news"])
    silver_out_pf = pq.ParquetFile(paths["silver_news"])
    assert str(gold_out_pf.schema_arrow.field("date_id").type) == "date32[day]"
    assert str(silver_out_pf.schema_arrow.field("published_date").type) == "date32[day]"
    assert len(real_read_parquet(paths["gold_news"])) == 2


def test_coerce_temporal_cols_handles_null_dates_and_writes_date32(tmp_path: Path):
    import pyarrow.parquet as pq
    from apps.data_pipelines.cli_15_vm_daily_incremental_sync import _coerce_temporal_cols, _write_parquet_atomic

    df = pd.DataFrame(
        {
            "date_id": [pd.Timestamp("2026-12-30"), date(2027, 1, 2), None],
            "published_time": [pd.Timestamp("2026-12-30 09:00:00"), "2027-01-02 08:30:00", None],
        }
    )
    out = _coerce_temporal_cols(df.copy(), date_cols=("date_id",), ts_cols=("published_time",))
    pq_path = tmp_path / "mixed_null_dates.parquet"
    _write_parquet_atomic(out, pq_path)
    schema = pq.ParquetFile(pq_path).schema_arrow
    assert str(schema.field("date_id").type) == "date32[day]"
    loaded = pd.read_parquet(pq_path)
    assert loaded["date_id"].iloc[0] == date(2026, 12, 30)
    assert loaded["date_id"].iloc[1] == date(2027, 1, 2)
    assert pd.isna(loaded["date_id"].iloc[2])


def test_storage_io_and_cli_15_drain_duckdb_results_without_fetchone():
    root = Path(__file__).resolve().parents[2]
    storage_src = (root / "src" / "foundation" / "storage_io.py").read_text(encoding="utf-8")
    cli15_src = (root / "apps" / "data_pipelines" / "cli_15_vm_daily_incremental_sync.py").read_text(encoding="utf-8")
    assert ".fetchone(" not in storage_src
    assert ".fetchone(" not in cli15_src
