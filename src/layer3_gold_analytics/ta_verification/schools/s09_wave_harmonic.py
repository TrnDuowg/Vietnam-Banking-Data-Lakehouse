"""School 09: Wave Structure & Algebraic Fibonacci Harmonics (3 causal models).

Strictly algebraic/ratio-based (no trigonometric calls permitted by repo AST guard).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S09_WAVE_HARMONIC, BaseTechnicalModel, register_model
from ._primitives import EPS, causal_confirmed_pivots


def _pivot_sequence_at_bar(df: pd.DataFrame, left: int, right: int) -> tuple[np.ndarray, list[list[tuple[int, str, float]]]]:
    """Build strictly causal alternating pivot list keyed by confirmation bar ``t``."""
    ph, pl = causal_confirmed_pivots(df["high"], df["low"], left=left, right=right)
    ph_arr = ph.to_numpy(dtype=np.float64)
    pl_arr = pl.to_numpy(dtype=np.float64)
    c = df["close"].to_numpy(dtype=np.float64)
    n = len(c)
    events: list[tuple[int, int, str, float]] = []
    for t in range(n):
        if np.isfinite(ph_arr[t]):
            if not events or events[-1][2] != "P":
                events.append((t, t - right, "P", float(ph_arr[t])))
            elif ph_arr[t] > events[-1][3]:
                events[-1] = (t, t - right, "P", float(ph_arr[t]))
        elif np.isfinite(pl_arr[t]):
            if not events or events[-1][2] != "T":
                events.append((t, t - right, "T", float(pl_arr[t])))
            elif pl_arr[t] < events[-1][3]:
                events[-1] = (t, t - right, "T", float(pl_arr[t]))
    grouped: list[list[tuple[int, str, float]]] = [[] for _ in range(n)]
    for t_conf, k_idx, kind, price in events:
        grouped[t_conf].append((k_idx, kind, price))
    return c, grouped


@register_model
class FibRetracementWaveModel(BaseTechnicalModel):
    """Causal Swing Fibonacci 38.2% - 61.8% Retracement Pullback."""

    metadata = ModelMetadata(
        model_id="WAVE_FIB_RETRACEMENT",
        school_id=S09_WAVE_HARMONIC,
        name="Fibonacci Golden Ratio Pullback",
        name_vi="Hồi Quy Tỷ Lệ Vàng Fibonacci (0.382 - 0.618)",
        category="structure",
        formula_summary="Retrace = (P - T_pullback)/(P - T_origin) in [0.382, 0.618] on confirmed pivots",
        default_params={"left": 4, "right": 4, "fib_min": 0.35, "fib_max": 0.65},
        param_grid=(
            {"left": 3, "right": 3, "fib_min": 0.35, "fib_max": 0.65},
            {"left": 4, "right": 4, "fib_min": 0.35, "fib_max": 0.65},
            {"left": 5, "right": 4, "fib_min": 0.382, "fib_max": 0.618},
        ),
        literature_ref="Murphy (1999) Ch. 13 Fibonacci Retracements",
        warmup_bars=25,
        description_vi="Đo tỷ lệ điều chỉnh của nhịp hồi nằm trong vùng 38.2%-61.8% của con sóng đẩy đã xác nhận nhân quả.",
        pitfalls_vi="Chọn sai điểm neo sóng gốc khiến tỷ lệ Fibonacci mang tính chủ quan cao.",
        tags=("fibonacci", "wave"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        c, grouped = _pivot_sequence_at_bar(df, int(params["left"]), int(params["right"]))
        fmin, fmax = float(params["fib_min"]), float(params["fib_max"])
        n = len(c)
        sig = np.zeros(n, dtype=np.int8)
        pivots: list[tuple[int, str, float]] = []
        for t in range(n):
            if not grouped[t]:
                continue
            pivots.extend(grouped[t])
            if len(pivots) < 3:
                continue
            (_, k1, p1), (_, k2, p2), (_, k3, p3) = pivots[-3:]
            if k1 == "T" and k2 == "P" and k3 == "T" and p2 > p1 * 1.03:
                retrace = (p2 - p3) / max(p2 - p1, EPS)
                if fmin <= retrace <= fmax and c[t] > c[t - 1]:
                    sig[t] = 1
            elif k1 == "P" and k2 == "T" and k3 == "P" and p1 > p2 * 1.03:
                retrace = (p3 - p2) / max(p1 - p2, EPS)
                if fmin <= retrace <= fmax and c[t] < c[t - 1]:
                    sig[t] = -1
        return pd.Series(sig, index=df.index, dtype="int8")


@register_model
class AbcdHarmonicModel(BaseTechnicalModel):
    """Pesavento AB=CD Algebraic Harmonic Completion."""

    metadata = ModelMetadata(
        model_id="WAVE_ABCD_HARMONIC",
        school_id=S09_WAVE_HARMONIC,
        name="Harmonic AB=CD Completion",
        name_vi="Mô Hình Hài Hòa AB=CD (Harmonic Ratios)",
        category="structure",
        formula_summary="BC/AB in [0.55, 0.786] AND CD/AB in [0.90, 1.65] at confirmed D pivot",
        default_params={"left": 3, "right": 3},
        param_grid=({"left": 3, "right": 3}, {"left": 4, "right": 4}),
        literature_ref="Pesavento & Carney Harmonic Ratios; Murphy (1999) Ch. 13",
        warmup_bars=25,
        description_vi="Kiểm định mô hình sóng hài hòa AB=CD tại điểm D đã xác nhận cực trị nhân quả nhằm tránh tự lừa bằng công cụ vẽ tương lai.",
        pitfalls_vi="Nếu không trễ `right` nến xác nhận D, backtest sẽ bị ảo giác bắt đúng đáy tuyệt đối.",
        tags=("harmonic", "abcd", "fibonacci"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        c, grouped = _pivot_sequence_at_bar(df, int(params["left"]), int(params["right"]))
        n = len(c)
        sig = np.zeros(n, dtype=np.int8)
        pivots: list[tuple[int, str, float]] = []
        for t in range(n):
            if not grouped[t]:
                continue
            pivots.extend(grouped[t])
            if len(pivots) < 4:
                continue
            a, b, cp, d = [x[2] for x in pivots[-4:]]
            kinds = "".join(x[1] for x in pivots[-4:])
            ab = abs(b - a)
            bc = abs(cp - b)
            cd = abs(d - cp)
            if ab <= EPS:
                continue
            r_bc = bc / ab
            r_cd = cd / ab
            if 0.55 <= r_bc <= 0.80 and 0.90 <= r_cd <= 1.65:
                if kinds == "PTPT":
                    sig[t] = 1
                elif kinds == "TPTP":
                    sig[t] = -1
        return pd.Series(sig, index=df.index, dtype="int8")


@register_model
class ElliottImpulseWave3Model(BaseTechnicalModel):
    """Causal Wave-1 / Wave-2 -> Wave-3 Breakout Filter."""

    metadata = ModelMetadata(
        model_id="WAVE_ELLIOTT_IMPULSE_FILTER",
        school_id=S09_WAVE_HARMONIC,
        name="Elliott Wave-3 Impulse Breakout",
        name_vi="Sóng Đẩy Elliott Wave-3 (Vượt Đỉnh Wave-1)",
        category="structure",
        formula_summary="Wave 1 (T0->P1) + Higher Low Wave 2 (T2 > T0) -> Close breaks above P1 = Wave 3 (+1)",
        default_params={"left": 4, "right": 3, "max_wait": 30},
        param_grid=({"left": 3, "right": 3, "max_wait": 25}, {"left": 4, "right": 3, "max_wait": 30}),
        literature_ref="Murphy (1999) Ch. 13 Elliott Wave Theory",
        warmup_bars=30,
        description_vi="Mã hóa quy tắc cốt lõi nhất của Elliott (Sóng 2 không phá chân Sóng 1) và kích hoạt khi giá bứt phá khởi phát Sóng 3.",
        pitfalls_vi="Đếm sóng Elliott thủ công vốn có tính đa nghĩa lớn; phiên bản máy chỉ giữ quy tắc xác định đơn trị.",
        tags=("elliott_wave", "structure"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        c, grouped = _pivot_sequence_at_bar(df, int(params["left"]), int(params["right"]))
        n = len(c)
        sig = np.zeros(n, dtype=np.int8)
        pivots: list[tuple[int, str, float]] = []
        max_wait = int(params["max_wait"])
        w3_bull_target: tuple[int, float] | None = None
        w3_bear_target: tuple[int, float] | None = None

        for t in range(n):
            if grouped[t]:
                pivots.extend(grouped[t])
                if len(pivots) >= 3:
                    k_str = "".join(x[1] for x in pivots[-3:])
                    p0, p1, p2 = [x[2] for x in pivots[-3:]]
                    if k_str == "TPT" and p1 > p0 * 1.03 and p2 > p0:
                        w3_bull_target = (t + max_wait, p1)
                    elif k_str == "PTP" and p1 < p0 * 0.97 and p2 < p0:
                        w3_bear_target = (t + max_wait, p1)
            if w3_bull_target is not None:
                exp, lvl = w3_bull_target
                if t > exp:
                    w3_bull_target = None
                elif c[t] > lvl and c[t - 1] <= lvl:
                    sig[t] = 1
                    w3_bull_target = None
            if w3_bear_target is not None:
                exp, lvl = w3_bear_target
                if t > exp:
                    w3_bear_target = None
                elif c[t] < lvl and c[t - 1] >= lvl:
                    sig[t] = -1
                    w3_bear_target = None
        return pd.Series(sig, index=df.index, dtype="int8")
