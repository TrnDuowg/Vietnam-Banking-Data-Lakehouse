"""School 05: Volume Flow & Wyckoff VSA Models (7 causal verification models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S05_VOLUME_VSA, BaseTechnicalModel, register_model
from ._primitives import EPS, crossover, ema, safe_div, sma


@register_model
class ObvBreakoutModel(BaseTechnicalModel):
    """Granville On-Balance Volume (OBV) Channel Breakout."""

    metadata = ModelMetadata(
        model_id="VSA_OBV_BREAKOUT",
        school_id=S05_VOLUME_VSA,
        name="On-Balance Volume (OBV) Breakout",
        name_vi="Đột Phá Kênh Khối Lượng Tích Lũy OBV",
        category="volume",
        formula_summary="OBV_t = OBV_{t-1} + sign(Close_t - Close_{t-1})*Vol_t; breaks N-bar HH/LL",
        default_params={"window": 20},
        param_grid=({"window": 14}, {"window": 20}, {"window": 30}),
        literature_ref="Granville (1963); Murphy (1999) Ch. 7, pp. 166-170",
        warmup_bars=25,
        description_vi="Phát hiện dòng tiền tích lũy thầm lặng khi OBV phá đỉnh 20 phiên trước giá.",
        pitfalls_vi="Một phiên giao dịch thỏa thuận lô lớn có thể bẻ lệch OBV dài hạn.",
        tags=("obv", "volume"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["window"])
        close = df["close"].astype("float64")
        vol = df["volume"].astype("float64").clip(lower=0.0)
        direction = np.sign(close.diff().fillna(0.0))
        obv = (direction * vol).cumsum()
        prior_hh = obv.shift(1).rolling(w, min_periods=w).max()
        prior_ll = obv.shift(1).rolling(w, min_periods=w).min()
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(obv > prior_hh) & (close > close.shift(1))] = 1
        sig[(obv < prior_ll) & (close < close.shift(1))] = -1
        return sig


@register_model
class VwapCrossModel(BaseTechnicalModel):
    """Rolling VWAP Institutional Fair-Value Crossover."""

    metadata = ModelMetadata(
        model_id="VSA_VWAP_CROSS",
        school_id=S05_VOLUME_VSA,
        name="Rolling VWAP Institutional Cross",
        name_vi="Giá Cắt Đường Cân Bằng Tổ Chức VWAP",
        category="volume",
        formula_summary="VWAP(n) = sum(TP * Vol, n) / sum(Vol, n); Close crosses VWAP(n)",
        default_params={"window": 20},
        param_grid=({"window": 10}, {"window": 20}, {"window": 40}),
        literature_ref="Berkowitz et al. (1988); Murphy (1999) Ch. 7 Liquidity Benchmarks",
        warmup_bars=22,
        description_vi="Đo giá vốn trung bình gia quyền khối lượng n phiên gần nhất; cắt lên cho thấy bên mua kiểm soát giá vốn.",
        pitfalls_vi="Nếu thanh khoản = 0 hoàn toàn trong cửa sổ, hệ thống tự rơi về SMA để giữ tính ổn định.",
        tags=("vwap", "volume"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["window"])
        close = df["close"].astype("float64")
        tp = (df["high"].astype("float64") + df["low"].astype("float64") + close) / 3.0
        vol = df["volume"].astype("float64").clip(lower=0.0)
        num = (tp * vol).rolling(w, min_periods=w).sum()
        den = vol.rolling(w, min_periods=w).sum()
        vwap = safe_div(num, den, fill=float("nan")).fillna(sma(close, w))
        return crossover(close, vwap)


@register_model
class ChaikinMoneyFlowModel(BaseTechnicalModel):
    """Marc Chaikin Money Flow (CMF) Threshold Cross."""

    metadata = ModelMetadata(
        model_id="VSA_CMF",
        school_id=S05_VOLUME_VSA,
        name="Chaikin Money Flow (CMF)",
        name_vi="Dòng Tiền Chaikin (CMF)",
        category="volume",
        formula_summary="MFM = ((C-L)-(H-C))/(H-L); CMF(n) = sum(MFM*Vol, n)/sum(Vol, n)",
        default_params={"window": 20, "threshold": 0.05},
        param_grid=(
            {"window": 20, "threshold": 0.03},
            {"window": 20, "threshold": 0.05},
            {"window": 20, "threshold": 0.10},
        ),
        literature_ref="Chaikin; Murphy (1999) Ch. 7, pp. 171-174",
        warmup_bars=22,
        description_vi="Đo áp lực mua/bán thực chất dựa trên vị trí giá đóng cửa trong biên độ cao-thấp nhân với khối lượng.",
        pitfalls_vi="Giá đóng cửa trần hoặc sàn suốt phiên (High == Low) khiến MFM bằng 0 nếu không xử lý riêng.",
        tags=("cmf", "volume"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["window"])
        thr = float(params["threshold"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        close = df["close"].astype("float64")
        vol = df["volume"].astype("float64").clip(lower=0.0)
        mfm = safe_div((close - low) - (high - close), high - low, fill=0.0)
        cmf = safe_div((mfm * vol).rolling(w, min_periods=w).sum(), vol.rolling(w, min_periods=w).sum(), fill=0.0)
        prev = cmf.shift(1)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[((cmf > thr) & (prev <= thr)).fillna(False)] = 1
        sig[((cmf < -thr) & (prev >= -thr)).fillna(False)] = -1
        return sig


@register_model
class AdLineCrossModel(BaseTechnicalModel):
    """Chaikin Accumulation / Distribution Oscillator Cross."""

    metadata = ModelMetadata(
        model_id="VSA_AD_LINE",
        school_id=S05_VOLUME_VSA,
        name="Accumulation / Distribution Oscillator",
        name_vi="Dao động Tích Lũy / Phân Phối (A/D Line)",
        category="volume",
        formula_summary="AD_t = AD_{t-1} + MFM_t * Vol_t; Cross(EMA(AD, fast), EMA(AD, slow))",
        default_params={"fast": 5, "slow": 20},
        param_grid=({"fast": 3, "slow": 10}, {"fast": 5, "slow": 20}, {"fast": 8, "slow": 28}),
        literature_ref="Chaikin (1980s); Murphy (1999) Ch. 7, pp. 170-173",
        warmup_bars=25,
        description_vi="Theo dõi chênh lệch EMA nhanh và chậm của dòng tiền tích lũy A/D để bắt đảo chiều thanh khoản.",
        pitfalls_vi="Nhạy với các phiên giá mở cửa tạo gap lớn không phản ánh trong công thức High-Low nội phiên.",
        tags=("ad_line", "volume"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        close = df["close"].astype("float64")
        vol = df["volume"].astype("float64").clip(lower=0.0)
        mfm = safe_div((close - low) - (high - close), high - low, fill=0.0)
        ad = (mfm * vol).cumsum()
        return crossover(ema(ad, int(params["fast"])), ema(ad, int(params["slow"])))


@register_model
class VolumeSpikeImpulseModel(BaseTechnicalModel):
    """Abnormal Volume Impulse & Spread Thrust."""

    metadata = ModelMetadata(
        model_id="VSA_MFI_VOLUME_SPIKE",
        school_id=S05_VOLUME_VSA,
        name="Abnormal Volume Price Thrust",
        name_vi="Đột Biến Khối Lượng Xác Nhận Xu Hướng",
        category="volume",
        formula_summary="Vol_t > mult * SMA(Vol, n) AND |Close_t - Open_t| > body_atr * ATR(14)",
        default_params={"vol_window": 20, "vol_mult": 2.0, "clv_bull": 0.65, "clv_bear": 0.35},
        param_grid=(
            {"vol_window": 20, "vol_mult": 1.8, "clv_bull": 0.65, "clv_bear": 0.35},
            {"vol_window": 20, "vol_mult": 2.0, "clv_bull": 0.65, "clv_bear": 0.35},
            {"vol_window": 20, "vol_mult": 2.5, "clv_bull": 0.70, "clv_bear": 0.30},
        ),
        literature_ref="Blume, Easley & O'Hara (1994) JF; Murphy (1999) Ch. 7",
        warmup_bars=25,
        description_vi="Kiểm chứng giả thuyết khối lượng đột biến kèm vị trí đóng cửa quyết đoán mang thông tin dẫn dắt giá.",
        pitfalls_vi="Thường xảy ra vào phiên tái cơ cấu rổ VN30/ETF khiến ngày T+1 đảo chiều ngay.",
        tags=("volume_spike", "microstructure"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["vol_window"])
        mult = float(params["vol_mult"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        close = df["close"].astype("float64")
        open_p = df["open"].astype("float64")
        vol = df["volume"].astype("float64").clip(lower=0.0)
        vol_ma = sma(vol, w)
        clv = safe_div(close - low, high - low, fill=0.5)

        spike = (vol > mult * vol_ma) & (vol_ma > EPS)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[spike & (close > open_p) & (clv >= float(params["clv_bull"]))] = 1
        sig[spike & (close < open_p) & (clv <= float(params["clv_bear"]))] = -1
        return sig


@register_model
class EaseOfMovementModel(BaseTechnicalModel):
    """Richard Arms Ease of Movement (EMV) Zero Cross."""

    metadata = ModelMetadata(
        model_id="VSA_EASE_OF_MOVEMENT",
        school_id=S05_VOLUME_VSA,
        name="Ease of Movement (EMV)",
        name_vi="Độ Thông Thoáng Chuyển Động Giá EMV (Arms)",
        category="volume",
        formula_summary="EMV = ((H+L)/2 - prev(H+L)/2) * (H - L) / (Vol / 1e6); SMA(EMV, n) cross 0",
        default_params={"period": 14},
        param_grid=({"period": 10}, {"period": 14}, {"period": 21}),
        literature_ref="Arms (1989); Murphy (1999) Ch. 7, pp. 176-178",
        warmup_bars=18,
        description_vi="Đo mức độ dễ dàng giá di chuyển trên mỗi đơn vị thanh khoản: thanh khoản mỏng đẩy giá đi xa báo hiệu cung cạn.",
        pitfalls_vi="Nhạy mạnh ở các mã UPCOM giao dịch nhỏ giọt.",
        tags=("emv", "volume"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        vol = df["volume"].astype("float64").clip(lower=0.0) / 1_000_000.0
        mid_move = 0.5 * (high + low) - 0.5 * (high.shift(1) + low.shift(1))
        box_ratio = safe_div(vol, (high - low).clip(lower=EPS), fill=float("nan"))
        emv = safe_div(mid_move, box_ratio, fill=0.0)
        emv_s = sma(emv, int(params["period"]))
        zero = pd.Series(0.0, index=df.index, dtype="float64")
        return crossover(emv_s, zero)


@register_model
class WyckoffVsaBarsModel(BaseTechnicalModel):
    """Wyckoff Volume Spread Analysis (Stopping Volume / Spring / Upthrust)."""

    metadata = ModelMetadata(
        model_id="VSA_WYCKOFF_BARS",
        school_id=S05_VOLUME_VSA,
        name="Wyckoff VSA (Stopping Volume & Upthrust)",
        name_vi="Phân Tích Nến & Khối Lượng Wyckoff VSA",
        category="volume",
        formula_summary="StoppingVol / Low-Vol Test (+1) vs Buying Climax / Upthrust (-1)",
        default_params={"lookback": 20, "vol_high_mult": 1.6, "vol_low_mult": 0.7},
        param_grid=(
            {"lookback": 20, "vol_high_mult": 1.5, "vol_low_mult": 0.7},
            {"lookback": 20, "vol_high_mult": 1.6, "vol_low_mult": 0.7},
            {"lookback": 20, "vol_high_mult": 1.8, "vol_low_mult": 0.65},
        ),
        literature_ref="Wyckoff (1931); Williams (1993) Master the Markets (VSA); Blume et al. (1994)",
        warmup_bars=55,
        description_vi="Nhận diện dấu chân tạo lập qua bất đồng bộ biên độ giá (Spread), vị trí đóng cửa (CLV) và khối lượng.",
        pitfalls_vi="Dễ lẫn lộn giữa 'Hấp thụ cầu chủ động' và 'Xả hàng' nếu thiếu bối cảnh hỗ trợ/kháng cự.",
        tags=("wyckoff", "vsa", "volume"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        lb = int(params["lookback"])
        vh = float(params["vol_high_mult"])
        vl = float(params["vol_low_mult"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        close = df["close"].astype("float64")
        vol = df["volume"].astype("float64").clip(lower=0.0)

        vol_ma = sma(vol, lb)
        spread = (high - low).clip(lower=0.0)
        spread_ma = sma(spread, lb)
        clv = safe_div(close - low, spread, fill=0.5)
        trend_ma = sma(close, 50)
        near_low = low <= low.shift(1).rolling(lb, min_periods=lb).min() * 1.02
        near_high = high >= high.shift(1).rolling(lb, min_periods=lb).max() * 0.98

        stopping_vol = (vol > vh * vol_ma) & near_low & (clv >= 0.55) & (close <= close.shift(1) * 1.01)
        no_supply_test = (
            (vol < vl * vol_ma)
            & (vol > 0.0)
            & (spread < 0.85 * spread_ma)
            & (close < close.shift(1))
            & (close > trend_ma)
            & (clv >= 0.45)
        )
        upthrust_climax = (vol > vh * vol_ma) & near_high & (spread >= spread_ma) & (clv <= 0.35)

        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(stopping_vol | no_supply_test).fillna(False)] = 1
        sig[upthrust_climax.fillna(False)] = -1
        return sig
