"""Kiểm thử đơn vị công thức 4 chỉ số tài chính: Return, Volatility, VWAP, Bollinger Bands."""

import numpy as np
import pandas as pd
import pytest
from src.layer3_gold_analytics.technical_indicators import (
    compute_log_return,
    compute_rolling_volatility,
    compute_vwap,
    compute_bollinger_bands,
)


def test_log_return_inf_and_zero_protection():
    """Kiểm chứng không tạo ra +/-inf khi giá trước đó là 0 hoặc âm."""
    df = pd.DataFrame({"close": [10.0, 0.0, 15.0, -5.0, 20.0]})
    returns = compute_log_return(df)
    # Không được chứa inf hoặc -inf
    assert not np.isinf(returns.dropna()).any()
    # Giá trị đầu tiên luôn là NaN
    assert np.isnan(returns.iloc[0])


def test_rolling_volatility_short_history():
    """Kiểm chứng chuỗi lịch sử ngắn hơn window (20) trả về toàn bộ NaN một cách an toàn."""
    df = pd.DataFrame({"log_return": [0.01, -0.02, 0.03, 0.01, -0.01]})
    vol = compute_rolling_volatility(df, window=20, timeframe="1D")
    assert vol.isna().all()


def test_vwap_all_zero_volume():
    """Kiểm chứng khi toàn bộ volume bằng 0, VWAP fallback về giá close thay vì ném ZeroDivisionError."""
    df = pd.DataFrame({
        "high": [10.5, 11.0, 10.8],
        "low": [9.5, 10.0, 10.2],
        "close": [10.0, 10.5, 10.4],
        "volume": [0, 0, 0]
    })
    vwap = compute_vwap(df)
    assert not vwap.isna().any()
    assert (vwap == df["close"]).all()


def test_bollinger_bands_flat_price():
    """Kiểm chứng cổ phiếu đi ngang (std = 0) có Upper == Middle == Lower."""
    df = pd.DataFrame({"close": [50.0] * 30})
    bb = compute_bollinger_bands(df, window=20)
    assert "bb_upper" in bb.columns
    assert "bb_lower" in bb.columns
    assert "bb_middle" in bb.columns
    # Với 10 phiên sau khi đủ window 20
    tail = bb.dropna()
    assert len(tail) == 11
    assert (tail["bb_upper"] == 50.0).all()
    assert (tail["bb_lower"] == 50.0).all()
    assert (tail["bb_middle"] == 50.0).all()

