"""School 07: Classical Chart Patterns via Causal NW Kernel & Extrema (9 models)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..registry import ModelMetadata, S07_CHART_PATTERN, BaseTechnicalModel, register_model
from ._primitives import EPS, atr, causal_nadaraya_watson, sma


def _causal_smoothed_extrema_sequence(
    close: pd.Series,
    nw_window: int = 35,
    nw_bw: float = 4.0,
    lr: int = 3,
) -> tuple[np.ndarray, list[list[tuple[int, str, float]]]]:
    """Build bar-by-bar confirmed alternating local extrema sequence on causal NW curve.

    At bar ``t``, extrema confirmed at ``k = t - lr`` enter the causal deque only
    once ``t >= k + lr``. Returns ``(close_arr, history_at_t)`` where each bar ``t``
    has a lightweight tuple snapshot only when a new extremum confirms, else empty.
    For memory/CPU speed, callers iterate cleanly over ``extrema`` events.
    """
    sm = causal_nadaraya_watson(close, window=nw_window, bandwidth=nw_bw).to_numpy(dtype=np.float64)
    c = close.to_numpy(dtype=np.float64)
    n = len(c)
    events: list[tuple[int, int, str, float]] = []
    win = 2 * lr + 1
    if n < nw_window + win:
        return c, []
    w_sm = np.lib.stride_tricks.sliding_window_view(sm, win)
    finite_mask = np.all(np.isfinite(w_sm), axis=1)
    w_max = np.max(w_sm, axis=1)
    w_min = np.min(w_sm, axis=1)
    center = w_sm[:, lr]
    peak_mask = finite_mask & (center == w_max) & (np.sum(w_sm == w_max[:, None], axis=1) == 1)
    trough_mask = finite_mask & (center == w_min) & (np.sum(w_sm == w_min[:, None], axis=1) == 1)

    for rel_i in np.flatnonzero(peak_mask | trough_mask):
        t = int(rel_i + 2 * lr)
        if t < nw_window + win:
            continue
        k = t - lr
        if peak_mask[rel_i]:
            if not events or events[-1][2] != "P":
                events.append((t, k, "P", float(c[k])))
            elif float(c[k]) > events[-1][3]:
                events[-1] = (t, k, "P", float(c[k]))
        elif trough_mask[rel_i]:
            if not events or events[-1][2] != "T":
                events.append((t, k, "T", float(c[k])))
            elif float(c[k]) < events[-1][3]:
                events[-1] = (t, k, "T", float(c[k]))
    grouped: list[list[tuple[int, str, float]]] = [[] for _ in range(n)]
    for t_conf, k_idx, kind, price in events:
        grouped[t_conf].append((k_idx, kind, price))
    return c, grouped


def _scan_5_extrema_breakout(
    df: pd.DataFrame,
    nw_window: int,
    nw_bw: float,
    lr: int,
    bull_matcher: Any,
    bear_matcher: Any,
    max_wait_bars: int = 35,
) -> pd.Series:
    """Shared causal scanner: match 5 confirmed extrema and emit ONLY at neckline break."""
    c, grouped = _causal_smoothed_extrema_sequence(df["close"], nw_window=nw_window, nw_bw=nw_bw, lr=lr)
    n = len(c)
    sig = np.zeros(n, dtype=np.int8)
    if not grouped:
        return pd.Series(sig, index=df.index, dtype="int8")

    extrema: list[tuple[int, str, float]] = []
    pending_bull: tuple[int, float] | None = None
    pending_bear: tuple[int, float] | None = None

    for t in range(n):
        if grouped[t]:
            for item in grouped[t]:
                extrema.append(item)
            if len(extrema) >= 5:
                e5 = extrema[-5:]
                b_lvl = bull_matcher(e5)
                if b_lvl is not None:
                    pending_bull = (t + max_wait_bars, float(b_lvl))
                s_lvl = bear_matcher(e5)
                if s_lvl is not None:
                    pending_bear = (t + max_wait_bars, float(s_lvl))

        if pending_bull is not None:
            exp, lvl = pending_bull
            if t > exp:
                pending_bull = None
            elif c[t] > lvl and c[t - 1] <= lvl:
                sig[t] = 1
                pending_bull = None
        if pending_bear is not None:
            exp, lvl = pending_bear
            if t > exp:
                pending_bear = None
            elif c[t] < lvl and c[t - 1] >= lvl:
                sig[t] = -1
                pending_bear = None

    return pd.Series(sig, index=df.index, dtype="int8")


@register_model
class HeadAndShouldersModel(BaseTechnicalModel):
    """Lo, Mamaysky & Wang (2000) Head-and-Shoulders & Inverse H&S."""

    metadata = ModelMetadata(
        model_id="PAT_HEAD_SHOULDERS",
        school_id=S07_CHART_PATTERN,
        name="Head & Shoulders / Inverse H&S",
        name_vi="Mô Hình Vai-Đầu-Vai & Vai-Đầu-Vai Ngược",
        category="pattern",
        formula_summary="Causal NW extrema E1..E5: E3 > E1,E5 & |E1-E5|<=tol, break neckline (E2,E4)",
        default_params={"nw_window": 35, "nw_bw": 4.0, "lr": 3, "tol": 0.035},
        param_grid=(
            {"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.035},
            {"nw_window": 35, "nw_bw": 4.0, "lr": 3, "tol": 0.035},
            {"nw_window": 45, "nw_bw": 5.0, "lr": 4, "tol": 0.045},
        ),
        literature_ref="Lo, Mamaysky & Wang (2000) JF; Bulkowski (thepatternsite.com) H&S Bottom #3",
        warmup_bars=45,
        description_vi="Định nghĩa toán học 5 điểm cực trị trên đường Nadaraya-Watson nhân quả; chỉ kích hoạt khi giá phá viền cổ.",
        pitfalls_vi="Mẫu hình lớn cần cửa sổ dài và chịu trễ `lr` nến để xác nhận vai phải hoàn toàn không vẽ lại.",
        tags=("chart_pattern", "lo_mamaysky_wang", "head_shoulders"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        tol = float(params["tol"])

        def _bull(e: list[tuple[int, str, float]]) -> float | None:
            kinds = "".join(x[1] for x in e)
            if kinds != "TPTPT":
                return None
            t1, p2, t3, p4, t5 = [x[2] for x in e]
            avg_sh = 0.5 * (t1 + t5)
            if t3 < t1 and t3 < t5 and abs(t1 - t5) / max(avg_sh, EPS) <= tol:
                return max(p2, p4)
            return None

        def _bear(e: list[tuple[int, str, float]]) -> float | None:
            kinds = "".join(x[1] for x in e)
            if kinds != "PTPTP":
                return None
            p1, t2, p3, t4, p5 = [x[2] for x in e]
            avg_sh = 0.5 * (p1 + p5)
            if p3 > p1 and p3 > p5 and abs(p1 - p5) / max(avg_sh, EPS) <= tol:
                return min(t2, t4)
            return None

        return _scan_5_extrema_breakout(
            df, int(params["nw_window"]), float(params["nw_bw"]), int(params["lr"]), _bull, _bear
        )


@register_model
class DoubleTopBottomModel(BaseTechnicalModel):
    """Bulkowski Double Bottom (W) & Double Top (M) Breakout."""

    metadata = ModelMetadata(
        model_id="PAT_DOUBLE_TOP_BOTTOM",
        school_id=S07_CHART_PATTERN,
        name="Double Top (M) & Double Bottom (W)",
        name_vi="Mô Hình Hai Đỉnh (M) / Hai Đáy (W)",
        category="pattern",
        formula_summary="2 extrema within tol separated by opposite pivot; triggers ONLY on breakout past center pivot",
        default_params={"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.03},
        param_grid=(
            {"nw_window": 25, "nw_bw": 3.0, "lr": 3, "tol": 0.025},
            {"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.03},
            {"nw_window": 40, "nw_bw": 4.5, "lr": 3, "tol": 0.04},
        ),
        literature_ref="Bulkowski (thepatternsite.com) Double Bottom/Top; Murphy (1999) Ch. 5",
        warmup_bars=40,
        description_vi="Theo Bulkowski, mô hình Hai Đáy chỉ thực sự hoàn thành và đạt hiệu suất tốt khi giá vượt đỉnh giữa W.",
        pitfalls_vi="Mua sớm tại đáy thứ hai trước khi phá đỉnh giữa đối mặt tỷ lệ thất bại >55%.",
        tags=("chart_pattern", "double_bottom", "bulkowski"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        tol = float(params["tol"])

        def _bull(e: list[tuple[int, str, float]]) -> float | None:
            e3 = e[-3:]
            if "".join(x[1] for x in e3) != "TPT":
                return None
            t1, p2, t3 = [x[2] for x in e3]
            avg_t = 0.5 * (t1 + t3)
            if abs(t1 - t3) / max(avg_t, EPS) <= tol and p2 > avg_t * 1.025:
                return p2
            return None

        def _bear(e: list[tuple[int, str, float]]) -> float | None:
            e3 = e[-3:]
            if "".join(x[1] for x in e3) != "PTP":
                return None
            p1, t2, p3 = [x[2] for x in e3]
            avg_p = 0.5 * (p1 + p3)
            if abs(p1 - p3) / max(avg_p, EPS) <= tol and t2 < avg_p * 0.975:
                return t2
            return None

        return _scan_5_extrema_breakout(
            df, int(params["nw_window"]), float(params["nw_bw"]), int(params["lr"]), _bull, _bear
        )


@register_model
class TripleTopBottomModel(BaseTechnicalModel):
    """Triple Bottom & Triple Top 5-Extrema Breakout."""

    metadata = ModelMetadata(
        model_id="PAT_TRIPLE_TOP_BOTTOM",
        school_id=S07_CHART_PATTERN,
        name="Triple Top & Triple Bottom",
        name_vi="Mô Hình Ba Đỉnh / Ba Đáy",
        category="pattern",
        formula_summary="E1, E3, E5 within tolerance band; breakout past intervening extreme level",
        default_params={"nw_window": 35, "nw_bw": 4.0, "lr": 3, "tol": 0.035},
        param_grid=(
            {"nw_window": 35, "nw_bw": 4.0, "lr": 3, "tol": 0.03},
            {"nw_window": 40, "nw_bw": 4.5, "lr": 3, "tol": 0.04},
        ),
        literature_ref="Bulkowski (thepatternsite.com) Triple Bottom/Top; Murphy (1999) Ch. 5",
        warmup_bars=45,
        description_vi="Ba lần kiểm định vùng hỗ trợ/kháng cự tương đồng và bứt phá dứt khoát qua trần/sàn trung gian.",
        pitfalls_vi="Mẫu hình khá hiếm trên khung ngày, cỡ mẫu kiểm định có thể thấp trên mã niêm yết muộn.",
        tags=("chart_pattern", "triple"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        tol = float(params["tol"])

        def _bull(e: list[tuple[int, str, float]]) -> float | None:
            if "".join(x[1] for x in e) != "TPTPT":
                return None
            t1, p2, t3, p4, t5 = [x[2] for x in e]
            mean_t = (t1 + t3 + t5) / 3.0
            if max(abs(t1 - mean_t), abs(t3 - mean_t), abs(t5 - mean_t)) / max(mean_t, EPS) <= tol:
                return max(p2, p4)
            return None

        def _bear(e: list[tuple[int, str, float]]) -> float | None:
            if "".join(x[1] for x in e) != "PTPTP":
                return None
            p1, t2, p3, t4, p5 = [x[2] for x in e]
            mean_p = (p1 + p3 + p5) / 3.0
            if max(abs(p1 - mean_p), abs(p3 - mean_p), abs(p5 - mean_p)) / max(mean_p, EPS) <= tol:
                return min(t2, t4)
            return None

        return _scan_5_extrema_breakout(
            df, int(params["nw_window"]), float(params["nw_bw"]), int(params["lr"]), _bull, _bear
        )


@register_model
class BroadeningPatternModel(BaseTechnicalModel):
    """Broadening Top & Bottom (Megaphone) Breakout."""

    metadata = ModelMetadata(
        model_id="PAT_BROADENING",
        school_id=S07_CHART_PATTERN,
        name="Broadening Top / Bottom (Megaphone)",
        name_vi="Mô Hình Loa Kèn Mở Rộng (Broadening)",
        category="pattern",
        formula_summary="E1<E3<E5 peaks AND E2>E4 troughs (expanding bounds) -> breakout signal",
        default_params={"nw_window": 35, "nw_bw": 4.0, "lr": 3},
        param_grid=(
            {"nw_window": 30, "nw_bw": 3.5, "lr": 3},
            {"nw_window": 35, "nw_bw": 4.0, "lr": 3},
        ),
        literature_ref="Lo, Mamaysky & Wang (2000) BTOP/BBOT; Bulkowski (thepatternsite.com)",
        warmup_bars=45,
        description_vi="Biên độ dao động mở rộng dần với đỉnh sau cao hơn đỉnh trước và đáy sau thấp hơn đáy trước.",
        pitfalls_vi="Thường phản ánh tâm lý phân hóa/cảm xúc cực đoan, dễ quay đầu quét thanh khoản.",
        tags=("chart_pattern", "lo_mamaysky_wang", "broadening"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        def _bull(e: list[tuple[int, str, float]]) -> float | None:
            if "".join(x[1] for x in e) != "TPTPT":
                return None
            t1, p2, t3, p4, t5 = [x[2] for x in e]
            if t1 > t3 > t5 and p4 > p2:
                return p4
            return None

        def _bear(e: list[tuple[int, str, float]]) -> float | None:
            if "".join(x[1] for x in e) != "PTPTP":
                return None
            p1, t2, p3, t4, p5 = [x[2] for x in e]
            if p1 < p3 < p5 and t4 < t2:
                return t4
            return None

        return _scan_5_extrema_breakout(
            df, int(params["nw_window"]), float(params["nw_bw"]), int(params["lr"]), _bull, _bear
        )


@register_model
class RectangleBoxModel(BaseTechnicalModel):
    """Lo et al. (2000) Rectangle Horizontal Trading Range Breakout."""

    metadata = ModelMetadata(
        model_id="PAT_RECTANGLE_BOX",
        school_id=S07_CHART_PATTERN,
        name="Rectangle Box Breakout",
        name_vi="Mô Hình Hộp Chữ Nhật (Darvas / Rectangle)",
        category="pattern",
        formula_summary="Flat tops & flat bottoms within tol -> close breakout past ceiling/floor",
        default_params={"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.025},
        param_grid=(
            {"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.02},
            {"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.03},
        ),
        literature_ref="Lo, Mamaysky & Wang (2000) RTOP/RBOT; Murphy (1999) Ch. 6",
        warmup_bars=40,
        description_vi="Vùng tích lũy đi ngang với kháng cự và hỗ trợ song song trước khi phá hộp.",
        pitfalls_vi="Nhạy với hiện tượng bull-trap vượt đỉnh hộp rồi đóng nến cụt đầu.",
        tags=("chart_pattern", "rectangle", "lo_mamaysky_wang"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        tol = float(params["tol"])

        def _is_box(e: list[tuple[int, str, float]]) -> tuple[float, float] | None:
            e4 = e[-4:]
            peaks = [x[2] for x in e4 if x[1] == "P"]
            troughs = [x[2] for x in e4 if x[1] == "T"]
            if len(peaks) < 2 or len(troughs) < 2:
                return None
            p_mean = float(np.mean(peaks))
            t_mean = float(np.mean(troughs))
            if (
                abs(peaks[-1] - peaks[-2]) / max(p_mean, EPS) <= tol
                and abs(troughs[-1] - troughs[-2]) / max(t_mean, EPS) <= tol
                and p_mean > t_mean * 1.02
            ):
                return max(peaks), min(troughs)
            return None

        def _bull(e: list[tuple[int, str, float]]) -> float | None:
            res = _is_box(e)
            return res[0] if res is not None else None

        def _bear(e: list[tuple[int, str, float]]) -> float | None:
            res = _is_box(e)
            return res[1] if res is not None else None

        return _scan_5_extrema_breakout(
            df, int(params["nw_window"]), float(params["nw_bw"]), int(params["lr"]), _bull, _bear
        )


@register_model
class SymmetricTriangleModel(BaseTechnicalModel):
    """Symmetric Converging Triangle Breakout."""

    metadata = ModelMetadata(
        model_id="PAT_SYMMETRIC_TRIANGLE",
        school_id=S07_CHART_PATTERN,
        name="Symmetric Triangle Breakout",
        name_vi="Mô Hình Tam Giác Cân (Hội Tụ)",
        category="pattern",
        formula_summary="Descending peaks (P_last < P_prev) AND ascending troughs (T_last > T_prev)",
        default_params={"nw_window": 30, "nw_bw": 3.5, "lr": 3},
        param_grid=(
            {"nw_window": 25, "nw_bw": 3.0, "lr": 3},
            {"nw_window": 30, "nw_bw": 3.5, "lr": 3},
        ),
        literature_ref="Lo, Mamaysky & Wang (2000) TTOP/TBOT; Murphy (1999) Ch. 6",
        warmup_bars=40,
        description_vi="Biên độ co hẹp dần theo dạng tam giác hội tụ phản ánh thế giằng co trước cú bùng nổ định hướng.",
        pitfalls_vi="Breakout sát đỉnh nhọn tam giác thường yếu và hay quay lại test cạnh.",
        tags=("chart_pattern", "triangle", "lo_mamaysky_wang"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        def _conv(e: list[tuple[int, str, float]]) -> tuple[float, float] | None:
            e4 = e[-4:]
            peaks = [x[2] for x in e4 if x[1] == "P"]
            troughs = [x[2] for x in e4 if x[1] == "T"]
            if len(peaks) >= 2 and len(troughs) >= 2 and peaks[-1] < peaks[-2] and troughs[-1] > troughs[-2]:
                return peaks[-1], troughs[-1]
            return None

        return _scan_5_extrema_breakout(
            df,
            int(params["nw_window"]),
            float(params["nw_bw"]),
            int(params["lr"]),
            lambda e: res[0] if (res := _conv(e)) is not None else None,
            lambda e: res[1] if (res := _conv(e)) is not None else None,
        )


@register_model
class AscDescTriangleModel(BaseTechnicalModel):
    """Ascending & Descending Triangle Directional Breakout."""

    metadata = ModelMetadata(
        model_id="PAT_ASC_DESC_TRIANGLE",
        school_id=S07_CHART_PATTERN,
        name="Ascending / Descending Triangle",
        name_vi="Mô Hình Tam Giác Tăng / Tam Giác Giảm",
        category="pattern",
        formula_summary="Flat resistance + rising lows (+1 on high break); flat support + falling highs (-1 on low break)",
        default_params={"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.025},
        param_grid=(
            {"nw_window": 30, "nw_bw": 3.5, "lr": 3, "tol": 0.025},
            {"nw_window": 35, "nw_bw": 4.0, "lr": 3, "tol": 0.03},
        ),
        literature_ref="Bulkowski (thepatternsite.com) Ascending/Descending Triangle; Murphy (1999) Ch. 6",
        warmup_bars=40,
        description_vi="Bên mua ép dần lên ngưỡng kháng cự phẳng (Tam giác tăng) hoặc bên bán đè đỉnh xuống hỗ trợ phẳng (Tam giác giảm).",
        pitfalls_vi="Thất bại khi thanh khoản phiên breakout thấp hơn trung bình 20 phiên.",
        tags=("chart_pattern", "triangle", "bulkowski"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        tol = float(params["tol"])

        def _bull(e: list[tuple[int, str, float]]) -> float | None:
            e4 = e[-4:]
            peaks = [x[2] for x in e4 if x[1] == "P"]
            troughs = [x[2] for x in e4 if x[1] == "T"]
            if (
                len(peaks) >= 2
                and len(troughs) >= 2
                and abs(peaks[-1] - peaks[-2]) / max(peaks[-1], EPS) <= tol
                and troughs[-1] > troughs[-2] * 1.005
            ):
                return max(peaks[-1], peaks[-2])
            return None

        def _bear(e: list[tuple[int, str, float]]) -> float | None:
            e4 = e[-4:]
            peaks = [x[2] for x in e4 if x[1] == "P"]
            troughs = [x[2] for x in e4 if x[1] == "T"]
            if (
                len(peaks) >= 2
                and len(troughs) >= 2
                and abs(troughs[-1] - troughs[-2]) / max(troughs[-1], EPS) <= tol
                and peaks[-1] < peaks[-2] * 0.995
            ):
                return min(troughs[-1], troughs[-2])
            return None

        return _scan_5_extrema_breakout(
            df, int(params["nw_window"]), float(params["nw_bw"]), int(params["lr"]), _bull, _bear
        )


@register_model
class BullBearFlagModel(BaseTechnicalModel):
    """High & Tight Bull / Bear Flag Continuation Breakout (Bulkowski Rank #1)."""

    metadata = ModelMetadata(
        model_id="PAT_BULL_BEAR_FLAG",
        school_id=S07_CHART_PATTERN,
        name="High-Tight Bull / Bear Flag",
        name_vi="Mô Hình Cờ Đuôi Nheo / Cờ Tăng (Flag Breakout)",
        category="pattern",
        formula_summary="Strong pole impulse (ret >= pole_atr*ATR) -> tight <=10-bar pause -> breakout",
        default_params={"pole_bars": 8, "flag_bars": 7, "pole_atr_mult": 3.0},
        param_grid=(
            {"pole_bars": 8, "flag_bars": 6, "pole_atr_mult": 2.5},
            {"pole_bars": 8, "flag_bars": 7, "pole_atr_mult": 3.0},
            {"pole_bars": 10, "flag_bars": 8, "pole_atr_mult": 3.5},
        ),
        literature_ref="Bulkowski (thepatternsite.com) High & Tight Flag Rank #1; Murphy (1999) Ch. 6",
        warmup_bars=30,
        description_vi="Nhịp tăng dựng đứng (cán cờ) theo sau bởi vùng tích lũy biên hẹp khối lượng giảm rồi tiếp diễn phá đỉnh cờ.",
        pitfalls_vi="Trên thị trường T+2.5, cờ quá ngắn dễ chỉ là nhịp phân phối đỉnh.",
        tags=("chart_pattern", "flag", "bulkowski"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        pb = int(params["pole_bars"])
        fb = int(params["flag_bars"])
        pm = float(params["pole_atr_mult"])
        close = df["close"].astype("float64")
        high = df["high"].astype("float64")
        low = df["low"].astype("float64")
        atr_val = atr(df, 14)

        pole_move = close.shift(fb) - close.shift(fb + pb)
        flag_high = high.shift(1).rolling(fb, min_periods=fb).max()
        flag_low = low.shift(1).rolling(fb, min_periods=fb).min()
        flag_range = flag_high - flag_low
        tight_flag = flag_range <= 2.5 * atr_val.shift(1)

        bull_flag = (pole_move >= pm * atr_val.shift(fb)) & tight_flag & (close > flag_high) & (close.shift(1) <= flag_high.shift(1))
        bear_flag = (pole_move <= -pm * atr_val.shift(fb)) & tight_flag & (close < flag_low) & (close.shift(1) >= flag_low.shift(1))
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[bull_flag.fillna(False)] = 1
        sig[bear_flag.fillna(False)] = -1
        return sig


@register_model
class CupHandleRoundingModel(BaseTechnicalModel):
    """Causal U-Shape Rounding Bottom / Cup-and-Handle Rim Breakout."""

    metadata = ModelMetadata(
        model_id="PAT_CUP_HANDLE_ROUNDING",
        school_id=S07_CHART_PATTERN,
        name="Cup & Handle / Rounding Base",
        name_vi="Mô Hình Cốc Tay Cầm / Đáy Vòng Cung",
        category="pattern",
        formula_summary="U-base middle third mean < rim thirds & depth in [8%,38%] -> handle rim breakout",
        default_params={"base_window": 36, "handle_window": 8, "min_depth": 0.08, "max_depth": 0.38},
        param_grid=(
            {"base_window": 30, "handle_window": 6, "min_depth": 0.07, "max_depth": 0.35},
            {"base_window": 36, "handle_window": 8, "min_depth": 0.08, "max_depth": 0.38},
            {"base_window": 48, "handle_window": 10, "min_depth": 0.10, "max_depth": 0.42},
        ),
        literature_ref="O'Neil Cup-with-Handle; Bulkowski (thepatternsite.com) Cup & Handle",
        warmup_bars=55,
        description_vi="Đáy vòng cung hình chữ U sâu 8-38% trong nền giá trung hạn kết hợp tay cầm nông trước khi phá vành cốc.",
        pitfalls_vi="Yêu cầu thị trường chung thuận lợi; phá vỡ giả cao khi vĩ mô thắt chặt.",
        tags=("chart_pattern", "cup_handle", "bulkowski"),
    )

    def compute_raw_signal(self, df: pd.DataFrame, params: dict[str, Any], context: dict[str, pd.DataFrame] | None = None) -> pd.Series:
        bw = int(params["base_window"])
        hw = int(params["handle_window"])
        min_d = float(params["min_depth"])
        max_d = float(params["max_depth"])
        close = df["close"].astype("float64")
        high = df["high"].astype("float64")
        third = max(4, bw // 3)
        third_r = max(4, bw - 2 * third)
        total = bw + hw
        if len(close) <= total + 2:
            return pd.Series(0, index=df.index, dtype="int8")

        left_rim = close.rolling(third, min_periods=third).max().shift(total - third)
        mid_low = close.rolling(third, min_periods=third).min().shift(total - 2 * third)
        right_rim = close.rolling(third_r, min_periods=third_r).max().shift(hw)
        rim = pd.concat([left_rim, right_rim], axis=1).max(axis=1)
        depth = (rim - mid_low) / rim.clip(lower=EPS)
        rim_diff = (left_rim - right_rim).abs() / rim.clip(lower=EPS)

        handle_low = close.rolling(hw, min_periods=hw).min().shift(1)
        handle_high = high.rolling(hw, min_periods=hw).max().shift(1)
        handle_pullback = (right_rim - handle_low) / (rim - mid_low).clip(lower=EPS)

        trig = (
            (depth >= min_d)
            & (depth <= max_d)
            & (rim_diff <= 0.06)
            & (handle_pullback >= 0.05)
            & (handle_pullback <= 0.50)
            & (close > handle_high)
            & (close.shift(1) <= handle_high)
        )
        sig = pd.Series(0, index=df.index, dtype="int8")
        sig[trig.fillna(False)] = 1
        return sig
