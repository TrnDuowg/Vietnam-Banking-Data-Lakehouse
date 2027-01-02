"""DuckDB Vectorized Serving Client.

Phục vụ truy vấn độ trễ thấp (< 150ms) cho FastAPI Serving Layer qua DuckDB Read-Only:
1. Giới hạn bộ nhớ và luồng xử lý qua `LAKEHOUSE_MAX_MEMORY` / `LAKEHOUSE_THREADS`.
2. Đọc trực tiếp từ Parquet Zone 3 và schema `gold.*` trên `banking_lakehouse.duckdb`.
3. Tối ưu hóa thực thi vector hóa SIMD với reader/writer gate phục vụ Single-Writer ETL.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import re
import os
import sys
import time
import threading
import duckdb
import pandas as pd
from typing import Optional, Dict, Any, List, Iterator, Callable

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FEATURE_STORE_DIR,
)
from src.foundation.config_loader import settings

GOLD_SERVING_DIR = str(GOLD_FEATURE_STORE_DIR)
DUCKDB_PATH = str(DUCKDB_LAKEHOUSE_PATH)



_MAX_MEMORY_RE = re.compile(r"^\d+(?:\.\d+)?(?:B|KB|MB|GB|KiB|MiB|GiB)$", re.IGNORECASE)


class DuckDBServingClient:
    """Client truy vấn vector hóa qua DuckDB C++ Engine với phòng thủ SQL Injection & Path Traversal."""

    TIMEFRAME_CANONICAL_MAP = {
        "1D": "1D",
        "1d": "1D",
        "1H": "1H",
        "1h": "1H",
        "1W": "1W",
        "1w": "1W",
        "15m": "15m",
        "15M": "15m",
        "30m": "30m",
        "30M": "30m",
        "5m": "5m",
        "5M": "5m",
        "1m": "1m",
        "1M": "1m",
    }
    ALLOWED_TIMEFRAMES = set(TIMEFRAME_CANONICAL_MAP.keys())

    def __init__(
        self,
        gold_serving_dir: str = GOLD_SERVING_DIR,
        duckdb_path: str = DUCKDB_PATH,
        max_memory: Optional[str] = None,
        threads: Optional[int] = None,
        git_root: Optional[str] = None,
        git_ref_name: str = "main",
        ref_check_ttl_sec: float = 1.0,
        on_ref_change: Optional[Callable[[Optional[str], str], None]] = None,
    ):
        self.gold_serving_dir = os.path.realpath(gold_serving_dir)
        self.duckdb_path = ":memory:" if duckdb_path == ":memory:" else os.path.realpath(duckdb_path)
        self._git_root: Optional[str] = os.path.realpath(git_root) if git_root else None
        self._git_ref_name: str = git_ref_name
        self._ref_check_ttl_sec: float = max(0.0, float(ref_check_ttl_sec))
        self._on_ref_change = on_ref_change
        self._last_ref_check_mono: float = 0.0
        self._active_commit_id: Optional[str] = None
        raw_mem = str(
            max_memory
            or os.getenv("LAKEHOUSE_MAX_MEMORY")
            or getattr(settings, "duckdb_memory_limit", "512MB")
        ).strip()
        if not _MAX_MEMORY_RE.match(raw_mem):
            raise ValueError(f"Invalid DuckDB max_memory value: {raw_mem!r}")
        self.max_memory = raw_mem
        self.threads = max(
            1,
            int(
                threads
                or (int(os.getenv("LAKEHOUSE_THREADS")) if os.getenv("LAKEHOUSE_THREADS") else None)
                or getattr(settings, "duckdb_threads", 4)
            ),
        )
        self._local = threading.local()
        self._connections_lock = threading.Lock()
        self._rw_cond = threading.Condition(self._connections_lock)
        self._open_connections: set[Any] = set()
        self._generation: int = 0
        self._active_readers: int = 0
        self._writer_active: bool = False
        if self._git_root:
            self.resolve_active_duckdb_path(force=True)

    @property
    def active_commit_id(self) -> Optional[str]:
        with self._rw_cond:
            return self._active_commit_id

    @property
    def generation(self) -> int:
        with self._rw_cond:
            return self._generation

    def resolve_active_duckdb_path(self, *, force: bool = False) -> str:
        """Watch `<git_root>/refs/heads/<ref>` (TTL-cached) and hot-switch thin DuckDB catalog."""
        if not self._git_root:
            return self.duckdb_path

        encoded_ref = self._git_ref_name.replace("/", "__")
        ref_file = os.path.join(self._git_root, "refs", "heads", encoded_ref)
        catalogs_root = os.path.realpath(os.path.join(self._git_root, "catalogs"))

        callback_args: Optional[tuple[Optional[str], str]] = None
        with self._rw_cond:
            now_mono = time.monotonic()
            if (
                not force
                and self._active_commit_id is not None
                and (now_mono - self._last_ref_check_mono) < self._ref_check_ttl_sec
            ):
                return self.duckdb_path

            self._last_ref_check_mono = now_mono
            if not os.path.isfile(ref_file):
                return self.duckdb_path
            try:
                with open(ref_file, "r", encoding="utf-8") as fh:
                    commit_id = fh.read().strip().lower()
            except OSError:
                return self.duckdb_path

            if not commit_id or not re.match(r"^[0-9a-f]{12,64}$", commit_id):
                return self.duckdb_path

            candidate_catalog = os.path.realpath(os.path.join(catalogs_root, f"{commit_id}.duckdb"))
            if not candidate_catalog.startswith(catalogs_root + os.sep) or not os.path.isfile(candidate_catalog):
                return self.duckdb_path

            if commit_id != self._active_commit_id:
                old_cid = self._active_commit_id
                self._active_commit_id = commit_id
                self.duckdb_path = candidate_catalog
                self._generation += 1
                if old_cid is not None and self._on_ref_change is not None:
                    callback_args = (old_cid, commit_id)
            active_path = self.duckdb_path

        if callback_args is not None and self._on_ref_change is not None:
            self._on_ref_change(callback_args[0], callback_args[1])

        return active_path

    def _connect_with_retry(
        self,
        max_retries: int = 5,
        base_delay: float = 0.05,
        target_path: Optional[str] = None,
    ) -> duckdb.DuckDBPyConnection:
        """Thử kết nối DuckDB ở chế độ read_only=True với cơ chế Exponential Backoff + Jitter để chống tranh chấp khóa (Lock Contention)."""
        import random
        db_path = target_path if target_path is not None else self.duckdb_path
        if db_path == ":memory:":
            return duckdb.connect(":memory:")

        if not os.path.exists(db_path):
            raise FileNotFoundError(f"CSDL DuckDB không tồn tại tại: {db_path}")

        last_error = None
        for attempt in range(max_retries):
            try:
                conn = duckdb.connect(db_path, read_only=True)
                return conn
            except (duckdb.IOException, duckdb.ConnectionException) as e:
                last_error = e
                if attempt == max_retries - 1:
                    raise
                jitter = random.uniform(0.01, 0.05)
                delay = (base_delay * (2 ** attempt)) + jitter
                time.sleep(delay)
        raise last_error or RuntimeError(f"Không thể kết nối CSDL DuckDB tại: {db_path}")

    def _get_connection(self) -> duckdb.DuckDBPyConnection:
        """Cấp connection DuckDB Read-Only độc lập cho từng worker thread và tự động mở lại khi generation thay đổi."""
        for attempt in range(2):
            if self._git_root:
                self.resolve_active_duckdb_path()
            with self._rw_cond:
                if self._writer_active:
                    raise duckdb.IOException("DuckDB Single-Writer job is currently active")
                current_gen = self._generation
                active_db_path = self.duckdb_path

            local_conn = getattr(self._local, "conn", None)
            local_gen = getattr(self._local, "generation", -1)
            if local_conn is not None and local_gen == current_gen:
                return local_conn

            if local_conn is not None:
                self._local.conn = None
                self._local.generation = -1
                try:
                    local_conn.close()
                except Exception:
                    pass
                with self._rw_cond:
                    self._open_connections.discard(local_conn)

            conn = self._connect_with_retry(target_path=active_db_path)
            try:
                conn.execute(f"SET max_memory = '{self.max_memory}'")
                conn.execute(f"SET threads = {int(self.threads)}")
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
                raise

            with self._rw_cond:
                if self._writer_active:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    raise duckdb.IOException("DuckDB connections paused for active writer")
                if self._generation != current_gen:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    if attempt == 0:
                        continue
                    raise duckdb.IOException("DuckDB catalog generation changed concurrently during connect")
                self._local.is_direct_file = (active_db_path != ":memory:")
                self._local.lakehouse_attached = (active_db_path != ":memory:")
                self._local.generation = current_gen
                self._open_connections.add(conn)
                self._local.conn = conn
                return conn
        raise duckdb.IOException("DuckDB connection acquisition exceeded retry limit")

    @contextmanager
    def open_readonly_session(self) -> Iterator[duckdb.DuckDBPyConnection]:
        """Giữ reader lease để ngăn đóng kết nối giữa chừng trong lúc writer chờ bàn giao khóa."""
        with self._rw_cond:
            if self._writer_active:
                raise duckdb.IOException("DuckDB Single-Writer job is currently active")
            self._active_readers += 1
        try:
            yield self._get_connection()
        finally:
            with self._rw_cond:
                self._active_readers = max(0, self._active_readers - 1)
                self._rw_cond.notify_all()

    def release_all_connections(self, wait_timeout: float = 5.0) -> int:
        """Đợi các query đang chạy hoàn tất rồi đóng toàn bộ kết nối Read-Only để nhường khóa ghi Single-Writer."""
        deadline = time.monotonic() + max(0.0, wait_timeout)
        with self._rw_cond:
            while self._active_readers > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._rw_cond.wait(timeout=remaining)
            self._generation += 1
            conns = list(self._open_connections)
            self._open_connections.clear()

        closed_count = 0
        for c in conns:
            try:
                c.close()
                closed_count += 1
            except Exception:
                pass

        if getattr(self._local, "conn", None) is not None:
            self._local.conn = None
            self._local.generation = -1
        return closed_count

    def begin_writer_pause(self, wait_timeout: float = 5.0) -> int:
        """Chặn mở connection đọc mới, đợi reader đang chạy xong và đóng sạch handle trước khi ghi DuckDB."""
        with self._rw_cond:
            self._writer_active = True
        return self.release_all_connections(wait_timeout=wait_timeout)

    def end_writer_pause(self) -> None:
        """Mở lại cổng đọc DuckDB sau khi job Single-Writer kết thúc."""
        with self._rw_cond:
            self._writer_active = False
            self._rw_cond.notify_all()

    @property
    def conn(self) -> duckdb.DuckDBPyConnection:
        """Property tương thích ngược cho phép gọi self.conn an toàn đa luồng."""
        return self._get_connection()

    @property
    def _lakehouse_attached(self) -> bool:
        self._get_connection()
        return getattr(self._local, "lakehouse_attached", False)

    @_lakehouse_attached.setter
    def _lakehouse_attached(self, val: bool) -> None:
        self._get_connection()
        self._local.lakehouse_attached = val

    def query(self, sql: str, params: Optional[List[Any]] = None) -> pd.DataFrame:
        """Thực thi câu lệnh SQL tham số hóa an toàn và trả về pandas DataFrame."""
        with self.open_readonly_session() as conn:
            if params is not None:
                return conn.execute(sql, params).df()
            return conn.execute(sql).df()

    def query_dict(self, sql: str, params: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
        """Thực thi câu lệnh SQL và trả về danh sách dicts với None thay thế cho NaN để an toàn cho JSON serialization."""
        import numpy as np
        df = self.query(sql, params)
        if df.empty:
            return []
        df = df.replace({np.nan: None})
        return df.to_dict(orient="records")

    def query_one(self, sql: str, params: Optional[List[Any]] = None) -> Optional[Dict[str, Any]]:
        """Thực thi SQL và trả về 1 bản ghi duy nhất dạng dict hoặc None."""
        records = self.query_dict(sql, params)
        return records[0] if records else None

    def _validate_symbol(self, symbol: str) -> str:
        """Xác thực mã cổ phiếu ngân hàng chống SQL Injection và Path Traversal."""
        sym = symbol.strip().upper()
        if not re.match(r"^[A-Z0-9]{3,10}$", sym):
            raise ValueError(f"Mã symbol không hợp lệ: '{symbol}'")
        return sym

    def _validate_timeframe(self, timeframe: str) -> str:
        """Xác thực và chuẩn hóa khung thời gian theo định dạng thư mục Lakehouse."""
        tf = timeframe.strip()
        canonical = self.TIMEFRAME_CANONICAL_MAP.get(tf) or self.TIMEFRAME_CANONICAL_MAP.get(tf.lower()) or self.TIMEFRAME_CANONICAL_MAP.get(tf.upper())
        if not canonical:
            raise ValueError(f"Khung thời gian không hợp lệ: '{timeframe}'")
        return canonical

    def _validate_date(self, date_str: Optional[str]) -> Optional[str]:
        """Xác thực chuỗi ngày chuẩn ISO 8601."""
        if not date_str:
            return None
        s = date_str.strip()
        if not re.match(r"^\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2})?$", s):
            raise ValueError(f"Định dạng ngày không hợp lệ: '{date_str}'")
        return s

    def query_bars_with_features(
        self,
        symbol: str,
        timeframe: str = "1D",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 1000
    ) -> pd.DataFrame:
        """Truy vấn nến và các chỉ số lượng tử an toàn bằng Parameterized Query."""
        # 1. Xác thực tham số đầu vào
        clean_sym = self._validate_symbol(symbol) if symbol else ""
        clean_tf = self._validate_timeframe(timeframe) if timeframe else "1D"
        clean_start = self._validate_date(start_date)
        clean_end = self._validate_date(end_date)
        clean_limit = max(1, min(int(limit), 500000))

        # 2. Xây dựng đường dẫn an toàn với kiểm tra Path Traversal
        symbol_parquet = os.path.realpath(os.path.join(
            self.gold_serving_dir,
            f"timeframe={clean_tf}",
            f"symbol={clean_sym}",
            "data.parquet"
        ))
        if not symbol_parquet.startswith(self.gold_serving_dir):
            raise ValueError("Phát hiện nguy cơ Path Traversal trong đường dẫn symbol!")

        tf_parquet = os.path.realpath(os.path.join(
            self.gold_serving_dir,
            f"timeframe={clean_tf}",
            "features.parquet"
        ))
        main_parquet = os.path.realpath(os.path.join(self.gold_serving_dir, "gold_fact_bank_features.parquet"))
        if not os.path.exists(main_parquet):
            main_parquet = os.path.realpath(os.path.join(self.gold_serving_dir, "gold_bank_features.parquet"))


        where_clauses = []
        filter_params = []

        # 3. Lựa chọn nguồn dữ liệu tối ưu nhất (Parameterized + Freshness Guard)
        if self._git_root:
            self.resolve_active_duckdb_path()
            use_symbol_pq = False
            use_tf_pq = False
        else:
            main_mtime = os.path.getmtime(main_parquet) if os.path.exists(main_parquet) else 0.0
            use_symbol_pq = os.path.exists(symbol_parquet) and (
                main_mtime == 0.0 or os.path.getmtime(symbol_parquet) >= main_mtime - 5.0
            )
            use_tf_pq = os.path.exists(tf_parquet) and (
                main_mtime == 0.0 or os.path.getmtime(tf_parquet) >= main_mtime - 5.0
            )

        if use_symbol_pq:
            source = "read_parquet(?)"
            source_params = [symbol_parquet]
            if clean_start:
                where_clauses.append("timestamp >= ?")
                filter_params.append(clean_start)
            if clean_end:
                where_clauses.append("timestamp <= ?")
                filter_params.append(clean_end)
        elif use_tf_pq:
            source = "read_parquet(?)"
            source_params = [tf_parquet]
            if clean_sym:
                where_clauses.append("symbol = ?")
                filter_params.append(clean_sym)
            if clean_start:
                where_clauses.append("timestamp >= ?")
                filter_params.append(clean_start)
            if clean_end:
                where_clauses.append("timestamp <= ?")
                filter_params.append(clean_end)
        elif not self._git_root and os.path.exists(main_parquet):
            source = "read_parquet(?)"
            source_params = [main_parquet]
            if clean_sym:
                where_clauses.append("symbol = ?")
                filter_params.append(clean_sym)
            if clean_tf:
                where_clauses.append("timeframe = ?")
                filter_params.append(clean_tf)
            if clean_start:
                where_clauses.append("timestamp >= ?")
                filter_params.append(clean_start)
            if clean_end:
                where_clauses.append("timestamp <= ?")
                filter_params.append(clean_end)
        elif os.path.exists(self.duckdb_path):
            # Initialize thread-local connection BEFORE checking `is_direct_file` on a fresh worker thread
            conn_init = self._get_connection()
            if getattr(self._local, "is_direct_file", False) or self._git_root:
                source = "gold.fact_bank_features"
            else:
                if not getattr(self._local, "lakehouse_attached", False):
                    safe_db_path = self.duckdb_path.replace("\\", "/")
                    conn_init.execute(f"ATTACH '{safe_db_path}' AS lakehouse (READ_ONLY)")
                    self._local.lakehouse_attached = True
                source = "lakehouse.gold.fact_bank_features"
            source_params = []
            if clean_sym:
                where_clauses.append("symbol = ?")
                filter_params.append(clean_sym)
            if clean_tf:
                where_clauses.append("timeframe = ?")
                filter_params.append(clean_tf)
            if clean_start:
                where_clauses.append("timestamp >= ?")
                filter_params.append(clean_start)
            if clean_end:
                where_clauses.append("timestamp <= ?")
                filter_params.append(clean_end)
        else:
            return pd.DataFrame()

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        query = f"""
            SELECT *
            FROM {source}
            {where_sql}
            ORDER BY timestamp DESC
            LIMIT ?
        """
        all_params = source_params + filter_params + [clean_limit]

        with self.open_readonly_session() as conn:
            df = conn.execute(query, all_params).df()
        return df.sort_values("timestamp").reset_index(drop=True) if not df.empty else df

    def benchmark_query_latency(self, symbol: str = "VCB", timeframe: str = "1D", limit: int = 1000) -> Dict[str, Any]:
        """Đo lường độ trễ truy vấn (SLA < 150ms theo đặc tả ADR-002)."""
        t0 = time.perf_counter()
        df = self.query_bars_with_features(symbol=symbol, timeframe=timeframe, limit=limit)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "rows_returned": len(df),
            "latency_ms": round(elapsed_ms, 2),
            "sla_target_ms": 150.0,
            "sla_passed": elapsed_ms < 150.0
        }

    @staticmethod
    def today_ict_str() -> str:
        """Trả về ngày hiện tại theo múi giờ Việt Nam (UTC+7) định dạng YYYY-MM-DD."""
        return datetime.now(timezone(timedelta(hours=7))).date().isoformat()

    def query_macro_daily(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: int = 1000
    ) -> pd.DataFrame:
        """Truy vấn bảng sự kiện vĩ mô fact_macro_daily với Parameterized Query an toàn."""
        clean_start = self._validate_date(start_date)
        clean_end = self._validate_date(end_date)
        clean_limit = max(1, min(int(limit), 500000))

        where_clauses: List[str] = []
        filter_params = []
        if clean_start:
            where_clauses.append("date >= ?")
            filter_params.append(clean_start)
        if clean_end:
            where_clauses.append("date <= ?")
            filter_params.append(clean_end)
        else:
            today_ict = self.today_ict_str()
            where_clauses.append(
                "date <= ? AND (usd_vnd_central IS NOT NULL OR usd_vnd_vcb_sell IS NOT NULL OR interbank_on IS NOT NULL OR COALESCE(vn02y_locf_lag_days, 0) = 0)"
            )
            filter_params.append(today_ict)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        query = f"""
            SELECT *
            FROM gold.fact_macro_daily
            {where_sql}
            ORDER BY date DESC
            LIMIT ?
        """
        all_params = filter_params + [clean_limit]
        with self.open_readonly_session() as conn:
            df = conn.execute(query, all_params).df()
        return df.sort_values("date").reset_index(drop=True) if not df.empty else df

    def benchmark_macro_latency(self, limit: int = 1000) -> Dict[str, Any]:
        """Đo lường độ trễ truy vấn dữ liệu vĩ mô fact_macro_daily (SLA < 150ms)."""
        t0 = time.perf_counter()
        df = self.query_macro_daily(limit=limit)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        return {
            "view_name": "fact_macro_daily",
            "rows_returned": len(df),
            "latency_ms": round(elapsed_ms, 2),
            "sla_target_ms": 150.0,
            "sla_passed": elapsed_ms < 150.0
        }


