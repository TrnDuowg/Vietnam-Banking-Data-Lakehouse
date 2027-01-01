# -*- coding: utf-8 -*-
"""
tests/unit/test_macro_collector.py
----------------------------------
Unit tests for MacroCollector, rate limit snapshot guards, Vietcombank XML parser,
and 10-field Audit Envelope compliance (CONTRACT-BRZ-001).
"""
import tempfile
import uuid
from pathlib import Path
import pandas as pd
import pytest

from src.layer1_bronze_ingestion.macro_collector import MacroCollector


@pytest.fixture
def temp_dirs():
    with tempfile.TemporaryDirectory() as landing_tmp, tempfile.TemporaryDirectory() as bronze_tmp:
        yield Path(landing_tmp), Path(bronze_tmp)


def test_tradingview_feed_local_snapshot_guard(temp_dirs):
    """Verify local snapshot Parquet is created on first fetch and reused on subsequent calls."""
    landing_dir, bronze_dir = temp_dirs
    collector = MacroCollector(landing_dir=landing_dir, bronze_dir=bronze_dir)

    mock_df = pd.DataFrame([
        {"reference_date": "2026-04-10", "value": 2.85},
        {"reference_date": "2026-04-11", "value": 2.87},
        {"reference_date": "2026-04-12", "value": 2.90},
    ])

    # First fetch: passes mock data and saves snapshot
    df1 = collector.fetch_tradingview_bond_candles(
        indicator_code="VN10Y",
        start_date="2026-04-10",
        end_date="2026-04-12",
        mock_data=mock_df
    )
    assert len(df1) == 3
    snapshot_path = collector.get_snapshot_path("VN10Y", "1D")
    assert snapshot_path.exists(), "Snapshot Parquet must be persisted in landing zone"

    # Second fetch without mock data: should load directly from snapshot without hitting network
    df2 = collector.fetch_tradingview_bond_candles(
        indicator_code="VN10Y",
        start_date="2026-04-10",
        end_date="2026-04-11",
        force_refresh=False
    )
    assert len(df2) == 2
    assert df2["value"].tolist() == [2.85, 2.87]


def test_vietcombank_xml_parser(temp_dirs):
    """Verify XML parsing of Vietcombank daily exchange rate feed."""
    landing_dir, bronze_dir = temp_dirs
    collector = MacroCollector(landing_dir=landing_dir, bronze_dir=bronze_dir)

    sample_xml = """<?xml version="1.0" encoding="utf-8" ?>
    <ExrateList>
        <DateTime>20/04/2026 09:15:30</DateTime>
        <Exrate CurrencyCode="USD" CurrencyName="DO LA MY" Buy="25,100" Transfer="25,130" Sell="25,470" />
        <Exrate CurrencyCode="EUR" CurrencyName="EURO" Buy="27,100" Transfer="27,200" Sell="27,850" />
    </ExrateList>
    """

    records = collector.parse_vietcombank_xml(sample_xml)
    assert len(records) == 2
    usd_rec = next(r for r in records if r["currency_code"] == "USD")
    assert usd_rec["buy"] == 25100.0
    assert usd_rec["transfer"] == 25130.0
    assert usd_rec["sell"] == 25470.0

    df_usd = collector.fetch_vietcombank_usd_rates(xml_override=sample_xml)
    assert len(df_usd) == 1
    assert df_usd["indicator_code"].iloc[0] == "USD_VND_VCB_SELL"
    assert df_usd["value"].iloc[0] == 25470.0
    assert df_usd["reference_date"].iloc[0] == "2026-04-20"


def test_10_field_audit_envelope_contract(temp_dirs):
    """Verify strictly attaches all 10 Audit Envelope fields per CONTRACT-BRZ-001."""
    landing_dir, bronze_dir = temp_dirs
    collector = MacroCollector(landing_dir=landing_dir, bronze_dir=bronze_dir)

    raw_df = pd.DataFrame([
        {
            "indicator_code": "VN10Y",
            "reference_date": "2026-04-20",
            "value": 2.85,
            "effective_date": "2026-04-20",
            "source_tier": "OUTRIGHT_MATCH",
        }
    ])

    enveloped = collector.attach_audit_envelope(
        df=raw_df,
        source_name="tradingview_hnx",
        source_url="https://services.entrade.com.vn/chart-api/v2/ohlcs/stock",
        batch_id="MACRO_BATCH_20260420_01",
        target_scope="VN10Y",
        http_status=200
    )

    required_fields = [
        "_id",
        "_source",
        "_source_url",
        "_ingested_at",
        "_schema_version",
        "_payload_hash",
        "batch_id",
        "target_scope",
        "checksum_md5",
        "http_status",
    ]
    for field in required_fields:
        assert field in enveloped.columns, f"Missing Audit Envelope field: {field}"

    # Verify field properties
    rec = enveloped.iloc[0]
    assert len(rec["_id"]) == 36  # UUID v4 length
    assert rec["_source"] == "tradingview_hnx"
    assert rec["_schema_version"] == "v1.0.0"
    assert len(rec["_payload_hash"]) == 64  # SHA-256
    assert len(rec["checksum_md5"]) == 32  # MD5
    assert rec["batch_id"] == "MACRO_BATCH_20260420_01"
    assert rec["target_scope"] == "VN10Y"
    assert rec["http_status"] == 200


def test_partitioned_parquet_storage(temp_dirs):
    """Verify physical partition layout for sovereign bonds and FX rates."""
    landing_dir, bronze_dir = temp_dirs
    collector = MacroCollector(landing_dir=landing_dir, bronze_dir=bronze_dir)

    raw_df = pd.DataFrame([
        {
            "indicator_code": "VN10Y",
            "reference_date": "2025-12-31",
            "value": 2.75,
            "effective_date": "2025-12-31",
            "source_tier": "OUTRIGHT_MATCH",
        },
        {
            "indicator_code": "VN10Y",
            "reference_date": "2026-01-05",
            "value": 2.80,
            "effective_date": "2026-01-05",
            "source_tier": "OUTRIGHT_MATCH",
        },
    ])
    enveloped = collector.attach_audit_envelope(raw_df, source_name="hnx", source_url="hnx.vn")
    saved_files = collector.save_partitioned_parquet(enveloped, category="gov_bonds")

    assert len(saved_files) == 2
    # Verify year-based partitioning
    assert any("year=2025" in p for p in saved_files)
    assert any("year=2026" in p for p in saved_files)
    assert any("tenor=10Y" in p for p in saved_files)


def test_wichart_interbank_parser_and_snapshot(temp_dirs, monkeypatch):
    """Verify WiChart secondary interbank feed parser extracts VNIBOR_ON and VNIBOR_1W with snapshot caching."""
    landing_dir, bronze_dir = temp_dirs
    collector = MacroCollector(landing_dir=landing_dir, bronze_dir=bronze_dir)

    sample_payload = {
        "chart": {
            "series": [
                {
                    "name": "LS qua đêm liên ngân hàng",
                    "data": [[1795971600000, 5.91], [1796058000000, 7.4]],
                },
                {
                    "name": "LS liên ngân hàng kỳ hạn 1 tuần",
                    "data": [[1795971600000, 6.36], [1796058000000, 7.2]],
                },
            ]
        }
    }

    import json
    from src.layer1_bronze_ingestion import filing_downloader

    class FakeResp:
        status_code = 200
        is_redirect = False
        is_permanent_redirect = False
        headers = {"Content-Type": "application/json"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_content(self, chunk_size=65536):
            yield json.dumps(sample_payload).encode("utf-8")

    monkeypatch.setattr(filing_downloader, "validate_public_http_url", lambda _u: None)
    monkeypatch.setattr(collector.session, "get", lambda *args, **kwargs: FakeResp())
    df = collector.fetch_wichart_interbank_rates(force_refresh=True)
    assert not df.empty
    assert set(df["indicator_code"].unique()) == {"VNIBOR_ON", "VNIBOR_1W"}
    on_vals = sorted(df[df["indicator_code"] == "VNIBOR_ON"]["value"].tolist())
    assert on_vals == [5.91, 7.4]
    assert (landing_dir / "WICHART_INTERBANK_1D.parquet").exists()


def test_worldbank_credit_to_gdp_is_not_mislabeled_as_credit_growth_ytd(temp_dirs, monkeypatch):
    """FS.AST.PRVT.GD.ZS (% of GDP) must map to CREDIT_TO_GDP_PCT (PERCENT_GDP), never CREDIT_GROWTH_YTD."""
    from src.layer2_silver_curation.macro_curator import curate_silver_macro_from_bronze

    landing_dir, bronze_dir = temp_dirs
    collector = MacroCollector(landing_dir=landing_dir, bronze_dir=bronze_dir)

    import json
    from src.layer1_bronze_ingestion import filing_downloader

    class FakeWBResp:
        is_redirect = False
        is_permanent_redirect = False
        headers = {"Content-Type": "application/json"}

        def __init__(self, url: str):
            self.status_code = 200
            self.url = url

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def json(self):
            if "FS.AST.PRVT.GD.ZS" in self.url:
                return [
                    {"page": 1},
                    [
                        {"date": "2004", "value": 58.72},
                        {"date": "2022", "value": 124.96},
                    ],
                ]
            if "FM.LBL.BMNY.ZG" in self.url:
                return [{"page": 1}, [{"date": "2022", "value": 5.68}]]
            return [{"page": 1}, [{"date": "2022", "value": 3.15}]]

        def iter_content(self, chunk_size=65536):
            yield json.dumps(self.json()).encode("utf-8")

    monkeypatch.setattr(filing_downloader, "validate_public_http_url", lambda _u: None)
    monkeypatch.setattr(collector.session, "get", lambda url, **kwargs: FakeWBResp(url))
    df_wb = collector.fetch_worldbank_macro_series(force_refresh=True)

    assert "CREDIT_GROWTH_YTD" not in set(df_wb["indicator_code"].unique())
    gdp_rows = df_wb[df_wb["indicator_code"] == "CREDIT_TO_GDP_PCT"]
    assert len(gdp_rows) == 2
    assert set(gdp_rows["unit"].unique()) == {"PERCENT_GDP"}
    assert gdp_rows["value"].max() == 124.96

    # Verify cached snapshot normalization also renames legacy mislabeled CREDIT_GROWTH_YTD rows
    legacy_df = pd.DataFrame([
        {
            "indicator_code": "CREDIT_GROWTH_YTD",
            "reference_date": "2005-01-28",
            "value": 58.72,
            "effective_date": "2005-01-28",
            "source_tier": "WORLDBANK_IMF",
            "unit": "PERCENT_PA",
        },
        {
            "indicator_code": "CREDIT_GROWTH_YTD",
            "reference_date": "2023-01-28",
            "value": 124.96,
            "effective_date": "2023-01-28",
            "source_tier": "WORLDBANK_IMF",
            "unit": "PERCENT_PA",
        },
    ])
    legacy_df.to_parquet(landing_dir / "WORLDBANK_VNM_MACRO.parquet", index=False)
    cached_fixed = collector.fetch_worldbank_macro_series(force_refresh=False)
    assert "CREDIT_GROWTH_YTD" not in set(cached_fixed["indicator_code"].unique())
    assert set(cached_fixed["indicator_code"].unique()) == {"CREDIT_TO_GDP_PCT"}
    assert set(cached_fixed["unit"].unique()) == {"PERCENT_GDP"}

    # Verify Silver curation keeps PERCENT_GDP out of quarantine and does not forward-fill 58.72 into credit_growth_ytd
    cal_dates = pd.Series(pd.date_range("2026-12-01", "2026-12-05", freq="D"))
    silver_df, quarantine_df = curate_silver_macro_from_bronze(df_wb, cal_dates)
    assert quarantine_df.empty, f"Unexpected quarantined rows: {quarantine_df}"
    assert silver_df["credit_growth_ytd"].isna().all(), (
        f"credit_growth_ytd must be NULL without genuine YTD feed, got: {silver_df['credit_growth_ytd'].tolist()}"
    )


def test_fetch_wichart_interbank_on_with_date_uses_real_vn_effective_date(monkeypatch):
    """Wichart returns descending [ts_ms, value] points; effective_date must be UTC+7, never today's date."""
    from datetime import date
    from src.layer1_bronze_ingestion import macro_collector
    from src.layer2_silver_curation.macro_curator import apply_daily_macro_overlay

    # 1798477200000 ms == 2026-12-28T17:00:00Z == 2026-12-29 00:00:00 ICT (UTC+7)
    fake_payload = {
        "titleIndex": ["0.49"],
        "chart": {
            "series": [
                {
                    "name": "LS qua đêm liên ngân hàng",
                    "data": [
                        [1798477200000, 0.49],
                        [1798390800000, 1.61],
                    ],
                },
                {
                    "name": "LS liên ngân hàng kỳ hạn 1 tuần",
                    "data": [[1798477200000, 1.15]],
                },
            ]
        },
    }

    class FakeResp:
        status_code = 200

        def json(self):
            return fake_payload

    monkeypatch.setattr(macro_collector.requests, "get", lambda *a, **kw: FakeResp())
    ib_date, ib_val = macro_collector.fetch_wichart_interbank_on_with_date()
    assert ib_date == "2026-12-29"
    assert ib_val == 0.49
    assert macro_collector.fetch_wichart_interbank_on() == 0.49

    # Verify overlay stamps starting at ib_date (2026-12-29), leaving 2026-12-28 intact
    base = pd.DataFrame([
        {"date": "2026-12-28", "date_key": 20261228, "year": 2026, "quarter": 4, "month": 12, "is_trading_day": 1, "interbank_on": 1.61, "usd_vnd_vcb_sell": 26100.0, "usd_vnd_central": 25900.0, "usd_vnd_spread": 200.0, "_aligned_at": "t0"},
        {"date": "2026-12-29", "date_key": 20261229, "year": 2026, "quarter": 4, "month": 12, "is_trading_day": 1, "interbank_on": 1.61, "usd_vnd_vcb_sell": 26100.0, "usd_vnd_central": 25900.0, "usd_vnd_spread": 200.0, "_aligned_at": "t0"},
        {"date": "2026-12-30", "date_key": 20261230, "year": 2026, "quarter": 4, "month": 12, "is_trading_day": 1, "interbank_on": 1.61, "usd_vnd_vcb_sell": 26100.0, "usd_vnd_central": 25900.0, "usd_vnd_spread": 200.0, "_aligned_at": "t0"},
        {"date": "2026-12-31", "date_key": 20261231, "year": 2026, "quarter": 4, "month": 12, "is_trading_day": 1, "interbank_on": 1.61, "usd_vnd_vcb_sell": 26100.0, "usd_vnd_central": 25900.0, "usd_vnd_spread": 200.0, "_aligned_at": "t0"},
    ])
    cal = pd.DataFrame({"date_id": base["date"], "is_trading_day": base["is_trading_day"]})
    _, g_out, _ = apply_daily_macro_overlay(
        base, base, calendar_df=cal, target_end=date(2026, 12, 31),
        interbank_on=ib_val, interbank_date=ib_date, today_str="2026-12-31",
    )
    by_dt = g_out.set_index("date")["interbank_on"].to_dict()
    assert by_dt["2026-12-28"] == 1.61
    assert by_dt["2026-12-29"] == 0.49
    assert by_dt["2026-12-30"] == 0.49
    assert by_dt["2026-12-31"] == 0.49


