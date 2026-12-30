"""Pipeline chuyển đổi và làm sạch nến giá từ Bronze sang Silver (TASK-HYB-01).

Sử dụng DataQualityEngine để:
1. Đọc dữ liệu nến từ Bronze (SQLite / DuckDB / Parquet).
2. Thực thi 5 Cổng Data Quality Gates.
3. Xuất bản các bản ghi sạch vào silver_market_bars_clean.
4. Đẩy các bản ghi lỗi vào silver_quarantine_market.
5. Cung cấp báo cáo đo kiểm chất lượng dữ liệu thời gian thực.
"""

import os
import sqlite3
import logging
from typing import Dict, Any, List, Optional, Tuple
from src.layer2_silver_curation.dq_gate_curator import DataQualityEngine

logger = logging.getLogger(__name__)


class MarketTransformer:
    """Bộ điều phối chuyển đổi và làm sạch nến giá thị trường tầng Silver."""

    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self.db_path = os.path.join(project_root, "data", "_catalog_and_state", "operational_db", "banking_database.sqlite")
        else:
            self.db_path = db_path
        self.engine = DataQualityEngine()

    def ensure_silver_tables(self, conn: sqlite3.Connection) -> None:
        """Khởi tạo bảng silver_market_bars_clean và silver_quarantine_market nếu chưa có."""
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS silver_market_bars_clean (
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume INTEGER NOT NULL,
                value REAL DEFAULT 0.0,
                is_anomaly INTEGER NOT NULL DEFAULT 0,
                data_tier TEXT NOT NULL DEFAULT 'REAL_API',
                _id TEXT NOT NULL,
                _source TEXT NOT NULL,
                _source_url TEXT,
                _pipeline_version TEXT NOT NULL,
                _payload_hash TEXT NOT NULL,
                _ingested_at TEXT NOT NULL,
                PRIMARY KEY (symbol, timeframe, timestamp)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS silver_quarantine_market (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                raw_payload TEXT NOT NULL,
                symbol TEXT,
                timeframe TEXT,
                timestamp TEXT,
                failure_gate TEXT NOT NULL,
                failure_reason TEXT NOT NULL,
                quarantined_at TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_silver_mkt_sym_tf_ts 
            ON silver_market_bars_clean (symbol, timeframe, timestamp)
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_silver_mkt_tf_ts 
            ON silver_market_bars_clean (timeframe, timestamp)
        """)
        conn.commit()

    def process_records(self, records: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Xử lý danh sách bản ghi nến qua 5 Cổng Data Quality Gates."""
        return self.engine.process_batch(records)

    def run_pipeline(
        self,
        symbols: Optional[List[str]] = None,
        limit: Optional[int] = None,
        batch_size: int = 50000
    ) -> Dict[str, Any]:
        """Chạy pipeline đọc Bronze market_bars, làm sạch và nạp vào Silver tables."""
        if not os.path.exists(self.db_path):
            raise FileNotFoundError(f"Không tìm thấy CSDL tại: {self.db_path}")

        conn = sqlite3.connect(self.db_path)
        self.ensure_silver_tables(conn)
        read_cur = conn.cursor()
        write_cur = conn.cursor()

        params: List[Any] = []
        where_clause = ""
        if symbols:
            clean_syms = [s.strip().upper() for s in symbols if s.strip()]
            if clean_syms:
                placeholders = ",".join(["?"] * len(clean_syms))
                where_clause = f" WHERE symbol IN ({placeholders})"
                params.extend(clean_syms)

        query = f"SELECT * FROM market_bars{where_clause} ORDER BY symbol, timeframe, timestamp ASC, _ingested_at ASC"
        if limit:
            query += f" LIMIT {limit}"

        read_cur.execute(query, params)
        col_names = [desc[0] for desc in read_cur.description]

        self.engine.reset_metrics()
        total_clean = 0
        total_quar = 0

        while True:
            rows = read_cur.fetchmany(batch_size)
            if not rows:
                break

            records = [dict(zip(col_names, row)) for row in rows]
            clean_recs, quar_recs = self.engine.process_batch(records)

            # Ghi nạp Clean records (Upsert Idempotent)
            if clean_recs:
                clean_tuples = [
                    (
                        r["symbol"], r["timeframe"], r["timestamp"],
                        r["open"], r["high"], r["low"], r["close"], r["volume"],
                        r.get("value", 0.0), 1 if r.get("is_anomaly") else 0,
                        r.get("data_tier", "REAL_API"), r.get("_id", ""),
                        r.get("_source", "dnse.entrade"), r.get("_source_url", ""),
                        r.get("_pipeline_version", "v1.1"), r.get("_payload_hash") or r.get("_checksum_md5", ""),
                        r.get("_ingested_at", "")
                    )
                    for r in clean_recs
                ]
                write_cur.executemany("""
                    INSERT OR REPLACE INTO silver_market_bars_clean (
                        symbol, timeframe, timestamp, open, high, low, close, volume,
                        value, is_anomaly, data_tier, _id, _source, _source_url,
                        _pipeline_version, _payload_hash, _ingested_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, clean_tuples)
                total_clean += len(clean_tuples)

            # Ghi nạp Quarantine records
            if quar_recs:
                quar_tuples = [
                    (
                        q["raw_payload"], q.get("symbol"), q.get("timeframe"),
                        q.get("timestamp"), q["failure_gate"], q["failure_reason"],
                        q["quarantined_at"]
                    )
                    for q in quar_recs
                ]
                write_cur.executemany("""
                    INSERT INTO silver_quarantine_market (
                        raw_payload, symbol, timeframe, timestamp,
                        failure_gate, failure_reason, quarantined_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, quar_tuples)
                total_quar += len(quar_tuples)

            conn.commit()

        conn.close()

        metrics = self.engine.get_metrics()
        metrics["db_clean_saved"] = total_clean
        metrics["db_quarantine_saved"] = total_quar
        return metrics


def get_daily_price_limit_pct(exchange: str) -> float:
    """Resolve exchange daily price limit strictly from canonical `dq_gate_curator.EXCHANGE_LIMITS`."""
    from src.layer2_silver_curation.dq_gate_curator import EXCHANGE_LIMITS

    return float(EXCHANGE_LIMITS.get(str(exchange or "").upper(), 0.07))


def resample_weekly_from_daily(df_daily):
    """Resample 1W OHLCV bars from 1D bars using Monday 15:00:00 convention.

    Single source of truth shared by `cli_21_vm_daily_incremental_sync.py` and market curators.
    """
    import hashlib
    from datetime import datetime, timezone

    import pandas as pd

    if df_daily.empty:
        return pd.DataFrame()
    d = df_daily.copy()
    d["_dt"] = pd.to_datetime(d["timestamp"])
    d["_week_mon"] = d["_dt"].dt.normalize() - pd.to_timedelta(d["_dt"].dt.weekday, unit="D")
    d = d.sort_values(["symbol", "_dt"])

    agg = (
        d.groupby(["symbol", "_week_mon"], as_index=False)
        .agg(
            ticker=("ticker", "first"),
            exchange=("exchange", "last"),
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            open_vnd=("open_vnd", "first"),
            high_vnd=("high_vnd", "max"),
            low_vnd=("low_vnd", "min"),
            close_vnd=("close_vnd", "last"),
            volume=("volume", "sum"),
            daily_price_limit_pct=("daily_price_limit_pct", "last"),
            data_tier=("data_tier", "last"),
        )
    )
    agg["timeframe"] = "1W"
    agg["resolution"] = "1W"
    agg["bar_time"] = agg["_week_mon"] + pd.Timedelta(hours=15)
    agg["timestamp"] = agg["bar_time"].dt.strftime("%Y-%m-%d %H:%M:%S")
    agg["trading_date"] = agg["_week_mon"].dt.date
    agg["date_id"] = agg["trading_date"]
    agg["value"] = (agg["close"] * agg["volume"]) / 1_000_000.0
    agg["is_anomaly"] = 0
    agg["_ingested_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    agg["_source"] = "RESAMPLED_FROM_1D"
    agg["_source_url"] = "internal://resample/1D->1W"
    agg["_pipeline_version"] = "unified_v1"
    agg["_payload_hash"] = [
        hashlib.md5(f"{s}|1W|{ts}|{c}|{v}".encode("utf-8")).hexdigest()
        for s, ts, c, v in zip(agg["symbol"], agg["timestamp"], agg["close"], agg["volume"])
    ]
    agg["_id"] = [
        hashlib.md5(f"{s}|1W|{ts}".encode("utf-8")).hexdigest()
        for s, ts in zip(agg["symbol"], agg["timestamp"])
    ]
    return agg.drop(columns=["_week_mon"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    transformer = MarketTransformer()
    print("MarketTransformer initialized successfully.")
