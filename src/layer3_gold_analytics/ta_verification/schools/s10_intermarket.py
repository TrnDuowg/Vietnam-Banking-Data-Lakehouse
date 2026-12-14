"""School 10: Intermarket & Cross-Stock Banking Models (2 causal models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S10_INTERMARKET, BaseTechnicalModel, register_model
from ._primitives import EPS, safe_div, sma


def _resolve_benchmark_series(df: pd.DataFrame, context: dict[str, pd.DataFrame] | None, col: str, fallback: pd.Series) -> pd.Series:
    """Resolve aligned cross-stock benchmark series from context or column with safe fallback."""
    if col in df.columns:
        return df[col].astype("float64")
    if context and col in context:
        ctx_val = context[col]
        if isinstance(ctx_val, pd.DataFrame) and "close" in ctx_val.columns:
            aligned = ctx_val["close"].reindex(df.index).ffill()
            return aligned.astype("float64")
        if isinstance(ctx_val, pd.Series):
            return ctx_val.reindex(df.index).ffill().astype("float64")
    return fallback


@register_model
class SectorRelativeStrengthModel(BaseTechnicalModel):
    """JdK / Mansfield Relative Strength Rotation vs VN Banking Sector Index."""

    metadata = ModelMetadata(
        model_id="INTER_SECTOR_RS_MOMENTUM",
        school_id=S10_INTERMARKET,
        name="Sector Relative Strength Momentum (JdK RS)",
        name_vi="Sức Mạnh Tương Quan Ngành Ngân Hàng (JdK RS-Ratio)",
        category="intermarket",
        formula_summary="RS_t = Close_t / SectorIdx_t; RS_Ratio = 100 * SMA(RS, 10) / SMA(RS, 40)",
        default_params={"short": 10, "long": 40, "slope_len": 5},
        param_grid=(
            {"short": 10, "long": 30, "slope_len": 5},
            {"short": 10, "long": 40, "slope_len": 5},
            {"short": 15, "long": 50, "slope_len": 5},
        ),
        literature_ref="Murphy (1999) Intermarket Relative Strength; de Kempenaer RRG",
        warmup_bars=50,
        requires_cross_stock=True,
        description_vi="Đo cổ phiếu ngân hàng nào đang xoay sang góc phần tư Leading (RS > 100 và Momentum > 100) so với Chỉ số ngành.",
        pitfalls_vi="Sức mạnh tương đối cao không bảo vệ danh mục khi toàn ngành ngân hàng sụt giảm hệ thống.",
        tags=("intermarket", "rrg", "relative_strength"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        close = df["close"].astype("float64")
        bench = _resolve_benchmark_series(df, context, "sector_index", sma(close, 50).fillna(close))
        rs = safe_div(close, bench.clip(lower=EPS), fill=1.0)
        s_len = int(params["short"])
        l_len = int(params["long"])
        rs_fast = sma(rs, s_len)
        rs_slow = sma(rs, l_len)
        rs_ratio = 100.0 * safe_div(rs_fast, rs_slow.clip(lower=EPS), fill=1.0)
        rs_mom = rs_ratio - rs_ratio.shift(int(params["slope_len"]))

        leading = (rs_ratio > 100.0) & (rs_mom > 0.0)
        lagging = (rs_ratio < 100.0) & (rs_mom < 0.0)
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[leading & ~leading.shift(1, fill_value=False)] = 1
        sig[lagging & ~lagging.shift(1, fill_value=False)] = -1
        return sig


@register_model
class Big4LeadLagCatchupModel(BaseTechnicalModel):
    """Lo & MacKinlay (1990) Big-4 Bank Bellwether Lead-Lag Spillover."""

    metadata = ModelMetadata(
        model_id="INTER_BIG4_LEAD_LAG",
        school_id=S10_INTERMARKET,
        name="Big-4 Lead-Lag Spillover",
        name_vi="Hiệu Ứng Dẫn Dắt Liên Cổ Phiếu Nhóm Big 4",
        category="intermarket",
        formula_summary="3d CumRet(Big4) >= thr while target bank lags (<0.4 * Big4) -> catch-up +1",
        default_params={"lag_window": 3, "big4_thr": 0.025},
        param_grid=(
            {"lag_window": 3, "big4_thr": 0.02},
            {"lag_window": 3, "big4_thr": 0.025},
            {"lag_window": 5, "big4_thr": 0.035},
        ),
        literature_ref="Lo & MacKinlay (1990) RFS Lead-Lag Contagion; Murphy (1999) Intermarket",
        warmup_bars=15,
        requires_cross_stock=True,
        description_vi="Kiểm chứng hiệu ứng lan tỏa chậm từ nhóm dẫn dắt Big 4 (VCB, BID, CTG) sang các ngân hàng vốn hóa vừa/nhỏ.",
        pitfalls_vi="Có thể thất bại nếu cổ phiếu chạy sau đang chịu tin xấu riêng (nợ xấu/tăng vốn bất lợi).",
        tags=("intermarket", "lead_lag", "big4"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        w = int(params["lag_window"])
        thr = float(params["big4_thr"])
        close = df["close"].astype("float64")
        big4 = _resolve_benchmark_series(df, context, "big4_index", close)

        big4_ret = safe_div(big4 - big4.shift(w), big4.shift(w).clip(lower=EPS), fill=0.0)
        stock_ret = safe_div(close - close.shift(w), close.shift(w).clip(lower=EPS), fill=0.0)
        spread = big4_ret - stock_ret

        bull = (big4_ret >= thr) & (stock_ret < 0.4 * big4_ret) & (spread >= 0.01)
        bear = (big4_ret <= -thr) & (stock_ret > 0.4 * big4_ret) & (spread <= -0.01)

        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bull & ~bull.shift(1, fill_value=False)] = 1
        sig[bear & ~bear.shift(1, fill_value=False)] = -1
        return sig
