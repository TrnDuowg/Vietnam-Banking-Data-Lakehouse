"""Kiến trúc Dual-Store Export & Feature Store Tầng Gold (TASK-HYB-06 & ADR-002).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1:
1. Đọc nến giá thị trường sạch từ CSDL: bảng silver_market_bars_clean (toàn bộ 27 ngân hàng).
2. Tính toán 4 chỉ số kỹ thuật lượng tử: Log Return, Volatility (20 kỳ), VWAP, Bollinger Bands.
3. Thực thi Point-in-Time As-Of Join với tin tức 7 ngày từ silver_news_sentiment (Zero Lookahead Bias).
4. Ghép nối Chuỗi Tỷ số Tài chính theo Quý (19 năm 2008–2026) Point-in-Time từ 122.611 dòng BCTC thật.
5. Ghép nối ý kiến kiểm toán BCTC mới nhất từ silver_filing_text.
6. Dual-Store Export (ADR-002):
   - Store 1: Ghi nạp bảng gold_bank_features vào SQLite & DuckDB.
   - Store 2: Xuất bản Materialized View ra Parquet phẳng sạch data/gold_serving/ phục vụ DuckDB quét < 150 ms.
   - S3 Storage Handler: Hỗ trợ đồng bộ lên s3a://lakehouse-warehouse/gold_serving/ khi MinIO trực tuyến.
"""

import os
import sys
import sqlite3
import duckdb
import socket
import pandas as pd
import numpy as np
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)

from src.layer3_gold_analytics.technical_indicators import compute_indicators_dataframe
from src.layer3_gold_analytics.point_in_time_asof_join import (
    point_in_time_asof_join,
    point_in_time_financial_ratios_asof_join,
    point_in_time_audit_asof_join
)
from src.layer2_silver_curation.financials_camels_curator import extract_quarterly_financial_ratios, sync_quarterly_ratios_table

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("FeatureStore")

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FEATURE_STORE_DIR,
    SQLITE_OPERATIONAL_PATH,
)

SQLITE_PATH = str(SQLITE_OPERATIONAL_PATH)
DUCKDB_PATH = str(DUCKDB_LAKEHOUSE_PATH)
GOLD_SERVING_DIR = str(GOLD_FEATURE_STORE_DIR)
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "127.0.0.1:9000")


class GoldFeatureStore:
    """Quản trị và xuất bản Gold Feature Store phục vụ phân tích định lượng."""

    def __init__(self, sqlite_path: str = SQLITE_PATH, duckdb_path: str = DUCKDB_PATH):
        self.sqlite_path = sqlite_path
        self.duckdb_path = duckdb_path
        self.gold_serving_dir = GOLD_SERVING_DIR
        os.makedirs(self.gold_serving_dir, exist_ok=True)

    def load_market_bars(self, symbols: Optional[List[str]] = None) -> pd.DataFrame:
        """Tải dữ liệu nến thị trường sạch từ Tầng Silver (silver_market_bars_clean)."""
        logger.info("Đang tải nến giá thị trường sạch từ silver_market_bars_clean...")
        where_clause = ""
        params: List[Any] = []
        if symbols:
            clean_syms = [s.strip().upper() for s in symbols if s.strip()]
            if clean_syms:
                placeholders = ",".join(["?"] * len(clean_syms))
                where_clause = f" WHERE symbol IN ({placeholders})"
                params.extend(clean_syms)

        conn = sqlite3.connect(self.sqlite_path)
        query = f"""
            SELECT symbol, timeframe, timestamp, open, high, low, close, volume, value, data_tier,
                   _id AS _bronze_id, _source, _ingested_at, _payload_hash
            FROM silver_market_bars_clean{where_clause}
            ORDER BY symbol, timeframe, timestamp
        """
        df = pd.read_sql_query(query, conn, params=params if params else None)
        conn.close()
        logger.info(f"Đã tải {len(df):,} nến sạch từ Tầng Silver.")
        return df

    def load_news_with_sentiment(self, symbols: Optional[List[str]] = None) -> pd.DataFrame:
        """Tải dữ liệu tin tức kèm điểm cảm xúc từ silver_news_sentiment."""
        logger.info("Đang tải tin tức và điểm cảm xúc từ Tầng Silver...")
        where_sym = ""
        params: List[Any] = []
        if symbols:
            clean_syms = [s.strip().upper() for s in symbols if s.strip()]
            if clean_syms:
                placeholders = ",".join(["?"] * len(clean_syms))
                where_sym = f" AND s.symbol IN ({placeholders})"
                params.extend(clean_syms)

        conn = sqlite3.connect(self.sqlite_path)
        query = f"""
            SELECT s.symbol, n.published_at, s.sentiment_score, s.sentiment_confidence, s.sentiment_label,
                   COALESCE(n.salience_score, 0.45) as entity_salience_score, 1 as is_quant_relevant
            FROM silver_news_sentiment s
            JOIN news n ON s.article_id = n._id
            WHERE n.published_at IS NOT NULL AND s.is_quant_relevant = 1{where_sym}
        """
        try:
            df = pd.read_sql_query(query, conn, params=params if params else None)
        except Exception as e:
            logger.error(f"Lỗi truy vấn silver_news_sentiment: {e}")
            df = pd.DataFrame(columns=[
                "symbol", "published_at", "sentiment_score",
                "sentiment_confidence", "sentiment_label",
                "entity_salience_score", "is_quant_relevant"
            ])
        finally:
            conn.close()
        logger.info(f"Đã tải {len(df):,} bài tin tức định lượng.")
        return df

    def load_quarterly_financial_ratios(self) -> pd.DataFrame:
        """Trích xuất và nạp chuỗi tỷ số tài chính theo quý từ 122.611 dòng BCTC thật."""
        logger.info("Đang trích xuất chuỗi tỷ số tài chính theo quý (2008–2026)...")
        df_ratios = extract_quarterly_financial_ratios(self.sqlite_path)
        if not df_ratios.empty:
            sync_quarterly_ratios_table(df_ratios, self.sqlite_path, self.duckdb_path)
        return df_ratios

    def load_audit_opinions(self) -> pd.DataFrame:
        """Tải toàn bộ lịch sử ý kiến kiểm toán BCTC từ Tầng Silver (silver_filing_text) kèm publish_date luật định."""
        conn = sqlite3.connect(self.sqlite_path)
        try:
            query = """
                SELECT symbol, fiscal_year, report_type, auditor_name, audit_opinion_type
                FROM silver_filing_text
                ORDER BY fiscal_year ASC
            """
            df = pd.read_sql_query(query, conn)
            if not df.empty:
                big4_set = {"KPMG", "EY", "Ernst & Young", "PwC", "PricewaterhouseCoopers", "Deloitte"}
                df["is_big4_audited"] = df["auditor_name"].isin(big4_set).astype(int)
                # BCTC kiểm toán năm Y có hạn công bố luật định là ngày 31/03 năm Y+1 (90 ngày sau kết thúc năm tài chính)
                df["publish_date"] = df["fiscal_year"].apply(lambda y: f"{int(y) + 1}-03-31 00:00:00")
                df_clean = df.sort_values(["symbol", "publish_date"]).drop_duplicates(
                    subset=["symbol", "fiscal_year"], keep="last"
                ).copy()
                conn.close()
                return df_clean[["symbol", "publish_date", "auditor_name", "audit_opinion_type", "is_big4_audited"]]
        except Exception as e:
            logger.warning(f"Không thể đọc silver_filing_text: {e}")
        conn.close()
        return pd.DataFrame()

    def build_features(self, symbols: Optional[List[str]] = None) -> pd.DataFrame:
        """Thực thi toàn bộ quy trình xây dựng Gold Feature Store (hỗ trợ Incremental per-symbol)."""
        logger.info("=== BẮT ĐẦU XÂY DỰNG GOLD FEATURE STORE ===")
        if symbols:
            logger.info(f"Chế độ Incremental: Chỉ tính đặc trưng cho các mã: {symbols}")
        
        # 1. Đọc dữ liệu từ Tầng Silver
        df_bars = self.load_market_bars(symbols=symbols)
        df_news = self.load_news_with_sentiment(symbols=symbols)
        df_quarterly_ratios = self.load_quarterly_financial_ratios()
        if symbols and not df_quarterly_ratios.empty:
            df_quarterly_ratios = df_quarterly_ratios[df_quarterly_ratios["symbol"].isin([s.upper() for s in symbols])]
        df_audit = self.load_audit_opinions()
        if symbols and not df_audit.empty:
            df_audit = df_audit[df_audit["symbol"].isin([s.upper() for s in symbols])]

        if df_bars.empty:
            logger.warning("Không có dữ liệu nến!")
            return pd.DataFrame()

        # 2. Tính 4 chỉ số kỹ thuật lượng tử (TASK-HYB-04)
        logger.info("Đang tính toán 4 chỉ số kỹ thuật lượng tử (Log Return, Volatility, VWAP, Bollinger Bands)...")
        df_features = compute_indicators_dataframe(df_bars)

        # 3. Ghép nối Point-in-Time As-Of Join với tin tức 7 ngày (TASK-HYB-05)
        logger.info("Đang thực hiện Vectorized Point-in-Time As-Of Join với tin tức 7 ngày...")
        df_features = point_in_time_asof_join(df_features, df_news, lookback_days=7)

        # 4. Ghép nối Point-in-Time chuỗi tỷ số tài chính theo quý (19 năm 2008–2026)
        if not df_quarterly_ratios.empty:
            logger.info("Đang thực hiện Point-in-Time As-Of Join với chuỗi tỷ số BCTC theo quý (19 năm)...")
            df_features = point_in_time_financial_ratios_asof_join(df_features, df_quarterly_ratios)

        # 5. Ghép nối Point-in-Time ý kiến kiểm toán BCTC (Zero Lookahead Bias)
        if not df_audit.empty:
            logger.info("Đang thực hiện Point-in-Time As-Of Join với ý kiến kiểm toán BCTC...")
            df_features = point_in_time_audit_asof_join(df_features, df_audit)
            df_features["is_big4_audited"] = df_features["is_big4_audited"].fillna(0).astype(int)
            df_features["auditor_name"] = df_features["auditor_name"].fillna("UNKNOWN")
            df_features["audit_opinion_type"] = df_features["audit_opinion_type"].fillna("UNKNOWN")

        # 6. Bổ sung trường Audit Envelope & Metadata
        now_utc = datetime.now(timezone.utc).isoformat()
        df_features["_calculated_at"] = now_utc
        df_features["_pipeline_version"] = "v7.3-gold"

        logger.info(f"Hoàn tất tính toán! Tổng cộng: {len(df_features):,} hàng đặc trưng.")
        return df_features

    @staticmethod
    def _atomic_to_parquet(df: pd.DataFrame, target_path: str, compression: str = "zstd") -> None:
        """Ghi tệp Parquet nguyên tử (Atomic Write) tránh hỏng tệp khi có tiến trình đọc đồng thời."""
        tmp_path = f"{target_path}.tmp_{os.getpid()}"
        df.to_parquet(tmp_path, index=False, compression=compression)
        os.replace(tmp_path, target_path)

    def export_dual_store(self, df_features: pd.DataFrame, incremental_symbols: Optional[List[str]] = None):
        """Xuất bản Dual-Store: Flat Parquet ZSTD + SQLite/DuckDB (hỗ trợ Partition Incremental Update)."""
        if df_features.empty:
            return

        logger.info("=== XUẤT BẢN DUAL-STORE (ADR-002) ===")
        clean_inc_syms = [s.strip().upper() for s in incremental_symbols if s.strip()] if incremental_symbols else None

        # 1. Store 2: Flat Parquet sạch phục vụ DuckDB In-Memory C++
        parquet_main = os.path.join(self.gold_serving_dir, "gold_bank_features.parquet")
        if clean_inc_syms and os.path.exists(parquet_main):
            logger.info(f"Store 2 (Incremental Merge): Hợp nhất đặc trưng cho các mã: {clean_inc_syms}...")
            try:
                existing_df = pd.read_parquet(parquet_main)
                filtered_existing = existing_df[~existing_df["symbol"].isin(clean_inc_syms)]
                df_export = pd.concat([filtered_existing, df_features], ignore_index=True)
            except Exception as e:
                logger.error(f"Lỗi đọc parquet cũ tại {parquet_main}: {e}. Dừng ghi để bảo toàn dữ liệu 27 ngân hàng!")
                raise RuntimeError(f"Incremental merge aborted to prevent data loss: failed to read {parquet_main}: {e}") from e
        else:
            df_export = df_features

        self._atomic_to_parquet(df_export, parquet_main, compression="zstd")
        logger.info(f"Store 2 (Flat Parquet): Đã ghi {len(df_export):,} dòng vào: {parquet_main} ({os.path.getsize(parquet_main) / (1024*1024):.2f} MB)")

        # Phân vùng theo timeframe và symbol
        for tf, grp_tf in df_features.groupby("timeframe"):
            tf_dir = os.path.join(self.gold_serving_dir, f"timeframe={tf}")
            os.makedirs(tf_dir, exist_ok=True)
            tf_path = os.path.join(tf_dir, "features.parquet")
            
            # Cập nhật features.parquet của timeframe
            if clean_inc_syms and os.path.exists(tf_path):
                try:
                    old_tf_df = pd.read_parquet(tf_path)
                    filtered_tf = old_tf_df[~old_tf_df["symbol"].isin(clean_inc_syms)]
                    merged_tf = pd.concat([filtered_tf, grp_tf], ignore_index=True)
                    self._atomic_to_parquet(merged_tf, tf_path, compression="zstd")
                except Exception as e:
                    logger.error(f"Lỗi đọc/hợp nhất {tf_path}: {e}")
                    raise RuntimeError(f"Incremental merge aborted for {tf_path}: {e}") from e
            else:
                self._atomic_to_parquet(grp_tf, tf_path, compression="zstd")

            for sym, grp_sym in grp_tf.groupby("symbol"):
                sym_dir = os.path.join(tf_dir, f"symbol={sym}")
                os.makedirs(sym_dir, exist_ok=True)
                sym_path = os.path.join(sym_dir, "data.parquet")
                self._atomic_to_parquet(grp_sym, sym_path, compression="zstd")

        # 2. Store 1: SQLite Database
        logger.info("Đang đồng bộ vào SQLite bảng gold_bank_features...")
        conn_sql = sqlite3.connect(self.sqlite_path)
        cur = conn_sql.cursor()
        df_features_sql = df_features.copy()
        if "_max_news_time" in df_features_sql.columns:
            df_features_sql["_max_news_time"] = df_features_sql["_max_news_time"].astype(str).replace("NaT", None)

        if clean_inc_syms:
            try:
                placeholders = ",".join(["?"] * len(clean_inc_syms))
                cur.execute(f"DELETE FROM gold_bank_features WHERE symbol IN ({placeholders})", clean_inc_syms)
                df_features_sql.to_sql("gold_bank_features", conn_sql, if_exists="append", index=False)
            except Exception as e:
                logger.error(f"Lỗi nạp tăng dần SQLite: {e}. Hủy giao dịch để bảo toàn dữ liệu!")
                conn_sql.rollback()
                raise
        else:
            cur.execute("DROP TABLE IF EXISTS gold_bank_features")
            df_features_sql.to_sql("gold_bank_features", conn_sql, if_exists="replace", index=False)

        cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_gold_feat_sym_tf_ts ON gold_bank_features(symbol, timeframe, timestamp)")
        conn_sql.commit()
        cnt_sql = cur.execute("SELECT count(*) FROM gold_bank_features").fetchone()[0]
        conn_sql.close()
        logger.info(f"Store 1 (SQLite): Bảng gold_bank_features hiện có {cnt_sql:,} dòng.")

        # 3. Store 1: DuckDB Lakehouse
        logger.info("Đang đồng bộ vào DuckDB bảng gold_bank_features...")
        con_duck = duckdb.connect(self.duckdb_path)
        if clean_inc_syms:
            con_duck.register("df_features_view", df_features)
            placeholders = ",".join(["?"] * len(clean_inc_syms))
            try:
                con_duck.execute(
                    f"DELETE FROM gold_bank_features WHERE symbol IN ({placeholders})",
                    clean_inc_syms,
                )
                cols = ", ".join(f'"{c}"' for c in df_features.columns)
                con_duck.execute(f"INSERT INTO gold_bank_features ({cols}) SELECT {cols} FROM df_features_view")
            except Exception as e:
                logger.error(f"Lỗi nạp tăng dần DuckDB gold_bank_features: {e}. Hủy thao tác để bảo vệ 27 ngân hàng!")
                con_duck.close()
                raise
        else:
            con_duck.execute("DROP TABLE IF EXISTS gold_bank_features")
            con_duck.register("df_features_view", df_features)
            con_duck.execute("CREATE TABLE gold_bank_features AS SELECT * FROM df_features_view")
        cnt_duck = con_duck.execute("SELECT count(*) FROM gold_bank_features").fetchone()[0]
        con_duck.close()
        logger.info(f"Store 1 (DuckDB): Bảng gold_bank_features hiện có {cnt_duck:,} dòng.")

        # 4. S3 Storage Handler Check (MinIO)
        self.check_and_sync_minio_s3()
        logger.info("=== HOÀN TẤT XUẤT BẢN DUAL-STORE ===")

    def check_and_sync_minio_s3(self):
        """Kiểm tra kết nối MinIO S3 và đồng bộ nếu trực tuyến."""
        host, port = MINIO_ENDPOINT.split(":") if ":" in MINIO_ENDPOINT else (MINIO_ENDPOINT, "9000")
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.5)
            is_open = (s.connect_ex((host, int(port))) == 0)
            s.close()
        except Exception:
            is_open = False

        if is_open:
            logger.info(f"Phát hiện MinIO S3 trực tuyến tại {MINIO_ENDPOINT}. Đang đồng bộ lên s3a://lakehouse-warehouse/gold_serving/...")
            try:
                import boto3
                s3 = boto3.client(
                    "s3",
                    endpoint_url=f"http://{MINIO_ENDPOINT}",
                    aws_access_key_id=os.getenv("MINIO_ROOT_USER", "admin"),
                    aws_secret_access_key=os.getenv("MINIO_ROOT_PASSWORD", "password123")
                )
                bucket = "lakehouse-warehouse"
                # Tạo bucket nếu chưa có
                try:
                    s3.create_bucket(Bucket=bucket)
                except Exception:
                    pass
                
                # Upload file chính
                main_parquet = os.path.join(self.gold_serving_dir, "gold_bank_features.parquet")
                if os.path.exists(main_parquet):
                    s3.upload_file(main_parquet, bucket, "gold_serving/gold_bank_features.parquet")
                logger.info("Đã đồng bộ thành công lên MinIO S3!")
            except Exception as e:
                logger.warning(f"Lỗi khi upload MinIO S3: {e}")
        else:
            logger.info(f"MinIO S3 ngoại tuyến tại {MINIO_ENDPOINT}. Hệ thống vận hành ở chế độ Local High-Performance Dual-Store (ADR-002).")


def compute_incremental_bank_features(
    existing_features_df: pd.DataFrame,
    bars_df: pd.DataFrame,
    macro_df: pd.DataFrame,
    *,
    cutoff_map: Optional[Dict[str, pd.Timestamp]] = None,
) -> tuple[pd.DataFrame, int]:
    """Pure vectorized incremental update for `gold.fact_bank_features` (zero SQLite dependency).

    Shared by lightweight daily VM sync and full Gold feature rebuild workflows.
    """
    old_df = existing_features_df.copy()
    old_len = len(old_df)
    cols = list(old_df.columns)
    active_cutoffs = cutoff_map or {
        "1D": pd.Timestamp("2026-12-12"),
        "1W": pd.Timestamp("2026-09-28"),
        "1H": pd.Timestamp("2026-10-07"),
        "15m": pd.Timestamp("2026-10-03"),
    }

    keep_mask = pd.Series(True, index=old_df.index)
    old_ts = pd.to_datetime(old_df["timestamp"])
    for tf, cut in active_cutoffs.items():
        keep_mask &= ~((old_df["timeframe"] == tf) & (old_ts >= cut))
    retained = old_df.loc[keep_mask].copy()

    fund_cols = [
        "year", "quarter", "equity", "total_assets", "customer_deposits", "customer_loans",
        "loan_loss_reserve", "net_profit", "net_profit_ttm", "profit_before_tax",
        "net_interest_income", "net_interest_income_ttm", "roe", "roa", "nim", "ldr",
        "equity_ratio", "publish_time", "auditor_name", "audit_opinion_type", "is_big4_audited",
    ]
    avail_fund_cols = [c for c in fund_cols if c in old_df.columns]
    latest_fund = old_df.sort_values("timestamp").groupby("symbol", as_index=False)[avail_fund_cols].last()

    # Point-in-Time macro table capped at latest realized bar date (excludes forward-padded calendar rows like 2027-05-31)
    macro_cols_map = {
        "vn10y": "vn10y_yield",
        "yield_slope_10_2": "yield_slope_10_2",
        "is_yield_inverted": "is_yield_inverted",
        "slope_confidence": "slope_confidence",
        "refinancing_rate": "refinancing_rate",
        "interbank_on": "interbank_on",
        "usd_vnd_central": "usd_vnd_central",
    }
    macro_ready = pd.DataFrame()
    if macro_df is not None and not macro_df.empty and "date" in macro_df.columns:
        m_work = macro_df.copy()
        m_work["_macro_dt"] = pd.to_datetime(m_work["date"], errors="coerce", format="mixed").dt.normalize()
        today_norm = pd.Timestamp.now(tz="Asia/Saigon").tz_localize(None).normalize()
        m_work = m_work.dropna(subset=["_macro_dt"])
        m_work = m_work[m_work["_macro_dt"] <= today_norm].sort_values("_macro_dt")
        if not m_work.empty:
            keep_m = ["_macro_dt"]
            for src_col, dst_col in macro_cols_map.items():
                if src_col in m_work.columns:
                    m_work[dst_col] = m_work[src_col]
                else:
                    m_work[dst_col] = False if dst_col == "is_yield_inverted" else None
                keep_m.append(dst_col)
            # Only anchor on dates where at least one core macro indicator is observed (skip blank forward stubs)
            obs_cols = [c for c in ("vn10y_yield", "interbank_on", "usd_vnd_central", "refinancing_rate") if c in m_work.columns]
            if obs_cols:
                m_work = m_work.dropna(subset=obs_cols, how="all")
            macro_ready = m_work[keep_m].drop_duplicates(subset=["_macro_dt"], keep="last").sort_values("_macro_dt").reset_index(drop=True)

    calc_tz = getattr(old_df["_calculated_at"].dtype, "tz", None) if "_calculated_at" in old_df.columns else None
    now_tz = pd.Timestamp.now(tz=calc_tz if calc_tz is not None else "Asia/Saigon")
    bars_work = bars_df.copy().reset_index(drop=True)
    bars_work["bar_time"] = pd.to_datetime(bars_work["bar_time"])
    new_frames: List[pd.DataFrame] = []

    for tf, cut in active_cutoffs.items():
        tf_bars = bars_work[bars_work["timeframe"] == tf].sort_values(["symbol", "bar_time"]).reset_index(drop=True)
        if tf_bars.empty:
            continue
        warmup_days = 180 if tf == "1W" else 60
        hist_window = tf_bars[tf_bars["bar_time"] >= (cut - pd.Timedelta(days=warmup_days))].reset_index(drop=True)
        if hist_window.empty:
            continue
        g = hist_window.groupby("symbol", group_keys=False)
        prev_close = g["close"].shift(1)
        ratio = hist_window["close"] / prev_close.replace(0, np.nan)
        ratio_arr = ratio.to_numpy(dtype=float, na_value=np.nan)
        safe_log = np.full(len(ratio_arr), np.nan, dtype=float)
        pos_mask = np.isfinite(ratio_arr) & (ratio_arr > 0.0)
        safe_log[pos_mask] = np.log(ratio_arr[pos_mask])
        hist_window["log_return"] = safe_log
        hist_window["volatility_20"] = g["log_return"].apply(lambda s: s.rolling(20, min_periods=5).std() * np.sqrt(252.0))
        tp = (hist_window["high"] + hist_window["low"] + hist_window["close"]) / 3.0
        hist_window["_tpv"] = tp * hist_window["volume"]
        vol_sum = g["volume"].apply(lambda s: s.rolling(20, min_periods=1).sum()).replace(0, np.nan)
        hist_window["vwap"] = g["_tpv"].apply(lambda s: s.rolling(20, min_periods=1).sum()) / vol_sum
        hist_window["bb_middle"] = g["close"].apply(lambda s: s.rolling(20, min_periods=5).mean())
        bb_std = g["close"].apply(lambda s: s.rolling(20, min_periods=5).std())
        hist_window["bb_upper"] = hist_window["bb_middle"] + 2.0 * bb_std
        hist_window["bb_lower"] = hist_window["bb_middle"] - 2.0 * bb_std
        hist_window["bb_bandwidth"] = (hist_window["bb_upper"] - hist_window["bb_lower"]) / hist_window["bb_middle"].replace(0, np.nan)

        recent = hist_window[hist_window["bar_time"] >= cut].drop(columns=["_tpv"]).copy()
        if recent.empty:
            continue
        recent["feature_time"] = recent["bar_time"]
        recent["timestamp"] = recent["bar_time"]
        recent["date_id"] = pd.to_datetime(recent["date_id"]).dt.date
        recent["news_count_7d"] = 0.0
        recent["sentiment_score_weighted"] = None
        recent["sentiment_confidence_avg"] = None
        recent["_calculated_at"] = now_tz
        if not macro_ready.empty:
            recent["_macro_dt"] = pd.to_datetime(recent["date_id"]).dt.normalize()
            recent = pd.merge_asof(
                recent.sort_values("_macro_dt"),
                macro_ready,
                on="_macro_dt",
                direction="backward",
            ).drop(columns=["_macro_dt"])
            recent["is_yield_inverted"] = recent["is_yield_inverted"].astype("boolean").fillna(False).astype(bool)
        else:
            for dst_col in macro_cols_map.values():
                recent[dst_col] = False if dst_col == "is_yield_inverted" else None
        recent = recent.merge(latest_fund, on="symbol", how="left")
        for c in cols:
            if c not in recent.columns:
                recent[c] = None
        new_frames.append(recent[cols])

    if not new_frames:
        return old_df, 0

    non_empty_frames = [f for f in ([retained] + new_frames) if not f.empty]
    merged = pd.concat([f.dropna(axis=1, how="all") for f in non_empty_frames], ignore_index=True)
    for c in cols:
        dtype = old_df[c].dtype
        if c not in merged.columns:
            if pd.api.types.is_float_dtype(dtype):
                merged[c] = np.nan
            elif pd.api.types.is_datetime64_any_dtype(dtype):
                merged[c] = pd.Series(pd.NaT, index=merged.index, dtype=dtype)
            elif isinstance(dtype, pd.api.extensions.ExtensionDtype):
                merged[c] = pd.Series(pd.NA, index=merged.index, dtype=dtype)
            else:
                merged[c] = None
        elif merged[c].dtype != dtype and dtype != object:
            src_tz = getattr(merged[c].dtype, "tz", None)
            dst_tz = getattr(dtype, "tz", None)
            if pd.api.types.is_datetime64_any_dtype(dtype) and src_tz != dst_tz:
                has_aware = (src_tz is not None) or merged[c].map(lambda v: getattr(v, "tzinfo", None) is not None).any()
                if has_aware:
                    parsed_dt = pd.to_datetime(merged[c], errors="coerce", utc=True)
                    merged[c] = (
                        parsed_dt.dt.tz_convert(dst_tz)
                        if dst_tz is not None
                        else parsed_dt.dt.tz_localize(None)
                    )
                else:
                    parsed_dt = pd.to_datetime(merged[c], errors="coerce")
                    merged[c] = parsed_dt.dt.tz_localize(dst_tz) if dst_tz is not None else parsed_dt
                if merged[c].dtype != dtype:
                    merged[c] = merged[c].astype(dtype)
            elif pd.api.types.is_float_dtype(dtype) or not merged[c].isna().any():
                merged[c] = merged[c].astype(dtype)
    merged = merged[cols]
    if not pd.api.types.is_datetime64_any_dtype(merged["timestamp"].dtype):
        merged["timestamp"] = pd.to_datetime(merged["timestamp"])
    merged = merged.drop_duplicates(subset=["symbol", "timeframe", "timestamp"], keep="last")
    merged = merged.sort_values(["symbol", "timeframe", "timestamp"]).reset_index(drop=True)
    return merged, len(merged) - old_len


def main():
    store = GoldFeatureStore()
    df = store.build_features()
    store.export_dual_store(df)


if __name__ == "__main__":
    main()
