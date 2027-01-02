"""Tests for content-addressed Parquet object store and branch manager."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pandas as pd
import pytest


def _write_pq(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False, compression="zstd")
    return path


def test_object_store_deduplicates_identical_parquet_and_detects_corruption(tmp_path: Path):
    from src.foundation.git_for_data.object_store import (
        ContentAddressedStore,
        infer_table_name_from_parquet,
    )

    store = ContentAddressedStore(tmp_path / "lake")
    pq_a = _write_pq(tmp_path / "in" / "a.parquet", [{"symbol": "VCB", "close": 90.0}])
    pq_b = _write_pq(tmp_path / "in" / "b.parquet", [{"symbol": "VCB", "close": 90.0}])

    ref1, reused1 = store.put_parquet(pq_a, rel_path="04_gold_analytical/star_schema/facts/a.parquet")
    assert reused1 is False
    assert len(ref1.sha256) == 64
    assert ref1.row_count == 1
    assert ref1.size_bytes == pq_a.stat().st_size
    assert len(ref1.schema_hash) == 12

    obj_path = store.get_object_path(ref1.sha256)
    assert obj_path == tmp_path / "lake" / "objects" / "sha256" / ref1.sha256[:2] / f"{ref1.sha256}.parquet"
    assert store.verify_object_hash(ref1.sha256) is True

    # Identical content stored under a second file must reuse exact object (zero duplicate bytes)
    ref2, reused2 = store.put_parquet(pq_b, rel_path="04_gold_analytical/star_schema/facts/b.parquet")
    assert reused2 is True
    assert ref2.sha256 == ref1.sha256
    assert len(list((tmp_path / "lake" / "objects" / "sha256").rglob("*.parquet"))) == 1

    # Corrupting stored object bytes of identical size must fail BOTH verify_object_hash and put_parquet
    os.chmod(obj_path, stat.S_IREAD | stat.S_IWRITE)
    raw = bytearray(obj_path.read_bytes())
    raw[-1] ^= 0xFF
    obj_path.write_bytes(bytes(raw))
    assert store.verify_object_hash(ref1.sha256) is False
    with pytest.raises(RuntimeError, match="SHA-256 verification"):
        store.put_parquet(pq_a, rel_path="04_gold_analytical/star_schema/facts/a.parquet")

    # Reject invalid / traversal SHA-256 lookups
    with pytest.raises(ValueError, match="SHA-256"):
        store.get_object_path("../../etc/passwd")

    # DLQ artifacts must never be indexed as Lakehouse analytical tables
    assert infer_table_name_from_parquet("03_silver_curated/quarantine/dlq_v2/quarantine_dlq_replay_ledger.parquet") is None
    assert infer_table_name_from_parquet("03_silver_curated/quarantine/quarantine_news_articles.parquet") == "quarantine.news_articles"


def test_branch_commit_dedup_storage_and_rollback_reflog(tmp_path: Path):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo

    data_dir = tmp_path / "data"
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_bars.parquet",
        [{"symbol": "VCB", "close": 90.0}, {"symbol": "TCB", "close": 25.0}],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a1", "symbol": "VCB", "url": "https://cafef.vn/a1.chn"}],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_macro_daily.parquet",
        [{"date": "2027-01-01", "vn10y": 3.1}],
    )

    repo = GitForDataRepo(tmp_path / "lake")
    c1 = repo.init_from_directory(data_dir, author="test", message="initial snapshot")
    assert len(c1.commit_id) == 16
    assert c1.parent_id is None
    assert repo.resolve_ref("main") == c1.commit_id
    assert set(c1.tables.keys()) == {
        "gold.fact_market_bars",
        "gold.fact_news_signals",
        "gold.fact_macro_daily",
    }

    bytes_after_c1 = sum(p.stat().st_size for p in (repo.root / "objects" / "sha256").rglob("*.parquet"))

    branch_dir = repo.create_branch("sync/2027-01-02", from_ref="main")
    assert repo.resolve_ref("sync/2027-01-02") == c1.commit_id
    changed_news = _write_pq(
        branch_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [
            {"article_id": "a1", "symbol": "VCB", "url": "https://cafef.vn/a1.chn"},
            {"article_id": "a2", "symbol": "TCB", "url": "https://cafef.vn/a2.chn"},
        ],
    )

    c2 = repo.commit_branch(
        "sync/2027-01-02",
        changed_dir=branch_dir,
        author="da2-daily-sync",
        message="add 1 news row",
        dq_gate_passed=True,
    )
    assert c2.parent_id == c1.commit_id
    assert c2.tables["gold.fact_market_bars"].sha256 == c1.tables["gold.fact_market_bars"].sha256
    assert c2.tables["gold.fact_macro_daily"].sha256 == c1.tables["gold.fact_macro_daily"].sha256
    assert c2.tables["gold.fact_news_signals"].sha256 != c1.tables["gold.fact_news_signals"].sha256
    assert c2.tables["gold.fact_news_signals"].row_count == 2

    obj_files = list((repo.root / "objects" / "sha256").rglob("*.parquet"))
    assert len(obj_files) == 4
    bytes_after_c2 = sum(p.stat().st_size for p in obj_files)
    assert bytes_after_c2 - bytes_after_c1 == changed_news.stat().st_size

    assert repo.resolve_ref("main") == c1.commit_id
    repo.merge_branch("sync/2027-01-02", "main", author="ops", message="promote sync")
    assert repo.resolve_ref("main") == c2.commit_id

    rb_target = repo.rollback_ref("HEAD~1", ref="main", author="ops", reason="drill")
    assert rb_target == c1.commit_id
    assert repo.resolve_ref("main") == c1.commit_id

    assert [e.commit_id for e in repo.list_log("main", limit=10)] == [c1.commit_id]

    reflog_lines = [
        json.loads(line)
        for line in (repo.root / "refs" / "reflog.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [e["action"] for e in reflog_lines] == ["init", "branch", "commit", "merge", "rollback"]
    assert reflog_lines[-1]["new_commit"] == c1.commit_id
    assert reflog_lines[-1]["old_commit"] == c2.commit_id

    gc_all = repo.plan_gc(keep_last=1)
    assert gc_all["dry_run"] is True
    assert gc_all["unreferenced_object_count"] == 0
    gc_main_only = repo.plan_gc(keep_last=1, include_refs=["main"])
    assert gc_main_only["dry_run"] is True
    assert gc_main_only["unreferenced_object_count"] == 1
    assert len(list((repo.root / "objects" / "sha256").rglob("*.parquet"))) == 4


def test_branch_manager_rejects_unsafe_names_non_ff_gate_failure_and_missing_blob(tmp_path: Path):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo

    data_dir = tmp_path / "data"
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a1", "symbol": "VCB"}],
    )
    repo = GitForDataRepo(tmp_path / "lake")
    c1 = repo.init_from_directory(data_dir, author="test", message="init")

    for bad_name in ("../escape", "foo\\bar", "", "bad name with spaces", "a__b"):
        with pytest.raises(ValueError, match="branch"):
            repo.create_branch(bad_name)

    branch_dir = repo.create_branch("demo/bad-sync")
    _write_pq(
        branch_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a1", "symbol": None}],
    )
    c_bad = repo.commit_branch(
        "demo/bad-sync",
        changed_dir=branch_dir,
        author="test",
        message="bad commit",
        dq_gate_passed=False,
    )
    with pytest.raises(RuntimeError, match="DQ gate"):
        repo.merge_branch("demo/bad-sync", "main", author="ops")
    assert repo.resolve_ref("main") == c1.commit_id
    assert repo.resolve_ref("demo/bad-sync") == c_bad.commit_id

    # Gate function rejecting commit with dq_gate_passed=True
    b_ok = repo.create_branch("demo/gate-reject", from_ref="main")
    _write_pq(
        b_ok / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a2", "symbol": "TCB"}],
    )
    c_ok = repo.commit_branch("demo/gate-reject", changed_dir=b_ok, dq_gate_passed=True, message="ok1")
    with pytest.raises(RuntimeError, match="external WAP DQ gate"):
        repo.merge_branch("demo/gate-reject", "main", gate_fn=lambda _m: False)

    # Non-fast-forward merge rejected when main diverged from branch ancestor
    b_div = repo.create_branch("demo/diverge", from_ref="main")
    _write_pq(
        b_div / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a3", "symbol": "ACB"}],
    )
    repo.commit_branch("demo/diverge", changed_dir=b_div, dq_gate_passed=True, message="div")
    repo.merge_branch("demo/gate-reject", "main")
    assert repo.resolve_ref("main") == c_ok.commit_id
    with pytest.raises(RuntimeError, match="non-fast-forward"):
        repo.merge_branch("demo/diverge", "main")

    # Missing object blob blocks rollback cleanly
    c1_blob = repo.store.get_object_path(c1.tables["gold.fact_news_signals"].sha256)
    os.chmod(c1_blob, stat.S_IREAD | stat.S_IWRITE)
    c1_blob.unlink()
    with pytest.raises(FileNotFoundError, match="missing object"):
        repo.rollback_ref(c1.commit_id, ref="main")


def test_commit_id_deterministic_and_distinct_for_same_second_metadata_changes(tmp_path: Path):
    from src.foundation.git_for_data.object_store import ContentAddressedStore, compute_commit_id

    store = ContentAddressedStore(tmp_path / "lake")
    pq = _write_pq(tmp_path / "in" / "x.parquet", [{"k": 1}])
    ref, _ = store.put_parquet(pq, rel_path="04_gold_analytical/star_schema/facts/gold_x.parquet")
    tables = {"gold.x": ref}

    cid1 = compute_commit_id(None, "2027-01-02T00:00:00Z", tables, author="a", message="m1", dq_gate_passed=False)
    cid2 = compute_commit_id(None, "2027-01-02T00:00:00Z", tables, author="a", message="m1", dq_gate_passed=False)
    cid_ts = compute_commit_id(None, "2027-01-02T00:00:01Z", tables, author="a", message="m1", dq_gate_passed=False)
    cid_parent = compute_commit_id("0" * 16, "2027-01-02T00:00:00Z", tables, author="a", message="m1", dq_gate_passed=False)
    cid_dq = compute_commit_id(None, "2027-01-02T00:00:00Z", tables, author="a", message="m1", dq_gate_passed=True)
    cid_order = compute_commit_id(None, "2027-01-02T00:00:00Z", {"gold.y": ref, "gold.x": ref})
    cid_order_rev = compute_commit_id(None, "2027-01-02T00:00:00Z", {"gold.x": ref, "gold.y": ref})

    assert cid1 == cid2
    assert len(cid1) == 16
    assert cid1 != cid_ts
    assert cid1 != cid_parent
    assert cid1 != cid_dq
    assert cid_order == cid_order_rev
