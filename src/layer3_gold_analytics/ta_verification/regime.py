"""Causal market regime classification (ADX Trending vs Sideway & Volatility Regimes)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .schools._primitives import safe_div, true_range


REGIME_ALL = "ALL"
REGIME_TRENDING = "TRENDING"
REGIME_SIDEWAY = "SIDEWAY"


def compute_causal_adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Compute strictly causal Wilder ADX series aligned to ``df.index``."""
    p = max(2, int(period))
    high = df["high"].astype("float64")
    low = df["low"].astype("float64")
    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0.0), up_move, 0.0),
        index=df.index,
        dtype="float64",
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0.0), down_move, 0.0),
        index=df.index,
        dtype="float64",
    )
    tr_s = true_range(df).ewm(alpha=1.0 / p, adjust=False).mean()
    plus_di = 100.0 * safe_div(plus_dm.ewm(alpha=1.0 / p, adjust=False).mean(), tr_s)
    minus_di = 100.0 * safe_div(minus_dm.ewm(alpha=1.0 / p, adjust=False).mean(), tr_s)
    dx = 100.0 * safe_div((plus_di - minus_di).abs(), plus_di + minus_di)
    return dx.ewm(alpha=1.0 / p, adjust=False).mean().fillna(0.0)


def classify_market_regime(df: pd.DataFrame, adx_period: int = 14, adx_threshold: float = 22.0) -> pd.Series:
    """Label each bar strictly causally as ``TRENDING`` or ``SIDEWAY``."""
    adx_val = compute_causal_adx(df, period=adx_period)
    labels = np.where(adx_val >= adx_threshold, REGIME_TRENDING, REGIME_SIDEWAY)
    return pd.Series(labels, index=df.index, name="regime", dtype="object")
