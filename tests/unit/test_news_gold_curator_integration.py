"""Integration test for `run_news_curation()` against a temporary SQLite DB and Parquet files."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow.parquet as pq

from src.layer2_silver_curation.news_nlp import news_gold_curator as ngc


def test_run_news_curation_resolves_source_url_and_sanitizes_fields(
    tmp_path: Path, monkeypatch
) -> None:
    sqlite_path = tmp_path / "ops.sqlite"
    with sqlite3.connect(str(sqlite_path)) as scon:
        scon.execute(
            """
            CREATE TABLE news (
                _id TEXT PRIMARY KEY,
                primary_ticker TEXT,
                published_at TEXT,
                title TEXT,
                summary TEXT,
                url TEXT,
                _source_url TEXT,
                source_url TEXT,
                source TEXT,
                source_domain TEXT,
                image_url TEXT,
                salience_score REAL
            )
            """
        )
        scon.executemany(
            "INSERT INTO news VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                # url=NULL but valid _source_url -> must NOT be quarantined as MISSING_SOURCE_URL
                (
                    "a1",
                    "VCB",
                    "2026-10-01 08:00:00",
                    "Vietcombank báo lãi trước thuế kỷ lục quý 3",
                    "Lợi nhuận tăng mạnh",
                    None,
                    "https://s.cafef.vn//cafef.vn/vcb-bao-lai-188.chn",
                    None,
                    "cafef",
                    "cafef.vn",
                    "https://cafefcdn.com/thumb_w/1200/Tiêu đề giả",
                    0.9,
                ),
                # url='' and _source_url='' but valid 3rd column source_url -> must NOT be quarantined
                (
                    "a2",
                    "TCB",
                    "2026-10-02 08:00:00",
                    "Techcombank tăng vốn điều lệ bằng cổ tức cổ phiếu",
                    "Kế hoạch tăng vốn",
                    "",
                    "",
                    "https://vneconomy.vntcb-tang-von.htm",
                    "vneconomy",
                    None,
                    "https://cafefcdn.com/zoom/600_315/ok.jpg",
                    0.85,
                ),
                # All 3 URL columns NULL -> MUST be quarantined as MISSING_SOURCE_URL
                (
                    "a3",
                    "MBB",
                    "2026-10-03 08:00:00",
                    "MBBank mở rộng tín dụng doanh nghiệp",
                    "Tín dụng",
                    None,
                    None,
                    None,
                    "cafef",
                    "cafef.vn",
                    None,
                    0.7,
                ),
                # Invalid scheme httpd:// -> MUST be quarantined as MISSING_SOURCE_URL
                (
                    "a4",
                    "ACB",
                    "2026-10-04 08:00:00",
                    "ACB tăng trưởng lợi nhuận",
                    "KQKD",
                    "httpd://invalid.example/a4",
                    None,
                    None,
                    "cafef",
                    "cafef.vn",
                    None,
                    0.7,
                ),
            ],
        )
        scon.execute(
            """
            CREATE TABLE silver_quarantine_news (
                article_id TEXT,
                symbol TEXT,
                published_at TEXT,
                title TEXT,
                summary TEXT,
                url TEXT,
                source TEXT,
                image_url TEXT,
                salience_score REAL,
                quarantine_reason TEXT,
                quarantined_at TEXT
            )
            """
        )
        scon.commit()

    silver_enriched = tmp_path / "silver_news_articles_enriched.parquet"
    silver_mentions = tmp_path / "silver_news_ticker_mentions.parquet"
    quarantine_pq = tmp_path / "quarantine_news_articles.parquet"
    gold_pq = tmp_path / "gold_fact_news_signals.parquet"

    pd.DataFrame(
        [
            {
                "article_id": "a1",
                "title": "Vietcombank báo lãi trước thuế kỷ lục quý 3",
                "summary": "Lợi nhuận tăng mạnh",
                "source": "cafef",
                "source_domain": "cafef.vn",
                "url": "https://s.cafef.vn//cafef.vn/vcb-bao-lai-188.chn",
                "image_url": "https://cafefcdn.com/thumb_w/1200/Tiêu đề giả",
                "published_at": "2026-10-01 08:00:00",
                "published_date": pd.Timestamp("2026-10-01").date(),
                "sentiment_score": 0.6,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.9,
                "salience_score": 0.9,
                "is_quant_relevant": 1,
                "stream_type": "FINANCIAL_NEWS",
            },
            {
                "article_id": "a2",
                "title": "Techcombank tăng vốn điều lệ bằng cổ tức cổ phiếu",
                "summary": "Kế hoạch tăng vốn",
                "source": "vneconomy",
                "source_domain": "",
                "url": "https://vneconomy.vntcb-tang-von.htm",
                "image_url": "https://cafefcdn.com/zoom/600_315/ok.jpg",
                "published_at": "2026-10-02 08:00:00",
                "published_date": pd.Timestamp("2026-10-02").date(),
                "sentiment_score": 0.4,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.8,
                "salience_score": 0.85,
                "is_quant_relevant": 1,
                "stream_type": "FINANCIAL_NEWS",
            },
        ]
    ).to_parquet(silver_enriched, index=False)

    pd.DataFrame(
        [
            {
                "article_id": "a1",
                "ticker": "VCB",
                "title": "Vietcombank báo lãi trước thuế kỷ lục quý 3",
                "summary": "Lợi nhuận tăng mạnh",
                "source": "cafef.vn",
                "url": "https://s.cafef.vn//cafef.vn/vcb-bao-lai-188.chn",
                "image_url": "https://cafefcdn.com/thumb_w/1200/Tiêu đề giả",
                "published_at": "2026-10-01 08:00:00",
                "published_date": pd.Timestamp("2026-10-01").date(),
                "sentiment_score": 0.6,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.9,
                "signal_tier": "TIER_1_PRIMARY",
                "signal_weight": 0.9,
            },
            {
                "article_id": "a2",
                "ticker": "TCB",
                "title": "Techcombank tăng vốn điều lệ bằng cổ tức cổ phiếu",
                "summary": "Kế hoạch tăng vốn",
                "source": "vneconomy",
                "url": "https://vneconomy.vntcb-tang-von.htm",
                "image_url": "https://cafefcdn.com/zoom/600_315/ok.jpg",
                "published_at": "2026-10-02 08:00:00",
                "published_date": pd.Timestamp("2026-10-02").date(),
                "sentiment_score": 0.4,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.8,
                "signal_tier": "TIER_1_PRIMARY",
                "signal_weight": 0.85,
            },
        ]
    ).to_parquet(silver_mentions, index=False)

    monkeypatch.setattr(ngc, "SQLITE_OPERATIONAL_PATH", sqlite_path)
    monkeypatch.setattr(ngc, "SILVER_ENRICHED_PQ", silver_enriched)
    monkeypatch.setattr(ngc, "SILVER_MENTIONS_PQ", silver_mentions)
    monkeypatch.setattr(ngc, "QUARANTINE_NEWS_PQ", quarantine_pq)
    monkeypatch.setattr(ngc, "GOLD_NEWS_PQ", gold_pq)

    counts = ngc.run_news_curation(sync_duckdb=False)
    assert counts["gold.fact_news_signals"] == 2
    assert counts["quarantine.news_articles"] == 2

    con = duckdb.connect(":memory:")
    try:
        q_rows = con.execute(
            f"SELECT article_id, quarantine_reason FROM read_parquet('{quarantine_pq.as_posix()}') ORDER BY article_id"
        ).fetchall()
        g_rows = con.execute(
            f"SELECT article_id, url, image_url, source_domain FROM read_parquet('{gold_pq.as_posix()}') ORDER BY article_id"
        ).fetchall()
    finally:
        con.close()

    assert q_rows == [
        ("a3", "MISSING_SOURCE_URL"),
        ("a4", "MISSING_SOURCE_URL"),
    ]
    assert g_rows == [
        ("a1", "https://cafef.vn/vcb-bao-lai-188.chn", None, "cafef.vn"),
        ("a2", "https://vneconomy.vn/tcb-tang-von.htm", "https://cafefcdn.com/zoom/600_315/ok.jpg", "vneconomy"),
    ]
    gold_schema = pq.ParquetFile(gold_pq).schema_arrow
    assert str(gold_schema.field("date_id").type) == "date32[day]"


def test_run_news_curation_is_idempotent_across_repeated_runs(
    tmp_path: Path, monkeypatch
) -> None:
    sqlite_path = tmp_path / "ops_idem.sqlite"
    with sqlite3.connect(str(sqlite_path)) as scon:
        scon.execute(
            """
            CREATE TABLE news (
                _id TEXT PRIMARY KEY, primary_ticker TEXT, published_at TEXT,
                title TEXT, summary TEXT, url TEXT, _source_url TEXT, source_url TEXT,
                source TEXT, source_domain TEXT, image_url TEXT, salience_score REAL
            )
            """
        )
        scon.execute(
            """
            CREATE TABLE silver_quarantine_news (
                article_id TEXT, symbol TEXT, published_at TEXT, title TEXT,
                summary TEXT, url TEXT, source TEXT, image_url TEXT,
                salience_score REAL, quarantine_reason TEXT, quarantined_at TEXT
            )
            """
        )
        scon.commit()

    silver_enriched = tmp_path / "silver_news_articles_enriched.parquet"
    silver_mentions = tmp_path / "silver_news_ticker_mentions.parquet"
    quarantine_pq = tmp_path / "quarantine_news_articles.parquet"
    gold_pq = tmp_path / "gold_fact_news_signals.parquet"

    pd.DataFrame(
        [
            {
                "article_id": "ok1",
                "title": "Vietcombank báo lãi trước thuế kỷ lục quý 3",
                "summary": "Lợi nhuận tăng mạnh",
                "source": "cafef",
                "source_domain": "cafef.vn",
                "url": "https://cafef.vn/vcb-ok1.chn",
                "image_url": None,
                "published_at": "2026-10-01 08:00:00",
                "published_date": pd.Timestamp("2026-10-01").date(),
                "sentiment_score": 0.5,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.9,
                "salience_score": 0.9,
                "is_quant_relevant": 1,
                "stream_type": "FINANCIAL_NEWS",
            },
            {
                "article_id": "noise1",
                "title": "Khách hàng ACB liên tiếp trúng iPhone 18 Pro Max, hơn nửa tỷ đồng",
                "summary": "Chương trình khuyến mại tri ân khách hàng",
                "source": "cafef",
                "source_domain": "cafef.vn",
                "url": "https://cafef.vn/acb-khuyen-mai.chn",
                "image_url": None,
                "published_at": "2026-10-02 08:00:00",
                "published_date": pd.Timestamp("2026-10-02").date(),
                "sentiment_score": 0.1,
                "sentiment_label": "NEUTRAL",
                "sentiment_confidence": 0.6,
                "salience_score": 0.6,
                "is_quant_relevant": 1,
                "stream_type": "FINANCIAL_NEWS",
            },
        ]
    ).to_parquet(silver_enriched, index=False)

    pd.DataFrame(
        [
            {
                "article_id": "ok1",
                "ticker": "VCB",
                "title": "Vietcombank báo lãi trước thuế kỷ lục quý 3",
                "summary": "Lợi nhuận tăng mạnh",
                "source": "cafef.vn",
                "url": "https://cafef.vn/vcb-ok1.chn",
                "image_url": None,
                "published_at": "2026-10-01 08:00:00",
                "published_date": pd.Timestamp("2026-10-01").date(),
                "sentiment_score": 0.5,
                "sentiment_label": "POSITIVE",
                "sentiment_confidence": 0.9,
                "signal_tier": "TIER_1_PRIMARY",
                "signal_weight": 0.9,
            },
            {
                "article_id": "noise1",
                "ticker": "ACB",
                "title": "Khách hàng ACB liên tiếp trúng iPhone 18 Pro Max, hơn nửa tỷ đồng",
                "summary": "Chương trình khuyến mại tri ân khách hàng",
                "source": "cafef.vn",
                "url": "https://cafef.vn/acb-khuyen-mai.chn",
                "image_url": None,
                "published_at": "2026-10-02 08:00:00",
                "published_date": pd.Timestamp("2026-10-02").date(),
                "sentiment_score": 0.1,
                "sentiment_label": "NEUTRAL",
                "sentiment_confidence": 0.6,
                "signal_tier": "TIER_1_PRIMARY",
                "signal_weight": 0.6,
            },
        ]
    ).to_parquet(silver_mentions, index=False)

    monkeypatch.setattr(ngc, "SQLITE_OPERATIONAL_PATH", sqlite_path)
    monkeypatch.setattr(ngc, "SILVER_ENRICHED_PQ", silver_enriched)
    monkeypatch.setattr(ngc, "SILVER_MENTIONS_PQ", silver_mentions)
    monkeypatch.setattr(ngc, "QUARANTINE_NEWS_PQ", quarantine_pq)
    monkeypatch.setattr(ngc, "GOLD_NEWS_PQ", gold_pq)

    first = ngc.run_news_curation(sync_duckdb=False)
    second = ngc.run_news_curation(sync_duckdb=False)
    assert first == {"gold.fact_news_signals": 1, "quarantine.news_articles": 1}
    assert second == first
