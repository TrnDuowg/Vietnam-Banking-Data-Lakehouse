"""Exhaustive Machine Verification Lab (SPEC_19) for the Vietnam Banking Lakehouse.

Provides:
- 65 causal technical analysis models grouped across 10 canonical schools
- Cross-stock & JdK Relative Rotation Graph analytics (27 Vietnamese banks)
- Stationary Bootstrap SPA, Hansen MCS, Storey/BH FDR, CSCV PBO, and DM HAC tests
- Safe AST formula DSL sandbox and whitebox Vietnamese consensus explainer
"""

from __future__ import annotations

from . import schools as _schools  # noqa: F401 - triggers model auto-registration
from .forecasting import (
    FORECAST_MODEL_IDS,
    FORECAST_MODEL_SPECS,
    ForecastModelMetric,
    ForecastPathPoint,
    WalkForwardForecastResult,
    aci_update_alpha,
    enforce_quantile_monotonicity,
    run_walk_forward_forecast,
)
from .registry import (
    CANONICAL_SCHOOLS,
    MODEL_REGISTRY,
    S01_MA,
    S02_TREND,
    S03_OSC,
    S04_VOLATILITY,
    S05_VOLUME_VSA,
    S06_CANDLE,
    S07_CHART_PATTERN,
    S08_PRICE_ACTION,
    S09_WAVE_HARMONIC,
    S10_INTERMARKET,
    TOTAL_EXPECTED_MODELS,
    BaseTechnicalModel,
    ModelMetadata,
    ModelRegistry,
    SchoolSpec,
    register_model,
)

__all__ = [
    "CANONICAL_SCHOOLS",
    "MODEL_REGISTRY",
    "S01_MA",
    "S02_TREND",
    "S03_OSC",
    "S04_VOLATILITY",
    "S05_VOLUME_VSA",
    "S06_CANDLE",
    "S07_CHART_PATTERN",
    "S08_PRICE_ACTION",
    "S09_WAVE_HARMONIC",
    "S10_INTERMARKET",
    "TOTAL_EXPECTED_MODELS",
    "BaseTechnicalModel",
    "ModelMetadata",
    "ModelRegistry",
    "SchoolSpec",
    "register_model",
    "FORECAST_MODEL_IDS",
    "FORECAST_MODEL_SPECS",
    "ForecastModelMetric",
    "ForecastPathPoint",
    "WalkForwardForecastResult",
    "aci_update_alpha",
    "enforce_quantile_monotonicity",
    "run_walk_forward_forecast",
]
