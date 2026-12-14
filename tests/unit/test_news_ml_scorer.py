"""TDD Unit Tests for SPEC_21 ML News Classification & Impact Calibration Engine."""

from __future__ import annotations

from datetime import date
import numpy as np
import pandas as pd
import pytest

from src.layer3_gold_analytics.news_ml_scorer import (
    _build_funnel1_targets,
    assign_chronological_splits,
    deduplicate_news_by_window,
    evaluate_event_study_by_topic,
    load_manual_calibration_labels,
    map_published_at_to_trading_date,
    parse_published_at_vn,
    train_and_score_news_ml,
)


def _sample_trading_days() -> list[date]:
    return [
        date(2023, 12, 28),
        date(2023, 12, 29),
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2025, 1, 2),
        date(2025, 1, 3),
        date(2025, 1, 6),
    ]


def test_parse_published_at_vn_handles_four_mixed_formats() -> None:
    series = pd.Series(
        [
            "2024-01-02 14:30:00",
            "2024-01-02T15:05:00",
            "2025-01-02T09:15:00+07:00",
            "2025-01-02T18:30:00Z",  # 2025-01-03 01:30:00+07:00
        ]
    )
    parsed = parse_published_at_vn(series)
    assert str(parsed.dt.tz) == "Asia/Ho_Chi_Minh"
    assert parsed.iloc[0].hour == 14
    assert parsed.iloc[1].hour == 15
    assert parsed.iloc[2].date() == date(2025, 1, 2)
    assert parsed.iloc[3].date() == date(2025, 1, 3)
    assert parsed.iloc[3].hour == 1


def test_map_published_at_to_trading_date_1500_cutoff_and_weekend() -> None:
    cal = _sample_trading_days()
    ts = parse_published_at_vn(
        pd.Series(
            [
                "2025-01-02 14:59:59",  # before 15:00 -> 2025-01-02
                "2025-01-02 15:00:00",  # >= 15:00 -> 2025-01-03
                "2025-01-04 10:00:00",  # Saturday -> 2025-01-06
            ]
        )
    )
    mapped = map_published_at_to_trading_date(ts, cal)
    assert list(mapped) == [date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 6)]


def test_deduplicate_news_handles_simhash_window_and_null_simhash_fallback() -> None:
    df = pd.DataFrame(
        {
            "article_id": ["a1", "a2", "a3", "a4", "a5", "a6"],
            "symbol": ["VCB"] * 6,
            "simhash_64": ["abc123", "abc123", "abc123", None, None, None],
            "title": [
                "VCB bao lai ky luc",
                "VCB bao lai ky luc ban sao",
                "VCB bao lai ky luc tuan sau",
                "Tin doc lap so 1",
                "Tin doc lap so 2",
                "  tin doc lap so 1 ",
            ],
            "published_at_vn": parse_published_at_vn(
                pd.Series(
                    [
                        "2025-01-02 09:00:00",
                        "2025-01-04 10:00:00",  # within 5 days of a1 -> drop
                        "2025-01-09 10:00:00",  # 7 days after a1 -> keep
                        "2025-01-02 09:00:00",  # null simhash, title 1 -> keep
                        "2025-01-02 09:05:00",  # null simhash, title 2 -> keep!
                        "2025-01-03 09:00:00",  # null simhash, duplicate title 1 -> drop!
                    ]
                )
            ),
        }
    )
    out = deduplicate_news_by_window(df, window_days=5)
    retained = dict(zip(out["article_id"], out["is_dedup_retained"]))
    assert retained == {
        "a1": True,
        "a2": False,
        "a3": True,
        "a4": True,
        "a5": True,
        "a6": False,
    }


def test_assign_chronological_splits_strict_ordering() -> None:
    dates = pd.Series([date(2023, 12, 29), date(2024, 1, 2), date(2025, 1, 2)])
    splits = assign_chronological_splits(dates)
    assert list(splits) == ["TRAIN", "VAL", "TEST"]


def _build_synthetic_corpus(seed_car_flip: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(42)
    rows_silver = []
    rows_events = []
    dates = (
        [date(2022, 6, 1)] * 20
        + [date(2023, 6, 1)] * 20
        + [date(2024, 6, 1)] * 12
        + [date(2025, 6, 1)] * 12
    )
    for i, dt in enumerate(dates):
        is_pos = i % 2 == 0
        aid = f"art_{i:03d}"
        if i % 6 == 0:
            title = f"Ngan hang tang truong loi nhuan co tuc cao {i}" if is_pos else f"No xau tang cao trich lap du phong {i}"
            topic = "EARNINGS_CAPITAL_DIVIDEND" if is_pos else "ASSET_QUALITY_NPL"
        else:
            title = f"Tin tuc ngan hang tich cuc lai suat ha {i}" if is_pos else f"Rui ro thanh khoan no xau gia tang {i}"
            topic = "CREDIT_DEPOSIT_RATES" if is_pos else "ASSET_QUALITY_NPL"

        rows_silver.append(
            {
                "article_id": aid,
                "title": title,
                "summary": f"Tom tat chi tiet {title}",
                "published_at": f"{dt.isoformat()} 10:00:00",
                "simhash_64": f"sh_{i:03d}",
                "source_domain": "CAFEF" if is_pos else "VIETSTOCK",
                "banking_topic_code": topic,
                "is_quant_relevant": 1,
                "salience_score": 0.9,
                "primary_ticker": "VCB",
            }
        )
        car = float((0.02 if is_pos else -0.02) + rng.normal(0, 0.002))
        if seed_car_flip and dt >= date(2025, 1, 1):
            car = -car * 3.0
        rows_events.append(
            {
                "article_id": aid,
                "symbol": "VCB",
                "car_0_plus2": car,
            }
        )

    # Add a SECTOR article without event study row
    rows_silver.append(
        {
            "article_id": "art_sector",
            "title": "NHNN dieu hanh lai suat lien ngan hang",
            "summary": "Chinh sach tien te on dinh ty gia",
            "published_at": "2025-06-01 10:00:00",
            "simhash_64": "sh_sector",
            "source_domain": "THOIBAONGANHANG",
            "banking_topic_code": "SBV_MONETARY_POLICY",
            "is_quant_relevant": 1,
            "salience_score": 0.85,
            "primary_ticker": "",
        }
    )
    df_silver = pd.DataFrame(rows_silver)
    df_events = pd.DataFrame(rows_events)
    return df_silver, df_events


def test_train_and_score_zero_leakage_and_sector_contract() -> None:
    cal = [date(2022, 6, 1), date(2023, 6, 1), date(2024, 6, 1), date(2025, 6, 1), date(2025, 6, 2)]
    df_s1, df_e1 = _build_synthetic_corpus(seed_car_flip=False)
    df_s2, df_e2 = _build_synthetic_corpus(seed_car_flip=True)

    df_fact = pd.concat(
        [
            df_e1[["article_id", "symbol"]],
            pd.DataFrame([{"article_id": "art_sector", "symbol": "SECTOR"}]),
        ],
        ignore_index=True,
    )

    res1, meta1 = train_and_score_news_ml(df_s1, df_e1, df_fact, cal)
    res2, _ = train_and_score_news_ml(df_s2, df_e2, df_fact, cal)

    # Zero-Leakage: mutating TEST CAR must not change TRAIN/VAL/TEST model predictions
    assert np.allclose(
        res1["ml_predicted_car"].dropna().to_numpy(),
        res2["ml_predicted_car"].dropna().to_numpy(),
        atol=1e-12,
    )
    assert meta1["tfidf_dtype"] == "float32"

    # Probability simplex for Funnel 1 tone
    tone_sum = res1["ml_tone_neg_prob"] + res1["ml_tone_neu_prob"] + res1["ml_tone_pos_prob"]
    assert np.allclose(tone_sum.to_numpy(), 1.0, atol=1e-6)

    # SECTOR row contract
    sec = res1[res1["symbol"] == "SECTOR"].iloc[0]
    assert sec["ml_impact_class"] == "SECTOR_MACRO"
    assert pd.isna(sec["ml_predicted_car"])
    assert pd.notna(sec["article_id"]) and pd.notna(sec["symbol"])


def test_load_manual_calibration_labels_and_topic_breakdown(tmp_path) -> None:
    csv_path = tmp_path / "manual_sample.csv"
    rows = []
    for i in range(15):
        rows.append(
            {
                "article_id": f"art_{i:03d}",
                "manual_topic": "ASSET_QUALITY_NPL" if i % 2 == 0 else "EARNINGS_CAPITAL_DIVIDEND",
                "manual_tone": "POS" if i % 2 == 0 else "NEG",
            }
        )
    rows.append({"article_id": "art_099", "manual_topic": "", "manual_tone": "  "})
    pd.DataFrame(rows).to_csv(csv_path, index=False)

    loaded = load_manual_calibration_labels(csv_path)
    assert len(loaded) == 15
    assert "art_099" not in set(loaded["article_id"])

    cal = [date(2022, 6, 1), date(2023, 6, 1), date(2024, 6, 1), date(2025, 6, 1), date(2025, 6, 2)]
    df_s, df_e = _build_synthetic_corpus(seed_car_flip=False)
    df_fact = df_e[["article_id", "symbol"]].copy()
    res, meta = train_and_score_news_ml(df_s, df_e, df_fact, cal, manual_labels_df=loaded)
    assert meta["funnel1_label_source"] == "manual_csv"

    topic_df = evaluate_event_study_by_topic(res, df_e, split_name="TEST")
    assert "ALL_EVENTS" in set(topic_df["topic_code"])
    assert "NOISE_FILTERED" in set(topic_df["topic_code"])
    assert (topic_df["fdr_q_value"] >= topic_df["p_value"] - 1e-12).all()


def test_context_aware_tone_inversion_phrases() -> None:
    articles = pd.DataFrame(
        {
            "article_id": ["p1", "p2", "p3"],
            "split_partition": ["TRAIN", "TRAIN", "TRAIN"],
            "is_quant_relevant": [1, 1, 1],
            "banking_topic_code": ["ASSET_QUALITY_NPL", "ASSET_QUALITY_NPL", "ASSET_QUALITY_NPL"],
            "text_input": [
                "Tỷ lệ nợ xấu giảm mạnh xuống mức thấp kỷ lục",
                "Áp lực nợ xấu tăng cao và lỗ lũy kế gia tăng",
                "Chi phí trích lập dự phòng giảm giúp lợi nhuận tăng",
            ],
        }
    )
    empty_events = pd.DataFrame(columns=["article_id", "car_0_plus2"])
    _, tones = _build_funnel1_targets(articles, empty_events)
    assert list(tones) == ["POS", "NEG", "POS"]
