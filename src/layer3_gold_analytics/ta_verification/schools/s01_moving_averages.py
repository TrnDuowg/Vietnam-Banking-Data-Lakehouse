"""School 01: Moving Averages (9 causal verification models)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd

from ..registry import ModelMetadata, S01_MA, BaseTechnicalModel, register_model
from ._primitives import crossover, dema, ema, hma, kama, safe_div, sma, tema, wma


def _ma_crossover_signal(
    close: pd.Series,
    fn: Callable[[pd.Series, int], pd.Series],
    fast: int,
    slow: int,
) -> pd.Series:
    return crossover(fn(close, fast), fn(close, slow))


@register_model
class SmaCrossModel(BaseTechnicalModel):
    """Simple Moving Average Dual Crossover."""

    metadata = ModelMetadata(
        model_id="MA_SMA_CROSS",
        school_id=S01_MA,
        name="SMA Golden / Death Cross",
        name_vi="Giao cắt SMA Nhanh / Chậm",
        category="trend",
        formula_summary="signal_t = +1 if SMA(fast)_t > SMA(slow)_t & SMA(fast)_{t-1} <= SMA(slow)_{t-1}",
        default_params={"fast": 20, "slow": 50},
        param_grid=(
            {"fast": 10, "slow": 30},
            {"fast": 20, "slow": 50},
            {"fast": 20, "slow": 100},
            {"fast": 50, "slow": 200},
        ),
        literature_ref="Murphy (1999) Ch. 9, pp. 195-210; Brock, Lakonishok & LeBaron (1992)",
        warmup_bars=55,
        description_vi="Phát hiện chuyển pha xu hướng trung-dài hạn khi đường SMA ngắn hạn cắt qua SMA dài hạn.",
        pitfalls_vi="Trễ pha lớn ở thị trường đi ngang (whipsaw), dễ ăn mòn lợi nhuận bởi phí giao dịch.",
        tags=("moving_average", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        return _ma_crossover_signal(df["close"], sma, int(params["fast"]), int(params["slow"]))


@register_model
class EmaCrossModel(BaseTechnicalModel):
    """Exponential Moving Average Dual Crossover."""

    metadata = ModelMetadata(
        model_id="MA_EMA_CROSS",
        school_id=S01_MA,
        name="EMA Dual Crossover",
        name_vi="Giao cắt EMA Nhanh / Chậm",
        category="trend",
        formula_summary="EMA_t = alpha * P_t + (1 - alpha) * EMA_{t-1}, alpha = 2/(n+1)",
        default_params={"fast": 12, "slow": 26},
        param_grid=(
            {"fast": 9, "slow": 21},
            {"fast": 12, "slow": 26},
            {"fast": 20, "slow": 50},
            {"fast": 50, "slow": 150},
        ),
        literature_ref="Murphy (1999) Ch. 9, pp. 201-208",
        warmup_bars=30,
        description_vi="Ưu tiên trọng số các phiên gần nhất giúp phản ứng sớm hơn SMA khi dòng tiền ngân hàng đảo chiều.",
        pitfalls_vi="Nhạy nhiễu ở cổ phiếu thanh khoản thấp sàn UPCOM/HNX.",
        tags=("moving_average", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        return _ma_crossover_signal(df["close"], ema, int(params["fast"]), int(params["slow"]))


@register_model
class WmaCrossModel(BaseTechnicalModel):
    """Linearly Weighted Moving Average Dual Crossover."""

    metadata = ModelMetadata(
        model_id="MA_WMA_CROSS",
        school_id=S01_MA,
        name="WMA Linearly Weighted Cross",
        name_vi="Giao cắt WMA Trọng số Tuyến tính",
        category="trend",
        formula_summary="WMA_n = sum_{i=1..n}(i * P_{t-n+i}) / (n*(n+1)/2)",
        default_params={"fast": 10, "slow": 30},
        param_grid=(
            {"fast": 10, "slow": 30},
            {"fast": 15, "slow": 45},
            {"fast": 20, "slow": 60},
        ),
        literature_ref="Murphy (1999) Ch. 9, pp. 198-200",
        warmup_bars=35,
        description_vi="Gán trọng số tăng tuyến tính cho phiên gần nhất trong cửa sổ trượt n phiên.",
        pitfalls_vi="Vẫn tạo tín hiệu giả trong biên độ hẹp hậu chia cổ tức.",
        tags=("moving_average", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        return _ma_crossover_signal(df["close"], wma, int(params["fast"]), int(params["slow"]))


@register_model
class DemaCrossModel(BaseTechnicalModel):
    """Double Exponential Moving Average Crossover."""

    metadata = ModelMetadata(
        model_id="MA_DEMA_CROSS",
        school_id=S01_MA,
        name="DEMA Zero-Lag Reduced Cross",
        name_vi="Giao cắt DEMA Giảm Trễ Kép",
        category="trend",
        formula_summary="DEMA(n) = 2*EMA(n) - EMA(EMA(n))",
        default_params={"fast": 12, "slow": 26},
        param_grid=(
            {"fast": 9, "slow": 21},
            {"fast": 12, "slow": 26},
            {"fast": 20, "slow": 50},
        ),
        literature_ref="Mulloy (1994); Murphy (1999) Ch. 9 Adaptive Moving Concepts",
        warmup_bars=40,
        description_vi="Khử trễ pha bậc nhất của EMA thông qua hiệu chuẩn hai tầng EWM nhân quả.",
        pitfalls_vi="Dễ overshoot vượt đỉnh giá thật sau một phiên tăng trần đột biến (+7%).",
        tags=("moving_average", "low_lag"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        return _ma_crossover_signal(df["close"], dema, int(params["fast"]), int(params["slow"]))


@register_model
class TemaCrossModel(BaseTechnicalModel):
    """Triple Exponential Moving Average Crossover."""

    metadata = ModelMetadata(
        model_id="MA_TEMA_CROSS",
        school_id=S01_MA,
        name="TEMA Triple Smoothed Cross",
        name_vi="Giao cắt TEMA Ba Tầng Giảm Trễ",
        category="trend",
        formula_summary="TEMA(n) = 3*EMA1 - 3*EMA2 + EMA3",
        default_params={"fast": 12, "slow": 26},
        param_grid=(
            {"fast": 10, "slow": 25},
            {"fast": 12, "slow": 26},
            {"fast": 18, "slow": 45},
        ),
        literature_ref="Mulloy (1994); Murphy (1999) Ch. 9",
        warmup_bars=45,
        description_vi="Giảm trễ ba tầng giúp bám sát sóng ngắn hạn nhưng đánh đổi bằng độ nhạy nhiễu cao hơn.",
        pitfalls_vi="Tần suất giao dịch dày đặc dễ bị chi phí 35 bps hai chiều bào mòn nếu không lọc chế độ ADX.",
        tags=("moving_average", "low_lag"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        return _ma_crossover_signal(df["close"], tema, int(params["fast"]), int(params["slow"]))


@register_model
class HmaTurnModel(BaseTechnicalModel):
    """Hull Moving Average Slope Reversal Model."""

    metadata = ModelMetadata(
        model_id="MA_HMA_TURN",
        school_id=S01_MA,
        name="Hull MA Inflection Turn",
        name_vi="Đảo Chiều Độ Dốc Hull MA (HMA)",
        category="trend",
        formula_summary="HMA(n) = WMA(2*WMA(n/2) - WMA(n), floor(sqrt(n))); +1 on slope > 0 flip",
        default_params={"period": 21},
        param_grid=(
            {"period": 14},
            {"period": 21},
            {"period": 34},
            {"period": 55},
        ),
        literature_ref="Hull (2005); Murphy (1999) Ch. 9 Weighted Trend Filters",
        warmup_bars=30,
        description_vi="Đo điểm uốn độ dốc của đường Hull MA mượt mà với độ trễ gần bằng không.",
        pitfalls_vi="Nhạy với gap mở cửa ATC/ATO; nên kiểm chứng dưới ngưỡng FDR.",
        tags=("moving_average", "slope"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        period = int(params["period"])
        line = hma(df["close"], period)
        diff = line.diff()
        prev_diff = diff.shift(1)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(diff > 0) & (prev_diff <= 0)] = 1
        sig[(diff < 0) & (prev_diff >= 0)] = -1
        return sig


@register_model
class KamaCrossModel(BaseTechnicalModel):
    """Kaufman Adaptive Moving Average Signal."""

    metadata = ModelMetadata(
        model_id="MA_KAMA_CROSS",
        school_id=S01_MA,
        name="Kaufman Adaptive MA Cross",
        name_vi="Giao cắt KAMA Thích Nghi Biến Động",
        category="trend",
        formula_summary="SC_t = (ER_t*(2/3 - 2/31) + 2/31)^2; Close crosses KAMA",
        default_params={"er_period": 10, "fast_n": 2, "slow_n": 30},
        param_grid=(
            {"er_period": 10, "fast_n": 2, "slow_n": 30},
            {"er_period": 14, "fast_n": 2, "slow_n": 30},
            {"er_period": 20, "fast_n": 2, "slow_n": 40},
        ),
        literature_ref="Kaufman (1995) Smarter Trading; Murphy (1999) Ch. 9, p. 221",
        warmup_bars=25,
        description_vi="Tự động đi ngang khi nhiễu cao (Efficiency Ratio thấp) và tăng tốc bám giá khi xu hướng rõ nét.",
        pitfalls_vi="Trong thị trường tích lũy biên hẹp dài ngày, các cú phá vỡ giả qua KAMA dễ kích hoạt tín hiệu nhiễu.",
        tags=("moving_average", "adaptive"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        line = kama(
            df["close"],
            er_period=int(params["er_period"]),
            fast_n=int(params["fast_n"]),
            slow_n=int(params["slow_n"]),
        )
        return crossover(df["close"], line)


@register_model
class VwmaCrossModel(BaseTechnicalModel):
    """Volume-Weighted Moving Average Crossover."""

    metadata = ModelMetadata(
        model_id="MA_VWMA_CROSS",
        school_id=S01_MA,
        name="VWMA Volume-Weighted Cross",
        name_vi="Giao cắt VWMA Trọng số Khối lượng",
        category="trend",
        formula_summary="VWMA(n) = SMA(Close * Volume, n) / SMA(Volume, n)",
        default_params={"fast": 10, "slow": 30},
        param_grid=(
            {"fast": 10, "slow": 30},
            {"fast": 14, "slow": 42},
            {"fast": 20, "slow": 50},
        ),
        literature_ref="Murphy (1999) Ch. 7 & Ch. 9 Volume-Confirmed Moving Averages",
        warmup_bars=35,
        description_vi="Trọng số hóa giá đóng cửa theo thanh khoản thực tế, lọc bỏ các phiên kéo giá thiếu dòng tiền.",
        pitfalls_vi="Khi gặp phiên giao dịch thỏa thuận đột biến khối lượng, đường VWMA có thể bị giật cục một kỳ.",
        tags=("moving_average", "volume"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        close = df["close"].astype("float64")
        vol = df["volume"].astype("float64").clip(lower=0.0)
        pv = close * vol

        def _vwma(w: int) -> pd.Series:
            num = sma(pv, w)
            den = sma(vol, w)
            fallback = sma(close, w)
            ratio = safe_div(num, den, fill=float("nan"))
            return ratio.fillna(fallback)

        return crossover(_vwma(int(params["fast"])), _vwma(int(params["slow"])))


@register_model
class GmmaRibbonModel(BaseTechnicalModel):
    """Guppy Multiple Moving Average (GMMA) Ribbon Expansion."""

    metadata = ModelMetadata(
        model_id="MA_GMMA_RIBBON",
        school_id=S01_MA,
        name="Guppy Multiple MA Ribbon",
        name_vi="Dải Băng Đa Đường GMMA (Traders vs Investors)",
        category="trend",
        formula_summary="+1 when min(Short EMAs 3..15) crosses above max(Long EMAs 30..60)",
        default_params={"short_max": 15, "long_min": 30},
        param_grid=(
            {"short_max": 15, "long_min": 30},
            {"short_max": 15, "long_min": 35},
        ),
        literature_ref="Guppy (2007); Murphy (1999) Ch. 9 Multiple Moving Averages",
        warmup_bars=65,
        description_vi="Đối chiếu sự đồng thuận giữa nhóm nhà giao dịch ngắn hạn (6 EMA) và dòng tiền đầu tư dài hạn (6 EMA).",
        pitfalls_vi="Số lượng tham số cố định 12 đường dễ trễ ở đầu sóng tăng hình chữ V.",
        tags=("moving_average", "ribbon"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        close = df["close"]
        short_periods = [3, 5, 8, 10, 12, int(params["short_max"])]
        long_periods = [int(params["long_min"]), 35, 40, 45, 50, 60]
        short_df = pd.concat([ema(close, p) for p in short_periods], axis=1)
        long_df = pd.concat([ema(close, p) for p in long_periods], axis=1)
        short_min = short_df.min(axis=1)
        short_max = short_df.max(axis=1)
        long_min = long_df.min(axis=1)
        long_max = long_df.max(axis=1)

        bull_aligned = short_min > long_max
        bear_aligned = short_max < long_min
        prev_bull = bull_aligned.shift(1, fill_value=False)
        prev_bear = bear_aligned.shift(1, fill_value=False)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bull_aligned & ~prev_bull] = 1
        sig[bear_aligned & ~prev_bear] = -1
        return sig
