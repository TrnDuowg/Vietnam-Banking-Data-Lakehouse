"""Whitebox Consensus Banner & Vietnamese Human-Readable Explanation Engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from .registry import CANONICAL_SCHOOLS


@dataclass(frozen=True)
class ConsensusBanner:
    """Anti-snooping weighted signal consensus across all 65 models for latest bar."""

    symbol: str
    timeframe: str
    horizon: int
    total_models: int
    bullish_count: int
    bearish_count: int
    neutral_count: int
    verified_bullish_count: int
    verified_bearish_count: int
    verified_weighted_score: float  # Bounded in [-100, +100]
    regime_label: str
    consensus_label_vi: str
    summary_vi: str
    school_breakdown: list[dict[str, Any]]
    top_bullish_drivers: list[dict[str, Any]]
    top_bearish_drivers: list[dict[str, Any]]


def build_whitebox_consensus(
    symbol: str,
    timeframe: str,
    horizon: int,
    regime_label: str,
    scorecard_rows: pd.DataFrame,
    latest_signals: dict[str, int] | None = None,
) -> ConsensusBanner:
    """Aggregate 65-model Scorecard & latest causal bar signals into Whitebox Consensus."""
    latest_signals = latest_signals or {}
    if scorecard_rows.empty:
        return ConsensusBanner(
            symbol=symbol,
            timeframe=timeframe,
            horizon=horizon,
            total_models=0,
            bullish_count=0,
            bearish_count=0,
            neutral_count=0,
            verified_bullish_count=0,
            verified_bearish_count=0,
            verified_weighted_score=0.0,
            regime_label=regime_label,
            consensus_label_vi="Chưa có dữ liệu kiểm chứng",
            summary_vi="Không đủ lịch sử giá sạch để tổng hợp đồng thuận 65 mô hình.",
            school_breakdown=[],
            top_bullish_drivers=[],
            top_bearish_drivers=[],
        )

    bull_cnt = 0
    bear_cnt = 0
    neut_cnt = 0
    v_bull = 0
    v_bear = 0
    weighted_sum = 0.0
    total_weight = 0.0

    bull_drivers: list[dict[str, Any]] = []
    bear_drivers: list[dict[str, Any]] = []
    school_stats: dict[str, dict[str, Any]] = {
        sid: {
            "school_id": sid,
            "school_code": spec.code,
            "school_name_vi": spec.name_vi,
            "bullish": 0,
            "bearish": 0,
            "neutral": 0,
            "verified_survivors": 0,
        }
        for sid, spec in CANONICAL_SCHOOLS.items()
    }

    for _, row in scorecard_rows.iterrows():
        mid = str(row["model_id"])
        sid = str(row["school_id"])
        sig = int(latest_signals.get(mid, int(row.get("last_signal", 0))))
        badge = str(row.get("verdict_badge", "SNOOPING_NOISE"))
        sharpe = float(row.get("sharpe_annualized", 0.0))
        q_val = float(row.get("fdr_q_value", 1.0))
        exp_bps = float(row.get("expectancy_bps", 0.0))

        # Weight verified survivors heavily, marginal edges lightly, snooping noise minimally
        weight = 3.0 if badge == "VERIFIED_SURVIVOR" else (1.0 if badge == "MARGINAL_EDGE" else 0.15)
        if sig > 0:
            bull_cnt += 1
            if badge == "VERIFIED_SURVIVOR":
                v_bull += 1
            if sid in school_stats:
                school_stats[sid]["bullish"] += 1
            bull_drivers.append(
                {
                    "model_id": mid,
                    "name_vi": str(row.get("name_vi", mid)),
                    "verdict_badge": badge,
                    "sharpe": round(sharpe, 3),
                    "fdr_q_value": round(q_val, 4),
                    "expectancy_bps": round(exp_bps, 1),
                }
            )
        elif sig < 0:
            bear_cnt += 1
            if badge == "VERIFIED_SURVIVOR":
                v_bear += 1
            if sid in school_stats:
                school_stats[sid]["bearish"] += 1
            bear_drivers.append(
                {
                    "model_id": mid,
                    "name_vi": str(row.get("name_vi", mid)),
                    "verdict_badge": badge,
                    "sharpe": round(sharpe, 3),
                    "fdr_q_value": round(q_val, 4),
                    "expectancy_bps": round(exp_bps, 1),
                }
            )
        else:
            neut_cnt += 1
            if sid in school_stats:
                school_stats[sid]["neutral"] += 1

        if badge == "VERIFIED_SURVIVOR" and sid in school_stats:
            school_stats[sid]["verified_survivors"] += 1

        weighted_sum += weight * float(sig)
        total_weight += weight

    score = (100.0 * weighted_sum / total_weight) if total_weight > 0 else 0.0
    if score >= 25.0 and v_bull >= 1:
        label_vi = "Đồng Thuận Tăng Đạt Kiểm Định"
    elif score <= -25.0 and v_bear >= 1:
        label_vi = "Xu Hướng Giảm Đạt Kiểm Định"
    elif bull_cnt > bear_cnt + 5 and v_bull == 0:
        label_vi = "Nhiễu Số Đông (Chưa Có Mô Hình Đạt Kiểm Định)"
    elif bear_cnt > bull_cnt + 5 and v_bear == 0:
        label_vi = "Nhiễu Giảm (Chưa Có Mô Hình Đạt Kiểm Định)"
    else:
        label_vi = "Trung Tính / Cân Bằng"

    bull_drivers.sort(key=lambda d: (d["verdict_badge"] == "VERIFIED_SURVIVOR", d["sharpe"]), reverse=True)
    bear_drivers.sort(key=lambda d: (d["verdict_badge"] == "VERIFIED_SURVIVOR", d["sharpe"]), reverse=True)

    total_m = len(scorecard_rows)
    total_surv = int((scorecard_rows["verdict_badge"] == "VERIFIED_SURVIVOR").sum())
    summary_vi = (
        f"Quan sát gần nhất của {symbol} ({timeframe}, bước dự báo H={horizon}, chế độ {regime_label}): "
        f"có {bull_cnt}/{total_m} mô hình cho đầu ra Tăng (+1), {bear_cnt} Giảm (-1) và {neut_cnt} Trung tính (0). "
        f"Toàn bảng có {total_surv} mô hình vượt qua kiểm định độ tin cậy "
        f"(trong đó {v_bull} dự báo Tăng, {v_bear} dự báo Giảm)."
    )

    return ConsensusBanner(
        symbol=symbol,
        timeframe=timeframe,
        horizon=horizon,
        total_models=total_m,
        bullish_count=bull_cnt,
        bearish_count=bear_cnt,
        neutral_count=neut_cnt,
        verified_bullish_count=v_bull,
        verified_bearish_count=v_bear,
        verified_weighted_score=round(score, 2),
        regime_label=regime_label,
        consensus_label_vi=label_vi,
        summary_vi=summary_vi,
        school_breakdown=list(school_stats.values()),
        top_bullish_drivers=bull_drivers[:5],
        top_bearish_drivers=bear_drivers[:5],
    )
