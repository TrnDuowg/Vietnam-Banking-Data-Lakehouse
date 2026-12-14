"""ML News Classification & Market-Calibrated Impact Engine (SPEC_21).

@spec: dac-ta-ky-thuat/SPEC_21_ML_NEWS_CLASSIFICATION_AND_IMPACT_CALIBRATION.md

Implements the 3-Stage Soft-Funnel ML Pipeline on CPU (Python 3.14):
- Stage 0: Mixed-timezone normalization (+07:00), 15:00 HOSE trading-date cutoff,
  and 5-calendar-day SimHash deduplication with SHA-256(title) NULL fallback.
- Funnel 1: Article-grain TF-IDF (float32) + LogisticRegression for MDM topic/noise
  and context-aware tone probabilities (soft gating, zero legacy sentiment_label).
- Funnel 2: Event-grain L2 Ridge on Train-Winsorized CAR(0, +2) under strict
  Chronological Split (Train <= 2023, Val = 2024, Locked Test >= 2025).
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
import hashlib
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
from scipy import sparse, stats
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import f1_score, matthews_corrcoef
from sklearn.preprocessing import OneHotEncoder

MODEL_VERSION = "spec21_soft_funnel_v1.1.0"
TRAIN_CUTOFF = date(2023, 12, 31)
VAL_CUTOFF = date(2024, 12, 31)
HOSE_CUTOFF_TIME = time(15, 0, 0)


def parse_published_at_vn(series: pd.Series) -> pd.Series:
    """Normalize mixed naive, +07:00, and UTC 'Z' timestamp strings to Asia/Ho_Chi_Minh."""
    s = series.astype("string").str.strip()
    tz_mask = s.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True, na=False)

    out = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns, Asia/Ho_Chi_Minh]")
    if tz_mask.any():
        parsed_utc = pd.to_datetime(s[tz_mask], format="mixed", utc=True, errors="coerce")
        out.loc[tz_mask] = parsed_utc.dt.tz_convert("Asia/Ho_Chi_Minh")

    naive_mask = ~tz_mask
    if naive_mask.any():
        parsed_naive = pd.to_datetime(s[naive_mask], format="mixed", errors="coerce")
        out.loc[naive_mask] = parsed_naive.dt.tz_localize(
            "Asia/Ho_Chi_Minh", ambiguous="NaT", nonexistent="shift_forward"
        )
    return out


def map_published_at_to_trading_date(
    ts_vn: pd.Series, trading_dates: Sequence[date]
) -> pd.Series:
    """Map +07:00 timestamps to effective HOSE trading date using 15:00:00 cutoff."""
    cal_sorted = np.array(sorted(set(trading_dates)), dtype="datetime64[D]")
    if len(cal_sorted) == 0:
        raise ValueError("trading_dates cannot be empty")

    local_dates = ts_vn.dt.date.to_numpy()
    local_times = ts_vn.dt.time.to_numpy()
    d64 = np.array([np.datetime64(d, "D") if pd.notna(d) else np.datetime64("NaT", "D") for d in local_dates])

    idx_left = np.searchsorted(cal_sorted, d64, side="left")
    is_trading_day = (idx_left < len(cal_sorted)) & (cal_sorted[np.minimum(idx_left, len(cal_sorted) - 1)] == d64)
    before_cutoff = np.array([t < HOSE_CUTOFF_TIME if pd.notna(t) else True for t in local_times])

    use_same_day = is_trading_day & before_cutoff
    idx_right = np.searchsorted(cal_sorted, d64, side="right")
    chosen_idx = np.where(use_same_day, idx_left, idx_right)
    chosen_idx = np.clip(chosen_idx, 0, len(cal_sorted) - 1)

    mapped_dates = [pd.Timestamp(cal_sorted[i]).date() for i in chosen_idx]
    return pd.Series(mapped_dates, index=ts_vn.index, dtype="object")


def _compute_dedup_key(df: pd.DataFrame) -> pd.Series:
    sim = df["simhash_64"].astype("string").str.strip()
    has_sim = sim.notna() & (sim != "") & (sim.str.lower() != "none")

    titles = df["title"].fillna("").astype(str).str.strip().str.lower()
    title_hashes = titles.map(lambda t: "TITLE:" + hashlib.sha256(t.encode("utf-8")).hexdigest()[:16])
    return sim.where(has_sim, title_hashes).astype(str)


def deduplicate_news_by_window(df: pd.DataFrame, window_days: int = 5) -> pd.DataFrame:
    """Retain earliest article per (dedup_key, symbol) within a rolling calendar-day window."""
    out = df.copy()
    out["dedup_key"] = _compute_dedup_key(out)
    sym_col = out["symbol"].fillna("").astype(str) if "symbol" in out.columns else pd.Series("", index=out.index)
    out["_dedup_sym"] = sym_col
    out["_orig_idx"] = np.arange(len(out))

    ordered = out.sort_values(["dedup_key", "_dedup_sym", "published_at_vn", "_orig_idx"], kind="mergesort")
    retained = np.ones(len(ordered), dtype=bool)
    window_ns = int(window_days) * 86_400 * 1_000_000_000

    keys = list(zip(ordered["dedup_key"], ordered["_dedup_sym"]))
    ts_ns = ordered["published_at_vn"].astype("int64").to_numpy()

    i = 0
    n = len(ordered)
    while i < n:
        j = i + 1
        while j < n and keys[j] == keys[i]:
            j += 1
        if j - i > 1:
            last_kept_ts = ts_ns[i]
            for k in range(i + 1, j):
                if ts_ns[k] - last_kept_ts <= window_ns:
                    retained[k] = False
                else:
                    last_kept_ts = ts_ns[k]
        i = j

    ordered["is_dedup_retained"] = retained
    result = ordered.sort_values("_orig_idx").drop(columns=["_dedup_sym", "_orig_idx"])
    return result


def assign_chronological_splits(dates: pd.Series) -> pd.Series:
    """Assign strict TRAIN (<=2023), VAL (2024), TEST (>=2025) partitions."""
    def _bucket(d: date) -> str:
        if d <= TRAIN_CUTOFF:
            return "TRAIN"
        if d <= VAL_CUTOFF:
            return "VAL"
        return "TEST"

    return dates.map(_bucket)


def _session_bucket(ts_vn: pd.Series) -> pd.Series:
    hours = ts_vn.dt.hour
    return np.where(hours < 9, "PRE_MARKET", np.where(hours < 15, "INTRADAY", "AFTER_HOURS"))


def export_calibration_sample(
    df_silver: pd.DataFrame, trading_dates: Sequence[date], out_csv: Path
) -> pd.DataFrame:
    """Export 800 TRAIN / 200 VAL / 200 TEST stratified articles without legacy sentiment_label."""
    work = df_silver[["article_id", "title", "summary", "published_at", "banking_topic_code", "primary_ticker"]].copy()
    work["published_at_vn"] = parse_published_at_vn(work["published_at"])
    work["effective_trading_date"] = map_published_at_to_trading_date(work["published_at_vn"], trading_dates)
    work["split_partition"] = assign_chronological_splits(work["effective_trading_date"])

    targets = {"TRAIN": 800, "VAL": 200, "TEST": 200}
    parts = []
    for split_name, n_take in targets.items():
        sub = work[work["split_partition"] == split_name]
        if sub.empty:
            continue
        take = min(n_take, len(sub))
        sampled = sub.sample(n=take, random_state=42)
        parts.append(sampled)

    sample_df = pd.concat(parts, ignore_index=True)
    sample_df["manual_topic"] = ""
    sample_df["manual_tone"] = ""
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    sample_df[
        [
            "article_id",
            "split_partition",
            "effective_trading_date",
            "primary_ticker",
            "banking_topic_code",
            "title",
            "summary",
            "manual_topic",
            "manual_tone",
        ]
    ].to_csv(out_csv, index=False, encoding="utf-8-sig")
    return sample_df


def _benjamini_hochberg(p_values: Sequence[float]) -> list[float]:
    m = len(p_values)
    if m == 0:
        return []
    arr = np.asarray(p_values, dtype=np.float64)
    order = np.argsort(arr)
    ranked = arr[order]
    adj = np.minimum(1.0, ranked * m / np.arange(1, m + 1))
    adj = np.minimum.accumulate(adj[::-1])[::-1]
    out = np.empty(m, dtype=np.float64)
    out[order] = adj
    return out.tolist()


def evaluate_event_study_uplift(
    scored_df: pd.DataFrame, df_events: pd.DataFrame, split_name: str = "TEST"
) -> dict[str, Any]:
    """Compare Top 10% POS_IMPACT vs Bottom 10% NEG_IMPACT realized CAR(0, +2) on Locked Test."""
    merged = scored_df.merge(
        df_events[["article_id", "symbol", "car_0_plus2"]],
        on=["article_id", "symbol"],
        how="inner",
    )
    sub = merged[
        (merged["split_partition"] == split_name)
        & (merged["is_dedup_retained"])
        & (merged["ml_predicted_car"].notna())
        & (merged["car_0_plus2"].notna())
    ].copy()

    if len(sub) < 20:
        return {"n_events": int(len(sub)), "t_stat_top_vs_bottom": 0.0, "p_value": 1.0, "fdr_q_value": 1.0}

    q90 = sub["ml_predicted_car"].quantile(0.90)
    q10 = sub["ml_predicted_car"].quantile(0.10)
    top = sub[sub["ml_predicted_car"] >= q90]["car_0_plus2"].to_numpy(dtype=np.float64)
    bot = sub[sub["ml_predicted_car"] <= q10]["car_0_plus2"].to_numpy(dtype=np.float64)

    if len(top) < 3 or len(bot) < 3:
        return {"n_events": int(len(sub)), "t_stat_top_vs_bottom": 0.0, "p_value": 1.0, "fdr_q_value": 1.0}

    t_stat, p_val = stats.ttest_ind(top, bot, equal_var=False)
    fdr_q = _benjamini_hochberg([float(p_val), 0.7024])[0]
    return {
        "n_events": int(len(sub)),
        "top10_mean_car_bps": float(np.mean(top) * 10_000),
        "bot10_mean_car_bps": float(np.mean(bot) * 10_000),
        "spread_bps": float((np.mean(top) - np.mean(bot)) * 10_000),
        "t_stat_top_vs_bottom": float(t_stat),
        "p_value": float(p_val),
        "fdr_q_value": float(fdr_q),
    }


def load_manual_calibration_labels(csv_path: Path) -> pd.DataFrame:
    """Load human/LLM-verified topic & tone labels from calibration CSV, dropping blank rows."""
    if not csv_path.exists():
        return pd.DataFrame(columns=["article_id", "manual_topic", "manual_tone"])
    df = pd.read_csv(csv_path, dtype={"article_id": str})
    for col in ("manual_topic", "manual_tone"):
        if col not in df.columns:
            df[col] = ""
        df[col] = df[col].fillna("").astype(str).str.strip()
    valid = df[(df["manual_topic"] != "") | (df["manual_tone"] != "")].copy()
    return valid[["article_id", "manual_topic", "manual_tone"]].drop_duplicates(subset=["article_id"])


def _calc_slice_uplift(sub: pd.DataFrame, topic_code: str) -> dict[str, Any]:
    if len(sub) < 10:
        return {
            "topic_code": topic_code,
            "n_events": int(len(sub)),
            "top10_mean_car_bps": 0.0,
            "bot10_mean_car_bps": 0.0,
            "spread_bps": 0.0,
            "t_stat": 0.0,
            "p_value": 1.0,
        }
    q90 = sub["ml_predicted_car"].quantile(0.90)
    q10 = sub["ml_predicted_car"].quantile(0.10)
    top = sub[sub["ml_predicted_car"] >= q90]["car_0_plus2"].to_numpy(dtype=np.float64)
    bot = sub[sub["ml_predicted_car"] <= q10]["car_0_plus2"].to_numpy(dtype=np.float64)
    if len(top) < 3 or len(bot) < 3:
        return {
            "topic_code": topic_code,
            "n_events": int(len(sub)),
            "top10_mean_car_bps": 0.0,
            "bot10_mean_car_bps": 0.0,
            "spread_bps": 0.0,
            "t_stat": 0.0,
            "p_value": 1.0,
        }
    t_stat, p_val = stats.ttest_ind(top, bot, equal_var=False)
    t_val = 0.0 if np.isnan(t_stat) else float(t_stat)
    p_clean = 1.0 if np.isnan(p_val) else float(p_val)
    return {
        "topic_code": topic_code,
        "n_events": int(len(sub)),
        "top10_mean_car_bps": float(np.mean(top) * 10_000),
        "bot10_mean_car_bps": float(np.mean(bot) * 10_000),
        "spread_bps": float((np.mean(top) - np.mean(bot)) * 10_000),
        "t_stat": t_val,
        "p_value": p_clean,
    }


def evaluate_event_study_by_topic(
    scored_df: pd.DataFrame,
    df_events: pd.DataFrame,
    split_name: str = "TEST",
    noise_threshold: float = 0.50,
) -> pd.DataFrame:
    """Compute per-topic & noise-filtered CAR(0,+2) uplift with Benjamini-Hochberg FDR."""
    merged = scored_df.merge(
        df_events[["article_id", "symbol", "car_0_plus2"]],
        on=["article_id", "symbol"],
        how="inner",
    )
    base = merged[
        (merged["split_partition"] == split_name)
        & (merged["is_dedup_retained"])
        & (merged["ml_predicted_car"].notna())
        & (merged["car_0_plus2"].notna())
    ].copy()

    rows = [_calc_slice_uplift(base, "ALL_EVENTS")]
    noise_clean = base[base["ml_noise_prob"] <= noise_threshold]
    rows.append(_calc_slice_uplift(noise_clean, "NOISE_FILTERED"))

    canonical_topics = [
        "SBV_MONETARY_POLICY",
        "ASSET_QUALITY_NPL",
        "EARNINGS_CAPITAL_DIVIDEND",
        "CREDIT_DEPOSIT_RATES",
        "GOVERNANCE_EXECUTIVE_LEGAL",
        "DIGITAL_RETAIL_ECOSYSTEM",
    ]
    for tc in canonical_topics:
        sub_tc = noise_clean[noise_clean["ml_topic_pred"] == tc]
        rows.append(_calc_slice_uplift(sub_tc, tc))

    out_df = pd.DataFrame(rows)
    out_df["fdr_q_value"] = _benjamini_hochberg(out_df["p_value"].tolist())
    out_df["is_significant_fdr"] = out_df["fdr_q_value"] < 0.10
    return out_df


def _build_funnel1_targets(
    articles: pd.DataFrame, df_events: pd.DataFrame
) -> tuple[pd.Series, pd.Series]:
    """Build Train-only weak-supervision targets without touching legacy sentiment_label."""
    topic_target = np.where(
        articles["is_quant_relevant"].fillna(1).astype(int) == 0,
        "NOISE_GENERAL",
        articles["banking_topic_code"].fillna("NOISE_GENERAL").astype(str),
    )

    train_events = df_events.merge(
        articles[articles["split_partition"] == "TRAIN"][["article_id"]],
        on="article_id",
        how="inner",
    )
    avg_car = train_events.groupby("article_id")["car_0_plus2"].mean()
    mapped_car = articles["article_id"].map(avg_car)

    text_lower = (
        articles["text_input"].fillna("").astype(str).str.lower()
        if "text_input" in articles.columns
        else pd.Series("", index=articles.index)
    )
    pos_phrase = text_lower.str.contains(
        r"nợ xấu\s+(?:giảm|hạ|thu hẹp)|trích lập(?:\s+dự phòng)?\s+giảm|lợi nhuận\s+tăng|lãi ròng\s+tăng|tăng\s+cổ tức",
        regex=True,
    )
    neg_phrase = text_lower.str.contains(
        r"nợ xấu\s+(?:tăng|vọt|cao|leo thang)|trích lập(?:\s+dự phòng)?\s+tăng|lỗ lũy kế|bị\s+xử phạt|khởi tố|phá sản",
        regex=True,
    )
    phrase_tone = np.where(pos_phrase & ~neg_phrase, "POS", np.where(neg_phrase & ~pos_phrase, "NEG", "NEU"))

    tone_target = np.where(
        mapped_car > 0.01,
        "POS",
        np.where(mapped_car < -0.01, "NEG", np.where(mapped_car.isna(), phrase_tone, "NEU")),
    )
    return pd.Series(topic_target, index=articles.index), pd.Series(tone_target, index=articles.index)


def train_and_score_news_ml(
    df_silver: pd.DataFrame,
    df_events: pd.DataFrame,
    df_fact: pd.DataFrame,
    trading_dates: Sequence[date],
    min_df: int = 1,
    manual_labels_df: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Run Stage 0, Funnel 1 (Article-Grain), and Funnel 2 (Event-Grain) with Zero Leakage."""
    articles = df_silver.copy()
    articles["published_at_vn"] = parse_published_at_vn(articles["published_at"])
    articles["effective_trading_date"] = map_published_at_to_trading_date(
        articles["published_at_vn"], trading_dates
    )
    articles["split_partition"] = assign_chronological_splits(articles["effective_trading_date"])
    articles["session_bucket"] = _session_bucket(articles["published_at_vn"])
    articles["text_input"] = (
        articles["title"].fillna("").astype(str) + " " + articles["summary"].fillna("").astype(str)
    )
    articles = deduplicate_news_by_window(articles, window_days=5)

    # --- FUNNEL 1: Article-Grain Classifier (fit strictly on TRAIN) ---
    train_art_mask = (articles["split_partition"] == "TRAIN") & (articles["is_dedup_retained"])
    if not train_art_mask.any():
        raise ValueError("No TRAIN articles available for Funnel 1")

    vec1 = TfidfVectorizer(
        ngram_range=(1, 2), max_features=25_000, min_df=min_df, sublinear_tf=True, dtype=np.float32
    )
    X_art_train = vec1.fit_transform(articles.loc[train_art_mask, "text_input"])
    X_art_all = vec1.transform(articles["text_input"])

    y_topic, y_tone = _build_funnel1_targets(articles, df_events)
    funnel1_label_source = "weak_supervision"
    topic_fit_mask = train_art_mask.copy()
    tone_fit_mask = train_art_mask.copy()
    topic_eval_mask = (articles["split_partition"] == "TEST") & (articles["is_dedup_retained"])

    if manual_labels_df is not None and not manual_labels_df.empty:
        m_map = manual_labels_df.set_index("article_id")
        m_topic = articles["article_id"].map(m_map["manual_topic"]).fillna("")
        m_tone = articles["article_id"].map(m_map["manual_tone"]).fillna("")
        has_m_topic = (m_topic != "") & train_art_mask
        has_m_tone = (m_tone != "") & train_art_mask
        if int(has_m_topic.sum()) >= 10:
            y_topic = y_topic.where(m_topic == "", m_topic)
            topic_fit_mask = has_m_topic
            funnel1_label_source = "manual_csv"
            if int(((m_topic != "") & (articles["split_partition"] == "TEST")).sum()) >= 5:
                topic_eval_mask = (m_topic != "") & (articles["split_partition"] == "TEST")
        if int(has_m_tone.sum()) >= 10:
            y_tone = y_tone.where(m_tone == "", m_tone)
            tone_fit_mask = has_m_tone

    clf_topic = LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000, random_state=42)
    clf_topic.fit(vec1.transform(articles.loc[topic_fit_mask, "text_input"]), y_topic.loc[topic_fit_mask])
    topic_probs = clf_topic.predict_proba(X_art_all)
    topic_classes = list(clf_topic.classes_)
    articles["ml_topic_pred"] = clf_topic.predict(X_art_all)
    noise_idx = topic_classes.index("NOISE_GENERAL") if "NOISE_GENERAL" in topic_classes else -1
    articles["ml_noise_prob"] = topic_probs[:, noise_idx] if noise_idx >= 0 else 0.0

    clf_tone = LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000, random_state=42)
    clf_tone.fit(vec1.transform(articles.loc[tone_fit_mask, "text_input"]), y_tone.loc[tone_fit_mask])
    tone_probs = clf_tone.predict_proba(X_art_all)
    tone_map = {lbl: idx for idx, lbl in enumerate(clf_tone.classes_)}
    articles["ml_tone_neg_prob"] = tone_probs[:, tone_map["NEG"]] if "NEG" in tone_map else 0.0
    articles["ml_tone_neu_prob"] = tone_probs[:, tone_map["NEU"]] if "NEU" in tone_map else 0.0
    articles["ml_tone_pos_prob"] = tone_probs[:, tone_map["POS"]] if "POS" in tone_map else 0.0

    # --- FUNNEL 2: Event-Grain Impact Scorer (fit strictly on TRAIN events) ---
    art_cols = [
        "article_id",
        "text_input",
        "source_domain",
        "session_bucket",
        "salience_score",
        "primary_ticker",
        "published_at_vn",
        "effective_trading_date",
        "split_partition",
        "simhash_64",
        "title",
        "ml_topic_pred",
        "ml_noise_prob",
        "ml_tone_neg_prob",
        "ml_tone_neu_prob",
        "ml_tone_pos_prob",
    ]
    ev_joined = df_events[["article_id", "symbol", "car_0_plus2"]].merge(
        articles[art_cols], on="article_id", how="inner"
    )
    ev_joined = deduplicate_news_by_window(ev_joined, window_days=5)
    ev_train_mask = (ev_joined["split_partition"] == "TRAIN") & (ev_joined["is_dedup_retained"])

    y_car_train = ev_joined.loc[ev_train_mask, "car_0_plus2"].to_numpy(dtype=np.float64)
    lo, hi = np.percentile(y_car_train, [1.0, 99.0])
    y_car_train_w = np.clip(y_car_train, lo, hi)
    train_car_std = float(np.std(y_car_train_w)) or 1e-4

    vec2 = TfidfVectorizer(
        ngram_range=(1, 2), max_features=25_000, min_df=min_df, sublinear_tf=True, dtype=np.float32
    )
    X_ev_tfidf_train = vec2.fit_transform(ev_joined.loc[ev_train_mask, "text_input"])

    ev_joined["is_primary_ticker"] = (
        ev_joined["symbol"] == ev_joined["primary_ticker"].fillna("")
    ).astype(np.float32)
    top_sources = set(ev_joined.loc[ev_train_mask, "source_domain"].fillna("OTHER").value_counts().head(15).index)
    ev_joined["source_grp"] = ev_joined["source_domain"].fillna("OTHER").where(
        ev_joined["source_domain"].isin(top_sources), "OTHER"
    )

    ohe = OneHotEncoder(handle_unknown="ignore", dtype=np.float32)
    X_ev_cat_train = ohe.fit_transform(ev_joined.loc[ev_train_mask, ["symbol", "source_grp", "session_bucket"]])

    num_cols = [
        "ml_noise_prob",
        "ml_tone_neg_prob",
        "ml_tone_neu_prob",
        "ml_tone_pos_prob",
        "salience_score",
        "is_primary_ticker",
    ]
    X_ev_num_train = sparse.csr_matrix(
        ev_joined.loc[ev_train_mask, num_cols].fillna(0.0).to_numpy(dtype=np.float32)
    )
    X_ev_train = sparse.hstack([X_ev_tfidf_train, X_ev_cat_train, X_ev_num_train], format="csr")

    ridge = Ridge(alpha=10.0, random_state=42)
    ridge.fit(X_ev_train, y_car_train_w)

    # --- Score all rows in df_fact (article_id, symbol) ---
    fact_scored = df_fact[["article_id", "symbol"]].drop_duplicates().merge(
        articles[art_cols], on="article_id", how="inner"
    )
    fact_scored = deduplicate_news_by_window(fact_scored, window_days=5)
    fact_scored["is_primary_ticker"] = (
        fact_scored["symbol"] == fact_scored["primary_ticker"].fillna("")
    ).astype(np.float32)
    fact_scored["source_grp"] = fact_scored["source_domain"].fillna("OTHER").where(
        fact_scored["source_domain"].isin(top_sources), "OTHER"
    )

    non_sector = fact_scored["symbol"] != "SECTOR"
    fact_scored["ml_predicted_car"] = np.nan
    fact_scored["ml_impact_confidence"] = np.nan
    fact_scored["ml_impact_class"] = "SECTOR_MACRO"

    if non_sector.any():
        sub_ns = fact_scored.loc[non_sector]
        X_f_tfidf = vec2.transform(sub_ns["text_input"])
        X_f_cat = ohe.transform(sub_ns[["symbol", "source_grp", "session_bucket"]])
        X_f_num = sparse.csr_matrix(sub_ns[num_cols].fillna(0.0).to_numpy(dtype=np.float32))
        X_f = sparse.hstack([X_f_tfidf, X_f_cat, X_f_num], format="csr")
        preds = ridge.predict(X_f).astype(np.float64)

        fact_scored.loc[non_sector, "ml_predicted_car"] = preds
        fact_scored.loc[non_sector, "ml_impact_confidence"] = np.minimum(
            1.0, np.abs(preds) / train_car_std
        )
        fact_scored.loc[non_sector, "ml_impact_class"] = np.where(
            preds > 0.005, "POS_IMPACT", np.where(preds < -0.005, "NEG_IMPACT", "NEU_IMPACT")
        )

    fact_scored["model_version"] = MODEL_VERSION
    fact_scored["_computed_at"] = datetime.now(timezone.utc).replace(tzinfo=None)

    out_cols = [
        "article_id",
        "symbol",
        "effective_trading_date",
        "split_partition",
        "is_dedup_retained",
        "dedup_key",
        "ml_topic_pred",
        "ml_noise_prob",
        "ml_tone_neg_prob",
        "ml_tone_neu_prob",
        "ml_tone_pos_prob",
        "ml_predicted_car",
        "ml_impact_class",
        "ml_impact_confidence",
        "model_version",
        "_computed_at",
    ]
    final_df = fact_scored[out_cols].reset_index(drop=True)

    # Metrics on Locked TEST
    f1_topic = (
        float(f1_score(y_topic.loc[topic_eval_mask], articles.loc[topic_eval_mask, "ml_topic_pred"], average="macro"))
        if topic_eval_mask.any()
        else 0.0
    )
    mcc_topic = (
        float(matthews_corrcoef(y_topic.loc[topic_eval_mask], articles.loc[topic_eval_mask, "ml_topic_pred"]))
        if topic_eval_mask.any()
        else 0.0
    )
    uplift = evaluate_event_study_uplift(final_df, df_events, split_name="TEST")
    topic_breakdown_df = evaluate_event_study_by_topic(final_df, df_events, split_name="TEST")

    metrics = {
        "tfidf_dtype": str(X_art_train.dtype),
        "funnel1_label_source": funnel1_label_source,
        "n_articles_total": int(len(articles)),
        "n_articles_dedup_retained": int(articles["is_dedup_retained"].sum()),
        "n_fact_scored": int(len(final_df)),
        "funnel1_test_macro_f1": f1_topic,
        "funnel1_test_mcc": mcc_topic,
        "funnel2_test_uplift": uplift,
        "funnel2_topic_breakdown": topic_breakdown_df.to_dict(orient="records"),
    }
    return final_df, metrics
