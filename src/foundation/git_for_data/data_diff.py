"""Vectorized DuckDB Data Diff engine for Git-for-Data snapshots."""
from __future__ import annotations

import json
import math
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import duckdb

from src.foundation.git_for_data.branch_manager import GitForDataRepo
from src.foundation.storage_io import _sql_ident, _sql_path

TRACKED_QUANTILE_COLS: tuple[str, ...] = ("close", "volume", "roe", "nim", "sentiment_score")
NULL_WARN_DELTA_PCT = 5.0
NULL_CRIT_DELTA_PCT = 15.0
TELEGRAM_MAX_CHARS = 3900
_MEMORY_LIMIT_RE = re.compile(r"^\d+(?:\.\d+)?(?:B|KB|MB|GB|KiB|MiB|GiB)$", re.IGNORECASE)
_MAX_BANK_GROUPS = 500
_LOSSLESS_WIDENING_PAIRS = {
    ("TINYINT", "SMALLINT"),
    ("TINYINT", "INTEGER"),
    ("TINYINT", "BIGINT"),
    ("SMALLINT", "INTEGER"),
    ("SMALLINT", "BIGINT"),
    ("INTEGER", "BIGINT"),
    ("FLOAT", "DOUBLE"),
}


def _sanitize_json_obj(val: Any) -> Any:
    if isinstance(val, float):
        return None if (math.isnan(val) or math.isinf(val)) else val
    if isinstance(val, dict):
        return {k: _sanitize_json_obj(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_sanitize_json_obj(v) for v in val]
    return val


def _is_lossless_widening(before: str, after: str) -> bool:
    return (before.upper(), after.upper()) in _LOSSLESS_WIDENING_PAIRS


@dataclass(frozen=True)
class NumericQuantiles:
    min_val: Optional[float]
    p50_val: Optional[float]
    p95_val: Optional[float]
    max_val: Optional[float]


@dataclass(frozen=True)
class ColumnDiff:
    column_name: str
    null_pct_before: float
    null_pct_after: float
    null_pct_delta: float
    severity: str
    quantiles_before: Optional[NumericQuantiles] = None
    quantiles_after: Optional[NumericQuantiles] = None


@dataclass(frozen=True)
class BankCoverageAnomaly:
    symbol: str
    rows_before: int
    rows_after: int
    row_delta: int


@dataclass(frozen=True)
class TableDiff:
    table_name: str
    status: str  # UNCHANGED | CHANGED | ADDED | REMOVED
    rows_before: int
    rows_after: int
    row_delta: int
    row_delta_pct: float
    added_columns: Tuple[str, ...]
    removed_columns: Tuple[str, ...]
    type_changed_columns: Tuple[Dict[str, str], ...]
    breaking_schema_change: bool
    column_diffs: Tuple[ColumnDiff, ...]
    bank_anomalies: Tuple[BankCoverageAnomaly, ...]
    severity: str  # OK | WARNING | CRITICAL


@dataclass(frozen=True)
class DataDiffReport:
    base_ref: str
    target_ref: str
    base_commit_id: str
    target_commit_id: str
    tables: Tuple[TableDiff, ...]
    duckdb_tables_scanned: int
    has_anomalies: bool
    exit_code: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(_sanitize_json_obj(self.to_dict()), indent=2, ensure_ascii=False, allow_nan=False)


def _is_numeric_duckdb_type(dtype: str) -> bool:
    u = dtype.upper()
    return any(
        tok in u
        for tok in ("INT", "FLOAT", "DOUBLE", "DECIMAL", "NUMERIC", "REAL", "HUGEINT")
    )


def _describe_parquet(con: duckdb.DuckDBPyConnection, pq_path: Path) -> Dict[str, str]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_sql_path(pq_path)}')").fetchall()
    return {str(r[0]): str(r[1]) for r in rows}


def _profile_parquet(
    con: duckdb.DuckDBPyConnection,
    pq_path: Path,
    schema: Dict[str, str],
) -> tuple[int, Dict[str, float], Dict[str, NumericQuantiles], Dict[str, int]]:
    esc = _sql_path(pq_path)
    cols = list(schema.keys())
    exprs: List[str] = ["COUNT(*)"]
    null_cols: List[str] = []
    quant_cols: List[str] = []

    for c in cols:
        ident = _sql_ident(c)
        null_cols.append(c)
        exprs.append(f"SUM(CASE WHEN {ident} IS NULL THEN 1 ELSE 0 END)")
        if c in TRACKED_QUANTILE_COLS and _is_numeric_duckdb_type(schema[c]):
            quant_cols.append(c)
            exprs.extend(
                [
                    f"TRY_CAST(MIN({ident}) AS DOUBLE)",
                    f"TRY_CAST(QUANTILE_CONT({ident}, 0.5) AS DOUBLE)",
                    f"TRY_CAST(QUANTILE_CONT({ident}, 0.95) AS DOUBLE)",
                    f"TRY_CAST(MAX({ident}) AS DOUBLE)",
                ]
            )

    row = con.execute(f"SELECT {', '.join(exprs)} FROM read_parquet('{esc}')").fetchall()[0]
    total = int(row[0] or 0)
    null_pcts: Dict[str, float] = {}
    quantiles: Dict[str, NumericQuantiles] = {}

    idx = 1
    for c in cols:
        null_cnt = int(row[idx] or 0)
        idx += 1
        null_pcts[c] = round((null_cnt * 100.0 / total), 4) if total > 0 else 0.0
        if c in quant_cols:
            vals = [None if row[idx + j] is None else round(float(row[idx + j]), 6) for j in range(4)]
            idx += 4
            quantiles[c] = NumericQuantiles(vals[0], vals[1], vals[2], vals[3])

    bank_counts: Dict[str, int] = {}
    sym_col = "symbol" if "symbol" in schema else ("ticker" if "ticker" in schema else None)
    if sym_col:
        s_ident = _sql_ident(sym_col)
        b_rows = con.execute(
            f"SELECT UPPER(TRIM(CAST({s_ident} AS VARCHAR))), COUNT(*) "
            f"FROM read_parquet('{esc}') "
            f"WHERE {s_ident} IS NOT NULL AND TRIM(CAST({s_ident} AS VARCHAR)) != '' "
            f"GROUP BY 1 ORDER BY 1 LIMIT {_MAX_BANK_GROUPS}"
        ).fetchall()
        bank_counts = {str(sym): int(cnt) for sym, cnt in b_rows}

    return total, null_pcts, quantiles, bank_counts


def _pct_delta(before: int, after: int) -> float:
    if before == 0:
        return 100.0 if after > 0 else 0.0
    return round(((after - before) * 100.0) / before, 4)


def compute_data_diff(
    repo: GitForDataRepo,
    ref_a: str,
    ref_b: str,
    *,
    memory_limit: str = "512MB",
) -> DataDiffReport:
    """Compare two Git-for-Data refs/commits skipping identical SHA-256 objects."""
    cid_a = repo.resolve_ref(ref_a)
    cid_b = repo.resolve_ref(ref_b)
    man_a = repo.store.read_commit(cid_a)
    man_b = repo.store.read_commit(cid_b)

    all_tables = sorted(set(man_a.tables) | set(man_b.tables))
    diffs: List[TableDiff] = []
    scanned = 0
    has_anomalies = False

    if not _MEMORY_LIMIT_RE.match(str(memory_limit)):
        raise ValueError(f"Invalid DuckDB memory_limit value: {memory_limit!r}")
    con = duckdb.connect(":memory:")
    try:
        duck_tmp = Path(tempfile.gettempdir()) / "duckdb_tmp"
        duck_tmp.mkdir(parents=True, exist_ok=True)
        con.execute(f"SET temp_directory = '{_sql_path(duck_tmp)}';")
        con.execute(f"SET memory_limit = '{memory_limit}';")
        con.execute("SET threads = 1;")

        for tbl in all_tables:
            obj_a = man_a.tables.get(tbl)
            obj_b = man_b.tables.get(tbl)

            if obj_a is not None and obj_b is not None and obj_a.sha256 == obj_b.sha256:
                diffs.append(
                    TableDiff(
                        table_name=tbl,
                        status="UNCHANGED",
                        rows_before=obj_a.row_count,
                        rows_after=obj_b.row_count,
                        row_delta=0,
                        row_delta_pct=0.0,
                        added_columns=(),
                        removed_columns=(),
                        type_changed_columns=(),
                        breaking_schema_change=False,
                        column_diffs=(),
                        bank_anomalies=(),
                        severity="OK",
                    )
                )
                continue

            if obj_a is None and obj_b is not None:
                diffs.append(
                    TableDiff(
                        table_name=tbl,
                        status="ADDED",
                        rows_before=0,
                        rows_after=obj_b.row_count,
                        row_delta=obj_b.row_count,
                        row_delta_pct=100.0 if obj_b.row_count > 0 else 0.0,
                        added_columns=(),
                        removed_columns=(),
                        type_changed_columns=(),
                        breaking_schema_change=False,
                        column_diffs=(),
                        bank_anomalies=(),
                        severity="OK",
                    )
                )
                continue

            if obj_a is not None and obj_b is None:
                has_anomalies = True
                diffs.append(
                    TableDiff(
                        table_name=tbl,
                        status="REMOVED",
                        rows_before=obj_a.row_count,
                        rows_after=0,
                        row_delta=-obj_a.row_count,
                        row_delta_pct=-100.0 if obj_a.row_count > 0 else 0.0,
                        added_columns=(),
                        removed_columns=(),
                        type_changed_columns=(),
                        breaking_schema_change=True,
                        column_diffs=(),
                        bank_anomalies=(),
                        severity="CRITICAL",
                    )
                )
                continue

            assert obj_a is not None and obj_b is not None
            scanned += 1
            path_a = repo.store.get_object_path(obj_a.sha256)
            path_b = repo.store.get_object_path(obj_b.sha256)
            schema_a = _describe_parquet(con, path_a)
            schema_b = _describe_parquet(con, path_b)

            added_cols = tuple(sorted(set(schema_b) - set(schema_a)))
            removed_cols = tuple(sorted(set(schema_a) - set(schema_b)))
            common_cols = sorted(set(schema_a) & set(schema_b))
            type_changes = tuple(
                {"column": c, "before": schema_a[c], "after": schema_b[c]}
                for c in common_cols
                if schema_a[c] != schema_b[c]
            )
            breaking_types = [
                tc for tc in type_changes if not _is_lossless_widening(tc["before"], tc["after"])
            ]
            breaking = bool(removed_cols or breaking_types)

            rows_a, nulls_a, quants_a, banks_a = _profile_parquet(con, path_a, schema_a)
            rows_b, nulls_b, quants_b, banks_b = _profile_parquet(con, path_b, schema_b)

            col_diffs: List[ColumnDiff] = []
            tbl_severity = "CRITICAL" if breaking else "OK"
            for c in common_cols:
                nb, na = nulls_a.get(c, 0.0), nulls_b.get(c, 0.0)
                delta = round(na - nb, 4)
                if delta >= NULL_CRIT_DELTA_PCT:
                    sev = "CRITICAL"
                elif delta >= NULL_WARN_DELTA_PCT:
                    sev = "WARNING"
                else:
                    sev = "OK"
                if sev == "CRITICAL":
                    tbl_severity = "CRITICAL"
                elif sev == "WARNING" and tbl_severity == "OK":
                    tbl_severity = "WARNING"
                col_diffs.append(
                    ColumnDiff(
                        column_name=c,
                        null_pct_before=nb,
                        null_pct_after=na,
                        null_pct_delta=delta,
                        severity=sev,
                        quantiles_before=quants_a.get(c),
                        quantiles_after=quants_b.get(c),
                    )
                )

            anomalies: List[BankCoverageAnomaly] = []
            for sym in sorted(banks_a):
                before_n = banks_a[sym]
                after_n = banks_b.get(sym, 0)
                if after_n < before_n:
                    anomalies.append(
                        BankCoverageAnomaly(
                            symbol=sym,
                            rows_before=before_n,
                            rows_after=after_n,
                            row_delta=after_n - before_n,
                        )
                    )
            if anomalies and tbl_severity == "OK":
                tbl_severity = "WARNING"

            if rows_b < rows_a and tbl_severity == "OK":
                tbl_severity = "WARNING"

            if tbl_severity in ("WARNING", "CRITICAL"):
                has_anomalies = True

            diffs.append(
                TableDiff(
                    table_name=tbl,
                    status="CHANGED",
                    rows_before=rows_a,
                    rows_after=rows_b,
                    row_delta=rows_b - rows_a,
                    row_delta_pct=_pct_delta(rows_a, rows_b),
                    added_columns=added_cols,
                    removed_columns=removed_cols,
                    type_changed_columns=type_changes,
                    breaking_schema_change=breaking,
                    column_diffs=tuple(col_diffs),
                    bank_anomalies=tuple(anomalies),
                    severity=tbl_severity,
                )
            )
    finally:
        con.close()

    return DataDiffReport(
        base_ref=ref_a,
        target_ref=ref_b,
        base_commit_id=cid_a,
        target_commit_id=cid_b,
        tables=tuple(diffs),
        duckdb_tables_scanned=scanned,
        has_anomalies=has_anomalies,
        exit_code=2 if has_anomalies else 0,
    )


def format_diff_markdown(report: DataDiffReport) -> str:
    """Render detailed Markdown Data Diff report."""
    verdict = "CANH BAO / CHAN MERGE" if report.has_anomalies else "SACH SE"
    lines = [
        f"## Data Diff: `{report.base_ref}` ({report.base_commit_id}) -> `{report.target_ref}` ({report.target_commit_id})",
        f"- Trang thai: **{verdict}** (exit `{report.exit_code}`) | Bang da quet DuckDB: `{report.duckdb_tables_scanned}`",
        "",
    ]
    changed = [t for t in report.tables if t.status != "UNCHANGED"]
    if not changed:
        lines.append("Khong co bang nao thay doi.")
        return "\n".join(lines)

    for td in changed:
        lines.append(
            f"### [{td.severity}] `{td.table_name}` ({td.status}: {td.rows_before:,} -> {td.rows_after:,}, delta {td.row_delta:+,})"
        )
        if td.added_columns:
            lines.append(f"- Cot them moi: {', '.join(td.added_columns)}")
        if td.removed_columns:
            lines.append(f"- Cot bi mat (BREAKING): {', '.join(td.removed_columns)}")
        if td.type_changed_columns:
            tc_txt = ", ".join(f"{x['column']}: {x['before']}->{x['after']}" for x in td.type_changed_columns)
            lines.append(f"- Doi kieu du lieu (BREAKING): {tc_txt}")
        bad_nulls = [c for c in td.column_diffs if c.severity != "OK"]
        for c in bad_nulls:
            lines.append(
                f"- NULL [{c.severity}] `{c.column_name}`: {c.null_pct_before:.2f}% -> {c.null_pct_after:.2f}% ({c.null_pct_delta:+.2f}%)"
            )
        if td.bank_anomalies:
            sample = ", ".join(
                f"{b.symbol} ({b.rows_before}->{b.rows_after})" for b in td.bank_anomalies[:10]
            )
            lines.append(f"- Ma ngan hang sut giam ({len(td.bank_anomalies)}): {sample}")
        lines.append("")
    return "\n".join(lines)


def format_diff_telegram(report: DataDiffReport) -> str:
    """Render concise Vietnamese Telegram summary strictly clamped <= 3,900 chars."""
    icon = "🚨" if report.has_anomalies else "✅"
    header = (
        f"[DA2 Data Diff] {icon} {report.base_ref} ({report.base_commit_id[:8]}) "
        f"-> {report.target_ref} ({report.target_commit_id[:8]})"
    )
    lines = [
        header,
        f"Bang quet: {report.duckdb_tables_scanned} | Exit: {report.exit_code}",
    ]
    changed = [t for t in report.tables if t.status != "UNCHANGED"]
    if not changed:
        lines.append("Khong co thay doi du lieu.")
        return "\n".join(lines)[:TELEGRAM_MAX_CHARS]

    for idx, td in enumerate(changed):
        row_line = f"• [{td.severity}] {td.table_name}: {td.rows_before:,}->{td.rows_after:,} ({td.row_delta:+,})"
        if td.removed_columns:
            row_line += f" | MẤT CỘT: {','.join(td.removed_columns[:3])}"
        bad_nulls = [c for c in td.column_diffs if c.severity != "OK"]
        if bad_nulls:
            top = sorted(bad_nulls, key=lambda x: x.null_pct_delta, reverse=True)[:2]
            row_line += " | NULL: " + ", ".join(f"{c.column_name} {c.null_pct_delta:+.1f}%" for c in top)
        if td.bank_anomalies:
            row_line += f" | Sụt NH: {len(td.bank_anomalies)} mã"
        candidate = "\n".join(lines + [row_line])
        if len(candidate) > TELEGRAM_MAX_CHARS - 40:
            lines.append(f"... (đã rút gọn, còn {len(changed) - idx} bảng)")
            break
        lines.append(row_line)

    return "\n".join(lines)[:TELEGRAM_MAX_CHARS]
