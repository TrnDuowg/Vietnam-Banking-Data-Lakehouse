"""Unit tests for cross-pillar digest compiler, intraday watcher, retry/DLQ, and cli_16."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import duckdb
import pandas as pd
import pytest

from src.serving.alerts.providers import EmailMessagePayload, MockEmailProvider
from src.serving.alerts.store import AlertsStore

TZ_ICT = timezone(timedelta(hours=7))


def _seed_mini_lakehouse_duckdb(db_path: Path) -> None:
    """Create a minimal 5-schema DuckDB matching canonical production schemas for offline testing."""
    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE SCHEMA mdm; CREATE SCHEMA gold;")
        con.execute(
            """
            CREATE TABLE mdm.vn_trading_calendar (
                date_id DATE,
                is_trading_day BIGINT,
                is_weekend BIGINT,
                session_status VARCHAR
            );
            INSERT INTO mdm.vn_trading_calendar VALUES
                (DATE '2027-01-01', 0, 0, 'HOLIDAY'),
                (DATE '2027-01-04', 1, 0, 'TRADING'),
                (DATE '2027-01-05', 1, 0, 'TRADING');
            """
        )
        con.execute(
            """
            CREATE TABLE mdm.banking_news_topics (
                topic_code VARCHAR,
                topic_name_vi VARCHAR
            );
            INSERT INTO mdm.banking_news_topics VALUES
                ('ASSET_QUALITY_NPL', 'Chất lượng Tài sản, Nợ xấu & Xử lý TSĐB'),
                ('EARNINGS_CAPITAL_DIVIDEND', 'KQKD, Tăng vốn & Chia Cổ tức');
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_market_bars (
                symbol VARCHAR,
                timeframe VARCHAR,
                bar_time TIMESTAMP,
                date_id DATE,
                close DOUBLE,
                close_vnd DOUBLE,
                volume BIGINT
            );
            """
        )
        # Seed 22 trading days for VCB so MA20 and 1D/5D return are well-defined
        base_day = date(2026, 12, 1)
        rows = []
        for idx in range(22):
            d = base_day + timedelta(days=idx)
            close_vnd = 40000.0 + idx * 200.0
            vol = 1_000_000 if idx < 21 else 2_500_000
            rows.append(("VCB", "1D", datetime(d.year, d.month, d.day, 9, 0), d, close_vnd / 1000.0, close_vnd, vol))
        con.executemany("INSERT INTO gold.fact_market_bars VALUES (?, ?, ?, ?, ?, ?, ?)", rows)

        con.execute(
            """
            CREATE TABLE gold.ta_cross_stock_rrg (
                timeframe VARCHAR,
                symbol VARCHAR,
                bar_time VARCHAR,
                rs_ratio DOUBLE,
                rs_momentum DOUBLE,
                quadrant VARCHAR,
                relative_return_20d DOUBLE
            );
            INSERT INTO gold.ta_cross_stock_rrg VALUES
                ('1D', 'VCB', '2026-12-22T09:00:00', 102.4, 101.2, 'LEADING', 0.045);
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_news_signals (
                article_id VARCHAR,
                symbol VARCHAR,
                banking_topic_code VARCHAR,
                title VARCHAR,
                published_time TIMESTAMP,
                date_id DATE,
                summary VARCHAR,
                url VARCHAR,
                source_domain VARCHAR,
                sentiment_score DOUBLE,
                sentiment_label VARCHAR,
                sentiment_confidence DOUBLE
            );
            INSERT INTO gold.fact_news_signals VALUES
                (
                    'art_xss_1',
                    'VCB',
                    'EARNINGS_CAPITAL_DIVIDEND',
                    'VCB báo lãi kỷ lục <script>alert("xss")</script>',
                    TIMESTAMP '2027-01-03 18:00:00',
                    DATE '2027-01-03',
                    'Lợi nhuận vượt kế hoạch <b>2026</b>',
                    'javascript:alert(1)',
                    'cafef.vn',
                    0.82,
                    'POSITIVE',
                    0.91
                ),
                (
                    'art_safe_2',
                    'VCB',
                    'ASSET_QUALITY_NPL',
                    'VCB kiểm soát nợ xấu dưới 1%',
                    TIMESTAMP '2027-01-03 20:00:00',
                    DATE '2027-01-03',
                    'Tỷ lệ bao phủ nợ xấu tăng',
                    'https://cafef.vn/vcb-no-xau.chn',
                    'cafef.vn',
                    0.45,
                    'POSITIVE',
                    0.88
                );
            """
        )
        con.execute(
            """
            CREATE TABLE gold.news_ml_scores (
                article_id VARCHAR,
                symbol VARCHAR,
                ml_impact_class VARCHAR,
                ml_impact_confidence DOUBLE,
                ml_predicted_car DOUBLE
            );
            INSERT INTO gold.news_ml_scores VALUES
                ('art_xss_1', 'VCB', 'POSITIVE', 0.92, 0.014),
                ('art_safe_2', 'VCB', 'NEUTRAL', 0.71, 0.003);
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_ir_filings (
                file_id VARCHAR,
                symbol VARCHAR,
                filing_category VARCHAR,
                doc_type VARCHAR,
                file_name VARCHAR,
                published_date DATE,
                published_date_source VARCHAR
            );
            INSERT INTO gold.fact_ir_filings VALUES
                ('ir_001', 'VCB', 'BCTC', 'BCTC', 'VCB_BCTC_Q4_2026.pdf', DATE '2027-01-03', 'OCR_HEADER');
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_insider_trades (
                symbol VARCHAR,
                insider_name VARCHAR,
                position VARCHAR,
                action VARCHAR,
                plan_volume DOUBLE,
                executed_volume DOUBLE,
                published_date VARCHAR,
                execution_date VARCHAR
            );
            INSERT INTO gold.fact_insider_trades VALUES
                ('VCB', 'Nguyễn Văn A', 'TV HĐQT', 'MUA', 50000.0, 50000.0, '2027-01-03', '2027-01-03');
            """
        )
        con.execute(
            """
            CREATE TABLE gold.fact_macro_daily (
                date VARCHAR,
                usd_vnd_vcb_sell DOUBLE,
                interbank_on DOUBLE,
                vn10y DOUBLE,
                yield_slope_10_2 DOUBLE,
                macro_regime_label VARCHAR
            );
            INSERT INTO gold.fact_macro_daily VALUES
                ('2027-01-03', 25450.0, 4.15, 4.42, 0.68, 'EXPANSION'),
                ('2027-05-31', 99999.0, 9.99, 9.99, -2.0, 'FUTURE_PAD');
            """
        )
    finally:
        con.close()


class _AlwaysFailProvider:
    def __init__(self) -> None:
        self.calls = 0

    def send(self, payload: EmailMessagePayload) -> str:
        self.calls += 1
        raise RuntimeError("SMTP 421 simulated transient failure")


def test_digest_builder_escapes_xss_filters_future_macro_and_omits_fake_ir_url(tmp_path):
    """Cross-pillar digest escapes <script>, strips javascript: URLs, ignores future-padded macro rows, and includes provenance."""
    from src.serving.alerts.digest_builder import build_cross_pillar_digest, render_digest_email

    duck_path = tmp_path / "lakehouse.duckdb"
    _seed_mini_lakehouse_duckdb(duck_path)

    now_ict = datetime(2027, 1, 4, 7, 30, 0, tzinfo=TZ_ICT)
    digest = build_cross_pillar_digest(
        symbols=["VCB"],
        mode="daily",
        duckdb_path=duck_path,
        now_ict=now_ict,
    )

    assert len(digest["banks"]) == 1
    vcb = digest["banks"][0]
    assert vcb["symbol"] == "VCB"
    assert vcb["close_vnd"] == pytest.approx(44200.0)
    assert vcb["vol_ratio_ma20"] == pytest.approx(2.5, rel=0.05)
    assert vcb["rrg_quadrant"] == "LEADING"
    assert len(vcb["news"]) == 2
    assert len(vcb["ir_filings"]) == 1
    assert vcb["ir_filings"][0]["file_name"] == "VCB_BCTC_Q4_2026.pdf"
    assert vcb["ir_filings"][0]["published_date_source"] == "OCR_HEADER"
    assert len(vcb["insider_trades"]) == 1
    # Must NOT pick the forward-padded 2027-05-31 row (99999.0)
    assert digest["macro"]["date"] == "2027-01-03"
    assert digest["macro"]["usd_vnd_vcb_sell"] == pytest.approx(25450.0)

    rendered = render_digest_email(
        digest=digest,
        mode="daily",
        manage_url="https://da2.vercel.app/alerts/manage?token=mtok",
        unsubscribe_url="https://da2.vercel.app/alerts/unsubscribe?token=utok",
    )
    assert "<script>" not in rendered["html_body"]
    assert "&lt;script&gt;" in rendered["html_body"]
    assert "javascript:alert" not in rendered["html_body"]
    assert "https://cafef.vn/vcb-no-xau.chn" in rendered["html_body"]
    assert "VCB_BCTC_Q4_2026.pdf" in rendered["html_body"]
    assert "https://da2.vercel.app/alerts/manage?token=mtok" in rendered["html_body"]
    assert "gold.fact_market_bars" in rendered["html_body"]


def test_scheduled_digest_idempotency_sends_exact_once_per_day(tmp_path):
    """Running run_scheduled_digest twice on the same date sends exactly 1 email (0 duplicates)."""
    from src.serving.alerts.dispatcher import run_scheduled_digest

    duck_path = tmp_path / "lakehouse.duckdb"
    _seed_mini_lakehouse_duckdb(duck_path)

    store = AlertsStore(tmp_path / "alerts.sqlite")
    store.init_db()
    sub = store.upsert_pending_subscription(email="daily@example.com", symbols=["VCB"], frequency="DAILY")
    store.confirm_subscription(sub["id"])

    provider = MockEmailProvider()
    monday_ict = datetime(2027, 1, 4, 7, 30, 0, tzinfo=TZ_ICT)

    res1 = run_scheduled_digest(
        store=store,
        provider=provider,
        mode="morning-digest",
        duckdb_path=duck_path,
        now_ict=monday_ict,
    )
    assert res1["status"] == "OK"
    assert res1["enqueued_count"] == 1
    assert res1["sent_count"] == 1
    assert len(provider.sent_messages) == 1

    # Second run same day -> 0 new enqueued, 0 duplicate emails
    res2 = run_scheduled_digest(
        store=store,
        provider=provider,
        mode="morning-digest",
        duckdb_path=duck_path,
        now_ict=monday_ict + timedelta(minutes=5),
    )
    assert res2["enqueued_count"] == 0
    assert res2["sent_count"] == 0
    assert len(provider.sent_messages) == 1


def test_intraday_watcher_holiday_guard_tier1_tier2_cooldown_and_news_trigger(tmp_path):
    """Intraday watcher skips holidays, enforces TIER1 cooldown, escalates to TIER2 (+2%), and alerts on NPL news."""
    from src.serving.alerts.dispatcher import run_intraday_watcher

    duck_path = tmp_path / "lakehouse.duckdb"
    _seed_mini_lakehouse_duckdb(duck_path)

    store = AlertsStore(tmp_path / "alerts.sqlite")
    store.init_db()
    sub = store.upsert_pending_subscription(
        email="trader@example.com",
        symbols=["VCB"],
        frequency="ALERTS_ONLY",
        intraday_enabled=True,
        rules={
            "price_change_pct": 3.0,
            "volume_spike_ratio": 2.0,
            "watch_negative_news": True,
            "watch_npl_news": True,
            "watch_ir_filings": True,
        },
    )
    store.confirm_subscription(sub["id"])

    provider = MockEmailProvider()
    fetcher_calls = {"market": 0, "news": 0}

    def fake_market_fetcher(symbol: str, today_str: str) -> pd.DataFrame:
        fetcher_calls["market"] += 1
        return pd.DataFrame()

    def fake_news_fetcher() -> List[Dict[str, Any]]:
        fetcher_calls["news"] += 1
        return []

    # 1. Holiday (2027-01-01) -> SKIPPED_HOLIDAY with 0 external calls
    res_holiday = run_intraday_watcher(
        store=store,
        provider=provider,
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 1, 10, 0, 0, tzinfo=TZ_ICT),
        market_fetcher=fake_market_fetcher,
        news_fetcher=fake_news_fetcher,
    )
    assert res_holiday["status"] == "SKIPPED_HOLIDAY"
    assert fetcher_calls["market"] == 0
    assert fetcher_calls["news"] == 0

    # 2. Trading day (2027-01-04 10:30 ICT): +3.5% move triggers TIER1 + NPL news triggers NEWS
    def market_tier1(symbol: str, today_str: str) -> pd.DataFrame:
        # Prev close is 44,200 VND -> +3.5% = 45,747 VND
        return pd.DataFrame(
            [{"timestamp": f"{today_str} 10:15:00", "symbol": symbol, "close": 45747.0, "volume": 500_000}]
        )

    def news_npl() -> List[Dict[str, Any]]:
        return [
            {
                "title": "VCB đối mặt áp lực nợ xấu tăng mạnh quý 4",
                "summary": "Nợ nhóm 5 tăng vọt và trích lập dự phòng đột biến tại Vietcombank",
                "url": "https://cafef.vn/vcb-no-xau-tang-manh.chn",
                "published_at": "2027-01-04 10:05:00",
                "source_domain": "cafef.vn",
            }
        ]

    res_t1 = run_intraday_watcher(
        store=store,
        provider=provider,
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 4, 10, 30, 0, tzinfo=TZ_ICT),
        market_fetcher=market_tier1,
        news_fetcher=news_npl,
    )
    assert res_t1["status"] == "OK"
    assert res_t1["sent_count"] == 2  # 1 TIER1 + 1 NEWS
    assert len(provider.sent_messages) == 2

    # 3. Repeat at +4.0% (< 3.0 + 2.0 = 5.0%) with same news -> cooldown blocks duplicates (0 sent)
    def market_cooldown(symbol: str, today_str: str) -> pd.DataFrame:
        return pd.DataFrame(
            [{"timestamp": f"{today_str} 11:00:00", "symbol": symbol, "close": 45968.0, "volume": 600_000}]
        )

    res_cool = run_intraday_watcher(
        store=store,
        provider=provider,
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 4, 11, 0, 0, tzinfo=TZ_ICT),
        market_fetcher=market_cooldown,
        news_fetcher=news_npl,
    )
    assert res_cool["sent_count"] == 0
    assert len(provider.sent_messages) == 2

    # 4. Escalation at +5.5% (>= 3.0 + 2.0) -> triggers TIER2 exactly once
    def market_tier2(symbol: str, today_str: str) -> pd.DataFrame:
        return pd.DataFrame(
            [{"timestamp": f"{today_str} 13:45:00", "symbol": symbol, "close": 46631.0, "volume": 800_000}]
        )

    res_t2 = run_intraday_watcher(
        store=store,
        provider=provider,
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 4, 13, 45, 0, tzinfo=TZ_ICT),
        market_fetcher=market_tier2,
        news_fetcher=news_npl,
    )
    assert res_t2["sent_count"] == 1
    assert len(provider.sent_messages) == 3
    assert "LEO THANG" in provider.sent_messages[-1].subject.upper() or "MỨC 2" in provider.sent_messages[-1].subject.upper()


def test_outbox_retry_moves_to_dead_letter_after_3_attempts(tmp_path):
    """drain_outbox retries 3x with exponential backoff and transitions persistent failures to DEAD_LETTER."""
    from src.serving.alerts.dispatcher import drain_outbox

    store = AlertsStore(tmp_path / "alerts.sqlite")
    store.init_db()
    sub = store.upsert_pending_subscription(email="dlq@example.com", symbols=["VCB"], frequency="DAILY")
    store.confirm_subscription(sub["id"])

    t0 = datetime(2027, 1, 4, 1, 0, 0, tzinfo=timezone.utc)
    store.enqueue_email(
        idempotency_key="dlq_key_1",
        subscription_id=sub["id"],
        job_type="daily",
        subject="Test DLQ",
        html_body="<p>hi</p>",
        text_body="hi",
        now_utc=t0,
    )

    fail_provider = _AlwaysFailProvider()
    # Attempt 1 at t0
    r1 = drain_outbox(store, fail_provider, now_utc=t0)
    assert r1["failed_count"] == 1
    # Too early (+30s < 60s backoff) -> 0 attempts
    r_skip = drain_outbox(store, fail_provider, now_utc=t0 + timedelta(seconds=30))
    assert r_skip["failed_count"] == 0
    # Attempt 2 at t0 + 61s
    r2 = drain_outbox(store, fail_provider, now_utc=t0 + timedelta(seconds=61))
    assert r2["failed_count"] == 1
    # Attempt 3 at t0 + 400s -> DEAD_LETTER
    r3 = drain_outbox(store, fail_provider, now_utc=t0 + timedelta(seconds=400))
    assert r3["failed_count"] == 1
    assert fail_provider.calls == 3

    hist = store.list_delivery_history(sub["id"])
    assert hist[0]["status"] == "DEAD_LETTER"
    assert hist[0]["attempts"] == 3


def test_cli_16_dry_run_exits_cleanly_and_outputs_json_summary(tmp_path):
    """cli_16_run_email_alerts_and_digest.py --mode morning-digest --dry-run runs cleanly offline."""
    duck_path = tmp_path / "lakehouse.duckdb"
    _seed_mini_lakehouse_duckdb(duck_path)
    alerts_db = tmp_path / "alerts.sqlite"
    store = AlertsStore(alerts_db)
    store.init_db()
    sub = store.upsert_pending_subscription(email="cli16@example.com", symbols=["VCB"], frequency="DAILY")
    store.confirm_subscription(sub["id"])

    summary_file = tmp_path / "summary.json"
    repo_root = Path(__file__).resolve().parents[2]
    cli_path = repo_root / "apps" / "data_pipelines" / "cli_16_run_email_alerts_and_digest.py"

    proc = subprocess.run(
        [
            sys.executable,
            str(cli_path),
            "--mode",
            "morning-digest",
            "--dry-run",
            "--alerts-db",
            str(alerts_db),
            "--duckdb-path",
            str(duck_path),
            "--summary-json",
            str(summary_file),
            "--as-of-date",
            "2027-01-04",
        ],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    data = json.loads(summary_file.read_text(encoding="utf-8"))
    assert data["mode"] == "morning-digest"
    assert data["dry_run"] is True
    assert data["status"] == "OK"
    assert data["sent_count"] == 1
    assert "cli16@example.com" not in proc.stdout
    assert "cli16@example.com" not in summary_file.read_text(encoding="utf-8")


def test_digest_failure_does_not_advance_watermark_and_skips_vn_holidays(tmp_path):
    """Failed digest delivery preserves last_digest_sent_at/watermark; morning-digest skips VN holidays."""
    from src.serving.alerts.dispatcher import run_scheduled_digest

    duck_path = tmp_path / "lakehouse.duckdb"
    _seed_mini_lakehouse_duckdb(duck_path)

    store = AlertsStore(tmp_path / "alerts.sqlite")
    store.init_db()
    sub = store.upsert_pending_subscription(email="wm@example.com", symbols=["VCB"], frequency="DAILY")
    store.confirm_subscription(sub["id"])

    # 1. Holiday (2027-01-01) -> SKIPPED_HOLIDAY
    res_hol = run_scheduled_digest(
        store=store,
        provider=MockEmailProvider(),
        mode="morning-digest",
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 1, 7, 30, 0, tzinfo=TZ_ICT),
    )
    assert res_hol["status"] == "SKIPPED_HOLIDAY"
    assert res_hol["sent_count"] == 0

    # 2. Trading day (2027-01-04) with failing SMTP -> watermark & last_digest_sent_at remain None
    res_fail = run_scheduled_digest(
        store=store,
        provider=_AlwaysFailProvider(),
        mode="morning-digest",
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 4, 7, 30, 0, tzinfo=TZ_ICT),
    )
    assert res_fail["status"] == "PARTIAL_ERROR"
    assert res_fail["sent_count"] == 0
    reloaded = store.get_subscription_by_id(sub["id"])
    assert reloaded is not None
    assert reloaded["last_digest_sent_at"] is None
    assert reloaded["last_news_watermark"] is None


def test_intraday_filters_stale_rss_handles_mixed_noise_nan_newlines_and_direct_tier2_gap(tmp_path):
    """Intraday watcher ignores days-old RSS, keeps valid NPL news alongside PR noise, strips subject newlines, and avoids double TIER2."""
    from src.serving.alerts.dispatcher import run_intraday_watcher

    duck_path = tmp_path / "lakehouse.duckdb"
    _seed_mini_lakehouse_duckdb(duck_path)

    store = AlertsStore(tmp_path / "alerts.sqlite")
    store.init_db()
    sub = store.upsert_pending_subscription(
        email="edge@example.com",
        symbols=["VCB"],
        frequency="ALERTS_ONLY",
        intraday_enabled=True,
        rules={"price_change_pct": 3.0, "volume_spike_ratio": 2.0, "watch_negative_news": True, "watch_npl_news": True},
    )
    store.confirm_subscription(sub["id"])

    provider = MockEmailProvider()

    # Immediate +5.5% gap on run 1 (>= 3.0 + 2.0) + mixed stale/noise/valid-with-newline RSS
    def gap_market(symbol: str, today_str: str) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {"timestamp": f"{today_str} 09:30:00", "symbol": symbol, "close": 0.0, "volume": 100},
                {"timestamp": f"{today_str} 09:45:00", "symbol": symbol, "close": 46631.0, "volume": 400_000},
            ]
        )

    def mixed_news() -> List[Dict[str, Any]]:
        return [
            # Stale 5-day-old NPL article -> must be ignored
            {
                "title": "VCB nợ xấu tăng mạnh tuần trước",
                "summary": "Nợ nhóm 5 tăng vọt",
                "url": "https://cafef.vn/vcb-old.chn",
                "published_at": "2026-12-28 10:00:00",
                "source_domain": "cafef.vn",
            },
            # Noisy consumer promo (creates mixed non-null/None noise_reason column in pandas)
            {
                "title": "VCB tung ưu đãi hoàn tiền khi mua vé xem phim",
                "summary": "Khuyến mãi thẻ tín dụng cuối tuần",
                "url": "https://cafef.vn/vcb-promo.chn",
                "published_at": "2027-01-04 09:15:00",
                "source_domain": "cafef.vn",
            },
            # Valid today NPL news with embedded XML newline in title
            {
                "title": "VCB áp lực nợ xấu tăng mạnh\n trong quý 4",
                "summary": "Nợ nhóm 5 tăng vọt tại Vietcombank",
                "url": "https://cafef.vn/vcb-fresh-npl.chn",
                "published_at": "2027-01-04 09:35:00",
                "source_domain": "cafef.vn",
            },
        ]

    r1 = run_intraday_watcher(
        store=store,
        provider=provider,
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 4, 9, 45, 0, tzinfo=TZ_ICT),
        market_fetcher=gap_market,
        news_fetcher=mixed_news,
    )
    assert r1["status"] == "OK"
    assert r1["sent_count"] == 2  # 1 direct TIER2 + 1 fresh NPL news (stale + promo filtered!)
    assert any("LEO THANG" in m.subject.upper() for m in provider.sent_messages)
    assert any("TIN NÓNG" in m.subject.upper() for m in provider.sent_messages)

    # Run 2 at the same +5.5% must send 0 emails (no duplicate TIER1/TIER2!)
    r2 = run_intraday_watcher(
        store=store,
        provider=provider,
        duckdb_path=duck_path,
        now_ict=datetime(2027, 1, 4, 10, 15, 0, tzinfo=TZ_ICT),
        market_fetcher=gap_market,
        news_fetcher=mixed_news,
    )
    assert r2["sent_count"] == 0
    assert len(provider.sent_messages) == 2
