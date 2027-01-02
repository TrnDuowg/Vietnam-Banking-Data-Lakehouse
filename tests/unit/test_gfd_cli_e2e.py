"""End-to-end tests for Git-for-Data CLI, sync feature flag, and Prometheus metrics."""
from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]


def _write_pq(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path, index=False, compression="zstd")
    return path


def _seed_minimal_lakehouse(data_dir: Path) -> None:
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
                "date_id": pd.Timestamp("2027-01-01").date(),
                "bar_time": pd.Timestamp("2027-01-01 15:00:00"),
                "open": 90.0,
                "high": 92.0,
                "low": 89.0,
                "close": 91.0,
            }
        ],
    )
    _write_pq(
        data_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [
            {
                "article_id": f"a{i}",
                "symbol": "VCB",
                "date_id": pd.Timestamp("2027-01-01").date(),
                "url": f"https://cafef.vn/a{i}.chn",
            }
            for i in range(10)
        ],
    )


def test_cli17_wap_drill_blocks_bad_branch_refuses_gc_apply_and_rolls_back(tmp_path: Path, capsys):
    from apps.data_pipelines.cli_17_git_for_data import main as cli17_main
    from src.foundation.git_for_data.branch_manager import GitForDataRepo

    data_dir = tmp_path / "data"
    git_root = tmp_path / "lake"
    _seed_minimal_lakehouse(data_dir)

    assert cli17_main(["--git-root", str(git_root), "init", "--from-data-dir", str(data_dir)]) == 0
    capsys.readouterr()
    repo = GitForDataRepo(git_root)
    c_init = repo.resolve_ref("main")

    # Bad branch injects 50% NULL urls
    assert cli17_main(["--git-root", str(git_root), "branch", "demo/bad-sync"]) == 0
    bad_dir = Path(json.loads(capsys.readouterr().out)["working_dir"])
    _write_pq(
        bad_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [
            {
                "article_id": f"a{i}",
                "symbol": "VCB",
                "date_id": pd.Timestamp("2027-01-01").date(),
                "url": None if i < 5 else f"https://cafef.vn/a{i}.chn",
            }
            for i in range(10)
        ],
    )
    assert cli17_main(["--git-root", str(git_root), "commit", "demo/bad-sync", "-m", "bad urls", "--changed-dir", str(bad_dir)]) == 0
    capsys.readouterr()

    assert cli17_main(["--git-root", str(git_root), "diff", "main", "demo/bad-sync", "--format", "json"]) == 2
    diff_payload = json.loads(capsys.readouterr().out)
    assert diff_payload["exit_code"] == 2
    assert diff_payload["has_anomalies"] is True
    news_tbl = next(t for t in diff_payload["tables"] if t["table_name"] == "gold.fact_news_signals")
    url_col = next(c for c in news_tbl["column_diffs"] if c["column_name"] == "url")
    assert url_col["severity"] == "CRITICAL"
    assert url_col["null_pct_after"] == 50.0

    # Merge without --run-wap-gate fails closed on dq_gate_passed=False
    assert cli17_main(["--git-root", str(git_root), "merge", "demo/bad-sync", "main"]) == 2
    assert json.loads(capsys.readouterr().out)["merged"] is False

    # Merge bad branch with --run-wap-gate fails closed with explicit data_diff_anomalies reason
    assert cli17_main(["--git-root", str(git_root), "merge", "demo/bad-sync", "main", "--run-wap-gate"]) == 2
    merge_err = json.loads(capsys.readouterr().out)
    assert merge_err["merged"] is False
    assert merge_err["reason"] == "data_diff_anomalies"
    assert repo.resolve_ref("main") == c_init

    # Good branch appends 1 clean row -> merge succeeds, rollback HEAD~1 < 1.0s
    assert cli17_main(["--git-root", str(git_root), "branch", "sync/good"]) == 0
    good_dir = Path(json.loads(capsys.readouterr().out)["working_dir"])
    _write_pq(
        good_dir / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        [
            {
                "article_id": f"a{i}",
                "symbol": "VCB",
                "date_id": pd.Timestamp("2027-01-01").date(),
                "url": f"https://cafef.vn/a{i}.chn",
            }
            for i in range(11)
        ],
    )
    assert cli17_main(["--git-root", str(git_root), "commit", "sync/good", "-m", "clean +1", "--changed-dir", str(good_dir)]) == 0
    capsys.readouterr()
    assert cli17_main(["--git-root", str(git_root), "diff", "main", "sync/good"]) == 0
    capsys.readouterr()
    assert cli17_main(["--git-root", str(git_root), "merge", "sync/good", "main", "--run-wap-gate"]) == 0
    c_good = json.loads(capsys.readouterr().out)["commit_id"]
    assert repo.resolve_ref("main") == c_good

    t0 = time.perf_counter()
    assert cli17_main(["--git-root", str(git_root), "rollback", "HEAD~1", "--ref", "main"]) == 0
    assert (time.perf_counter() - t0) < 1.0
    capsys.readouterr()
    assert repo.resolve_ref("main") == c_init

    assert cli17_main(["--git-root", str(git_root), "status"]) == 0
    st_json = json.loads(capsys.readouterr().out)
    assert st_json["commit_count"] == 3
    assert st_json["object_count"] == 10

    assert cli17_main(["--git-root", str(git_root), "log", "-n", "5"]) == 0
    log_json = json.loads(capsys.readouterr().out)
    assert [e["commit_id"] for e in log_json] == [c_init]

    obj_before = len(list((git_root / "objects" / "sha256").rglob("*.parquet")))
    assert cli17_main(["--git-root", str(git_root), "gc", "--dry-run", "--keep-last", "1"]) == 0
    gc_dry = json.loads(capsys.readouterr().out)
    assert gc_dry["dry_run"] is True
    assert len(list((git_root / "objects" / "sha256").rglob("*.parquet"))) == obj_before

    # gc --apply MUST refuse destructive deletion (exit 2 + notice + zero deleted objects)
    assert cli17_main(["--git-root", str(git_root), "gc", "--apply", "--keep-last", "1"]) == 2
    gc_apply = json.loads(capsys.readouterr().out)
    assert "DELETION PLAN" in gc_apply["notice"]
    assert len(list((git_root / "objects" / "sha256").rglob("*.parquet"))) == obj_before


def test_exporter_emits_gfd_metrics_and_sync_script_is_hardened(tmp_path: Path):
    from src.foundation.git_for_data.branch_manager import GitForDataRepo

    data_dir = tmp_path / "data"
    git_root = tmp_path / "lake"
    _seed_minimal_lakehouse(data_dir)
    GitForDataRepo(git_root).init_from_directory(data_dir, author="test", message="init")
    expected_bytes = sum(p.stat().st_size for p in (git_root / "objects" / "sha256").rglob("*.parquet"))
    assert expected_bytes > 0

    exporter_path = REPO_ROOT / "docker" / "monitoring" / "da2_export_metrics.py"
    spec = importlib.util.spec_from_file_location("da2_export_metrics_gfd", exporter_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    text = mod.build_metrics_text(
        summary_path=tmp_path / "missing_summary.json",
        health_url="http://127.0.0.1:1/unreachable",
        git_root=git_root,
    )
    assert "da2_gfd_commits_total 1" in text
    assert f"da2_gfd_objects_bytes {expected_bytes}" in text

    sync_sh = (REPO_ROOT / "docker" / "systemd" / "da2_daily_sync.sh").read_bytes()
    assert b"\r\n" not in sync_sh
    sync_txt = sync_sh.decode("utf-8")
    assert 'USE_GIT_FOR_DATA="${USE_GIT_FOR_DATA:-0}"' in sync_txt
    assert "apps.data_pipelines.cli_17_git_for_data" in sync_txt
    assert '-v "${DLQ_DIR}:/dlq_v2"' in sync_txt
    assert "-e DA2_DLQ_ROOT=/dlq_v2" in sync_txt
    assert 'chown -R 10001:10001 "${LAKE_GIT_ROOT}"' in sync_txt
