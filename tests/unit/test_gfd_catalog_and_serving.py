"""Tests for thin view-only DuckDB catalogs and zero-downtime serving ref hot-reload."""
from __future__ import annotations

import os
import stat
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import pandas as pd
import pytest


def _write_pq(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False, compression="zstd")
    return path


def test_build_thin_duckdb_catalog_creates_immutable_views_and_rejects_unpinned(tmp_path: Path):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo
    from src.foundation.git_for_data.catalog_builder import (
        build_thin_duckdb_catalog,
        render_catalog_view_sql,
    )
    from src.layer2_silver_curation.pre_gold_dq_gate import evaluate_staging_dq_gate

    data_dir = tmp_path / "data"
    _write_pq(data_dir / "01_reference_mdm" / "entities" / "mdm_banks.parquet", [{"ticker": "VCB"}, {"ticker": "SECTOR"}])
    _write_pq(data_dir / "02_bronze_raw" / "market_bars" / "bronze_market_bars.parquet", [{"data_tier": "REAL_API"}])
    _write_pq(data_dir / "02_bronze_raw" / "news_articles" / "bronze_news_articles.parquet", [{"article_id": "a1"}])
    _write_pq(data_dir / "02_bronze_raw" / "ir_filings_pdf" / "bronze_ir_filings_metadata.parquet", [{"filing_id": "f1"}])
    _write_pq(data_dir / "02_bronze_raw" / "financial_statements" / "bronze_financial_statements.parquet", [{"symbol": "VCB"}])
    _write_pq(data_dir / "02_bronze_raw" / "macro" / "bronze_macro_indicators.parquet", [{"source_tier": "REAL_API"}])
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_bars.parquet",
        [
            {
                "symbol": "VCB",
                "timeframe": "1D",
                "date_id": pd.Timestamp("2027-01-02").date(),
                "bar_time": pd.Timestamp("2027-01-02 15:00:00"),
                "open": 90.0,
                "high": 92.0,
                "low": 89.5,
                "close": 91.5,
            }
        ],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a1", "symbol": "VCB", "date_id": pd.Timestamp("2027-01-02").date()}],
    )

    repo = GitForDataRepo(tmp_path / "lake")
    c1 = repo.init_from_directory(data_dir, author="test", message="init")
    cat_path = build_thin_duckdb_catalog(c1, repo.store)
    assert cat_path.exists()
    assert cat_path.stat().st_size < 5 * 1024 * 1024

    con = duckdb.connect(str(cat_path), read_only=True)
    try:
        ttype = con.execute(
            "SELECT table_type FROM information_schema.tables "
            "WHERE table_schema = 'gold' AND table_name = 'fact_news_signals'"
        ).fetchall()[0][0]
        assert ttype == "VIEW"
        assert con.execute("SELECT COUNT(*) FROM gold.fact_market_bars").fetchall()[0][0] == 1
    finally:
        con.close()

    r_strict = evaluate_staging_dq_gate(
        cat_path,
        require_base_tables=("gold.fact_market_bars", "gold.fact_news_signals"),
    )
    assert r_strict.passed is False
    failed_names = {c.name for c in r_strict.failed_blocking()}
    assert {"base_table_gold.fact_market_bars", "base_table_gold.fact_news_signals"} <= failed_names

    r_view = evaluate_staging_dq_gate(
        cat_path,
        require_base_tables=("gold.fact_market_bars", "gold.fact_news_signals"),
        allow_view_catalog=True,
    )
    assert r_view.passed is True

    # Unpinned VIEW referencing mutable path (or spoofed ../ path) MUST fail even with allow_view_catalog=True
    spoof_pq = _write_pq(tmp_path / "mutable.parquet", [{"article_id": "x1"}])
    unpinned_db = tmp_path / "unpinned.duckdb"
    ucon = duckdb.connect(str(unpinned_db))
    ucon.execute("CREATE SCHEMA gold;")
    ucon.execute(f"CREATE VIEW gold.fact_news_signals AS SELECT * FROM read_parquet('{spoof_pq.as_posix()}');")
    ucon.close()
    r_unpinned = evaluate_staging_dq_gate(
        unpinned_db,
        require_base_tables=("gold.fact_news_signals",),
        allow_view_catalog=True,
        check_bronze_pillars=False,
    )
    assert r_unpinned.passed is False
    assert any(c.name == "base_table_gold.fact_news_signals" for c in r_unpinned.failed_blocking())

    # Container mount prefix generates POSIX DDL and fails closed when unmounted
    ddl = "\n".join(render_catalog_view_sql(c1, repo.store, container_mount_prefix="/lake"))
    assert "/lake/objects/sha256/" in ddl
    assert "\\" not in ddl
    with pytest.raises(FileNotFoundError, match="mounted container"):
        build_thin_duckdb_catalog(
            c1,
            repo.store,
            out_duckdb_path=tmp_path / "vm_cat.duckdb",
            container_mount_prefix="/lake",
            verify_exists=True,
        )

    # Missing object blob fails closed even without container_mount_prefix
    blob = repo.store.get_object_path(c1.tables["gold.fact_news_signals"].sha256)
    os.chmod(blob, stat.S_IREAD | stat.S_IWRITE)
    blob.unlink()
    with pytest.raises(FileNotFoundError, match="Missing object blob"):
        build_thin_duckdb_catalog(c1, repo.store, out_duckdb_path=tmp_path / "missing_blob.duckdb")


def test_duckdb_serving_client_ttl_fresh_thread_bars_corrupt_ref_and_concurrency(tmp_path: Path, monkeypatch):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo
    from src.foundation.git_for_data.catalog_builder import build_thin_duckdb_catalog
    from src.serving import duckdb_client as dc_mod
    from src.serving.duckdb_client import DuckDBServingClient

    data_dir = tmp_path / "data"
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a1", "symbol": "VCB"}],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "quant_feature_store" / "gold_fact_bank_features.parquet",
        [{"symbol": "VCB", "timeframe": "1D", "timestamp": pd.Timestamp("2027-01-01 15:00:00"), "close": 90.0}],
    )

    repo = GitForDataRepo(tmp_path / "lake")
    c1 = repo.init_from_directory(data_dir, author="test", message="v1")
    build_thin_duckdb_catalog(c1, repo.store)

    branch_dir = repo.create_branch("sync/v2", from_ref="main")
    _write_pq(
        branch_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [{"article_id": "a1", "symbol": "VCB"}, {"article_id": "a2", "symbol": "TCB"}],
    )
    c2 = repo.commit_branch("sync/v2", changed_dir=branch_dir, dq_gate_passed=True, message="v2")
    build_thin_duckdb_catalog(c2, repo.store)

    fake_clock = [100.0]
    monkeypatch.setattr(dc_mod.time, "monotonic", lambda: fake_clock[0])

    changes: list[tuple[str | None, str]] = []
    client = DuckDBServingClient(
        gold_serving_dir=str(tmp_path / "empty_gold"),
        duckdb_path=str(tmp_path / "missing_legacy.duckdb"),
        git_root=str(repo.root),
        ref_check_ttl_sec=5.0,
        on_ref_change=lambda old, new: changes.append((old, new)),
    )

    assert client.active_commit_id == c1.commit_id
    assert client.query_one("SELECT COUNT(*) AS n FROM gold.fact_news_signals")["n"] == 1
    gen_v1 = client.generation

    # Merge c2 into main: within TTL window (102.0 < 105.0) client stays on c1; after TTL (106.0) switches to c2
    repo.merge_branch("sync/v2", "main", author="ops", message="promote")
    fake_clock[0] = 102.0
    assert client.query_one("SELECT COUNT(*) AS n FROM gold.fact_news_signals")["n"] == 1
    assert client.active_commit_id == c1.commit_id

    fake_clock[0] = 106.0
    assert client.query_one("SELECT COUNT(*) AS n FROM gold.fact_news_signals")["n"] == 2
    assert client.generation > gen_v1
    assert changes == [(c1.commit_id, c2.commit_id)]

    # Corrupted ref or missing catalog must keep active c2 snapshot intact
    ref_file = repo.store.get_ref_path("main")
    ref_file.write_text("../../not-a-sha\n", encoding="utf-8")
    fake_clock[0] = 112.0
    assert client.query_one("SELECT COUNT(*) AS n FROM gold.fact_news_signals")["n"] == 2
    assert client.active_commit_id == c2.commit_id

    ref_file.write_text("f" * 16 + "\n", encoding="utf-8")
    fake_clock[0] = 120.0
    assert client.query_one("SELECT COUNT(*) AS n FROM gold.fact_news_signals")["n"] == 2
    assert client.active_commit_id == c2.commit_id

    # Restore valid ref & run fresh-thread `query_bars_with_features` (must NOT crash with missing `lakehouse` DB)
    repo.rollback_ref(c2.commit_id, ref="main", author="ops", reason="restore")
    with ThreadPoolExecutor(max_workers=4) as ex:
        bar_results = list(ex.map(lambda _: client.query_bars_with_features("VCB", "1D", limit=10), range(4)))
    assert all(len(df) == 1 and float(df.iloc[0]["close"]) == 90.0 for df in bar_results)

    # Concurrent readers executing while rollback flips main ref between c2 and c1
    t0 = time.perf_counter()
    repo.rollback_ref(c1.commit_id, ref="main", author="ops", reason="drill")
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.0
    fake_clock[0] = 130.0
    with ThreadPoolExecutor(max_workers=4) as ex:
        counts = list(ex.map(lambda _: client.query_one("SELECT COUNT(*) AS n FROM gold.fact_news_signals")["n"], range(12)))
    assert all(n in (1, 2) for n in counts)
    assert client.query_one("SELECT COUNT(*) AS n FROM gold.fact_news_signals")["n"] == 1
    assert changes[-1] == (c2.commit_id, c1.commit_id)


def test_data_loader_routes_p2_tables_through_gfd_views_when_env_set(monkeypatch):
    from src.serving.components import data_loader as dl

    monkeypatch.delenv("LAKEHOUSE_GIT_ROOT", raising=False)
    assert dl._table_or_parquet("gold.fact_investor_flow", "/x/flow.parquet") == "read_parquet('/x/flow.parquet')"

    monkeypatch.setenv("LAKEHOUSE_GIT_ROOT", "/lake")
    assert dl._table_or_parquet("gold.fact_investor_flow", "/x/flow.parquet") == "gold.fact_investor_flow"
    assert dl._table_or_parquet("gold.fact_market_indices", "/x/idx.parquet") == "gold.fact_market_indices"
    assert dl._table_or_parquet("gold.dim_ownership", "/x/own.parquet") == "gold.dim_ownership"
