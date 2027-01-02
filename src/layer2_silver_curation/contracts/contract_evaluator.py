"""Vectorized/row-level Data Contract evaluator with Circuit Breaker and Distribution Guards."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.layer2_silver_curation.contracts.contract_schema import ColumnContract, DataContract
from src.layer2_silver_curation.contracts.drift_router import (
    DriftSeverity,
    SchemaDriftReport,
    inspect_and_route_schema_drift,
)


@dataclass(frozen=True)
class ContractViolation:
    rule_name: str
    severity: str  # WARN | QUARANTINE | BLOCK
    message: str
    observed_value: float | int | str
    threshold: str


@dataclass(frozen=True)
class ContractEvaluationResult:
    pillar: str
    contract_version: str
    valid_df: pd.DataFrame
    invalid_df: pd.DataFrame
    drift_report: SchemaDriftReport
    violations: Tuple[ContractViolation, ...]
    coerced_null_count: int
    quarantine_ratio: float
    circuit_breaker_tripped: bool
    blocked: bool
    valid_positions: Tuple[int, ...] = ()
    invalid_positions: Tuple[int, ...] = ()

    def blocking_rules(self) -> Tuple[str, ...]:
        """Return rule names that triggered a BLOCK severity violation."""
        return tuple(v.rule_name for v in self.violations if v.severity == "BLOCK")


def _is_missing(val: object) -> bool:
    if val is None:
        return True
    try:
        res = pd.isna(val)
        return bool(res) if not hasattr(res, "__len__") else False
    except (TypeError, ValueError):
        return False


def _evaluate_column_value(
    val: object,
    spec: ColumnContract,
    compiled_regex: Optional[re.Pattern[str]],
    compiled_forbidden: Optional[re.Pattern[str]],
) -> bool:
    """Return True if value satisfies column contract, False if violating."""
    if _is_missing(val):
        return spec.nullable

    if spec.dtype == "string":
        s = str(val).strip()
        if not s and not spec.nullable:
            return False
        if spec.min_length is not None and len(s) < spec.min_length:
            return False
        if spec.allowed_values is not None and s not in spec.allowed_values:
            return False
        if compiled_regex is not None and not compiled_regex.search(s):
            return False
        if compiled_forbidden is not None and compiled_forbidden.search(s):
            return False
        return True

    if spec.dtype in ("int", "float"):
        if isinstance(val, (bool, np.bool_)):
            return False
        try:
            num = float(val)
        except (TypeError, ValueError):
            return False
        if pd.isna(num) or not math.isfinite(num):
            return False
        if spec.dtype == "int" and num != math.floor(num):
            return False
        if spec.min_value is not None and num < spec.min_value:
            return False
        if spec.max_value is not None and num > spec.max_value:
            return False
        return True

    if spec.dtype == "bool":
        return isinstance(val, (bool, np.bool_))

    if spec.dtype in ("date", "timestamp"):
        if isinstance(val, (bool, np.bool_, int, float, np.integer, np.floating)):
            return False
        ts = pd.to_datetime(val, errors="coerce")
        return not pd.isna(ts)

    return True


def _check_ohlcv_geometry(row_open: object, row_high: object, row_low: object, row_close: object) -> bool:
    if any(isinstance(v, (bool, np.bool_)) for v in (row_open, row_high, row_low, row_close)):
        return False
    try:
        o, h, l_val, c = float(row_open), float(row_high), float(row_low), float(row_close)
    except (TypeError, ValueError):
        return False
    if any(pd.isna(v) or not math.isfinite(v) for v in (o, h, l_val, c)):
        return False
    return h >= l_val and h >= o and h >= c and l_val <= o and l_val <= c


def evaluate_dataframe_against_contract(
    df: pd.DataFrame,
    contract: DataContract,
    *,
    reference_time: Optional[datetime] = None,
    run_distribution_guards: bool = True,
) -> ContractEvaluationResult:
    """Validate incoming DataFrame against YAML contract with drift routing & Circuit Breaker."""
    evolved_df, drift = inspect_and_route_schema_drift(df, contract)
    violations: List[ContractViolation] = []
    coerced_count = 0
    total_rows = len(evolved_df)

    if drift.severity == DriftSeverity.BREAKING:
        reason = drift.reason_codes[0] if drift.reason_codes else "SCHEMA_BREAKING_DRIFT"
        inv = evolved_df.copy()
        inv["_reason_code"] = reason
        violations.append(
            ContractViolation(
                rule_name="schema_drift",
                severity="BLOCK",
                message=f"Breaking schema drift: {', '.join(drift.reason_codes)}",
                observed_value=len(drift.reason_codes),
                threshold="0 breaking changes",
            )
        )
        return ContractEvaluationResult(
            pillar=contract.pillar,
            contract_version=contract.contract_version,
            valid_df=evolved_df.iloc[0:0].copy(),
            invalid_df=inv,
            drift_report=drift,
            violations=tuple(violations),
            coerced_null_count=0,
            quarantine_ratio=1.0 if total_rows > 0 else 0.0,
            circuit_breaker_tripped=total_rows >= contract.circuit_breaker.min_batch_size_for_ratio,
            blocked=True,
            valid_positions=(),
            invalid_positions=tuple(range(total_rows)),
        )

    invalid_reasons: Dict[int, str] = {}
    working_df = evolved_df.copy()
    regex_map: Dict[str, Optional[re.Pattern[str]]] = {
        c.name: (re.compile(c.regex) if c.regex else None) for c in contract.columns
    }
    forbid_map: Dict[str, Optional[re.Pattern[str]]] = {
        c.name: (re.compile(c.forbidden_regex, re.IGNORECASE) if c.forbidden_regex else None)
        for c in contract.columns
    }

    for col_spec in contract.columns:
        if col_spec.name not in working_df.columns:
            continue
        series = working_df[col_spec.name]
        # Track column null rate rule before coercion and honor BLOCK policy even on nullable columns
        if total_rows > 0 and col_spec.max_null_rate is not None:
            null_rate = float(series.isna().mean())
            if null_rate > col_spec.max_null_rate:
                # Non-nullable QUARANTINE columns defer batch blocking to circuit_breaker (min_batch_size guard);
                # nullable columns cannot quarantine individual NULLs, so breaching max_null_rate blocks directly.
                if col_spec.policy == "WARN":
                    null_sev = "WARN"
                elif col_spec.nullable or col_spec.policy == "BLOCK":
                    null_sev = "BLOCK"
                else:
                    null_sev = "QUARANTINE"
                violations.append(
                    ContractViolation(
                        rule_name=f"max_null_rate:{col_spec.name}",
                        severity=null_sev,
                        message=f"Column {col_spec.name} null rate {null_rate:.4f} > {col_spec.max_null_rate}",
                        observed_value=round(null_rate, 6),
                        threshold=f"<= {col_spec.max_null_rate}",
                    )
                )

        c_re = regex_map[col_spec.name]
        f_re = forbid_map[col_spec.name]
        reason_code = col_spec.violation_reason or f"CONTRACT_VIOLATION:{col_spec.name.upper()}"

        if col_spec.policy == "WARN":
            warn_bad = sum(
                1 for val in series.tolist()
                if not _evaluate_column_value(val, col_spec, c_re, f_re)
            )
            if warn_bad > 0:
                violations.append(
                    ContractViolation(
                        rule_name=f"column_warn:{col_spec.name}",
                        severity="WARN",
                        message=f"Column {col_spec.name} had {warn_bad} warning violation(s)",
                        observed_value=warn_bad,
                        threshold="== 0",
                    )
                )
            continue

        if col_spec.policy == "COERCE_NULL":
            coerced_vals = []
            for val in series.tolist():
                if not _is_missing(val) and not _evaluate_column_value(val, col_spec, c_re, f_re):
                    coerced_vals.append(None)
                    coerced_count += 1
                else:
                    coerced_vals.append(val)
            working_df[col_spec.name] = coerced_vals
            continue

        col_bad_count = 0
        for pos, val in enumerate(series.tolist()):
            if pos in invalid_reasons:
                continue
            if not _evaluate_column_value(val, col_spec, c_re, f_re):
                invalid_reasons[pos] = reason_code
                col_bad_count += 1
        if col_spec.policy == "BLOCK" and col_bad_count > 0:
            violations.append(
                ContractViolation(
                    rule_name=f"column_block:{col_spec.name}",
                    severity="BLOCK",
                    message=f"Column {col_spec.name} had {col_bad_count} blocking violation(s)",
                    observed_value=col_bad_count,
                    threshold="== 0",
                )
            )

    for rule in contract.cross_column_rules:
        if rule.rule_type == "ohlcv_geometry" and {"open", "high", "low", "close"}.issubset(working_df.columns):
            o_vals = working_df["open"].tolist()
            h_vals = working_df["high"].tolist()
            l_vals = working_df["low"].tolist()
            c_vals = working_df["close"].tolist()
            if rule.policy == "WARN":
                geom_warn = sum(
                    1 for pos in range(total_rows)
                    if not _check_ohlcv_geometry(o_vals[pos], h_vals[pos], l_vals[pos], c_vals[pos])
                )
                if geom_warn > 0:
                    violations.append(
                        ContractViolation(
                            rule_name=rule.name,
                            severity="WARN",
                            message=f"Cross-column rule {rule.name} had {geom_warn} warning violation(s)",
                            observed_value=geom_warn,
                            threshold="== 0",
                        )
                    )
                continue
            geom_bad = 0
            for pos in range(total_rows):
                if pos in invalid_reasons:
                    continue
                if not _check_ohlcv_geometry(o_vals[pos], h_vals[pos], l_vals[pos], c_vals[pos]):
                    invalid_reasons[pos] = rule.violation_reason
                    geom_bad += 1
            if rule.policy == "BLOCK" and geom_bad > 0:
                violations.append(
                    ContractViolation(
                        rule_name=rule.name,
                        severity="BLOCK",
                        message=f"Cross-column rule {rule.name} had {geom_bad} blocking violation(s)",
                        observed_value=geom_bad,
                        threshold="== 0",
                    )
                )

    bad_positions = sorted(invalid_reasons)
    bad_set = set(bad_positions)
    valid_positions = tuple(p for p in range(total_rows) if p not in bad_set)
    if bad_positions:
        bad_mask = pd.Series(False, index=working_df.index)
        bad_mask.iloc[bad_positions] = True
        invalid_df = working_df.loc[bad_mask].copy()
        invalid_df["_reason_code"] = [invalid_reasons[p] for p in bad_positions]
        valid_df = working_df.loc[~bad_mask].copy().reset_index(drop=True)
    else:
        invalid_df = working_df.iloc[0:0].copy()
        invalid_df["_reason_code"] = pd.Series(dtype="object")
        valid_df = working_df.reset_index(drop=True)

    raw_quarantine_ratio = (len(invalid_df) / total_rows) if total_rows > 0 else 0.0
    quarantine_ratio = round(raw_quarantine_ratio, 6)
    cb_spec = contract.circuit_breaker
    cb_tripped = (
        total_rows >= cb_spec.min_batch_size_for_ratio
        and raw_quarantine_ratio > cb_spec.max_quarantine_ratio
    )
    if cb_tripped:
        violations.append(
            ContractViolation(
                rule_name="circuit_breaker_max_quarantine_ratio",
                severity=cb_spec.on_trip,
                message=(
                    f"Quarantine ratio {quarantine_ratio:.2%} exceeded ceiling "
                    f"{cb_spec.max_quarantine_ratio:.2%} on {total_rows} rows"
                ),
                observed_value=quarantine_ratio,
                threshold=f"<= {cb_spec.max_quarantine_ratio}",
            )
        )

    # Distribution guards (e.g. catching YYYY-01-01 synthetic date clustering)
    if run_distribution_guards:
        for guard in contract.distribution_guards:
            if guard.column not in working_df.columns or total_rows == 0:
                continue
            col_vals = working_df[guard.column]
            if guard.group_by == "year" and "year" not in working_df.columns:
                grp_series = pd.to_datetime(col_vals, errors="coerce").dt.year
            elif guard.group_by in working_df.columns:
                grp_series = working_df[guard.group_by]
            else:
                continue
            tmp = pd.DataFrame({"grp": grp_series, "val": col_vals}).dropna(subset=["grp", "val"])
            if tmp.empty:
                continue
            parsed_dates = pd.to_datetime(tmp["val"], errors="coerce", format="mixed")
            tmp["val"] = np.where(
                parsed_dates.notna() & parsed_dates.dt.time.astype(str).eq("00:00:00"),
                parsed_dates.dt.strftime("%Y-%m-%d"),
                tmp["val"].astype(str),
            )
            for grp_key, sub in tmp.groupby("grp"):
                grp_len = len(sub)
                if grp_len < guard.min_group_size:
                    continue
                vc = sub["val"].value_counts()
                top_share = float(vc.iloc[0] / grp_len)
                if top_share > guard.max_single_value_share:
                    top_val = str(vc.index[0])
                    violations.append(
                        ContractViolation(
                            rule_name=guard.name,
                            severity=guard.policy,
                            message=(
                                f"Group {guard.group_by}={grp_key}: single value {top_val!r} accounts for "
                                f"{top_share:.2%} (> {guard.max_single_value_share:.2%})"
                            ),
                            observed_value=round(top_share, 4),
                            threshold=f"<= {guard.max_single_value_share}",
                        )
                    )

    # Freshness SLA check (uses reference_time when provided for deterministic testing)
    if contract.freshness and contract.freshness.timestamp_column in working_df.columns and total_rows > 0:
        parsed_ts = pd.to_datetime(working_df[contract.freshness.timestamp_column], errors="coerce", format="mixed").dropna()
        if not parsed_ts.empty and parsed_ts.dt.tz is not None:
            parsed_ts = parsed_ts.dt.tz_convert(timezone.utc).dt.tz_localize(None)
        now_ref = reference_time or datetime.now(timezone.utc)
        if now_ref.tzinfo is None:
            now_ref = now_ref.replace(tzinfo=timezone.utc)
        else:
            now_ref = now_ref.astimezone(timezone.utc)
        if contract.freshness.ignore_future_dates and not parsed_ts.empty:
            now_cutoff = now_ref.replace(tzinfo=None)
            parsed_ts = parsed_ts[parsed_ts <= now_cutoff]
        if parsed_ts.empty:
            violations.append(
                ContractViolation(
                    rule_name="freshness_sla",
                    severity=contract.freshness.policy,
                    message=f"All values in freshness column {contract.freshness.timestamp_column} are unparseable or null",
                    observed_value="ALL_NULL_OR_NAT",
                    threshold=f"<= {contract.freshness.sla_hours}h",
                )
            )
        else:
            max_ts = parsed_ts.max().to_pydatetime()
            if max_ts.tzinfo is None:
                max_ts = max_ts.replace(tzinfo=timezone.utc)
            delta_hours = (now_ref - max_ts).total_seconds() / 3600.0
            if delta_hours < -24.0:
                violations.append(
                    ContractViolation(
                        rule_name="freshness_sla",
                        severity=contract.freshness.policy,
                        message=(
                            f"Latest {contract.freshness.timestamp_column} is {abs(delta_hours):.1f}h in the future"
                        ),
                        observed_value=round(delta_hours, 2),
                        threshold=f"<= {contract.freshness.sla_hours}h",
                    )
                )
            elif delta_hours > contract.freshness.sla_hours:
                violations.append(
                    ContractViolation(
                        rule_name="freshness_sla",
                        severity=contract.freshness.policy,
                        message=(
                            f"Latest {contract.freshness.timestamp_column} is {delta_hours:.1f}h old "
                            f"(SLA <= {contract.freshness.sla_hours}h)"
                        ),
                        observed_value=round(delta_hours, 2),
                        threshold=f"<= {contract.freshness.sla_hours}h",
                    )
                )

    blocked = any(v.severity == "BLOCK" for v in violations)
    return ContractEvaluationResult(
        pillar=contract.pillar,
        contract_version=contract.contract_version,
        valid_df=valid_df,
        invalid_df=invalid_df,
        drift_report=drift,
        violations=tuple(violations),
        coerced_null_count=coerced_count,
        quarantine_ratio=quarantine_ratio,
        circuit_breaker_tripped=cb_tripped,
        blocked=blocked,
        valid_positions=valid_positions,
        invalid_positions=tuple(bad_positions),
    )
