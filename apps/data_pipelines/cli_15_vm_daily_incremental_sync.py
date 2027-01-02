"""CLI Stage 21: Lightweight Incremental Daily Sync Runner (Local & Azure VM).

Thin orchestration wrapper backed 100% by shared `src/` cores (no duplicated rules,
no dynamic importlib hacks, no PySpark or SQLite dependency):
- Appends raw incoming batches idempotently to `02_bronze_raw/` via DuckDB out-of-core SQL.
- Applies shared news/macro/market/feature transforms from `src/layer2_silver_curation/`
  and `src/layer3_gold_analytics/`.
- Runs blocking Write-Audit-Publish DQ gate (`pre_gold_dq_gate.py`) before returning 0.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.foundation.storage_io import (
    coerce_temporal_cols as _coerce_temporal_cols,
    load_news_dedup_state,
    upsert_parquet_out_of_core,
)
from src.layer1_bronze_ingestion.bronze_append import append_bronze_parquet_idempotent
from src.layer1_bronze_ingestion.investor_flow_collector import InvestorFlowCollector
from src.layer1_bronze_ingestion.macro_collector import (
    VCB_JSON_FX_URL,
    WICHART_LSLNH_URL,
    YAHOO_FX_URL,
    fetch_vcb_json_usd_sell,
    fetch_wichart_interbank_on_with_date,
    fetch_yahoo_vnd_series,
)
from src.layer1_bronze_ingestion.market_collector import MarketCollector
from src.layer1_bronze_ingestion.news_collector import CAFEF_RSS_ENDPOINTS, NewsCrawler
from src.layer2_silver_curation.contracts.batch_guard import guard_batch_before_write, resolve_dlq_root
from src.layer2_silver_curation.macro_curator import apply_daily_macro_overlay
from src.layer2_silver_curation.market_curator import (
    get_daily_price_limit_pct,
    resample_weekly_from_daily,
)
from src.layer2_silver_curation.news_nlp.news_rules import (
    classify_noise_reason as _classify_noise_reason,
    detect_bank_tickers_strict as _detect_bank_tickers_strict,
    infer_topic_code as _infer_topic_code,
    is_banking_relevant as _is_banking_relevant,
    normalize_news_url as _normalize_news_url,
    normalize_title_key as _normalize_title_key,
)
from src.layer2_silver_curation.pre_gold_dq_gate import evaluate_staging_dq_gate
from src.layer3_gold_analytics.feature_store_builder import compute_incremental_bank_features

MARKET_INDICES = ["VNINDEX", "VN30", "VNFINLEAD"]
CALENDAR_TARGET_END = date(2027, 5, 31)
FIXED_VN_HOLIDAYS_2027 = {date(2027, 1, 1), date(2027, 4, 30), date(2027, 5, 1)}
MATERIALIZED_TABLES = (
    "gold.fact_market_bars",
    "gold.fact_market_indices",
    "gold.fact_investor_flow",
    "gold.fact_news_signals",
    "gold.fact_macro_daily",
    "mdm.vn_trading_calendar",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_parquet_atomic(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(path)


def _article_id_from_url(url: str) -> str:
    return hashlib.md5(str(url or "").strip().lower().encode("utf-8")).hexdigest()


def _domain_from_url(url: str) -> str:
    try:
        return urlparse(str(url or "")).netloc.lower().removeprefix("www.") or "unknown"
    except Exception:
        return "unknown"


def _data_paths(data_root: Path) -> Dict[str, Path]:
    return {
        "duckdb": data_root / "banking_lakehouse.duckdb",
        "mdm_banks": data_root / "01_reference_mdm" / "entities" / "mdm_banks.parquet",
        "mdm_calendar": data_root / "01_reference_mdm" / "calendar" / "mdm_vn_trading_calendar.parquet",
        "dim_date": data_root / "04_gold_analytical" / "star_schema" / "dimensions" / "gold_dim_date.parquet",
        "bronze_bars": data_root / "02_bronze_raw" / "market_bars" / "bronze_market_bars.parquet",
        "bronze_news": data_root / "02_bronze_raw" / "news_articles" / "bronze_news_articles.parquet",
        "bronze_macro": data_root / "02_bronze_raw" / "macro" / "bronze_macro_indicators.parquet",
        "bronze_flow": data_root / "02_bronze_raw" / "investor_flow" / "bronze_investor_flow.parquet",
        "silver_bars": data_root / "03_silver_curated" / "validated" / "market_bars_clean" / "silver_market_bars_clean.parquet",
        "gold_bars": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_bars.parquet",
        "gold_features": data_root / "04_gold_analytical" / "quant_feature_store" / "gold_fact_bank_features.parquet",
        "gold_indices": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_market_indices.parquet",
        "gold_flow": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_investor_flow.parquet",
        "silver_news": data_root / "03_silver_curated" / "validated" / "news_curated" / "silver_news_articles_enriched.parquet",
        "gold_news": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_news_signals.parquet",
        "quarantine_news": data_root / "03_silver_curated" / "quarantine" / "quarantine_news_articles.parquet",
        "silver_macro": data_root / "03_silver_curated" / "validated" / "silver_macro_daily_aligned.parquet",
        "gold_macro": data_root / "04_gold_analytical" / "star_schema" / "facts" / "gold_fact_macro_daily.parquet",
    }


def _build_calendar_rows(start_dt: date, end_dt: date, dow_col: str) -> pd.DataFrame:
    rows = []
    cur = start_dt
    while cur <= end_dt:
        iso_dow = cur.isoweekday()
        is_wknd = 1 if iso_dow >= 6 else 0
        is_holiday = cur in FIXED_VN_HOLIDAYS_2027
        is_trading = 0 if (is_wknd or is_holiday) else 1
        status = "WEEKEND_CLOSED" if is_wknd else ("HOLIDAY_CLOSED" if is_holiday else "OPEN_TRADING_DAY")
        q = (cur.month - 1) // 3 + 1
        rows.append(
            {
                "date_id": cur,
                "year": cur.year,
                "quarter": q,
                "month": cur.month,
                "week_of_year": int(cur.isocalendar()[1]),
                "day_of_month": cur.day,
                dow_col: iso_dow,
                "quarter_label": f"{cur.year}-Q{q}",
                "month_label": f"{cur.year}-{cur.month:02d}",
                "is_trading_day": is_trading,
                "is_weekend": is_wknd,
                "session_status": status,
            }
        )
        cur += timedelta(days=1)
    return pd.DataFrame(rows)


def extend_calendars(paths: Dict[str, Path], target_end: date = CALENDAR_TARGET_END) -> Dict[str, int]:
    added: Dict[str, int] = {"mdm_calendar_added": 0, "dim_date_added": 0}
    for key, dow_col, out_key in (
        ("mdm_calendar", "day_of_week_iso", "mdm_calendar_added"),
        ("dim_date", "day_of_week", "dim_date_added"),
    ):
        pq_path = paths[key]
        df = pd.read_parquet(pq_path)
        max_dt = pd.to_datetime(df["date_id"]).dt.date.max()
        if max_dt >= target_end:
            continue
        new_rows = _build_calendar_rows(max_dt + timedelta(days=1), target_end, dow_col)[list(df.columns)]
        new_rows["date_id"] = pd.to_datetime(new_rows["date_id"]).dt.date
        merged = pd.concat([df, new_rows], ignore_index=True)
        merged["date_id"] = pd.to_datetime(merged["date_id"]).dt.date
        merged = merged.drop_duplicates(subset=["date_id"], keep="last").sort_values("date_id").reset_index(drop=True)
        _write_parquet_atomic(merged, pq_path)
        added[out_key] = len(merged) - len(df)
    return added


def _normalize_bar_units(df_raw: pd.DataFrame, exchange_map: Dict[str, str], timeframe: str) -> pd.DataFrame:
    df = df_raw.copy()
    for col in ("open", "high", "low", "close"):
        vals = pd.to_numeric(df[col], errors="coerce")
        is_raw_vnd = vals > 500.0
        df[f"{col}_vnd"] = vals.where(is_raw_vnd, vals * 1000.0)
        df[col] = (vals / 1000.0).where(is_raw_vnd, vals)
    df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).astype("int64")
    df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d %H:%M:%S")
    df["symbol"] = df["symbol"].astype(str).str.upper()
    df["ticker"] = df["symbol"]
    df["timeframe"] = timeframe
    df["resolution"] = timeframe
    df["exchange"] = df["symbol"].map(exchange_map).fillna("HOSE")
    df["daily_price_limit_pct"] = df["exchange"].map(get_daily_price_limit_pct)
    df["trading_date"] = pd.to_datetime(df["timestamp"]).dt.date
    df["bar_time"] = pd.to_datetime(df["timestamp"])
    df["date_id"] = df["trading_date"]
    df["value"] = (df["close"] * df["volume"]) / 1_000_000.0
    df["is_anomaly"] = 0
    df["data_tier"] = "REAL_API"
    df["_ingested_at"] = _now_iso()
    df["_source"] = "ENTRADE_API"
    df["_source_url"] = "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock"
    df["_pipeline_version"] = "cli_15_v2"
    df["_payload_hash"] = [
        hashlib.md5(f"{s}|{tf}|{ts}|{c}|{v}".encode("utf-8")).hexdigest()
        for s, tf, ts, c, v in zip(df["symbol"], df["timeframe"], df["timestamp"], df["close"], df["volume"])
    ]
    df["_id"] = [
        hashlib.md5(f"{s}|{tf}|{ts}".encode("utf-8")).hexdigest()
        for s, tf, ts in zip(df["symbol"], df["timeframe"], df["timestamp"])
    ]
    return df


def sync_market_bars_and_indices(
    paths: Dict[str, Path],
    symbols: List[str],
    exchange_map: Dict[str, str],
    skip_fetch: bool = False,
) -> Dict[str, int]:
    stats = {"bars_added": 0, "bronze_bars_appended": 0, "indices_added": 0, "bars_1w_updated": 0}
    if skip_fetch:
        return stats

    mc = MarketCollector(timeout=15, max_retries=3)
    today_str = date.today().strftime("%Y-%m-%d")
    silver_df = pd.read_parquet(paths["silver_bars"])
    gold_df = pd.read_parquet(paths["gold_bars"])
    old_gold_len = len(gold_df)
    silver_cols, gold_cols = list(silver_df.columns), list(gold_df.columns)

    new_frames: List[pd.DataFrame] = []
    for tf in ("1D", "1H", "15m"):
        tf_rows = gold_df[gold_df["timeframe"] == tf]
        start_dt = (
            max(pd.to_datetime(tf_rows["bar_time"]).max().date() - timedelta(days=2), date.today() - timedelta(days=90))
            if not tf_rows.empty
            else date.today() - timedelta(days=90)
        )
        start_str = start_dt.strftime("%Y-%m-%d")
        print(f"  [MARKET] Fetching {tf} from {start_str} to {today_str} ({len(symbols)} banks)...")
        for sym in symbols:
            try:
                raw = mc.fetch_bars(sym, start_str, today_str, timeframe=tf)
                if raw is not None and not raw.empty:
                    new_frames.append(_normalize_bar_units(raw, exchange_map, tf))
            except Exception as exc:
                print(f"    [WARN] {sym} {tf} failed: {exc}")
            time.sleep(0.05)

    if new_frames:
        incoming = pd.concat(new_frames, ignore_index=True)
        # Mandatory raw append to Bronze matching exact historical `bronze_market_bars.parquet` schema
        now_brz = _now_iso()
        batch_id_mkt = f"CLI21_MKT_{date.today().strftime('%Y%m%d')}"
        bronze_bars_df = pd.DataFrame(
            {
                "ingestion_id": incoming["_id"].astype(str),
                "dedup_key": incoming["_payload_hash"].astype(str),
                "batch_id": batch_id_mkt,
                "target_scope": "27_VN_BANKS",
                "source_name": "ENTRADE_API",
                "source_url": incoming["_source_url"].astype(str),
                "ingested_at": now_brz,
                "raw_storage_path": "02_bronze_raw/market_bars/bronze_market_bars.parquet",
                "checksum_md5": incoming["_payload_hash"].astype(str),
                "http_status": 200,
                "ticker": incoming["symbol"].astype(str),
                "exchange": incoming["exchange"].astype(str),
                "resolution": incoming["timeframe"].astype(str),
                "trading_date": incoming["trading_date"].astype(str),
                "bar_timestamp_raw": incoming["timestamp"].astype(str),
                "bar_timestamp_utc": incoming["timestamp"].astype(str),
                "data_vendor_adjusted": True,
                "adjustment_type": "SPLIT_DIVIDEND_ADJ",
                "currency": "VND",
                "open_raw": incoming["open_vnd"].astype(float),
                "high_raw": incoming["high_vnd"].astype(float),
                "low_raw": incoming["low_vnd"].astype(float),
                "close_raw": incoming["close_vnd"].astype(float),
                "volume_raw": incoming["volume"].astype("int64"),
                "value_raw": incoming["value"].astype(float),
                "data_tier": incoming["data_tier"].astype(str),
            }
        )
        brz_res = append_bronze_parquet_idempotent(
            bronze_bars_df,
            paths["bronze_bars"],
            source_name="ENTRADE_API",
            source_url_col="source_url",
            key_cols=("ticker", "resolution", "bar_timestamp_raw"),
            schema_version="v2.0",
        )
        stats["bronze_bars_appended"] = brz_res.appended_rows
        cb_mkt = guard_batch_before_write("market_bars", incoming, dlq_root=resolve_dlq_root(None if os.getenv("DA2_DLQ_ROOT") else paths["quarantine_news"].parent / "dlq_v2"), batch_id=batch_id_mkt)
        if cb_mkt.blocked:
            stats["cb_tripped"] = 1
            print(f"  [CONTRACT BLOCK] market_bars CB tripped ({cb_mkt.quarantine_ratio:.1%}); skipping Silver/Gold overwrite.")
            return stats
        if not cb_mkt.invalid_df.empty:
            incoming = incoming.iloc[list(cb_mkt.valid_positions)].reset_index(drop=True)

        silver_merged = pd.concat([silver_df, incoming[silver_cols]], ignore_index=True)
        silver_merged["timestamp"] = pd.to_datetime(silver_merged["timestamp"]).dt.strftime("%Y-%m-%d %H:%M:%S")
        silver_merged = silver_merged.drop_duplicates(subset=["symbol", "timeframe", "timestamp"], keep="last")

        gold_merged = pd.concat([gold_df, incoming[gold_cols]], ignore_index=True)
        gold_merged["bar_time"] = pd.to_datetime(gold_merged["bar_time"])
        gold_merged = gold_merged.drop_duplicates(subset=["symbol", "timeframe", "bar_time"], keep="last")

        w1_resampled = resample_weekly_from_daily(silver_merged[silver_merged["timeframe"] == "1D"].copy())
        if not w1_resampled.empty:
            cutoff_mon = pd.Timestamp("2026-09-28")
            w1_recent = w1_resampled[w1_resampled["bar_time"] >= cutoff_mon]
            stats["bars_1w_updated"] = len(w1_recent)
            silver_merged = silver_merged[~((silver_merged["timeframe"] == "1W") & (pd.to_datetime(silver_merged["timestamp"]) >= cutoff_mon))]
            silver_merged = pd.concat([silver_merged, w1_recent[silver_cols]], ignore_index=True).drop_duplicates(subset=["symbol", "timeframe", "timestamp"], keep="last")
            gold_merged = gold_merged[~((gold_merged["timeframe"] == "1W") & (pd.to_datetime(gold_merged["bar_time"]) >= cutoff_mon))]
            gold_merged = pd.concat([gold_merged, w1_recent[gold_cols]], ignore_index=True).drop_duplicates(subset=["symbol", "timeframe", "bar_time"], keep="last")

        silver_merged = _coerce_temporal_cols(silver_merged, date_cols=("trading_date",))
        gold_merged = _coerce_temporal_cols(gold_merged, date_cols=("date_id",), ts_cols=("bar_time",))
        _write_parquet_atomic(silver_merged.sort_values(["symbol", "timeframe", "timestamp"]).reset_index(drop=True), paths["silver_bars"])
        gold_merged = gold_merged.sort_values(["symbol", "timeframe", "bar_time"]).reset_index(drop=True)
        _write_parquet_atomic(gold_merged, paths["gold_bars"])
        stats["bars_added"] = len(gold_merged) - old_gold_len
        print(f"  [MARKET] Bronze +{brz_res.appended_rows:,} | Gold {old_gold_len:,} -> {len(gold_merged):,} ({stats['bars_added']:+,})")

    idx_df = pd.read_parquet(paths["gold_indices"])
    old_idx_len = len(idx_df)
    idx_start_str = (pd.to_datetime(idx_df["trading_date"]).max().date() - timedelta(days=5)).strftime("%Y-%m-%d")
    idx_frames = []
    for idx_code in MARKET_INDICES:
        try:
            raw_idx = mc.fetch_index_bars(idx_code, start_date=idx_start_str, end_date=today_str, timeframe="1D")
            if raw_idx is not None and not raw_idx.empty:
                raw_idx = raw_idx.copy()
                raw_idx["trading_date"] = pd.to_datetime(raw_idx["timestamp"]).dt.strftime("%Y-%m-%d")
                raw_idx["data_tier"] = "REAL_API"
                idx_frames.append(raw_idx[list(idx_df.columns)])
        except Exception as exc:
            print(f"    [WARN] index {idx_code} failed: {exc}")
    if idx_frames:
        idx_merged = pd.concat([idx_df] + idx_frames, ignore_index=True).drop_duplicates(subset=["symbol", "timeframe", "trading_date"], keep="last")
        idx_merged = idx_merged.sort_values(["symbol", "trading_date"]).reset_index(drop=True)
        _write_parquet_atomic(idx_merged, paths["gold_indices"])
        stats["indices_added"] = len(idx_merged) - old_idx_len
    return stats


def sync_investor_flow(paths: Dict[str, Path], symbols: List[str], skip_fetch: bool = False) -> Dict[str, int]:
    if skip_fetch:
        return {"flow_added": 0, "bronze_flow_appended": 0}
    flow_df = pd.read_parquet(paths["gold_flow"])
    old_len = len(flow_df)
    new_df = InvestorFlowCollector(timeout=15, delay=0.12).collect_all_flows(symbols=symbols, page_size=20)
    if new_df is None or new_df.empty:
        return {"flow_added": 0, "bronze_flow_appended": 0}

    brz_res = append_bronze_parquet_idempotent(
        new_df,
        paths["bronze_flow"],
        source_name="CAFEF_FLOW_API",
        key_cols=("symbol", "trading_date"),
        schema_version="v1.0",
    )
    aligned = new_df.copy()
    for c in flow_df.columns:
        if c not in aligned.columns:
            aligned[c] = None
    merged = pd.concat([flow_df, aligned[list(flow_df.columns)]], ignore_index=True).drop_duplicates(subset=["symbol", "trading_date"], keep="last")
    merged = merged.sort_values(["symbol", "trading_date"]).reset_index(drop=True)
    _write_parquet_atomic(merged, paths["gold_flow"])
    added = len(merged) - old_len
    print(f"  [FLOW] Bronze +{brz_res.appended_rows:,} | Gold {old_len:,} -> {len(merged):,} ({added:+,})")
    return {"flow_added": added, "bronze_flow_appended": brz_res.appended_rows}


def sync_news(paths: Dict[str, Path], symbols: List[str], skip_fetch: bool = False) -> Dict[str, int]:
    if skip_fetch:
        return {"news_added": 0, "bronze_news_appended": 0, "news_quarantined": 0}

    gc.collect()
    seen_ids, seen_titles, old_gold_len, old_quar_len = load_news_dedup_state(
        paths["silver_news"], paths["gold_news"], paths["quarantine_news"], _normalize_title_key
    )

    crawler = NewsCrawler(timeout=15, max_retries=3)
    raw_items: List[Dict[str, Any]] = []
    for tag, rss_url in CAFEF_RSS_ENDPOINTS:
        try:
            raw_items.extend(crawler.fetch_rss_feed(rss_url, source_tag=tag) or [])
        except Exception as exc:
            print(f"    [WARN] RSS {tag} failed: {exc}")
    try:
        raw_items.extend(crawler.crawl_vneconomy_banking(max_pages=1) or [])
    except Exception as exc:
        print(f"    [WARN] VnEconomy failed: {exc}")

    # Append 100% raw fetched items (unfiltered) to Bronze via DuckDB out-of-core SQL
    now_str = _now_iso()
    raw_bronze_rows = []
    for it in raw_items:
        url = _normalize_news_url(it.get("url") or it.get("link") or "")
        title = str(it.get("title") or "").strip()
        if not url or not title:
            continue
        raw_bronze_rows.append(
            {
                "article_id": _article_id_from_url(url),
                "title": title,
                "summary": str(it.get("summary") or it.get("description") or "").strip(),
                "content": str(it.get("content") or it.get("summary") or "").strip(),
                "url": url,
                "source_domain": _domain_from_url(url),
                "image_url": str(it.get("image_url") or ""),
                "published_at": str(it.get("published_at") or "").strip(),
            }
        )
    bronze_news_appended = 0
    if raw_bronze_rows:
        batch_id_news = f"CLI15_NEWS_{date.today().strftime('%Y%m%d')}"
        news_brz_df = pd.DataFrame(
            [
                {
                    "ingestion_id": r["article_id"],
                    "dedup_key": r["article_id"],
                    "batch_id": batch_id_news,
                    "target_scope": "VIETNAM_BANKING_NEWS",
                    "source_name": r["source_domain"].split(".")[0].upper(),
                    "source_url": r["url"],
                    "ingested_at": now_str,
                    "raw_storage_path": "02_bronze_raw/news_articles/bronze_news_articles.parquet",
                    "checksum_md5": hashlib.md5(f"{r['url']}|{r['title']}".encode("utf-8")).hexdigest(),
                    "http_status": 200,
                    "source_article_id": r["article_id"],
                    "published_at_raw": r["published_at"],
                    "published_at_utc": r["published_at"],
                    "title": r["title"],
                    "category_tag": "",
                    "author_raw": "",
                    "tagged_tickers": [],
                    "summary_raw": r["summary"],
                    "content_raw": r["content"],
                    "image_url_raw": r["image_url"],
                }
                for r in raw_bronze_rows
            ]
        )
        brz_res = append_bronze_parquet_idempotent(
            news_brz_df,
            paths["bronze_news"],
            source_name="CAFEF_VNECONOMY_RSS",
            source_url_col="source_url",
            key_cols=("source_url",),
            schema_version="v2.0",
        )
        bronze_news_appended = brz_res.appended_rows
        cb_news = guard_batch_before_write("news_articles", pd.DataFrame(raw_bronze_rows), dlq_root=resolve_dlq_root(None if os.getenv("DA2_DLQ_ROOT") else paths["quarantine_news"].parent / "dlq_v2"), batch_id=batch_id_news)
        if cb_news.blocked:
            print(f"  [CONTRACT BLOCK] news_articles CB tripped ({cb_news.quarantine_ratio:.1%}); skipping Silver/Gold overwrite.")
            return {"news_added": 0, "bronze_news_appended": bronze_news_appended, "news_quarantined": len(cb_news.invalid_df), "cb_tripped": 1}
        if not cb_news.valid_df.empty:
            coerced_imgs = cb_news.valid_df["image_url"].tolist() if "image_url" in cb_news.valid_df.columns else None
            raw_bronze_rows = [{**raw_bronze_rows[p], **({"image_url": "" if pd.isna(coerced_imgs[i]) else coerced_imgs[i]} if coerced_imgs is not None else {})} for i, p in enumerate(cb_news.valid_positions)]

    bank_set = {s.upper() for s in symbols}
    silver_new: List[Dict[str, Any]] = []
    gold_new: List[Dict[str, Any]] = []
    quar_new: List[Dict[str, Any]] = []

    for row in raw_bronze_rows:
        aid, url, title = row["article_id"], row["url"], row["title"]
        if aid in seen_ids:
            continue
        seen_ids.add(aid)

        summary, content = row["summary"], row["content"]
        pub_dt = pd.to_datetime(row["published_at"], errors="coerce")
        if pd.isna(pub_dt):
            pub_dt = pd.Timestamp.now()
        pub_str, pub_date = pub_dt.strftime("%Y-%m-%d %H:%M:%S"), pub_dt.date()
        src_domain, img = row["source_domain"], row["image_url"]
        title_key = _normalize_title_key(title)

        if title_key and title_key in seen_titles:
            quar_new.append({"article_id": aid, "symbol": "SECTOR", "published_at": pub_str, "title": title, "summary": summary, "url": url, "source": src_domain, "image_url": img, "salience_score": 0.1, "quarantine_reason": "CROSS_SOURCE_DUPLICATE", "quarantined_at": now_str})
            continue

        title_tickers = _detect_bank_tickers_strict(title, "", bank_set)
        detected = title_tickers or _detect_bank_tickers_strict(title, summary, bank_set)
        if not _is_banking_relevant(title, summary, title_tickers):
            quar_new.append({"article_id": aid, "symbol": title_tickers[0] if title_tickers else "SECTOR", "published_at": pub_str, "title": title, "summary": summary, "url": url, "source": src_domain, "image_url": img, "salience_score": 0.1, "quarantine_reason": _classify_noise_reason(title, summary) or "NOT_BANKING_RELATED_CLI21", "quarantined_at": now_str})
            continue

        if title_key:
            seen_titles.add(title_key)
        primary = detected[0] if detected else "SECTOR"
        inferred = ",".join(detected) if detected else "SECTOR"
        topic = _infer_topic_code(title, summary, symbol=primary)
        stream = crawler.classify_stream(title, summary)
        salience = 0.8 if detected else 0.55

        silver_new.append({"article_id": aid, "title": title, "published_at": pub_str, "published_date": pub_date, "summary": summary, "content": content, "url": url, "source": src_domain.split(".")[0], "source_domain": src_domain, "image_url": img, "stream_type": stream, "inferred_tickers": inferred, "primary_ticker": primary, "banking_topic_code": topic, "salience_score": salience, "is_quant_relevant": 1, "simhash_64": hashlib.md5(title.lower().encode("utf-8")).hexdigest()[:16], "sentiment_score": 0.0, "sentiment_label": "NEUTRAL", "sentiment_confidence": 0.5, "_ingested_at": now_str})
        gold_new.append({"article_id": aid, "symbol": primary, "inferred_tickers": inferred, "banking_topic_code": topic, "title": title, "published_time": pub_dt.to_pydatetime().replace(tzinfo=None), "date_id": pub_date, "summary": summary, "content": content, "url": url, "source_domain": src_domain, "image_url": img, "stream_type": stream, "salience_score": salience, "is_quant_relevant": 1, "sentiment_score": 0.0, "sentiment_label": "NEUTRAL", "sentiment_confidence": 0.5})

    if silver_new:
        upsert_parquet_out_of_core(paths["silver_news"], silver_new, ("article_id",), date_cols=("published_date",))
    if gold_new:
        upsert_parquet_out_of_core(paths["gold_news"], gold_new, ("article_id", "symbol"), date_cols=("date_id",), ts_cols=("published_time",))
    if quar_new:
        upsert_parquet_out_of_core(paths["quarantine_news"], quar_new, ("article_id",))

    print(f"  [NEWS] Bronze +{bronze_news_appended:,} | Gold +{len(gold_new):,} ({old_gold_len:,} -> {old_gold_len + len(gold_new):,}) | Quar +{len(quar_new):,} ({old_quar_len:,} -> {old_quar_len + len(quar_new):,})")
    return {"news_added": len(gold_new), "bronze_news_appended": bronze_news_appended, "news_quarantined": len(quar_new)}


def sync_macro(paths: Dict[str, Path], target_end: date = CALENDAR_TARGET_END, skip_fetch: bool = False) -> Dict[str, Any]:
    silver_df = pd.read_parquet(paths["silver_macro"])
    gold_df = pd.read_parquet(paths["gold_macro"])
    cal_df = pd.read_parquet(paths["mdm_calendar"])
    old_gold_len = len(gold_df)

    fx_date, fx_sell, fx_source = (None, None, "SKIPPED")
    yahoo_series: list[tuple[str, float]] = []
    fx_central, ib_date, ib_on = None, None, None
    bronze_macro_appended = 0

    if not skip_fetch:
        fx_date, fx_sell, fx_source = fetch_vcb_json_usd_sell()
        yahoo_series = fetch_yahoo_vnd_series()
        if yahoo_series:
            fx_central = yahoo_series[-1][1]
        ib_date, ib_on = fetch_wichart_interbank_on_with_date()
        today_str = date.today().strftime("%Y-%m-%d")
        ib_eff_date = ib_date or today_str
        print(f"  [MACRO] FX_SELL={fx_sell} ({fx_source} @ {fx_date}) | FX_CENTRAL={fx_central} | Interbank O/N={ib_on} @ {ib_eff_date}")

        raw_obs = []
        if fx_date and fx_sell is not None:
            raw_obs.append({"indicator_code": "USD_VND_VCB_SELL", "reference_date": fx_date, "effective_date": fx_date, "value": float(fx_sell), "unit": "VND_PER_USD", "source_tier": fx_source, "_source_url": VCB_JSON_FX_URL})
        for y_dt, y_val in yahoo_series:
            raw_obs.append({"indicator_code": "USD_VND_CENTRAL", "reference_date": y_dt, "effective_date": y_dt, "value": float(y_val), "unit": "VND_PER_USD", "source_tier": "YAHOO_VND_X", "_source_url": YAHOO_FX_URL})
        if ib_on is not None:
            raw_obs.append({"indicator_code": "VNIBOR_ON", "reference_date": ib_eff_date, "effective_date": ib_eff_date, "value": float(ib_on), "unit": "PERCENT_PA", "source_tier": "WICHART_LSLNH", "_source_url": WICHART_LSLNH_URL})
        if raw_obs:
            brz_res = append_bronze_parquet_idempotent(
                pd.DataFrame(raw_obs),
                paths["bronze_macro"],
                source_name="VCB_YAHOO_WICHART_DAILY",
                key_cols=("indicator_code", "effective_date"),
                schema_version="v2.0",
            )
            bronze_macro_appended = brz_res.appended_rows

    silver_out, gold_out, added_rows = apply_daily_macro_overlay(
        silver_df,
        gold_df,
        calendar_df=cal_df,
        target_end=target_end,
        fx_date=fx_date,
        fx_sell=fx_sell,
        yahoo_series=yahoo_series,
        interbank_on=ib_on,
        interbank_date=ib_date,
        aligned_at=_now_iso(),
    )
    _write_parquet_atomic(silver_out, paths["silver_macro"])
    _write_parquet_atomic(gold_out, paths["gold_macro"])
    print(f"  [MACRO] Bronze +{bronze_macro_appended:,} | Gold {old_gold_len:,} -> {len(gold_out):,} ({added_rows:+,})")
    return {"macro_rows_added": added_rows, "bronze_macro_appended": bronze_macro_appended, "fx_source": fx_source, "fx_date": fx_date, "fx_sell": fx_sell, "fx_central": fx_central, "interbank_on": ib_on, "interbank_date": ib_date}


def sync_bank_features(paths: Dict[str, Path]) -> Dict[str, int]:
    feat_path = paths["gold_features"]
    old_df = pd.read_parquet(feat_path)
    bars_df = pd.read_parquet(paths["gold_bars"])
    macro_df = pd.read_parquet(paths["gold_macro"])
    merged, added = compute_incremental_bank_features(old_df, bars_df, macro_df)
    if added != 0 or len(merged) != len(old_df):
        _write_parquet_atomic(merged, feat_path)
        print(f"  [FEATURES] Updated gold.fact_bank_features: {len(old_df):,} -> {len(merged):,} ({added:+,})")
    return {"features_added": added}


def materialize_updated_tables_to_duckdb(paths: Dict[str, Path], materialize_all_updated: bool = False) -> None:
    gc.collect()
    duck_tmp = (Path(tempfile.gettempdir()) / "duckdb_tmp").resolve().as_posix().replace("'", "''")
    (Path(tempfile.gettempdir()) / "duckdb_tmp").mkdir(parents=True, exist_ok=True)
    dconn = duckdb.connect(str(paths["duckdb"]))
    dconn.execute(f"SET temp_directory = '{duck_tmp}';")
    dconn.execute("SET max_memory = '768MB';")
    dconn.execute("SET threads = 2;")
    dconn.execute("SET preserve_insertion_order = false;")
    try:
        targets = [
            ("mdm", "vn_trading_calendar", paths["mdm_calendar"]),
            ("gold", "dim_date", paths["dim_date"]),
            ("silver", "market_bars_clean", paths["silver_bars"]),
            ("gold", "fact_market_bars", paths["gold_bars"]),
            ("gold", "fact_bank_features", paths["gold_features"]),
            ("gold", "fact_market_indices", paths["gold_indices"]),
            ("gold", "fact_investor_flow", paths["gold_flow"]),
            ("silver", "news_articles_enriched", paths["silver_news"]),
            ("gold", "fact_news_signals", paths["gold_news"]),
            ("quarantine", "news_articles", paths["quarantine_news"]),
            ("silver", "macro_daily_aligned", paths["silver_macro"]),
            ("gold", "fact_macro_daily", paths["gold_macro"]),
        ]
        for sch, tbl, pq_path in targets:
            if materialize_all_updated or (sch == "gold" and tbl == "fact_macro_daily"):
                esc_pq = pq_path.as_posix().replace("'", "''")
                rows_t = dconn.execute(
                    "SELECT table_type FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
                    [sch, tbl],
                ).fetchall()
                if rows_t and rows_t[0][0] == "VIEW":
                    dconn.execute(f"DROP VIEW IF EXISTS {sch}.{tbl};")
                dconn.execute(f"CREATE OR REPLACE TABLE {sch}.{tbl} AS SELECT * FROM read_parquet('{esc_pq}');")
    finally:
        dconn.close()


def verify_integrity(
    paths: Dict[str, Path],
    prev_counts: Dict[str, int],
    prev_size: int,
    materialize_duckdb: bool = False,
) -> Dict[str, Any]:
    """Delegate blocking DQ validation to unified `pre_gold_dq_gate.evaluate_staging_dq_gate`."""
    db_path = paths["duckdb"]
    report = evaluate_staging_dq_gate(
        db_path,
        prev_row_counts=prev_counts,
        require_base_tables=MATERIALIZED_TABLES if materialize_duckdb else (),
        expected_bank_count=28,
        min_db_size_bytes=int(prev_size * 0.90) if prev_size > 0 else 0,
        check_bronze_pillars=False,
        check_main_bloat=False,
        check_coa=False,
        check_financial_leakage=False,
    )
    errors: List[str] = []
    for item in report.failed_blocking():
        if item.name.startswith("row_regression_"):
            tbl = item.name.removeprefix("row_regression_")
            errors.append(f"Row regression on {tbl}: {item.observed_value} ({item.threshold})")
        elif item.name == "mdm_banks_count":
            errors.append(f"Expected mdm.banks == 28, got {item.observed_value}")
        elif item.name.startswith("null_pk_"):
            tbl = item.name.removeprefix("null_pk_")
            errors.append(f"NULL PKs in {tbl}: {item.observed_value}")
        else:
            errors.append(f"{item.name}: observed={item.observed_value} (rule: {item.threshold})")

    new_counts: Dict[str, int] = {}
    cur_size = db_path.stat().st_size if db_path.exists() else 0
    if db_path.exists():
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            for fqn in MATERIALIZED_TABLES:
                try:
                    new_counts[fqn] = int(con.execute(f"SELECT COUNT(*) FROM {fqn}").fetchall()[0][0])
                except Exception:
                    pass
        finally:
            con.close()

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "counts": new_counts,
        "db_size_bytes": cur_size,
        "checks_passed": sum(1 for c in report.checks if c.passed),
        "checks_total": len(report.checks),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Unified Lightweight Incremental Daily Sync for DA2 Lakehouse")
    parser.add_argument("--data-root", type=str, default=os.getenv("LAKEHOUSE_DATA_ROOT", r"F:\DA2\storage\data"))
    parser.add_argument("--skip-fetch", action="store_true")
    parser.add_argument("--materialize-duckdb", action="store_true")
    parser.add_argument("--summary-json", type=str, default="")
    args = parser.parse_args()

    t0 = time.time()
    data_root = Path(args.data_root)
    paths = _data_paths(data_root)

    con_pre = duckdb.connect(str(paths["duckdb"]), read_only=True)
    prev_size = paths["duckdb"].stat().st_size
    prev_counts = {tbl: int(con_pre.execute(f"SELECT count(*) FROM {tbl}").fetchall()[0][0]) for tbl in MATERIALIZED_TABLES}
    banks_df = con_pre.execute("SELECT ticker, current_exchange FROM mdm.banks WHERE ticker != 'SECTOR' ORDER BY ticker").fetchdf()
    con_pre.close()

    symbols = [str(s).upper() for s in banks_df["ticker"].tolist()]
    exchange_map = {str(r["ticker"]).upper(): str(r["current_exchange"]).upper() for _, r in banks_df.iterrows()}

    print("=" * 72)
    print(f"CLI 15 (UNIFIED v2): root={data_root} | banks={len(symbols)} | materialize={args.materialize_duckdb}")
    print("=" * 72)

    s0 = extend_calendars(paths)
    s1 = sync_market_bars_and_indices(paths, symbols, exchange_map, skip_fetch=args.skip_fetch)
    s2 = sync_investor_flow(paths, symbols, skip_fetch=args.skip_fetch)
    s3 = sync_news(paths, symbols, skip_fetch=args.skip_fetch)
    s4 = sync_macro(paths, skip_fetch=args.skip_fetch)
    s5 = sync_bank_features(paths)

    materialize_updated_tables_to_duckdb(paths, materialize_all_updated=args.materialize_duckdb)
    gate = verify_integrity(paths, prev_counts, prev_size, materialize_duckdb=args.materialize_duckdb)

    cb_total = int(s1.get("cb_tripped", 0) or 0) + int(s3.get("cb_tripped", 0) or 0)
    summary = {
        "status": "ok" if (gate["ok"] and cb_total == 0) else "failed",
        "finished_at": _now_iso(),
        "duration_sec": round(time.time() - t0, 2),
        "stage0_calendar": s0,
        "stage1_market": s1,
        "stage2_flow": s2,
        "stage3_news": s3,
        "stage4_macro": s4,
        "stage5_features": s5,
        "bronze_appended_total": (
            s1["bronze_bars_appended"]
            + s2["bronze_flow_appended"]
            + s3["bronze_news_appended"]
            + s4["bronze_macro_appended"]
        ),
        "total_new_rows": (
            s0["mdm_calendar_added"]
            + s1["bars_added"]
            + s1["indices_added"]
            + s2["flow_added"]
            + s3["news_added"]
            + s4["macro_rows_added"]
        ),
        "contracts_cb_tripped": cb_total,
        "integrity_gate": gate,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.summary_json:
        out_p = Path(args.summary_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    return 0 if (gate["ok"] and cb_total == 0) else (2 if cb_total > 0 else 1)


if __name__ == "__main__":
    raise SystemExit(main())
