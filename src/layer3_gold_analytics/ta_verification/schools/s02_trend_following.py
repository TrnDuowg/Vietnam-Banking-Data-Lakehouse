"""School 02: Trend Following Systems (8 causal verification models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S02_TREND, BaseTechnicalModel, register_model
from ._primitives import EPS, atr, crossover, ema, safe_div, true_range


def _macd_lines(close: pd.Series, fast: int, slow: int, signal_period: int) -> tuple[pd.Series, pd.Series]:
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = ema(macd_line, signal_period)
    return macd_line, signal_line


@register_model
class MacdSignalCrossModel(BaseTechnicalModel):
    """MACD Line vs Signal Line Crossover."""

    metadata = ModelMetadata(
        model_id="TREND_MACD_SIGNAL",
        school_id=S02_TREND,
        name="MACD / Signal Line Cross",
        name_vi="Giao cắt MACD & Đường Tín Hiệu",
        category="trend",
        formula_summary="MACD = EMA(12)-EMA(26); Signal = EMA(MACD,9); Cross(MACD, Signal)",
        default_params={"fast": 12, "slow": 26, "signal": 9},
        param_grid=(
            {"fast": 8, "slow": 17, "signal": 9},
            {"fast": 12, "slow": 26, "signal": 9},
            {"fast": 19, "slow": 39, "signal": 9},
        ),
        literature_ref="Appel (1979); Murphy (1999) Ch. 10, pp. 252-259",
        warmup_bars=35,
        description_vi="Kết hợp theo xu hướng và động lượng qua khoảng cách hội tụ/phân kỳ hai đường EMA.",
        pitfalls_vi="Thường cho tín hiệu muộn sau khi giá đã đi 30-40% sóng đẩy đầu tiên.",
        tags=("macd", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        macd_line, sig_line = _macd_lines(
            df["close"], int(params["fast"]), int(params["slow"]), int(params["signal"])
        )
        return crossover(macd_line, sig_line)


@register_model
class MacdZeroCrossModel(BaseTechnicalModel):
    """MACD Zero-Line Centerline Crossover."""

    metadata = ModelMetadata(
        model_id="TREND_MACD_ZERO",
        school_id=S02_TREND,
        name="MACD Zero-Line Cross",
        name_vi="MACD Cắt Trục Số 0",
        category="trend",
        formula_summary="Cross(EMA(fast) - EMA(slow), 0)",
        default_params={"fast": 12, "slow": 26, "signal": 9},
        param_grid=(
            {"fast": 12, "slow": 26, "signal": 9},
            {"fast": 15, "slow": 35, "signal": 9},
        ),
        literature_ref="Murphy (1999) Ch. 10, pp. 255-256",
        warmup_bars=35,
        description_vi="Xác nhận xu hướng chính đã đảo chiều khi động lượng trung bình vượt ngưỡng cân bằng 0.",
        pitfalls_vi="Cực kỳ trễ nếu dùng cho khung ngắn 5m/15m.",
        tags=("macd", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        macd_line, _ = _macd_lines(
            df["close"], int(params["fast"]), int(params["slow"]), int(params["signal"])
        )
        zero = pd.Series(0.0, index=df.index, dtype="float64")
        return crossover(macd_line, zero)


@register_model
class AdxDmiModel(BaseTechnicalModel):
    """Wilder ADX + Directional Movement (+DI / -DI) Crossover."""

    metadata = ModelMetadata(
        model_id="TREND_ADX_DMI",
        school_id=S02_TREND,
        name="Wilder ADX & DMI Cross",
        name_vi="Hệ thống ADX & +DI/-DI (Wilder)",
        category="trend",
        formula_summary="Cross(+DI, -DI) gated by ADX >= adx_min (Wilder 14-bar smoothing)",
        default_params={"period": 14, "adx_min": 20.0},
        param_grid=(
            {"period": 14, "adx_min": 18.0},
            {"period": 14, "adx_min": 20.0},
            {"period": 14, "adx_min": 25.0},
            {"period": 21, "adx_min": 20.0},
        ),
        literature_ref="Wilder (1978); Murphy (1999) Ch. 14, pp. 378-383",
        warmup_bars=30,
        description_vi="Chỉ phát tín hiệu giao cắt +DI/-DI khi cường độ xu hướng ADX vượt ngưỡng xác nhận.",
        pitfalls_vi="ADX phản ứng chậm sau các cú sốc đảo chiều chữ V của nhóm ngân hàng.",
        tags=("adx", "wilder", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        period = max(2, int(params["period"]))
        adx_min = float(params["adx_min"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        up_move = high.diff()
        down_move = -low.diff()
        plus_dm = pd.Series(
            np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
            index=df.index,
            dtype="float64",
        )
        minus_dm = pd.Series(
            np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
            index=df.index,
            dtype="float64",
        )
        tr_smooth = true_range(df).ewm(alpha=1.0 / period, adjust=False).mean()
        plus_di = 100.0 * safe_div(plus_dm.ewm(alpha=1.0 / period, adjust=False).mean(), tr_smooth)
        minus_di = 100.0 * safe_div(minus_dm.ewm(alpha=1.0 / period, adjust=False).mean(), tr_smooth)
        dx = 100.0 * safe_div((plus_di - minus_di).abs(), plus_di + minus_di)
        adx = dx.ewm(alpha=1.0 / period, adjust=False).mean()

        cross = crossover(plus_di, minus_di)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(cross == 1) & (adx >= adx_min)] = 1
        sig[(cross == -1) & (adx >= adx_min)] = -1
        return sig


@register_model
class ParabolicSarModel(BaseTechnicalModel):
    """Wilder Parabolic Stop-and-Reverse (PSAR)."""

    metadata = ModelMetadata(
        model_id="TREND_PSAR",
        school_id=S02_TREND,
        name="Parabolic SAR Reversal",
        name_vi="Đảo chiều Parabolic SAR (Wilder)",
        category="trend",
        formula_summary="SAR_{t+1} = SAR_t + AF * (EP - SAR_t); flip signals +1 / -1",
        default_params={"af_start": 0.02, "af_step": 0.02, "af_max": 0.20},
        param_grid=(
            {"af_start": 0.01, "af_step": 0.01, "af_max": 0.15},
            {"af_start": 0.02, "af_step": 0.02, "af_max": 0.20},
            {"af_start": 0.02, "af_step": 0.03, "af_max": 0.25},
        ),
        literature_ref="Wilder (1978); Murphy (1999) Ch. 14, pp. 383-388",
        warmup_bars=10,
        description_vi="Thuật toán trailing stop gia tốc theo thời gian giúp khóa lợi nhuận trong sóng tăng dài.",
        pitfalls_vi="Thua lỗ liên hoàn trong thị trường đi ngang biên rộng (sideway chop).",
        tags=("psar", "wilder", "trailing_stop"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        high = df["high"].to_numpy(dtype=np.float64)
        low = df["low"].to_numpy(dtype=np.float64)
        n = len(high)
        sig = np.zeros(n, dtype=np.int8)
        if n < 3:
            return pd.Series(sig, index=df.index, dtype="int8")

        af_start = float(params["af_start"])
        af_step = float(params["af_step"])
        af_max = float(params["af_max"])

        uptrend = bool(df["close"].iloc[1] >= df["close"].iloc[0])
        sar = float(low[0] if uptrend else high[0])
        ep = float(high[1] if uptrend else low[1])
        af = af_start

        for i in range(2, n):
            prev_sar = sar
            cand_sar = prev_sar + af * (ep - prev_sar)
            if uptrend:
                cand_sar = min(cand_sar, low[i - 1], low[i - 2])
                if low[i] < cand_sar:
                    uptrend = False
                    sar = ep
                    ep = low[i]
                    af = af_start
                    sig[i] = -1
                else:
                    sar = cand_sar
                    if high[i] > ep:
                        ep = high[i]
                        af = min(af + af_step, af_max)
            else:
                cand_sar = max(cand_sar, high[i - 1], high[i - 2])
                if high[i] > cand_sar:
                    uptrend = True
                    sar = ep
                    ep = high[i]
                    af = af_start
                    sig[i] = 1
                else:
                    sar = cand_sar
                    if low[i] < ep:
                        ep = low[i]
                        af = min(af + af_step, af_max)
        return pd.Series(sig, index=df.index, dtype="int8")


@register_model
class SupertrendModel(BaseTechnicalModel):
    """ATR-based Supertrend Trend Flip Model."""

    metadata = ModelMetadata(
        model_id="TREND_SUPERTREND",
        school_id=S02_TREND,
        name="Supertrend ATR Flip",
        name_vi="Đảo Pha Supertrend theo ATR",
        category="trend",
        formula_summary="Upper/Lower = HL2 +- mult*ATR(n); trailing ratchet flip",
        default_params={"atr_period": 10, "multiplier": 3.0},
        param_grid=(
            {"atr_period": 10, "multiplier": 2.0},
            {"atr_period": 10, "multiplier": 3.0},
            {"atr_period": 14, "multiplier": 3.0},
            {"atr_period": 14, "multiplier": 3.5},
        ),
        literature_ref="Seban Supertrend; Murphy (1999) Ch. 14 ATR Volatility Stops",
        warmup_bars=20,
        description_vi="Dịch chuyển ngưỡng dừng lỗ thích nghi theo biến động ATR để phát hiện bứt phá xu hướng.",
        pitfalls_vi="Multiplier nhỏ (<=2.0) thường bị quét dừng lỗ tại vùng nhiễu trần/sàn HOSE.",
        tags=("supertrend", "atr", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        period = int(params["atr_period"])
        mult = float(params["multiplier"])
        high = df["high"].to_numpy(dtype=np.float64)
        low = df["low"].to_numpy(dtype=np.float64)
        close = df["close"].to_numpy(dtype=np.float64)
        atr_vals = atr(df, period).to_numpy(dtype=np.float64)
        hl2 = 0.5 * (high + low)
        basic_upper = hl2 + mult * atr_vals
        basic_lower = hl2 - mult * atr_vals

        n = len(close)
        final_upper = basic_upper.copy()
        final_lower = basic_lower.copy()
        direction = np.ones(n, dtype=np.int8)
        sig = np.zeros(n, dtype=np.int8)

        for i in range(1, n):
            if np.isfinite(final_upper[i - 1]):
                final_upper[i] = (
                    basic_upper[i]
                    if (basic_upper[i] < final_upper[i - 1] or close[i - 1] > final_upper[i - 1])
                    else final_upper[i - 1]
                )
            if np.isfinite(final_lower[i - 1]):
                final_lower[i] = (
                    basic_lower[i]
                    if (basic_lower[i] > final_lower[i - 1] or close[i - 1] < final_lower[i - 1])
                    else final_lower[i - 1]
                )
            if direction[i - 1] == 1:
                if close[i] < final_lower[i]:
                    direction[i] = -1
                    sig[i] = -1
                else:
                    direction[i] = 1
            else:
                if close[i] > final_upper[i]:
                    direction[i] = 1
                    sig[i] = 1
                else:
                    direction[i] = -1
        return pd.Series(sig, index=df.index, dtype="int8")


@register_model
class IchimokuTkModel(BaseTechnicalModel):
    """Causal Ichimoku Kinko Hyo Tenkan/Kijun + Cloud Breakout."""

    metadata = ModelMetadata(
        model_id="TREND_ICHIMOKU_TK",
        school_id=S02_TREND,
        name="Ichimoku TK Cross & Causal Kumo",
        name_vi="Ichimoku Tenkan/Kijun & Đám Mây Kumo (Nhân Quả)",
        category="trend",
        formula_summary="Tenkan(9) crosses Kijun(26) confirmed above Senkou A/B lagged +26 bars",
        default_params={"tenkan": 9, "kijun": 26, "senkou_b": 52, "shift": 26},
        param_grid=(
            {"tenkan": 9, "kijun": 26, "senkou_b": 52, "shift": 26},
            {"tenkan": 7, "kijun": 22, "senkou_b": 44, "shift": 22},
        ),
        literature_ref="Hosoda (1969); Murphy (1999) Ch. 12 & Cloud Symmetry Principles",
        warmup_bars=80,
        description_vi="Giao cắt Tenkan/Kijun chỉ kích hoạt mua khi giá đóng cửa vượt trên Mây Kumo quá khứ (shift +26 nhân quả).",
        pitfalls_vi="Cần tối thiểu 78-80 phiên lịch sử; mọi cài đặt shift tương lai (-26) bị cấm để tránh lookahead.",
        tags=("ichimoku", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        t_p = int(params["tenkan"])
        k_p = int(params["kijun"])
        b_p = int(params["senkou_b"])
        shift_p = int(params["shift"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        close = df["close"].astype("float64")

        tenkan = 0.5 * (high.rolling(t_p, min_periods=t_p).max() + low.rolling(t_p, min_periods=t_p).min())
        kijun = 0.5 * (high.rolling(k_p, min_periods=k_p).max() + low.rolling(k_p, min_periods=k_p).min())
        # Strictly causal: Cloud visible at bar t was computed at t - shift_p
        span_a_at_t = (0.5 * (tenkan + kijun)).shift(shift_p)
        span_b_at_t = (
            0.5 * (high.rolling(b_p, min_periods=b_p).max() + low.rolling(b_p, min_periods=b_p).min())
        ).shift(shift_p)
        cloud_top = pd.concat([span_a_at_t, span_b_at_t], axis=1).max(axis=1)
        cloud_bot = pd.concat([span_a_at_t, span_b_at_t], axis=1).min(axis=1)

        tk_cross = crossover(tenkan, kijun)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(tk_cross == 1) & (close > cloud_top)] = 1
        sig[(tk_cross == -1) & (close < cloud_bot)] = -1
        return sig


@register_model
class AroonModel(BaseTechnicalModel):
    """Tushar Chande Aroon Oscillator / Cross."""

    metadata = ModelMetadata(
        model_id="TREND_AROON",
        school_id=S02_TREND,
        name="Aroon Up / Down Cross",
        name_vi="Chỉ báo Aroon Up / Down (Chande)",
        category="trend",
        formula_summary="AroonUp = 100*(n - bars_since_high)/n; Cross(Up, Down)",
        default_params={"period": 25},
        param_grid=({"period": 14}, {"period": 25}, {"period": 35}),
        literature_ref="Chande (1995); Murphy (1999) Ch. 10 & Ch. 14",
        warmup_bars=26,
        description_vi="Đo khoảng cách thời gian từ đỉnh/đáy gần nhất nhằm nhận diện xu hướng mới khởi phát.",
        pitfalls_vi="Chỉ báo nhảy bậc rời rạc khi đỉnh cũ rời khỏi cửa sổ trượt.",
        tags=("aroon", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = max(5, int(params["period"]))
        high = df["high"].to_numpy(dtype=np.float64)
        low = df["low"].to_numpy(dtype=np.float64)
        aroon_up = pd.Series(np.nan, index=df.index, dtype="float64")
        aroon_down = pd.Series(np.nan, index=df.index, dtype="float64")
        if len(high) >= n:
            h_win = np.lib.stride_tricks.sliding_window_view(high, n)
            l_win = np.lib.stride_tricks.sliding_window_view(low, n)
            scale = 100.0 / float(n - 1)
            aroon_up.iloc[n - 1 :] = np.argmax(h_win, axis=1) * scale
            aroon_down.iloc[n - 1 :] = np.argmin(l_win, axis=1) * scale
        cross = crossover(aroon_up, aroon_down)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(cross == 1) & (aroon_up >= 70.0)] = 1
        sig[(cross == -1) & (aroon_down >= 70.0)] = -1
        return sig


@register_model
class VortexModel(BaseTechnicalModel):
    """Vortex Indicator (+VI / -VI)."""

    metadata = ModelMetadata(
        model_id="TREND_VORTEX",
        school_id=S02_TREND,
        name="Vortex Indicator Cross",
        name_vi="Giao cắt Chỉ báo Xoáy Vortex (+VI/-VI)",
        category="trend",
        formula_summary="VM+ = |High_t - Low_{t-1}|; +VI = sum(VM+,n)/sum(TR,n)",
        default_params={"period": 14},
        param_grid=({"period": 14}, {"period": 21}, {"period": 28}),
        literature_ref="Botes & Siepman (2010); Wilder Directional Movement Family",
        warmup_bars=18,
        description_vi="Đo độ rộng chuyển động có hướng giữa đỉnh/đáy liên tiếp chuẩn hóa theo tổng True Range.",
        pitfalls_vi="Nhạy với gap mở phiên ở cổ phiếu thanh khoản mỏng.",
        tags=("vortex", "trend"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = max(3, int(params["period"]))
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        vm_plus = (high - low.shift(1)).abs()
        vm_minus = (low - high.shift(1)).abs()
        tr_sum = true_range(df).rolling(n, min_periods=n).sum()
        vi_plus = safe_div(vm_plus.rolling(n, min_periods=n).sum(), tr_sum)
        vi_minus = safe_div(vm_minus.rolling(n, min_periods=n).sum(), tr_sum)
        return crossover(vi_plus, vi_minus)
