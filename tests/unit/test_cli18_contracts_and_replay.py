"""End-to-end tests for Data Contracts CLI, curator CB guard, and DLQ Prometheus metrics."""
from __future__ import annotations

import importlib.util
import json
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_cli18_lint_validate_sql_injection_guard_and_idempotent_replay(tmp_path: Path, capsys):
    from apps.data_pipelines.cli_18_data_contracts_and_replay import main as cli18_main

    assert cli18_main(["lint"]) == 0
    lint_out = json.loads(capsys.readouterr().out)
    assert set(lint_out["contracts"]) == {
        "market_bars",
        "news_articles",
        "ir_filings",
        "financial_statements",
        "macro_indicators",
    }

    # SQL injection & pillar traversal rejected cleanly
    for bad_table in (
        "gold.fact_news_signals; DROP TABLE mdm.banks; --",
        "no_schema_dot",
        "gold.bad table",
        'gold."quoted"',
    ):
        with pytest.raises(ValueError, match="Invalid DuckDB table"):
            cli18_main(["validate", "--pillar", "news_articles", "--duckdb", str(tmp_path / "x.duckdb"), "--table", bad_table])

    with pytest.raises(ValueError, match="Invalid pillar"):
        cli18_main(["validate", "--pillar", "../escape", "--input", str(tmp_path / "missing.parquet")])

    # Valid read-only DuckDB validation returns exit 0 and creates no DLQ
    clean_db = tmp_path / "clean.duckdb"
    dcon = duckdb.connect(str(clean_db))
    dcon.execute("CREATE SCHEMA silver;")
    dcon.execute(
        "CREATE TABLE silver.news_articles_enriched AS "
        "SELECT 'ok1' AS article_id, 'Vietcombank bao lai truoc thue' AS title, "
        "'https://cafef.vn/ok1.chn' AS url, DATE '2027-01-02' AS published_date, "
        "CAST(NULL AS VARCHAR) AS image_url, '2027-01-02 09:00:00' AS published_at;"
    )
    dcon.close()
    assert cli18_main(["validate", "--pillar", "news_articles", "--duckdb", str(clean_db), "--dlq-root", str(tmp_path / "unused_dlq")]) == 0
    clean_val = json.loads(capsys.readouterr().out)
    assert clean_val["blocked"] is False
    assert clean_val["dlq_enqueued"] == 0
    assert not (tmp_path / "unused_dlq").exists()

    # Simulate CafeF URL=NULL breakage on 60 rows (100% > 15% CB) while preserving `_source_url`
    bad_pq = tmp_path / "bad_news_batch.parquet"
    dlq_root = tmp_path / "dlq_v2"
    silver_pq = tmp_path / "silver_news_articles_enriched.parquet"
    gold_pq = tmp_path / "gold_fact_news_signals.parquet"

    pd.DataFrame(
        [
            {
                "article_id": f"b{i}",
                "title": f"Vietcombank bao lai truoc thue quy {i}",
                "url": None,
                "_source_url": f"https://cafef.vn/vcb-{i}.chn",
                "published_date": date(2027, 1, 2),
                "image_url": None,
                "symbol": "VCB",
            }
            for i in range(60)
        ]
    ).to_parquet(bad_pq, index=False)

    pd.DataFrame(
        [{"article_id": "keep0", "title": "Techcombank tang von dieu le nam 2026", "url": "https://cafef.vn/keep0.chn", "published_date": date(2026, 12, 30), "image_url": None, "symbol": "TCB"}]
    ).to_parquet(silver_pq, index=False)
    pd.DataFrame(
        [{"article_id": "keep0", "symbol": "TCB", "title": "Techcombank tang von dieu le nam 2026", "url": "https://cafef.vn/keep0.chn", "date_id": date(2026, 12, 30), "image_url": None}]
    ).to_parquet(gold_pq, index=False)

    rc = cli18_main(["validate", "--pillar", "news_articles", "--input", str(bad_pq), "--dlq-root", str(dlq_root), "--enqueue-dlq"])
    assert rc == 2
    val_payload = json.loads(capsys.readouterr().out)
    assert val_payload["blocked"] is True
    assert val_payload["circuit_breaker_tripped"] is True
    assert val_payload["invalid_rows"] == 60
    assert val_payload["dlq_enqueued"] == 60

    assert cli18_main(["dlq-status", "--pillar", "news_articles", "--dlq-root", str(dlq_root)]) == 0
    status_payload = json.loads(capsys.readouterr().out)
    assert status_payload["news_articles"]["total_pending"] == 60
    assert status_payload["news_articles"]["by_reason"]["MISSING_SOURCE_URL"] == 60

    # Replay without --dry-run/--apply defaults strictly to dry-run
    assert (
        cli18_main(
            ["replay", "--pillar", "news_articles", "--reason", "MISSING_SOURCE_URL", "--dlq-root", str(dlq_root), "--silver-target", str(silver_pq), "--gold-target", str(gold_pq)]
        )
        == 0
    )
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload["dry_run"] is True
    assert dry_payload["candidates"] == 60
    assert dry_payload["replayed_count"] == 60
    assert len(pd.read_parquet(gold_pq)) == 1
    assert len(pd.read_parquet(silver_pq)) == 1
    assert not (dlq_root / "quarantine_dlq_replay_ledger.parquet").exists()

    assert (
        cli18_main(
            ["replay", "--pillar", "news_articles", "--reason", "MISSING_SOURCE_URL", "--apply", "--dlq-root", str(dlq_root), "--silver-target", str(silver_pq), "--gold-target", str(gold_pq)]
        )
        == 0
    )
    apply_payload = json.loads(capsys.readouterr().out)
    assert apply_payload["dry_run"] is False
    assert apply_payload["replayed_count"] == 60
    assert len(pd.read_parquet(gold_pq)) == 61
    assert len(pd.read_parquet(silver_pq)) == 61

    assert (
        cli18_main(
            ["replay", "--pillar", "news_articles", "--reason", "MISSING_SOURCE_URL", "--apply", "--dlq-root", str(dlq_root), "--silver-target", str(silver_pq), "--gold-target", str(gold_pq)]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["candidates"] == 0


def test_news_gold_curator_cb_trip_preserves_full_dlq_and_clean_batch_filters_sub_threshold(tmp_path: Path, monkeypatch):
    from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore
    from src.layer2_silver_curation.news_nlp import news_gold_curator as ngc

    silver_enriched = tmp_path / "silver_news_articles_enriched.parquet"
    silver_mentions = tmp_path / "silver_news_ticker_mentions.parquet"
    quarantine_pq = tmp_path / "quarantine_news_articles.parquet"
    gold_pq = tmp_path / "gold_fact_news_signals.parquet"

    rows_enriched = [
        {
            "article_id": f"n{i}",
            "title": f"Vietcombank bao lai truoc thue quy {i}",
            "summary": f"Tom tat n{i}",
            "source": "cafef",
            "source_domain": "cafef.vn",
            "url": "" if i < 55 else f"https://cafef.vn/n{i}.chn",
            "image_url": None,
            "published_at": "2027-01-01 08:00:00",
            "published_date": date(2027, 1, 1),
            "sentiment_score": 0.5,
            "sentiment_label": "POSITIVE",
            "sentiment_confidence": 0.9,
            "salience_score": 0.9,
            "is_quant_relevant": 1,
            "stream_type": "FINANCIAL_NEWS",
        }
        for i in range(60)
    ]
    rows_mentions = [
        {
            "article_id": f"n{i}",
            "ticker": "VCB",
            "title": f"Vietcombank bao lai truoc thue quy {i}",
            "summary": f"Tom tat n{i}",
            "source": "cafef.vn",
            "url": "" if i < 55 else f"https://cafef.vn/n{i}.chn",
            "image_url": None,
            "published_at": "2027-01-01 08:00:00",
            "published_date": date(2027, 1, 1),
            "sentiment_score": 0.5,
            "sentiment_label": "POSITIVE",
            "sentiment_confidence": 0.9,
            "signal_tier": "TIER_1_PRIMARY",
            "signal_weight": 0.9,
        }
        for i in range(60)
    ]
    pd.DataFrame(rows_enriched).to_parquet(silver_enriched, index=False)
    pd.DataFrame(rows_mentions).to_parquet(silver_mentions, index=False)
    pd.DataFrame([{"article_id": "sentinel", "symbol": "VCB"}]).to_parquet(gold_pq, index=False)

    monkeypatch.setattr(ngc, "SQLITE_OPERATIONAL_PATH", tmp_path / "no_sqlite.db")
    monkeypatch.setattr(ngc, "SILVER_ENRICHED_PQ", silver_enriched)
    monkeypatch.setattr(ngc, "SILVER_MENTIONS_PQ", silver_mentions)
    monkeypatch.setattr(ngc, "QUARANTINE_NEWS_PQ", quarantine_pq)
    monkeypatch.setattr(ngc, "GOLD_NEWS_PQ", gold_pq)

    with pytest.raises(RuntimeError, match="Circuit Breaker|contract"):
        ngc.run_news_curation(sync_duckdb=False)

    assert list(pd.read_parquet(gold_pq)["article_id"]) == ["sentinel"]
    assert len(pd.read_parquet(silver_enriched)) == 60
    assert len(pd.read_parquet(silver_mentions)) == 60
    assert not quarantine_pq.exists()

    dlq_pending = VersionedDLQStore(tmp_path / "dlq_v2").read_pending_dlq(pillar="news_articles")
    assert len(dlq_pending) == 55
    sample_payload = json.loads(str(dlq_pending.iloc[0]["raw_payload_json"]))
    assert sample_payload["symbol"] == "VCB"
    assert str(sample_payload["summary"]).startswith("Tom tat ")

    # Sub-threshold batch (1 bad out of 4 = 25%, but 4 < min_batch_size=50) succeeds & filters bad row
    sub_dir = tmp_path / "sub"
    sub_dir.mkdir()
    sub_enriched = sub_dir / "silver_news_articles_enriched.parquet"
    sub_mentions = sub_dir / "silver_news_ticker_mentions.parquet"
    sub_q = sub_dir / "quarantine_news_articles.parquet"
    sub_g = sub_dir / "gold_fact_news_signals.parquet"
    sub_rows = [
        {**rows_enriched[i], "article_id": f"sub{i}", "url": "" if i == 0 else f"https://cafef.vn/sub{i}.chn"}
        for i in range(4)
    ]
    sub_m_rows = [
        {**rows_mentions[i], "article_id": f"sub{i}", "url": "" if i == 0 else f"https://cafef.vn/sub{i}.chn"}
        for i in range(4)
    ]
    pd.DataFrame(sub_rows).to_parquet(sub_enriched, index=False)
    pd.DataFrame(sub_m_rows).to_parquet(sub_mentions, index=False)
    monkeypatch.setattr(ngc, "SILVER_ENRICHED_PQ", sub_enriched)
    monkeypatch.setattr(ngc, "SILVER_MENTIONS_PQ", sub_mentions)
    monkeypatch.setattr(ngc, "QUARANTINE_NEWS_PQ", sub_q)
    monkeypatch.setattr(ngc, "GOLD_NEWS_PQ", sub_g)
    counts = ngc.run_news_curation(sync_duckdb=False)
    assert counts["gold.fact_news_signals"] == 3


def test_exporter_emits_zero_pillars_on_drain_and_flags_corrupt_snapshot(tmp_path: Path):
    from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore

    dlq_root = tmp_path / "dlq_v2"
    store = VersionedDLQStore(dlq_root)
    store.enqueue_dlq_rows(
        pillar="news_articles",
        contract_version="1.0",
        rows_df=pd.DataFrame([{"article_id": "x1", "url": None, "_reason_code": "MISSING_SOURCE_URL"}]),
        pk_cols=("article_id",),
    )

    summary = tmp_path / "last_sync_summary.json"
    summary.write_text(
        json.dumps(
            {
                "status": "ok",
                "finished_at": "2027-01-02T05:00:00Z",
                "duration_sec": 30.0,
                "total_new_rows": 10,
                "contracts_cb_tripped": 1,
                "integrity_gate": {"ok": True, "db_size_bytes": 100, "counts": {}},
            }
        ),
        encoding="utf-8",
    )

    exporter_path = REPO_ROOT / "docker" / "monitoring" / "da2_export_metrics.py"
    spec = importlib.util.spec_from_file_location("da2_export_metrics_dc", exporter_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    text = mod.build_metrics_text(summary_path=summary, health_url="http://127.0.0.1:1/unreachable", dlq_root=dlq_root)
    assert "da2_contract_circuit_breaker_tripped 1" in text
    assert "da2_dlq_snapshot_parse_error 0" in text
    assert 'da2_dlq_pending_rows{pillar="news_articles"} 1' in text
    assert 'da2_dlq_pending_rows{pillar="market_bars"} 0' in text

    # Corrupt snapshot JSON must set parse_error=1 instead of silent swallow
    (dlq_root / "dlq_status_snapshot.json").write_text("{corrupt", encoding="utf-8")
    text_bad = mod.build_metrics_text(summary_path=summary, health_url="http://127.0.0.1:1/unreachable", dlq_root=dlq_root)
    assert "da2_dlq_snapshot_parse_error 1" in text_bad
