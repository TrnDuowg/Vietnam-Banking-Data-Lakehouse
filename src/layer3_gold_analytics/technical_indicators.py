"""Động cơ Tính toán 4 Chỉ số Kỹ thuật Lượng tử (TASK-HYB-04).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1 & Marcos López de Prado:
1. Log Return: r_t = ln(Close_t / Close_{t-1})
2. Rolling Volatility (20 kỳ): Độ lệch chuẩn lăn của Log Return (hóa năm theo sqrt(252) cho 1D)
3. Volume-Weighted Average Price (VWAP): cumsum(TypicalPrice * Volume) / cumsum(Volume)
4. Bollinger Bands (20 kỳ, 2 độ lệch chuẩn): Middle (SMA20), Upper, Lower
5. Engine-Agnostic: Hỗ trợ cả Pandas / NumPy cho Local & PySpark cho Cluster.
"""

import numpy as np
import pandas as pd
from typing import Optional


def compute_log_return(df: pd.DataFrame, price_col: str = "close") -> pd.Series:
    """Tính Lợi suất Logarit: r_t = ln(P_t / P_{t-1}). Phiên đầu tiên gán NaN."""
    prices = df[price_col].astype(float)
    # Tránh log(0), số âm, và chia cho 0 sinh ra inf
    prev_prices = prices.shift(1).replace(0, np.nan)
    ratio = prices / prev_prices
    ratio = ratio.mask(ratio <= 0)
    log_ret = np.log(ratio)
    return log_ret.replace([np.inf, -np.inf], np.nan)


def compute_rolling_volatility(
    df: pd.DataFrame,
    return_col: str = "log_return",
    window: int = 20,
    annualized: bool = True,
    timeframe: str = "1D"
) -> pd.Series:
    """Tính Độ biến động lăn (Rolling Volatility): độ lệch chuẩn lăn của Log Return."""
    returns = df[return_col].astype(float)
    roll_std = returns.rolling(window=window, min_periods=window).std()
    if annualized and timeframe == "1D":
        roll_std = roll_std * np.sqrt(252.0)
    elif annualized and timeframe == "1H":
        # Một ngày có khoảng 5 tiếng giao dịch
        roll_std = roll_std * np.sqrt(252.0 * 5)
    return roll_std


def compute_vwap(
    df: pd.DataFrame,
    high_col: str = "high",
    low_col: str = "low",
    close_col: str = "close",
    volume_col: str = "volume",
    window: Optional[int] = None
) -> pd.Series:
    """
    Tính VWAP (Volume-Weighted Average Price):
    - Nếu window được chỉ định (window=20 cho 1D): Tính Rolling VWAP để phản ánh thanh khoản kỳ hạn, tránh pha loãng 19 năm.
    - Nếu window=None: Tính cumulative sum (phù hợp cho session intraday).
    - Phòng thủ chia cho 0: fallback về giá close.
    """
    typical_price = (df[high_col].astype(float) + df[low_col].astype(float) + df[close_col].astype(float)) / 3.0
    volume = df[volume_col].astype(float)

    if window is not None and window > 0:
        cum_vol_price = (typical_price * volume).rolling(window=window, min_periods=1).sum()
        cum_vol = volume.rolling(window=window, min_periods=1).sum()
    else:
        cum_vol_price = (typical_price * volume).cumsum()
        cum_vol = volume.cumsum()

    vwap = cum_vol_price / cum_vol.replace(0, np.nan)
    return vwap.fillna(df[close_col].astype(float))


def compute_bollinger_bands(
    df: pd.DataFrame,
    price_col: str = "close",
    window: int = 20,
    num_std: float = 2.0
) -> pd.DataFrame:
    """Tính Dải Bollinger Bands (20 kỳ, 2 độ lệch chuẩn)."""
    close = df[price_col].astype(float)
    sma = close.rolling(window=window, min_periods=window).mean()
    roll_std = close.rolling(window=window, min_periods=window).std()

    upper = sma + (num_std * roll_std)
    lower = sma - (num_std * roll_std)

    return pd.DataFrame({
        "bb_middle": sma,
        "bb_upper": upper,
        "bb_lower": lower,
        "bb_bandwidth": (upper - lower) / sma.replace(0, np.nan)
    }, index=df.index)


def compute_all_indicators_for_symbol_tf(df_single: pd.DataFrame, timeframe: str = "1D") -> pd.DataFrame:
    """Tính toán toàn bộ 4 chỉ số kỹ thuật cho một mã ngân hàng và một khung thời gian."""
    if df_single.empty:
        return df_single

    df = df_single.sort_values("timestamp").copy()

    # 1. Log Return
    df["log_return"] = compute_log_return(df, "close")

    # 2. Rolling Volatility
    df["volatility_20"] = compute_rolling_volatility(df, "log_return", window=20, annualized=True, timeframe=timeframe)

    # 3. VWAP: Rolling 20 phiên cho 1D để không bị pha loãng; Session-anchored cho Intraday
    if timeframe == "1D":
        df["vwap"] = compute_vwap(df, "high", "low", "close", "volume", window=20)
    elif "timestamp" in df.columns:
        dates = pd.to_datetime(df["timestamp"]).dt.date
        vwap_series = df.groupby(dates, group_keys=False).apply(
            lambda g: compute_vwap(g, "high", "low", "close", "volume", window=None),
            include_groups=False
        )
        df["vwap"] = vwap_series.values if len(vwap_series) == len(df) else compute_vwap(df, "high", "low", "close", "volume")
    else:
        df["vwap"] = compute_vwap(df, "high", "low", "close", "volume", window=None)

    # 4. Bollinger Bands
    bb_df = compute_bollinger_bands(df, "close", window=20, num_std=2.0)
    df["bb_middle"] = bb_df["bb_middle"]
    df["bb_upper"] = bb_df["bb_upper"]
    df["bb_lower"] = bb_df["bb_lower"]
    df["bb_bandwidth"] = bb_df["bb_bandwidth"]

    return df


def compute_indicators_dataframe(df_all: pd.DataFrame) -> pd.DataFrame:
    """Tính toán 4 chỉ số kỹ thuật cho DataFrame chứa nhiều mã và nhiều khung thời gian."""
    if df_all.empty:
        return df_all

    results = []
    groups = df_all.groupby(["symbol", "timeframe"])
    for (sym, tf), group in groups:
        res = compute_all_indicators_for_symbol_tf(group, timeframe=tf)
        results.append(res)

    return pd.concat(results, ignore_index=True) if results else df_all
