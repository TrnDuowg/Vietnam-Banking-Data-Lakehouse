"""School 08: Price Action & Market Structure Models (5 causal verification models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S08_PRICE_ACTION, BaseTechnicalModel, register_model
from ._primitives import EPS, atr, causal_confirmed_pivots, sma


@register_model
class Nr7BreakoutModel(BaseTechnicalModel):
    """Toby Crabel Narrow Range 7 (NR7) Volatility Compression Breakout."""

    metadata = ModelMetadata(
        model_id="PA_NR4_NR7_BREAKOUT",
        school_id=S08_PRICE_ACTION,
        name="NR7 Narrow-Range Breakout",
        name_vi="Bứt Phá Nén Biên Độ Hẹp NR7 (Crabel)",
        category="structure",
        formula_summary="Range_{t-1} == min(Range_{t-7..t-1}) -> +1 if Close_t > High_{t-1}; -1 if Close_t < Low_{t-1}",
        default_params={"nr_window": 7},
        param_grid=({"nr_window": 4}, {"nr_window": 7}, {"nr_window": 10}),
        literature_ref="Crabel (1990) Day Trading with Short Term Price Patterns; Bulkowski NR7",
        warmup_bars=12,
        description_vi="Khi phiên trước có biên độ H-L hẹp nhất trong N phiên, sự phá vỡ đỉnh/đáy của chính nó kích hoạt sóng giãn nở.",
        pitfalls_vi="Nhạy với phiên nghỉ lễ hoặc giao dịch ảm đạm giả tạo.",
        tags=("price_action", "nr7", "compression"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        n = int(params["nr_window"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        close = df["close"].astype("float64")
        rng = high - low
        is_nr = (rng <= rng.rolling(n, min_periods=n).min()) & (rng > EPS)
        prev_nr = is_nr.shift(1, fill_value=False)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[prev_nr & (close > high.shift(1))] = 1
        sig[prev_nr & (close < low.shift(1))] = -1
        return sig


@register_model
class InsideBarFakeyModel(BaseTechnicalModel):
    """Inside Bar Mother-Bar Breakout."""

    metadata = ModelMetadata(
        model_id="PA_INSIDE_BAR_FAKEY",
        school_id=S08_PRICE_ACTION,
        name="Inside Bar Breakout",
        name_vi="Phá Vỡ Nến Mẹ Inside Bar",
        category="structure",
        formula_summary="High_{t-1} <= High_{t-2} & Low_{t-1} >= Low_{t-2} -> break Mother High/Low",
        default_params={"trend_window": 20},
        param_grid=({"trend_window": 10}, {"trend_window": 20}, {"trend_window": 30}),
        literature_ref="Murphy (1999) Ch. 12 Harami/Inside Day; Bennett Price Action",
        warmup_bars=25,
        description_vi="Nến lọt lòng Inside Bar phản ánh vùng cân bằng tạm thời; phá vỡ thuận xu hướng xác nhận tiếp diễn.",
        pitfalls_vi="Nhiều pha quét hai đầu quanh vùng giá mở cửa ATC.",
        tags=("price_action", "inside_bar"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        tw = int(params["trend_window"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        close = df["close"].astype("float64")
        ma = sma(close, tw)
        inside_prev = (high.shift(1) <= high.shift(2)) & (low.shift(1) >= low.shift(2))
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(inside_prev & (close > high.shift(2)) & (close > ma)).fillna(False)] = 1
        sig[(inside_prev & (close < low.shift(2)) & (close < ma)).fillna(False)] = -1
        return sig


@register_model
class MarketStructureBosModel(BaseTechnicalModel):
    """Causal Market Structure Break of Structure (BOS)."""

    metadata = ModelMetadata(
        model_id="PA_SWING_BOS",
        school_id=S08_PRICE_ACTION,
        name="Market Structure Break (BOS)",
        name_vi="Phá Vỡ Cấu Trúc Đỉnh/Đáy (Market Structure BOS)",
        category="structure",
        formula_summary="Close_t breaks latest causally-confirmed pivot High (+1) or Low (-1)",
        default_params={"left": 3, "right": 3},
        param_grid=({"left": 3, "right": 3}, {"left": 5, "right": 5}, {"left": 7, "right": 5}),
        literature_ref="Dow Theory Murphy (1999) Ch. 2; Wyckoff Market Structure",
        warmup_bars=20,
        description_vi="Cập nhật cấu trúc HH/HL và LH/LL thuần túy dựa trên đỉnh/đáy xoay đã khóa nhân quả (chờ right nến).",
        pitfalls_vi="Nếu không chờ `right` nến xác nhận thì kết quả backtest bị ảo giác lookahead nặng.",
        tags=("price_action", "market_structure", "bos"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        left = int(params["left"])
        right = int(params["right"])
        ph, pl = causal_confirmed_pivots(df["high"], df["low"], left=left, right=right)
        last_swing_high = ph.ffill()
        last_swing_low = pl.ffill()
        close = df["close"].astype("float64")
        prev_c = close.shift(1)
        bull = (close > last_swing_high) & (prev_c <= last_swing_high.shift(1))
        bear = (close < last_swing_low) & (prev_c >= last_swing_low.shift(1))
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bull.fillna(False)] = 1
        sig[bear.fillna(False)] = -1
        return sig


@register_model
class OpeningGapFadeModel(BaseTechnicalModel):
    """Opening Gap Mean-Reversion / Continuation Filter."""

    metadata = ModelMetadata(
        model_id="PA_GAP_FILL_FADE",
        school_id=S08_PRICE_ACTION,
        name="Opening Gap Reversion vs Breakaway",
        name_vi="Xử Lý Khoảng Trống Giá (Gap Fill & Reversal)",
        category="structure",
        formula_summary="|Open_t - Close_{t-1}| >= gap_atr*ATR_{t-1} -> fade vs close confirmation",
        default_params={"gap_atr": 0.9},
        param_grid=({"gap_atr": 0.75}, {"gap_atr": 0.9}, {"gap_atr": 1.2}),
        literature_ref="Murphy (1999) Ch. 4 Price Gaps (Common/Breakaway/Exhaustion)",
        warmup_bars=20,
        description_vi="Đo phản ứng lấp gap hay giữ gap vào cuối phiên khi ATO tạo khoảng trống vượt ngưỡng ATR.",
        pitfalls_vi="Gap do chia cổ tức/phát hành thêm nếu chưa điều chỉnh sẽ gây tín hiệu nhiễu giả.",
        tags=("price_action", "gap"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        ga = float(params["gap_atr"])
        o = df["open"].astype("float64")
        c = df["close"].astype("float64")
        pc = c.shift(1)
        prev_atr = atr(df, 14).shift(1).clip(lower=EPS)
        gap_up = (o - pc) >= ga * prev_atr
        gap_down = (pc - o) >= ga * prev_atr

        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[(gap_down & (c > o) & (c > pc * 0.995)).fillna(False)] = 1
        sig[(gap_up & (c < o) & (c < pc * 1.005)).fillna(False)] = -1
        return sig


@register_model
class SupportResistanceBounceModel(BaseTechnicalModel):
    """Osler (2000) Horizontal Key Support/Resistance Bounce."""

    metadata = ModelMetadata(
        model_id="PA_SUPPORT_RESISTANCE_BOUNCE",
        school_id=S08_PRICE_ACTION,
        name="Horizontal Support / Resistance Bounce",
        name_vi="Bật Nảy Vùng Hỗ Trợ / Kháng Cự Ngang (Osler)",
        category="structure",
        formula_summary="Low tests causal rolling 60-bar Support within zone & closes higher (+1); Resistance rejection (-1)",
        default_params={"window": 60, "zone_pct": 0.015},
        param_grid=(
            {"window": 40, "zone_pct": 0.015},
            {"window": 60, "zone_pct": 0.015},
            {"window": 90, "zone_pct": 0.02},
        ),
        literature_ref="Osler (2000) FRBNY Support for Resistance; Murphy (1999) Ch. 4",
        warmup_bars=65,
        description_vi="Kiểm định hiệu lực bật nảy tại vùng đáy/đỉnh lịch sử trượt N phiên theo bằng chứng thực nghiệm của Osler.",
        pitfalls_vi="Khi xu hướng gãy mạnh, vùng hỗ trợ cũ nhanh chóng chuyển hóa thành vùng bán xả.",
        tags=("price_action", "support_resistance", "osler"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["window"])
        zp = float(params["zone_pct"])
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        open_p = df["open"].astype("float64")
        close = df["close"].astype("float64")

        support = low.shift(2).rolling(w, min_periods=w).min()
        resist = high.shift(2).rolling(w, min_periods=w).max()

        bounce_sup = (low <= support * (1.0 + zp)) & (close > support) & (close > open_p) & (close.shift(1) <= support * (1.0 + 2 * zp))
        reject_res = (high >= resist * (1.0 - zp)) & (close < resist) & (close < open_p) & (close.shift(1) >= resist * (1.0 - 2 * zp))

        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bounce_sup.fillna(False)] = 1
        sig[reject_res.fillna(False)] = -1
        return sig
