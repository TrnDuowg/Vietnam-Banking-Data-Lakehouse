"""School 03: Oscillators & Divergence Models (10 causal verification models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S03_OSC, BaseTechnicalModel, register_model
from ._primitives import EPS, causal_confirmed_pivots, crossover, rsi, safe_div, sma, threshold_cross, true_range


@register_model
class RsiReversalModel(BaseTechnicalModel):
    """Wilder RSI Overbought / Oversold Exit Cross."""

    metadata = ModelMetadata(
        model_id="OSC_RSI_REVERSAL",
        school_id=S03_OSC,
        name="Wilder RSI Mean Reversion",
        name_vi="Đảo Chiều Quá Mua / Quá Bán RSI (Wilder)",
        category="mean_reversion",
        formula_summary="RSI = 100 - 100/(1 + EWM(gain)/EWM(loss)); +1 cross >30, -1 cross <70",
        default_params={"period": 14, "oversold": 30.0, "overbought": 70.0},
        param_grid=(
            {"period": 14, "oversold": 30.0, "overbought": 70.0},
            {"period": 14, "oversold": 25.0, "overbought": 75.0},
            {"period": 9, "oversold": 30.0, "overbought": 70.0},
            {"period": 21, "oversold": 35.0, "overbought": 65.0},
        ),
        literature_ref="Wilder (1978); Murphy (1999) Ch. 10, pp. 239-247",
        warmup_bars=20,
        description_vi="Đo sức mạnh tương đối giữa phiên tăng và giảm để bắt điểm hồi phục khỏi vùng quá bán.",
        pitfalls_vi="Trong xu hướng giảm mạnh, RSI giữ dưới 30 kéo dài khiến bắt đáy sớm bị kẹp T+2.5.",
        tags=("rsi", "oscillator", "mean_reversion"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        val = rsi(df["close"], int(params["period"]))
        return threshold_cross(val, float(params["oversold"]), float(params["overbought"]))


@register_model
class StochasticModel(BaseTechnicalModel):
    """Lane Slow Stochastic %K / %D Crossover in Extreme Zones."""

    metadata = ModelMetadata(
        model_id="OSC_STOCHASTIC",
        school_id=S03_OSC,
        name="Slow Stochastic %K/%D Oscillator",
        name_vi="Dao động Stochastic %K / %D Chậm",
        category="mean_reversion",
        formula_summary="%K = SMA(100*(Close - LL_n)/(HH_n - LL_n), k_smooth); %D = SMA(%K, d)",
        default_params={"k_period": 14, "k_smooth": 3, "d_period": 3, "low_zone": 25.0, "high_zone": 75.0},
        param_grid=(
            {"k_period": 14, "k_smooth": 3, "d_period": 3, "low_zone": 20.0, "high_zone": 80.0},
            {"k_period": 14, "k_smooth": 3, "d_period": 3, "low_zone": 25.0, "high_zone": 75.0},
            {"k_period": 9, "k_smooth": 3, "d_period": 3, "low_zone": 25.0, "high_zone": 75.0},
        ),
        literature_ref="Lane (1984); Murphy (1999) Ch. 10, pp. 247-251",
        warmup_bars=22,
        description_vi="Đo vị trí giá đóng cửa so với biên độ đỉnh-đáy n phiên; cắt lên từ vùng quá bán báo hiệu bật tăng.",
        pitfalls_vi="Dễ dính vùng bão hòa >80 suốt cả con sóng kéo trần ngân hàng.",
        tags=("stochastic", "oscillator"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        k_p = int(params["k_period"])
        ll = df["low"].astype("float64").rolling(k_p, min_periods=k_p).min()
        hh = df["high"].astype("float64").rolling(k_p, min_periods=k_p).max()
        raw_k = 100.0 * safe_div(df["close"].astype("float64") - ll, hh - ll, fill=50.0)
        slow_k = sma(raw_k, int(params["k_smooth"]))
        slow_d = sma(slow_k, int(params["d_period"]))
        cross = crossover(slow_k, slow_d)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(cross == 1) & (slow_d <= float(params["low_zone"]))] = 1
        sig[(cross == -1) & (slow_d >= float(params["high_zone"]))] = -1
        return sig


@register_model
class CciModel(BaseTechnicalModel):
    """Lambert Commodity Channel Index (CCI) Extreme Cross."""

    metadata = ModelMetadata(
        model_id="OSC_CCI",
        school_id=S03_OSC,
        name="Commodity Channel Index (CCI)",
        name_vi="Chỉ số Kênh Hàng Hóa CCI (+/-100)",
        category="mean_reversion",
        formula_summary="CCI = (TP - SMA(TP,n)) / (0.015 * MeanDev(TP,n))",
        default_params={"period": 20, "threshold": 100.0},
        param_grid=(
            {"period": 14, "threshold": 100.0},
            {"period": 20, "threshold": 100.0},
            {"period": 20, "threshold": 120.0},
        ),
        literature_ref="Lambert (1980); Murphy (1999) Ch. 10, pp. 235-238",
        warmup_bars=25,
        description_vi="Đo độ lệch chuẩn hóa của giá điển hình (H+L+C)/3 so với trung bình trượt.",
        pitfalls_vi="Chỉ báo không bị chặn biên trên dưới nên ngưỡng +/-100 có thể xuyên thủng nhiều phiên.",
        tags=("cci", "oscillator"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = max(2, int(params["period"]))
        tp = (df["high"].astype("float64") + df["low"].astype("float64") + df["close"].astype("float64")) / 3.0
        tp_sma = sma(tp, n)
        mad = pd.Series(np.nan, index=df.index, dtype="float64")
        tp_arr = tp.to_numpy(dtype=np.float64)
        if len(tp_arr) >= n:
            win = np.lib.stride_tricks.sliding_window_view(tp_arr, n)
            mad.iloc[n - 1 :] = np.mean(np.abs(win - np.mean(win, axis=1, keepdims=True)), axis=1)
        cci = safe_div(tp - tp_sma, 0.015 * mad, fill=0.0)
        thr = float(params["threshold"])
        return threshold_cross(cci, -thr, thr)


@register_model
class WilliamsRModel(BaseTechnicalModel):
    """Larry Williams %R Oscillator."""

    metadata = ModelMetadata(
        model_id="OSC_WILLIAMS_R",
        school_id=S03_OSC,
        name="Williams %R Extreme Cross",
        name_vi="Dao động Williams %R (-80 / -20)",
        category="mean_reversion",
        formula_summary="%R = -100 * (HH_n - Close) / (HH_n - LL_n); +1 >-80, -1 <-20",
        default_params={"period": 14, "oversold": -80.0, "overbought": -20.0},
        param_grid=(
            {"period": 10, "oversold": -80.0, "overbought": -20.0},
            {"period": 14, "oversold": -80.0, "overbought": -20.0},
            {"period": 21, "oversold": -85.0, "overbought": -15.0},
        ),
        literature_ref="Williams (1979); Murphy (1999) Ch. 10, pp. 251-252",
        warmup_bars=18,
        description_vi="Đo động lượng quá mua/quá bán ngắn hạn từ mức đỉnh cao nhất n phiên.",
        pitfalls_vi="Rất dễ cắt giả nếu không kết hợp bộ lọc xu hướng chính.",
        tags=("williams_r", "oscillator"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = int(params["period"])
        hh = df["high"].astype("float64").rolling(n, min_periods=n).max()
        ll = df["low"].astype("float64").rolling(n, min_periods=n).min()
        wr = -100.0 * safe_div(hh - df["close"].astype("float64"), hh - ll, fill=0.5)
        return threshold_cross(wr, float(params["oversold"]), float(params["overbought"]))


@register_model
class RocModel(BaseTechnicalModel):
    """Price Rate of Change (ROC) Zero-Line Momentum."""

    metadata = ModelMetadata(
        model_id="OSC_ROC",
        school_id=S03_OSC,
        name="Rate of Change (ROC) Zero Cross",
        name_vi="Tốc Độ Thay Đổi Giá ROC Cắt Trục 0",
        category="trend",
        formula_summary="ROC(n) = 100 * (Close_t - Close_{t-n}) / Close_{t-n}",
        default_params={"period": 12, "smooth": 3},
        param_grid=(
            {"period": 10, "smooth": 3},
            {"period": 12, "smooth": 3},
            {"period": 20, "smooth": 5},
        ),
        literature_ref="Murphy (1999) Ch. 10, pp. 228-235",
        warmup_bars=20,
        description_vi="Đo vận tốc thay đổi phần trăm giá qua n phiên để nhận diện xung lực bứt phá.",
        pitfalls_vi="Hiệu ứng chân đế (drop-off effect): biến động mạnh tại t-n gây nhảy ROC giả ở phiên t.",
        tags=("roc", "momentum"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = int(params["period"])
        close = df["close"].astype("float64")
        roc = 100.0 * safe_div(close - close.shift(n), close.shift(n), fill=0.0)
        roc_s = sma(roc, int(params["smooth"]))
        zero = pd.Series(0.0, index=df.index, dtype="float64")
        return crossover(roc_s, zero)


@register_model
class MfiModel(BaseTechnicalModel):
    """Volume-Weighted Money Flow Index (MFI)."""

    metadata = ModelMetadata(
        model_id="OSC_MFI",
        school_id=S03_OSC,
        name="Money Flow Index (MFI)",
        name_vi="Chỉ số Dòng Tiền MFI (Volume-Weighted RSI)",
        category="mean_reversion",
        formula_summary="MFI = 100 - 100/(1 + PosMoneyFlow_n / NegMoneyFlow_n)",
        default_params={"period": 14, "oversold": 20.0, "overbought": 80.0},
        param_grid=(
            {"period": 14, "oversold": 20.0, "overbought": 80.0},
            {"period": 14, "oversold": 25.0, "overbought": 75.0},
            {"period": 20, "oversold": 25.0, "overbought": 75.0},
        ),
        literature_ref="Quong & Soudack (1989); Murphy (1999) Ch. 7 & Ch. 10",
        warmup_bars=18,
        description_vi="Kết hợp giá điển hình và khối lượng giao dịch để đo áp lực dòng tiền mua bán ròng.",
        pitfalls_vi="Khi có phiên volume = 0 (ngừng giao dịch/lỗi nguồn), cửa sổ MFI phải bảo vệ chia cho 0.",
        tags=("mfi", "volume", "oscillator"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = int(params["period"])
        tp = (df["high"].astype("float64") + df["low"].astype("float64") + df["close"].astype("float64")) / 3.0
        vol = df["volume"].astype("float64").clip(lower=0.0)
        raw_mf = tp * vol
        tp_diff = tp.diff().fillna(0.0)
        pos_mf = raw_mf.where(tp_diff > 0.0, 0.0).rolling(n, min_periods=n).sum()
        neg_mf = raw_mf.where(tp_diff < 0.0, 0.0).rolling(n, min_periods=n).sum()
        ratio = safe_div(pos_mf, neg_mf, fill=float("nan"))
        mfi = (100.0 - (100.0 / (1.0 + ratio))).fillna(50.0)
        return threshold_cross(mfi, float(params["oversold"]), float(params["overbought"]))


@register_model
class UltimateOscillatorModel(BaseTechnicalModel):
    """Larry Williams Multi-Timeframe Ultimate Oscillator."""

    metadata = ModelMetadata(
        model_id="OSC_ULTIMATE",
        school_id=S03_OSC,
        name="Ultimate Oscillator (7/14/28)",
        name_vi="Dao động Đa Chu Kỳ Ultimate Oscillator",
        category="mean_reversion",
        formula_summary="UO = 100*(4*Avg7 + 2*Avg14 + Avg28)/7 where BP = Close - min(Low, PrevClose)",
        default_params={"p1": 7, "p2": 14, "p3": 28, "oversold": 35.0, "overbought": 65.0},
        param_grid=(
            {"p1": 7, "p2": 14, "p3": 28, "oversold": 30.0, "overbought": 70.0},
            {"p1": 7, "p2": 14, "p3": 28, "oversold": 35.0, "overbought": 65.0},
        ),
        literature_ref="Williams (1985); Murphy (1999) Ch. 10 Multi-Period Oscillators",
        warmup_bars=32,
        description_vi="Tổng hợp áp lực mua chuẩn hóa theo True Range trên 3 chu kỳ (7, 14, 28) để giảm tín hiệu giả.",
        pitfalls_vi="Ít phát tín hiệu ở các ngưỡng cực đoan 30/70 đối với nhóm ngân hàng biến động vừa.",
        tags=("ultimate", "oscillator"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        close = df["close"].astype("float64")
        low = df["low"].astype("float64")
        prev_c = close.shift(1)
        bp = close - pd.concat([low, prev_c], axis=1).min(axis=1)
        tr = true_range(df)

        def _avg(p: int) -> pd.Series:
            return safe_div(bp.rolling(p, min_periods=p).sum(), tr.rolling(p, min_periods=p).sum(), fill=0.5)

        uo = 100.0 * (4.0 * _avg(int(params["p1"])) + 2.0 * _avg(int(params["p2"])) + _avg(int(params["p3"]))) / 7.0
        return threshold_cross(uo, float(params["oversold"]), float(params["overbought"]))


@register_model
class StochRsiModel(BaseTechnicalModel):
    """Chande & Kroll Stochastic RSI Crossover."""

    metadata = ModelMetadata(
        model_id="OSC_STOCH_RSI",
        school_id=S03_OSC,
        name="Stochastic RSI Cross",
        name_vi="Stochastic RSI Siêu Nhạy (Chande & Kroll)",
        category="mean_reversion",
        formula_summary="StochRSI = (RSI - min(RSI, n)) / (max(RSI, n) - min(RSI, n))",
        default_params={"rsi_period": 14, "stoch_period": 14, "k_smooth": 3, "d_smooth": 3},
        param_grid=(
            {"rsi_period": 14, "stoch_period": 14, "k_smooth": 3, "d_smooth": 3},
            {"rsi_period": 10, "stoch_period": 10, "k_smooth": 3, "d_smooth": 3},
        ),
        literature_ref="Chande & Kroll (1994) The New Technical Trader",
        warmup_bars=32,
        description_vi="Áp dụng công thức Stochastic lên chính chuỗi RSI để phát hiện điểm xoay vi mô.",
        pitfalls_vi="Tần suất dao động giữa 0 và 100 cực cao -> rất dễ dính whipsaw và quá khớp.",
        tags=("stoch_rsi", "oscillator"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        r = rsi(df["close"], int(params["rsi_period"]))
        sp = int(params["stoch_period"])
        r_min = r.rolling(sp, min_periods=sp).min()
        r_max = r.rolling(sp, min_periods=sp).max()
        s_rsi = 100.0 * safe_div(r - r_min, r_max - r_min, fill=0.5)
        k_line = sma(s_rsi, int(params["k_smooth"]))
        d_line = sma(k_line, int(params["d_smooth"]))
        cross = crossover(k_line, d_line)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(cross == 1) & (d_line <= 25.0)] = 1
        sig[(cross == -1) & (d_line >= 75.0)] = -1
        return sig


@register_model
class AwesomeOscillatorModel(BaseTechnicalModel):
    """Bill Williams Awesome Oscillator Zero-Line Crossover."""

    metadata = ModelMetadata(
        model_id="OSC_AO",
        school_id=S03_OSC,
        name="Awesome Oscillator (AO)",
        name_vi="Chỉ báo Động Lượng Awesome Oscillator (5/34)",
        category="trend",
        formula_summary="AO = SMA((High+Low)/2, 5) - SMA((High+Low)/2, 34); Zero cross",
        default_params={"fast": 5, "slow": 34},
        param_grid=({"fast": 5, "slow": 34}, {"fast": 8, "slow": 34}),
        literature_ref="Williams (1995); Murphy (1999) Momentum Oscillators",
        warmup_bars=38,
        description_vi="Đo động lượng tức thời dựa trên chênh lệch SMA nhanh và chậm của giá trung điểm nến.",
        pitfalls_vi="Nhạy trễ tương tự MACD Zero Cross.",
        tags=("awesome_oscillator", "momentum"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        hl2 = 0.5 * (df["high"].astype("float64") + df["low"].astype("float64"))
        ao = sma(hl2, int(params["fast"])) - sma(hl2, int(params["slow"]))
        zero = pd.Series(0.0, index=df.index, dtype="float64")
        return crossover(ao, zero)


@register_model
class AutoRsiDivergenceModel(BaseTechnicalModel):
    """Strictly Causal Pivot-Confirmed RSI Bullish / Bearish Divergence."""

    metadata = ModelMetadata(
        model_id="OSC_AUTO_DIVERGENCE",
        school_id=S03_OSC,
        name="Causal RSI Pivot Divergence",
        name_vi="Phân Kỳ RSI Tự Động Xác Nhận Đỉnh/Đáy Nhân Quả",
        category="mean_reversion",
        formula_summary="Causal confirmed pivots (k + right): LL Price + HL RSI => +1; HH Price + LH RSI => -1",
        default_params={"rsi_period": 14, "left": 3, "right": 3, "min_bar_gap": 5},
        param_grid=(
            {"rsi_period": 14, "left": 3, "right": 3, "min_bar_gap": 5},
            {"rsi_period": 14, "left": 4, "right": 4, "min_bar_gap": 6},
        ),
        literature_ref="Murphy (1999) Ch. 10 Divergence Rules; Lo, Mamaysky & Wang (2000) Extrema",
        warmup_bars=40,
        description_vi="So sánh hai đỉnh/đáy đã khóa sổ nhân quả (chờ right nến xác nhận) giữa Giá và RSI để tránh ảo giác vẽ lại.",
        pitfalls_vi="Trễ tín hiệu đúng `right` phiên (3-4 phiên) so với đáy tuyệt đối nhằm bảo toàn 0% lookahead bias.",
        tags=("divergence", "rsi", "causal_pivots"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        left = int(params["left"])
        right = int(params["right"])
        min_gap = int(params["min_bar_gap"])
        r = rsi(df["close"], int(params["rsi_period"])).to_numpy(dtype=np.float64)
        p_high, p_low = causal_confirmed_pivots(df["high"], df["low"], left=left, right=right)
        ph = p_high.to_numpy(dtype=np.float64)
        pl = p_low.to_numpy(dtype=np.float64)

        n = len(df)
        sig = np.zeros(n, dtype=np.int8)
        last_low_k: int | None = None
        last_low_price = np.nan
        last_low_rsi = np.nan
        last_high_k: int | None = None
        last_high_price = np.nan
        last_high_rsi = np.nan

        for t in range(left + right, n):
            k = t - right
            if np.isfinite(pl[t]):
                if last_low_k is not None and (k - last_low_k) >= min_gap:
                    if pl[t] < last_low_price and r[k] > last_low_rsi and last_low_rsi < 45.0:
                        sig[t] = 1
                last_low_k = k
                last_low_price = pl[t]
                last_low_rsi = r[k]
            if np.isfinite(ph[t]):
                if last_high_k is not None and (k - last_high_k) >= min_gap:
                    if ph[t] > last_high_price and r[k] < last_high_rsi and last_high_rsi > 55.0:
                        sig[t] = -1
                last_high_k = k
                last_high_price = ph[t]
                last_high_rsi = r[k]
        return pd.Series(sig, index=df.index, dtype="int8")
