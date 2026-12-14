"""Causal Vietnam-market backtest engine with T+1 execution and microstructure guards."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from .regime import REGIME_ALL, REGIME_SIDEWAY, REGIME_TRENDING, classify_market_regime
from .registry import BaseTechnicalModel


DEFAULT_ROUND_TRIP_COST_BPS = 35.0
BARS_PER_YEAR_MAP: dict[str, float] = {
    "1D": 252.0,
    "1W": 52.0,
    "1H": 252.0 * 4.5,
    "30m": 252.0 * 9.0,
    "15m": 252.0 * 18.0,
    "5m": 252.0 * 54.0,
}


def normalize_ohlcv_unit_scale(
    df: pd.DataFrame,
    price_cols: tuple[str, ...] = ("open", "high", "low", "close"),
    threshold_thousand_vnd: float = 500.0,
) -> pd.DataFrame:
    """Normalize mixed VND vs thousand-VND OHLCV rows to consistent thousand-VND scale."""
    if df.empty or "close" not in df.columns:
        return df
    close_vals = pd.to_numeric(df["close"], errors="coerce")
    over_mask = close_vals > float(threshold_thousand_vnd)
    if not bool(over_mask.any()):
        return df

    out = df.copy()
    mask_np = over_mask.to_numpy(dtype=bool)
    for col in price_cols:
        if col in out.columns:
            vals = pd.to_numeric(out[col], errors="coerce").to_numpy(dtype=np.float64, copy=True)
            vals[mask_np] = vals[mask_np] / 1000.0
            out[col] = vals
    return out


@dataclass(frozen=True)
class TradeRecord:
    """Single executed signal trade record under causal next-open execution."""

    signal_idx: int
    entry_idx: int
    exit_idx: int
    direction: int  # +1 Long, -1 Bearish Warning evaluation
    regime: str
    entry_price: float
    exit_price: float
    gross_return: float
    net_return: float


@dataclass(frozen=True)
class BacktestSummary:
    """Aggregated scorecard statistics and dense daily return path."""

    model_id: str
    symbol: str
    timeframe: str
    horizon: int
    regime: str
    n_signals: int
    n_trades: int
    n_blocked_microstructure: int
    win_rate: float
    bear_warning_accuracy: float
    gross_mean_return: float
    net_mean_return: float
    net_median_return: float
    expectancy_bps: float
    payoff_ratio: float
    profit_factor: float
    sharpe_annualized: float
    max_drawdown: float
    buy_hold_return: float
    excess_vs_bh: float


@dataclass
class BacktestRunResult:
    """Complete output containing scorecards across regimes and dense position returns."""

    scorecards: list[BacktestSummary]
    trades: list[TradeRecord]
    dense_net_returns: np.ndarray
    benchmark_returns: np.ndarray


def _is_entry_blocked(
    open_p: np.ndarray,
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    vol: np.ndarray,
    anomaly: np.ndarray,
    limit_pct: np.ndarray,
    idx: int,
    direction: int,
) -> bool:
    """Guard against anomalies, zero-volume halts, and HOSE/HNX/UPCOM ceiling/floor locks."""
    if idx <= 0 or idx >= len(open_p):
        return True
    if anomaly[idx] != 0 or anomaly[idx - 1] != 0:
        return True
    if vol[idx] <= 0.0 or not np.isfinite(open_p[idx]) or open_p[idx] <= 0.0:
        return True
    prev_c = close_p[idx - 1]
    if not np.isfinite(prev_c) or prev_c <= 0.0:
        return True
    lim = float(limit_pct[idx]) if np.isfinite(limit_pct[idx]) and limit_pct[idx] > 0 else 0.07
    # Locked ceiling (high == low near upper limit): retail cannot buy on +1
    if direction > 0 and np.isclose(high_p[idx], low_p[idx], rtol=0.0, atol=1e-6):
        ceil_est = prev_c * (1.0 + lim - 0.002)
        if open_p[idx] >= ceil_est:
            return True
    # Locked floor (high == low near lower limit): cannot sell smoothly on -1
    if direction < 0 and np.isclose(high_p[idx], low_p[idx], rtol=0.0, atol=1e-6):
        floor_est = prev_c * (1.0 - lim + 0.002)
        if open_p[idx] <= floor_est:
            return True
    return False


def _resolve_exit_index(
    high_p: np.ndarray,
    low_p: np.ndarray,
    close_p: np.ndarray,
    vol: np.ndarray,
    limit_pct: np.ndarray,
    target_exit: int,
    max_slide: int = 5,
) -> int:
    """Slide exit forward if target bar is floor-locked or halted (max 5 bars)."""
    n = len(close_p)
    idx = min(target_exit, n - 1)
    for offset in range(max_slide + 1):
        cand = min(idx + offset, n - 1)
        prev_c = close_p[max(cand - 1, 0)]
        lim = float(limit_pct[cand]) if np.isfinite(limit_pct[cand]) and limit_pct[cand] > 0 else 0.07
        floor_locked = (
            cand > 0
            and np.isclose(high_p[cand], low_p[cand], rtol=0.0, atol=1e-6)
            and prev_c > 0
            and close_p[cand] <= prev_c * (1.0 - lim + 0.002)
        )
        if not floor_locked and vol[cand] > 0.0 and np.isfinite(close_p[cand]) and close_p[cand] > 0.0:
            return cand
        if cand == n - 1:
            return cand
    return idx


def _summarize_trades(
    trades: list[TradeRecord],
    n_signals: int,
    n_blocked: int,
    dense_net: np.ndarray,
    bench_ret: np.ndarray,
    bear_hits: list[bool],
    model_id: str,
    symbol: str,
    timeframe: str,
    horizon: int,
    regime: str,
    mask: np.ndarray | None = None,
) -> BacktestSummary:
    """Compute bounded scorecard metrics with safe NaN/division guards."""
    reg_trades = [t for t in trades if regime == REGIME_ALL or t.regime == regime]
    n_trades = len(reg_trades)
    bars_yr = BARS_PER_YEAR_MAP.get(timeframe, 252.0)

    if regime == REGIME_ALL:
        r_slice = dense_net if mask is None else dense_net[mask]
        b_slice = bench_ret if mask is None else bench_ret[mask]
    else:
        reg_dense = np.zeros_like(dense_net)
        eval_mask = mask.copy() if mask is not None else np.ones(len(dense_net), dtype=bool)
        for tr in reg_trades:
            reg_dense[tr.entry_idx : tr.exit_idx + 1] = dense_net[tr.entry_idx : tr.exit_idx + 1]
            eval_mask[tr.entry_idx : tr.exit_idx + 1] = True
        r_slice = reg_dense[eval_mask]
        b_slice = bench_ret[mask] if mask is not None else bench_ret

    if len(r_slice) >= 2:
        mean_r = float(np.mean(r_slice))
        std_r = float(np.std(r_slice, ddof=1))
        sharpe = (mean_r / std_r) * float(np.sqrt(bars_yr)) if std_r > 1e-10 else 0.0
        equity = np.cumprod(1.0 + np.clip(r_slice, -0.95, 5.0))
        running_peak = np.maximum.accumulate(equity)
        dd = (equity - running_peak) / np.maximum(running_peak, 1e-12)
        max_dd = float(np.min(dd))
        bh_eq = float(np.prod(1.0 + np.clip(b_slice, -0.95, 5.0)) - 1.0)
        strat_eq = float(equity[-1] - 1.0)
    else:
        sharpe = 0.0
        max_dd = 0.0
        bh_eq = 0.0
        strat_eq = 0.0

    bear_acc = float(np.mean(bear_hits)) if bear_hits else 0.0

    if n_trades == 0:
        return BacktestSummary(
            model_id=model_id,
            symbol=symbol,
            timeframe=timeframe,
            horizon=horizon,
            regime=regime,
            n_signals=n_signals,
            n_trades=0,
            n_blocked_microstructure=n_blocked,
            win_rate=0.0,
            bear_warning_accuracy=bear_acc,
            gross_mean_return=0.0,
            net_mean_return=0.0,
            net_median_return=0.0,
            expectancy_bps=0.0,
            payoff_ratio=0.0,
            profit_factor=0.0,
            sharpe_annualized=sharpe,
            max_drawdown=max_dd,
            buy_hold_return=bh_eq,
            excess_vs_bh=strat_eq - bh_eq,
        )

    nets = np.array([t.net_return for t in reg_trades], dtype=np.float64)
    grosses = np.array([t.gross_return for t in reg_trades], dtype=np.float64)
    wins = nets[nets > 0.0]
    losses = nets[nets < 0.0]

    win_rate = float(len(wins) / n_trades)
    avg_win = float(np.mean(wins)) if len(wins) > 0 else 0.0
    avg_loss = float(np.abs(np.mean(losses))) if len(losses) > 0 else 0.0
    payoff = float(min(avg_win / avg_loss, 99.0)) if avg_loss > 1e-10 else (float(min(avg_win * 100.0, 99.0)) if avg_win > 0 else 0.0)
    sum_wins = float(np.sum(wins))
    sum_losses = float(np.abs(np.sum(losses)))
    pf = float(min(sum_wins / sum_losses, 99.0)) if sum_losses > 1e-10 else (99.0 if sum_wins > 0 else 0.0)

    return BacktestSummary(
        model_id=model_id,
        symbol=symbol,
        timeframe=timeframe,
        horizon=horizon,
        regime=regime,
        n_signals=n_signals,
        n_trades=n_trades,
        n_blocked_microstructure=n_blocked,
        win_rate=win_rate,
        bear_warning_accuracy=bear_acc,
        gross_mean_return=float(np.mean(grosses)),
        net_mean_return=float(np.mean(nets)),
        net_median_return=float(np.median(nets)),
        expectancy_bps=float(np.mean(nets) * 10_000.0),
        payoff_ratio=payoff,
        profit_factor=pf,
        sharpe_annualized=sharpe,
        max_drawdown=max_dd,
        buy_hold_return=bh_eq,
        excess_vs_bh=strat_eq - bh_eq,
    )


def run_causal_backtest(
    df: pd.DataFrame,
    signals: pd.Series,
    model_id: str,
    symbol: str = "UNKNOWN",
    timeframe: str = "1D",
    horizon: int = 5,
    cost_bps: float = DEFAULT_ROUND_TRIP_COST_BPS,
    include_regime_breakdown: bool = True,
    precomputed_regimes: np.ndarray | None = None,
    precomputed_bench_ret: np.ndarray | None = None,
) -> BacktestRunResult:
    """Execute strict causal backtest (signal at ``t`` close -> fill at ``t+1`` open).

    Enforces Long-Only active trade evaluation (consistent with Vietnam equity
    short-selling ban) while separately auditing Bearish ``-1`` warning hit-rate.
    Returns scorecards for ``ALL``, ``TRENDING``, and ``SIDEWAY`` regimes plus the
    dense active daily net return vector for SPA / MCS / PBO / DM testing.
    """
    n = len(df)
    sig_arr = pd.to_numeric(signals, errors="coerce").fillna(0).to_numpy(dtype=np.int8)
    open_p = df["open"].to_numpy(dtype=np.float64)
    high_p = df["high"].to_numpy(dtype=np.float64)
    low_p = df["low"].to_numpy(dtype=np.float64)
    close_p = df["close"].to_numpy(dtype=np.float64)
    vol = df["volume"].to_numpy(dtype=np.float64)
    anomaly = (
        df["is_anomaly"].to_numpy(dtype=np.int64)
        if "is_anomaly" in df.columns
        else np.zeros(n, dtype=np.int64)
    )
    limit_pct = (
        df["daily_price_limit_pct"].to_numpy(dtype=np.float64)
        if "daily_price_limit_pct" in df.columns
        else np.full(n, 0.07, dtype=np.float64)
    )

    regimes = precomputed_regimes if precomputed_regimes is not None else classify_market_regime(df).to_numpy(dtype=object)
    cost_frac = float(cost_bps) / 10_000.0
    half_cost = 0.5 * cost_frac

    if precomputed_bench_ret is not None:
        bench_ret = precomputed_bench_ret
    else:
        bench_ret = np.zeros(n, dtype=np.float64)
        if n > 1:
            valid_c = (close_p[:-1] > 0.0) & np.isfinite(close_p[:-1]) & np.isfinite(close_p[1:])
            bench_ret[1:] = np.where(valid_c, (close_p[1:] / np.where(valid_c, close_p[:-1], 1.0)) - 1.0, 0.0)

    dense_net = np.zeros(n, dtype=np.float64)
    trades: list[TradeRecord] = []
    bear_hits_by_regime: list[tuple[str, bool]] = []
    blocked_regimes: list[str] = []
    n_buy_signals = int(np.sum(sig_arr == 1))

    # Jump directly across non-zero signal bars rather than looping over empty bars
    active_exit = -1
    for t_np in np.flatnonzero(sig_arr != 0):
        t = int(t_np)
        if t >= n - 1:
            break
        s_t = int(sig_arr[t])
        if s_t == -1:
            eval_entry = t + 1
            if not _is_entry_blocked(open_p, high_p, low_p, close_p, vol, anomaly, limit_pct, eval_entry, -1):
                eval_exit = _resolve_exit_index(high_p, low_p, close_p, vol, limit_pct, min(t + horizon, n - 1))
                if eval_exit > eval_entry:
                    bear_hits_by_regime.append((str(regimes[t]), bool(close_p[eval_exit] < open_p[eval_entry])))
        if s_t != 1 or t + 1 <= active_exit:
            continue

        entry_idx = t + 1
        if _is_entry_blocked(open_p, high_p, low_p, close_p, vol, anomaly, limit_pct, entry_idx, 1):
            blocked_regimes.append(str(regimes[t]))
            continue

        target_exit = min(t + horizon, n - 1)
        early_exit = target_exit
        min_hold_end = min(entry_idx + 2, n - 1)
        for j in range(min_hold_end, target_exit):
            if sig_arr[j] == -1:
                early_exit = j
                break
        exit_idx = _resolve_exit_index(high_p, low_p, close_p, vol, limit_pct, early_exit)
        if exit_idx <= entry_idx:
            continue

        entry_px = float(open_p[entry_idx])
        exit_px = float(close_p[exit_idx])
        gross = (exit_px / entry_px) - 1.0
        net = gross - cost_frac

        trades.append(
            TradeRecord(
                signal_idx=t,
                entry_idx=entry_idx,
                exit_idx=exit_idx,
                direction=1,
                regime=str(regimes[t]),
                entry_price=entry_px,
                exit_price=exit_px,
                gross_return=gross,
                net_return=net,
            )
        )
        dense_net[entry_idx] += ((close_p[entry_idx] / entry_px) - 1.0) - half_cost
        if exit_idx > entry_idx:
            dense_net[entry_idx + 1 : exit_idx + 1] += bench_ret[entry_idx + 1 : exit_idx + 1]
        dense_net[exit_idx] -= half_cost
        active_exit = exit_idx

    all_bear_hits = [hit for _, hit in bear_hits_by_regime]
    scorecards = [
        _summarize_trades(
            trades=trades,
            n_signals=n_buy_signals,
            n_blocked=len(blocked_regimes),
            dense_net=dense_net,
            bench_ret=bench_ret,
            bear_hits=all_bear_hits,
            model_id=model_id,
            symbol=symbol,
            timeframe=timeframe,
            horizon=horizon,
            regime=REGIME_ALL,
            mask=None,
        )
    ]
    if include_regime_breakdown:
        for reg_name in (REGIME_TRENDING, REGIME_SIDEWAY):
            reg_mask = regimes == reg_name
            reg_buy_count = int(np.sum((sig_arr == 1) & reg_mask))
            reg_blocked = sum(1 for r in blocked_regimes if r == reg_name)
            reg_bear_hits = [hit for r, hit in bear_hits_by_regime if r == reg_name]
            scorecards.append(
                _summarize_trades(
                    trades=trades,
                    n_signals=reg_buy_count,
                    n_blocked=reg_blocked,
                    dense_net=dense_net,
                    bench_ret=bench_ret,
                    bear_hits=reg_bear_hits,
                    model_id=model_id,
                    symbol=symbol,
                    timeframe=timeframe,
                    horizon=horizon,
                    regime=reg_name,
                    mask=reg_mask,
                )
            )
    return BacktestRunResult(
        scorecards=scorecards,
        trades=trades,
        dense_net_returns=dense_net,
        benchmark_returns=bench_ret,
    )


def evaluate_model_with_backtest(
    model: BaseTechnicalModel,
    df: pd.DataFrame,
    symbol: str = "UNKNOWN",
    timeframe: str = "1D",
    horizon: int = 5,
    params: dict[str, Any] | None = None,
    context: dict[str, pd.DataFrame] | None = None,
    cost_bps: float = DEFAULT_ROUND_TRIP_COST_BPS,
) -> BacktestRunResult:
    """Convenience helper running causal signal generation and backtest end-to-end."""
    signals = model.compute_signals(df, params=params, context=context)
    return run_causal_backtest(
        df=df,
        signals=signals,
        model_id=model.metadata.model_id,
        symbol=symbol,
        timeframe=timeframe,
        horizon=horizon,
        cost_bps=cost_bps,
    )
