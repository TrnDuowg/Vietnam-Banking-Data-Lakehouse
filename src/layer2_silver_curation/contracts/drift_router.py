"""Schema drift classifier and non-breaking evolution router for DA2 Data Contracts."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from src.layer2_silver_curation.contracts.contract_schema import ColumnContract, DataContract


class DriftSeverity(str, Enum):
    NONE = "NONE"
    NON_BREAKING = "NON_BREAKING"
    BREAKING = "BREAKING"


@dataclass(frozen=True)
class SchemaDriftReport:
    pillar: str
    severity: DriftSeverity
    extra_columns: Tuple[str, ...]
    missing_required_columns: Tuple[str, ...]
    widened_columns: Tuple[str, ...]
    breaking_type_mismatches: Tuple[str, ...]
    reason_codes: Tuple[str, ...]


def _json_default(obj: Any) -> Any:
    if isinstance(obj, (date, datetime, pd.Timestamp)):
        return obj.isoformat()
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return None if np.isnan(obj) or np.isinf(obj) else float(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return str(obj)


def _clean_json_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, float) and (np.isnan(val) or np.isinf(val)):
        return None
    if isinstance(val, (np.floating,)) and (np.isnan(val) or np.isinf(val)):
        return None
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return _json_default(val) if not isinstance(val, (str, int, float, bool)) else val


def _classify_dtype_compatibility(series: pd.Series, col_spec: ColumnContract) -> str:
    """Return 'OK', 'WIDENED', or 'BREAKING' for incoming series against contract dtype."""
    non_null = series.dropna()
    if non_null.empty:
        return "OK"

    dtype = series.dtype
    target = col_spec.dtype

    if target == "string":
        return "OK"

    if target == "bool":
        if pd.api.types.is_bool_dtype(dtype):
            return "OK"
        if non_null.map(lambda v: isinstance(v, (bool, np.bool_))).all():
            return "OK"
        return "BREAKING"

    if target == "int":
        if pd.api.types.is_bool_dtype(dtype):
            return "BREAKING"
        if non_null.map(lambda v: isinstance(v, (bool, np.bool_))).any():
            return "BREAKING"
        if pd.api.types.is_integer_dtype(dtype):
            return "WIDENED" if str(dtype) in ("int8", "int16", "int32", "uint8", "uint16", "uint32") else "OK"
        parsed = pd.to_numeric(non_null, errors="coerce")
        if parsed.isna().any() or not np.all(np.isfinite(parsed.to_numpy(dtype=float))):
            return "BREAKING"
        if not np.all(parsed.to_numpy(dtype=float) == np.floor(parsed.to_numpy(dtype=float))):
            return "BREAKING"
        return "WIDENED"

    if target == "float":
        if pd.api.types.is_bool_dtype(dtype):
            return "BREAKING"
        if non_null.map(lambda v: isinstance(v, (bool, np.bool_))).any():
            return "BREAKING"
        if pd.api.types.is_float_dtype(dtype):
            return "WIDENED" if str(dtype) == "float32" else "OK"
        if pd.api.types.is_integer_dtype(dtype):
            return "WIDENED"
        parsed = pd.to_numeric(non_null, errors="coerce")
        if parsed.isna().any():
            return "BREAKING"
        return "WIDENED"

    if target == "date":
        if pd.api.types.is_datetime64_any_dtype(dtype):
            return "WIDENED"
        if non_null.map(lambda v: isinstance(v, (bool, np.bool_, int, float, np.integer, np.floating))).any():
            return "BREAKING"
        if non_null.map(lambda v: type(v) is date).all():
            return "OK"
        parsed = pd.to_datetime(non_null, errors="coerce", format="mixed")
        if parsed.isna().any():
            return "BREAKING"
        return "WIDENED"

    if target == "timestamp":
        if pd.api.types.is_datetime64_any_dtype(dtype):
            return "OK"
        if non_null.map(lambda v: isinstance(v, (bool, np.bool_, int, float, np.integer, np.floating))).any():
            return "BREAKING"
        parsed = pd.to_datetime(non_null, errors="coerce", format="mixed")
        if parsed.isna().any():
            return "BREAKING"
        return "WIDENED"

    return "OK"


def inspect_and_route_schema_drift(
    df: pd.DataFrame,
    contract: DataContract,
) -> Tuple[pd.DataFrame, SchemaDriftReport]:
    """Classify incoming schema changes and capture non-breaking extra columns into JSON."""
    out = df.copy()
    contract_cols: Dict[str, ColumnContract] = {c.name: c for c in contract.columns}
    pk_set = set(contract.primary_key)
    known_cols = set(contract_cols) | pk_set | {"_extra_fields_json"}

    # Preserve standard operational/lineage columns without classifying them as unexpected drift
    preserved_meta_cols = {
        "published_at",
        "effective_publish_date",
        "trading_date",
        "summary",
        "content",
        "symbol",
        "source",
        "source_domain",
        "_id",
        "_source",
        "_source_url",
        "_payload_hash",
        "_pipeline_version",
        "source_url",
        "_ingested_at",
        "bar_time",
        "date_id",
        "open_vnd",
        "high_vnd",
        "low_vnd",
        "close_vnd",
        "ticker",
        "exchange",
        "resolution",
        "value",
        "daily_price_limit_pct",
        "is_anomaly",
        "data_tier",
        "stream_type",
        "inferred_tickers",
        "primary_ticker",
        "banking_topic_code",
        "salience_score",
        "is_quant_relevant",
        "simhash_64",
        "sentiment_score",
        "sentiment_label",
        "sentiment_confidence",
    }

    missing_required = tuple(
        c.name for c in contract.columns if c.required and c.name not in out.columns
    )
    extra_cols = tuple(
        sorted(c for c in out.columns if c not in known_cols and c not in preserved_meta_cols)
    )

    widened: List[str] = []
    breaking_types: List[str] = []
    for c in contract.columns:
        if c.name not in out.columns:
            continue
        compat = _classify_dtype_compatibility(out[c.name], c)
        if compat == "WIDENED":
            widened.append(c.name)
        elif compat == "BREAKING":
            breaking_types.append(c.name)

    if extra_cols and contract.schema_evolution.on_extra_column == "EVOLVE_EXTRA_JSON":
        existing_extras = (
            out["_extra_fields_json"].tolist()
            if "_extra_fields_json" in out.columns
            else [None] * len(out)
        )
        extras_list: List[str] = []
        extra_frame = out[list(extra_cols)]
        for prev_json, row_vals in zip(existing_extras, extra_frame.itertuples(index=False, name=None)):
            payload: Dict[str, Any] = {}
            if isinstance(prev_json, str) and prev_json.strip():
                try:
                    loaded = json.loads(prev_json)
                    if isinstance(loaded, dict):
                        payload.update(loaded)
                except ValueError:
                    pass
            for col, val in zip(extra_cols, row_vals):
                payload[col] = _clean_json_value(val)
            extras_list.append(json.dumps(payload, ensure_ascii=False, allow_nan=False))
        out = out.drop(columns=list(extra_cols))
        out["_extra_fields_json"] = extras_list

    reasons: List[str] = []
    for m in missing_required:
        reasons.append(f"SCHEMA_MISSING_COLUMN:{m}")
    for b in breaking_types:
        reasons.append(f"SCHEMA_TYPE_MISMATCH:{b}")
    if extra_cols:
        if contract.schema_evolution.on_extra_column == "BREAK_TO_DLQ":
            for e in extra_cols:
                reasons.append(f"SCHEMA_EXTRA_COLUMN:{e}")
        elif contract.schema_evolution.on_extra_column == "EVOLVE_EXTRA_JSON":
            reasons.append("SCHEMA_EVOLVED")

    if missing_required or breaking_types or (
        extra_cols and contract.schema_evolution.on_extra_column == "BREAK_TO_DLQ"
    ):
        severity = DriftSeverity.BREAKING
    elif extra_cols or widened:
        severity = DriftSeverity.NON_BREAKING
    else:
        severity = DriftSeverity.NONE

    return (
        out,
        SchemaDriftReport(
            pillar=contract.pillar,
            severity=severity,
            extra_columns=extra_cols,
            missing_required_columns=missing_required,
            widened_columns=tuple(widened),
            breaking_type_mismatches=tuple(breaking_types),
            reason_codes=tuple(reasons),
        ),
    )
