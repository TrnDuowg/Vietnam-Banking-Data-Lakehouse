"""Kiểm thử Động cơ 4 Chỉ số Kỹ thuật Lượng tử (TASK-HYB-04).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1:
1. Log Return: r_t = ln(P_t / P_{t-1}), phiên đầu gán NaN.
2. Rolling Volatility (20 kỳ): độ lệch chuẩn lăn mẫu N-1, hóa năm sqrt(252) cho 1D, 19 phiên đầu gán NaN.
3. VWAP: cumsum(TypicalPrice * Volume) / cumsum(Volume), phòng thủ chia 0 khi Volume = 0.
4. Bollinger Bands (20 kỳ, 2 độ lệch chuẩn): Middle, Upper, Lower, Bandwidth.
"""

import pytest
import numpy as np
import pandas as pd

from src.layer3_gold_analytics.technical_indicators import (
    compute_log_return,
    compute_rolling_volatility,
    compute_vwap,
    compute_bollinger_bands,
    compute_all_indicators_for_symbol_tf,
    compute_indicators_dataframe,
)


def test_compute_log_return():
    """Kiểm thử công thức Log Return và xử lý giá trị biên NaN."""
    df = pd.DataFrame({"close": [100.0, 105.0, 102.0]})
    returns = compute_log_return(df, "close")
    
    assert np.isnan(returns.iloc[0])
    assert pytest.approx(returns.iloc[1], rel=1e-6) == np.log(105.0 / 100.0)
    assert pytest.approx(returns.iloc[2], rel=1e-6) == np.log(102.0 / 105.0)


def test_compute_rolling_volatility_annualized():
    """Kiểm thử độ biến động lăn 20 kỳ hóa năm (annualized) và 19 phiên đầu là NaN."""
    # Tạo chuỗi 25 phiên
    np.random.seed(42)
    daily_returns = np.random.normal(0.001, 0.02, 25)
    df = pd.DataFrame({"log_return": daily_returns})
    
    vol = compute_rolling_volatility(df, "log_return", window=20, annualized=True, timeframe="1D")
    
    # 19 phiên đầu tiên phải là NaN
    assert vol.iloc[:19].isna().all()
    # Từ phiên thứ 20 (index 19) trở đi có giá trị
    assert not np.isnan(vol.iloc[19])
    
    # Kiểm tra so với numpy/pandas std chuẩn
    expected_std = pd.Series(daily_returns[:20]).std() * np.sqrt(252.0)
    assert pytest.approx(vol.iloc[19], rel=1e-5) == expected_std


def test_compute_vwap_zero_volume_defense():
    """Kiểm thử VWAP xử lý an toàn khi volume = 0, không bị ZeroDivisionError."""
    df = pd.DataFrame({
        "high": [10.5, 11.0, 11.5],
        "low": [9.5, 10.0, 10.5],
        "close": [10.0, 10.5, 11.0],
        "volume": [0.0, 0.0, 1000.0]
    })
    
    vwap = compute_vwap(df)
    
    # 2 phiên đầu volume = 0 -> fallback close price
    assert pytest.approx(vwap.iloc[0], rel=1e-5) == 10.0
    assert pytest.approx(vwap.iloc[1], rel=1e-5) == 10.5
    
    # Phiên thứ 3: typical_price = (11.5 + 10.5 + 11.0) / 3 = 11.0
    assert pytest.approx(vwap.iloc[2], rel=1e-5) == 11.0


def test_compute_bollinger_bands():
    """Kiểm thử dải Bollinger Bands (20 kỳ, 2 độ lệch chuẩn)."""
    prices = [float(i) for i in range(1, 26)]
    df = pd.DataFrame({"close": prices})
    
    bb = compute_bollinger_bands(df, window=20, num_std=2.0)
    
    assert bb["bb_middle"].iloc[:19].isna().all()
    
    # Phiên 20: trung bình từ 1 đến 20 = 10.5
    expected_sma = np.mean(prices[:20])
    expected_std = pd.Series(prices[:20]).std()
    
    assert pytest.approx(bb["bb_middle"].iloc[19], rel=1e-5) == expected_sma
    assert pytest.approx(bb["bb_upper"].iloc[19], rel=1e-5) == expected_sma + 2.0 * expected_std
    assert pytest.approx(bb["bb_lower"].iloc[19], rel=1e-5) == expected_sma - 2.0 * expected_std
    assert pytest.approx(bb["bb_bandwidth"].iloc[19], rel=1e-5) == (4.0 * expected_std) / expected_sma


def test_compute_indicators_dataframe_multi_symbol():
    """Kiểm thử tính toán đầy đủ cho nhiều mã ngân hàng và nhiều timeframe."""
    dates = pd.date_range("2024-01-01", periods=25, freq="D")
    df_vcb = pd.DataFrame({
        "symbol": "VCB",
        "timeframe": "1D",
        "timestamp": dates,
        "high": np.linspace(80, 90, 25),
        "low": np.linspace(78, 88, 25),
        "close": np.linspace(79, 89, 25),
        "volume": [10000.0] * 25
    })
    df_bid = pd.DataFrame({
        "symbol": "BID",
        "timeframe": "1D",
        "timestamp": dates,
        "high": np.linspace(40, 50, 25),
        "low": np.linspace(38, 48, 25),
        "close": np.linspace(39, 49, 25),
        "volume": [20000.0] * 25
    })
    df_all = pd.concat([df_vcb, df_bid], ignore_index=True)
    
    res = compute_indicators_dataframe(df_all)
    
    assert len(res) == 50
    assert "log_return" in res.columns
    assert "volatility_20" in res.columns
    assert "vwap" in res.columns
    assert "bb_upper" in res.columns
    assert "bb_middle" in res.columns
    assert "bb_lower" in res.columns
    assert "bb_bandwidth" in res.columns


def test_compute_vwap_rolling_window_resets_volume_weight():
    """Kiểm tra Rolling VWAP (window=20) chỉ tính trong 20 phiên gần nhất, không bị loãng bởi lịch sử cũ."""
    # 20 phiên đầu: giá 100, volume 1,000,000
    p1 = [100.0] * 20
    v1 = [1_000_000.0] * 20
    # 5 phiên tiếp theo: giá 200, volume 1,000,000
    p2 = [200.0] * 5
    v2 = [1_000_000.0] * 5

    df = pd.DataFrame({
        "high": p1 + p2,
        "low": p1 + p2,
        "close": p1 + p2,
        "volume": v1 + v2
    })

    # Rolling window = 5: Tại phiên thứ 25, 5 phiên gần nhất đều là giá 200 -> VWAP phải là đúng 200.0
    vwap_roll = compute_vwap(df, window=5)
    assert pytest.approx(vwap_roll.iloc[-1], rel=1e-5) == 200.0

    # Nếu dùng expanding không window: 20 phiên giá 100 + 5 phiên giá 200 -> VWAP bị kéo lùi về (20*100 + 5*200)/25 = 120.0
    vwap_cum = compute_vwap(df, window=None)
    assert pytest.approx(vwap_cum.iloc[-1], rel=1e-5) == 120.0
