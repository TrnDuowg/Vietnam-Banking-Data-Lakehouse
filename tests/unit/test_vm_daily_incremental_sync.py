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

    monkeypatch.setenv("DA2_DLQ_ROOT", str(tmp_path / "dlq_v2"))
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
    assert pd.Timestamp(loaded["published_time"].iloc[1]) == pd.Timestamp("2027-01-02 08:30:00")
    assert pd.isna(loaded["published_time"].iloc[2])


def test_storage_io_and_cli_15_drain_duckdb_results_without_fetchone():
    root = Path(__file__).resolve().parents[2]
    storage_src = (root / "src" / "foundation" / "storage_io.py").read_text(encoding="utf-8")
    cli15_src = (root / "apps" / "data_pipelines" / "cli_15_vm_daily_incremental_sync.py").read_text(encoding="utf-8")
    assert ".fetchone(" not in storage_src
    assert ".fetchone(" not in cli15_src


def _seed_minimal_news_parquets(paths: dict[str, Path]) -> None:
    for k in ("bronze_news", "silver_news", "gold_news", "quarantine_news"):
        paths[k].parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "article_id": "seed1",
                "title": "Vietcombank cong bo ket qua kinh doanh quy 4",
                "published_at": "2026-12-30 09:00:00",
                "published_date": date(2026, 12, 30),
                "summary": "Loi nhuan ngan hang",
                "content": "Loi nhuan ngan hang",
                "url": "https://cafef.vn/seed-vcb.chn",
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
    ).to_parquet(paths["silver_news"], index=False)
    pd.DataFrame(
        [
            {
                "article_id": "seed1",
                "symbol": "VCB",
                "inferred_tickers": "VCB",
                "banking_topic_code": "EARNINGS_CAPITAL_DIVIDEND",
                "title": "Vietcombank cong bo ket qua kinh doanh quy 4",
                "published_time": pd.Timestamp("2026-12-30 09:00:00"),
                "date_id": date(2026, 12, 30),
                "summary": "Loi nhuan ngan hang",
                "content": "Loi nhuan ngan hang",
                "url": "https://cafef.vn/seed-vcb.chn",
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
    ).to_parquet(paths["gold_news"], index=False)
    pd.DataFrame(
        columns=[
            "article_id", "symbol", "published_at", "title", "summary", "url",
            "source", "image_url", "salience_score", "quarantine_reason", "quarantined_at",
        ]
    ).to_parquet(paths["quarantine_news"], index=False)


def test_sync_news_260_daily_rss_rows_not_blocked_and_all_invalid_small_batch_dropped(tmp_path: Path, monkeypatch):
    from apps.data_pipelines import cli_15_vm_daily_incremental_sync as cli15

    # Case A: 260 valid banking RSS rows spanning 2 days in 2027 must NOT trip single_date_fallback_guard
    root_a = tmp_path / "case_a"
    paths_a = cli15._data_paths(root_a)
    _seed_minimal_news_parquets(paths_a)
    monkeypatch.setenv("DA2_DLQ_ROOT", str(root_a / "dlq_v2"))
    monkeypatch.setattr(cli15, "CAFEF_RSS_ENDPOINTS", [("cafef_banking", "https://cafef.vn/test.rss")])
    rss_260 = [
        {
            "url": f"https://cafef.vn/vcb-tang-von-{i}.chn",
            "title": f"Vietcombank trien khai goi tin dung uu dai so {i}",
            "summary": f"VCB cap nhat ke hoach tin dung nam 2027 dot {i}",
            "published_at": "2027-01-02 08:30:00" if i < 150 else "2027-01-01 21:00:00",
            "image_url": "",
        }
        for i in range(260)
    ]
    monkeypatch.setattr(cli15.NewsCrawler, "fetch_rss_feed", lambda self, rss_url, source_tag="": rss_260)
    monkeypatch.setattr(cli15.NewsCrawler, "crawl_vneconomy_banking", lambda self, max_pages=1: [])

    res_a = cli15.sync_news(paths_a, ["VCB"], skip_fetch=False)
    assert res_a.get("cb_tripped", 0) == 0
    assert res_a["news_added"] == 260
    assert res_a["bronze_news_appended"] == 260
    assert len(pd.read_parquet(paths_a["silver_news"])) == 261
    assert len(pd.read_parquet(paths_a["gold_news"])) == 261
    assert not (root_a / "dlq_v2").exists()

    # Case B: < 50 rows where 100% fail contract (title < 8 chars) MUST NOT bypass filter into Silver/Gold
    root_b = tmp_path / "case_b"
    paths_b = cli15._data_paths(root_b)
    _seed_minimal_news_parquets(paths_b)
    monkeypatch.setenv("DA2_DLQ_ROOT", str(root_b / "dlq_v2"))
    bad_5 = [
        {
            "url": f"https://cafef.vn/bad-{i}.chn",
            "title": f"VCB {i}",
            "summary": "Ngan hang Vietcombank",
            "published_at": "2027-01-02 09:00:00",
            "image_url": "",
        }
        for i in range(5)
    ]
    monkeypatch.setattr(cli15.NewsCrawler, "fetch_rss_feed", lambda self, rss_url, source_tag="": bad_5)
    res_b = cli15.sync_news(paths_b, ["VCB"], skip_fetch=False)
    assert res_b.get("cb_tripped", 0) == 0
    assert res_b["news_added"] == 0
    assert res_b["news_quarantined"] == 5
    assert len(pd.read_parquet(paths_b["silver_news"])) == 1
    assert len(pd.read_parquet(paths_b["gold_news"])) == 1
    assert len(list((root_b / "dlq_v2").rglob("*.parquet"))) >= 1


def test_sync_news_mixed_coerce_null_mapping_and_cb_block(tmp_path: Path, monkeypatch):
    from apps.data_pipelines import cli_15_vm_daily_incremental_sync as cli15

    # Row 0 invalid title -> dropped; Row 1 synthetic image URL -> coerced to ""; Row 2 valid image URL -> preserved
    root_m = tmp_path / "mixed"
    paths_m = cli15._data_paths(root_m)
    _seed_minimal_news_parquets(paths_m)
    monkeypatch.setenv("DA2_DLQ_ROOT", str(root_m / "dlq_v2"))
    monkeypatch.setattr(cli15, "CAFEF_RSS_ENDPOINTS", [("cafef_banking", "https://cafef.vn/test.rss")])
    mixed = [
        {"url": "https://cafef.vn/bad-0.chn", "title": "short", "summary": "Vietcombank", "published_at": "2027-01-02 09:00:00", "image_url": "https://cafefcdn.com/valid0.jpg"},
        {"url": "https://cafef.vn/vcb-coerced-1.chn", "title": "Vietcombank tang lai suat tien gui ky han 12 thang", "summary": "VCB cap nhat bieu lai suat", "published_at": "2027-01-02 09:05:00", "image_url": "https://cafefcdn.com/thumb_w/1200/khong-co-duoi-anh"},
        {"url": "https://cafef.vn/tcb-valid-2.chn", "title": "Techcombank bao lai truoc thue nam 2026 tang manh", "summary": "TCB cong bo ket qua kinh doanh", "published_at": "2027-01-02 09:10:00", "image_url": "https://cafefcdn.com/thumb_w/1200/real-photo.jpg"},
    ]
    monkeypatch.setattr(cli15.NewsCrawler, "fetch_rss_feed", lambda self, rss_url, source_tag="": mixed)
    monkeypatch.setattr(cli15.NewsCrawler, "crawl_vneconomy_banking", lambda self, max_pages=1: [])

    res_m = cli15.sync_news(paths_m, ["VCB", "TCB"], skip_fetch=False)
    assert res_m["news_added"] == 2
    assert res_m["bronze_news_appended"] == 3
    assert res_m["news_quarantined"] == 1
    gold_m = pd.read_parquet(paths_m["gold_news"])
    img_by_url = dict(zip(gold_m["url"], gold_m["image_url"]))
    assert img_by_url["https://cafef.vn/vcb-coerced-1.chn"] == ""
    assert img_by_url["https://cafef.vn/tcb-valid-2.chn"] == "https://cafefcdn.com/thumb_w/1200/real-photo.jpg"

    # >=50 rows with >15% invalid titles MUST block Silver/Gold writes
    root_cb = tmp_path / "cb_block"
    paths_cb = cli15._data_paths(root_cb)
    _seed_minimal_news_parquets(paths_cb)
    monkeypatch.setenv("DA2_DLQ_ROOT", str(root_cb / "dlq_v2"))
    bad_60 = [
        {"url": f"https://cafef.vn/cb-{i}.chn", "title": "x" if i < 12 else f"Vietcombank ban tin tai chinh so {i}", "summary": "VCB", "published_at": "2027-01-02 09:00:00", "image_url": ""}
        for i in range(60)
    ]
    monkeypatch.setattr(cli15.NewsCrawler, "fetch_rss_feed", lambda self, rss_url, source_tag="": bad_60)
    res_cb = cli15.sync_news(paths_cb, ["VCB"], skip_fetch=False)
    assert res_cb["cb_tripped"] == 1
    assert res_cb["news_added"] == 0
    assert len(pd.read_parquet(paths_cb["gold_news"])) == 1


def test_sync_market_bars_blocks_cb_handles_empty_valid_and_preserves_null_volume(tmp_path: Path, monkeypatch):
    from apps.data_pipelines import cli_15_vm_daily_incremental_sync as cli15

    # _normalize_bar_units must NOT mask null/fractional volume as 0
    norm = cli15._normalize_bar_units(
        pd.DataFrame([{"symbol": "VCB", "timestamp": "2027-01-02 15:00:00", "open": 90000, "high": 91000, "low": 89000, "close": 90500, "volume": None}]),
        {"VCB": "HOSE"},
        "1D",
    )
    assert pd.isna(norm["volume"].iloc[0])

    def _seed_market(root: Path) -> dict[str, Path]:
        paths = cli15._data_paths(root)
        for k in ("bronze_bars", "silver_bars", "gold_bars", "gold_indices", "quarantine_news"):
            paths[k].parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([{"symbol": "VCB", "exchange": "HOSE", "timeframe": "1D", "trading_date": date(2026, 12, 30), "timestamp": "2026-12-30 15:00:00", "open": 90.0, "high": 91.0, "low": 89.0, "close": 90.5, "volume": 1000, "value": 90.5, "daily_price_limit_pct": 0.07, "is_anomaly": 0, "data_tier": "REAL_API"}]).to_parquet(paths["silver_bars"], index=False)
        pd.DataFrame([{"symbol": "VCB", "timeframe": "1D", "date_id": date(2026, 12, 30), "bar_time": pd.Timestamp("2026-12-30 15:00:00"), "open": 90.0, "high": 91.0, "low": 89.0, "close": 90.5, "volume": 1000, "value": 90.5, "data_tier": "REAL_API"}]).to_parquet(paths["gold_bars"], index=False)
        pd.DataFrame([{"symbol": "VNINDEX", "timeframe": "1D", "trading_date": "2026-12-30", "timestamp": "2026-12-30 15:00:00", "open": 1200.0, "high": 1210.0, "low": 1195.0, "close": 1205.0, "volume": 500000, "data_tier": "REAL_API"}]).to_parquet(paths["gold_indices"], index=False)
        return paths

    # Small all-invalid batch (< 50) skips Silver/Gold overwrite but still updates indices
    root_s = tmp_path / "mkt_small"
    paths_s = _seed_market(root_s)
    monkeypatch.setenv("DA2_DLQ_ROOT", str(root_s / "dlq_v2"))
    monkeypatch.setattr(
        cli15.MarketCollector,
        "fetch_bars",
        lambda self, sym, start_date, end_date, timeframe="1D": pd.DataFrame(
            [{"symbol": sym, "timestamp": "2027-01-02 15:00:00", "open": 90, "high": 80, "low": 85, "close": 88, "volume": None}]
        ) if timeframe == "1D" else pd.DataFrame(),
    )
    monkeypatch.setattr(
        cli15.MarketCollector,
        "fetch_index_bars",
        lambda self, idx, start_date, end_date, timeframe="1D": pd.DataFrame(
            [{"symbol": idx, "timeframe": "1D", "timestamp": "2027-01-02 15:00:00", "open": 1210.0, "high": 1220.0, "low": 1205.0, "close": 1215.0, "volume": 600000}]
        ) if idx == "VNINDEX" else pd.DataFrame(),
    )
    res_s = cli15.sync_market_bars_and_indices(paths_s, ["VCB"], {"VCB": "HOSE"}, skip_fetch=False)
    assert res_s.get("cb_tripped", 0) == 0
    assert res_s["bars_added"] == 0
    assert res_s["indices_added"] == 1
    assert len(pd.read_parquet(paths_s["gold_bars"])) == 1

    # >=50 rows with >10% invalid geometry trips market_bars CB
    root_b = tmp_path / "mkt_cb"
    paths_b = _seed_market(root_b)
    monkeypatch.setenv("DA2_DLQ_ROOT", str(root_b / "dlq_v2"))
    bad_bars = pd.DataFrame(
        [{"symbol": "VCB", "timestamp": f"2026-11-{(i % 28) + 1:02d} 15:00:00", "open": 90, "high": 80 if i < 10 else 92, "low": 89, "close": 90, "volume": 1000} for i in range(60)]
    )
    monkeypatch.setattr(cli15.MarketCollector, "fetch_bars", lambda self, sym, start_date, end_date, timeframe="1D": bad_bars if timeframe == "1D" else pd.DataFrame())
    res_b = cli15.sync_market_bars_and_indices(paths_b, ["VCB"], {"VCB": "HOSE"}, skip_fetch=False)
    assert res_b["cb_tripped"] == 1
    assert len(pd.read_parquet(paths_b["gold_bars"])) == 1


def test_storage_io_upsert_pk_guard_and_transactional_view_materialization(tmp_path: Path):
    import duckdb
    import pytest
    from src.foundation.storage_io import materialize_tables_to_duckdb, upsert_parquet_out_of_core

    pq_path = tmp_path / "gold's_table.parquet"
    pd.DataFrame([{"k1": "a", "k2": None, "val": 1}, {"k1": "b", "k2": "x", "val": 2}]).to_parquet(pq_path, index=False)

    # Missing pk_cols must raise instead of wiping historical Parquet!
    with pytest.raises(ValueError, match="Missing pk_cols"):
        upsert_parquet_out_of_core(pq_path, [{"k1": "c", "val": 3}], ("typo_pk",))
    assert len(pd.read_parquet(pq_path)) == 2

    # NULL composite PK IS NOT DISTINCT FROM updates in place without duplicating
    cnt = upsert_parquet_out_of_core(pq_path, [{"k1": "a", "k2": None, "val": 99}, {"k1": "c", "k2": "y", "val": 3}], ("k1", "k2"))
    assert cnt == 3
    out = pd.read_parquet(pq_path)
    assert int(out.loc[out["k1"] == "a", "val"].iloc[0]) == 99

    # Transactional VIEW -> BASE TABLE replacement, and rollback preserves VIEW on bad Parquet path
    db_path = tmp_path / "test_mat.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute("CREATE SCHEMA gold; CREATE SCHEMA silver;")
    con.execute(f"CREATE VIEW gold.fact_macro_daily AS SELECT * FROM read_parquet('{pq_path.resolve().as_posix().replace(chr(39), chr(39)*2)}');")
    con.execute(f"CREATE VIEW silver.news_articles_enriched AS SELECT * FROM read_parquet('{pq_path.resolve().as_posix().replace(chr(39), chr(39)*2)}');")
    con.close()

    with pytest.raises(Exception):
        materialize_tables_to_duckdb(db_path, [("gold", "fact_macro_daily", tmp_path / "missing.parquet")], materialize_all_updated=True)
    con = duckdb.connect(str(db_path), read_only=True)
    assert con.execute("SELECT table_type FROM information_schema.tables WHERE table_schema='gold' AND table_name='fact_macro_daily'").fetchall()[0][0] == "VIEW"
    con.close()

    materialize_tables_to_duckdb(
        db_path,
        [("gold", "fact_macro_daily", pq_path), ("silver", "news_articles_enriched", pq_path)],
        materialize_all_updated=False,
    )
    con = duckdb.connect(str(db_path), read_only=True)
    assert con.execute("SELECT table_type FROM information_schema.tables WHERE table_schema='gold' AND table_name='fact_macro_daily'").fetchall()[0][0] == "BASE TABLE"
    assert con.execute("SELECT table_type FROM information_schema.tables WHERE table_schema='silver' AND table_name='news_articles_enriched'").fetchall()[0][0] == "VIEW"
    con.close()


def test_cli_15_main_exit_codes_0_1_2_and_atomic_summary(tmp_path: Path, monkeypatch):
    import duckdb
    import json
    import sys
    from apps.data_pipelines import cli_15_vm_daily_incremental_sync as cli15

    db_path = tmp_path / "banking_lakehouse.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute("CREATE SCHEMA mdm; CREATE SCHEMA gold;")
    con.execute("CREATE TABLE mdm.banks (ticker VARCHAR, current_exchange VARCHAR); INSERT INTO mdm.banks VALUES ('VCB','HOSE'),('SECTOR','ALL');")
    for tbl in cli15.MATERIALIZED_TABLES:
        sch, name = tbl.split(".")
        con.execute(f"CREATE TABLE {sch}.{name} (id VARCHAR); INSERT INTO {sch}.{name} VALUES ('1');")
    con.close()

    monkeypatch.setattr(cli15, "extend_calendars", lambda paths: {"mdm_calendar_added": 0, "dim_date_added": 0})
    monkeypatch.setattr(cli15, "sync_investor_flow", lambda paths, syms, skip_fetch=False: {"flow_added": 0, "bronze_flow_appended": 0})
    monkeypatch.setattr(cli15, "sync_news", lambda paths, syms, skip_fetch=False: {"news_added": 0, "bronze_news_appended": 0, "news_quarantined": 0})
    monkeypatch.setattr(cli15, "sync_macro", lambda paths, skip_fetch=False: {"macro_rows_added": 0, "macro_changed": 1, "bronze_macro_appended": 0})
    monkeypatch.setattr(cli15, "sync_bank_features", lambda paths: {"features_added": 0})
    monkeypatch.setattr(cli15, "materialize_updated_tables_to_duckdb", lambda paths, materialize_all_updated=False: None)

    summary_p = tmp_path / "summary.json"
    monkeypatch.setattr(sys, "argv", ["cli_15", "--data-root", str(tmp_path), "--summary-json", str(summary_p)])

    # rc=0 and data_changed=True when macro_changed=1 even if total_new_rows=0
    monkeypatch.setattr(cli15, "sync_market_bars_and_indices", lambda paths, syms, ex, skip_fetch=False: {"bars_added": 0, "bronze_bars_appended": 0, "indices_added": 0, "bars_1w_updated": 0})
    monkeypatch.setattr(cli15, "verify_integrity", lambda paths, pc, ps, materialize_duckdb=False: {"ok": True, "errors": [], "counts": {}, "db_size_bytes": 1})
    assert cli15.main() == 0
    s0 = json.loads(summary_p.read_text(encoding="utf-8"))
    assert s0["data_changed"] is True
    assert s0["total_new_rows"] == 0

    # rc=1 when integrity gate fails
    monkeypatch.setattr(cli15, "verify_integrity", lambda paths, pc, ps, materialize_duckdb=False: {"ok": False, "errors": ["boom"], "counts": {}, "db_size_bytes": 1})
    assert cli15.main() == 1

    # rc=2 when contract CB tripped
    monkeypatch.setattr(cli15, "sync_market_bars_and_indices", lambda paths, syms, ex, skip_fetch=False: {"bars_added": 0, "bronze_bars_appended": 0, "indices_added": 0, "bars_1w_updated": 0, "cb_tripped": 1})
    monkeypatch.setattr(cli15, "verify_integrity", lambda paths, pc, ps, materialize_duckdb=False: {"ok": True, "errors": [], "counts": {}, "db_size_bytes": 1})
    assert cli15.main() == 2


def test_compute_incremental_bank_features_emits_zero_future_warning():
    import warnings
    from src.layer3_gold_analytics.feature_store_builder import compute_incremental_bank_features

    bars_vcb = [
        {
            "symbol": "VCB", "timeframe": "1D", "date_id": date(2026, 12, d),
            "bar_time": pd.Timestamp(2026, 12, d, 15, 0),
            "open": 90.0 + d * 0.1, "high": 91.0 + d * 0.1, "low": 89.0 + d * 0.1,
            "close": 90.5 + d * 0.1, "volume": 100000 + d * 1000,
        }
        for d in range(1, 20)
    ]
    bars_new = [
        {
            "symbol": "TCB", "timeframe": "1D", "date_id": date(2026, 12, d),
            "bar_time": pd.Timestamp(2026, 12, d, 15, 0),
            "open": 25.0, "high": 26.0, "low": 24.5, "close": 25.5, "volume": 50000,
        }
        for d in range(10, 15)
    ]
    bars = pd.DataFrame(bars_vcb + bars_new)
    existing = pd.DataFrame(bars_vcb[:10]).copy()
    existing["feature_time"] = existing["bar_time"]
    existing["timestamp"] = existing["bar_time"]
    for col in ("log_return", "volatility_20", "vwap", "bb_middle", "bb_upper", "bb_lower", "bb_bandwidth", "news_count_7d"):
        existing[col] = 0.1
    existing["sentiment_score_weighted"] = pd.Series([None] * len(existing), dtype="float64")
    existing["sentiment_confidence_avg"] = pd.Series([None] * len(existing), dtype="object")
    existing["year"] = pd.Series([2026] * len(existing), dtype="int64")
    existing["is_yield_inverted"] = pd.Series([False] * len(existing), dtype="bool")
    existing["vn10y_yield"] = 2.8
    existing["interbank_on"] = 3.0
    existing["usd_vnd_central"] = 25000.0
    existing["_calculated_at"] = pd.Series(
        [pd.Timestamp("2026-12-14 12:36:52", tz="UTC")] * len(existing),
        dtype="datetime64[us, UTC]",
    )

    macro = pd.DataFrame(
        [
            {"date": "2026-12-10", "vn10y": 2.9, "yield_slope_10_2": 0.4, "is_yield_inverted": False, "slope_confidence": "HIGH", "refinancing_rate": 4.5, "interbank_on": 3.1, "usd_vnd_central": 25100.0},
            {"date": "2026-12-15", "vn10y": 3.4, "yield_slope_10_2": 0.6, "is_yield_inverted": True, "slope_confidence": "HIGH", "refinancing_rate": 4.5, "interbank_on": 4.0, "usd_vnd_central": 25400.0},
            {"date": "2027-05-31", "vn10y": 9.9, "yield_slope_10_2": -2.0, "is_yield_inverted": True, "slope_confidence": "LOW", "refinancing_rate": 9.0, "interbank_on": 9.9, "usd_vnd_central": 30000.0},
        ]
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", FutureWarning)
        warnings.simplefilter("error", RuntimeWarning)
        merged, added = compute_incremental_bank_features(
            existing, bars, macro, cutoff_map={"1D": pd.Timestamp("2026-12-08")}
        )
        merged_empty_ret, _ = compute_incremental_bank_features(
            existing, bars, macro, cutoff_map={"1D": pd.Timestamp("2026-12-01")}
        )
        merged_no_macro, _ = compute_incremental_bank_features(
            existing, bars, pd.DataFrame(), cutoff_map={"1D": pd.Timestamp("2026-12-08")}
        )

    assert len(merged) == 24
    assert added == 14
    assert list(merged.columns) == list(existing.columns)
    assert merged["sentiment_score_weighted"].dtype == existing["sentiment_score_weighted"].dtype
    assert merged["_calculated_at"].dtype == existing["_calculated_at"].dtype
    assert list(merged_empty_ret.columns) == list(existing.columns)
    assert merged_empty_ret["sentiment_score_weighted"].dtype == existing["sentiment_score_weighted"].dtype
    d12 = merged[(merged["symbol"] == "VCB") & (merged["date_id"] == date(2026, 12, 12))].iloc[0]
    d16 = merged[(merged["symbol"] == "VCB") & (merged["date_id"] == date(2026, 12, 16))].iloc[0]
    assert d12["vn10y_yield"] == 2.9
    assert bool(d12["is_yield_inverted"]) is False
    assert d16["vn10y_yield"] == 3.4
    assert bool(d16["is_yield_inverted"]) is True
    assert not (merged["vn10y_yield"] == 9.9).any()
    assert len(merged_no_macro) == 24
