"""
tests/unit/test_event_study_analyzer.py
=========================================
Unit tests for the Econometric Event Study Analyzer & CMIS Validation Engine.

@spec: dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md

Verifies:
1. Continuous Media Impact Score (CMIS) clamping [-100, +100], topic weights, and decay.
2. OLS Market Model parameter estimation math (alpha, beta, R^2, sigma_eps).
3. Trading calendar geometry and timeline alignment around t0 (15:00 market close, holidays).
4. AR and CAR accumulation across [-2, +2], [-1, +1], and [0, +2] event windows.
5. Cross-sectional Early Warning Hypothesis t-test and p-value inference.
6. Lakehouse DuckDB `gold.news_event_study_results` view and Parquet schema integrity.
"""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from typing import List

import duckdb
import numpy as np
import pandas as pd
import pytest

from config.paths import DUCKDB_LAKEHOUSE_PATH, GOLD_FACTS_DIR
from src.layer3_gold_analytics.event_study_analyzer import (
    EventStudyAnalyzer,
    EventStudyResult,
    EarlyWarningHypothesisTestResult,
    MarketModelParameters,
    calculate_cmis,
)


class TestCmisCalculation:
    """Verifies continuous CMIS calculation and domain weighting rules."""

    def test_cmis_clamp_bounds(self):
        """CMIS must be strictly bounded in [-100.0, +100.0]."""
        assert calculate_cmis(sentiment_score=1.0, salience_score=1.0, topic_code="ASSET_QUALITY_NPL") <= 100.0
        assert calculate_cmis(sentiment_score=-1.0, salience_score=1.0, topic_code="ASSET_QUALITY_NPL") >= -100.0
        # Extreme values
        assert calculate_cmis(sentiment_score=5.0) == 100.0
        assert calculate_cmis(sentiment_score=-5.0) == -100.0

    def test_cmis_nan_and_none_safety(self):
        """CMIS handles None and NaN safely returning 0.0."""
        assert calculate_cmis(sentiment_score=None) == 0.0
        assert calculate_cmis(sentiment_score=float("nan")) == 0.0

    def test_topic_and_source_weights(self):
        """Top-tier topic (ASSET_QUALITY_NPL=1.0) and NHNN source (THOIBAONGANHANG=1.0) have highest score."""
        top_score = calculate_cmis(
            sentiment_score=-0.8,
            salience_score=1.0,
            topic_code="ASSET_QUALITY_NPL",
            source="THOIBAONGANHANG",
            tier="TIER_1_DIRECT",
            hours_elapsed=0.0,
        )
        lower_score = calculate_cmis(
            sentiment_score=-0.8,
            salience_score=1.0,
            topic_code="DIGITAL_BASEL",  # weight 0.75
            source="CAFEF",             # weight 0.85
            tier="TIER_1_DIRECT",
            hours_elapsed=0.0,
        )
        assert top_score < lower_score  # More negative because magnitude is larger
        assert abs(top_score) > abs(lower_score)

    def test_exponential_decay_over_time(self):
        """CMIS magnitude decays strictly as hours_elapsed increases."""
        score_t0 = calculate_cmis(sentiment_score=-0.9, hours_elapsed=0.0)
        score_t24 = calculate_cmis(sentiment_score=-0.9, hours_elapsed=24.0)
        score_t120 = calculate_cmis(sentiment_score=-0.9, hours_elapsed=120.0)
        assert abs(score_t0) > abs(score_t24) > abs(score_t120)


class TestOlsMarketModelMath:
    """Verifies econometric OLS estimation accuracy and edge cases."""

    def test_ols_parameter_estimation_accuracy(self):
        """Verifies alpha, beta, R^2 estimation matches known synthetic parameters."""
        np.random.seed(42)
        n = 100
        true_alpha = 0.0005
        true_beta = 1.20
        market_ret = np.random.normal(0.0002, 0.012, size=n)
        noise = np.random.normal(0.0, 0.004, size=n)
        stock_ret = true_alpha + true_beta * market_ret + noise

        params = EventStudyAnalyzer.estimate_ols_market_model(stock_ret, market_ret)
        assert pytest.approx(params.beta, abs=0.1) == true_beta
        assert pytest.approx(params.alpha, abs=0.002) == true_alpha
        assert params.r_squared > 0.80
        assert params.n_observations == 100
        assert params.sigma_epsilon > 0.0

    def test_ols_insufficient_observations_raises_value_error(self):
        """OLS raises ValueError when estimation observations < 30."""
        short_stock = np.array([0.01, 0.02, -0.01])
        short_mkt = np.array([0.005, 0.01, -0.005])
        with pytest.raises(ValueError, match="Insufficient observations"):
            EventStudyAnalyzer.estimate_ols_market_model(short_stock, short_mkt)

    def test_ols_zero_market_variance_fallback(self):
        """OLS gracefully falls back to beta=1.0, alpha=mean(y)-mean(x) when market variance is zero."""
        n = 50
        flat_mkt = np.full(n, 0.001)
        stock_ret = np.random.normal(0.002, 0.01, size=n)
        params = EventStudyAnalyzer.estimate_ols_market_model(stock_ret, flat_mkt)
        assert params.beta == 1.0
        assert params.r_squared == 0.0


class TestEventWindowGeometryAndCar:
    """Verifies timeline alignment around t0 and CAR window accumulation."""

    def test_align_timestamp_after_market_close(self):
        """News released after 15:00:00 shifts t0 to the next trading day."""
        calendar = [date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)]
        analyzer = EventStudyAnalyzer(trading_calendar=calendar)

        # Before 15:00 on Nov 2 -> t0 is Nov 2 (idx 0)
        idx_day = analyzer.align_timestamp_to_t0(datetime(2026, 11, 2, 10, 30), calendar)
        assert idx_day == 0

        # After 15:00 on Nov 2 -> t0 is Nov 3 (idx 1)
        idx_after = analyzer.align_timestamp_to_t0(datetime(2026, 11, 2, 16, 45), calendar)
        assert idx_after == 1

    def test_align_timestamp_weekend_and_holiday(self):
        """News released on a weekend shifts t0 to Monday."""
        calendar = [date(2026, 11, 6), date(2026, 11, 9)]  # Friday, Monday
        analyzer = EventStudyAnalyzer(trading_calendar=calendar)

        # Saturday Nov 7 -> t0 is Monday Nov 9 (idx 1)
        idx_sat = analyzer.align_timestamp_to_t0(datetime(2026, 11, 7, 14, 0), calendar)
        assert idx_sat == 1

    def test_car_window_accumulation(self):
        """CAR[-2, +2], CAR[-1, +1], and CAR[0, +2] sum up expected abnormal returns."""
        # Build 150 trading days
        t_dates = [date(2026, 1, 1) + pd.Timedelta(days=i) for i in range(150)]
        np.random.seed(123)
        mkt_ret = np.random.normal(0.0005, 0.01, size=150)
        # Beta=1.0, Alpha=0.0
        stock_ret = mkt_ret.copy()
        # Add negative shock on event days 130, 131, 132
        t0_idx = 130
        stock_ret[t0_idx] -= 0.02      # tau = 0: AR = -0.02
        stock_ret[t0_idx + 1] -= 0.03  # tau = 1: AR = -0.03
        stock_ret[t0_idx + 2] -= 0.01  # tau = 2: AR = -0.01

        analyzer = EventStudyAnalyzer(trading_calendar=t_dates)
        res = analyzer.analyze_event(
            symbol="VCB",
            article_id="art-test-01",
            published_time=datetime.combine(t_dates[t0_idx], time(10, 0)),
            trading_dates=t_dates,
            stock_returns=stock_ret,
            market_returns=mkt_ret,
            cmis_score=-75.0,
        )
        assert res is not None
        assert pytest.approx(res.ar_series[0], abs=0.005) == -0.02
        assert pytest.approx(res.ar_series[1], abs=0.005) == -0.03
        assert pytest.approx(res.ar_series[2], abs=0.005) == -0.01
        assert pytest.approx(res.car_0_plus2, abs=0.008) == -0.06
        assert res.t_stat < -2.0  # Statistically significant individual drop


class TestHypothesisTestingInference:
    """Verifies cross-sectional Early Warning Hypothesis test calculation."""

    def test_hypothesis_test_detects_significant_negative_impact(self):
        """Cross-sectional t-test correctly rejects H0 when severe negative news drives negative CAR."""
        np.random.seed(99)
        n = 30
        mock_results: List[EventStudyResult] = []
        dummy_params = MarketModelParameters(
            alpha=0.0, beta=1.0, r_squared=0.8, sigma_epsilon=0.01,
            n_observations=100, mean_market_return_est=0.0, market_var_est=0.0001
        )
        for i in range(n):
            # CAR[0, +2] centered at -2.5% (-0.025) with std 1.0%
            car = float(np.random.normal(-0.025, 0.010))
            mock_results.append(
                EventStudyResult(
                    symbol=f"BANK_{i}",
                    article_id=f"art_{i}",
                    published_time=datetime(2026, 6, 1),
                    trading_date_t0=date(2026, 6, 1),
                    cmis_score=-70.0,
                    sentiment_score=-0.8,
                    topic_code="ASSET_QUALITY_NPL",
                    source_domain="THOIBAONGANHANG",
                    model_params=dummy_params,
                    ar_series={0: car / 3, 1: car / 3, 2: car / 3},
                    car_minus2_plus2=car,
                    car_minus1_plus1=car,
                    car_0_plus2=car,
                    car_variance=0.0001,
                    t_stat=-3.5,
                )
            )

        test_res = EventStudyAnalyzer.test_early_warning_hypothesis(
            results=mock_results,
            cmis_threshold=-60.0,
            alpha_significance=0.01,
        )
        assert test_res.sample_size == 30
        assert test_res.mean_car_0_plus2 < -0.020
        assert test_res.t_statistic < -5.0
        assert test_res.p_value < 0.001
        assert test_res.is_statistically_significant is True
        assert test_res.h0_rejected is True

    def test_hypothesis_test_insufficient_sample(self):
        """Sample size N < 2 safely returns unrejected H0 with notice."""
        test_res = EventStudyAnalyzer.test_early_warning_hypothesis([], cmis_threshold=-60.0)
        assert test_res.sample_size == 0
        assert test_res.h0_rejected is False
        assert "Insufficient sample size" in test_res.conclusion

    def test_hypothesis_test_zero_variance_guard_and_canonical_mdm_topics(self):
        """Zero variance (std == 0) with N >= 2 safely returns t_statistic=0.0, p_value=1.0, and TOPIC_WEIGHTS_AND_DECAY covers all 6 MDM topics."""
        from src.layer3_gold_analytics.event_study_analyzer import TOPIC_WEIGHTS_AND_DECAY
        canonical_mdm_topics = [
            "ASSET_QUALITY_NPL",
            "SBV_MONETARY_POLICY",
            "GOVERNANCE_EXECUTIVE_LEGAL",
            "EARNINGS_CAPITAL_DIVIDEND",
            "CREDIT_DEPOSIT_RATES",
            "DIGITAL_RETAIL_ECOSYSTEM",
        ]
        for code in canonical_mdm_topics:
            assert code in TOPIC_WEIGHTS_AND_DECAY, f"Missing canonical MDM topic code in TOPIC_WEIGHTS_AND_DECAY: {code}"

        dummy_params = MarketModelParameters(
            alpha=0.0, beta=1.0, r_squared=0.8, sigma_epsilon=0.01,
            n_observations=100, mean_market_return_est=0.0, market_var_est=0.0001
        )
        identical_results = [
            EventStudyResult(
                symbol=f"BANK_{i}",
                article_id=f"art_zv_{i}",
                published_time=datetime(2026, 6, 1),
                trading_date_t0=date(2026, 6, 1),
                cmis_score=-75.0,
                sentiment_score=-0.9,
                topic_code="ASSET_QUALITY_NPL",
                source_domain="CAFEF",
                model_params=dummy_params,
                ar_series={0: -0.01, 1: 0.0, 2: 0.0},
                car_minus2_plus2=-0.01,
                car_minus1_plus1=-0.01,
                car_0_plus2=-0.01,
                car_variance=0.0001,
                t_stat=-1.0,
            )
            for i in range(5)
        ]
        test_res = EventStudyAnalyzer.test_early_warning_hypothesis(identical_results, cmis_threshold=-60.0)
        assert test_res.sample_size == 5
        assert test_res.t_statistic == 0.0
        assert test_res.p_value == 1.0
        assert test_res.h0_rejected is False


class TestLakehouseDuckDbEventStudyIntegrity:
    """Verifies that the DuckDB view and Parquet file generated by CLI 13 are valid."""

    def test_gold_news_event_study_results_view_and_parquet_exist(self):
        """Verifies gold.news_event_study_results table exists, has rows, and proper schema."""
        parquet_file = GOLD_FACTS_DIR / "gold_news_event_study_results.parquet"
        assert parquet_file.exists(), f"Parquet file {parquet_file} was not materialized."

        dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=True)
        try:
            cnt = dconn.execute("SELECT COUNT(*) FROM gold.news_event_study_results").fetchone()[0]
            assert cnt > 1000, f"Expected > 1,000 rows in gold.news_event_study_results, got {cnt}"

            # Check schema columns
            cols = [c[0] for c in dconn.execute("DESCRIBE gold.news_event_study_results").fetchall()]
            required_cols = [
                "symbol", "article_id", "trading_date_t0", "cmis_score",
                "alpha", "beta", "r_squared", "car_0_plus2", "car_minus2_plus2",
                "is_severe_negative", "t_stat"
            ]
            for col in required_cols:
                assert col in cols, f"Missing required column: {col}"

            # Check that there are no NaN in critical fields
            null_cnt = dconn.execute(
                """
                SELECT COUNT(*) FROM gold.news_event_study_results
                WHERE car_0_plus2 IS NULL OR cmis_score IS NULL OR beta IS NULL
                """
            ).fetchone()[0]
            assert null_cnt == 0, f"Found {null_cnt} nulls in critical event study fields"
        finally:
            dconn.close()
