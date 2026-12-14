"""School 04: Volatility & Channel Envelope Models (6 causal verification models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S04_VOLATILITY, BaseTechnicalModel, register_model
from ._primitives import EPS, atr, crossover, ema, safe_div, sma


@register_model
class BollingerMeanReversionModel(BaseTechnicalModel):
    """Bollinger Band Outer Re-Entry Mean Reversion."""

    metadata = ModelMetadata(
        model_id="VOL_BB_MEAN_REVERSION",
        school_id=S04_VOLATILITY,
        name="Bollinger Bands Mean Reversion",
        name_vi="Đảo Chiều Dải Bollinger (Mean Reversion)",
        category="mean_reversion",
        formula_summary="+1 when Close re-enters above Lower Band (SMA(20) - 2*Std)",
        default_params={"window": 20, "num_std": 2.0},
        param_grid=(
            {"window": 20, "num_std": 2.0},
            {"window": 20, "num_std": 2.5},
            {"window": 14, "num_std": 2.0},
        ),
        literature_ref="Bollinger (2002); Murphy (1999) Ch. 9, pp. 209-212",
        warmup_bars=25,
        description_vi="Mua khi giá xuyên thủng biên dưới và đóng cửa quay trở lại bên trong dải biến động +/-2 sigma.",
        pitfalls_vi="Thất bại khi cổ phiếu 'đi dọc dải băng' (walking the band) trong xu hướng giảm mạnh.",
        tags=("bollinger", "volatility", "mean_reversion"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["window"])
        k = float(params["num_std"])
        close = df["close"].astype("float64")
        mid = sma(close, w)
        std = close.rolling(w, min_periods=w).std(ddof=0)
        upper = mid + k * std
        lower = mid - k * std
        prev_c = close.shift(1)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[((close > lower) & (prev_c <= lower.shift(1))).fillna(False)] = 1
        sig[((close < upper) & (prev_c >= upper.shift(1))).fillna(False)] = -1
        return sig


@register_model
class BollingerSqueezeBreakoutModel(BaseTechnicalModel):
    """Bollinger Squeeze Volatility Compression Breakout."""

    metadata = ModelMetadata(
        model_id="VOL_BB_SQUEEZE_BREAKOUT",
        school_id=S04_VOLATILITY,
        name="Bollinger Bandwidth Squeeze Breakout",
        name_vi="Bứt Phá Nén Biến Động Bollinger Squeeze",
        category="volatility",
        formula_summary="BBW = 4*Std/Mid <= rolling_quantile(0.25) followed by Upper/Lower Band break",
        default_params={"window": 20, "num_std": 2.0, "lookback": 60, "quantile": 0.25},
        param_grid=(
            {"window": 20, "num_std": 2.0, "lookback": 60, "quantile": 0.20},
            {"window": 20, "num_std": 2.0, "lookback": 60, "quantile": 0.25},
            {"window": 20, "num_std": 2.0, "lookback": 90, "quantile": 0.30},
        ),
        literature_ref="Bollinger (2002) Bollinger on Bollinger Bands",
        warmup_bars=65,
        description_vi="Tìm giai đoạn dải băng thắt nút cổ chai (biến động nén cực thấp) rồi đón điểm nổ xu hướng mới.",
        pitfalls_vi="Dễ dính phá vỡ giả (head-fake) ngay sau ngày đáo hạn phái sinh hoặc công bố KQKD.",
        tags=("bollinger", "squeeze", "breakout"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["window"])
        k = float(params["num_std"])
        lb = int(params["lookback"])
        q = float(params["quantile"])
        close = df["close"].astype("float64")
        mid = sma(close, w)
        std = close.rolling(w, min_periods=w).std(ddof=0)
        upper = mid + k * std
        lower = mid - k * std
        bbw = safe_div(upper - lower, mid, fill=0.0)
        bbw_q = bbw.rolling(lb, min_periods=lb).quantile(q)
        recent_squeeze = (bbw <= bbw_q).shift(1).rolling(5, min_periods=1).max().fillna(0.0) > 0.0
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[recent_squeeze & (close > upper)] = 1
        sig[recent_squeeze & (close < lower)] = -1
        return sig


@register_model
class KeltnerBreakoutModel(BaseTechnicalModel):
    """Chester Keltner EMA + ATR Channel Breakout."""

    metadata = ModelMetadata(
        model_id="VOL_KELTNER_BREAKOUT",
        school_id=S04_VOLATILITY,
        name="Keltner Channel ATR Breakout",
        name_vi="Bứt Phá Kênh Keltner (EMA + ATR)",
        category="volatility",
        formula_summary="Upper/Lower = EMA(20) +- mult * ATR(10); Close breakout cross",
        default_params={"ema_period": 20, "atr_period": 10, "multiplier": 2.0},
        param_grid=(
            {"ema_period": 20, "atr_period": 10, "multiplier": 1.5},
            {"ema_period": 20, "atr_period": 10, "multiplier": 2.0},
            {"ema_period": 20, "atr_period": 14, "multiplier": 2.5},
        ),
        literature_ref="Keltner (1960); Raschke EMA-ATR Adaptation; Murphy (1999)",
        warmup_bars=25,
        description_vi="Kênh biến động mượt hơn Bollinger nhờ dùng ATR thay cho độ lệch chuẩn, ít bị gai bởi ngoại lai.",
        pitfalls_vi="Breakout sau giai đoạn đi ngang kéo dài đôi khi kích hoạt muộn hơn giá trần HOSE.",
        tags=("keltner", "atr", "breakout"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        close = df["close"].astype("float64")
        mid = ema(close, int(params["ema_period"]))
        band = float(params["multiplier"]) * atr(df, int(params["atr_period"]))
        upper = mid + band
        lower = mid - band
        prev_c = close.shift(1)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[((close > upper) & (prev_c <= upper.shift(1))).fillna(False)] = 1
        sig[((close < lower) & (prev_c >= lower.shift(1))).fillna(False)] = -1
        return sig


@register_model
class DonchianTurtleModel(BaseTechnicalModel):
    """Richard Dennis Turtle 20-Day Donchian Channel Breakout."""

    metadata = ModelMetadata(
        model_id="VOL_DONCHIAN_TURTLE",
        school_id=S04_VOLATILITY,
        name="Donchian Turtle Channel Breakout",
        name_vi="Phá Vỡ Kênh Donchian (Quy Tắc Con Rùa)",
        category="volatility",
        formula_summary="+1 if Close_t > max(High_{t-n..t-1}); -1 if Close_t < min(Low_{t-n..t-1})",
        default_params={"entry_period": 20},
        param_grid=({"entry_period": 10}, {"entry_period": 20}, {"entry_period": 40}, {"entry_period": 55}),
        literature_ref="Faith (2003) Original Turtle Trading Rules; Murphy (1999) Ch. 9",
        warmup_bars=25,
        description_vi="Phá đỉnh n phiên trước đó để bắt đầu sóng xu hướng lớn, bất chấp điểm hòa vốn hay tâm lý sợ cao.",
        pitfalls_vi="Tỷ lệ thắng thường thấp (35-42%), phụ thuộc phân phối lệch phải (right-tail winners).",
        tags=("donchian", "turtle", "breakout"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = int(params["entry_period"])
        close = df["close"].astype("float64")
        prior_hh = df["high"].astype("float64").shift(1).rolling(n, min_periods=n).max()
        prior_ll = df["low"].astype("float64").shift(1).rolling(n, min_periods=n).min()
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(close > prior_hh).fillna(False)] = 1
        sig[(close < prior_ll).fillna(False)] = -1
        return sig


@register_model
class ChandelierExitModel(BaseTechnicalModel):
    """Chuck LeBeau Chandelier Trailing Stop Reversal."""

    metadata = ModelMetadata(
        model_id="VOL_ATR_CHANDELIER",
        school_id=S04_VOLATILITY,
        name="Chandelier Exit ATR Regime",
        name_vi="Thoát Lệnh & Đảo Pha Chandelier (ATR)",
        category="volatility",
        formula_summary="LongStop = max(High,n) - k*ATR; ShortStop = min(Low,n) + k*ATR",
        default_params={"period": 22, "multiplier": 3.0},
        param_grid=(
            {"period": 14, "multiplier": 2.5},
            {"period": 22, "multiplier": 3.0},
            {"period": 22, "multiplier": 3.5},
        ),
        literature_ref="LeBeau & Lucas (1992); Elder Come Into My Trading Room",
        warmup_bars=26,
        description_vi="Treo điểm cắt lỗ từ đỉnh cao nhất n phiên lùi xuống k lần ATR nhằm bám xu hướng dài.",
        pitfalls_vi="Gặp rủi ro nhảy gap giảm sàn (-7%) xuyên qua mức dừng lỗ lý thuyết.",
        tags=("chandelier", "atr", "trailing_stop"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = int(params["period"])
        k = float(params["multiplier"])
        close = df["close"].astype("float64")
        atr_val = atr(df, n)
        long_stop = df["high"].astype("float64").rolling(n, min_periods=n).max() - k * atr_val
        short_stop = df["low"].astype("float64").rolling(n, min_periods=n).min() + k * atr_val
        bull_cross = crossover(close, short_stop)
        bear_cross = crossover(close, long_stop)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bull_cross == 1] = 1
        sig[bear_cross == -1] = -1
        return sig


@register_model
class GarmanKlassVolatilityModel(BaseTechnicalModel):
    """Garman-Klass OHLC Volatility Compression -> Directional Surge."""

    metadata = ModelMetadata(
        model_id="VOL_GARMAN_KLASS_REGIME",
        school_id=S04_VOLATILITY,
        name="Garman-Klass Vol Compression Breakout",
        name_vi="Nén Biến Động Garman-Klass OHLC",
        category="volatility",
        formula_summary="sigma_GK^2 = 0.5*(ln(H/L))^2 - (2*ln(2)-1)*(ln(C/O))^2; compression -> return impulse",
        default_params={"window": 20, "lookback": 60, "ret_z": 1.25},
        param_grid=(
            {"window": 14, "lookback": 60, "ret_z": 1.0},
            {"window": 20, "lookback": 60, "ret_z": 1.25},
            {"window": 20, "lookback": 90, "ret_z": 1.5},
        ),
        literature_ref="Garman & Klass (1980) JoB; López de Prado (2018) Vol Estimators",
        warmup_bars=65,
        description_vi="Ước lượng phương sai nội phiên OHLC chính xác gấp nhiều lần close-to-close để bắt điểm bùng nổ sau tích lũy.",
        pitfalls_vi="Cần giá Open/High/Low/Close dương tuyệt đối và sạch dữ liệu bất thường.",
        tags=("garman_klass", "volatility", "quant"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["window"])
        lb = int(params["lookback"])
        ret_z = float(params["ret_z"])
        o = df["open"].astype("float64").clip(lower=EPS)
        h = df["high"].astype("float64").clip(lower=EPS)
        l = df["low"].astype("float64").clip(lower=EPS)
        c = df["close"].astype("float64").clip(lower=EPS)

        hl_log = np.log(h / l)
        co_log = np.log(c / o)
        gk_var = (0.5 * (hl_log ** 2) - (2.0 * np.log(2.0) - 1.0) * (co_log ** 2)).clip(lower=0.0)
        gk_vol = np.sqrt(gk_var.rolling(w, min_periods=w).mean())
        vol_med = gk_vol.rolling(lb, min_periods=lb).median()
        prior_low_vol = (gk_vol < vol_med).shift(1, fill_value=False)

        log_ret = np.log(c / c.shift(1).clip(lower=EPS)).fillna(0.0)
        ret_std = log_ret.rolling(w, min_periods=w).std(ddof=0).clip(lower=EPS)
        z_ret = log_ret / ret_std

        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[prior_low_vol & (z_ret >= ret_z)] = 1
        sig[prior_low_vol & (z_ret <= -ret_z)] = -1
        return sig
