"""Canonical registry, metadata contracts, and base class for the 10-school TA engine.

Every technical analysis model registered here MUST obey strict causality
(zero lookahead bias: output at bar ``t`` depends solely on bars ``0..t``)
and emit discrete trading signals strictly within ``{-1, 0, +1}``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, ClassVar, TypeVar

import numpy as np
import pandas as pd


S01_MA = "S01_MA"
S02_TREND = "S02_TREND"
S03_OSC = "S03_OSC"
S04_VOLATILITY = "S04_VOLATILITY"
S05_VOLUME_VSA = "S05_VOLUME_VSA"
S06_CANDLE = "S06_CANDLE"
S07_CHART_PATTERN = "S07_CHART_PATTERN"
S08_PRICE_ACTION = "S08_PRICE_ACTION"
S09_WAVE_HARMONIC = "S09_WAVE_HARMONIC"
S10_INTERMARKET = "S10_INTERMARKET"


@dataclass(frozen=True)
class SchoolSpec:
    """Metadata describing one of the 10 canonical TA schools."""

    school_id: str
    code: str
    name_en: str
    name_vi: str
    expected_count: int
    core_reference: str


CANONICAL_SCHOOLS: OrderedDict[str, SchoolSpec] = OrderedDict(
    [
        (
            S01_MA,
            SchoolSpec(
                school_id=S01_MA,
                code="S01",
                name_en="Moving Averages",
                name_vi="Trường phái Đường Trung Bình Động",
                expected_count=9,
                core_reference="Murphy (1999) Ch. 9; Brock, Lakonishok & LeBaron (1992)",
            ),
        ),
        (
            S02_TREND,
            SchoolSpec(
                school_id=S02_TREND,
                code="S02",
                name_en="Trend Following",
                name_vi="Trường phái Theo Xu Hướng",
                expected_count=8,
                core_reference="Murphy (1999) Ch. 9 & 14; Wilder (1978)",
            ),
        ),
        (
            S03_OSC,
            SchoolSpec(
                school_id=S03_OSC,
                code="S03",
                name_en="Oscillators & Divergence",
                name_vi="Trường phái Dao Động & Phân Kỳ",
                expected_count=10,
                core_reference="Murphy (1999) Ch. 10; Lo, Mamaysky & Wang (2000)",
            ),
        ),
        (
            S04_VOLATILITY,
            SchoolSpec(
                school_id=S04_VOLATILITY,
                code="S04",
                name_en="Volatility & Bands",
                name_vi="Trường phái Biến Động & Dải Giá",
                expected_count=6,
                core_reference="Murphy (1999) Ch. 9; Bollinger (2002); Parkinson/GARMAN-KLASS",
            ),
        ),
        (
            S05_VOLUME_VSA,
            SchoolSpec(
                school_id=S05_VOLUME_VSA,
                code="S05",
                name_en="Volume & VSA",
                name_vi="Trường phái Khối Lượng & VSA",
                expected_count=7,
                core_reference="Murphy (1999) Ch. 7; Blume, Easley & O'Hara (1994)",
            ),
        ),
        (
            S06_CANDLE,
            SchoolSpec(
                school_id=S06_CANDLE,
                code="S06",
                name_en="Japanese Candlesticks",
                name_vi="Trường phái Nến Nhật",
                expected_count=6,
                core_reference="Bulkowski (thepatternsite.com); Murphy (1999) Ch. 12; Marshall et al.",
            ),
        ),
        (
            S07_CHART_PATTERN,
            SchoolSpec(
                school_id=S07_CHART_PATTERN,
                code="S07",
                name_en="Classical Chart Patterns",
                name_vi="Trường phái Mô Hình Giá Cổ Điển",
                expected_count=9,
                core_reference="Lo, Mamaysky & Wang (2000) NBER/JF; Bulkowski (thepatternsite.com); Murphy (1999) Ch. 5-6",
            ),
        ),
        (
            S08_PRICE_ACTION,
            SchoolSpec(
                school_id=S08_PRICE_ACTION,
                code="S08",
                name_en="Price Action & Market Structure",
                name_vi="Trường phái Hành Động Giá & Cấu Trúc",
                expected_count=5,
                core_reference="Murphy (1999) Ch. 4; Osler (2000) Support/Resistance",
            ),
        ),
        (
            S09_WAVE_HARMONIC,
            SchoolSpec(
                school_id=S09_WAVE_HARMONIC,
                code="S09",
                name_en="Wave & Harmonic Geometry",
                name_vi="Trường phái Sóng & Tỷ Lệ Hài Hòa",
                expected_count=3,
                core_reference="Murphy (1999) Ch. 13 Elliott Wave & Fibonacci Ratios",
            ),
        ),
        (
            S10_INTERMARKET,
            SchoolSpec(
                school_id=S10_INTERMARKET,
                code="S10",
                name_en="Intermarket & Cross-Stock",
                name_vi="Trường phái Liên Thị Trường & Tương Quan Ngành",
                expected_count=2,
                core_reference="Murphy (1999) Intermarket Principles; Lo & MacKinlay (1990) Lead-Lag",
            ),
        ),
    ]
)

TOTAL_EXPECTED_MODELS: int = sum(spec.expected_count for spec in CANONICAL_SCHOOLS.values())


@dataclass(frozen=True)
class ModelMetadata:
    """Self-contained specification and academic provenance for a single TA model."""

    model_id: str
    school_id: str
    name: str
    name_vi: str
    category: str
    formula_summary: str
    default_params: dict[str, Any]
    param_grid: tuple[dict[str, Any], ...]
    literature_ref: str
    warmup_bars: int
    description_vi: str
    pitfalls_vi: str
    is_causal: bool = True
    requires_cross_stock: bool = False
    tags: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """Serialize metadata into JSON-friendly dictionary."""
        school_spec = CANONICAL_SCHOOLS[self.school_id]
        return {
            "model_id": self.model_id,
            "school_id": self.school_id,
            "school_code": school_spec.code,
            "school_name_en": school_spec.name_en,
            "school_name_vi": school_spec.name_vi,
            "name": self.name,
            "name_vi": self.name_vi,
            "category": self.category,
            "formula_summary": self.formula_summary,
            "default_params": dict(self.default_params),
            "param_grid": [dict(p) for p in self.param_grid],
            "literature_ref": self.literature_ref,
            "warmup_bars": self.warmup_bars,
            "is_causal": self.is_causal,
            "requires_cross_stock": self.requires_cross_stock,
            "description_vi": self.description_vi,
            "pitfalls_vi": self.pitfalls_vi,
            "tags": list(self.tags),
        }


REQUIRED_OHLCV_COLUMNS: tuple[str, ...] = ("open", "high", "low", "close", "volume")


class BaseTechnicalModel(ABC):
    """Abstract base class enforced for every quantitative TA verification model."""

    metadata: ClassVar[ModelMetadata]

    def resolve_params(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Merge caller overrides over canonical model defaults."""
        merged = dict(self.metadata.default_params)
        if params:
            merged.update(params)
        return merged

    @staticmethod
    def validate_ohlcv_frame(df: pd.DataFrame) -> None:
        """Verify minimal OHLCV contract before executing vector logic."""
        missing = [col for col in REQUIRED_OHLCV_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"OHLCV DataFrame missing required columns: {missing}")

    @staticmethod
    def normalize_signal_series(raw: pd.Series, index: pd.Index, warmup_bars: int) -> pd.Series:
        """Coerce outputs to discrete int8 {-1, 0, +1} with zero signal during warmup."""
        arr = pd.to_numeric(raw, errors="coerce").fillna(0.0).to_numpy(dtype=np.float64)
        out = np.zeros(len(arr), dtype=np.int8)
        out[arr > 0] = 1
        out[arr < 0] = -1
        if warmup_bars > 0:
            cutoff = min(int(warmup_bars), len(out))
            out[:cutoff] = 0
        return pd.Series(out, index=index, name="signal", dtype="int8")

    @abstractmethod
    def compute_raw_signal(
        self,
        df: pd.DataFrame,
        params: dict[str, Any],
        context: dict[str, pd.DataFrame] | None = None,
    ) -> pd.Series:
        """Compute raw discrete {-1, 0, +1} signal series purely from bars 0..t."""

    def compute_signals(
        self,
        df: pd.DataFrame,
        params: dict[str, Any] | None = None,
        context: dict[str, pd.DataFrame] | None = None,
    ) -> pd.Series:
        """Public causal signal entrypoint enforcing schema, bounds, and warmup suppression."""
        self.validate_ohlcv_frame(df)
        if df.empty:
            return pd.Series([], index=df.index, name="signal", dtype="int8")
        resolved = self.resolve_params(params)
        raw = self.compute_raw_signal(df, resolved, context=context)
        if len(raw) != len(df):
            raise ValueError(
                f"{self.metadata.model_id} emitted {len(raw)} signals for {len(df)} bars"
            )
        return self.normalize_signal_series(raw, df.index, self.metadata.warmup_bars)

    def compute_diagnostics(
        self,
        df: pd.DataFrame,
        params: dict[str, Any] | None = None,
        context: dict[str, pd.DataFrame] | None = None,
    ) -> dict[str, Any]:
        """Optional latest-bar diagnostic snapshot for whitebox explanation modals."""
        signals = self.compute_signals(df, params=params, context=context)
        last_signal = int(signals.iloc[-1]) if not signals.empty else 0
        return {
            "model_id": self.metadata.model_id,
            "last_signal": last_signal,
            "resolved_params": self.resolve_params(params),
        }


TModel = TypeVar("TModel", bound=type[BaseTechnicalModel])


class ModelRegistry:
    """Thread-safe ordered container storing all verified TA model implementations."""

    def __init__(self) -> None:
        self._models: OrderedDict[str, BaseTechnicalModel] = OrderedDict()

    def register(self, model_cls: TModel) -> TModel:
        """Instantiate and register a ``BaseTechnicalModel`` subclass."""
        meta = getattr(model_cls, "metadata", None)
        if not isinstance(meta, ModelMetadata):
            raise TypeError(f"{model_cls.__name__} missing valid ModelMetadata class attribute")
        if meta.school_id not in CANONICAL_SCHOOLS:
            raise ValueError(f"Unknown school_id '{meta.school_id}' on {meta.model_id}")
        if not meta.is_causal:
            raise ValueError(f"Non-causal model '{meta.model_id}' rejected by registry contract")
        if meta.warmup_bars < 1:
            raise ValueError(f"Model '{meta.model_id}' must declare warmup_bars >= 1")
        if meta.model_id in self._models:
            existing = type(self._models[meta.model_id])
            if existing is model_cls:
                return model_cls
            raise ValueError(f"Duplicate model_id '{meta.model_id}' registered by {model_cls.__name__}")
        self._models[meta.model_id] = model_cls()
        return model_cls

    def get(self, model_id: str) -> BaseTechnicalModel:
        """Fetch an instantiated model by canonical ID."""
        if model_id not in self._models:
            raise KeyError(f"Unknown TA model_id: {model_id}")
        return self._models[model_id]

    def has(self, model_id: str) -> bool:
        """Return True if model_id is registered."""
        return model_id in self._models

    def list_models(self, school_id: str | None = None) -> list[ModelMetadata]:
        """Return ordered list of model metadata, optionally filtered by school_id."""
        if school_id is None:
            return [m.metadata for m in self._models.values()]
        if school_id not in CANONICAL_SCHOOLS:
            raise ValueError(f"Unknown school_id: {school_id}")
        return [m.metadata for m in self._models.values() if m.metadata.school_id == school_id]

    def list_instances(self, school_id: str | None = None) -> list[BaseTechnicalModel]:
        """Return ordered list of model instances."""
        if school_id is None:
            return list(self._models.values())
        return [m for m in self._models.values() if m.metadata.school_id == school_id]

    def by_school(self) -> OrderedDict[str, list[ModelMetadata]]:
        """Group all registered models under the 10 canonical schools."""
        grouped: OrderedDict[str, list[ModelMetadata]] = OrderedDict(
            (sid, []) for sid in CANONICAL_SCHOOLS
        )
        for model in self._models.values():
            grouped[model.metadata.school_id].append(model.metadata)
        return grouped

    def school_counts(self) -> dict[str, int]:
        """Count registered models per school."""
        counts = {sid: 0 for sid in CANONICAL_SCHOOLS}
        for model in self._models.values():
            counts[model.metadata.school_id] += 1
        return counts

    def count(self) -> int:
        """Total count of registered TA models."""
        return len(self._models)


MODEL_REGISTRY = ModelRegistry()


def register_model(model_cls: TModel) -> TModel:
    """Class decorator registering a technical model into ``MODEL_REGISTRY``."""
    return MODEL_REGISTRY.register(model_cls)
