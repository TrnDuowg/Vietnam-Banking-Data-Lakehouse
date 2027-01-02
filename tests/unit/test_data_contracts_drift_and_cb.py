"""Tests for schema drift routing, circuit breakers, distribution guards, and bounded DLQ."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from config.paths import DATA_CONTRACTS_DIR


def test_drift_router_handles_extra_widening_bool_inf_and_missing_required():
    from src.layer2_silver_curation.contracts.contract_schema import load_contract
    from src.layer2_silver_curation.contracts.drift_router import (
        DriftSeverity,
        inspect_and_route_schema_drift,
    )

    news_contract = load_contract(DATA_CONTRACTS_DIR / "news_articles.yaml")
    # Non-breaking extra column merged with existing _extra_fields_json and NaN/Inf sanitized
    df_extra = pd.DataFrame(
        [
            {
                "article_id": "a1",
                "title": "Vietcombank báo lãi trước thuế quý 4",
                "url": "https://cafef.vn/a1.chn",
                "published_date": date(2027, 1, 2),
                "_extra_fields_json": json.dumps({"prior": "v"}),
                "unexpected_vendor_tag": "HOT",
                "weird_float": float("nan"),
                "_id": "id1",
                "_payload_hash": "h1",
                "_pipeline_version": "v2",
                "_source": "ENTRADE",
            }
        ]
    )
    df_evolved, report_extra = inspect_and_route_schema_drift(df_extra, news_contract)
    assert report_extra.severity == DriftSeverity.NON_BREAKING
    assert report_extra.extra_columns == ("unexpected_vendor_tag", "weird_float")
    extra_obj = json.loads(df_evolved.iloc[0]["_extra_fields_json"])
    assert extra_obj == {"prior": "v", "unexpected_vendor_tag": "HOT", "weird_float": None}
    assert "unexpected_vendor_tag" not in df_evolved.columns

    # Breaking missing required column `url`
    df_missing = pd.DataFrame(
        [{"article_id": "a1", "title": "Vietcombank báo lãi trước thuế quý 4", "published_date": date(2027, 1, 2)}]
    )
    _, report_missing = inspect_and_route_schema_drift(df_missing, news_contract)
    assert report_missing.severity == DriftSeverity.BREAKING
    assert "url" in report_missing.missing_required_columns
    assert "SCHEMA_MISSING_COLUMN:url" in report_missing.reason_codes

    # Lossless widening int32 -> int64 & float32 -> float64 on market_bars MUST be NON_BREAKING
    mkt_contract = load_contract(DATA_CONTRACTS_DIR / "market_bars.yaml")
    df_mkt = pd.DataFrame(
        {
            "symbol": ["VCB"],
            "timeframe": ["1D"],
            "open": pd.Series([90.0], dtype="float32"),
            "high": pd.Series([92.0], dtype="float32"),
            "low": pd.Series([89.0], dtype="float32"),
            "close": pd.Series([91.0], dtype="float32"),
            "volume": pd.Series([1000], dtype="int32"),
        }
    )
    _, report_mkt = inspect_and_route_schema_drift(df_mkt, mkt_contract)
    assert report_mkt.severity == DriftSeverity.NON_BREAKING
    assert set(report_mkt.widened_columns) == {"open", "high", "low", "close", "volume"}
    assert not report_mkt.breaking_type_mismatches

    # Incompatible string, bool, and fractional-for-int are BREAKING
    df_bad_type = df_mkt.copy()
    df_bad_type["close"] = ["not-a-float"]
    df_bad_type["volume"] = [1.5]
    _, report_bad = inspect_and_route_schema_drift(df_bad_type, mkt_contract)
    assert report_bad.severity == DriftSeverity.BREAKING
    assert {"close", "volume"} <= set(report_bad.breaking_type_mismatches)

    df_bool_num = df_mkt.copy()
    df_bool_num["close"] = [True]
    df_bool_num["volume"] = pd.Series([False], dtype="object")
    _, report_bool = inspect_and_route_schema_drift(df_bool_num, mkt_contract)
    assert report_bool.severity == DriftSeverity.BREAKING
    assert {"close", "volume"} <= set(report_bool.breaking_type_mismatches)

    # Full-series date check catches invalid date past row 50
    dates = [date(2027, 1, 2)] * 55 + ["not-a-date"]
    df_late_bad_date = pd.DataFrame(
        [
            {"article_id": f"d{i}", "title": "Vietcombank báo lãi quý 4", "url": "https://cafef.vn/a.chn", "published_date": d}
            for i, d in enumerate(dates)
        ]
    )
    _, report_late = inspect_and_route_schema_drift(df_late_bad_date, news_contract)
    assert report_late.severity == DriftSeverity.BREAKING
    assert "published_date" in report_late.breaking_type_mismatches

    # BREAK_TO_DLQ extra-column mode
    strict_extra = news_contract.model_copy(
        update={"schema_evolution": news_contract.schema_evolution.model_copy(update={"on_extra_column": "BREAK_TO_DLQ"})}
    )
    _, report_strict_extra = inspect_and_route_schema_drift(df_extra.drop(columns=["_extra_fields_json"]), strict_extra)
    assert report_strict_extra.severity == DriftSeverity.BREAKING
    assert any(r.startswith("SCHEMA_EXTRA_COLUMN:") for r in report_strict_extra.reason_codes)


def test_circuit_breaker_boundaries_bool_inf_geometry_coa_null_rate_and_freshness():
    from src.layer2_silver_curation.contracts.contract_evaluator import (
        evaluate_dataframe_against_contract,
    )
    from src.layer2_silver_curation.contracts.contract_schema import (
        ColumnContract,
        DataContract,
        load_contract,
    )

    news_contract = load_contract(DATA_CONTRACTS_DIR / "news_articles.yaml")
    ref_now = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)

    # Small batch: 1/4 bad (25% > 15%) must NOT trip CB or block because 4 < min_batch_size=50
    small_df = pd.DataFrame(
        [
            {
                "article_id": f"s{i}",
                "title": f"Vietcombank cong bo ket qua kinh doanh #{i}",
                "url": None if i == 0 else f"https://cafef.vn/s{i}.chn",
                "published_date": date(2027, 1, 2),
                "published_at": "2027-01-02 08:00:00",
                "image_url": "https://cafefcdn.com/thumb_w/1200/tieu-de-gia" if i == 1 else "https://cafefcdn.com/ok.jpg",
            }
            for i in range(4)
        ]
    )
    res_small = evaluate_dataframe_against_contract(small_df, news_contract, reference_time=ref_now)
    assert res_small.circuit_breaker_tripped is False
    assert res_small.blocked is False
    assert len(res_small.invalid_df) == 1
    assert res_small.invalid_df.iloc[0]["_reason_code"] == "MISSING_SOURCE_URL"
    assert len(res_small.valid_df) == 3
    assert res_small.coerced_null_count == 1
    assert pd.isna(res_small.valid_df[res_small.valid_df["article_id"] == "s1"].iloc[0]["image_url"])

    # Boundary 49 vs 50 rows with 20% bad URLs
    rows_49 = [
        {"article_id": f"b{i}", "title": "Techcombank bao lai truoc thue", "url": None if i < 10 else f"https://cafef.vn/{i}.chn", "published_date": date(2026, (i % 12) + 1, 10), "published_at": "2027-01-02 10:00:00"}
        for i in range(49)
    ]
    r49 = evaluate_dataframe_against_contract(pd.DataFrame(rows_49), news_contract, reference_time=ref_now)
    assert r49.circuit_breaker_tripped is False
    assert r49.blocked is False

    rows_50 = rows_49 + [{"article_id": "b49", "title": "Techcombank bao lai truoc thue", "url": "https://cafef.vn/49.chn", "published_date": date(2026, 5, 10), "published_at": "2027-01-02 10:00:00"}]
    r50 = evaluate_dataframe_against_contract(pd.DataFrame(rows_50), news_contract, reference_time=ref_now)
    assert r50.circuit_breaker_tripped is True
    assert r50.blocked is True

    # Empty DataFrame passes cleanly
    r_empty = evaluate_dataframe_against_contract(small_df.iloc[0:0], news_contract, reference_time=ref_now)
    assert r_empty.blocked is False
    assert len(r_empty.valid_df) == 0

    # Market bars: inf price & OHLCV geometry violations quarantined
    mkt_contract = load_contract(DATA_CONTRACTS_DIR / "market_bars.yaml")
    mkt_df = pd.DataFrame(
        [
            {"symbol": "VCB", "timeframe": "1D", "open": 90.0, "high": 92.0, "low": 89.0, "close": 91.0, "volume": 1000},
            {"symbol": "TCB", "timeframe": "1D", "open": 90.0, "high": 80.0, "low": 85.0, "close": 88.0, "volume": 500},
            {"symbol": "MBB", "timeframe": "1D", "open": float("inf"), "high": float("inf"), "low": 10.0, "close": 20.0, "volume": 100},
        ]
    )
    r_mkt = evaluate_dataframe_against_contract(mkt_df, mkt_contract)
    assert len(r_mkt.valid_df) == 1
    reasons = set(r_mkt.invalid_df["_reason_code"].tolist())
    assert "OHLCV_GEOMETRY_VIOLATION" in reasons
    assert "INVALID_OHLC_PRICE" in reasons

    # Financial statements: forbidden_regex catches legacy CDTS*/KQKD*
    fin_contract = load_contract(DATA_CONTRACTS_DIR / "financial_statements.yaml")
    r_fin = evaluate_dataframe_against_contract(
        pd.DataFrame(
            [
                {"id": "f1", "symbol": "VCB", "item_code": "CDTS_100", "fiscal_year": 2026, "detected_unit_raw": "TY_DONG"},
                {"id": "f2", "symbol": "VCB", "item_code": "BS_001", "fiscal_year": 2026, "detected_unit_raw": "TY_DONG"},
            ]
        ),
        fin_contract,
    )
    assert list(r_fin.invalid_df["_reason_code"]) == ["LEGACY_UNMAPPED_COA_CODE"]

    # Macro: max_null_rate on nullable=true column triggers BLOCK
    macro_contract = load_contract(DATA_CONTRACTS_DIR / "macro_indicators.yaml")
    r_mac = evaluate_dataframe_against_contract(
        pd.DataFrame(
            [
                {"date": "2027-01-01", "vn10y": None, "interbank_on": 4.0, "usd_vnd_vcb_sell": 25000.0},
                {"date": "2027-01-02", "vn10y": 3.0, "interbank_on": 4.1, "usd_vnd_vcb_sell": 25100.0},
            ]
        ),
        macro_contract,
        reference_time=ref_now,
    )
    assert r_mac.blocked is True
    assert any(v.rule_name == "max_null_rate:vn10y" and v.severity == "BLOCK" for v in r_mac.violations)

    # Freshness SLA catches stale, all-NaT, and future timestamps
    r_nat = evaluate_dataframe_against_contract(
        pd.DataFrame([{"article_id": "n1", "title": "Vietcombank bao lai", "url": "https://cafef.vn/n1.chn", "published_date": date(2027, 1, 2), "published_at": "invalid-ts"}]),
        news_contract,
        reference_time=ref_now,
    )
    assert any(v.rule_name == "freshness_sla" and v.observed_value == "ALL_NULL_OR_NAT" for v in r_nat.violations)

    # Macro forward-calendar rows (up to 2027-05-31) must NOT trigger future-date freshness WARN
    r_mac_fwd = evaluate_dataframe_against_contract(
        pd.DataFrame(
            [
                {"date": "2027-01-01", "vn10y": 3.0, "interbank_on": 4.0, "usd_vnd_vcb_sell": 25000.0},
                {"date": "2027-05-31", "vn10y": 3.0, "interbank_on": 4.0, "usd_vnd_vcb_sell": 25000.0},
            ]
        ),
        macro_contract,
        reference_time=ref_now,
    )
    assert not any(v.rule_name == "freshness_sla" for v in r_mac_fwd.violations)

    # Macro with stale past-only date (no fresh row <= ref_now) MUST still emit freshness WARN
    r_mac_stale = evaluate_dataframe_against_contract(
        pd.DataFrame(
            [
                {"date": "2026-12-01", "vn10y": 3.0, "interbank_on": 4.0, "usd_vnd_vcb_sell": 25000.0},
                {"date": "2027-05-31", "vn10y": 3.0, "interbank_on": 4.0, "usd_vnd_vcb_sell": 25000.0},
            ]
        ),
        macro_contract,
        reference_time=ref_now,
    )
    assert any(v.rule_name == "freshness_sla" and float(v.observed_value) > 72.0 for v in r_mac_stale.violations)

    # Explicit bool dtype: string "yes" caught by schema_drift; null on nullable=False triggers column_block:flag
    bool_contract = DataContract(
        contract_version="1.0",
        pillar="macro_indicators",
        owner="test",
        target_silver_table="silver.macro_daily_aligned",
        target_gold_table="gold.fact_macro_daily",
        primary_key=["flag"],
        columns=[ColumnContract(name="flag", dtype="bool", nullable=False, policy="BLOCK")],
    )
    r_bool_type = evaluate_dataframe_against_contract(pd.DataFrame([{"flag": "yes"}]), bool_contract)
    assert r_bool_type.blocked is True
    assert any(v.rule_name == "schema_drift" for v in r_bool_type.violations)
    assert "SCHEMA_TYPE_MISMATCH:flag" in r_bool_type.drift_report.reason_codes

    r_bool_null = evaluate_dataframe_against_contract(pd.DataFrame([{"flag": True}, {"flag": None}]), bool_contract)
    assert r_bool_null.blocked is True
    assert any(v.rule_name == "column_block:flag" for v in r_bool_null.violations)


def test_distribution_guard_boundaries_and_derived_year_grouping():
    from src.layer2_silver_curation.contracts.contract_evaluator import (
        evaluate_dataframe_against_contract,
    )
    from src.layer2_silver_curation.contracts.contract_schema import load_contract

    ir_contract = load_contract(DATA_CONTRACTS_DIR / "ir_filings.yaml")
    sha_ok = "a" * 64

    # 99 rows (< min_group_size=100) all on Jan 1 must NOT trigger guard
    rows_99 = [
        {"ingestion_id": f"ir_{i}", "ticker": "VCB", "published_date": date(2026, 1, 1), "sha256_checksum": sha_ok, "fiscal_year": 2026}
        for i in range(99)
    ]
    assert evaluate_dataframe_against_contract(pd.DataFrame(rows_99), ir_contract).blocked is False

    # 120 rows with 90% clustered on 2026-01-01 MUST trigger BLOCK
    rows_120 = [
        {"ingestion_id": f"ir_{i}", "ticker": "VCB", "published_date": date(2026, 1, 1) if i < 108 else date(2026, (i % 11) + 2, 10), "sha256_checksum": sha_ok, "fiscal_year": 2026}
        for i in range(120)
    ]
    res = evaluate_dataframe_against_contract(pd.DataFrame(rows_120), ir_contract)
    assert res.blocked is True
    assert any(v.rule_name == "single_date_fallback_guard" and v.severity == "BLOCK" for v in res.violations)

    # Derived `group_by="year"` on news_articles catches synthetic clustering
    news_contract = load_contract(DATA_CONTRACTS_DIR / "news_articles.yaml")
    news_120 = [
        {
            "article_id": f"nw_{i}",
            "title": "Vietcombank bao lai truoc thue quy",
            "url": f"https://cafef.vn/nw_{i}.chn",
            "published_date": date(2026, 1, 1) if i < 100 else date(2026, (i % 11) + 2, 5),
        }
        for i in range(120)
    ]
    res_news = evaluate_dataframe_against_contract(pd.DataFrame(news_120), news_contract)
    assert res_news.blocked is True
    assert any(v.rule_name == "single_date_fallback_guard" for v in res_news.violations)


def test_versioned_dlq_store_multibyte_truncation_null_pk_and_ledger_state(tmp_path: Path):
    from src.layer2_silver_curation.contracts.dlq_store import VersionedDLQStore

    store = VersionedDLQStore(tmp_path / "dlq_v2")
    # Multibyte Vietnamese + 4-byte emoji + escaped quotes > 65,536 UTF-8 bytes
    huge_vn = 'Ngân hàng Việt Nam báo lãi kỷ lục 🚀 "tăng trưởng" ' * 2000
    rows = pd.DataFrame(
        [
            {
                "article_id": "a1",
                "url": None,
                "_source_url": "https://cafef.vn/a1.chn",
                "title": "Vietcombank báo lãi kỷ lục",
                "body": huge_vn,
                "_reason_code": "MISSING_SOURCE_URL",
            },
            {
                "article_id": "a2",
                "url": None,
                "_source_url": "https://cafef.vn/a2.chn",
                "title": "Techcombank tăng vốn điều lệ",
                "body": "short",
                "_reason_code": "MISSING_SOURCE_URL",
            },
            # Two DISTINCT rows with missing PK (`article_id=None`) must NOT collide!
            {
                "article_id": None,
                "url": None,
                "title": "Missing PK row one",
                "body": "first",
                "_reason_code": "MISSING_ARTICLE_ID",
            },
            {
                "article_id": None,
                "url": None,
                "title": "Missing PK row two",
                "body": "second",
                "_reason_code": "MISSING_ARTICLE_ID",
            },
        ]
    )
    enq = store.enqueue_dlq_rows(
        pillar="news_articles",
        contract_version="1.0",
        rows_df=rows,
        pk_cols=("article_id",),
        default_reason="MISSING_SOURCE_URL",
        source_batch_id="batch-1",
    )
    assert enq == 4

    # Re-enqueueing exact same rows deduplicates by dlq_id so pending stays 4
    store.enqueue_dlq_rows(
        pillar="news_articles",
        contract_version="1.0",
        rows_df=rows,
        pk_cols=("article_id",),
        default_reason="MISSING_SOURCE_URL",
        source_batch_id="batch-1",
    )
    pending = store.read_pending_dlq(pillar="news_articles")
    assert len(pending) == 4

    a1_row = pending[pending["record_key"] == "a1"].iloc[0]
    raw_json = str(a1_row["raw_payload_json"])
    assert len(raw_json.encode("utf-8")) <= 65_536
    assert bool(a1_row["payload_truncated"]) is True
    parsed_a1 = json.loads(raw_json)
    assert parsed_a1["_truncated"] is True
    assert parsed_a1["_original_bytes"] > 65_536
    # Scalar PK and recovery URL must survive truncation of `body`
    assert parsed_a1["article_id"] == "a1"
    assert parsed_a1["_source_url"] == "https://cafef.vn/a1.chn"

    for pq in (tmp_path / "dlq_v2").rglob("*.parquet"):
        assert pq.name.startswith("quarantine_")

    # Recording REPLAYED outcome removes a1 from pending view
    store.record_replay_outcomes(
        replay_run_id="run-1",
        pillar="news_articles",
        outcomes=[{"dlq_id": a1_row["dlq_id"], "outcome": "REPLAYED", "detail_msg": "ok"}],
    )
    pending_after = store.read_pending_dlq(pillar="news_articles")
    assert len(pending_after) == 3
    assert "a1" not in set(pending_after["record_key"])
    assert store.summarize_dlq()["news_articles"]["total_pending"] == 3
