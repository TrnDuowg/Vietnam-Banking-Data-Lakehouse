"""Multi-series Cross-Stock Analytics: Chain-Linked Sector Index, JdK RRG, Big-4 Lead-Lag & Pairs."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Iterable

import numpy as np
import pandas as pd

from .schools._primitives import EPS, safe_div, sma


BIG4_SYMBOLS: tuple[str, ...] = ("VCB", "BID", "CTG")


@dataclass(frozen=True)
class RrgPoint:
    """Single point on the JdK Relative Rotation Graph for a bank ticker."""

    symbol: str
    bar_time: str
    rs_ratio: float
    rs_momentum: float
    quadrant: str
    relative_return_20d: float
    trail: list[dict[str, float | str]]


@dataclass(frozen=True)
class LeadLagMetric:
    """Predictive correlation & beta from a Big-4 bellwether at lag k -> follower bank."""

    leader: str
    follower: str
    lag: int
    correlation: float
    predictive_beta: float
    t_stat: float
    n_obs: int


@dataclass(frozen=True)
class PairSpreadSignal:
    """Pairwise banking log-ratio Bollinger Z-score spread state."""

    symbol_a: str
    symbol_b: str
    correlation: float
    current_zscore: float
    signal_direction: str  # "LONG_A_SHORT_B", "SHORT_A_LONG_B", "NEUTRAL"
    mean_reversion_hit_rate_5d: float
    n_events: int


def _extract_clean_close_panel(bars_by_symbol: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Build bar_time-aligned panel of clean closes across bank tickers."""
    series_map: dict[str, pd.Series] = {}
    for sym, df in sorted(bars_by_symbol.items()):
        if df.empty or "close" not in df.columns:
            continue
        if "bar_time" in df.columns:
            frame = df.reset_index(drop=True)
            frame["bar_time"] = pd.to_datetime(frame["bar_time"])
            frame = frame.sort_values("bar_time").drop_duplicates(subset=["bar_time"])
            idx = pd.DatetimeIndex(frame["bar_time"])
        else:
            frame = df.copy()
            idx = pd.DatetimeIndex(frame.index)
        close = pd.to_numeric(frame["close"], errors="coerce").to_numpy(dtype=np.float64)
        if "is_anomaly" in frame.columns:
            anom = pd.to_numeric(frame["is_anomaly"], errors="coerce").fillna(0).to_numpy()
            close = np.where((anom == 0) & (close > 0.0), close, np.nan)
        else:
            close = np.where(close > 0.0, close, np.nan)
        series_map[sym] = pd.Series(close, index=idx, name=sym)
    if not series_map:
        return pd.DataFrame()
    return pd.DataFrame(series_map).sort_index()


def build_chain_linked_index(
    bars_by_symbol: dict[str, pd.DataFrame],
    symbols_subset: Iterable[str] | None = None,
    base_level: float = 100.0,
) -> pd.DataFrame:
    """Build Equal-Weighted Chain-Linked Return Index avoiding IPO/listing jumps.

    At each bar ``t``, averages available bar-to-bar simple returns across all
    banks with consecutive valid positive closes, then chain-links ``I_t = I_{t-1} * (1 + r_t)``.
    """
    panel = _extract_clean_close_panel(bars_by_symbol)
    if panel.empty:
        return pd.DataFrame(columns=["close", "bar_return", "n_constituents"])
    if symbols_subset is not None:
        keep = [s for s in symbols_subset if s in panel.columns]
        if not keep:
            return pd.DataFrame(columns=["close", "bar_return", "n_constituents"])
        panel = panel[keep]

    rets = panel.pct_change(fill_method=None)
    rets = rets.replace([np.inf, -np.inf], np.nan)
    n_const = rets.notna().sum(axis=1)
    ew_ret = rets.mean(axis=1, skipna=True).fillna(0.0)
    idx_level = float(base_level) * (1.0 + ew_ret).cumprod()
    return pd.DataFrame(
        {
            "close": idx_level,
            "bar_return": ew_ret,
            "n_constituents": n_const.astype("int64"),
        },
        index=panel.index,
    )


def _classify_quadrant(rs_ratio: float, rs_mom: float) -> str:
    if rs_ratio >= 100.0 and rs_mom >= 100.0:
        return "LEADING"
    if rs_ratio >= 100.0 and rs_mom < 100.0:
        return "WEAKENING"
    if rs_ratio < 100.0 and rs_mom < 100.0:
        return "LAGGING"
    return "IMPROVING"


def compute_jdk_rrg_snapshots(
    bars_by_symbol: dict[str, pd.DataFrame],
    sector_index_df: pd.DataFrame | None = None,
    short_win: int = 10,
    long_win: int = 40,
    norm_win: int = 60,
    trail_points: int = 5,
) -> list[RrgPoint]:
    """Compute causal JdK Relative Rotation Graph coordinates across all banks."""
    panel = _extract_clean_close_panel(bars_by_symbol)
    if panel.empty:
        return []
    sec_df = sector_index_df if sector_index_df is not None else build_chain_linked_index(bars_by_symbol)
    if sec_df.empty:
        return []
    sec_close = sec_df["close"].reindex(panel.index).ffill()

    results: list[RrgPoint] = []
    for sym in sorted(panel.columns):
        s_close = panel[sym].dropna()
        if len(s_close) < max(long_win + norm_win // 2, 60):
            continue
        aligned_sec = sec_close.reindex(s_close.index).clip(lower=EPS)
        rs = safe_div(s_close, aligned_sec, fill=1.0)
        rs_raw = 100.0 * safe_div(sma(rs, short_win), sma(rs, long_win).clip(lower=EPS), fill=1.0)
        r_mean = rs_raw.rolling(norm_win, min_periods=min(20, norm_win)).mean()
        r_std = rs_raw.rolling(norm_win, min_periods=min(20, norm_win)).std(ddof=0).clip(lower=1e-4)
        jdk_ratio = 100.0 + ((rs_raw - r_mean) / r_std)

        ratio_roc = jdk_ratio - jdk_ratio.shift(short_win)
        m_mean = ratio_roc.rolling(norm_win, min_periods=min(20, norm_win)).mean()
        m_std = ratio_roc.rolling(norm_win, min_periods=min(20, norm_win)).std(ddof=0).clip(lower=1e-4)
        jdk_mom = 100.0 + ((ratio_roc - m_mean) / m_std)

        valid_df = pd.DataFrame({"ratio": jdk_ratio, "mom": jdk_mom}).dropna()
        if valid_df.empty:
            continue
        tail = valid_df.tail(max(1, trail_points))
        last_r = float(tail["ratio"].iloc[-1])
        last_m = float(tail["mom"].iloc[-1])
        ret_20 = float((s_close.iloc[-1] / s_close.iloc[max(-21, -len(s_close))]) - (aligned_sec.iloc[-1] / aligned_sec.iloc[max(-21, -len(aligned_sec))]))
        trail = [
            {
                "bar_time": idx.isoformat() if hasattr(idx, "isoformat") else str(idx),
                "rs_ratio": round(float(row["ratio"]), 3),
                "rs_momentum": round(float(row["mom"]), 3),
            }
            for idx, row in tail.iterrows()
        ]
        last_idx = tail.index[-1]
        results.append(
            RrgPoint(
                symbol=sym,
                bar_time=last_idx.isoformat() if hasattr(last_idx, "isoformat") else str(last_idx),
                rs_ratio=round(last_r, 3),
                rs_momentum=round(last_m, 3),
                quadrant=_classify_quadrant(last_r, last_m),
                relative_return_20d=round(ret_20, 5),
                trail=trail,
            )
        )
    return results


def compute_big4_lead_lag_matrix(
    bars_by_symbol: dict[str, pd.DataFrame],
    leaders: tuple[str, ...] = BIG4_SYMBOLS,
    lags: tuple[int, ...] = (1, 2, 3),
) -> list[LeadLagMetric]:
    """Measure cross-stock lagged predictability from Big-4 bellwethers to all bank peers."""
    panel = _extract_clean_close_panel(bars_by_symbol)
    if panel.empty or len(panel) < 40:
        return []
    log_rets = np.log(panel / panel.shift(1))
    metrics: list[LeadLagMetric] = []

    for leader in leaders:
        if leader not in log_rets.columns:
            continue
        for follower in sorted(log_rets.columns):
            if follower == leader:
                continue
            for lag in lags:
                joined = pd.concat(
                    [log_rets[leader].shift(lag).rename("x"), log_rets[follower].rename("y")],
                    axis=1,
                ).dropna()
                n = len(joined)
                if n < 30:
                    continue
                x = joined["x"].to_numpy(dtype=np.float64)
                y = joined["y"].to_numpy(dtype=np.float64)
                x_dev = x - np.mean(x)
                y_dev = y - np.mean(y)
                var_x = float(np.dot(x_dev, x_dev))
                var_y = float(np.dot(y_dev, y_dev))
                if var_x <= EPS or var_y <= EPS:
                    continue
                cov_xy = float(np.dot(x_dev, y_dev))
                corr = cov_xy / np.sqrt(var_x * var_y)
                beta = cov_xy / var_x
                resid = y_dev - beta * x_dev
                s2 = float(np.dot(resid, resid)) / float(max(1, n - 2))
                se_beta = np.sqrt(s2 / var_x) if s2 > 0 else 0.0
                t_stat = (beta / se_beta) if se_beta > EPS else 0.0
                metrics.append(
                    LeadLagMetric(
                        leader=leader,
                        follower=follower,
                        lag=int(lag),
                        correlation=round(float(corr), 4),
                        predictive_beta=round(float(beta), 4),
                        t_stat=round(float(t_stat), 3),
                        n_obs=int(n),
                    )
                )
    metrics.sort(key=lambda m: abs(m.t_stat), reverse=True)
    return metrics


def compute_pair_ratio_spreads(
    bars_by_symbol: dict[str, pd.DataFrame],
    window: int = 60,
    z_entry: float = 2.0,
    horizon: int = 5,
    max_pairs: int = 12,
) -> list[PairSpreadSignal]:
    """Compute Pair Log-Ratio Bollinger Z-Score divergence & 5-bar mean-reversion hit rate."""
    panel = _extract_clean_close_panel(bars_by_symbol)
    if panel.empty or len(panel.columns) < 2:
        return []
    rets = np.log(panel / panel.shift(1))
    corr_mat = rets.corr(min_periods=max(30, window // 2))

    # Select highest-correlated valid bank pairs
    pair_scores: list[tuple[float, str, str]] = []
    cols = sorted(panel.columns)
    for a, b in combinations(cols, 2):
        c_val = corr_mat.loc[a, b]
        if np.isfinite(c_val):
            pair_scores.append((float(c_val), a, b))
    pair_scores.sort(key=lambda item: item[0], reverse=True)

    out: list[PairSpreadSignal] = []
    for corr_val, sym_a, sym_b in pair_scores[:max_pairs]:
        pair_df = panel[[sym_a, sym_b]].dropna()
        if len(pair_df) < window + horizon + 5:
            continue
        spread = np.log(pair_df[sym_a] / pair_df[sym_b])
        mean_s = spread.rolling(window, min_periods=window).mean()
        std_s = spread.rolling(window, min_periods=window).std(ddof=0).clip(lower=1e-6)
        z = (spread - mean_s) / std_s
        z_arr = z.to_numpy(dtype=np.float64)
        sp_arr = spread.to_numpy(dtype=np.float64)

        hits: list[bool] = []
        for t in range(window, len(z_arr) - horizon):
            if z_arr[t] >= z_entry:
                # Expect spread (A/B) to mean-revert downward by t+horizon
                hits.append(bool(sp_arr[t + horizon] < sp_arr[t]))
            elif z_arr[t] <= -z_entry:
                # Expect spread (A/B) to mean-revert upward by t+horizon
                hits.append(bool(sp_arr[t + horizon] > sp_arr[t]))

        last_z = float(z_arr[-1]) if np.isfinite(z_arr[-1]) else 0.0
        direction = "NEUTRAL"
        if last_z >= z_entry:
            direction = "SHORT_A_LONG_B"
        elif last_z <= -z_entry:
            direction = "LONG_A_SHORT_B"

        out.append(
            PairSpreadSignal(
                symbol_a=sym_a,
                symbol_b=sym_b,
                correlation=round(corr_val, 4),
                current_zscore=round(last_z, 3),
                signal_direction=direction,
                mean_reversion_hit_rate_5d=round(float(np.mean(hits)) if hits else 0.0, 4),
                n_events=len(hits),
            )
        )
    return out
