"""Tests for vectorized DuckDB automated Data Diff engine."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest


def _write_pq(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False, compression="zstd")
    return path


def test_data_diff_skips_unchanged_and_detects_schema_null_quantiles_and_bank_anomalies(tmp_path: Path):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo
    from src.foundation.git_for_data.data_diff import (
        compute_data_diff,
        format_diff_markdown,
        format_diff_telegram,
    )

    data_dir = tmp_path / "data"
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_macro_daily.parquet",
        [{"date": "2027-01-01", "vn10y": 3.1}],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [
            {
                "article_id": f"a{i}",
                "symbol": "VCB" if i < 10 else "TCB",
                "url": f"https://cafef.vn/a{i}.chn",
                "sentiment_score": 0.1 * (i % 5),
                "legacy_col": "x",
            }
            for i in range(20)
        ],
    )

    repo = GitForDataRepo(tmp_path / "lake")
    c1 = repo.init_from_directory(data_dir, author="test", message="base")

    bdir = repo.create_branch("demo/bad-sync", from_ref="main")
    bad_rows = [
        {
            "article_id": f"a{i}",
            "symbol": "VCB",
            "url": None if i % 2 == 0 else f"https://cafef.vn/a{i}.chn",
            "sentiment_score": 0.9 if i % 2 == 0 else 0.1,
            "extra_col": "new",
        }
        for i in range(10)
    ]
    _write_pq(
        bdir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        bad_rows,
    )
    c2 = repo.commit_branch("demo/bad-sync", changed_dir=bdir, dq_gate_passed=False, message="bad")

    report = compute_data_diff(repo, c1.commit_id, c2.commit_id)
    assert report.exit_code == 2
    assert report.has_anomalies is True
    assert report.duckdb_tables_scanned == 1

    by_tbl = {t.table_name: t for t in report.tables}
    assert by_tbl["gold.fact_macro_daily"].status == "UNCHANGED"
    nd = by_tbl["gold.fact_news_signals"]
    assert nd.status == "CHANGED"
    assert nd.rows_before == 20
    assert nd.rows_after == 10
    assert nd.row_delta == -10
    assert "extra_col" in nd.added_columns
    assert "legacy_col" in nd.removed_columns
    assert nd.breaking_schema_change is True

    url_diff = next(c for c in nd.column_diffs if c.column_name == "url")
    assert url_diff.null_pct_before == 0.0
    assert url_diff.null_pct_after == 50.0
    assert url_diff.severity == "CRITICAL"

    sent_diff = next(c for c in nd.column_diffs if c.column_name == "sentiment_score")
    assert sent_diff.quantiles_before is not None
    assert sent_diff.quantiles_before.min_val == 0.0
    assert sent_diff.quantiles_before.max_val == 0.4
    assert sent_diff.quantiles_before.p50_val == 0.2
    assert sent_diff.quantiles_after is not None
    assert sent_diff.quantiles_after.min_val == 0.1
    assert sent_diff.quantiles_after.max_val == 0.9
    assert sent_diff.quantiles_after.p50_val == 0.5

    bank_map = {b.symbol: b for b in nd.bank_anomalies}
    assert "TCB" in bank_map
    assert bank_map["TCB"].rows_before == 10
    assert bank_map["TCB"].rows_after == 0

    md = format_diff_markdown(report)
    assert "gold.fact_news_signals" in md
    assert "TCB" in md

    tg = format_diff_telegram(report)
    assert len(tg) <= 3900
    assert "gold.fact_news_signals" in tg
    assert "CRITICAL" in tg


def test_data_diff_widening_added_removed_warning_empty_and_json_safety(tmp_path: Path):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo
    from src.foundation.git_for_data.data_diff import (
        DataDiffReport,
        TableDiff,
        compute_data_diff,
        format_diff_telegram,
    )

    data_dir = tmp_path / "data"
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_bars.parquet",
        [{"ticker": "VCB", "volume": pd.array([1000], dtype="int32")[0], "close": 90.0}],
    )
    # Force int32 schema explicitly in base table
    df_int32 = pd.DataFrame({"ticker": ["VCB"], "volume": pd.Series([1000], dtype="int32"), "close": [90.0]})
    df_int32.to_parquet(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_bars.parquet",
        index=False,
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_removed.parquet",
        [{"id": "1"}],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_warn_null.parquet",
        [{"id": f"w{i}", "note": "ok"} for i in range(10)],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_type_break.parquet",
        [{"score": 1.5}],
    )
    pd.DataFrame({"id": pd.Series([], dtype="str")}).to_parquet(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_empty.parquet",
        index=False,
    )

    repo = GitForDataRepo(tmp_path / "lake")
    c1 = repo.init_from_directory(data_dir, author="test", message="v1")

    # Reject invalid memory_limit SQL interpolation
    with pytest.raises(ValueError, match="memory_limit"):
        compute_data_diff(repo, c1.commit_id, c1.commit_id, memory_limit="512MB'; DROP TABLE x; --")

    bdir = repo.create_branch("sync/edge", from_ref="main")
    facts_dir = bdir / "04_gold_analytical" / "star_schema" / "facts"
    facts_dir.mkdir(parents=True, exist_ok=True)
    # Lossless widening int32 -> int64
    pd.DataFrame({"ticker": ["VCB"], "volume": pd.Series([1000], dtype="int64"), "close": [90.0]}).to_parquet(
        facts_dir / "gold_fact_market_bars.parquet",
        index=False,
    )
    # 1/10 = 10% NULL shift -> WARNING band (>= 5% and < 15%)
    _write_pq(
        bdir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_warn_null.parquet",
        [{"id": f"w{i}", "note": None if i == 0 else "ok"} for i in range(10)],
    )
    # Breaking type drift DOUBLE -> VARCHAR
    _write_pq(
        bdir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_type_break.parquet",
        [{"score": "not_double"}],
    )
    # Added table
    _write_pq(
        bdir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_added.parquet",
        [{"k": 1}],
    )
    # Empty table stays empty (0 div-by-zero)
    pd.DataFrame({"id": pd.Series([], dtype="str")}).to_parquet(
        bdir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_empty.parquet",
        index=False,
    )
    c2 = repo.commit_branch("sync/edge", changed_dir=bdir, dq_gate_passed=True, message="edge")
    # Simulate a manifest where `gold.fact_removed` was removed
    man_c2 = repo.store.read_commit(c2.commit_id)
    man_no_rem = man_c2.to_dict()
    man_no_rem["tables"].pop("gold.fact_removed", None)
    man_no_rem["commit_id"] = "a" * 16
    from src.foundation.git_for_data.object_store import CommitManifest
    repo.store.write_commit(CommitManifest.from_dict(man_no_rem))

    rep = compute_data_diff(repo, c1.commit_id, "a" * 16)
    by_tbl = {t.table_name: t for t in rep.tables}
    assert by_tbl["gold.fact_market_bars"].breaking_schema_change is False
    assert by_tbl["gold.fact_added"].status == "ADDED"
    assert by_tbl["gold.fact_added"].severity == "OK"
    assert by_tbl["gold.fact_removed"].status == "REMOVED"
    assert by_tbl["gold.fact_removed"].severity == "CRITICAL"
    assert by_tbl["gold.fact_type_break"].breaking_schema_change is True
    assert by_tbl["gold.fact_warn_null"].severity == "WARNING"
    note_col = next(c for c in by_tbl["gold.fact_warn_null"].column_diffs if c.column_name == "note")
    assert note_col.severity == "WARNING"

    # Valid strict JSON even when NaN/Inf appear
    parsed = json.loads(rep.to_json())
    assert parsed["exit_code"] == 2

    # Truncation notice preserved when payload exceeds 3900 chars
    huge_tables = tuple(
        TableDiff(
            table_name=f"gold.fact_very_long_table_name_{i:03d}_" + ("x" * 60),
            status="CHANGED",
            rows_before=100,
            rows_after=105,
            row_delta=5,
            row_delta_pct=5.0,
            added_columns=(),
            removed_columns=(),
            type_changed_columns=(),
            breaking_schema_change=False,
            column_diffs=(),
            bank_anomalies=(),
            severity="OK",
        )
        for i in range(120)
    )
    huge_report = DataDiffReport(
        base_ref="main",
        target_ref="sync/big",
        base_commit_id=c1.commit_id,
        target_commit_id=c2.commit_id,
        tables=huge_tables,
        duckdb_tables_scanned=120,
        has_anomalies=False,
        exit_code=0,
    )
    tg = format_diff_telegram(huge_report)
    assert len(tg) <= 3900
    assert "[DA2 Data Diff]" in tg
    assert "đã rút gọn" in tg
