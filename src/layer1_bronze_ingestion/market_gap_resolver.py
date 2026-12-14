"""Module: src/layer1_bronze_ingestion/market_gap_resolver.py
===========================================================
Autonomous Market Gap Resolver & Auto-Backfill Service (SPEC-ORCH-002).

Tự động phát hiện khoảng trống chuỗi thời gian nến OHLCV (Gap Detection) theo từng mã
cổ phiếu ngân hàng và cào bù trực tiếp vào Lakehouse (SQLite & DuckDB).

Tính năng then chốt:
1. Per-Symbol Granular Gap Detection: Chống lỗ hổng che giấu nến rỗng (Global Masking).
2. Tự phục hồi & Resume: Chỉ cào những mã và khoảng ngày thực sự thiếu.
3. Nhận diện Ngày nghỉ lễ UBCKNN / Non-Trading Day: HTTP 200 [] được coi là ngày nghỉ hợp lệ.
4. Chống nghẽn mạng & HTTP 429: Inter-request pacing jitter (150ms-300ms) + exponential backoff.
5. Short-Lived DuckDB Connection: Chống lock file với Streamlit UI và background tasks.
6. Tính lũy đẳng 100%: Bảo vệ bằng checksum MD5 và Dedup key.
"""

from __future__ import annotations

import logging
import math
import os
import random
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

try:
    import duckdb
except ImportError:
    duckdb = None  # type: ignore

from src.layer1_bronze_ingestion.market_collector import (
    ALL_BANKING_SYMBOLS,
    MarketCollector,
)
from src.domain_banking_mdm.bank_entity_registry import (
    EXCHANGE_PRICE_LIMITS,
    _MDM_BANKS_DATA,
)

_SYMBOL_EXCHANGE_LIMIT: Dict[str, float] = {
    row["ticker"]: EXCHANGE_PRICE_LIMITS.get(row["current_exchange"], 0.07)
    for row in _MDM_BANKS_DATA
}

logger = logging.getLogger("lakehouse.market_gap_resolver")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("[%(asctime)s] [%(levelname)s] [GapResolver] %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


@dataclass(frozen=True)
class SymbolGapDetail:
    """Chi tiết khoảng trống nến cho từng mã cổ phiếu cụ thể."""
    symbol: str
    has_gap: bool
    latest_db_date: Optional[str]
    target_date: str
    gap_days: int
    fetch_start_date: Optional[str]
    fetch_end_date: Optional[str]


@dataclass
class GapAnalysisResult:
    """Kết quả phân tích khoảng trống dữ liệu nến trên toàn bộ danh mục."""
    has_gap: bool
    target_date: str
    lagging_symbols: List[str]
    up_to_date_symbols: List[str]
    details: Dict[str, SymbolGapDetail] = field(default_factory=dict)


class MarketGapResolver:
    """Service điều phối phát hiện và bù đắp khoảng trống nến thị trường."""

    def __init__(
        self,
        sqlite_path: str,
        duckdb_path: str,
        timeout: int = 15,
        collector: Optional[MarketCollector] = None,
        default_seed_date: str = "2021-01-01",
    ):
        self.sqlite_path = sqlite_path
        self.duckdb_path = duckdb_path
        self.timeout = timeout
        self.market_collector = collector or MarketCollector(timeout=timeout)
        self.default_seed_date = default_seed_date

    def analyze_gap(
        self,
        symbols: Optional[List[str]] = None,
        target_date: Optional[str] = None,
    ) -> GapAnalysisResult:
        """Phân tích khoảng trống thời gian cho từng mã ngân hàng độc lập.

        Args:
            symbols: Danh sách mã cần kiểm tra (mặc định: ALL_BANKING_SYMBOLS).
            target_date: Ngày mục tiêu cần nạp (định dạng YYYY-MM-DD, mặc định: hôm nay).

        Returns:
            GapAnalysisResult chứa danh sách lagging_symbols và chi tiết từng mã.
        """
        target_syms = [s.upper().strip() for s in (symbols or ALL_BANKING_SYMBOLS)]
        tgt_date_str = target_date or date.today().strftime("%Y-%m-%d")
        tgt_dt = datetime.strptime(tgt_date_str, "%Y-%m-%d").date()

        # 1. Truy vấn ngày nến lớn nhất của từng mã từ SQLite hoặc DuckDB
        symbol_max_dates: Dict[str, str] = {}
        if os.path.exists(self.sqlite_path):
            try:
                with sqlite3.connect(self.sqlite_path, timeout=30.0) as conn:
                    placeholders = ",".join(["?"] * len(target_syms))
                    query = f"""
                        SELECT symbol, MAX(substr(timestamp, 1, 10)) AS max_date
                        FROM market_bars
                        WHERE symbol IN ({placeholders})
                        GROUP BY symbol
                    """
                    cursor = conn.cursor()
                    for row in cursor.execute(query, target_syms).fetchall():
                        if row[0] and row[1]:
                            symbol_max_dates[row[0].upper()] = row[1]
            except Exception as e:
                logger.warning("Không thể đọc mốc ngày từ SQLite (%s). Thử DuckDB...", e)

        if not symbol_max_dates and duckdb and os.path.exists(self.duckdb_path):
            dconn = None
            try:
                dconn = duckdb.connect(self.duckdb_path, read_only=True)
                dconn.register("tmp_target_syms", pd.DataFrame({"sym": target_syms}))
                query = """
                    SELECT symbol, MAX(substr(timestamp, 1, 10)) AS max_date
                    FROM market_bars
                    WHERE symbol IN (SELECT sym FROM tmp_target_syms)
                    GROUP BY symbol
                """
                for row in dconn.execute(query).fetchall():
                    if row[0] and row[1]:
                        symbol_max_dates[row[0].upper()] = str(row[1])
            except Exception as e:
                logger.warning("Không thể đọc mốc ngày từ DuckDB: %s", e)
            finally:
                if dconn is not None:
                    try:
                        dconn.close()
                    except Exception:
                        pass

        # 2. Đánh giá khoảng trống cho từng mã
        lagging_symbols: List[str] = []
        up_to_date_symbols: List[str] = []
        details: Dict[str, SymbolGapDetail] = {}

        for sym in target_syms:
            max_d_str = symbol_max_dates.get(sym)
            if not max_d_str:
                # Chưa từng có nến -> Cào mầm từ default_seed_date
                start_fetch = self.default_seed_date
                gap_days = 999
                has_gap = True
            else:
                max_dt = datetime.strptime(max_d_str, "%Y-%m-%d").date()
                if max_dt < tgt_dt:
                    start_dt = max_dt + timedelta(days=1)
                    start_fetch = start_dt.strftime("%Y-%m-%d")
                    gap_days = (tgt_dt - max_dt).days
                    has_gap = True
                else:
                    start_fetch = None
                    gap_days = 0
                    has_gap = False

            detail = SymbolGapDetail(
                symbol=sym,
                has_gap=has_gap,
                latest_db_date=max_d_str,
                target_date=tgt_date_str,
                gap_days=gap_days,
                fetch_start_date=start_fetch,
                fetch_end_date=tgt_date_str if has_gap else None,
            )
            details[sym] = detail
            if has_gap:
                lagging_symbols.append(sym)
            else:
                up_to_date_symbols.append(sym)

        overall_has_gap = len(lagging_symbols) > 0
        return GapAnalysisResult(
            has_gap=overall_has_gap,
            target_date=tgt_date_str,
            lagging_symbols=lagging_symbols,
            up_to_date_symbols=up_to_date_symbols,
            details=details,
        )

    def resolve_gap(
        self,
        symbols: Optional[List[str]] = None,
        target_date: Optional[str] = None,
        force_fetch: bool = False,
        inter_request_sleep_sec: float = 0.15,
    ) -> Dict[str, Any]:
        """Tự động cào bù nến và đồng bộ nguyên tử vào Lakehouse.

        Returns:
            Dict chứa thống kê số lượng nến nạp và trạng thái từng mã.
        """
        analysis = self.analyze_gap(symbols=symbols, target_date=target_date)
        symbols_to_process = (
            analysis.lagging_symbols
            if not force_fetch
            else (symbols or ALL_BANKING_SYMBOLS)
        )

        if not symbols_to_process and not force_fetch:
            logger.info(
                "Lakehouse market bars are up-to-date (Mốc đích: %s). Bỏ qua bước cào mạng.",
                analysis.target_date,
            )
            return {
                "status": "UP_TO_DATE",
                "target_date": analysis.target_date,
                "lagging_symbols": [],
                "total_fetched": 0,
                "sqlite_inserted": 0,
                "duckdb_inserted": 0,
                "non_trading_symbols": [],
                "failed_symbols": [],
            }

        logger.info(
            "=== BẮT ĐẦU AUTO-BACKFILL (%d mã cần xử lý, Mốc đích: %s) ===",
            len(symbols_to_process),
            analysis.target_date,
        )

        enveloped_dfs: List[pd.DataFrame] = []
        non_trading_symbols: List[str] = []
        failed_symbols: List[Tuple[str, str]] = []
        total_fetched = 0

        for sym in symbols_to_process:
            detail = analysis.details.get(sym)
            start_date = (
                detail.fetch_start_date
                if (detail and detail.fetch_start_date)
                else analysis.target_date
            )
            end_date = analysis.target_date

            try:
                df = self.market_collector.fetch_bars(
                    symbol=sym,
                    start_date=start_date,
                    end_date=end_date,
                    timeframe="1D",
                )
                if df is None:
                    # Lỗi kết nối / HTTP lỗi sau khi cạn retries
                    failed_symbols.append((sym, "Network/HTTP error after retries"))
                    logger.warning("  [%s] Lỗi kết nối mạng/HTTP sau các lần thử lại (%s -> %s).", sym, start_date, end_date)
                elif df.empty:
                    # HTTP 200 và mảng nến rỗng: Ngày nghỉ lễ UBCKNN hoặc phiên không có giao dịch
                    non_trading_symbols.append(sym)
                    logger.info("  [%s] Không có nến trả về (%s -> %s). Coi là ngày nghỉ lễ / Non-Trading Day.", sym, start_date, end_date)
                else:
                    df["data_tier"] = "REAL_API"
                    # Kiểm tra đứt gãy chia tách / cổ tức cổ phiếu tại điểm nối với nến cũ
                    if self._has_corporate_action_jump(sym, df):
                        logger.warning(
                            "  [%s] Phát hiện đứt gãy chia tách (> trần sàn + 2%%). Kích hoạt Full History Adjusted Resync từ 2018-01-01...",
                            sym,
                        )
                        full_df = self.market_collector.fetch_bars(
                            symbol=sym,
                            start_date="2018-01-01",
                            end_date=end_date,
                            timeframe="1D",
                        )
                        if full_df is not None and not full_df.empty:
                            full_df["data_tier"] = "REAL_API"
                            self._delete_symbol_1d_bars_sqlite(sym)
                            df = full_df
                    enveloped = self.market_collector.attach_audit_envelope(df)
                    enveloped_dfs.append(enveloped)
                    total_fetched += len(enveloped)
                    logger.info("  [%s] Thu thập %d nến (%s -> %s)", sym, len(enveloped), start_date, end_date)
            except Exception as exc:
                logger.error("  [%s] Lỗi ngoại lệ khi cào nến: %s", sym, exc)
                failed_symbols.append((sym, str(exc)))

            # Pacing giữa các requests để tránh HTTP 429
            if inter_request_sleep_sec > 0:
                time.sleep(inter_request_sleep_sec + random.uniform(0.02, 0.08))

        # Nếu toàn bộ các mã đều thất bại do lỗi mạng -> Ném RuntimeError để Airflow retry
        if len(failed_symbols) == len(symbols_to_process) and len(symbols_to_process) > 0:
            err_msg = (
                f"Market API unreachable: Toàn bộ mã cổ phiếu đều thất bại ({len(failed_symbols)}/{len(symbols_to_process)}). "
                f"Lỗi tiêu biểu: {failed_symbols[0][1]}"
            )
            logger.critical(err_msg)
            raise RuntimeError(err_msg)

        sqlite_inserted = 0
        duckdb_inserted = 0

        if enveloped_dfs:
            combined_df = pd.concat(enveloped_dfs, ignore_index=True)

            # 1. Ghi SQLite Landing Zone (Idempotent: INSERT OR IGNORE)
            sqlite_inserted = self._write_to_sqlite(combined_df)

            # 2. Ghi DuckDB (nếu bảng tồn tại dạng BASE TABLE như trong unit test)
            duckdb_inserted = self._write_to_duckdb(combined_df)

        logger.info(
            "Auto-Backfill hoàn tất: Đã lấy %d nến | SQLite inserted: %d | DuckDB inserted: %d | Non-trading: %d | Lỗi: %d",
            total_fetched,
            sqlite_inserted,
            duckdb_inserted,
            len(non_trading_symbols),
            len(failed_symbols),
        )

        return {
            "status": "SUCCESS",
            "target_date": analysis.target_date,
            "symbols_processed": len(symbols_to_process),
            "total_fetched": total_fetched,
            "sqlite_inserted": sqlite_inserted,
            "duckdb_inserted": duckdb_inserted,
            "non_trading_symbols": non_trading_symbols,
            "failed_symbols": [s[0] for s in failed_symbols],
        }

    def _write_to_sqlite(self, df: pd.DataFrame) -> int:
        """Ghi nến vào SQLite an toàn với WAL mode, busy timeout và total_changes."""
        if df.empty or not os.path.exists(self.sqlite_path):
            return 0

        insert_sql = """
            INSERT OR IGNORE INTO market_bars 
            (timestamp, symbol, timeframe, open, high, low, close, volume, 
             _id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version, data_tier)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        rows = [
            (
                str(r.get("timestamp")),
                str(r.get("symbol")),
                str(r.get("timeframe", "1D")),
                float(r.get("open", 0.0)),
                float(r.get("high", 0.0)),
                float(r.get("low", 0.0)),
                float(r.get("close", 0.0)),
                int(r.get("volume", 0)),
                str(r.get("_id", "")),
                str(r.get("_source", "")),
                str(r.get("_ingested_at", "")),
                str(r.get("_source_url", "")),
                str(r.get("_checksum_md5", "")),
                str(r.get("_schema_version", "1.0.0")),
                str(r.get("data_tier", "REAL_API")),
            )
            for r in df.to_dict("records")
        ]

        with sqlite3.connect(self.sqlite_path, timeout=60.0) as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA busy_timeout = 60000;")
            before_changes = conn.total_changes
            conn.executemany(insert_sql, rows)
            conn.commit()
            return conn.total_changes - before_changes

    def _write_to_duckdb(self, df: pd.DataFrame) -> int:
        """Write to DuckDB market_bars table if it is a BASE TABLE (such as in mock/isolated tests).
        In production Medallion, bronze.market_bars is managed via Parquet ZSTD by cli_02.
        """
        if df.empty:
            return 0
        inserted_cnt = 0
        try:
            import duckdb
            dconn = duckdb.connect(str(self.duckdb_path))
            tbl_type = dconn.execute(
                "SELECT table_type FROM information_schema.tables WHERE table_name = 'market_bars'"
            ).fetchone()
            if tbl_type and tbl_type[0] == "BASE TABLE":
                before_cnt = dconn.execute("SELECT count(*) FROM market_bars").fetchone()[0]
                dconn.register("df_to_ins", df)
                dconn.execute("""
                    INSERT INTO market_bars BY NAME 
                    SELECT df.* FROM df_to_ins df
                    WHERE NOT EXISTS (
                        SELECT 1 FROM market_bars mb 
                        WHERE mb.symbol = df.symbol 
                          AND mb.timeframe = df.timeframe 
                          AND mb.timestamp = df.timestamp
                    )
                """)
                after_cnt = dconn.execute("SELECT count(*) FROM market_bars").fetchone()[0]
                inserted_cnt = after_cnt - before_cnt
            dconn.close()
        except Exception as exc:
            logger.debug("[GapResolver] DuckDB insert skipped or unneeded: %s", exc)
        return inserted_cnt

    def _get_price_jump_threshold(self, symbol: str) -> float:
        """Ngưỡng biến động hợp lệ tối đa = biên độ trần sàn + 2%."""
        limit = _SYMBOL_EXCHANGE_LIMIT.get(symbol.upper(), 0.07)
        return round(limit + 0.02, 4)

    def _has_corporate_action_jump(self, symbol: str, new_df: pd.DataFrame) -> bool:
        """Kiểm tra tỷ suất biến động giữa nến cũ cuối cùng trong SQLite và nến mới đầu tiên."""
        if new_df.empty or not os.path.exists(self.sqlite_path):
            return False
        try:
            with sqlite3.connect(self.sqlite_path, timeout=30.0) as conn:
                row = conn.execute(
                    """
                    SELECT close FROM market_bars
                    WHERE symbol = ? AND timeframe = '1D' AND close > 0
                    ORDER BY substr(timestamp, 1, 10) DESC
                    LIMIT 1
                    """,
                    (symbol.upper(),),
                ).fetchone()
            if not row or not row[0]:
                return False
            old_close = float(row[0])
            if old_close < 500.0:
                old_close *= 1000.0
            first_new_close = float(new_df.sort_values("timestamp").iloc[0]["close"])
            if first_new_close < 500.0:
                first_new_close *= 1000.0
            if old_close <= 0 or first_new_close <= 0:
                return False
            log_ret = abs(math.log(first_new_close / old_close))
            return log_ret > self._get_price_jump_threshold(symbol)
        except Exception as exc:
            logger.debug("[GapResolver] Corporate action jump check skipped for %s: %s", symbol, exc)
            return False

    def _delete_symbol_1d_bars_sqlite(self, symbol: str) -> None:
        """Xóa nến 1D cũ của mã khi cần hồi tố toàn bộ lịch sử đã điều chỉnh."""
        if not os.path.exists(self.sqlite_path):
            return
        with sqlite3.connect(self.sqlite_path, timeout=60.0) as conn:
            conn.execute("PRAGMA busy_timeout = 60000;")
            conn.execute("DELETE FROM market_bars WHERE symbol = ? AND timeframe = '1D'", (symbol.upper(),))
            try:
                conn.execute("DELETE FROM silver_market_bars_clean WHERE symbol = ? AND timeframe = '1D'", (symbol.upper(),))
            except sqlite3.OperationalError:
                pass
            conn.commit()

    def detect_and_resync_corporate_actions(
        self,
        symbols: Optional[List[str]] = None,
        target_date: Optional[str] = None,
        lookback_days: int = 365,
    ) -> List[str]:
        """Quét nến 1D hiện có trong SQLite để phát hiện đứt gãy chia tách chưa hồi tố và tự động resync."""
        if not os.path.exists(self.sqlite_path):
            return []
        target_syms = [s.upper().strip() for s in (symbols or ALL_BANKING_SYMBOLS)]
        end_date = target_date or date.today().strftime("%Y-%m-%d")
        cutoff_date = (date.today() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        resynced: List[str] = []

        with sqlite3.connect(self.sqlite_path, timeout=30.0) as conn:
            for sym in target_syms:
                rows = conn.execute(
                    """
                    SELECT substr(timestamp, 1, 10) AS d, close
                    FROM market_bars
                    WHERE symbol = ? AND timeframe = '1D' AND close > 0 AND substr(timestamp, 1, 10) >= ?
                    ORDER BY d ASC
                    """,
                    (sym, cutoff_date),
                ).fetchall()
                if len(rows) < 2:
                    continue
                thresh = self._get_price_jump_threshold(sym)
                has_jump = False
                prev_c = float(rows[0][1])
                if prev_c < 500.0:
                    prev_c *= 1000.0
                for _, raw_c in rows[1:]:
                    curr_c = float(raw_c)
                    if curr_c < 500.0:
                        curr_c *= 1000.0
                    if prev_c > 0 and curr_c > 0 and abs(math.log(curr_c / prev_c)) > thresh:
                        has_jump = True
                        break
                    prev_c = curr_c
                if has_jump:
                    logger.warning("[%s] Phát hiện đứt gãy chia tách trong dữ liệu hiện có. Đang hồi tố toàn bộ lịch sử từ 2018-01-01...", sym)
                    full_df = self.market_collector.fetch_bars(
                        symbol=sym,
                        start_date="2018-01-01",
                        end_date=end_date,
                        timeframe="1D",
                    )
                    if full_df is not None and not full_df.empty:
                        full_df["data_tier"] = "REAL_API"
                        enveloped = self.market_collector.attach_audit_envelope(full_df)
                        self._delete_symbol_1d_bars_sqlite(sym)
                        self._write_to_sqlite(enveloped)
                        resynced.append(sym)
                        time.sleep(0.15)
        return resynced
