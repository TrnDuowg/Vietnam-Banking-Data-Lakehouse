"""Thuật toán Ghép nối Chuỗi Thời gian Point-in-Time As-Of Join (TASK-HYB-05).

Tuân thủ nghiêm ngặt HYBRID_SILVER_GOLD_PIPELINE_SPEC.md v1.1 & Marcos López de Prado:
1. Hợp đồng thời gian: t_event <= t_cutoff và (t_cutoff - t_event) <= lookback_window.
2. Triệt tiêu 100% Lookahead Bias:
   - Nến Ngày (1D/1W): mốc đóng phiên chốt tại 15:00:00 (UTC+7). Tin tức sau 15:00:00 ngày T chỉ ghép vào ngày T+1.
   - Nến Nội ngày (1H, 5m, 15m, 30m): mốc chốt phiên là chính timestamp của thanh nến.
3. Trọng số Entity Salience:
   sentiment_weighted = sum(sentiment_i * salience_i) / sum(salience_i)
4. Chuẩn hóa & Vá lỗi ngày tháng phi lý (Sanitization):
   Tự động sửa các ngày tràn tháng (ví dụ: 31/11 -> 30/11) thay vì loại bỏ, bảo toàn 100% bài báo.
5. Ghép nối Báo cáo Tài chính Point-in-Time (Financial Ratios As-Of Join):
   Nến giá chỉ nhận các tỷ số tài chính (NIM, ROE, ROA, LDR) từ thời điểm publish_date <= t_bar.
"""

import numpy as np
import pandas as pd
from typing import Optional


def sanitize_datetime_series(series: pd.Series) -> pd.Series:
    """
    Chuẩn hóa và khắc phục các chuỗi ngày tháng tràn lịch phi lý từ nguồn báo chí:
    - Tháng 11, 04, 06, 09 chỉ có 30 ngày: 31 -> 30.
    - Tháng 02: 30, 31 -> 28.
    - Đồng bộ múi giờ về Giờ Việt Nam (Asia/Ho_Chi_Minh, UTC+7) và chuyển thành naive datetime
      để triệt tiêu 100% Lookahead Bias do lệch UTC vs Giờ đóng phiên 15:00:00.
    """
    s = series.astype(str)
    s = s.str.replace(r"-11-31", "-11-30", regex=True)
    s = s.str.replace(r"-04-31", "-04-30", regex=True)
    s = s.str.replace(r"-06-31", "-06-30", regex=True)
    s = s.str.replace(r"-09-31", "-09-30", regex=True)
    s = s.str.replace(r"-02-3[01]", "-02-28", regex=True)

    has_tz = s.str.contains(r"(?:\+|Z)", regex=True)
    res = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")

    if has_tz.any():
        parsed_tz = pd.to_datetime(s[has_tz], errors="coerce", utc=True)
        res.loc[has_tz] = parsed_tz.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None)

    if (~has_tz).any():
        res.loc[~has_tz] = pd.to_datetime(s[~has_tz], errors="coerce")

    return res


def _compute_cutoff_series(timestamps: pd.Series, timeframes: pd.Series) -> pd.Series:
    """Tính toán mốc thời gian chốt phiên (cutoff_time) chính xác dựa trên timeframe."""
    ts = sanitize_datetime_series(timestamps)
    cutoff = ts.copy()
    
    # Đối với nến 1D hoặc 1W: Mốc đóng phiên giao dịch Việt Nam là 15:00:00 cùng ngày
    daily_mask = timeframes.isin(["1D", "1W", "D", "W"])
    if daily_mask.any():
        daily_dates = ts[daily_mask].dt.normalize() + pd.Timedelta(hours=15)
        cutoff.loc[daily_mask] = daily_dates

    return cutoff


def point_in_time_asof_join(
    df_bars: pd.DataFrame,
    df_news: pd.DataFrame,
    lookback_days: int = 7
) -> pd.DataFrame:
    """
    Thực thi Vectorized Point-in-Time As-Of Join ghép tin tức vào nến giá theo nguyên tắc:
    t_news <= t_cutoff và (t_cutoff - t_news) <= lookback_days.
    """
    if df_bars.empty:
        return df_bars.copy()

    bars = df_bars.copy()
    
    # Khởi tạo cột kết quả mặc định
    bars["news_count_7d"] = 0
    bars["sentiment_score_weighted"] = np.nan
    bars["sentiment_confidence_avg"] = np.nan
    bars["_max_news_time"] = pd.NaT

    if df_news.empty or "published_at" not in df_news.columns:
        return bars

    news = df_news.copy()
    
    # Lọc bài định lượng nếu có cờ
    if "is_quant_relevant" in news.columns:
        news = news[news["is_quant_relevant"] == 1].copy()

    if news.empty:
        return bars

    # Chuẩn hóa & vá lỗi ngày tháng phi lý
    news["news_time"] = sanitize_datetime_series(news["published_at"])
    news = news.dropna(subset=["news_time"]).sort_values("news_time")

    if "sentiment_score" not in news.columns:
        news["sentiment_score"] = 0.0
    else:
        news["sentiment_score"] = news["sentiment_score"].fillna(0.0).astype(float)

    if "entity_salience_score" not in news.columns:
        news["entity_salience_score"] = 1.0
    else:
        news["entity_salience_score"] = news["entity_salience_score"].fillna(1.0).astype(float)

    if "sentiment_confidence" not in news.columns:
        news["sentiment_confidence"] = 0.8
    else:
        news["sentiment_confidence"] = news["sentiment_confidence"].fillna(0.8).astype(float)

    if "timeframe" not in bars.columns:
        bars["timeframe"] = "1D"

    # Tính cutoff_time chuẩn hóa
    bars["_cutoff_time"] = _compute_cutoff_series(bars["timestamp"], bars["timeframe"])

    results = []

    # Nhóm theo symbol để join độc lập từng ngân hàng
    for symbol, group_bars in bars.groupby("symbol", sort=False):
        sub_news = news[news["symbol"] == symbol]

        if sub_news.empty:
            results.append(group_bars)
            continue

        group_bars = group_bars.sort_values("_cutoff_time").copy()

        news_times = sub_news["news_time"].to_numpy(dtype="datetime64[ns]")
        sentiments = sub_news["sentiment_score"].to_numpy(dtype=float)
        saliences = sub_news["entity_salience_score"].to_numpy(dtype=float)
        confidences = sub_news["sentiment_confidence"].to_numpy(dtype=float)

        # Mảng Prefix Sums
        weighted_products = sentiments * saliences
        cum_weighted = np.pad(np.cumsum(weighted_products), (1, 0))
        cum_salience = np.pad(np.cumsum(saliences), (1, 0))
        cum_confidence = np.pad(np.cumsum(confidences), (1, 0))

        # Vectorized searchsorted tìm vị trí biên trong O(N log M)
        cutoff_times = group_bars["_cutoff_time"].to_numpy(dtype="datetime64[ns]")
        start_times = cutoff_times - np.timedelta64(lookback_days, "D")

        idx_start = np.searchsorted(news_times, start_times, side="left")
        idx_end = np.searchsorted(news_times, cutoff_times, side="right")

        # Số lượng tin tức trong cửa sổ 7 ngày
        counts = idx_end - idx_start
        has_news = counts > 0

        sum_weighted = cum_weighted[idx_end] - cum_weighted[idx_start]
        sum_salience = cum_salience[idx_end] - cum_salience[idx_start]
        sum_conf = cum_confidence[idx_end] - cum_confidence[idx_start]

        weighted_score = np.full(len(group_bars), np.nan, dtype=float)
        valid_salience = has_news & (sum_salience > 0)
        weighted_score[valid_salience] = sum_weighted[valid_salience] / sum_salience[valid_salience]
        
        zero_sal_mask = has_news & (sum_salience == 0)
        if np.any(zero_sal_mask):
            cum_raw_sent = np.pad(np.cumsum(sentiments), (1, 0))
            sum_raw = cum_raw_sent[idx_end] - cum_raw_sent[idx_start]
            weighted_score[zero_sal_mask] = sum_raw[zero_sal_mask] / counts[zero_sal_mask]

        avg_confidence = np.full(len(group_bars), np.nan, dtype=float)
        avg_confidence[has_news] = sum_conf[has_news] / counts[has_news]

        max_news_time = pd.Series(pd.NaT, index=group_bars.index)
        if np.any(has_news):
            valid_indices = group_bars.index[has_news]
            last_news_idx = idx_end[has_news] - 1
            max_news_time.loc[valid_indices] = pd.to_datetime(news_times[last_news_idx])

        group_bars["news_count_7d"] = counts
        group_bars["sentiment_score_weighted"] = weighted_score
        group_bars["sentiment_confidence_avg"] = avg_confidence
        group_bars["_max_news_time"] = max_news_time

        # Kiểm toán Bẫy 5 (Zero Lookahead Bias Invariant Verification)
        violations = group_bars[has_news & (group_bars["_max_news_time"] > group_bars["_cutoff_time"])]
        if not violations.empty:
            first_v = violations.iloc[0]
            raise AssertionError(
                f"PHÁT HIỆN LOOKAHEAD BIAS: Nến chốt phiên {first_v['_cutoff_time']} "
                f"ghép nhầm tin tức tương lai {first_v['_max_news_time']}!"
            )

        results.append(group_bars)

    final_df = pd.concat(results, ignore_index=True) if results else bars
    return final_df.drop(columns=["_cutoff_time"], errors="ignore")


def point_in_time_financial_ratios_asof_join(
    df_bars: pd.DataFrame,
    df_quarterly_ratios: pd.DataFrame
) -> pd.DataFrame:
    """
    Thực thi Point-in-Time As-Of Join giữa nến giá thị trường và tỷ số tài chính theo quý:
    - Tại thời điểm bar_time, nến chỉ nhận báo cáo tài chính có publish_time <= bar_time.
    - Triệt tiêu 100% Static Snapshot Bias.
    """
    if df_bars.empty:
        return df_bars.copy()

    if df_quarterly_ratios.empty or "publish_date" not in df_quarterly_ratios.columns:
        return df_bars.copy()

    bars = df_bars.copy()
    ratios = df_quarterly_ratios.copy()

    # Chuẩn bị cột thời gian
    bars["_bar_time"] = sanitize_datetime_series(bars["timestamp"])
    ratios["_publish_time"] = sanitize_datetime_series(ratios["publish_date"])

    # Loại bỏ bản ghi NaT nếu có
    bars_clean = bars.dropna(subset=["_bar_time"]).sort_values("_bar_time")
    ratios_clean = ratios.dropna(subset=["_publish_time"]).sort_values("_publish_time")

    # Chọn các cột tỷ số cần thiết để join
    ratio_cols = [
        col for col in ratios_clean.columns
        if col not in ["symbol", "publish_date", "_publish_time"]
    ]

    # Thực thi merge_asof theo từng mã ngân hàng
    results = []
    for symbol, group_bars in bars_clean.groupby("symbol", sort=False):
        sub_ratios = ratios_clean[ratios_clean["symbol"] == symbol]
        if sub_ratios.empty:
            results.append(group_bars)
            continue

        merged_sym = pd.merge_asof(
            group_bars,
            sub_ratios[["_publish_time"] + ratio_cols],
            left_on="_bar_time",
            right_on="_publish_time",
            direction="backward"
        )
        results.append(merged_sym)

    final_df = pd.concat(results, ignore_index=True) if results else bars_clean
    return final_df.drop(columns=["_bar_time", "_publish_time"], errors="ignore")


def point_in_time_audit_asof_join(
    df_bars: pd.DataFrame,
    df_audit: pd.DataFrame
) -> pd.DataFrame:
    """
    Thực thi Point-in-Time As-Of Join giữa nến giá thị trường và ý kiến kiểm toán BCTC:
    - BCTC kiểm toán năm Y được công bố chính thức vào ngày 31/03 năm Y+1 (Luật Chứng khoán & TT 96/2020).
    - Tại thời điểm bar_time, nến chỉ nhận thông tin kiểm toán có publish_time <= bar_time.
    - Triệt tiêu 100% Lookahead Bias cho ý kiến kiểm toán và đơn vị kiểm toán Big 4.
    """
    if df_bars.empty:
        return df_bars.copy()

    if df_audit.empty or "publish_date" not in df_audit.columns:
        return df_bars.copy()

    bars = df_bars.copy()
    audit = df_audit.copy()

    bars["_bar_time"] = sanitize_datetime_series(bars["timestamp"])
    audit["_publish_time"] = sanitize_datetime_series(audit["publish_date"])

    bars_clean = bars.dropna(subset=["_bar_time"]).sort_values("_bar_time")
    audit_clean = audit.dropna(subset=["_publish_time"]).sort_values("_publish_time")

    audit_cols = [
        col for col in audit_clean.columns
        if col not in ["symbol", "publish_date", "_publish_time"]
    ]

    results = []
    for symbol, group_bars in bars_clean.groupby("symbol", sort=False):
        sub_audit = audit_clean[audit_clean["symbol"] == symbol]
        if sub_audit.empty:
            results.append(group_bars)
            continue

        merged_sym = pd.merge_asof(
            group_bars,
            sub_audit[["_publish_time"] + audit_cols],
            left_on="_bar_time",
            right_on="_publish_time",
            direction="backward"
        )
        results.append(merged_sym)

    final_df = pd.concat(results, ignore_index=True) if results else bars_clean
    return final_df.drop(columns=["_bar_time", "_publish_time"], errors="ignore")
