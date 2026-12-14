"""Walk-Forward Time-Series Forecasting, Log-HAR-RV Volatility & Adaptive Conformal Inference (SPEC_20).

Grounded strictly in peer-reviewed methodologies:
- Hyndman & Athanasopoulos (2021), FPP3 Sec. 5.10 & 5.5 (Expanding Origin Walk-Forward & Intervals)
- Meese & Rogoff (1983), Random Walk Benchmark
- Corsi (2009) & Brini (2026, arXiv:2607.05291), Log-HAR-RV & Equal-Weight Ensemble
- Koenker & Bassett (1978), Quantile Regression (Pinball Loss)
- Gibbs & Candes (2021, NeurIPS, arXiv:2106.00170), Adaptive Conformal Inference (ACI)
- Diebold & Mariano (1995) / HLN (1997), HAC Out-of-Sample Error Comparison
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from statsmodels.tsa.arima.model import ARIMA

from .backtest_engine import normalize_ohlcv_unit_scale
from .statistics import compute_diebold_mariano_hac

FORECAST_MODEL_SPECS: dict[str, str] = {
    "ENSEMBLE_QUANTILE": "Tổ Hợp Thích Nghi (Ensemble + ACI)",
    "LGBM_QUANTILE": "Học Máy Phân Vị (LightGBM Quantile)",
    "RIDGE_MACRO": "Hồi Quy Đa Nhân Tố (Ridge + Vĩ Mô)",
    "ARIMA_TS": "Tự Hồi Quy Chuỗi Thời Gian (ARIMA)",
    "RW_BASELINE": "Bước Đi Ngẫu Nhiên (Random Walk Chuẩn)",
}
FORECAST_MODEL_IDS: tuple[str, ...] = tuple(FORECAST_MODEL_SPECS.keys())
QUANTILE_LEVELS: tuple[float, ...] = (0.10, 0.25, 0.50, 0.75, 0.90)
NORMAL_Z_QUANTILES = np.array([-1.28155, -0.67449, 0.0, 0.67449, 1.28155], dtype=np.float64)


@dataclass(frozen=True)
class ForecastModelMetric:
    """Out-of-sample Walk-Forward accuracy metrics & next-horizon prediction intervals."""

    symbol: str
    timeframe: str
    horizon: int
    model_id: str
    model_name_vi: str
    n_oos_evals: int
    rmse_bps: float
    mae_bps: float
    directional_accuracy: float
    pinball_loss_bps: float
    coverage_80: float
    dm_stat_vs_rw: float
    dm_pvalue_vs_rw: float
    beats_random_walk: bool
    last_close: float
    pred_return_median_bps: float
    pred_price_q10: float
    pred_price_q25: float
    pred_price_q50: float
    pred_price_q75: float
    pred_price_q90: float
    expected_vol_annualized: float
    vol_regime: str
    last_bar_time: str


@dataclass(frozen=True)
class ForecastPathPoint:
    """Single point on the historical + Fan Chart trajectory for UI visualization."""

    symbol: str
    timeframe: str
    horizon: int
    model_id: str
    step_index: int
    bar_label: str
    actual_close: float | None
    oos_pred_close: float | None
    q10: float | None
    q25: float | None
    q50: float | None
    q75: float | None
    q90: float | None


@dataclass(frozen=True)
class WalkForwardForecastResult:
    """Complete forecast package across 5 models and Fan Chart trajectories."""

    symbol: str
    timeframe: str
    horizon: int
    metrics_by_model: dict[str, ForecastModelMetric]
    fan_chart_points: list[ForecastPathPoint]


def enforce_quantile_monotonicity(quantiles: np.ndarray) -> np.ndarray:
    """Ensure non-crossing conditional quantiles q10 <= q25 <= q50 <= q75 <= q90."""
    arr = np.asarray(quantiles, dtype=np.float64)
    return np.maximum.accumulate(arr, axis=-1)


def aci_update_alpha(
    alpha_t: float,
    target_alpha: float = 0.20,
    err_t: float = 0.0,
    gamma: float = 0.05,
) -> float:
    """Adaptive Conformal Inference online update rule (Gibbs & Candes, NeurIPS 2021)."""
    updated = float(alpha_t) + float(gamma) * (float(target_alpha) - float(err_t))
    return float(np.clip(updated, 0.02, 0.45))


def _pinball_loss_bps(y_true: np.ndarray, q_pred: np.ndarray) -> float:
    """Mean quantile pinball loss across all 5 quantiles scaled to bps."""
    losses: list[float] = []
    for j, tau in enumerate(QUANTILE_LEVELS):
        diff = y_true - q_pred[:, j]
        pl = np.where(diff >= 0.0, tau * diff, (tau - 1.0) * diff)
        losses.append(float(np.mean(pl)))
    return float(np.mean(losses) * 10_000.0)


def _compute_log_har_rv(
    df: pd.DataFrame,
    horizon: int,
    timeframe: str,
) -> tuple[float, str]:
    """Forecast annualized volatility using Log-HAR-RV (Corsi 2009; Brini 2026)."""
    high = df["high"].to_numpy(dtype=np.float64)
    low = df["low"].to_numpy(dtype=np.float64)
    close = np.maximum(df["close"].to_numpy(dtype=np.float64), 1e-6)
    n = len(close)
    bars_yr = 52.0 if timeframe == "1W" else 252.0

    prev_close = np.roll(close, 1)
    prev_close[0] = close[0]
    abs_ret = np.abs(np.log(np.maximum(close, 1e-6) / np.maximum(prev_close, 1e-6)))

    valid_hl = (high > low) & (low > 0.0)
    parkinson = np.where(
        valid_hl,
        np.sqrt(np.square(np.log(np.maximum(high, 1e-6) / np.maximum(low, 1e-6))) / (4.0 * math.log(2.0))),
        abs_ret,
    )
    rv = np.clip(np.where(np.isfinite(parkinson) & (parkinson > 1e-5), parkinson, np.maximum(abs_ret, 1e-5)), 1e-5, 0.5)
    log_rv = np.log(rv)

    s_rv = pd.Series(rv)
    log_rv_w = np.log(np.maximum(s_rv.rolling(5, min_periods=1).mean().to_numpy(dtype=np.float64), 1e-5))
    log_rv_m = np.log(np.maximum(s_rv.rolling(22, min_periods=1).mean().to_numpy(dtype=np.float64), 1e-5))

    ann_hist = rv * math.sqrt(bars_yr)
    fallback_vol = float(np.clip(ann_hist[-1], 0.05, 1.50))

    h = max(1, int(horizon))
    if n < 30 + h:
        regime = "NORMAL"
        return fallback_vol, regime

    # Build strictly causal HAR training pairs (s + h <= n - 1)
    max_s = n - 1 - h
    start_s = 22
    if max_s <= start_s + 5:
        return fallback_vol, "NORMAL"

    # Forward mean RV over (s+1 .. s+h) computed strictly for training targets s <= max_s
    future_target = np.array(
        [math.log(max(float(np.mean(rv[s + 1 : s + 1 + h])), 1e-5)) for s in range(start_s, max_s + 1)],
        dtype=np.float64,
    )
    x_train = np.column_stack(
        [
            np.ones(max_s - start_s + 1, dtype=np.float64),
            log_rv[start_s : max_s + 1],
            log_rv_w[start_s : max_s + 1],
            log_rv_m[start_s : max_s + 1],
        ]
    )
    beta, *_ = np.linalg.lstsq(x_train, future_target, rcond=None)
    x_last = np.array([1.0, log_rv[-1], log_rv_w[-1], log_rv_m[-1]], dtype=np.float64)
    pred_log_rv = float(np.clip(x_last @ beta, math.log(1e-4), math.log(0.25)))
    pred_ann_vol = float(np.clip(math.exp(pred_log_rv) * math.sqrt(bars_yr), 0.05, 1.50))

    q33 = float(np.quantile(ann_hist[22:], 0.33)) if len(ann_hist) > 25 else 0.20
    q67 = float(np.quantile(ann_hist[22:], 0.67)) if len(ann_hist) > 25 else 0.35
    if pred_ann_vol <= q33:
        vol_regime = "LOW"
    elif pred_ann_vol >= q67:
        vol_regime = "HIGH"
    else:
        vol_regime = "NORMAL"
    return pred_ann_vol, vol_regime


def _build_causal_features(
    df: pd.DataFrame,
    macro_df: pd.DataFrame | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build strictly causal feature matrix at every bar t without future leakage."""
    close = np.maximum(df["close"].to_numpy(dtype=np.float64), 1e-6)
    high = np.maximum(df["high"].to_numpy(dtype=np.float64), 1e-6)
    low = np.maximum(df["low"].to_numpy(dtype=np.float64), 1e-6)
    volume = np.maximum(df["volume"].to_numpy(dtype=np.float64), 0.0)
    n = len(close)

    s_close = pd.Series(close)
    log_close = np.log(close)
    ret_1 = pd.Series(log_close).diff(1).fillna(0.0).to_numpy(dtype=np.float64)
    ret_5 = pd.Series(log_close).diff(5).fillna(0.0).to_numpy(dtype=np.float64)
    ret_20 = pd.Series(log_close).diff(20).fillna(0.0).to_numpy(dtype=np.float64)

    rv_20 = pd.Series(ret_1).rolling(20, min_periods=5).std(ddof=1).fillna(0.02).to_numpy(dtype=np.float64)
    vol_s = pd.Series(volume)
    vol_ma20 = vol_s.rolling(20, min_periods=5).mean().replace(0.0, np.nan).to_numpy(dtype=np.float64)
    vol_ratio = np.where(np.isfinite(vol_ma20) & (vol_ma20 > 0.0), np.log1p(volume / vol_ma20), 0.0)

    # Causal RSI-14 normalized to [-1, +1]
    delta = s_close.diff(1).fillna(0.0)
    up = delta.clip(lower=0.0).rolling(14, min_periods=5).mean()
    down = (-delta).clip(lower=0.0).rolling(14, min_periods=5).mean()
    rs = up / np.maximum(down, 1e-8)
    rsi_norm = ((100.0 - 100.0 / (1.0 + rs)) - 50.0) / 50.0
    rsi_arr = np.nan_to_num(rsi_norm.to_numpy(dtype=np.float64), nan=0.0)

    # High-low intraday spread relative to close
    hl_range = np.log(np.maximum(high, low) / np.minimum(high, low))

    cols = [ret_1, ret_5, ret_20, rv_20, vol_ratio, rsi_arr, hl_range]

    # Point-in-Time As-Of Join of macro features (t_macro <= t_bar_close)
    if macro_df is not None and not macro_df.empty and "bar_time" in df.columns:
        bar_dates = pd.DataFrame(
            {
                "bar_dt": pd.to_datetime(df["bar_time"])
                .dt.tz_localize(None)
                .astype("datetime64[ns]")
                .reset_index(drop=True)
            }
        )
        m_clean = macro_df.copy()
        date_col = "date" if "date" in m_clean.columns else m_clean.columns[0]
        m_clean["macro_dt"] = (
            pd.to_datetime(m_clean[date_col]).dt.tz_localize(None).astype("datetime64[ns]")
        )
        m_clean = m_clean.sort_values("macro_dt").drop_duplicates(subset=["macro_dt"])
        keep_macro_cols = [c for c in ("interbank_on", "vn10y_yield", "yield_slope_10_2") if c in m_clean.columns]
        if keep_macro_cols:
            merged = pd.merge_asof(
                bar_dates,
                m_clean[["macro_dt", *keep_macro_cols]],
                left_on="bar_dt",
                right_on="macro_dt",
                direction="backward",
            )
            for c in keep_macro_cols:
                vals = pd.to_numeric(merged[c], errors="coerce").ffill().fillna(0.0).to_numpy(dtype=np.float64)
                cols.append(vals)

    feat_mat = np.column_stack(cols).astype(np.float64)
    feat_mat = np.nan_to_num(feat_mat, nan=0.0, posinf=0.0, neginf=0.0)
    return feat_mat, close, ret_1


def _fit_predict_arima(
    ret_history: np.ndarray,
    horizon: int,
    use_statsmodels: bool,
) -> np.ndarray:
    """Forecast multi-step cumulative log-return quantiles using causal ARIMA(1,0,1) + AR fallback."""
    n = len(ret_history)
    sigma_1 = float(np.std(ret_history[-60:], ddof=1)) if n >= 10 else 0.015
    sigma_h = max(sigma_1 * math.sqrt(float(horizon)), 1e-4)

    mean_pred = 0.0
    resid_scale = sigma_h

    if use_statsmodels and n >= 60:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fit_res = ARIMA(
                    ret_history[-min(n, 360) :],
                    order=(1, 0, 1),
                    enforce_stationarity=False,
                    enforce_invertibility=False,
                ).fit()
                fc = fit_res.forecast(steps=horizon)
                mean_pred = float(np.sum(fc))
                resids = np.asarray(fit_res.resid, dtype=np.float64)
                resids = resids[np.isfinite(resids)]
                if len(resids) >= 20:
                    resid_scale = max(float(np.std(resids, ddof=1)) * math.sqrt(float(horizon)), 1e-4)
        except Exception:
            use_statsmodels = False

    if not use_statsmodels and n >= 20:
        # Causal AR(2) OLS approximation
        y = ret_history[2:]
        x = np.column_stack([np.ones(len(y)), ret_history[1:-1], ret_history[:-2]])
        beta, *_ = np.linalg.lstsq(x, y, rcond=None)
        r_prev1 = float(ret_history[-1])
        r_prev2 = float(ret_history[-2])
        cum = 0.0
        for _ in range(horizon):
            r_next = float(np.clip(beta[0] + beta[1] * r_prev1 + beta[2] * r_prev2, -0.07, 0.07))
            cum += r_next
            r_prev2 = r_prev1
            r_prev1 = r_next
        mean_pred = cum
        resids = y - (x @ beta)
        resid_scale = max(float(np.std(resids, ddof=1)) * math.sqrt(float(horizon)), 1e-4)

    mean_pred = float(np.clip(mean_pred, -0.35, 0.35))
    q_arr = mean_pred + resid_scale * NORMAL_Z_QUANTILES
    return enforce_quantile_monotonicity(q_arr)


def _fit_ridge_predict(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
    alpha: float = 12.0,
) -> np.ndarray:
    """Closed-form Ridge regression with strictly in-train StandardScaler + residual quantiles."""
    mu = np.mean(x_train, axis=0)
    sd = np.std(x_train, axis=0, ddof=0)
    sd = np.where(sd > 1e-8, sd, 1.0)

    xz_train = (x_train - mu) / sd
    xz_test = (x_test - mu) / sd

    p = xz_train.shape[1]
    x_design = np.column_stack([np.ones(len(xz_train), dtype=np.float64), xz_train])
    reg = np.eye(p + 1, dtype=np.float64) * alpha
    reg[0, 0] = 0.0  # Do not regularize intercept

    beta = np.linalg.solve(x_design.T @ x_design + reg, x_design.T @ y_train)
    y_hat_train = x_design @ beta
    resids = y_train - y_hat_train

    y_pred = float(beta[0] + xz_test @ beta[1:])
    y_pred = float(np.clip(y_pred, -0.35, 0.35))
    q_resids = np.quantile(resids, QUANTILE_LEVELS) if len(resids) >= 10 else NORMAL_Z_QUANTILES * 0.02
    return enforce_quantile_monotonicity(y_pred + q_resids)


def _fit_lgbm_models(
    x_train: np.ndarray,
    y_train: np.ndarray,
) -> list[LGBMRegressor]:
    """Fit 5 quantile LightGBM regressors strictly on causal training matrix."""
    models: list[LGBMRegressor] = []
    for tau in QUANTILE_LEVELS:
        reg = LGBMRegressor(
            objective="quantile",
            alpha=float(tau),
            n_estimators=20,
            max_depth=3,
            num_leaves=7,
            min_child_samples=12,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            random_state=42,
            n_jobs=1,
            verbose=-1,
        )
        reg.fit(x_train, y_train)
        models.append(reg)
    return models


def _predict_lgbm_quantiles(models: list[LGBMRegressor], x_row: np.ndarray) -> np.ndarray:
    """Predict ordered 5-quantile array for a single test observation."""
    x_2d = x_row.reshape(1, -1)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="X does not have valid feature names", category=UserWarning)
        preds = np.array([float(m.predict(x_2d)[0]) for m in models], dtype=np.float64)
    preds = np.clip(preds, -0.35, 0.35)
    return enforce_quantile_monotonicity(preds)


def _to_bar_label(val: Any) -> str:
    if hasattr(val, "isoformat"):
        return str(val.isoformat())[:10]
    return str(val)[:10]


def run_walk_forward_forecast(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str = "1D",
    horizon: int = 5,
    macro_df: pd.DataFrame | None = None,
) -> WalkForwardForecastResult:
    """Execute zero-leakage Expanding-Origin Walk-Forward Forecasting across 5 models."""
    clean_df = normalize_ohlcv_unit_scale(df.copy())
    if "bar_time" in clean_df.columns:
        clean_df = clean_df.sort_values("bar_time").reset_index(drop=True)

    feat_mat, close, ret_1 = _build_causal_features(clean_df, macro_df=macro_df)
    n = len(close)
    h = max(1, int(horizon))
    if n < 60 + h:
        raise ValueError(f"Insufficient bars ({n}) for Walk-Forward forecast {symbol} ({timeframe}, H={h})")

    # Forward target y_cum[s] = ln(P[s+h] / P[s]); only defined & valid for s <= t - h at origin t!
    log_c = np.log(close)
    y_forward = np.zeros(n, dtype=np.float64)
    y_forward[: n - h] = log_c[h:] - log_c[: n - h]

    warmup = 22
    min_train = max(45, min(90, n // 2))
    first_origin = min(max(warmup + h + 25, min_train + h), n - 1 - h)
    total_eval_span = (n - 1 - h) - first_origin
    step = max(h, max(1, total_eval_span // 32)) if total_eval_span > 32 else 1

    origins = list(range(first_origin, n - h, step))
    if (n - 1) not in origins:
        origins.append(n - 1)

    # Store per-origin quantile forecasts for every model
    preds_by_model: dict[str, list[tuple[int, np.ndarray]]] = {mid: [] for mid in FORECAST_MODEL_IDS}
    cached_lgbm: list[LGBMRegressor] | None = None
    cached_arima_q: np.ndarray | None = None

    # ACI online state (Gibbs & Candes, NeurIPS 2021) for ENSEMBLE_QUANTILE
    aci_alpha_80 = 0.20
    aci_alpha_50 = 0.50
    resolved_ens_idx = 0
    conform_scores_ens: list[float] = []

    for step_counter, t in enumerate(origins):
        train_end_idx = t - h  # Strictly s <= t - h so s + h <= t is already observed!
        x_tr = feat_mat[warmup : train_end_idx + 1]
        y_tr = y_forward[warmup : train_end_idx + 1]
        is_final_origin = t == (n - 1)

        # 1. RW_BASELINE (Meese & Rogoff 1983)
        rw_sigma = float(np.std(ret_1[max(1, t - 59) : t + 1], ddof=1)) if t >= 10 else 0.015
        rw_q = enforce_quantile_monotonicity(max(rw_sigma * math.sqrt(float(h)), 1e-4) * NORMAL_Z_QUANTILES)
        preds_by_model["RW_BASELINE"].append((t, rw_q))

        # 2. ARIMA_TS (statsmodels at cadence or final origin, AR(2) OLS between refits)
        if cached_arima_q is None or (step_counter % 6 == 0) or is_final_origin:
            arima_q = _fit_predict_arima(ret_1[1 : t + 1], horizon=h, use_statsmodels=True)
            cached_arima_q = arima_q
        else:
            arima_q = _fit_predict_arima(ret_1[1 : t + 1], horizon=h, use_statsmodels=False)
        preds_by_model["ARIMA_TS"].append((t, arima_q))

        # 3. RIDGE_MACRO
        ridge_q = _fit_ridge_predict(x_tr, y_tr, feat_mat[t], alpha=12.0)
        preds_by_model["RIDGE_MACRO"].append((t, ridge_q))

        # 4. LGBM_QUANTILE (re-fit every 6 origins and at final origin)
        if cached_lgbm is None or (step_counter % 6 == 0) or is_final_origin:
            cached_lgbm = _fit_lgbm_models(x_tr, y_tr)
        lgbm_q = _predict_lgbm_quantiles(cached_lgbm, feat_mat[t])
        preds_by_model["LGBM_QUANTILE"].append((t, lgbm_q))

        # 5. ENSEMBLE_QUANTILE + Online ACI calibration using strictly resolved OOS residuals
        ens_list = preds_by_model["ENSEMBLE_QUANTILE"]
        while resolved_ens_idx < len(ens_list):
            prev_t, prev_q = ens_list[resolved_ens_idx]
            if prev_t + h > t:
                break
            y_obs = float(y_forward[prev_t])
            half_80_prev = max(0.5 * (prev_q[4] - prev_q[0]), 1e-4)
            conform_scores_ens.append(abs(y_obs - prev_q[2]) / half_80_prev)
            err_80 = 1.0 if (y_obs < prev_q[0] or y_obs > prev_q[4]) else 0.0
            err_50 = 1.0 if (y_obs < prev_q[1] or y_obs > prev_q[3]) else 0.0
            aci_alpha_80 = aci_update_alpha(aci_alpha_80, target_alpha=0.20, err_t=err_80, gamma=0.05)
            aci_alpha_50 = aci_update_alpha(aci_alpha_50, target_alpha=0.50, err_t=err_50, gamma=0.05)
            resolved_ens_idx += 1

        raw_ens = (arima_q + ridge_q + lgbm_q) / 3.0
        med_ens = float(raw_ens[2])
        raw_half_80 = max(0.5 * float(raw_ens[4] - raw_ens[0]), 1e-4)
        raw_half_50 = max(0.5 * float(raw_ens[3] - raw_ens[1]), 1e-4)

        if len(conform_scores_ens) >= 8:
            recent_scores = np.asarray(conform_scores_ens[-40:], dtype=np.float64)
            mult_80 = float(np.clip(np.quantile(recent_scores, 1.0 - aci_alpha_80), 0.65, 2.25))
            mult_50 = float(np.clip(np.quantile(recent_scores, 1.0 - aci_alpha_50), 0.50, 1.80))
        else:
            mult_80 = 1.0
            mult_50 = 1.0

        ens_q = enforce_quantile_monotonicity(
            np.array(
                [
                    med_ens - raw_half_80 * mult_80,
                    med_ens - raw_half_50 * mult_50,
                    med_ens,
                    med_ens + raw_half_50 * mult_50,
                    med_ens + raw_half_80 * mult_80,
                ],
                dtype=np.float64,
            )
        )
        preds_by_model["ENSEMBLE_QUANTILE"].append((t, ens_q))

    # Log-HAR-RV volatility estimate at the final origin (Corsi 2009; Brini 2026)
    expected_vol_ann, vol_regime = _compute_log_har_rv(clean_df, horizon=h, timeframe=timeframe)
    last_close = float(close[-1])
    last_bt_str = _to_bar_label(clean_df["bar_time"].iloc[-1]) if "bar_time" in clean_df.columns else str(n - 1)

    # Evaluate OOS errors across all resolved origins (t <= n - 1 - h)
    oos_sq_errs: dict[str, np.ndarray] = {}
    eval_indices_by_model: dict[str, list[tuple[int, float]]] = {}
    for mid in FORECAST_MODEL_IDS:
        oos_pairs = [(t, q) for t, q in preds_by_model[mid] if t + h < n]
        y_true = np.array([y_forward[t] for t, _ in oos_pairs], dtype=np.float64)
        q_mat = np.array([q for _, q in oos_pairs], dtype=np.float64)
        err = y_true - q_mat[:, 2]
        oos_sq_errs[mid] = err**2
        eval_indices_by_model[mid] = [(t + h, float(close[t] * math.exp(q[2]))) for t, q in oos_pairs]

    rw_sq = oos_sq_errs["RW_BASELINE"]
    rw_rmse_bps = float(np.sqrt(np.mean(rw_sq)) * 10_000.0) if len(rw_sq) > 0 else 0.0

    metrics_by_model: dict[str, ForecastModelMetric] = {}
    fan_chart_points: list[ForecastPathPoint] = []
    bar_times = clean_df["bar_time"].tolist() if "bar_time" in clean_df.columns else list(range(n))

    for mid in FORECAST_MODEL_IDS:
        oos_pairs = [(t, q) for t, q in preds_by_model[mid] if t + h < n]
        y_true = np.array([y_forward[t] for t, _ in oos_pairs], dtype=np.float64)
        q_mat = np.array([q for _, q in oos_pairs], dtype=np.float64)

        if len(y_true) > 0:
            err = y_true - q_mat[:, 2]
            rmse_bps = float(np.sqrt(np.mean(err**2)) * 10_000.0)
            mae_bps = float(np.mean(np.abs(err)) * 10_000.0)
            dir_acc = float(np.mean((y_true > 0.0) == (q_mat[:, 2] > 0.0)))
            pinball_bps = _pinball_loss_bps(y_true, q_mat)
            coverage_80 = float(np.mean((y_true >= q_mat[:, 0]) & (y_true <= q_mat[:, 4])))
        else:
            rmse_bps = 0.0
            mae_bps = 0.0
            dir_acc = 0.5
            pinball_bps = 0.0
            coverage_80 = 0.8

        if mid == "RW_BASELINE" or len(oos_sq_errs[mid]) < 10:
            dm_stat = 0.0
            dm_pval = 1.0
            beats_rw = False
        else:
            dm_res = compute_diebold_mariano_hac(-oos_sq_errs[mid], -rw_sq, horizon=h)
            dm_stat = float(dm_res.dm_stat)
            dm_pval = float(dm_res.p_value)
            beats_rw = bool(rmse_bps < rw_rmse_bps and dm_stat > 0.0 and dm_pval < 0.10)

        final_q = preds_by_model[mid][-1][1]
        pred_prices = enforce_quantile_monotonicity(last_close * np.exp(final_q))

        metrics_by_model[mid] = ForecastModelMetric(
            symbol=symbol,
            timeframe=timeframe,
            horizon=h,
            model_id=mid,
            model_name_vi=FORECAST_MODEL_SPECS[mid],
            n_oos_evals=len(y_true),
            rmse_bps=round(rmse_bps, 2),
            mae_bps=round(mae_bps, 2),
            directional_accuracy=round(dir_acc, 4),
            pinball_loss_bps=round(pinball_bps, 2),
            coverage_80=round(coverage_80, 4),
            dm_stat_vs_rw=round(dm_stat, 3),
            dm_pvalue_vs_rw=round(dm_pval, 4),
            beats_random_walk=beats_rw,
            last_close=round(last_close, 4),
            pred_return_median_bps=round(float(final_q[2] * 10_000.0), 2),
            pred_price_q10=round(float(pred_prices[0]), 4),
            pred_price_q25=round(float(pred_prices[1]), 4),
            pred_price_q50=round(float(pred_prices[2]), 4),
            pred_price_q75=round(float(pred_prices[3]), 4),
            pred_price_q90=round(float(pred_prices[4]), 4),
            expected_vol_annualized=round(expected_vol_ann, 4),
            vol_regime=vol_regime,
            last_bar_time=last_bt_str,
        )

        # Build Fan Chart Trajectory (trailing 60 bars + step 0 anchor + steps 1..h)
        oos_pred_map = {target_idx: pred_px for target_idx, pred_px in eval_indices_by_model[mid]}
        hist_start = max(0, n - 60)
        for idx in range(hist_start, n):
            step_idx = idx - (n - 1)  # -59 .. 0
            is_anchor = step_idx == 0
            fan_chart_points.append(
                ForecastPathPoint(
                    symbol=symbol,
                    timeframe=timeframe,
                    horizon=h,
                    model_id=mid,
                    step_index=step_idx,
                    bar_label=_to_bar_label(bar_times[idx]),
                    actual_close=round(float(close[idx]), 4),
                    oos_pred_close=round(oos_pred_map[idx], 4) if idx in oos_pred_map else None,
                    q10=round(last_close, 4) if is_anchor else None,
                    q25=round(last_close, 4) if is_anchor else None,
                    q50=round(last_close, 4) if is_anchor else None,
                    q75=round(last_close, 4) if is_anchor else None,
                    q90=round(last_close, 4) if is_anchor else None,
                )
            )

        # Future steps k = 1..h (linear drift interpolation + sqrt(k/h) spread scaling)
        med_ret = float(final_q[2])
        spread_offsets = final_q - med_ret
        for k in range(1, h + 1):
            frac = float(k) / float(h)
            step_q_ret = med_ret * frac + spread_offsets * math.sqrt(frac)
            step_prices = enforce_quantile_monotonicity(last_close * np.exp(step_q_ret))
            fan_chart_points.append(
                ForecastPathPoint(
                    symbol=symbol,
                    timeframe=timeframe,
                    horizon=h,
                    model_id=mid,
                    step_index=k,
                    bar_label=f"T+{k}",
                    actual_close=None,
                    oos_pred_close=None,
                    q10=round(float(step_prices[0]), 4),
                    q25=round(float(step_prices[1]), 4),
                    q50=round(float(step_prices[2]), 4),
                    q75=round(float(step_prices[3]), 4),
                    q90=round(float(step_prices[4]), 4),
                )
            )

    return WalkForwardForecastResult(
        symbol=symbol,
        timeframe=timeframe,
        horizon=h,
        metrics_by_model=metrics_by_model,
        fan_chart_points=fan_chart_points,
    )
