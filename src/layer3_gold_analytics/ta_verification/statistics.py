"""Statistical Anti-Snooping Suite (Hansen SPA, Hansen MCS, Storey/BH FDR, CSCV PBO, DM HAC).

Implements rigorous multiple-hypothesis correction grounded in:
- Hansen (2005) Superior Predictive Ability (SPA) with Politis-Romano Stationary Bootstrap
- Hansen, Lunde & Nason (2011) Model Confidence Set (90% MCS)
- Benjamini-Hochberg (1995) & Storey-Tibshirani (2003) False Discovery Rate (FDR q-value)
- Bailey, Borwein, López de Prado & Zhu (2017) CSCV Probability of Backtest Overfitting (PBO)
- Diebold & Mariano (1995) + Harvey-Leybourne-Newbold (1997) HAC Test
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from itertools import combinations
import math
import threading
from typing import Callable, NamedTuple, Sequence

import numpy as np


EPS = 1e-12


def _two_sided_normal_pvalue(stat: float) -> float:
    """Exact two-sided standard normal p-value via complementary error function."""
    if not math.isfinite(stat):
        return 1.0
    return float(min(1.0, max(0.0, math.erfc(abs(stat) / math.sqrt(2.0)))))


def _one_sided_upper_normal_pvalue(stat: float) -> float:
    """Upper-tail normal p-value P(Z >= stat)."""
    if not math.isfinite(stat):
        return 1.0
    return float(min(1.0, max(0.0, 0.5 * math.erfc(stat / math.sqrt(2.0)))))


def newey_west_lrv(series: np.ndarray, max_lag: int | None = None) -> float:
    """Bartlett-kernel Newey-West (1987) HAC long-run variance estimator."""
    x = np.asarray(series, dtype=np.float64)
    t = len(x)
    if t < 3:
        return 0.0
    centered = x - np.mean(x)
    lag = max_lag if max_lag is not None else max(1, int(math.floor(t ** (1.0 / 3.0))))
    lag = min(lag, t - 1)
    gamma0 = float(np.dot(centered, centered) / t)
    lrv = gamma0
    for k in range(1, lag + 1):
        w = 1.0 - (k / float(lag + 1))
        cov_k = float(np.dot(centered[k:], centered[:-k]) / t)
        lrv += 2.0 * w * cov_k
    return max(lrv, 0.0)


class _CacheInfo(NamedTuple):
    hits: int
    misses: int
    maxsize: int
    currsize: int
    currbytes: int


def _byte_bounded_array_cache(
    max_entries: int = 64,
    max_total_bytes: int = 64 * 1024 * 1024,
    max_entry_bytes: int = 8 * 1024 * 1024,
) -> Callable:
    """Thread-safe LRU cache for read-only numpy arrays bounded by both count and byte budget."""

    def decorator(fn: Callable) -> Callable:
        lock = threading.Lock()
        store: OrderedDict[tuple, tuple[np.ndarray, int]] = OrderedDict()
        state = {"bytes": 0, "hits": 0, "misses": 0}

        def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            with lock:
                hit = store.get(key)
                if hit is not None:
                    store.move_to_end(key)
                    state["hits"] += 1
                    return hit[0]
                state["misses"] += 1
            value = fn(*args, **kwargs)
            nbytes = int(getattr(value, "nbytes", 0))
            if nbytes <= max_entry_bytes:
                with lock:
                    while store and (len(store) >= max_entries or state["bytes"] + nbytes > max_total_bytes):
                        _, (_, old_bytes) = store.popitem(last=False)
                        state["bytes"] -= old_bytes
                    store[key] = (value, nbytes)
                    state["bytes"] += nbytes
            return value

        def cache_clear() -> None:
            with lock:
                store.clear()
                state["bytes"] = 0
                state["hits"] = 0
                state["misses"] = 0

        def cache_info() -> _CacheInfo:
            with lock:
                return _CacheInfo(
                    hits=state["hits"],
                    misses=state["misses"],
                    maxsize=max_entries,
                    currsize=len(store),
                    currbytes=state["bytes"],
                )

        setattr(wrapper, "cache_clear", cache_clear)
        setattr(wrapper, "cache_info", cache_info)
        setattr(wrapper, "__wrapped__", fn)
        return wrapper

    return decorator


@_byte_bounded_array_cache(max_entries=64, max_total_bytes=64 * 1024 * 1024, max_entry_bytes=8 * 1024 * 1024)
def stationary_bootstrap_indices(
    n_obs: int,
    n_boot: int,
    avg_block_len: int = 10,
    seed: int = 42,
) -> np.ndarray:
    """Politis & Romano (1994) Stationary Bootstrap index matrix ``(n_boot, n_obs)``.

    Uses geometric random block lengths with restart probability ``q = 1 / avg_block_len``
    and circular wrap-around modulo ``n_obs``. Cached read-only for repeated SPA/MCS calls.
    """
    if n_obs <= 1:
        arr = np.zeros((max(1, n_boot), max(1, n_obs)), dtype=np.int64)
        arr.setflags(write=False)
        return arr
    rng = np.random.default_rng(seed)
    L = max(2, int(avg_block_len))
    q = 1.0 / float(L)
    starts = rng.integers(0, n_obs, size=(n_boot, n_obs), dtype=np.int64)
    jumps = rng.random(size=(n_boot, n_obs)) < q
    jumps[:, 0] = True

    idx = np.empty((n_boot, n_obs), dtype=np.int64)
    idx[:, 0] = starts[:, 0]
    for t in range(1, n_obs):
        cont = (idx[:, t - 1] + 1) % n_obs
        idx[:, t] = np.where(jumps[:, t], starts[:, t], cont)
    idx.setflags(write=False)
    return idx


@_byte_bounded_array_cache(max_entries=64, max_total_bytes=64 * 1024 * 1024, max_entry_bytes=8 * 1024 * 1024)
def stationary_bootstrap_weights(
    n_obs: int,
    n_boot: int,
    avg_block_len: int = 10,
    seed: int = 42,
) -> np.ndarray:
    """Normalized observation frequency matrix ``(n_boot, n_obs)`` for zero-copy ``W @ d``."""
    boot_idx = stationary_bootstrap_indices(n_obs=n_obs, n_boot=n_boot, avg_block_len=avg_block_len, seed=seed)
    weights = np.empty((boot_idx.shape[0], max(1, n_obs)), dtype=np.float64)
    inv_n = 1.0 / float(max(1, n_obs))
    for b in range(boot_idx.shape[0]):
        weights[b] = np.bincount(boot_idx[b], minlength=max(1, n_obs)) * inv_n
    weights.setflags(write=False)
    return weights


@dataclass(frozen=True)
class SpaResult:
    """Hansen (2005) SPA bootstrap test result."""

    spa_stat: float
    p_value_consistent: float
    p_value_upper: float
    best_model_idx: int
    n_models: int
    n_obs: int
    n_boot: int
    avg_block_len: int


def run_hansen_spa_test(
    excess_matrix: np.ndarray,
    n_boot: int = 500,
    avg_block_len: int = 10,
    seed: int = 42,
) -> SpaResult:
    """Hansen (2005) Superior Predictive Ability (SPA) Reality Check across M models.

    Args:
        excess_matrix: Array of shape ``(T, M)`` of active excess returns ``d_{t,k}``.
    """
    d = np.asarray(excess_matrix, dtype=np.float64)
    if d.ndim != 2 or d.shape[0] < 10 or d.shape[1] < 1:
        return SpaResult(
            spa_stat=0.0,
            p_value_consistent=1.0,
            p_value_upper=1.0,
            best_model_idx=0,
            n_models=int(d.shape[1]) if d.ndim == 2 else 0,
            n_obs=int(d.shape[0]) if d.ndim >= 1 else 0,
            n_boot=n_boot,
            avg_block_len=avg_block_len,
        )
    t_obs, m_cnt = d.shape
    sqrt_t = math.sqrt(float(t_obs))
    d_bar = np.mean(d, axis=0)
    hac_lag = max(1, int(math.floor(t_obs ** (1.0 / 3.0))))
    omega = np.array([math.sqrt(max(newey_west_lrv(d[:, k], hac_lag), 1e-16)) for k in range(m_cnt)])
    valid = omega > 1e-12
    if not np.any(valid):
        return SpaResult(0.0, 1.0, 1.0, 0, m_cnt, t_obs, n_boot, avg_block_len)

    t_stats = np.where(valid, (sqrt_t * d_bar) / np.where(valid, omega, 1.0), 0.0)
    best_idx = int(np.argmax(t_stats))
    spa_stat = float(max(0.0, np.max(t_stats)))

    log_log_t = math.sqrt(2.0 * math.log(max(math.log(max(t_obs, 20)), 1.1)))
    recenter_c = np.where(t_stats <= -log_log_t, 0.0, d_bar)

    boot_w = stationary_bootstrap_weights(t_obs, n_boot=n_boot, avg_block_len=avg_block_len, seed=seed)
    boot_means = boot_w @ d  # shape (n_boot, M)
    centered_cons = boot_means - recenter_c[None, :]
    centered_upper = boot_means - d_bar[None, :]

    denom = np.where(valid, omega, 1.0)[None, :]
    boot_stats_cons = np.where(valid[None, :], (sqrt_t * centered_cons) / denom, 0.0)
    boot_stats_up = np.where(valid[None, :], (sqrt_t * centered_upper) / denom, 0.0)

    max_cons = np.maximum(0.0, np.max(boot_stats_cons, axis=1))
    max_up = np.maximum(0.0, np.max(boot_stats_up, axis=1))

    if spa_stat <= 0.0:
        p_cons = 1.0
        p_up = 1.0
    else:
        p_cons = float(np.mean(max_cons >= spa_stat))
        p_up = float(np.mean(max_up >= spa_stat))

    return SpaResult(
        spa_stat=spa_stat,
        p_value_consistent=min(1.0, max(0.0, p_cons)),
        p_value_upper=min(1.0, max(0.0, p_up)),
        best_model_idx=best_idx,
        n_models=m_cnt,
        n_obs=t_obs,
        n_boot=n_boot,
        avg_block_len=avg_block_len,
    )


def compute_model_confidence_set(
    excess_matrix: np.ndarray,
    alpha: float = 0.10,
    n_boot: int = 400,
    avg_block_len: int = 10,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """Hansen, Lunde & Nason (2011) Model Confidence Set via T_max elimination.

    Higher mean excess return = better performance. Models eliminated earliest have
    lowest ``mcs_pvalues``; models surviving with ``mcs_pvalue > alpha`` belong to the
    ``(1 - alpha)`` Model Confidence Set.

    Returns:
        ``(mcs_pvalues, in_mcs_mask)`` each of length ``M``.
    """
    d = np.asarray(excess_matrix, dtype=np.float64)
    t_obs, m_cnt = d.shape if d.ndim == 2 else (0, 0)
    if m_cnt == 0 or t_obs < 10:
        return np.ones(m_cnt, dtype=np.float64), np.ones(m_cnt, dtype=bool)
    if m_cnt == 1:
        return np.array([1.0], dtype=np.float64), np.array([True], dtype=bool)

    boot_w = stationary_bootstrap_weights(t_obs, n_boot=n_boot, avg_block_len=avg_block_len, seed=seed)
    boot_means_full = boot_w @ d  # (B, M)
    sample_means_full = d.mean(axis=0)  # (M,)

    surviving = list(range(m_cnt))
    raw_elim_p = np.ones(m_cnt, dtype=np.float64)
    elim_order: list[int] = []

    while len(surviving) > 1:
        idx_arr = np.array(surviving, dtype=np.int64)
        mu_sub = sample_means_full[idx_arr]
        b_sub = boot_means_full[:, idx_arr]

        # Deviation relative to average over active set S: d_bar_i. = mu_i - mean_S(mu)
        mu_avg = np.mean(mu_sub)
        b_avg = np.mean(b_sub, axis=1, keepdims=True)
        diff_sample = mu_sub - mu_avg
        diff_boot = (b_sub - b_avg) - diff_sample[None, :]

        std_boot = np.std(diff_boot, axis=0, ddof=1)
        valid = std_boot > 1e-12
        if not np.any(valid):
            break

        # Negative diff_sample means model is worse than set average -> candidate for elimination
        t_i = np.where(valid, (-diff_sample) / np.where(valid, std_boot, 1.0), 0.0)
        t_max = float(np.max(t_i))
        worst_local = int(np.argmax(t_i))
        worst_global = surviving[worst_local]

        boot_t = np.where(valid[None, :], (-diff_boot) / np.where(valid, std_boot, 1.0)[None, :], 0.0)
        boot_max = np.max(boot_t, axis=1)
        p_step = float(np.mean(boot_max >= t_max))

        raw_elim_p[worst_global] = min(1.0, max(0.0, p_step))
        elim_order.append(worst_global)
        surviving.pop(worst_local)

    for last_idx in surviving:
        raw_elim_p[last_idx] = 1.0
        elim_order.append(last_idx)

    # Enforce monotonic non-decreasing MCS p-values along elimination sequence
    mcs_pvals = np.ones(m_cnt, dtype=np.float64)
    running_max = 0.0
    for idx_m in elim_order:
        running_max = max(running_max, raw_elim_p[idx_m])
        mcs_pvals[idx_m] = running_max

    in_mcs = mcs_pvals >= float(alpha)
    return mcs_pvals, in_mcs


def compute_bh_storey_fdr(p_values: Sequence[float] | np.ndarray, lam: float = 0.5) -> tuple[np.ndarray, float]:
    """Storey-Tibshirani (2003) / Benjamini-Hochberg positive FDR q-values.

    Returns ``(q_values, pi0_estimate)``.
    """
    p = np.clip(np.asarray(p_values, dtype=np.float64), 0.0, 1.0)
    m = len(p)
    if m == 0:
        return np.array([], dtype=np.float64), 1.0
    if m == 1:
        return p.copy(), 1.0

    num_above = int(np.sum(p > lam))
    pi0 = float(num_above) / float((1.0 - lam) * m) if num_above > 0 else 1.0
    pi0 = float(min(1.0, max(0.1, pi0)))

    order = np.argsort(p, kind="mergesort")
    sorted_p = p[order]
    ranks = np.arange(1, m + 1, dtype=np.float64)
    raw_q = (pi0 * float(m) * sorted_p) / ranks
    raw_q = np.minimum(1.0, raw_q)

    # Backward cumulative minimum ensures monotonicity wrt sorted p-values
    mono_q = np.minimum.accumulate(raw_q[::-1])[::-1]
    q_values = np.empty(m, dtype=np.float64)
    q_values[order] = np.clip(mono_q, 0.0, 1.0)
    return q_values, pi0


def compute_hac_raw_pvalues(
    excess_matrix: np.ndarray,
    one_sided_positive: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute per-model Newey-West HAC t-statistics and raw p-values."""
    d = np.asarray(excess_matrix, dtype=np.float64)
    if d.ndim != 2 or d.shape[0] < 5 or d.shape[1] == 0:
        m = d.shape[1] if d.ndim == 2 else 0
        return np.zeros(m, dtype=np.float64), np.ones(m, dtype=np.float64)
    t_obs, m_cnt = d.shape
    lag = max(1, int(math.floor(t_obs ** (1.0 / 3.0))))
    t_stats = np.zeros(m_cnt, dtype=np.float64)
    p_vals = np.ones(m_cnt, dtype=np.float64)
    for k in range(m_cnt):
        col = d[:, k]
        mu = float(np.mean(col))
        lrv = newey_west_lrv(col, lag)
        se = math.sqrt(lrv / float(t_obs)) if lrv > 1e-16 else 0.0
        if se <= 1e-12:
            t_val = 0.0
        else:
            t_val = mu / se
        t_stats[k] = t_val
        p_vals[k] = _one_sided_upper_normal_pvalue(t_val) if one_sided_positive else _two_sided_normal_pvalue(t_val)
    return t_stats, p_vals


@dataclass(frozen=True)
class CscvPboResult:
    """Bailey et al. (2017) Combinatorially Symmetric Cross-Validation PBO output."""

    pbo: float
    prob_oos_loss: float
    n_splits: int
    n_combinations: int
    median_logit: float


def compute_cscv_pbo(
    returns_matrix: np.ndarray,
    n_blocks: int = 8,
    max_combinations: int = 252,
) -> CscvPboResult:
    """Compute CSCV Probability of Backtest Overfitting across ``M >= 2`` candidate paths."""
    r = np.asarray(returns_matrix, dtype=np.float64)
    if r.ndim != 2 or r.shape[0] < max(40, n_blocks * 4) or r.shape[1] < 2:
        return CscvPboResult(pbo=0.5, prob_oos_loss=0.5, n_splits=0, n_combinations=0, median_logit=0.0)

    t_obs, m_cnt = r.shape
    s = n_blocks if n_blocks % 2 == 0 else n_blocks - 1
    s = max(4, min(s, 10))
    usable = (t_obs // s) * s
    r_trim = r[t_obs - usable :]
    block_size = usable // s
    blocks = r_trim.reshape(s, block_size, m_cnt)

    # Precompute block sums & sum-of-squares for ultra-fast O(1) Sharpe computation per block combination
    b_sum = blocks.sum(axis=1)  # (S, M)
    b_sq = (blocks ** 2).sum(axis=1)  # (S, M)
    n_half = (s // 2) * block_size

    all_splits = list(combinations(range(s), s // 2))
    if len(all_splits) > max_combinations:
        step = max(1, len(all_splits) // max_combinations)
        all_splits = all_splits[::step][:max_combinations]

    all_idx = set(range(s))
    logits: list[float] = []
    oos_neg = 0

    for is_blocks in all_splits:
        oos_blocks = tuple(all_idx - set(is_blocks))
        is_idx = list(is_blocks)
        oos_idx = list(oos_blocks)

        is_mean = b_sum[is_idx].sum(axis=0) / float(n_half)
        is_var = np.maximum((b_sq[is_idx].sum(axis=0) / float(n_half)) - is_mean ** 2, 0.0)
        is_std = np.sqrt(is_var)
        is_sharpe = np.where(is_std > 1e-12, is_mean / np.where(is_std > 1e-12, is_std, 1.0), 0.0)

        oos_mean = b_sum[oos_idx].sum(axis=0) / float(n_half)
        oos_var = np.maximum((b_sq[oos_idx].sum(axis=0) / float(n_half)) - oos_mean ** 2, 0.0)
        oos_std = np.sqrt(oos_var)
        oos_sharpe = np.where(oos_std > 1e-12, oos_mean / np.where(oos_std > 1e-12, oos_std, 1.0), 0.0)

        n_star = int(np.argmax(is_sharpe))
        star_oos = float(oos_sharpe[n_star])
        if star_oos < 0.0:
            oos_neg += 1

        # Strict relative rank in (0, 1) with midpoint tie handling
        less_cnt = float(np.sum(oos_sharpe < star_oos))
        eq_cnt = float(np.sum(oos_sharpe == star_oos))
        rank_val = (less_cnt + 0.5 * eq_cnt) / float(m_cnt)
        rank_clamped = min(1.0 - 1.0 / (m_cnt + 1.0), max(1.0 / (m_cnt + 1.0), rank_val))
        logits.append(math.log(rank_clamped / (1.0 - rank_clamped)))

    if not logits:
        return CscvPboResult(pbo=0.5, prob_oos_loss=0.5, n_splits=s, n_combinations=0, median_logit=0.0)

    logits_arr = np.asarray(logits, dtype=np.float64)
    pbo = float(np.mean(logits_arr <= 0.0))
    return CscvPboResult(
        pbo=pbo,
        prob_oos_loss=float(oos_neg / len(logits)),
        n_splits=s,
        n_combinations=len(logits),
        median_logit=float(np.median(logits_arr)),
    )


@dataclass(frozen=True)
class DieboldMarianoResult:
    """Diebold-Mariano (1995) HAC pairwise test result."""

    dm_stat: float
    p_value: float
    mean_diff_bps: float
    hac_lag: int
    n_obs: int
    verdict: str


def compute_diebold_mariano_hac(
    returns_a: np.ndarray,
    returns_b: np.ndarray,
    horizon: int = 5,
) -> DieboldMarianoResult:
    """Two-sided Diebold-Mariano HAC test comparing active net returns A vs B."""
    a = np.asarray(returns_a, dtype=np.float64)
    b = np.asarray(returns_b, dtype=np.float64)
    n = min(len(a), len(b))
    if n < 10:
        return DieboldMarianoResult(0.0, 1.0, 0.0, 1, n, "INSUFFICIENT_DATA")
    diff = a[:n] - b[:n]
    mean_diff = float(np.mean(diff))
    lag = max(1, min(int(horizon) - 1, int(math.floor(n ** (1.0 / 3.0)))))
    lrv = newey_west_lrv(diff, max_lag=lag)
    se = math.sqrt(lrv / float(n)) if lrv > 1e-18 else 0.0
    if se <= 1e-12 or abs(mean_diff) <= 1e-15:
        return DieboldMarianoResult(0.0, 1.0, mean_diff * 10_000.0, lag, n, "INDISTINGUISHABLE")

    dm_raw = mean_diff / se
    # Harvey, Leybourne & Newbold (1997) finite-sample adjustment
    h = max(1, int(horizon))
    hln_factor_sq = max((n + 1.0 - 2.0 * h + (h * (h - 1.0)) / float(n)) / float(n), 0.05)
    dm_stat = dm_raw * math.sqrt(hln_factor_sq)
    p_val = _two_sided_normal_pvalue(dm_stat)

    if p_val <= 0.05:
        verdict = "MODEL_A_BETTER" if dm_stat > 0 else "MODEL_B_BETTER"
    elif p_val <= 0.10:
        verdict = "MODEL_A_MARGINAL" if dm_stat > 0 else "MODEL_B_MARGINAL"
    else:
        verdict = "INDISTINGUISHABLE"

    return DieboldMarianoResult(
        dm_stat=float(dm_stat),
        p_value=float(p_val),
        mean_diff_bps=float(mean_diff * 10_000.0),
        hac_lag=lag,
        n_obs=n,
        verdict=verdict,
    )


def assign_verification_badge(
    n_trades: int,
    fdr_q_value: float,
    in_mcs_90: bool,
    spa_pvalue: float,
    pbo: float,
    net_mean_return: float,
) -> str:
    """Assign strict anti-snooping badge without inflating weak strategies."""
    if n_trades < 10:
        return "INSUFFICIENT_DATA"
    if (
        n_trades >= 20
        and net_mean_return > 0.0
        and fdr_q_value <= 0.10
        and in_mcs_90
        and spa_pvalue <= 0.10
        and pbo <= 0.45
    ):
        return "VERIFIED_SURVIVOR"
    if n_trades >= 15 and net_mean_return > 0.0 and (fdr_q_value <= 0.25 or in_mcs_90):
        return "MARGINAL_EDGE"
    return "SNOOPING_NOISE"
