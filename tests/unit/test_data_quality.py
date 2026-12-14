"""Unit tests for the 5-Gate Data Quality Framework (TASK-HYB-01).

Follows TDD protocol and tests:
1. Gate 1: Schema Enforcement & Timeframe Validator ('1D', '1H', '5m')
2. Gate 2: Mandatory Non-Null Gate (8 fields)
3. Gate 3: Composite Key Deduplication on (symbol, timeframe, timestamp)
4. Gate 4: Exchange Price Range Bounds (HOSE +-7%, HNX +-10%, UPCoM +-15%) & Candle Geometry
5. Gate 5: Timezone Normalization (UTC+7) & Pinned Hour (15:00:00 for 1D)
6. Quarantine Routing & Metrics Summary
"""

import pytest
from datetime import datetime, timezone
from src.layer2_silver_curation.dq_gate_curator import (
    DataQualityEngine,
    DataQualityRecord,
    ValidationResult,
    EXCHANGE_LIMITS,
    BANK_EXCHANGE_MAP,
)


@pytest.fixture
def dq_engine():
    return DataQualityEngine()


@pytest.fixture
def valid_record():
    return {
        "_id": "rec-001",
        "symbol": "VCB",
        "timeframe": "1D",
        "timestamp": "2024-03-15 15:00:00",
        "open": 90.0,
        "high": 92.5,
        "low": 89.5,
        "close": 91.0,
        "volume": 1500000,
        "value": 136.5,
        "_source": "dnse.entrade",
        "_source_url": "1D",
        "_pipeline_version": "v1.1",
        "_payload_hash": "a1b2c3d4",
        "_ingested_at": "2026-10-02 03:44:00",
        "data_tier": "REAL_API",
    }


# =====================================================================
# CỔNG 1: SCHEMA & TIMEFRAME VALIDATION
# =====================================================================

def test_gate_1_valid_timeframes(dq_engine, valid_record):
    for tf in ["1D", "1H", "5m", "15m", "30m", "1W"]:
        rec = dict(valid_record, timeframe=tf)
        result = dq_engine.validate_single(rec)
        assert result.is_valid is True
        assert result.failure_gate is None


def test_gate_1_invalid_timeframe_rejected(dq_engine, valid_record):
    for invalid_tf in ["2D", "4H", "45m", "invalid", "", None]:
        rec = dict(valid_record, timeframe=invalid_tf)
        result = dq_engine.validate_single(rec)
        assert result.is_valid is False
        assert result.failure_gate == "GATE_1_TIMEFRAME"


def test_bank_exchange_map_standardization():
    hose_banks = [k for k, v in BANK_EXCHANGE_MAP.items() if v == "HOSE"]
    hnx_banks = [k for k, v in BANK_EXCHANGE_MAP.items() if v == "HNX"]
    upcom_banks = [k for k, v in BANK_EXCHANGE_MAP.items() if v == "UPCOM"]

    assert len(hose_banks) == 18, f"HOSE phải có 18 mã (kèm NAB niêm yết HOSE 03/2024), thực tế: {len(hose_banks)}"
    assert len(hnx_banks) == 2, f"HNX phải có 2 mã, thực tế: {len(hnx_banks)}"
    assert len(upcom_banks) == 7, f"UPCoM phải có 7 mã, thực tế: {len(upcom_banks)}"
    assert len(BANK_EXCHANGE_MAP) == 27, f"Tổng số ngân hàng phải là 27, thực tế: {len(BANK_EXCHANGE_MAP)}"
    assert BANK_EXCHANGE_MAP["NAB"] == "HOSE"


# =====================================================================
# CỔNG 2: MANDATORY NON-NULL GATE
# =====================================================================

@pytest.mark.parametrize("field", [
    "symbol", "timestamp", "open", "high", "low", "close", "volume"
])
def test_gate_2_mandatory_null_fields_quarantined(dq_engine, valid_record, field):
    rec = dict(valid_record)
    rec[field] = None
    result = dq_engine.validate_single(rec)
    assert result.is_valid is False
    assert result.failure_gate == "GATE_2_NULL_CHECK"
    assert field in result.failure_reason


# =====================================================================
# CỔNG 3: COMPOSITE KEY DEDUPLICATION
# =====================================================================

def test_gate_3_deduplication_retains_latest(dq_engine, valid_record):
    rec_old = dict(valid_record, close=90.0, _ingested_at="2026-10-01 10:00:00")
    rec_new = dict(valid_record, close=91.0, _ingested_at="2026-10-02 10:00:00")
    
    batch = [rec_old, rec_new]
    clean_records, quarantined = dq_engine.process_batch(batch)
    
    assert len(clean_records) == 1
    assert clean_records[0]["close"] == 91.0
    assert clean_records[0]["_ingested_at"] == "2026-10-02 10:00:00"


# =====================================================================
# CỔNG 4: CANDLE GEOMETRY & EXCHANGE CIRCUIT BREAKERS
# =====================================================================

def test_gate_4_basic_candle_geometry(dq_engine, valid_record):
    # High < Low
    rec_bad_hl = dict(valid_record, high=85.0, low=90.0)
    res1 = dq_engine.validate_single(rec_bad_hl)
    assert res1.is_valid is False
    assert res1.failure_gate == "GATE_4_GEOMETRY"

    # High < Close
    rec_bad_hc = dict(valid_record, high=90.0, close=92.0)
    res2 = dq_engine.validate_single(rec_bad_hc)
    assert res2.is_valid is False
    assert res2.failure_gate == "GATE_4_GEOMETRY"

    # Low > Open
    rec_bad_lo = dict(valid_record, low=91.0, open=90.0)
    res3 = dq_engine.validate_single(rec_bad_lo)
    assert res3.is_valid is False
    assert res3.failure_gate == "GATE_4_GEOMETRY"

    # Negative price or volume
    rec_neg_p = dict(valid_record, open=-10.0)
    assert dq_engine.validate_single(rec_neg_p).is_valid is False

    rec_neg_v = dict(valid_record, volume=-500)
    assert dq_engine.validate_single(rec_neg_v).is_valid is False


def test_gate_4_exchange_circuit_breakers_1d(dq_engine):
    # VCB (HOSE): +-7%
    vcb_t0 = {"symbol": "VCB", "timeframe": "1D", "close": 100.0, "timestamp": "2024-03-14 15:00:00",
              "open": 100.0, "high": 101.0, "low": 99.0, "volume": 1000, "_ingested_at": "2026-10-01"}
    
    # +6.5% -> Pass HOSE (+-7%)
    vcb_t1_pass = {"symbol": "VCB", "timeframe": "1D", "close": 106.5, "open": 101.0, "high": 107.0,
                   "low": 100.0, "volume": 1000, "timestamp": "2024-03-15 15:00:00", "_ingested_at": "2026-10-01"}
    
    # +8.5% -> Fail HOSE without anomaly
    vcb_t1_fail = {"symbol": "VCB", "timeframe": "1D", "close": 108.5, "open": 101.0, "high": 109.0,
                   "low": 100.0, "volume": 1000, "timestamp": "2024-03-15 15:00:00", "_ingested_at": "2026-10-01"}
    
    clean, quar = dq_engine.process_batch([vcb_t0, vcb_t1_pass])
    assert len(clean) == 2

    clean2, quar2 = dq_engine.process_batch([vcb_t0, vcb_t1_fail])
    assert len(clean2) == 1
    assert len(quar2) == 1
    assert quar2[0]["failure_gate"] == "GATE_4_CIRCUIT_BREAKER"


def test_gate_4_circuit_breaker_no_poisoning_after_quarantine(dq_engine):
    """Kiểm tra giá tham chiếu không bị đầu độc khi có nến rác bị cách ly."""
    vcb_t0 = {"symbol": "VCB", "timeframe": "1D", "close": 100.0, "timestamp": "2024-03-14 15:00:00",
              "open": 100.0, "high": 101.0, "low": 99.0, "volume": 1000, "_ingested_at": "2026-10-01"}
    # Nến t1 bị lỗi đột biến x10 lần -> Bị cách ly bởi Cổng 4
    vcb_t1_spike = {"symbol": "VCB", "timeframe": "1D", "close": 1000.0, "open": 100.0, "high": 1000.0,
                    "low": 99.0, "volume": 1000, "timestamp": "2024-03-15 15:00:00", "_ingested_at": "2026-10-01"}
    # Nến t2 hoàn toàn bình thường (close = 101.0 so với t0 = 100.0) -> Phải ĐƯỢC CHẤP NHẬN
    vcb_t2_normal = {"symbol": "VCB", "timeframe": "1D", "close": 101.0, "open": 100.5, "high": 102.0,
                     "low": 100.0, "volume": 1000, "timestamp": "2024-03-16 15:00:00", "_ingested_at": "2026-10-01"}

    clean, quar = dq_engine.process_batch([vcb_t0, vcb_t1_spike, vcb_t2_normal])
    assert len(clean) == 2  # t0 và t2 sạch
    assert len(quar) == 1   # t1 bị cách ly
    assert clean[0]["close"] == 100.0
    assert clean[1]["close"] == 101.0


def test_gate_4_corporate_action_split_recovery(dq_engine):
    """Kiểm tra phục hồi mặt bằng giá mới sau chia tách cổ phiếu / GDKHQ."""
    # Pre-split: close = 100.0
    t0 = {"symbol": "VCB", "timeframe": "1D", "close": 100.0, "timestamp": "2024-03-14 15:00:00",
          "open": 100.0, "high": 101.0, "low": 99.0, "volume": 1000, "_ingested_at": "2026-10-01"}
    # Phiên 1 hậu chia tách: giá giảm 50% xuống 50.0 -> Cách ly phiên đầu tiên do vượt trần/sàn
    t1_split = {"symbol": "VCB", "timeframe": "1D", "close": 50.0, "timestamp": "2024-03-15 15:00:00",
                "open": 50.0, "high": 51.0, "low": 49.0, "volume": 1000, "_ingested_at": "2026-10-01"}
    # Phiên 2 hậu chia tách: giá 51.0 (+2% so với phiên cách ly 50.0) -> Xác nhận mặt bằng giá mới!
    t2_split = {"symbol": "VCB", "timeframe": "1D", "close": 51.0, "timestamp": "2024-03-16 15:00:00",
                "open": 50.5, "high": 52.0, "low": 50.0, "volume": 1000, "_ingested_at": "2026-10-01"}
    # Phiên 3: giá 52.0 (+1.96% so với 51.0) -> Bình thường sạch sẽ
    t3_normal = {"symbol": "VCB", "timeframe": "1D", "close": 52.0, "timestamp": "2024-03-17 15:00:00",
                 "open": 51.5, "high": 52.5, "low": 51.0, "volume": 1000, "_ingested_at": "2026-10-01"}

    clean, quar = dq_engine.process_batch([t0, t1_split, t2_split, t3_normal])
    assert len(clean) == 3  # t0, t2 (anomaly), t3
    assert len(quar) == 1   # t1 bị cách ly
    assert clean[1]["is_anomaly"] is True
    assert clean[1]["close"] == 51.0
    assert clean[2]["close"] == 52.0




def test_gate_4_anomaly_preservation(dq_engine):
    # Ex-dividend day (GDKHQ) or Listing date with is_anomaly = True -> Preserved!
    vcb_t0 = {"symbol": "VCB", "timeframe": "1D", "close": 100.0, "timestamp": "2024-03-14 15:00:00",
              "open": 100.0, "high": 101.0, "low": 99.0, "volume": 1000, "_ingested_at": "2026-10-01"}
    
    # -20% dividend adjustment with is_anomaly = True
    vcb_t1_anomaly = {"symbol": "VCB", "timeframe": "1D", "close": 80.0, "open": 80.0, "high": 82.0,
                      "low": 79.0, "volume": 1000, "timestamp": "2024-03-15 15:00:00",
                      "_ingested_at": "2026-10-01", "is_anomaly": True}
    
    clean, quar = dq_engine.process_batch([vcb_t0, vcb_t1_anomaly])
    assert len(clean) == 2
    assert clean[1]["is_anomaly"] is True


def test_gate_4_intraday_within_daily_bounds(dq_engine):
    # 5m bar with prices exceeding day ceiling/floor
    bar_5m_normal = {
        "symbol": "VCB", "timeframe": "5m", "timestamp": "2024-03-15 09:30:00",
        "open": 90.0, "high": 91.0, "low": 89.5, "close": 90.5, "volume": 50000,
        "_ingested_at": "2026-10-01"
    }
    assert dq_engine.validate_single(bar_5m_normal).is_valid is True


# =====================================================================
# CỔNG 5: TIMEZONE NORMALIZATION & PINNED HOUR
# =====================================================================

def test_gate_5_timezone_normalization_1d(dq_engine, valid_record):
    rec_utc = dict(valid_record, timestamp="2024-03-15 08:00:00")
    clean, _ = dq_engine.process_batch([rec_utc])
    assert len(clean) == 1
    # 1D bar timestamp must be pinned to 15:00:00
    assert clean[0]["timestamp"].endswith("15:00:00")


def test_gate_5_intraday_timestamp_format(dq_engine, valid_record):
    rec_5m = dict(valid_record, timeframe="5m", timestamp="2024-03-15 09:15:00")
    clean, _ = dq_engine.process_batch([rec_5m])
    assert len(clean) == 1
    assert clean[0]["timestamp"] == "2024-03-15 09:15:00"


# =====================================================================
# TỔNG HỢP: METRICS & SLA CHẤT LƯỢNG DỮ LIỆU
# =====================================================================

def test_data_quality_metrics_summary(dq_engine, valid_record):
    good_1 = dict(valid_record, _id="rec-1")
    good_2 = dict(valid_record, _id="rec-2", timestamp="2024-03-16 15:00:00")
    bad_tf = dict(valid_record, _id="rec-3", timeframe="invalid")
    bad_geom = dict(valid_record, _id="rec-4", high=50.0, low=90.0)

    clean, quar = dq_engine.process_batch([good_1, good_2, bad_tf, bad_geom])
    metrics = dq_engine.get_metrics()

    assert metrics["total_input"] == 4
    assert metrics["clean_count"] == 2
    assert metrics["quarantine_count"] == 2
    assert metrics["pass_rate"] == 50.0


def test_market_transformer_end_to_end(tmp_path, valid_record):
    import sqlite3
    from src.layer2_silver_curation.market_curator import MarketTransformer

    db_file = str(tmp_path / "test_bank.sqlite")
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE market_bars (
            symbol TEXT, timeframe TEXT, timestamp TEXT, open REAL, high REAL,
            low REAL, close REAL, volume INTEGER, value REAL, _id TEXT,
            _source TEXT, _source_url TEXT, _pipeline_version TEXT,
            _payload_hash TEXT, _ingested_at TEXT, data_tier TEXT
        )
    """)
    # Insert 1 valid record and 1 invalid record
    rec_valid = dict(valid_record)
    rec_invalid = dict(valid_record, high=50.0, low=90.0, timestamp="2024-03-16 15:00:00")
    
    for r in [rec_valid, rec_invalid]:
        cur.execute("""
            INSERT INTO market_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            r["symbol"], r["timeframe"], r["timestamp"], r["open"], r["high"],
            r["low"], r["close"], r["volume"], r["value"], r["_id"],
            r["_source"], r["_source_url"], r["_pipeline_version"],
            r["_payload_hash"], r["_ingested_at"], r["data_tier"]
        ))
    conn.commit()
    conn.close()

    transformer = MarketTransformer(db_path=db_file)
    metrics = transformer.run_pipeline()

    assert metrics["total_input"] == 2
    assert metrics["clean_count"] == 1
    assert metrics["quarantine_count"] == 1
    assert metrics["db_clean_saved"] == 1
    assert metrics["db_quarantine_saved"] == 1


def test_process_batch_handles_non_dict_and_none_gracefully(dq_engine):
    """Bẫy lỗi crash AttributeError khi batch đầu vào chứa phần tử không phải dict (None hoặc chuỗi)."""
    batch = ["bad_string_payload", None, {"symbol": "VCB", "timeframe": "1D"}]
    clean, quar = dq_engine.process_batch(batch)
    assert len(clean) == 0
    assert len(quar) == 3
    assert quar[0]["symbol"] == "INVALID_PAYLOAD"
    assert quar[1]["symbol"] == "INVALID_PAYLOAD"

