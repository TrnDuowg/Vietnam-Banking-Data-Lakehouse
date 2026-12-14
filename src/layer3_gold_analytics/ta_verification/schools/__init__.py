"""Ten technical analysis school modules for exhaustive machine verification.

School modules register all 65 canonical models into ``MODEL_REGISTRY`` on import.
"""

from __future__ import annotations

from . import (
    _primitives,
    s01_moving_averages,
    s02_trend_following,
    s03_oscillators,
    s04_volatility,
    s05_volume_vsa,
    s06_candlesticks,
    s07_chart_patterns,
    s08_price_action,
    s09_wave_harmonic,
    s10_intermarket,
)

__all__ = [
    "_primitives",
    "s01_moving_averages",
    "s02_trend_following",
    "s03_oscillators",
    "s04_volatility",
    "s05_volume_vsa",
    "s06_candlesticks",
    "s07_chart_patterns",
    "s08_price_action",
    "s09_wave_harmonic",
    "s10_intermarket",
]
