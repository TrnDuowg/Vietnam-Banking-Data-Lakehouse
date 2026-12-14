"""Shared causal vectorized math primitives for all 10 TA model schools.

All functions in this module guarantee strict causality (output at bar ``t`` uses
exclusively bars ``0..t``), safe zero-denominator guards, and zero trigonometric
or synthetic random calls (compliant with ``test_architecture_and_naming_guard.py``).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


EPS = 1e-12


def safe_div(num: pd.Series | np.ndarray, den: pd.Series | np.ndarray, fill: float = 0.0) -> pd.Series:
    """Elementwise division guarding against zero/NaN/Inf denominators."""
    num_s = pd.Series(num, dtype="float64")
    den_s = pd.Series(den, dtype="float64").replace(0.0, np.nan)
    res = (num_s / den_s).replace([np.inf, -np.inf], np.nan).fillna(fill)
    return res


def crossover(fast: pd.Series, slow: pd.Series) -> pd.Series:
    """Emit +1 on upward cross, -1 on downward cross, 0 otherwise (strictly causal)."""
    prev_fast = fast.shift(1)
    prev_slow = slow.shift(1)
    bull = (fast > slow) & (prev_fast <= prev_slow)
    bear = (fast < slow) & (prev_fast >= prev_slow)
    sig = pd.Series(0, index=fast.index, dtype="int8")
    sig[bull.fillna(False)] = 1
    sig[bear.fillna(False)] = -1
    return sig


def threshold_cross(series: pd.Series, lower: float, upper: float) -> pd.Series:
    """Mean-reversion cross: +1 crossing above lower band, -1 crossing below upper band."""
    prev = series.shift(1)
    bull = (series > lower) & (prev <= lower)
    bear = (series < upper) & (prev >= upper)
    sig = pd.Series(0, index=series.index, dtype="int8")
    sig[bull.fillna(False)] = 1
    sig[bear.fillna(False)] = -1
    return sig


def sma(series: pd.Series, window: int) -> pd.Series:
    """Causal Simple Moving Average."""
    return series.astype("float64").rolling(window=max(1, int(window)), min_periods=max(1, int(window))).mean()


def ema(series: pd.Series, window: int) -> pd.Series:
    """Causal Exponential Moving Average."""
    return series.astype("float64").ewm(span=max(1, int(window)), adjust=False).mean()


def _causal_linear_filter(series: pd.Series, weights: np.ndarray) -> pd.Series:
    """Fast vectorized causal weighted filter via reversed-kernel convolution."""
    arr = series.to_numpy(dtype=np.float64)
    w = len(weights)
    out = np.full(len(arr), np.nan, dtype=np.float64)
    if len(arr) >= w and w >= 1:
        out[w - 1 :] = np.convolve(arr, weights[::-1], mode="valid")
    return pd.Series(out, index=series.index, dtype="float64")


def wma(series: pd.Series, window: int) -> pd.Series:
    """Causal Linear Weighted Moving Average (vectorized C convolution)."""
    w = max(1, int(window))
    weights = np.arange(1, w + 1, dtype=np.float64)
    weights = weights / float(weights.sum())
    return _causal_linear_filter(series, weights)


def dema(series: pd.Series, window: int) -> pd.Series:
    """Double Exponential Moving Average: 2*EMA - EMA(EMA)."""
    e1 = ema(series, window)
    e2 = ema(e1, window)
    return 2.0 * e1 - e2


def tema(series: pd.Series, window: int) -> pd.Series:
    """Triple Exponential Moving Average: 3*EMA1 - 3*EMA2 + EMA3."""
    e1 = ema(series, window)
    e2 = ema(e1, window)
    e3 = ema(e2, window)
    return 3.0 * e1 - 3.0 * e2 + e3


def hma(series: pd.Series, window: int) -> pd.Series:
    """Hull Moving Average: WMA(2*WMA(n/2) - WMA(n), sqrt(n))."""
    n = max(4, int(window))
    half = max(2, n // 2)
    sqrt_n = max(2, int(np.sqrt(n)))
    diff = 2.0 * wma(series, half) - wma(series, n)
    return wma(diff, sqrt_n)


def kama(series: pd.Series, er_period: int = 10, fast_n: int = 2, slow_n: int = 30) -> pd.Series:
    """Kaufman Adaptive Moving Average computed strictly bar-by-bar."""
    arr = series.to_numpy(dtype=np.float64)
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n <= er_period:
        return pd.Series(out, index=series.index, dtype="float64")
    fast_sc = 2.0 / (fast_n + 1.0)
    slow_sc = 2.0 / (slow_n + 1.0)
    out[er_period - 1] = arr[er_period - 1]
    for i in range(er_period, n):
        change = abs(arr[i] - arr[i - er_period])
        volatility = float(np.sum(np.abs(np.diff(arr[i - er_period : i + 1]))))
        er = (change / volatility) if volatility > EPS else 0.0
        sc = (er * (fast_sc - slow_sc) + slow_sc) ** 2
        prev = out[i - 1] if np.isfinite(out[i - 1]) else arr[i - 1]
        out[i] = prev + sc * (arr[i] - prev)
    return pd.Series(out, index=series.index, dtype="float64")


def true_range(df: pd.DataFrame) -> pd.Series:
    """Wilder True Range."""
    high = df["high"].astype("float64")
    low = df["low"].astype("float64")
    prev_close = df["close"].astype("float64").shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    return pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder smoothed Average True Range."""
    tr = true_range(df)
    return tr.ewm(alpha=1.0 / max(1, int(period)), adjust=False).mean()


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Wilder Relative Strength Index [0, 100]."""
    delta = series.astype("float64").diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / max(1, int(period)), adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / max(1, int(period)), adjust=False).mean()
    rs = safe_div(avg_gain, avg_loss, fill=np.nan)
    val = 100.0 - (100.0 / (1.0 + rs))
    return val.fillna(50.0)


def causal_rolling_linreg_slope(series: pd.Series, window: int) -> pd.Series:
    """Closed-form causal OLS slope over trailing ``window`` bars."""
    w = max(2, int(window))
    x = np.arange(w, dtype=np.float64)
    x_mean = x.mean()
    x_dev = x - x_mean
    denom = float(np.dot(x_dev, x_dev))
    return series.astype("float64").rolling(window=w, min_periods=w).apply(
        lambda y: float(np.dot(x_dev, y - y.mean()) / denom) if denom > EPS else 0.0,
        raw=True,
    )


def causal_confirmed_pivots(
    high: pd.Series,
    low: pd.Series,
    left: int = 3,
    right: int = 3,
) -> tuple[pd.Series, pd.Series]:
    """Identify pivot highs/lows strictly at confirmation bar ``t = k + right``.

    NEVER emits a pivot before ``right`` subsequent bars have closed, guaranteeing
    zero lookahead bias. Returns two Series aligned to ``high.index`` containing
    ``NaN`` everywhere except at the confirmation index ``t``, where the value is
    the confirmed pivot price ``high[t - right]`` or ``low[t - right]``.
    """
    h = high.to_numpy(dtype=np.float64)
    l = low.to_numpy(dtype=np.float64)
    n = len(h)
    pivot_high = np.full(n, np.nan, dtype=np.float64)
    pivot_low = np.full(n, np.nan, dtype=np.float64)
    win = left + right + 1
    if n < win:
        return (
            pd.Series(pivot_high, index=high.index, dtype="float64"),
            pd.Series(pivot_low, index=low.index, dtype="float64"),
        )
    wh = np.lib.stride_tricks.sliding_window_view(h, win)
    wl = np.lib.stride_tricks.sliding_window_view(l, win)
    mh = np.max(wh, axis=1)
    ml = np.min(wl, axis=1)
    ph_mask = np.all(np.isfinite(wh), axis=1) & (wh[:, left] == mh) & (np.sum(wh == mh[:, None], axis=1) == 1)
    pl_mask = np.all(np.isfinite(wl), axis=1) & (wl[:, left] == ml) & (np.sum(wl == ml[:, None], axis=1) == 1)
    pivot_high[left + right :] = np.where(ph_mask, wh[:, left], np.nan)
    pivot_low[left + right :] = np.where(pl_mask, wl[:, left], np.nan)
    return (
        pd.Series(pivot_high, index=high.index, dtype="float64"),
        pd.Series(pivot_low, index=low.index, dtype="float64"),
    )


def causal_nadaraya_watson(series: pd.Series, window: int = 35, bandwidth: float = 5.0) -> pd.Series:
    """Strictly causal Gaussian-kernel Nadaraya-Watson smoother (bars ``t-window+1..t`` only).

    Uses ``np.exp(-d^2 / (2 * bw^2))`` over historical offsets ``d in [0, window-1]``
    so future bars ``> t`` NEVER enter the kernel average. Vectorized via C convolution.
    """
    w = max(5, int(window))
    bw = max(1e-3, float(bandwidth))
    offsets = np.arange(w - 1, -1, -1, dtype=np.float64)
    weights = np.exp(-0.5 * (offsets / bw) ** 2)
    weights = weights / float(weights.sum())
    return _causal_linear_filter(series, weights)
