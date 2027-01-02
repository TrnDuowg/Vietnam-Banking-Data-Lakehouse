"""Tests for idempotent self-healing Quarantine/DLQ Replay Engine."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from config.paths import DATA_CONTRACTS_DIR


def test_replay_engine_recovers_news_verifies_silver_ledger_and_max_attempts(tmp_path: Path):
    from src.layer2_silver_curation.contracts.contract_schema import load_contract
    from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore
    from src.layer2_silver_curation.contracts.replay_engine import ReplayEngine

    contract = load_contract(DATA_CONTRACTS_DIR / "news_articles.yaml")
    dlq_store = VersionedDLQStore(tmp_path / "dlq_v2")
    silver_pq = tmp_path / "silver_news_articles_enriched.parquet"
    gold_pq = tmp_path / "gold_fact_news_signals.parquet"

    pd.DataFrame(
        [
            {
                "article_id": "existing1",
                "title": "Vietcombank báo lãi trước thuế quý 3",
                "url": "https://cafef.vn/existing1.chn",
                "published_date": date(2026, 12, 30),
                "image_url": None,
                "symbol": "VCB",
                "source_domain": "cafef.vn",
            }
        ]
    ).to_parquet(silver_pq, index=False)
    pd.DataFrame(
        [
            {
                "article_id": "existing1",
                "symbol": "VCB",
                "title": "Vietcombank báo lãi trước thuế quý 3",
                "url": "https://cafef.vn/existing1.chn",
                "date_id": date(2026, 12, 30),
                "image_url": None,
            }
        ]
    ).to_parquet(gold_pq, index=False)

    dlq_rows = pd.DataFrame(
        [
            {
                "article_id": "r1",
                "title": "Techcombank tăng vốn điều lệ bằng cổ tức cổ phiếu",
                "url": None,
                "_source_url": "https://s.cafef.vn//cafef.vn/tcb-tang-von-123.chn",
                "published_date": "2027-01-01",
                "image_url": "https://cafefcdn.com/thumb_w/1200/tieu-de-gia",
                "symbol": "TCB",
                "_reason_code": "MISSING_SOURCE_URL",
            },
            # Duplicate of r1 inside same replay batch -> seen_in_batch skips it
            {
                "article_id": "r1",
                "title": "Techcombank tăng vốn điều lệ bằng cổ tức cổ phiếu",
                "url": None,
                "_source_url": "https://cafef.vn/tcb-tang-von-123.chn",
                "published_date": "2027-01-01",
                "image_url": None,
                "symbol": "TCB",
                "_reason_code": "MISSING_SOURCE_URL_ALT",
            },
            {
                "article_id": "existing1",
                "title": "Vietcombank báo lãi trước thuế quý 3",
                "url": None,
                "_source_url": "https://cafef.vn/existing1.chn",
                "published_date": "2026-12-30",
                "image_url": None,
                "symbol": "VCB",
                "_reason_code": "MISSING_SOURCE_URL",
            },
            {
                "article_id": "r3",
                "title": "ACB mở rộng tín dụng doanh nghiệp vừa và nhỏ",
                "url": None,
                "_source_url": None,
                "source_url": None,
                "published_date": "2027-01-01",
                "image_url": None,
                "symbol": "ACB",
                "_reason_code": "MISSING_SOURCE_URL",
            },
        ]
    )
    dlq_store.enqueue_dlq_rows(
        pillar="news_articles",
        contract_version="1.0",
        rows_df=dlq_rows,
        pk_cols=("article_id",),
        default_reason="MISSING_SOURCE_URL",
    )

    engine = ReplayEngine(
        dlq_store=dlq_store,
        contracts={"news_articles": contract},
        target_paths={"news_articles": {"silver": silver_pq, "gold": gold_pq}},
        max_replay_attempts=5,
    )

    plan = engine.plan_replay(pillar="news_articles")
    assert plan.candidates == 4
    assert plan.recoverable_pass == 1
    assert plan.duplicates_skipped == 2
    assert plan.still_failing == 1
    assert len(pd.read_parquet(gold_pq)) == 1
    assert len(pd.read_parquet(silver_pq)) == 1
    assert not dlq_store.ledger_path.exists()

    res1 = engine.execute_replay(pillar="news_articles", dry_run=False)
    assert res1.replayed_count == 1
    assert res1.skipped_duplicate_count == 2
    assert res1.still_failing_count == 1
    assert res1.permanent_fail_count == 0

    silver_after = pd.read_parquet(silver_pq)
    assert len(silver_after) == 2
    assert "_dlq_id" not in silver_after.columns
    assert "_extra_fields_json" not in silver_after.columns

    gold_after = pd.read_parquet(gold_pq)
    assert len(gold_after) == 2
    r1_row = gold_after[gold_after["article_id"] == "r1"].iloc[0]
    assert r1_row["url"] == "https://cafef.vn/tcb-tang-von-123.chn"
    assert pd.isna(r1_row["image_url"])

    for _ in range(2, 5):
        r_loop = engine.execute_replay(pillar="news_articles", dry_run=False)
        assert r_loop.replayed_count == 0
        assert r_loop.still_failing_count == 1
        assert len(pd.read_parquet(gold_pq)) == 2
    r_final = engine.execute_replay(pillar="news_articles", dry_run=False)
    assert r_final.permanent_fail_count == 1
    assert len(dlq_store.read_pending_dlq(pillar="news_articles")) == 0

    # 6th replay yields 0 candidates
    r_sixth = engine.execute_replay(pillar="news_articles", dry_run=False)
    assert r_sixth.candidates == 0

    ledger = dlq_store.read_ledger()
    assert int((ledger["outcome"] == "STILL_FAILING").sum()) == 4
    assert int((ledger["outcome"] == "PERMANENT_FAIL").sum()) == 1
    assert int((ledger["detail_msg"] == "SKIPPED_DUPLICATE").sum()) == 2
    assert int((ledger["detail_msg"] == "REPLAYED:news_articles").sum()) == 1

    # Unregistered pillar fails loudly
    with pytest.raises(ValueError, match="No Data Contract"):
        engine.plan_replay(pillar="unknown_pillar")


def test_replay_engine_git_branch_preserves_prior_edits_and_avoids_premature_replayed(tmp_path: Path):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo
    from src.layer2_silver_curation.contracts.contract_schema import load_contract
    from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore
    from src.layer2_silver_curation.contracts.replay_engine import ReplayEngine

    data_dir = tmp_path / "data"
    silver_pq = data_dir / "03_silver_curated" / "validated" / "news_curated" / "silver_news_articles_enriched.parquet"
    gold_pq = data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet"
    silver_pq.parent.mkdir(parents=True, exist_ok=True)
    gold_pq.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [{"article_id": "base1", "title": "Vietcombank báo lãi quý 3", "url": "https://cafef.vn/base1.chn", "published_date": date(2026, 12, 30), "image_url": None, "symbol": "VCB", "source_domain": "cafef.vn"}]
    ).to_parquet(silver_pq, index=False)
    pd.DataFrame(
        [{"article_id": "base1", "symbol": "VCB", "title": "Vietcombank báo lãi quý 3", "url": "https://cafef.vn/base1.chn", "date_id": date(2026, 12, 30), "image_url": None}]
    ).to_parquet(gold_pq, index=False)

    repo = GitForDataRepo(tmp_path / "lake")
    c_main = repo.init_from_directory(data_dir, author="test", message="init")

    dlq_store = VersionedDLQStore(tmp_path / "dlq_v2")
    dlq_store.enqueue_dlq_rows(
        pillar="news_articles",
        contract_version="1.0",
        rows_df=pd.DataFrame(
            [{"article_id": "fix1", "title": "MBBank mở rộng room tín dụng", "url": None, "_source_url": "https://cafef.vn/mbb-fix1.chn", "published_date": "2027-01-02", "image_url": None, "symbol": "MBB", "_reason_code": "MISSING_SOURCE_URL"}]
        ),
        pk_cols=("article_id",),
        default_reason="MISSING_SOURCE_URL",
    )

    engine = ReplayEngine(
        dlq_store=dlq_store,
        contracts={"news_articles": load_contract(DATA_CONTRACTS_DIR / "news_articles.yaml")},
        target_paths={"news_articles": {"silver": silver_pq, "gold": gold_pq}},
        git_repo=repo,
    )
    res = engine.execute_replay(pillar="news_articles", reason_code="MISSING_SOURCE_URL", dry_run=False, git_branch="replay/news-fix")
    assert res.replayed_count == 1
    assert res.target_commit_id != ""
    branch_manifest = repo.store.read_commit(res.target_commit_id)
    assert branch_manifest.dq_gate_passed is False
    assert (repo.store.catalogs_dir / f"{res.target_commit_id}.duckdb").is_file()
    assert repo.resolve_ref("main") == c_main.commit_id

    # Live disk files must stay untouched at 1 row; branch blob holds 2 rows (`base1`, `fix1`)
    assert len(pd.read_parquet(gold_pq)) == 1
    branch_gold_blob = repo.store.get_object_path(branch_manifest.tables["gold.fact_news_signals"].sha256)
    assert set(pd.read_parquet(branch_gold_blob)["article_id"]) == {"base1", "fix1"}

    # Global ledger records BRANCH_STAGED (so unmerged branch discard cannot hide DLQ rows!)
    ledger = dlq_store.read_ledger()
    assert list(ledger["outcome"]) == ["BRANCH_STAGED"]
    assert len(dlq_store.read_pending_dlq(pillar="news_articles")) == 1


def test_replay_engine_isolates_poison_row_legacy_bronze_join_and_other_pillars(tmp_path: Path):
    from src.layer2_silver_curation.contracts.contract_schema import load_all_contracts
    from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore
    from src.layer2_silver_curation.contracts.replay_engine import ReplayEngine

    contracts = load_all_contracts(DATA_CONTRACTS_DIR)
    dlq_store = VersionedDLQStore(tmp_path / "dlq_v2")

    # 1. Mixed batch: 1 breaking-type row must NOT poison healthy market_bars row, dedup on `bar_time`
    mkt_silver = tmp_path / "silver_market_bars_clean.parquet"
    mkt_gold = tmp_path / "gold_fact_market_bars.parquet"
    pd.DataFrame(
        [{"symbol": "VCB", "timeframe": "1D", "timestamp": "2027-01-01 15:00:00", "trading_date": date(2027, 1, 1), "open": 90.0, "high": 92.0, "low": 89.0, "close": 91.0, "volume": 1000}]
    ).to_parquet(mkt_silver, index=False)
    pd.DataFrame(
        [{"symbol": "VCB", "timeframe": "1D", "bar_time": pd.Timestamp("2027-01-01 15:00:00"), "date_id": date(2027, 1, 1), "open": 90.0, "high": 92.0, "low": 89.0, "close": 91.0, "volume": 1000}]
    ).to_parquet(mkt_gold, index=False)

    dlq_store.enqueue_dlq_rows(
        pillar="market_bars",
        contract_version="1.0",
        rows_df=pd.DataFrame(
            [
                {"symbol": "tcb", "timeframe": "1D", "timestamp": "2027-01-02 15:00:00", "trading_date": "2027-01-02", "open": 25.0, "high": 26.0, "low": 24.5, "close": 25.5, "volume": 500, "_reason_code": "TMP"},
                {"symbol": "MBB", "timeframe": "1D", "timestamp": "2027-01-02 15:00:00", "trading_date": "2027-01-02", "open": "bad", "high": 26.0, "low": 24.5, "close": 25.5, "volume": 500, "_reason_code": "TMP"},
            ]
        ),
        pk_cols=("symbol", "timeframe", "timestamp"),
    )

    # 2. Legacy bronze join hydration + wrapper-truncated row direct PERMANENT_FAIL
    bronze_news = tmp_path / "bronze_news_articles.parquet"
    news_silver = tmp_path / "silver_news.parquet"
    news_gold = tmp_path / "gold_news.parquet"
    pd.DataFrame(
        [{"ingestion_id": "leg1", "source_url": "https://cafef.vn/leg1.chn", "title": "Vietcombank báo lãi quý 4", "published_at_raw": "2027-01-02 09:00:00"}]
    ).to_parquet(bronze_news, index=False)
    pd.DataFrame(columns=["article_id", "title", "url", "published_date", "symbol"]).to_parquet(news_silver, index=False)
    pd.DataFrame(columns=["article_id", "symbol", "title", "url", "date_id"]).to_parquet(news_gold, index=False)
    dlq_store.enqueue_dlq_rows(
        pillar="news_articles",
        contract_version="1.0",
        rows_df=pd.DataFrame([{"article_id": "leg1", "url": None, "_reason_code": "MISSING_SOURCE_URL"}]),
        pk_cols=("article_id",),
    )

    # Insert a wrapper-truncated DLQ entry directly via DuckDB
    trunc_pq = dlq_store._partition_file("macro_indicators", "1.0")
    trunc_pq.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "dlq_id": "t" * 64,
                "pillar": "macro_indicators",
                "contract_version": "1.0",
                "record_key": "trunc1",
                "reason_code": "BAD",
                "drift_severity": "NONE",
                "raw_payload_json": json.dumps({"_truncated": True, "_original_bytes": 90000, "preview": "{..."}),
                "payload_truncated": True,
                "source_batch_id": "b",
                "quarantined_at": pd.Timestamp("2027-01-02 00:00:00"),
                "replay_attempts": 0,
            }
        ]
    ).to_parquet(trunc_pq, index=False)

    engine = ReplayEngine(
        dlq_store=dlq_store,
        contracts=contracts,
        target_paths={
            "market_bars": {"silver": mkt_silver, "gold": mkt_gold},
            "news_articles": {"silver": news_silver, "gold": news_gold},
        },
        bronze_news_path=bronze_news,
    )
    r_mkt = engine.execute_replay(pillar="market_bars", dry_run=False)
    assert r_mkt.replayed_count == 1
    assert r_mkt.still_failing_count == 1
    assert "TCB" in set(pd.read_parquet(mkt_gold)["symbol"])

    r_leg = engine.execute_replay(pillar="news_articles", legacy_bronze_join=True, dry_run=False)
    assert r_leg.replayed_count == 1
    assert list(pd.read_parquet(news_gold)["url"]) == ["https://cafef.vn/leg1.chn"]

    r_trunc = engine.execute_replay(pillar="macro_indicators", dry_run=False)
    assert r_trunc.permanent_fail_count == 1
    con = duckdb.connect(":memory:")
    try:
        msgs = [r[0] for r in con.execute(f"SELECT detail_msg FROM read_parquet('{dlq_store.ledger_path.as_posix()}') WHERE dlq_id = '{'t' * 64}'").fetchall()]
    finally:
        con.close()
    assert msgs == ["TRUNCATED_PAYLOAD_MANUAL_REVIEW"]
