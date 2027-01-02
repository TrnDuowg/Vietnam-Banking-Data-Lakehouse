"""Strict Pydantic v2 schema and YAML loader for declarative DA2 Data Contracts."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CanonicalDType = Literal["string", "int", "float", "bool", "date", "timestamp"]
PolicyAction = Literal["QUARANTINE", "COERCE_NULL", "BLOCK", "WARN"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FreshnessSpec(_StrictModel):
    timestamp_column: str = Field(min_length=1)
    sla_hours: int = Field(gt=0)
    policy: Literal["WARN", "BLOCK"] = "WARN"
    ignore_future_dates: bool = False


class CircuitBreakerSpec(_StrictModel):
    max_quarantine_ratio: float = Field(gt=0.0, le=1.0, default=0.15)
    min_batch_size_for_ratio: int = Field(ge=1, default=50)
    on_trip: Literal["BLOCK", "QUARANTINE", "WARN"] = "BLOCK"


class SchemaEvolutionSpec(_StrictModel):
    on_extra_column: Literal["EVOLVE_EXTRA_JSON", "IGNORE", "BREAK_TO_DLQ"] = "EVOLVE_EXTRA_JSON"
    on_missing_required: Literal["BREAK_TO_DLQ"] = "BREAK_TO_DLQ"
    on_type_mismatch: Literal["BREAK_TO_DLQ"] = "BREAK_TO_DLQ"


class ColumnContract(_StrictModel):
    name: str = Field(min_length=1)
    dtype: CanonicalDType
    required: bool = True
    nullable: bool = True
    max_null_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    min_length: Optional[int] = Field(default=None, ge=0)
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    allowed_values: Optional[List[str]] = None
    regex: Optional[str] = None
    forbidden_regex: Optional[str] = None
    violation_reason: Optional[str] = None
    policy: PolicyAction = "QUARANTINE"

    @field_validator("regex", "forbidden_regex")
    @classmethod
    def _validate_regex_compiles(cls, val: Optional[str]) -> Optional[str]:
        if val is not None:
            try:
                re.compile(val)
            except re.error as exc:
                raise ValueError(f"Invalid regex pattern {val!r}: {exc}") from exc
        return val

    @model_validator(mode="after")
    def _validate_bounds(self) -> "ColumnContract":
        if self.min_value is not None and self.max_value is not None and self.min_value > self.max_value:
            raise ValueError(f"Column {self.name!r}: min_value cannot exceed max_value")
        return self


class DistributionGuard(_StrictModel):
    name: str = Field(min_length=1)
    column: str = Field(min_length=1)
    group_by: str = Field(min_length=1)
    max_single_value_share: float = Field(gt=0.0, le=1.0)
    min_group_size: int = Field(ge=1, default=100)
    policy: Literal["BLOCK", "WARN"] = "BLOCK"


class CrossColumnRule(_StrictModel):
    name: str = Field(min_length=1)
    rule_type: Literal["ohlcv_geometry"]
    violation_reason: str = Field(min_length=1)
    policy: Literal["QUARANTINE", "BLOCK", "WARN"] = "QUARANTINE"


class DataContract(_StrictModel):
    contract_version: str = Field(min_length=1)
    pillar: Literal[
        "market_bars",
        "news_articles",
        "ir_filings",
        "financial_statements",
        "macro_indicators",
    ]
    owner: str = Field(min_length=1)
    target_silver_table: str = Field(min_length=1)
    target_gold_table: str = Field(min_length=1)
    primary_key: List[str] = Field(min_length=1)
    freshness: Optional[FreshnessSpec] = None
    circuit_breaker: CircuitBreakerSpec = Field(default_factory=CircuitBreakerSpec)
    schema_evolution: SchemaEvolutionSpec = Field(default_factory=SchemaEvolutionSpec)
    columns: List[ColumnContract] = Field(min_length=1)
    distribution_guards: List[DistributionGuard] = Field(default_factory=list)
    cross_column_rules: List[CrossColumnRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_unique_columns(self) -> "DataContract":
        seen: set[str] = set()
        for col in self.columns:
            if col.name in seen:
                raise ValueError(f"Contract {self.pillar!r} contains duplicate column {col.name!r}")
            seen.add(col.name)
        return self


def load_contract(yaml_path: Path | str) -> DataContract:
    """Parse and strictly validate a single YAML Data Contract file."""
    path = Path(yaml_path)
    if not path.is_file():
        raise FileNotFoundError(f"Data contract YAML not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Contract YAML must be a mapping object: {path}")
    return DataContract.model_validate(raw)


def load_all_contracts(contracts_dir: Path | str) -> Dict[str, DataContract]:
    """Load and validate all `*.yaml` Data Contracts in a directory keyed by pillar."""
    base = Path(contracts_dir)
    if not base.is_dir():
        raise FileNotFoundError(f"Data contracts directory not found: {base}")
    contracts: Dict[str, DataContract] = {}
    for p in sorted(base.glob("*.yaml")):
        contract = load_contract(p)
        if contract.pillar in contracts:
            raise ValueError(f"Duplicate pillar contract {contract.pillar!r} in {p}")
        contracts[contract.pillar] = contract
    return contracts
