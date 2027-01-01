"""Production Data Engineering SLA Freshness, Storage & Security Watchdog Services."""

from __future__ import annotations

import shutil
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import duckdb

from config.paths import LAKEHOUSE_DATA_ROOT
from src.serving.components.data_loader import get_duckdb_client
from src.serving.ops_control.db.connection import (
    get_sqlite_connection,
    get_sqlite_readonly_connection,
)
from src.serving.ops_control.middleware.audit_buffer import (
    EMERGENCY_LOG_DIR,
    audit_queue,
    get_dropped_logs_count,
    get_flusher_backoff_seconds,
)
from src.serving.ops_control.schemas.monitoring_schemas import (
    AuditQueueHealth,
    OffendingIpItem,
    SecurityWatchResponse,
    SlaFreshnessResponse,
    StorageHealthSummary,
    TableSlaItem,
)

ICT_TZ = timezone(timedelta(hours=7))
SLA_CACHE_TTL_SECONDS = 30
_SLA_CACHE_LOCK = threading.Lock()
_SLA_CACHE_GEN = 0
_SLA_CACHE: Dict[str, Any] = {"expires_at": 0.0, "payload": None}


def invalidate_sla_cache() -> None:
    """Clear in-memory SLA cache safely across threads."""
    global _SLA_CACHE_GEN
    with _SLA_CACHE_LOCK:
        _SLA_CACHE_GEN += 1
        _SLA_CACHE["expires_at"] = 0.0
        _SLA_CACHE["payload"] = None


def _count_spillover_lines() -> Tuple[bool, int]:
    spill_path = EMERGENCY_LOG_DIR / "emergency_audit_spillover.jsonl"
    if not spill_path.exists():
        return False, 0
    try:
        with spill_path.open("r", encoding="utf-8", errors="ignore") as f:
            return True, sum(1 for line in f if line.strip())
    except OSError:
        return True, 0


def _collect_storage_health() -> StorageHealthSummary:
    root_path = Path(LAKEHOUSE_DATA_ROOT)
    usage = shutil.disk_usage(root_path if root_path.exists() else Path.cwd())
    gold_dir = root_path / "04_gold_analytical"
    parquet_files = list(gold_dir.rglob("*.parquet")) if gold_dir.exists() else []
    total_bytes = sum(p.stat().st_size for p in parquet_files if p.is_file())
    spill_exists, spill_lines = _count_spillover_lines()
    return StorageHealthSummary(
        storage_root=root_path.name,
        free_disk_gb=round(usage.free / (1024**3), 2),
        total_disk_gb=round(usage.total / (1024**3), 2),
        gold_parquet_files=len(parquet_files),
        gold_parquet_mb=round(total_bytes / (1024**2), 2),
        spillover_lines=spill_lines,
        spillover_file_exists=spill_exists,
    )


def _compute_expected_eod_date(client: Any) -> str:
    """Compute expected EOD trading date in ICT (16:00 ICT cutoff for EOD ETL)."""
    now_ict = datetime.now(ICT_TZ)
    cutoff_date = now_ict.date() if now_ict.hour >= 16 else (now_ict.date() - timedelta(days=1))

    try:
        cal_rows = client.query_dict(
            """
            SELECT CAST(MAX(calendar_date) AS VARCHAR) AS expected_dt
            FROM mdm.vn_trading_calendar
            WHERE is_trading_day = 1
              AND calendar_date <= ?
            """,
            [cutoff_date.isoformat()],
        )
        if cal_rows and cal_rows[0].get("expected_dt"):
            return str(cal_rows[0]["expected_dt"])[:10]
    except Exception:
        pass

    # Fallback weekday lookup (handles dates beyond calendar horizon)
    d = cutoff_date
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.isoformat()


def _parse_iso_date(val: Any) -> Optional[date]:
    if val is None:
        return None
    s = str(val).strip()[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _classify_lag(lag_days: Optional[int], warn_after: int, breach_after: int) -> str:
    if lag_days is None:
        return "BREACH"
    if lag_days <= warn_after:
        return "PASS"
    if lag_days <= breach_after:
        return "WARN"
    return "BREACH"


def _format_yq(yq: Optional[int]) -> Optional[str]:
    if not yq:
        return None
    q = yq % 10
    yr = yq // 10
    return f"{yr}-Q{q}" if 1 <= q <= 4 else f"{yr}-FY"


def get_sla_freshness(force_refresh: bool = False) -> SlaFreshnessResponse:
    """Inspect real DuckDB Gold table watermarks, bank coverage, and storage health."""
    from src.serving.ops_control.services.pipeline_executor_service import is_local_duckdb_writer_active

    now_ts = time.monotonic()
    with _SLA_CACHE_LOCK:
        cache_gen_before = _SLA_CACHE_GEN
        cached_payload = _SLA_CACHE["payload"]
        cache_expires = _SLA_CACHE["expires_at"]

    writer_busy = is_local_duckdb_writer_active()
    if writer_busy:
        if cached_payload is not None:
            return cached_payload
        return SlaFreshnessResponse(
            overall_status="DEGRADED",
            checked_at=datetime.now(timezone.utc).isoformat(),
            expected_eod_date=datetime.now(ICT_TZ).date().isoformat(),
            cache_ttl_seconds=SLA_CACHE_TTL_SECONDS,
            error_detail="DuckDB Single-Writer job đang chạy; tạm hoãn truy vấn SLA để tránh xung đột khóa.",
            tables=[],
            storage=_collect_storage_health(),
        )

    if not force_refresh and cached_payload is not None and now_ts < cache_expires:
        return cached_payload

    checked_at = datetime.now(timezone.utc).isoformat()
    storage = _collect_storage_health()
    client = get_duckdb_client()

    try:
        expected_eod_str = _compute_expected_eod_date(client)
        expected_eod = date.fromisoformat(expected_eod_str)

        def _query_one(sql: str) -> Dict[str, Any]:
            try:
                rows = client.query_dict(sql)
                return rows[0] if rows else {}
            except duckdb.CatalogException:
                return {"_missing": True, "cnt": 0}

        # 1. gold.fact_market_bars (1D)
        r_bars = _query_one(
            """
            SELECT
                CAST(MAX(f.date_id) AS VARCHAR) AS latest_dt,
                COUNT(*) AS cnt,
                COUNT(DISTINCT f.symbol) AS covered
            FROM gold.fact_market_bars f
            INNER JOIN mdm.banks b ON f.symbol = b.ticker
            WHERE f.timeframe = '1D'
            """
        )

        # 2. gold.fact_bank_features (1D)
        r_feat = _query_one(
            """
            SELECT
                CAST(MAX(f.date_id) AS VARCHAR) AS latest_dt,
                COUNT(*) AS cnt,
                COUNT(DISTINCT f.symbol) AS covered
            FROM gold.fact_bank_features f
            INNER JOIN mdm.banks b ON f.symbol = b.ticker
            WHERE f.timeframe = '1D'
            """
        )

        # 3. gold.fact_macro_daily (must filter vn02y_locf_lag_days = 0 to avoid future calendar rows)
        r_macro = _query_one(
            """
            SELECT
                CAST(MAX(date) AS VARCHAR) AS latest_dt,
                COUNT(*) AS cnt
            FROM gold.fact_macro_daily
            WHERE COALESCE(vn02y_locf_lag_days, 0) = 0
            """
        )

        # 4. gold.ta_model_scorecard (uses last_bar_time)
        r_sc = _query_one(
            """
            SELECT
                MAX(SUBSTR(CAST(s.last_bar_time AS VARCHAR), 1, 10)) AS latest_dt,
                COUNT(*) AS cnt,
                COUNT(DISTINCT s.symbol) AS covered
            FROM gold.ta_model_scorecard s
            INNER JOIN mdm.banks b ON s.symbol = b.ticker
            """
        )

        # 5. gold.ta_forecast_metrics (uses last_bar_time)
        r_fc = _query_one(
            """
            SELECT
                MAX(SUBSTR(CAST(m.last_bar_time AS VARCHAR), 1, 10)) AS latest_dt,
                COUNT(*) AS cnt,
                COUNT(DISTINCT m.symbol) AS covered
            FROM gold.ta_forecast_metrics m
            INNER JOIN mdm.banks b ON m.symbol = b.ticker
            """
        )

        # 6. gold.fact_news_signals (uses published_time, JOIN mdm.banks to bound <= 27)
        r_news = _query_one(
            """
            SELECT
                CAST(MAX(CAST(n.published_time AS DATE)) AS VARCHAR) AS latest_dt,
                COUNT(*) AS cnt,
                COUNT(DISTINCT n.symbol) AS covered
            FROM gold.fact_news_signals n
            INNER JOIN mdm.banks b ON n.symbol = b.ticker
            WHERE b.ticker <> 'SECTOR'
            """
        )

        # 7. gold.fact_camels_ratios (quarterly BCTC cadence)
        r_camels = _query_one(
            """
            SELECT
                MAX(year * 10 + quarter) AS max_yq,
                COUNT(*) AS cnt,
                COUNT(DISTINCT c.symbol) AS covered
            FROM gold.fact_camels_ratios c
            INNER JOIN mdm.banks b ON c.symbol = b.ticker
            """
        )

        # 8. gold.fact_investor_flow (SPEC_22 P2 Khối ngoại & Tự doanh)
        r_flow = _query_one(
            """
            SELECT
                CAST(MAX(f.trading_date) AS VARCHAR) AS latest_dt,
                COUNT(*) AS cnt,
                COUNT(DISTINCT f.symbol) AS covered
            FROM gold.fact_investor_flow f
            INNER JOIN mdm.banks b ON f.symbol = b.ticker
            """
        )

        # 9. gold.fact_market_indices (SPEC_22 VNINDEX / VN30 / VNFINLEAD)
        r_idx = _query_one(
            """
            SELECT
                CAST(MAX(trading_date) AS VARCHAR) AS latest_dt,
                COUNT(*) AS cnt
            FROM gold.fact_market_indices
            """
        )

        # 10. gold.news_ml_scores (SPEC_21 News ML Impact & Topic)
        r_news_ml = _query_one(
            """
            SELECT
                CAST(MAX(m.effective_trading_date) AS VARCHAR) AS latest_dt,
                COUNT(*) AS cnt,
                COUNT(DISTINCT m.symbol) AS covered
            FROM gold.news_ml_scores m
            INNER JOIN mdm.banks b ON m.symbol = b.ticker
            WHERE b.ticker <> 'SECTOR'
            """
        )

        # 11. gold.fact_financial_statements (SPEC_22 Full BS/IS/CF)
        r_fs = _query_one(
            """
            SELECT
                MAX(year * 10 + quarter) AS max_yq,
                COUNT(*) AS cnt,
                COUNT(DISTINCT f.symbol) AS covered
            FROM gold.fact_financial_statements f
            INNER JOIN mdm.banks b ON f.symbol = b.ticker
            """
        )

        def _build_eod_item(
            table_name: str,
            row: Dict[str, Any],
            warn_after: int,
            breach_after: int,
            has_banks: bool = True,
            cadence: str = "EOD (1D)",
            note: Optional[str] = None,
        ) -> TableSlaItem:
            if row.get("_missing"):
                return TableSlaItem(
                    table_name=table_name,
                    layer="GOLD",
                    cadence=cadence,
                    latest_date=None,
                    expected_date=expected_eod_str,
                    lag_days=None,
                    row_count=0,
                    covered_banks=0 if has_banks else None,
                    expected_banks=27 if has_banks else None,
                    status="BREACH",
                    note=f"{note + ' • ' if note else ''}Bảng/view chưa được khởi tạo",
                )
            latest_dt = str(row.get("latest_dt"))[:10] if row.get("latest_dt") else None
            parsed = _parse_iso_date(latest_dt)
            lag = max(0, (expected_eod - parsed).days) if parsed else None
            status = _classify_lag(lag, warn_after=warn_after, breach_after=breach_after)
            covered = int(row["covered"]) if has_banks and row.get("covered") is not None else None
            if has_banks and (covered is None or covered < 27) and status == "PASS":
                status = "WARN"
            return TableSlaItem(
                table_name=table_name,
                layer="GOLD",
                cadence=cadence,
                latest_date=latest_dt,
                expected_date=expected_eod_str,
                lag_days=lag,
                row_count=int(row.get("cnt") or 0),
                covered_banks=covered,
                expected_banks=27 if has_banks else None,
                status=status,
                note=note,
            )

        max_yq = int(r_camels["max_yq"]) if r_camels.get("max_yq") else None
        camels_label = _format_yq(max_yq)
        camels_covered = int(r_camels.get("covered") or 0)
        camels_status = "PASS" if (max_yq and camels_covered >= 27) else ("WARN" if max_yq else "BREACH")

        fs_yq = int(r_fs["max_yq"]) if r_fs.get("max_yq") else None
        fs_label = _format_yq(fs_yq)
        fs_covered = int(r_fs.get("covered") or 0)
        fs_status = "PASS" if (fs_yq and fs_covered >= 27) else ("WARN" if fs_yq else "BREACH")

        tables: List[TableSlaItem] = [
            _build_eod_item("gold.fact_market_bars", r_bars, warn_after=0, breach_after=3),
            _build_eod_item("gold.fact_bank_features", r_feat, warn_after=0, breach_after=3),
            _build_eod_item(
                "gold.fact_investor_flow",
                r_flow,
                warn_after=2,
                breach_after=5,
                cadence="EOD Flow (SPEC_22)",
                note="Khối ngoại & Tự doanh CafeF",
            ),
            _build_eod_item(
                "gold.fact_market_indices",
                r_idx,
                warn_after=0,
                breach_after=3,
                has_banks=False,
                cadence="Market Indices (SPEC_22)",
                note="VNINDEX, VN30, VNFINLEAD",
            ),
            _build_eod_item(
                "gold.fact_macro_daily",
                r_macro,
                warn_after=2,
                breach_after=5,
                has_banks=False,
                cadence="Daily Macro",
                note="Lọc vn02y_locf_lag_days = 0",
            ),
            _build_eod_item("gold.ta_model_scorecard", r_sc, warn_after=1, breach_after=4, cadence="TA Batch"),
            _build_eod_item("gold.ta_forecast_metrics", r_fc, warn_after=1, breach_after=4, cadence="Forecast Batch"),
            _build_eod_item("gold.fact_news_signals", r_news, warn_after=2, breach_after=7, cadence="Near-Real-Time"),
            _build_eod_item("gold.news_ml_scores", r_news_ml, warn_after=2, breach_after=7, cadence="News ML (SPEC_21)"),
            TableSlaItem(
                table_name="gold.fact_camels_ratios",
                layer="GOLD",
                cadence="Quarterly BCTC",
                latest_date=camels_label,
                expected_date="Quarterly (~45d lag)",
                lag_days=0 if max_yq else None,
                row_count=int(r_camels.get("cnt") or 0),
                covered_banks=camels_covered,
                expected_banks=27,
                status=camels_status,
                note="Kỳ BCTC hợp nhất mới nhất",
            ),
            TableSlaItem(
                table_name="gold.fact_financial_statements",
                layer="GOLD",
                cadence="Quarterly BCTC (SPEC_22)",
                latest_date=fs_label,
                expected_date="Quarterly (~45d lag)",
                lag_days=0 if fs_yq else None,
                row_count=int(r_fs.get("cnt") or 0),
                covered_banks=fs_covered,
                expected_banks=27,
                status=fs_status,
                note="CĐKT, KQKD & LCTT chuẩn SBV",
            ),
        ]

        statuses = {t.status for t in tables}
        if "BREACH" in statuses:
            overall = "BREACH"
        elif "WARN" in statuses or storage.spillover_lines > 0:
            overall = "WARN"
        else:
            overall = "PASS"

        resp = SlaFreshnessResponse(
            overall_status=overall,
            checked_at=checked_at,
            expected_eod_date=expected_eod_str,
            cache_ttl_seconds=SLA_CACHE_TTL_SECONDS,
            error_detail=None,
            tables=tables,
            storage=storage,
        )
        with _SLA_CACHE_LOCK:
            if _SLA_CACHE_GEN == cache_gen_before and not is_local_duckdb_writer_active():
                _SLA_CACHE["payload"] = resp
                _SLA_CACHE["expires_at"] = time.monotonic() + SLA_CACHE_TTL_SECONDS
        return resp

    except Exception as exc:
        return SlaFreshnessResponse(
            overall_status="DEGRADED",
            checked_at=checked_at,
            expected_eod_date=datetime.now(ICT_TZ).date().isoformat(),
            cache_ttl_seconds=SLA_CACHE_TTL_SECONDS,
            error_detail=f"DuckDB SLA check failed: {exc}",
            tables=[],
            storage=storage,
        )


_INDEX_LOCK = threading.Lock()
_INDEX_ENSURED = False


def ensure_client_ip_index() -> None:
    """Create client IP lookup index during migration or explicit startup (never on GET hot path)."""
    conn = None
    try:
        conn = get_sqlite_connection()
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sys_access_logs_client_ip ON sys_access_logs(client_ip, created_at DESC);"
        )
        conn.commit()
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.close()


_ensure_client_ip_index = ensure_client_ip_index


def get_security_watch(window_hours: int = 24) -> SecurityWatchResponse:
    """Compute 24h security anomalies, P95 latency, and audit queue health from SQLite (strictly read-only)."""
    checked_at = datetime.now(timezone.utc).isoformat()
    _, spillover_lines = _count_spillover_lines()

    conn = get_sqlite_readonly_connection()
    try:
        cur = conn.cursor()
        window_expr = f"-{int(window_hours)} hours"

        cur.execute(
            """
            SELECT
                COUNT(*) AS total_req,
                SUM(CASE WHEN status_code = 401 AND endpoint LIKE '%/auth/login%' THEN 1 ELSE 0 END) AS cnt_401,
                SUM(CASE WHEN status_code = 403 THEN 1 ELSE 0 END) AS cnt_403,
                SUM(CASE WHEN status_code = 429 THEN 1 ELSE 0 END) AS cnt_429,
                SUM(CASE WHEN status_code >= 500 THEN 1 ELSE 0 END) AS cnt_5xx,
                AVG(execution_time_ms) AS avg_lat
            FROM sys_access_logs
            WHERE created_at >= datetime('now', ?)
            """,
            (window_expr,),
        )
        row = cur.fetchone() or (0, 0, 0, 0, 0, 0.0)
        total_req = int(row[0] or 0)
        cnt_401 = int(row[1] or 0)
        cnt_403 = int(row[2] or 0)
        cnt_429 = int(row[3] or 0)
        cnt_5xx = int(row[4] or 0)
        avg_lat = round(float(row[5] or 0.0), 2)

        # Bound memory on P95 latency by sampling up to 10,000 most recent logs in window
        cur.execute(
            """
            SELECT execution_time_ms
            FROM sys_access_logs
            WHERE created_at >= datetime('now', ?)
              AND execution_time_ms IS NOT NULL
            ORDER BY created_at DESC
            LIMIT 10000
            """,
            (window_expr,),
        )
        latencies = sorted(float(r[0]) for r in cur.fetchall())
        if latencies:
            p95_idx = min(len(latencies) - 1, int(0.95 * (len(latencies) - 1)))
            p95_lat = round(latencies[p95_idx], 2)
        else:
            p95_lat = 0.0

        # Top offending IPs in 24h window
        cur.execute(
            """
            SELECT
                COALESCE(client_ip, 'unknown') AS ip,
                COUNT(*) AS err_cnt,
                SUM(CASE WHEN status_code = 401 THEN 1 ELSE 0 END) AS c401,
                SUM(CASE WHEN status_code = 403 THEN 1 ELSE 0 END) AS c403,
                SUM(CASE WHEN status_code = 429 THEN 1 ELSE 0 END) AS c429,
                SUM(CASE WHEN status_code >= 500 THEN 1 ELSE 0 END) AS c5xx,
                MAX(created_at) AS last_seen
            FROM sys_access_logs
            WHERE created_at >= datetime('now', ?)
              AND status_code >= 400
            GROUP BY COALESCE(client_ip, 'unknown')
            ORDER BY err_cnt DESC
            LIMIT 10
            """,
            (window_expr,),
        )
        top_ips = [
            OffendingIpItem(
                client_ip=str(r[0]),
                error_count=int(r[1] or 0),
                count_401=int(r[2] or 0),
                count_403=int(r[3] or 0),
                count_429=int(r[4] or 0),
                count_5xx=int(r[5] or 0),
                last_seen=str(r[6]) if r[6] else None,
            )
            for r in cur.fetchall()
        ]
    finally:
        conn.close()

    dropped = get_dropped_logs_count()
    backoff = get_flusher_backoff_seconds()

    if cnt_401 >= 10 or cnt_429 >= 15 or cnt_5xx >= 10 or dropped > 0 or spillover_lines > 0:
        alert_level = "CRITICAL"
    elif cnt_401 >= 3 or cnt_403 >= 5 or cnt_429 >= 3 or cnt_5xx >= 1 or backoff > 0:
        alert_level = "ELEVATED"
    else:
        alert_level = "NORMAL"

    return SecurityWatchResponse(
        alert_level=alert_level,
        checked_at=checked_at,
        window_hours=window_hours,
        total_requests_24h=total_req,
        failed_logins_401_24h=cnt_401,
        rbac_denied_403_24h=cnt_403,
        rate_limit_429_24h=cnt_429,
        server_errors_5xx_24h=cnt_5xx,
        avg_latency_ms_24h=avg_lat,
        p95_latency_ms_24h=p95_lat,
        top_offending_ips=top_ips,
        audit_queue=AuditQueueHealth(
            current_queue_size=audit_queue.qsize(),
            dropped_logs_count=dropped,
            flusher_backoff_seconds=backoff,
            spillover_lines=spillover_lines,
        ),
    )
