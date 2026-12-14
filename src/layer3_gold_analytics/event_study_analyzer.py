"""
src/layer3_gold_analytics/event_study_analyzer.py
==================================================
Econometric Event Study Analyzer & Continuous Media Sentiment (CMIS) Validation Engine.

@spec: dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md

Academic Foundation:
- Eugene Fama, Lawrence Fisher, Michael Jensen, Richard Roll (1969)
  "The Adjustment of Stock Prices to New Information", International Economic Review.
- A. Craig MacKinlay (1997)
  "Event Studies in Economics and Finance", Journal of Economic Literature.
- Marcos López de Prado (2018)
  "Advances in Financial Machine Learning", Wiley.
- SPEC-BA-014 (SPEC_14 v5.0.0, Section 3.5: Event Study CAR Framework & CMIS).

Geometry & Formulations:
1. Continuous Media Impact Score (CMIS):
   CMIS(a, e, t) = Clamp[-100, +100]( 100 * S_polarity(a) * R_tier(a, e) * w_topic(a) * w_source(a) * exp(-lambda * dt_hours) )
2. Market Model (OLS):
   R_{i,t} = alpha_i + beta_i * R_{m,t} + epsilon_{i,t},   t in [-120, -21]
3. Abnormal Return (AR):
   AR_{i,tau} = R_{i,tau} - (alpha_hat_i + beta_hat_i * R_{m,tau}),   tau in [-2, +2]
4. Cumulative Abnormal Return (CAR):
   CAR_i(t1, t2) = sum_{tau=t1}^{t2} AR_{i,tau}
5. Early Warning Hypothesis Testing:
   H0: E[CAR(0, +2)] = 0  vs  H1: E[CAR(0, +2)] < 0 (for events with CMIS < -60.0).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACTS_DIR,
    MDM_TRADING_CALENDAR_PARQUET,
)

# ==============================================================================
# 1. PARAMETERS & TOPIC/SOURCE WEIGHTS (SPEC_14 Section 3.5.A)
# ==============================================================================

# Topic weights (w_topic) and Half-life decay constants
TOPIC_WEIGHTS_AND_DECAY: Dict[str, Tuple[float, float]] = {
    # (weight, half_life_hours)
    "ASSET_QUALITY_NPL": (1.00, 120.0),  # T_1/2 = 5 days, lambda = ln(2)/120 = 0.00578
    "MACRO_MONETARY": (0.95, 96.0),     # T_1/2 = 4 days, lambda = ln(2)/96 = 0.00722
    "GOVERNANCE_MA": (0.90, 168.0),     # T_1/2 = 7 days, lambda = ln(2)/168 = 0.00413
    "CREDIT_GROWTH": (0.85, 72.0),      # T_1/2 = 3 days, lambda = ln(2)/72 = 0.00963
    "EARNINGS_DIVIDEND": (0.80, 72.0),  # T_1/2 = 3 days, lambda = ln(2)/72 = 0.00963
    "DIGITAL_BASEL": (0.75, 48.0),      # T_1/2 = 2 days, lambda = ln(2)/48 = 0.01444
    # Canonical MDM Banking News Topics (mdm.banking_news_topics)
    "SBV_MONETARY_POLICY": (0.80, 72.0),
    "GOVERNANCE_EXECUTIVE_LEGAL": (0.80, 72.0),
    "EARNINGS_CAPITAL_DIVIDEND": (0.80, 72.0),
    "CREDIT_DEPOSIT_RATES": (0.80, 72.0),
    "DIGITAL_RETAIL_ECOSYSTEM": (0.80, 72.0),
}
DEFAULT_TOPIC_CONFIG: Tuple[float, float] = (0.80, 72.0)

# Source credibility weights (w_source)
SOURCE_CREDIBILITY_WEIGHTS: Dict[str, float] = {
    "THOIBAONGANHANG": 1.00,
    "VNECONOMY": 0.90,
    "BAODAUTU": 0.90,
    "VIETSTOCK": 0.90,
    "CAFEF": 0.85,
    "VIETNAMBIZ": 0.85,
}
DEFAULT_SOURCE_WEIGHT: float = 0.85

# Signal tier multipliers (R_tier)
SIGNAL_TIER_MULTIPLIERS: Dict[str, float] = {
    "TIER_1_DIRECT": 1.00,
    "TIER_2_PEER": 0.50,
    "TIER_3_MACRO": 0.35,
}
DEFAULT_TIER_MULTIPLIER: float = 1.00

# Event Study Window Geometry
ESTIMATION_WINDOW_START = -120
ESTIMATION_WINDOW_END = -21
BUFFER_WINDOW_START = -20
BUFFER_WINDOW_END = -3
EVENT_WINDOW_START = -2
EVENT_WINDOW_END = 2
MIN_ESTIMATION_OBSERVATIONS = 30


# ==============================================================================
# 2. CONTINUOUS MEDIA IMPACT SCORE (CMIS) CALCULATION
# ==============================================================================

def calculate_cmis(
    sentiment_score: float,
    salience_score: float = 1.0,
    topic_code: str = "GENERAL",
    source: str = "GENERAL",
    tier: str = "TIER_1_DIRECT",
    hours_elapsed: float = 0.0,
) -> float:
    """Calculate Continuous Media Impact Score (CMIS) in [-100.0, +100.0].

    CMIS(a, e, t) = Clamp_{-100}^{+100}(
        100 * S_polarity(a) * R_tier(a, e) * w_topic(a) * w_source(a) * exp(-lambda * dt_hours)
    )
    """
    if sentiment_score is None or math.isnan(sentiment_score):
        return 0.0

    # 1. Topic weight and exponential decay
    clean_topic = (topic_code or "").strip().upper()
    w_topic, half_life = TOPIC_WEIGHTS_AND_DECAY.get(clean_topic, DEFAULT_TOPIC_CONFIG)
    decay_lambda = math.log(2.0) / half_life if half_life > 0 else 0.0
    decay_factor = math.exp(-decay_lambda * max(0.0, hours_elapsed))

    # 2. Source credibility
    clean_source = (source or "").strip().upper()
    w_source = SOURCE_CREDIBILITY_WEIGHTS.get(clean_source, DEFAULT_SOURCE_WEIGHT)

    # 3. Entity salience & tier
    clean_tier = (tier or "").strip().upper()
    tier_mult = SIGNAL_TIER_MULTIPLIERS.get(clean_tier, DEFAULT_TIER_MULTIPLIER)
    salience = max(0.0, min(1.0, salience_score if salience_score is not None else 1.0))
    r_tier = salience * tier_mult

    # 4. Continuous score & clamp [-100.0, +100.0]
    raw_score = 100.0 * sentiment_score * r_tier * w_topic * w_source * decay_factor
    clamped = max(-100.0, min(100.0, raw_score))
    return round(clamped, 2)


# ==============================================================================
# 3. DATA STRUCTURES FOR EVENT STUDY
# ==============================================================================

@dataclass
class MarketModelParameters:
    """Estimated parameters for the OLS Market Model over [-120, -21]."""
    alpha: float
    beta: float
    r_squared: float
    sigma_epsilon: float
    n_observations: int
    mean_market_return_est: float
    market_var_est: float


@dataclass
class EventStudyResult:
    """Result of an individual event study window."""
    symbol: str
    article_id: str
    published_time: datetime
    trading_date_t0: date
    cmis_score: float
    sentiment_score: float
    topic_code: str
    source_domain: str
    model_params: MarketModelParameters
    ar_series: Dict[int, float]  # mapping tau in [-2, +2] -> AR
    car_minus2_plus2: float      # CAR[-2, +2]
    car_minus1_plus1: float      # CAR[-1, +1]
    car_0_plus2: float           # CAR[0, +2]
    car_variance: float
    t_stat: float


@dataclass
class EarlyWarningHypothesisTestResult:
    """Statistical outcome of the Early Warning Hypothesis Test."""
    cmis_threshold: float
    sample_size: int
    mean_car_0_plus2: float
    mean_car_minus1_plus1: float
    mean_car_minus2_plus2: float
    std_car_0_plus2: float
    se_car_0_plus2: float
    t_statistic: float
    p_value: float
    is_statistically_significant: bool
    h0_rejected: bool
    confidence_level: float
    conclusion: str


# ==============================================================================
# 4. OLS MARKET MODEL & CAR COMPUTATION ENGINE
# ==============================================================================

class EventStudyAnalyzer:
    """Econometric Event Study Analyzer implementation based on MacKinlay (1997)."""

    def __init__(
        self,
        trading_calendar: Optional[Sequence[date]] = None,
        estimation_start: int = ESTIMATION_WINDOW_START,
        estimation_end: int = ESTIMATION_WINDOW_END,
        min_est_obs: int = MIN_ESTIMATION_OBSERVATIONS,
    ):
        self.estimation_start = estimation_start
        self.estimation_end = estimation_end
        self.min_est_obs = min_est_obs
        self.trading_calendar: List[date] = sorted(list(trading_calendar)) if trading_calendar else []

    @staticmethod
    def estimate_ols_market_model(
        stock_returns: np.ndarray,
        market_returns: np.ndarray,
    ) -> MarketModelParameters:
        """Estimate OLS Market Model: R_{i,t} = alpha_i + beta_i * R_{m,t} + epsilon_{i,t}.

        Args:
            stock_returns: 1D array of bank log returns over estimation window.
            market_returns: 1D array of market benchmark log returns over estimation window.
        """
        n = len(stock_returns)
        if n < MIN_ESTIMATION_OBSERVATIONS:
            raise ValueError(
                f"Insufficient observations for OLS estimation: {n} < {MIN_ESTIMATION_OBSERVATIONS}"
            )

        mean_y = float(np.mean(stock_returns))
        mean_x = float(np.mean(market_returns))
        var_x = float(np.var(market_returns, ddof=1))

        if var_x < 1e-12:
            # Degenerate benchmark return variance
            beta = 1.0
            alpha = mean_y - mean_x
            residuals = stock_returns - (alpha + beta * market_returns)
            sigma_eps = float(np.std(residuals, ddof=1)) if n > 1 else 0.0
            r_sq = 0.0
        else:
            cov_xy = float(np.cov(stock_returns, market_returns, ddof=1)[0, 1])
            beta = cov_xy / var_x
            alpha = mean_y - beta * mean_x
            residuals = stock_returns - (alpha + beta * market_returns)
            ss_res = float(np.sum(residuals ** 2))
            ss_tot = float(np.sum((stock_returns - mean_y) ** 2))
            sigma_sq_eps = ss_res / max(1, n - 2)
            sigma_eps = math.sqrt(max(0.0, sigma_sq_eps))
            r_sq = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-12 else 0.0

        return MarketModelParameters(
            alpha=round(alpha, 6),
            beta=round(beta, 6),
            r_squared=round(max(0.0, min(1.0, r_sq)), 4),
            sigma_epsilon=round(sigma_eps, 6),
            n_observations=n,
            mean_market_return_est=round(mean_x, 6),
            market_var_est=round(var_x, 8),
        )

    def align_timestamp_to_t0(
        self,
        event_time: datetime,
        trading_dates: Sequence[date],
    ) -> Optional[int]:
        """Align an event timestamp to index in trading calendar (t0).

        Rules:
        - If news occurs after 15:00:00 (market close in Vietnam), t0 is the next trading day.
        - If news occurs on weekend/holiday, t0 is the next available trading day.
        """
        evt_date = event_time.date()
        is_after_market_close = event_time.time() >= time(15, 0, 0)

        t_dates = list(trading_dates)
        if not t_dates:
            return None

        # Determine effective date
        if is_after_market_close:
            # Find strictly next trading day > evt_date
            candidates = [idx for idx, d in enumerate(t_dates) if d > evt_date]
            return candidates[0] if candidates else None
        else:
            # Find trading day >= evt_date
            candidates = [idx for idx, d in enumerate(t_dates) if d >= evt_date]
            return candidates[0] if candidates else None

    def analyze_event(
        self,
        symbol: str,
        article_id: str,
        published_time: datetime,
        trading_dates: Sequence[date],
        stock_returns: np.ndarray,
        market_returns: np.ndarray,
        cmis_score: float,
        sentiment_score: float = 0.0,
        topic_code: str = "GENERAL",
        source_domain: str = "GENERAL",
    ) -> Optional[EventStudyResult]:
        """Compute AR and CAR series for a single event around t0."""
        t_dates = list(trading_dates)
        t0_idx = self.align_timestamp_to_t0(published_time, t_dates)
        if t0_idx is None:
            return None

        # Check boundary for estimation window [-120, -21] and event window [-2, +2]
        est_start_idx = t0_idx + self.estimation_start
        est_end_idx = t0_idx + self.estimation_end
        event_start_idx = t0_idx + EVENT_WINDOW_START
        event_end_idx = t0_idx + EVENT_WINDOW_END

        if est_start_idx < 0 or event_end_idx >= len(t_dates):
            # Out of bounds for full estimation or event horizon
            return None

        # Slice estimation window returns (inclusive of end)
        est_stock = stock_returns[est_start_idx : est_end_idx + 1]
        est_market = market_returns[est_start_idx : est_end_idx + 1]

        if len(est_stock) < self.min_est_obs:
            return None

        # 1. OLS Market Model Estimation
        try:
            params = self.estimate_ols_market_model(est_stock, est_market)
        except ValueError:
            return None

        # 2. Event Window Abnormal Returns [-2, +2]
        ar_dict: Dict[int, float] = {}
        for tau in range(EVENT_WINDOW_START, EVENT_WINDOW_END + 1):
            curr_idx = t0_idx + tau
            r_i = stock_returns[curr_idx]
            r_m = market_returns[curr_idx]
            expected_r = params.alpha + params.beta * r_m
            ar = float(r_i - expected_r)
            ar_dict[tau] = round(ar, 6)

        # 3. Cumulative Abnormal Returns (CAR)
        car_m2_p2 = sum(ar_dict[tau] for tau in range(-2, 3))
        car_m1_p1 = sum(ar_dict[tau] for tau in range(-1, 2))
        car_0_p2 = sum(ar_dict[tau] for tau in range(0, 3))

        # 4. CAR Variance Calculation (MacKinlay 1997, Eq. 11)
        # Var(CAR_i(L)) = L * sigma^2_eps + L^2 * Var(alpha_hat + beta_hat * R_m_event)
        # Using exact formulation with estimation variance adjustment
        l_event = 3  # for [0, +2]
        m_est = params.n_observations
        mean_rm_event = float(np.mean([market_returns[t0_idx + tau] for tau in range(0, 3)]))
        diff_rm = mean_rm_event - params.mean_market_return_est
        ss_market = params.market_var_est * (m_est - 1) if params.market_var_est > 0 else 1.0

        var_adjustment = 1.0 + (1.0 / m_est) + ((diff_rm ** 2) / max(1e-12, ss_market))
        car_variance = l_event * (params.sigma_epsilon ** 2) * var_adjustment
        car_std = math.sqrt(max(1e-12, car_variance))
        t_stat = car_0_p2 / car_std if car_std > 0 else 0.0

        return EventStudyResult(
            symbol=symbol,
            article_id=article_id,
            published_time=published_time,
            trading_date_t0=t_dates[t0_idx],
            cmis_score=round(cmis_score, 2),
            sentiment_score=round(sentiment_score, 4),
            topic_code=topic_code,
            source_domain=source_domain,
            model_params=params,
            ar_series=ar_dict,
            car_minus2_plus2=round(car_m2_p2, 6),
            car_minus1_plus1=round(car_m1_p1, 6),
            car_0_plus2=round(car_0_p2, 6),
            car_variance=round(car_variance, 8),
            t_stat=round(t_stat, 4),
        )

    @staticmethod
    def test_early_warning_hypothesis(
        results: Sequence[EventStudyResult],
        cmis_threshold: float = -60.0,
        alpha_significance: float = 0.01,
    ) -> EarlyWarningHypothesisTestResult:
        """Perform cross-sectional t-test to evaluate Early Warning Hypothesis on severe negative news.

        H0: E[CAR(0, +2)] = 0
        H1: E[CAR(0, +2)] < 0 (Negative abnormal return following severe negative disclosure)
        """
        filtered = [r for r in results if r.cmis_score <= cmis_threshold]
        n = len(filtered)
        if n < 2:
            return EarlyWarningHypothesisTestResult(
                cmis_threshold=cmis_threshold,
                sample_size=n,
                mean_car_0_plus2=0.0,
                mean_car_minus1_plus1=0.0,
                mean_car_minus2_plus2=0.0,
                std_car_0_plus2=0.0,
                se_car_0_plus2=0.0,
                t_statistic=0.0,
                p_value=1.0,
                is_statistically_significant=False,
                h0_rejected=False,
                confidence_level=1.0 - alpha_significance,
                conclusion=f"Insufficient sample size (N = {n} < 2) for statistical inference.",
            )

        car_0_2_vals = np.array([r.car_0_plus2 for r in filtered])
        car_m1_p1_vals = np.array([r.car_minus1_plus1 for r in filtered])
        car_m2_p2_vals = np.array([r.car_minus2_plus2 for r in filtered])

        mean_car_0_2 = float(np.mean(car_0_2_vals))
        mean_car_m1_p1 = float(np.mean(car_m1_p1_vals))
        mean_car_m2_p2 = float(np.mean(car_m2_p2_vals))

        std_car_0_2 = float(np.std(car_0_2_vals, ddof=1))
        if std_car_0_2 <= 1e-12:
            return EarlyWarningHypothesisTestResult(
                cmis_threshold=cmis_threshold,
                sample_size=n,
                mean_car_0_plus2=round(mean_car_0_2, 6),
                mean_car_minus1_plus1=round(mean_car_m1_p1, 6),
                mean_car_minus2_plus2=round(mean_car_m2_p2, 6),
                std_car_0_plus2=round(std_car_0_2, 6),
                se_car_0_plus2=0.0,
                t_statistic=0.0,
                p_value=1.0,
                is_statistically_significant=False,
                h0_rejected=False,
                confidence_level=1.0 - alpha_significance,
                conclusion="Zero cross-sectional variance in CAR[0, +2]; cannot reject H0.",
            )
        se = std_car_0_2 / math.sqrt(n)
        t_stat = mean_car_0_2 / se

        # One-tailed t-test for H1: mean < 0
        df = n - 1
        p_val = float(stats.t.cdf(t_stat, df=df))
        is_sig = (p_val < alpha_significance) and (mean_car_0_2 < 0.0)
        h0_rejected = is_sig

        conclusion = (
            f"H0 REJECTED at p={p_val:.4e} < {alpha_significance}: "
            f"Severe negative news (CMIS <= {cmis_threshold}) produces statistically significant "
            f"negative price impact (mean CAR[0, +2] = {mean_car_0_2 * 100:.2f}%, t = {t_stat:.2f}, N = {n})."
            if h0_rejected
            else (
                f"H0 NOT REJECTED (p={p_val:.4e} >= {alpha_significance} or CAR >= 0): "
                f"Insufficient statistical evidence that CMIS <= {cmis_threshold} drives abnormal negative returns."
            )
        )

        return EarlyWarningHypothesisTestResult(
            cmis_threshold=cmis_threshold,
            sample_size=n,
            mean_car_0_plus2=round(mean_car_0_2, 6),
            mean_car_minus1_plus1=round(mean_car_m1_p1, 6),
            mean_car_minus2_plus2=round(mean_car_m2_p2, 6),
            std_car_0_plus2=round(std_car_0_2, 6),
            se_car_0_plus2=round(se, 6),
            t_statistic=round(t_stat, 4),
            p_value=round(p_val, 6),
            is_statistically_significant=is_sig,
            h0_rejected=h0_rejected,
            confidence_level=1.0 - alpha_significance,
            conclusion=conclusion,
        )


# ==============================================================================
# 5. LAKEHOUSE DUCKDB PIPELINE INTEGRATOR
# ==============================================================================

class LakehouseEventStudyEngine:
    """Connects DuckDB analytical tables to execute full event study analysis."""

    def __init__(self, duckdb_path: Optional[str] = None):
        self.duckdb_path = duckdb_path or str(DUCKDB_LAKEHOUSE_PATH)

    def load_market_data(
        self, dconn: duckdb.DuckDBPyConnection
    ) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """Load daily bars for all banks and construct Banking Industry Equal-Weighted Index."""
        bars_df = dconn.execute(
            """
            SELECT
                symbol,
                date_id,
                close_vnd
            FROM gold.fact_market_bars
            WHERE timeframe = '1D'
              AND close_vnd IS NOT NULL
              AND close_vnd > 0
            ORDER BY symbol, date_id ASC
            """
        ).fetchdf()

        bars_df["date_id"] = pd.to_datetime(bars_df["date_id"]).dt.date
        bars_df["log_return"] = bars_df.groupby("symbol")["close_vnd"].apply(
            lambda s: np.log(s / s.shift(1))
        ).reset_index(level=0, drop=True)

        # Equal-weighted Banking Index return R_{m,t}
        market_index = (
            bars_df.groupby("date_id")["log_return"]
            .mean()
            .reset_index()
            .rename(columns={"log_return": "market_return"})
            .sort_values("date_id")
        )
        return bars_df, market_index

    def run_full_lakehouse_event_study(
        self,
        cmis_threshold: float = -60.0,
    ) -> Tuple[List[EventStudyResult], EarlyWarningHypothesisTestResult]:
        """Execute event study across all gold.fact_news_signals in DuckDB."""
        dconn = duckdb.connect(self.duckdb_path, read_only=True)
        try:
            bars_df, market_index = self.load_market_data(dconn)
            trading_dates = market_index["date_id"].tolist()
            market_ret_arr = market_index["market_return"].fillna(0.0).to_numpy()

            # Map date to index
            date_to_idx = {d: idx for idx, d in enumerate(trading_dates)}

            # Load news signals
            news_df = dconn.execute(
                """
                SELECT
                    article_id,
                    symbol,
                    banking_topic_code,
                    title,
                    published_time,
                    date_id,
                    salience_score,
                    sentiment_score,
                    source_domain
                FROM gold.fact_news_signals
                WHERE symbol IS NOT NULL
                  AND sentiment_score IS NOT NULL
                ORDER BY published_time ASC
                """
            ).fetchdf()
        finally:
            dconn.close()

        analyzer = EventStudyAnalyzer(trading_calendar=trading_dates)
        results: List[EventStudyResult] = []

        # Pre-process per-bank returns aligned to trading calendar
        bank_return_series: Dict[str, np.ndarray] = {}
        for sym, grp in bars_df.groupby("symbol"):
            s_map = dict(zip(grp["date_id"], grp["log_return"].fillna(0.0)))
            arr = np.array([s_map.get(d, 0.0) for d in trading_dates])
            bank_return_series[sym] = arr

        for _, row in news_df.iterrows():
            sym = str(row["symbol"]).strip()
            if sym not in bank_return_series:
                continue

            art_id = str(row["article_id"])
            pub_time = pd.to_datetime(row["published_time"]).to_pydatetime()
            topic = str(row["banking_topic_code"] or "GENERAL")
            source = str(row["source_domain"] or "GENERAL")
            salience = float(row["salience_score"]) if pd.notnull(row["salience_score"]) else 1.0
            sentiment = float(row["sentiment_score"])

            cmis = calculate_cmis(
                sentiment_score=sentiment,
                salience_score=salience,
                topic_code=topic,
                source=source,
                tier="TIER_1_DIRECT",
                hours_elapsed=0.0,
            )

            res = analyzer.analyze_event(
                symbol=sym,
                article_id=art_id,
                published_time=pub_time,
                trading_dates=trading_dates,
                stock_returns=bank_return_series[sym],
                market_returns=market_ret_arr,
                cmis_score=cmis,
                sentiment_score=sentiment,
                topic_code=topic,
                source_domain=source,
            )
            if res is not None:
                results.append(res)

        test_result = analyzer.test_early_warning_hypothesis(
            results=results,
            cmis_threshold=cmis_threshold,
            alpha_significance=0.01,
        )
        return results, test_result
