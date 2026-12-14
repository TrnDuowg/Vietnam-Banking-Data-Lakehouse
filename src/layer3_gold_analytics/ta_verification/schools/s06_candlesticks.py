"""School 06: Japanese Candlesticks (6 grouped causal verification models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S06_CANDLE, BaseTechnicalModel, register_model
from ._primitives import EPS, atr, sma


def _candle_parts(df: pd.DataFrame, trend_window: int = 10) -> dict[str, pd.Series]:
    o = df["open"].astype("float64")
    h = df["high"].astype("float64")
    l = df["low"].astype("float64")
    c = df["close"].astype("float64")
    hl = (h - l).clip(lower=EPS)
    body = (c - o).abs()
    upper_wick = h - pd.concat([o, c], axis=1).max(axis=1)
    lower_wick = pd.concat([o, c], axis=1).min(axis=1) - l
    ma = sma(c, trend_window)
    is_bull = c > o
    is_bear = c < o
    downtrend = c.shift(1) < ma.shift(1)
    uptrend = c.shift(1) > ma.shift(1)
    return {
        "o": o,
        "h": h,
        "l": l,
        "c": c,
        "hl": hl,
        "body": body,
        "upper": upper_wick,
        "lower": lower_wick,
        "is_bull": is_bull,
        "is_bear": is_bear,
        "downtrend": downtrend,
        "uptrend": uptrend,
    }


@register_model
class PinReversalCandleModel(BaseTechnicalModel):
    """Hammer / Shooting Star / Hanging Man Pin-Bar Reversal."""

    metadata = ModelMetadata(
        model_id="CANDLE_PIN_REVERSAL",
        school_id=S06_CANDLE,
        name="Hammer & Shooting Star Pin Bar",
        name_vi="Nến Rút Chân Đảo Chiều (Hammer / Shooting Star)",
        category="pattern",
        formula_summary="Wick >= mult * Body AND opposite wick <= 0.25*Range inside trend context",
        default_params={"trend_window": 10, "wick_mult": 2.0},
        param_grid=(
            {"trend_window": 10, "wick_mult": 2.0},
            {"trend_window": 14, "wick_mult": 2.2},
            {"trend_window": 20, "wick_mult": 2.5},
        ),
        literature_ref="Bulkowski (thepatternsite.com) Hammer/Shooting Star; Murphy (1999) Ch. 12",
        warmup_bars=22,
        description_vi="Nhận diện nến rút chân dưới dài tại vùng giảm giá (Hammer) hoặc râu trên dài tại vùng tăng (Shooting Star).",
        pitfalls_vi="Hammer độc lập thiếu xác nhận nến sau có xác suất đảo chiều thực nghiệm gần 50-55% theo Bulkowski.",
        tags=("candlestick", "hammer", "pin_bar"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        p = _candle_parts(df, int(params["trend_window"]))
        wm = float(params["wick_mult"])
        nonzero = p["hl"] > EPS
        hammer = nonzero & p["downtrend"] & (p["lower"] >= wm * p["body"].clip(lower=0.1 * p["hl"])) & (p["upper"] <= 0.25 * p["hl"])
        shooting = nonzero & p["uptrend"] & (p["upper"] >= wm * p["body"].clip(lower=0.1 * p["hl"])) & (p["lower"] <= 0.25 * p["hl"])
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[hammer.fillna(False)] = 1
        sig[shooting.fillna(False)] = -1
        return sig


@register_model
class EngulfingCandleModel(BaseTechnicalModel):
    """Bullish & Bearish Engulfing Two-Bar Reversal."""

    metadata = ModelMetadata(
        model_id="CANDLE_ENGULFING",
        school_id=S06_CANDLE,
        name="Bullish / Bearish Engulfing",
        name_vi="Nến Nhấn Chìm Tăng / Giảm (Engulfing)",
        category="pattern",
        formula_summary="Real body t strictly engulfs real body t-1 of opposite color in trend context",
        default_params={"trend_window": 10, "min_body_ratio": 0.35},
        param_grid=(
            {"trend_window": 10, "min_body_ratio": 0.35},
            {"trend_window": 14, "min_body_ratio": 0.45},
        ),
        literature_ref="Bulkowski (thepatternsite.com); Marshall et al.; Murphy (1999) Ch. 12",
        warmup_bars=18,
        description_vi="Thân nến hôm nay bao trùm toàn bộ thân nến ngược chiều hôm qua trong bối cảnh xu hướng trước đó.",
        pitfalls_vi="Kỳ vọng quá mức trong thị trường đi ngang khiến tỷ lệ thắng ròng giảm dưới ngưỡng chi phí 35 bps.",
        tags=("candlestick", "engulfing"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        p = _candle_parts(df, int(params["trend_window"]))
        o, c = p["o"], p["c"]
        po, pc = o.shift(1), c.shift(1)
        min_r = float(params["min_body_ratio"])
        big_body = (p["body"] / p["hl"]) >= min_r
        bull = p["downtrend"] & big_body & p["is_bull"] & (pc < po) & (o <= pc) & (c >= po)
        bear = p["uptrend"] & big_body & p["is_bear"] & (pc > po) & (o >= pc) & (c <= po)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bull.fillna(False)] = 1
        sig[bear.fillna(False)] = -1
        return sig


@register_model
class MorningEveningStarModel(BaseTechnicalModel):
    """Three-Bar Morning Star & Evening Star Reversal."""

    metadata = ModelMetadata(
        model_id="CANDLE_MORNING_EVENING_STAR",
        school_id=S06_CANDLE,
        name="Morning Star & Evening Star",
        name_vi="Cụm Nến Sao Mai / Sao Hôm (3 Nến)",
        category="pattern",
        formula_summary="Tall bar t-2 + small star body t-1 + opposing bar t closing past mid(t-2)",
        default_params={"trend_window": 10, "star_ratio": 0.35},
        param_grid=(
            {"trend_window": 10, "star_ratio": 0.35},
            {"trend_window": 14, "star_ratio": 0.40},
        ),
        literature_ref="Bulkowski (thepatternsite.com) Morning/Evening Star; Nison (1991)",
        warmup_bars=18,
        description_vi="Mô hình đảo chiều 3 phiên gồm nến dẫn xung lực, nến ngôi sao thu hẹp biên độ và nến xác nhận đảo chiều.",
        pitfalls_vi="Tần suất xuất hiện chuẩn mực tương đối hiếm trên từng cổ phiếu đơn lẻ.",
        tags=("candlestick", "three_bar"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        p = _candle_parts(df, int(params["trend_window"]))
        o, c, body, hl = p["o"], p["c"], p["body"], p["hl"]
        sr = float(params["star_ratio"])
        mid_2 = 0.5 * (o.shift(2) + c.shift(2))
        tall_red_2 = (c.shift(2) < o.shift(2)) & ((body.shift(2) / hl.shift(2)) >= 0.45)
        tall_green_2 = (c.shift(2) > o.shift(2)) & ((body.shift(2) / hl.shift(2)) >= 0.45)
        small_star_1 = (body.shift(1) / hl.shift(1)) <= sr

        morning = (p["downtrend"].shift(1) | p["downtrend"]) & tall_red_2 & small_star_1 & p["is_bull"] & (c > mid_2)
        evening = (p["uptrend"].shift(1) | p["uptrend"]) & tall_green_2 & small_star_1 & p["is_bear"] & (c < mid_2)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[morning.fillna(False)] = 1
        sig[evening.fillna(False)] = -1
        return sig


@register_model
class MarubozuCandleModel(BaseTechnicalModel):
    """White / Black Marubozu Institutional Thrust Bar."""

    metadata = ModelMetadata(
        model_id="CANDLE_MARUBOZU_MOMENTUM",
        school_id=S06_CANDLE,
        name="Marubozu Momentum Bar",
        name_vi="Nến Marubozu Đặc Thân Xung Lực Mạnh",
        category="pattern",
        formula_summary="Body / Range >= 0.85 AND Range >= atr_mult * ATR(14)",
        default_params={"body_ratio": 0.82, "atr_mult": 1.1},
        param_grid=(
            {"body_ratio": 0.80, "atr_mult": 1.0},
            {"body_ratio": 0.82, "atr_mult": 1.1},
            {"body_ratio": 0.85, "atr_mult": 1.3},
        ),
        literature_ref="Bulkowski (thepatternsite.com) White/Black Marubozu; Murphy (1999) Ch. 12",
        warmup_bars=20,
        description_vi="Nến thân đặc hầu như không có bóng nến kèm biên độ vượt ATR cho thấy sự áp đảo tuyệt đối một phe.",
        pitfalls_vi="Trên HOSE (+7%), nến Marubozu tăng trần thường gây mua đuổi giá cao vào sáng T+1.",
        tags=("candlestick", "marubozu", "momentum"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        p = _candle_parts(df, 10)
        atr_val = atr(df, 14)
        br = float(params["body_ratio"])
        am = float(params["atr_mult"])
        strong = ((p["body"] / p["hl"]) >= br) & (p["hl"] >= am * atr_val)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(strong & p["is_bull"]).fillna(False)] = 1
        sig[(strong & p["is_bear"]).fillna(False)] = -1
        return sig


@register_model
class PiercingDarkCloudModel(BaseTechnicalModel):
    """Piercing Line & Dark Cloud Cover Penetration Reversal."""

    metadata = ModelMetadata(
        model_id="CANDLE_PIERCING_DARK_CLOUD",
        school_id=S06_CANDLE,
        name="Piercing Line & Dark Cloud Cover",
        name_vi="Nến Xuyên Thấu / Mây Đen Che Phủ",
        category="pattern",
        formula_summary="Open gaps past prior close & closes beyond 50% midpoint of prior opposite body",
        default_params={"trend_window": 10, "min_prior_ratio": 0.45},
        param_grid=(
            {"trend_window": 10, "min_prior_ratio": 0.45},
            {"trend_window": 14, "min_prior_ratio": 0.50},
        ),
        literature_ref="Bulkowski (thepatternsite.com); Nison (1991); Marshall et al.",
        warmup_bars=18,
        description_vi="Phiên sau mở cửa vượt chiều xu hướng cũ nhưng đóng cửa xuyên quá 50% thân nến phiên trước.",
        pitfalls_vi="Độ tin cậy giảm nếu khối lượng phiên xuyên thấu thấp hơn trung bình.",
        tags=("candlestick", "reversal"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        p = _candle_parts(df, int(params["trend_window"]))
        o, c, po, pc = p["o"], p["c"], p["o"].shift(1), p["c"].shift(1)
        mid = 0.5 * (po + pc)
        prior_strong = (p["body"].shift(1) / p["hl"].shift(1)) >= float(params["min_prior_ratio"])

        piercing = p["downtrend"] & prior_strong & (pc < po) & (o < pc) & (c > mid) & (c < po)
        dark_cloud = p["uptrend"] & prior_strong & (pc > po) & (o > pc) & (c < mid) & (c > po)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[piercing.fillna(False)] = 1
        sig[dark_cloud.fillna(False)] = -1
        return sig


@register_model
class ThreeSoldiersCrowsModel(BaseTechnicalModel):
    """Three White Soldiers & Three Black Crows (Bulkowski Rank #3)."""

    metadata = ModelMetadata(
        model_id="CANDLE_THREE_SOLDIERS_CROWS",
        school_id=S06_CANDLE,
        name="Three White Soldiers / Three Black Crows",
        name_vi="Ba Chàng Lính Trắng / Ba Con Quạ Đen",
        category="pattern",
        formula_summary="3 consecutive directional strong-body bars making monotonic HH / LL closes",
        default_params={"body_ratio": 0.50},
        param_grid=({"body_ratio": 0.45}, {"body_ratio": 0.50}, {"body_ratio": 0.60}),
        literature_ref="Bulkowski (thepatternsite.com) Top-Ranked Reversal (Rank #3); Nison (1991)",
        warmup_bars=12,
        description_vi="Ba phiên liên tiếp đóng cửa quyết đoán cùng chiều và mở rộng biên độ giá, xác nhận thay đổi cung cầu.",
        pitfalls_vi="Mua sau 3 phiên tăng liên tiếp dễ gặp nhịp điều chỉnh ngắn hạn T+2.5.",
        tags=("candlestick", "three_bar", "bulkowski"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        p = _candle_parts(df, 10)
        c, br = p["c"], float(params["body_ratio"])
        strong = (p["body"] / p["hl"]) >= br
        s3 = p["is_bull"] & strong
        s3_all = s3 & s3.shift(1, fill_value=False) & s3.shift(2, fill_value=False)
        bull = s3_all & (c > c.shift(1)) & (c.shift(1) > c.shift(2))

        c3 = p["is_bear"] & strong
        c3_all = c3 & c3.shift(1, fill_value=False) & c3.shift(2, fill_value=False)
        bear = c3_all & (c < c.shift(1)) & (c.shift(1) < c.shift(2))

        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bull.fillna(False)] = 1
        sig[bear.fillna(False)] = -1
        return sig
