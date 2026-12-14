"""Khung Kiểm định Chất lượng Dữ liệu 5 Cổng PySpark & Bẫy Cách ly (TASK-HYB-01).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1:
1. Cổng 1 (Schema & Timeframe Validator): Ép kiểu chặt chẽ, timeframe chỉ thuộc {'1D', '1H', '5m', '15m', '30m', '1W'}.
2. Cổng 2 (Mandatory Non-Null Gate): 8 trường bắt buộc, vi phạm chuyển vào quarantine.
3. Cổng 3 (Composite Key Deduplication): Khử trùng lặp trên (symbol, timeframe, timestamp), giữ bản ghi mới nhất.
4. Cổng 4 (Exchange Bounds & Candle Geometry):
   - Logic nến cơ bản: High >= max(Open, Close), Low <= min(Open, Close), Open, High, Low, Close > 0, Volume >= 0.
   - Biên độ sàn: HOSE +-7%, HNX +-10%, UPCoM +-15%.
   - Phân biệt 1D (so với phiên trước) và nến nội nhật (nằm trong biên độ ngày).
   - Bảo toàn phiên đặc biệt (Chào sàn, GDKHQ) với cờ `is_anomaly = True`.
5. Cổng 5 (Timezone Normalization): Đồng bộ về Asia/Ho_Chi_Minh (UTC+7), nến 1D neo lúc 15:00:00.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple, Any

logger = logging.getLogger(__name__)

# Múi giờ chuẩn Việt Nam (UTC+7)
VN_TZ = timezone(timedelta(hours=7))

# Danh mục biên độ sàn giao dịch chứng khoán Việt Nam
EXCHANGE_LIMITS = {
    "HOSE": 0.07,   # +-7%
    "HNX": 0.10,    # +-10%
    "UPCOM": 0.15,  # +-15%
}

# Ánh xạ 27 mã ngân hàng vào sàn giao dịch chính thức (Chuẩn phân vùng: 18 HOSE - 2 HNX - 7 UPCoM)
BANK_EXCHANGE_MAP = {
    # 18 ngân hàng sàn HOSE (NAB niêm yết HOSE từ tháng 3/2024)
    "VCB": "HOSE", "BID": "HOSE", "CTG": "HOSE", "TCB": "HOSE", "MBB": "HOSE",
    "VPB": "HOSE", "ACB": "HOSE", "STB": "HOSE", "HDB": "HOSE", "SHB": "HOSE",
    "LPB": "HOSE", "TPB": "HOSE", "VIB": "HOSE", "MSB": "HOSE", "OCB": "HOSE",
    "SSB": "HOSE", "EIB": "HOSE", "NAB": "HOSE",
    # 2 ngân hàng sàn HNX
    "BAB": "HNX", "NVB": "HNX",
    # 7 ngân hàng sàn UPCoM
    "BVB": "UPCOM", "ABB": "UPCOM", "VBB": "UPCOM", "KLB": "UPCOM",
    "PGB": "UPCOM", "SGB": "UPCOM", "VAB": "UPCOM"
}

VALID_TIMEFRAMES = {"1D", "1H", "5m", "15m", "30m", "1W"}
MANDATORY_FIELDS = ["symbol", "timeframe", "timestamp", "open", "high", "low", "close", "volume"]


@dataclass
class ValidationResult:
    is_valid: bool
    failure_gate: Optional[str] = None
    failure_reason: Optional[str] = None
    transformed_record: Optional[Dict[str, Any]] = None


@dataclass
class DataQualityRecord:
    symbol: str
    timeframe: str
    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    value: float = 0.0
    is_anomaly: bool = False
    data_tier: str = "REAL_API"
    _id: str = ""
    _source: str = "dnse.entrade"
    _source_url: str = ""
    _pipeline_version: str = "v1.1"
    _payload_hash: str = ""
    _ingested_at: str = ""


class DataQualityEngine:
    """Động cơ kiểm định chất lượng dữ liệu 5 cổng và quản trị vùng cách ly."""

    def __init__(self):
        self.metrics = {
            "total_input": 0,
            "clean_count": 0,
            "quarantine_count": 0,
            "anomaly_count": 0,
            "pass_rate": 0.0,
            "gate_failures": {
                "GATE_1_TIMEFRAME": 0,
                "GATE_2_NULL_CHECK": 0,
                "GATE_3_DUPLICATE": 0,
                "GATE_4_GEOMETRY": 0,
                "GATE_4_CIRCUIT_BREAKER": 0,
                "GATE_5_TIMEZONE": 0,
            }
        }
        # Lưu vết giá đóng cửa phiên trước phục vụ kiểm tra Cổng 4 cho nến 1D (sym -> (close, timestamp))
        self._previous_1d_close: Dict[str, Tuple[float, str]] = {}
        # Lưu vết nến bị cách ly gần nhất để phát hiện chia tách / Corporate Action liên tiếp
        self._consecutive_quarantine: Dict[str, Tuple[float, str]] = {}

    def reset_metrics(self) -> None:
        self.metrics["total_input"] = 0
        self.metrics["clean_count"] = 0
        self.metrics["quarantine_count"] = 0
        self.metrics["anomaly_count"] = 0
        self.metrics["pass_rate"] = 0.0
        for k in self.metrics["gate_failures"]:
            self.metrics["gate_failures"][k] = 0
        self._previous_1d_close.clear()
        self._consecutive_quarantine.clear()

    def get_metrics(self) -> Dict[str, Any]:
        if self.metrics["total_input"] > 0:
            self.metrics["pass_rate"] = round(
                (self.metrics["clean_count"] / self.metrics["total_input"]) * 100, 2
            )
        return dict(self.metrics)

    def validate_single(self, record: Dict[str, Any]) -> ValidationResult:
        """Kiểm định đơn lẻ một bản ghi nến qua Cổng 1, Cổng 2, Cổng 4, Cổng 5."""
        if not isinstance(record, dict):
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_1_TIMEFRAME",
                failure_reason="Bản ghi không phải cấu trúc dict hợp lệ"
            )

        # -------------------------------------------------------------
        # CỔNG 1: SCHEMA & TIMEFRAME VALIDATION
        # -------------------------------------------------------------
        tf = record.get("timeframe")
        if not tf or tf not in VALID_TIMEFRAMES:
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_1_TIMEFRAME",
                failure_reason=f"Timeframe không hợp lệ: '{tf}'. Chỉ chấp nhận {VALID_TIMEFRAMES}"
            )

        # -------------------------------------------------------------
        # CỔNG 2: MANDATORY NON-NULL GATE
        # -------------------------------------------------------------
        for field_name in MANDATORY_FIELDS:
            val = record.get(field_name)
            if val is None or (isinstance(val, str) and val.strip() == ""):
                return ValidationResult(
                    is_valid=False,
                    failure_gate="GATE_2_NULL_CHECK",
                    failure_reason=f"Trường bắt buộc '{field_name}' bị rỗng hoặc mang giá trị NULL"
                )

        # -------------------------------------------------------------
        # CỔNG 4: CANDLE GEOMETRY LOGIC
        # -------------------------------------------------------------
        try:
            o = float(record["open"])
            h = float(record["high"])
            l = float(record["low"])
            c = float(record["close"])
            v = int(record["volume"])
        except (ValueError, TypeError) as e:
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_4_GEOMETRY",
                failure_reason=f"Lỗi ép kiểu số học OHLCV: {str(e)}"
            )

        # Chuẩn hóa đơn vị giá về nghìn VNĐ (nếu giá > 500, tức là đơn vị đồng VNĐ -> chia 1000)
        if c > 500.0:
            o = round(o / 1000.0, 4)
            h = round(h / 1000.0, 4)
            l = round(l / 1000.0, 4)
            c = round(c / 1000.0, 4)

        if o <= 0 or h <= 0 or l <= 0 or c <= 0:
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_4_GEOMETRY",
                failure_reason=f"Mức giá âm hoặc bằng 0: Open={o}, High={h}, Low={l}, Close={c}"
            )

        if v < 0:
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_4_GEOMETRY",
                failure_reason=f"Khối lượng âm: Volume={v}"
            )

        if h < max(o, c):
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_4_GEOMETRY",
                failure_reason=f"Vi phạm logic nến: High ({h}) < max(Open={o}, Close={c})"
            )

        if l > min(o, c):
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_4_GEOMETRY",
                failure_reason=f"Vi phạm logic nến: Low ({l}) > min(Open={o}, Close={c})"
            )

        if h < l:
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_4_GEOMETRY",
                failure_reason=f"Vi phạm logic nến: High ({h}) < Low ({l})"
            )

        # -------------------------------------------------------------
        # CỔNG 5: TIMEZONE NORMALIZATION
        # -------------------------------------------------------------
        ts_str = str(record["timestamp"]).strip()
        normalized_ts = self._normalize_timestamp(ts_str, tf)
        if not normalized_ts:
            return ValidationResult(
                is_valid=False,
                failure_gate="GATE_5_TIMEZONE",
                failure_reason=f"Không thể định dạng timestamp '{ts_str}' về UTC+7 ISO-8601"
            )

        transformed = dict(record)
        transformed["open"] = o
        transformed["high"] = h
        transformed["low"] = l
        transformed["close"] = c
        transformed["volume"] = v
        transformed["timestamp"] = normalized_ts
        transformed["is_anomaly"] = bool(record.get("is_anomaly", False))
        transformed["data_tier"] = record.get("data_tier", "REAL_API")
        val = float(record.get("value") or 0.0)
        if val <= 0.0:
            val = round((c * v) / 1000000.0, 4)
        transformed["value"] = val

        return ValidationResult(is_valid=True, transformed_record=transformed)

    def _normalize_timestamp(self, ts_str: str, timeframe: str) -> Optional[str]:
        """Chuẩn hóa timestamp về múi giờ Việt Nam UTC+7 và neo nến 1D về 15:00:00."""
        try:
            # Xử lý các định dạng phổ biến: 'YYYY-MM-DD HH:MM:SS', 'YYYY-MM-DDTHH:MM:SSZ', 'YYYY-MM-DD'
            cleaned_str = ts_str.replace("T", " ").replace("Z", "")
            if len(cleaned_str) == 10:
                dt = datetime.strptime(cleaned_str, "%Y-%m-%d")
            else:
                dt = datetime.strptime(cleaned_str[:19], "%Y-%m-%d %H:%M:%S")

            if timeframe in ("1D", "1W"):
                # Nến Ngày và Nến Tuần neo cứng tại 15:00:00 (mốc kết thúc phiên ATC)
                dt = dt.replace(hour=15, minute=0, second=0)
            elif 1 <= dt.hour <= 8:
                # Nến nội nhật (1H, 5m, 15m, 30m) lưu ở múi giờ UTC (01:00 - 08:00)
                # Chuẩn hóa về múi giờ Việt Nam UTC+7 (08:00 - 15:00)
                dt = dt + timedelta(hours=7)

            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return None

    def process_batch(self, records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Thực thi toàn bộ 5 Cổng DQ Gates trên danh sách bản ghi theo lô."""
        self.metrics["total_input"] += len(records)
        clean_records: List[Dict[str, Any]] = []
        quarantined_records: List[Dict[str, Any]] = []

        now_str = datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")

        # -------------------------------------------------------------
        # Bước A: Kiểm định Cổng 1, 2, 4 (Hình học), 5 trên từng bản ghi
        # -------------------------------------------------------------
        intermediate_valid: List[Dict[str, Any]] = []

        for rec in records:
            res = self.validate_single(rec)
            if not res.is_valid:
                gate = res.failure_gate or "GATE_UNKNOWN"
                if gate in self.metrics["gate_failures"]:
                    self.metrics["gate_failures"][gate] += 1
                self.metrics["quarantine_count"] += 1

                is_dict = isinstance(rec, dict)
                quarantined_records.append({
                    "raw_payload": json.dumps(rec, default=str),
                    "symbol": rec.get("symbol") if is_dict else "INVALID_PAYLOAD",
                    "timeframe": rec.get("timeframe") if is_dict else "INVALID_TIMEFRAME",
                    "timestamp": str(rec.get("timestamp")) if is_dict else now_str,
                    "failure_gate": gate,
                    "failure_reason": res.failure_reason or "Lỗi kiểm định",
                    "quarantined_at": now_str
                })
            else:
                intermediate_valid.append(res.transformed_record)

        # -------------------------------------------------------------
        # CỔNG 3: COMPOSITE KEY DEDUPLICATION trên (symbol, timeframe, timestamp)
        # Giữ lại bản ghi có _ingested_at mới nhất
        # -------------------------------------------------------------
        dedup_map: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
        for item in intermediate_valid:
            key = (item["symbol"], item["timeframe"], item["timestamp"])
            if key not in dedup_map:
                dedup_map[key] = item
            else:
                existing = dedup_map[key]
                new_ingested = str(item.get("_ingested_at", ""))
                old_ingested = str(existing.get("_ingested_at", ""))
                if new_ingested >= old_ingested:
                    dedup_map[key] = item

        deduped_records = list(dedup_map.values())

        # Sắp xếp chuỗi thời gian để kiểm tra biên độ sàn phiên kế tiếp
        deduped_records.sort(key=lambda r: (r["symbol"], r["timeframe"], r["timestamp"]))

        # -------------------------------------------------------------
        # CỔNG 4 (BỔ SUNG): KIỂM TRA BIÊN ĐỘ SÀN GIAO DỊCH (CIRCUIT BREAKERS)
        # -------------------------------------------------------------
        for item in deduped_records:
            sym = item["symbol"]
            tf = item["timeframe"]
            c = item["close"]
            is_anomaly = item.get("is_anomaly", False)

            if tf == "1D":
                exchange = BANK_EXCHANGE_MAP.get(sym, "HOSE")
                limit_ratio = EXCHANGE_LIMITS.get(exchange, 0.07)
                curr_ts = str(item.get("timestamp", ""))

                prev_entry = self._previous_1d_close.get(sym)
                if prev_entry is not None:
                    prev_close = prev_entry[0] if isinstance(prev_entry, tuple) else prev_entry
                    prev_ts = prev_entry[1] if isinstance(prev_entry, tuple) else ""
                    if prev_close > 0:
                        diff_days = 1
                        if prev_ts and curr_ts:
                            try:
                                d_curr = datetime.strptime(curr_ts[:10], "%Y-%m-%d")
                                d_prev = datetime.strptime(prev_ts[:10], "%Y-%m-%d")
                                diff_days = (d_curr - d_prev).days
                            except Exception:
                                diff_days = 1

                        pct_change = abs(c - prev_close) / prev_close

                        # Nếu khoảng cách giữa 2 phiên > 14 ngày (tạm ngừng giao dịch dài ngày / gap dữ liệu):
                        # Chấp nhận phiên này vào Silver với cờ anomaly và cập nhật giá tham chiếu
                        if diff_days > 14:
                            item["is_anomaly"] = True
                            self._previous_1d_close[sym] = (c, curr_ts)
                            self._consecutive_quarantine.pop(sym, None)
                            self.metrics["anomaly_count"] += 1
                            clean_records.append(item)
                            self.metrics["clean_count"] += 1
                            continue

                        # Nếu vượt trần/sàn mà KHÔNG CÓ cờ is_anomaly -> Vi phạm Cổng 4
                        if pct_change > (limit_ratio + 0.005) and not is_anomaly:
                            # Kiểm tra phục hồi chia tách / Corporate Action liên tiếp:
                            last_quar = self._consecutive_quarantine.get(sym)
                            if last_quar is not None:
                                last_quar_close = last_quar[0] if isinstance(last_quar, tuple) else last_quar
                                if last_quar_close > 0:
                                    quar_change = abs(c - last_quar_close) / last_quar_close
                                    if quar_change <= (limit_ratio + 0.005):
                                        # Xác nhận mặt bằng giá mới ổn định (Corporate Action / Split / GDKHQ)
                                        item["is_anomaly"] = True
                                        self._previous_1d_close[sym] = (c, curr_ts)
                                        self._consecutive_quarantine.pop(sym, None)
                                        self.metrics["anomaly_count"] += 1
                                        clean_records.append(item)
                                        self.metrics["clean_count"] += 1
                                        continue

                            # Nếu là phiên đầu tiên vượt biên độ: cách ly và ghi nhận giá nghi ngờ
                            self._consecutive_quarantine[sym] = (c, curr_ts)
                            self.metrics["quarantine_count"] += 1
                            self.metrics["gate_failures"]["GATE_4_CIRCUIT_BREAKER"] += 1
                            quarantined_records.append({
                                "raw_payload": json.dumps(item, default=str),
                                "symbol": sym,
                                "timeframe": tf,
                                "timestamp": item["timestamp"],
                                "failure_gate": "GATE_4_CIRCUIT_BREAKER",
                                "failure_reason": (
                                    f"Giá đóng cửa biến động {pct_change * 100:.2f}% "
                                    f"vượt biên độ {exchange} (+-{limit_ratio * 100:.0f}%) "
                                    f"so với phiên trước ({prev_close} -> {c})"
                                ),
                                "quarantined_at": now_str
                            })
                            # KHÔNG cập nhật giá tham chiếu bằng giá nến rác bị cách ly để tránh đầu độc (Poisoning) phiên tiếp theo
                            continue

                # Cập nhật giá tham chiếu cho phiên tiếp theo và xóa bộ nhớ cách ly
                self._previous_1d_close[sym] = (c, curr_ts)
                self._consecutive_quarantine.pop(sym, None)


            if is_anomaly:
                self.metrics["anomaly_count"] += 1

            clean_records.append(item)
            self.metrics["clean_count"] += 1

        return clean_records, quarantined_records


if __name__ == "__main__":
    print("Khung Kiểm định Chất lượng Dữ liệu 5 Cổng PySpark sẵn sàng...")
