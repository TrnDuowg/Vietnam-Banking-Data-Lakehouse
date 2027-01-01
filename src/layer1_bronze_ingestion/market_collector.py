"""Tải dữ liệu nến OHLCV từ vnstock/DNSE vào bronze.market_raw (có timeframe).

Tuân thủ nghiêm ngặt Hợp đồng dữ liệu SPEC-CONTRACT-001 và Đặc tả SPEC-INGEST-003:
- Ưu tiên chuỗi nến ngày (Daily - 1D) giai đoạn 5 năm (01/01/2021 – 01/01/2026) cho 10 mã ngân hàng:
  VCB, BID, CTG, TCB, MBB, VPB, ACB, STB, HDB, SHB.
- Chuẩn hóa trường timeframe (1D, 1m, 5m).
- Đóng gói Audit Envelope 6 trường bắt buộc (_id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version).
- Phân vùng lưu trữ: market/symbol={SYM}/timeframe={TF}/year={YYYY}/
"""

import os
import sys
import time
import uuid
import hashlib
import logging
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, timedelta
import requests
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)

# Top 10 ngân hàng thanh khoản lớn
BANKING_SYMBOLS = ["VCB", "BID", "CTG", "TCB", "MBB", "VPB", "ACB", "STB", "HDB", "SHB"]

# Toàn bộ 27 mã cổ phiếu ngành ngân hàng Việt Nam (HOSE, HNX, UPCoM)
ALL_BANKING_SYMBOLS = [
    "VCB", "BID", "CTG", "TCB", "MBB", "VPB", "ACB", "STB", "HDB", "SHB",
    "LPB", "TPB", "VIB", "MSB", "OCB", "SSB", "EIB",
    "BAB", "NVB",
    "BVB", "ABB", "NAB", "VBB", "KLB", "PGB", "SGB", "VAB"
]

# Chỉ số thị trường chuẩn (Benchmark)
MARKET_INDICES = ["VNINDEX", "VN30", "VNFINLEAD"]

RESOLUTION_MAP = {
    "1W": "1W",
    "1D": "1D",
    "1H": "1H",
    "30m": "30",
    "15m": "15",
    "5m": "5",
    "1m": "1"
}


class MarketCollector:
    """Thu thập nến giá OHLCV ngân hàng kèm Audit Envelope chuẩn hóa."""

    def __init__(self, timeout: int = 15, max_retries: int = 3):
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*"
        })

    def fetch_bars(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        timeframe: str = "1D"
    ) -> Optional[pd.DataFrame]:
        """Thu thập nến giá OHLCV cho một mã cổ phiếu.

        Args:
            symbol: Mã cổ phiếu (vd: VCB, TCB)
            start_date: Ngày bắt đầu định dạng YYYY-MM-DD
            end_date: Ngày kết thúc định dạng YYYY-MM-DD
            timeframe: Khung thời gian (1D, 1m, 5m)

        Returns:
            pd.DataFrame chứa nến giá chuẩn hóa.
        """
        resolution = RESOLUTION_MAP.get(timeframe, "1D")
        
        # Chuyển đổi ngày sang Unix epoch timestamp (UTC)
        start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        start_ts = int(start_dt.timestamp())
        end_ts = int(end_dt.timestamp())

        url = f"https://services.entrade.com.vn/chart-api/v2/ohlcs/stock?from={start_ts}&to={end_ts}&symbol={symbol}&resolution={resolution}"

        last_error = None
        for attempt in range(1, self.max_retries + 1):
            try:
                logger.info(f"[{symbol}] Tải nến {timeframe} từ {start_date} đến {end_date} (lần {attempt})...")
                from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
                status_code, data = safe_http_get_json(self.session, url, timeout=self.timeout)
                if status_code == 200 and isinstance(data, dict):
                    timestamps = data.get("t", [])
                    if not timestamps:
                        logger.warning(f"[{symbol}] Không có dữ liệu nến trong khoảng {start_date} -> {end_date}")
                        return pd.DataFrame()

                    opens = data.get("o", [])
                    highs = data.get("h", [])
                    lows = data.get("l", [])
                    closes = data.get("c", [])
                    volumes = data.get("v", [])

                    # Chuẩn hóa giá sang đơn vị VND (nếu nguồn trả về nghìn VND < 500 thì nhân 1000)
                    scale = 1000.0 if (closes and closes[0] < 500.0) else 1.0

                    records = []
                    tz_vn = timezone(timedelta(hours=7)) # UTC+7
                    for i in range(len(timestamps)):
                        dt_vn = datetime.fromtimestamp(timestamps[i], tz=tz_vn)
                        ts_str = dt_vn.strftime("%Y-%m-%d %H:%M:%S")

                        records.append({
                            "timestamp": ts_str,
                            "symbol": symbol.upper(),
                            "timeframe": timeframe,
                            "open": float(opens[i] * scale),
                            "high": float(highs[i] * scale),
                            "low": float(lows[i] * scale),
                            "close": float(closes[i] * scale),
                            "volume": int(volumes[i])
                        })

                    df = pd.DataFrame(records)
                    logger.info(f"[{symbol}] Thu thập thành công {len(df)} nến {timeframe}")
                    return df
                else:
                    last_error = f"HTTP {resp.status_code}: {resp.text[:100]}"
            except Exception as e:
                last_error = str(e)
                time.sleep(1.0 * attempt)

        logger.error(f"[{symbol}] Thất bại sau {self.max_retries} lần thử: {last_error}")
        return None  # Trả về None khi gặp lỗi mạng/HTTP thất bại sau các lần retry, phân biệt với df rỗng (HTTP 200 [] ngày nghỉ lễ)

    @staticmethod
    def _parse_index_ohlc_payload(index_code: str, timeframe: str, data: Dict[str, Any]) -> pd.DataFrame:
        timestamps = data.get("t", [])
        if not timestamps:
            return pd.DataFrame()
        opens = data.get("o", [])
        highs = data.get("h", [])
        lows = data.get("l", [])
        closes = data.get("c", [])
        volumes = data.get("v", [])
        records = []
        tz_vn = timezone(timedelta(hours=7))
        sym_upper = index_code.upper()
        for i, ts in enumerate(timestamps):
            if i >= len(closes) or closes[i] is None:
                continue
            dt_vn = datetime.fromtimestamp(float(ts), tz=tz_vn)
            c_val = float(closes[i])
            o_val = float(opens[i]) if i < len(opens) and opens[i] is not None else c_val
            h_val = float(highs[i]) if i < len(highs) and highs[i] is not None else max(o_val, c_val)
            l_val = float(lows[i]) if i < len(lows) and lows[i] is not None else min(o_val, c_val)
            records.append({
                "timestamp": dt_vn.strftime("%Y-%m-%d %H:%M:%S"),
                "symbol": sym_upper,
                "timeframe": timeframe,
                "open": o_val,
                "high": max(h_val, o_val, c_val),
                "low": min(l_val, o_val, c_val),
                "close": c_val,
                "volume": int(volumes[i]) if i < len(volumes) and volumes[i] is not None else 0,
            })
        return pd.DataFrame(records)

    def fetch_index_bars(
        self,
        index_code: str,
        start_date: str,
        end_date: str,
        timeframe: str = "1D"
    ) -> Optional[pd.DataFrame]:
        """Thu thập nến chỉ số thị trường (VNINDEX, VN30, VNFINLEAD) theo điểm chỉ số thực."""
        sym_upper = index_code.upper()
        resolution = RESOLUTION_MAP.get(timeframe, "1D")
        vnd_res = {"1D": "D", "1W": "W", "1H": "60"}.get(timeframe, "D")
        start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        start_ts = int(start_dt.timestamp())
        end_ts = int(end_dt.timestamp())

        sources = [
            ("Entrade", f"https://services.entrade.com.vn/chart-api/v2/ohlcs/index?from={start_ts}&to={end_ts}&symbol={sym_upper}&resolution={resolution}"),
            ("VNDirect", f"https://dchart-api.vndirect.com.vn/dchart/history?resolution={vnd_res}&symbol={sym_upper}&from={start_ts}&to={end_ts}"),
            ("SSI", f"https://iboard-api.ssi.com.vn/statistics/charts/history?resolution={resolution}&symbol={sym_upper}&from={start_ts}&to={end_ts}"),
        ]

        last_error = None
        for src_name, url in sources:
            for attempt in range(1, self.max_retries + 1):
                try:
                    from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
                    status_code, raw_json = safe_http_get_json(self.session, url, timeout=self.timeout)
                    if status_code == 200 and raw_json is not None:
                        payload = raw_json.get("data", {}) if isinstance(raw_json, dict) and "data" in raw_json else raw_json
                        if isinstance(payload, dict) and payload.get("t"):
                            return self._parse_index_ohlc_payload(sym_upper, timeframe, payload)
                        if isinstance(payload, dict) and payload.get("s") == "no_data":
                            break
                        return pd.DataFrame()
                    last_error = f"{src_name} HTTP {status_code}"
                    if status_code in (400, 404):
                        break
                except Exception as e:
                    last_error = f"{src_name}: {e}"
                if attempt < self.max_retries:
                    time.sleep(0.5 * attempt)

        logger.error(f"[{sym_upper}] Thất bại tải chỉ số sau các nguồn ({last_error})")
        return None

    def attach_audit_envelope(
        self,
        df: pd.DataFrame,
        source_name: str = "vnstock.dnse",
        source_url: str = "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"
    ) -> pd.DataFrame:
        """Đóng gói 6 trường Audit Envelope vào từng bản ghi."""
        if df.empty:
            return df

        df = df.copy()
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

        ids = []
        md5_hashes = []
        for _, row in df.iterrows():
            # Sinh UUID v4
            record_id = str(uuid.uuid4())
            ids.append(record_id)
            
            # Tính MD5 checksum cho nội dung bản ghi thô
            payload_str = f"{row['symbol']}_{row['timeframe']}_{row['timestamp']}_{row['open']}_{row['high']}_{row['low']}_{row['close']}_{row['volume']}"
            md5_hash = hashlib.md5(payload_str.encode("utf-8")).hexdigest()
            md5_hashes.append(md5_hash)

        df["_id"] = ids
        df["_source"] = source_name
        df["_ingested_at"] = now_utc
        df["_source_url"] = source_url
        df["_checksum_md5"] = md5_hashes
        df["_schema_version"] = "1.0.0"

        return df

    def save_partitioned_parquet(
        self,
        df: pd.DataFrame,
        base_dir: str
    ) -> List[str]:
        """Lưu DataFrame nến thô ra cấu trúc thư mục phân vùng:
        market/symbol={SYM}/timeframe={TF}/year={YYYY}/market_{SYM}_{TF}_{YYYYMM}_batch01.parquet
        """
        if df.empty:
            return []

        saved_files = []
        # Phân tách theo symbol, timeframe, year
        df["year"] = df["timestamp"].str.slice(0, 4)
        df["month"] = df["timestamp"].str.slice(5, 7)

        grouped = df.groupby(["symbol", "timeframe", "year"])
        for (sym, tf, yr), group in grouped:
            partition_dir = os.path.join(base_dir, "market", f"symbol={sym}", f"timeframe={tf}", f"year={yr}")
            os.makedirs(partition_dir, exist_ok=True)

            # Lấy tháng đầu và cuối trong nhóm để đặt tên file
            months = sorted(group["month"].unique())
            month_tag = f"{yr}{months[0]}" if len(months) == 1 else f"{yr}{months[0]}_{yr}{months[-1]}"
            filename = f"market_{sym}_{tf}_{month_tag}_batch01.parquet"
            filepath = os.path.join(partition_dir, filename)

            # Ghi Parquet nén Snappy
            clean_cols = [c for c in group.columns if c not in ["year", "month"]]
            table = pa.Table.from_pandas(group[clean_cols], preserve_index=False)
            pq.write_table(table, filepath, compression="snappy")
        return saved_files

    def write_to_bronze(self, df: pd.DataFrame, base_dir: str) -> List[str]:
        """Alias cho save_partitioned_parquet tuân theo SPEC-INGEST-003."""
        return self.save_partitioned_parquet(df, base_dir)

