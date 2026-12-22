# -*- coding: utf-8 -*-
"""
tests/unit/test_macro_api_endpoints.py
--------------------------------------
Unit test suite for FastAPI Macro & Sovereign Yield endpoints and unlocked SECTOR news feed.
Contracts:
- SPEC_05: Route /macro (Macro & Yield Cockpit) and Decoupled Dual-Plane Portals
- SPEC_10: Macro Factors & Monetary Policy Spec (SSOT)
- View 10: fact_macro_daily
"""
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient

from src.serving.api import app

client = TestClient(app)


def test_api_macro_indicators_endpoint():
    """Verify /api/macro/indicators returns full daily macro indicators from View 10."""
    res = client.get("/api/macro/indicators?limit=30")
    assert res.status_code == 200
    data = res.json()
    assert data["total_records"] > 0
    assert len(data["records"]) <= 30

    latest = data["latest"]
    assert latest is not None
    expected_fields = [
        "date", "date_key", "vn01y", "vn02y", "vn05y", "vn10y",
        "yield_slope_10_2", "is_yield_inverted", "slope_confidence",
        "refinancing_rate", "interbank_on", "usd_vnd_central", "usd_vnd_vcb_sell"
    ]
    for f in expected_fields:
        assert f in latest, f"Missing macro field in latest record: {f}"

    # Verify date filtering
    res_filtered = client.get("/api/macro/indicators?start_date=2026-01-01&end_date=2026-06-30&limit=500")
    assert res_filtered.status_code == 200
    data_filtered = res_filtered.json()
    for rec in data_filtered["records"]:
        assert "2026-01-01" <= rec["date"] <= "2026-06-30"


def test_api_macro_indicators_latest_matches_newest_date():
    """Verify latest field in /api/macro/indicators always reflects the newest chronological record."""
    res = client.get("/api/macro/indicators?limit=5")
    assert res.status_code == 200
    data = res.json()
    records = data["records"]
    assert len(records) >= 2
    newest_date = max(r["date"] for r in records)
    assert data["latest"]["date"] == newest_date


def test_api_macro_yield_curve_endpoint():
    """Verify /api/macro/yield-curve returns structured 5-tenor curve with slope and flags."""
    res = client.get("/api/macro/yield-curve")
    assert res.status_code == 200
    data = res.json()
    assert "date" in data
    assert "slope_10_2" in data
    assert "is_inverted" in data
    assert "slope_confidence" in data
    assert "regime" in data

    curve = data["curve"]
    assert len(curve) == 5
    tenor_labels = [p["tenor"] for p in curve]
    assert tenor_labels == ["1Y", "2Y", "3Y", "5Y", "10Y"]

    tenor_years = [p["tenor_years"] for p in curve]
    assert tenor_years == [1.0, 2.0, 3.0, 5.0, 10.0]

    for pt in curve:
        assert pt["yield_pct"] > 0
        assert pt["source_tier"] in ("OUTRIGHT_MATCH", "HNX_SPOT_CURVE", "LOCF_FALLBACK", "HNX_TRADINGVIEW")


def test_api_macro_kpis_endpoint():
    """Verify /api/macro/kpis returns the 4 core macro KPI cards per SPEC_05."""
    res = client.get("/api/macro/kpis")
    assert res.status_code == 200
    data = res.json()
    assert "as_of_date" in data
    kpis = data["kpis"]
    assert len(kpis) == 4

    codes = [k["indicator_code"] for k in kpis]
    assert codes == ["SBV_REFINANCING", "VNIBOR_ON", "USD_VND_CENTRAL", "VN10Y"]

    for k in kpis:
        assert k["current_value"] > 0
        assert k["unit"] in ("%", "VND")
        assert k["status_badge"] is not None


def test_api_news_sector_macro_unlocked():
    """Verify macro news feed is unlocked with symbol=SECTOR and topic=SBV_MONETARY_POLICY."""
    # 1. Query pure macro news by symbol=SECTOR
    res_sector = client.get("/api/news?symbol=SECTOR&limit=10")
    assert res_sector.status_code == 200
    data_sector = res_sector.json()
    assert data_sector["total_count"] > 1000
    assert len(data_sector["articles"]) > 0
    for art in data_sector["articles"]:
        assert art["symbol"] == "SECTOR"

    # 2. Query monetary policy news by topic
    res_policy = client.get("/api/news?topic=SBV_MONETARY_POLICY&limit=10")
    assert res_policy.status_code == 200
    data_policy = res_policy.json()
    assert data_policy["total_count"] > 1000
    assert len(data_policy["articles"]) > 0

    # 3. Query bank news with include_macro=true
    res_vcb = client.get("/api/news?symbol=VCB&include_macro=true&limit=100")
    assert res_vcb.status_code == 200
    data_vcb = res_vcb.json()
    symbols = {art["symbol"] for art in data_vcb["articles"]}
    assert "VCB" in symbols
    assert "SECTOR" in symbols


def test_api_macro_indicators_column_filtering():
    """Verify /api/macro/indicators filters dynamic column subset and rejects invalid indicators."""
    # 1. Request specific indicator subset: vn10y and usd_vnd_central
    res = client.get("/api/macro/indicators?indicators=vn10y,usd_vnd_central&limit=10")
    assert res.status_code == 200
    data = res.json()
    assert data["selected_indicators"] == ["vn10y", "usd_vnd_central"]
    assert len(data["records"]) <= 10

    sample = data["records"][0]
    assert sample["date"] is not None
    assert sample["date_key"] is not None
    assert sample["vn10y"] is not None
    assert sample["usd_vnd_central"] is not None
    # Unrequested columns must be None
    assert sample["cpi_yoy"] is None
    assert sample["interbank_3m"] is None
    assert sample["omo_rate"] is None

    # 2. Reject unauthorized or malicious column names
    res_invalid = client.get("/api/macro/indicators?indicators=vn10y,DROP_TABLE;--")
    assert res_invalid.status_code == 400
    assert "Chỉ tiêu không hợp lệ" in res_invalid.json()["detail"]


def test_api_macro_cache_invalidation_and_sync():
    """Verify cache invalidation endpoint requires admin API Key, flushes active memory cache, and updates sync epoch."""
    # 1. Reject unauthenticated or wrong key requests with 401
    res_no_key = client.post("/api/macro/cache/invalidate")
    assert res_no_key.status_code == 401
    assert "Yêu cầu Admin API Key" in res_no_key.json()["detail"]

    res_bad_key = client.post("/api/macro/cache/invalidate", headers={"X-API-Key": "wrong-key-123"})
    assert res_bad_key.status_code == 401

    # 2. Prime cache
    client.get("/api/macro/indicators?limit=5")
    client.get("/api/macro/yield-curve")
    client.get("/api/macro/kpis")

    # 3. Invalidate cache via POST endpoint with valid Admin API Key
    from unittest.mock import patch
    admin_key = "test-admin-key-2026"
    with patch("src.serving.routers.dependencies.ADMIN_API_KEY", admin_key):
        res_flush = client.post("/api/macro/cache/invalidate", headers={"X-API-Key": admin_key})
        assert res_flush.status_code == 200
    flush_data = res_flush.json()
    assert flush_data["status"] == "ok"
    assert flush_data["invalidated_keys"] >= 1
    assert "timestamp" in flush_data


def test_cross_process_cache_sync_epoch():
    """Verify that calling invalidate_macro_cache updates the cross-process epoch marker and triggers cross-worker cache flush."""
    from src.serving.components.data_loader import (
        _SafeTTLCache,
        invalidate_macro_cache,
        get_macro_cache_epoch,
        MACRO_CACHE_EPOCH_FILE
    )

    # 1. Prime a mock second worker cache
    worker2_cache = _SafeTTLCache(maxsize=128, default_ttl=300.0)
    worker2_cache.set(("load_macro_indicators", ("2026-01-01",), ()), {"test": 123})
    assert worker2_cache.get(("load_macro_indicators", ("2026-01-01",), ())) is not None

    # 2. Worker 1 triggers invalidation
    initial_epoch = get_macro_cache_epoch()
    invalidate_macro_cache()
    new_epoch = get_macro_cache_epoch()
    assert new_epoch >= initial_epoch
    assert MACRO_CACHE_EPOCH_FILE.exists()

    # 3. Worker 2 checks epoch and invalidates its stale entry
    worker2_cache.sync_with_shared_epoch(new_epoch, prefixes=["load_macro_indicators", "load_yield_curve", "load_macro_kpis"])
    assert worker2_cache.get(("load_macro_indicators", ("2026-01-01",), ())) is None


def test_api_macro_endpoints_exclude_future_locf_calendar_tail():
    """Verify macro endpoints cap default queries at today (ICT) instead of leaking
    future calendar LOCF rows up to 2027-05-31 that flatten the 30-day sparkline."""
    from src.serving.components.data_loader import invalidate_macro_cache
    invalidate_macro_cache()
    today_ict = datetime.now(timezone(timedelta(hours=7))).date().isoformat()

    # 1. /api/macro/indicators?limit=30 must not return future 2027 LOCF tail
    res_ind = client.get("/api/macro/indicators?limit=30")
    assert res_ind.status_code == 200
    ind_data = res_ind.json()
    records = ind_data["records"]
    assert len(records) == 30

    latest = ind_data["latest"]
    assert latest["date"] <= today_ict, f"Future LOCF calendar date leaked into latest: {latest['date']}"
    assert (
        latest.get("usd_vnd_central") is not None
        or latest.get("usd_vnd_vcb_sell") is not None
        or latest.get("interbank_on") is not None
        or (latest.get("vn02y_locf_lag_days") or 0) == 0
    )

    interbank_vals = [r["interbank_on"] for r in records if r.get("interbank_on") is not None]
    assert len(interbank_vals) == 30
    assert min(interbank_vals) < max(interbank_vals), (
        f"30-day interbank_on series is flat ({min(interbank_vals)} == {max(interbank_vals)}) due to LOCF tail!"
    )
    assert len(set(interbank_vals)) >= 10

    # 2. /api/macro/kpis must report as_of_date at latest observed/current ICT boundary
    res_kpis = client.get("/api/macro/kpis")
    assert res_kpis.status_code == 200
    kpis_data = res_kpis.json()
    assert kpis_data["as_of_date"] == latest["date"]
    assert kpis_data["as_of_date"] <= today_ict

    # 3. /api/macro/yield-curve default (no date param) must also cap at the same boundary
    res_yc = client.get("/api/macro/yield-curve")
    assert res_yc.status_code == 200
    yc_data = res_yc.json()
    assert yc_data["date"] == latest["date"]
    assert yc_data["date"] <= today_ict


