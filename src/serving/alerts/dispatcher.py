"""Reverse-ETL dispatch engine: scheduled digests, intraday watcher, preview send, and outbox drain."""

from __future__ import annotations

import hashlib
import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence
from urllib.parse import urlencode

import duckdb
import pandas as pd

from config.paths import DUCKDB_LAKEHOUSE_PATH
from src.serving.alerts.digest_builder import (
    TZ_ICT,
    build_cross_pillar_digest,
    get_api_base_url,
    get_web_base_url,
    render_digest_email,
    render_intraday_alert_email,
)
from src.serving.alerts.providers import EmailMessagePayload, EmailProvider, build_email_provider
from src.serving.alerts.store import AlertsStore, compute_idempotency_key
from src.serving.alerts.tokens import TokenPurpose, create_signed_token, sanitize_error_for_log

logger = logging.getLogger(__name__)

MarketFetcher = Callable[[str, str], Optional[pd.DataFrame]]
NewsFetcher = Callable[[], List[Dict[str, Any]]]


class DailyQuotaExceededError(RuntimeError):
    """Raised when global outbound daily email cap has been exhausted."""


def get_daily_quota_cap() -> int:
    try:
        return max(1, int(os.getenv("EMAIL_DAILY_QUOTA_CAP") or "400"))
    except ValueError:
        return 400


def get_confirm_daily_quota_cap() -> int:
    """Reserve >= 85% of global email quota for verified ACTIVE subscribers."""
    return max(10, int(get_daily_quota_cap() * 0.15))


def _now_ict(now_ict: Optional[datetime] = None) -> datetime:
    if now_ict is None:
        return datetime.now(TZ_ICT)
    if now_ict.tzinfo is None:
        return now_ict.replace(tzinfo=TZ_ICT)
    return now_ict.astimezone(TZ_ICT)


def _now_utc(now_utc: Optional[datetime] = None) -> datetime:
    if now_utc is None:
        return datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=timezone.utc)
    return now_utc.astimezone(timezone.utc)


def build_action_urls(sub: Dict[str, Any]) -> Dict[str, str]:
    """Generate split web (clickable) and API (RFC 8058 One-Click) URLs for a subscription."""
    sub_id = str(sub["id"])
    ver = int(sub["token_version"])
    web_base = get_web_base_url()
    api_base = get_api_base_url()

    manage_tok = create_signed_token(sub_id, TokenPurpose.MANAGE, ver)
    unsub_tok = create_signed_token(sub_id, TokenPurpose.UNSUBSCRIBE, ver)

    return {
        "manage_url": f"{web_base}/alerts/manage?{urlencode({'token': manage_tok})}",
        "web_unsubscribe_url": f"{web_base}/alerts/unsubscribe?{urlencode({'token': unsub_tok})}",
        "api_unsubscribe_url": f"{api_base}/api/v1/alerts/unsubscribe?{urlencode({'token': unsub_tok})}",
    }


def is_vn_trading_day(
    target_date: date,
    duckdb_path: Optional[Path | str] = None,
) -> bool:
    """Check mdm.vn_trading_calendar (read_only=True); fallback to Mon-Fri only if date is absent."""
    db_file = Path(duckdb_path) if duckdb_path is not None else Path(DUCKDB_LAKEHOUSE_PATH)
    if db_file.exists():
        con = duckdb.connect(str(db_file), read_only=True)
        try:
            tbl = con.execute(
                """
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'mdm' AND table_name = 'vn_trading_calendar'
                LIMIT 1
                """
            ).fetchone()
            if tbl is not None:
                row = con.execute(
                    """
                    SELECT COALESCE(TRY_CAST(is_trading_day AS INTEGER), 0)
                    FROM mdm.vn_trading_calendar
                    WHERE date_id = CAST(? AS DATE)
                    LIMIT 1
                    """,
                    [target_date.isoformat()],
                ).fetchone()
                if row is not None:
                    return int(row[0]) == 1
        finally:
            con.close()
    return target_date.weekday() < 5


def compute_session_progress_ratio(now_ict: datetime) -> float:
    """Compute elapsed fraction of Vietnam trading day (09:00-11:30, 13:00-14:45 = 255 min), clamped [0.15, 1.0]."""
    minutes = now_ict.hour * 60 + now_ict.minute
    if minutes <= 9 * 60:
        elapsed = 0
    elif minutes <= 11 * 60 + 30:
        elapsed = minutes - 9 * 60
    elif minutes <= 13 * 60:
        elapsed = 150
    elif minutes <= 14 * 60 + 45:
        elapsed = 150 + (minutes - 13 * 60)
    else:
        elapsed = 255
    return max(0.15, min(1.0, elapsed / 255.0))


def drain_outbox(
    store: AlertsStore,
    provider: Optional[EmailProvider] = None,
    *,
    limit: int = 100,
    outbox_id: Optional[int] = None,
    quota_cap: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Atomically claim and send due outbox rows respecting daily quota and exponential backoff -> DEAD_LETTER."""
    active_provider = provider if provider is not None else build_email_provider()
    ref_utc = _now_utc(now_utc)
    cap = get_daily_quota_cap() if quota_cap is None else int(quota_cap)
    sent_today = store.count_sent_today_utc(now_utc=ref_utc)
    remaining = max(0, cap - sent_today)

    if remaining <= 0:
        logger.warning("Daily email quota cap reached (%d/%d); deferring outbox drain.", sent_today, cap)
        return {
            "sent_count": 0,
            "failed_count": 0,
            "sent_outbox_ids": [],
            "provider_message_ids": {},
            "quota_deferred": True,
        }

    due_rows = store.claim_due_outbox(
        limit=min(int(limit), remaining),
        outbox_id=outbox_id,
        now_utc=ref_utc,
    )
    sent_count = 0
    failed_count = 0
    sent_outbox_ids: List[int] = []
    provider_message_ids: Dict[int, str] = {}

    for row in due_rows:
        if not (row.get("to_email") or "").strip():
            continue
        payload = EmailMessagePayload(
            to_email=row["to_email"],
            subject=row["subject"],
            html_body=row["html_body"],
            text_body=row["text_body"],
            unsubscribe_url=row.get("unsubscribe_url"),
            idempotency_key=row["idempotency_key"],
        )
        try:
            msg_id = active_provider.send(payload)
            completed_utc = ref_utc if now_utc is not None else datetime.now(timezone.utc)
            store.mark_outbox_sent(row["id"], msg_id, now_utc=completed_utc)
            sent_count += 1
            sent_outbox_ids.append(int(row["id"]))
            provider_message_ids[int(row["id"])] = msg_id
        except Exception as exc:
            safe_err = sanitize_error_for_log(exc)
            logger.warning(
                "Outbox delivery failed for outbox_id=%s sub_hash=%s: %s",
                row["id"],
                str(row.get("email_hash", ""))[:12],
                safe_err,
            )
            failed_utc = ref_utc if now_utc is not None else datetime.now(timezone.utc)
            store.mark_outbox_failed(row["id"], safe_err, now_utc=failed_utc)
            failed_count += 1

    return {
        "sent_count": sent_count,
        "failed_count": failed_count,
        "sent_outbox_ids": sent_outbox_ids,
        "provider_message_ids": provider_message_ids,
        "quota_deferred": False,
    }


def run_scheduled_digest(
    *,
    store: AlertsStore,
    provider: Optional[EmailProvider] = None,
    mode: str = "morning-digest",
    duckdb_path: Optional[Path | str] = None,
    now_ict: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compile and idempotently dispatch DAILY (Mon-Fri trading days) and WEEKLY (Mon) digests."""
    t0 = time.monotonic()
    ref_ict = _now_ict(now_ict)
    ref_utc = ref_ict.astimezone(timezone.utc)
    today_date = ref_ict.date()
    today_str = today_date.isoformat()

    mode_norm = (mode or "morning-digest").strip().lower()
    run_job_type = "weekly" if mode_norm == "weekly-digest" else "daily"
    run_id = store.start_dispatch_run(run_job_type, now_utc=ref_utc)

    evaluated_subs = 0
    enqueued_count = 0
    watermark_by_outbox_id: Dict[int, tuple[str, Optional[str]]] = {}

    try:
        if mode_norm == "morning-digest" and not is_vn_trading_day(today_date, duckdb_path=duckdb_path):
            duration = round(time.monotonic() - t0, 4)
            store.finish_dispatch_run(
                run_id,
                status="SKIPPED_HOLIDAY",
                duration_seconds=duration,
                now_utc=ref_utc,
            )
            return {
                "run_id": run_id,
                "job_type": run_job_type,
                "status": "SKIPPED_HOLIDAY",
                "duration_seconds": duration,
                "evaluated_subs": 0,
                "enqueued_count": 0,
                "sent_count": 0,
                "failed_count": 0,
            }

        if mode_norm == "weekly-digest":
            target_freqs = ("WEEKLY",)
        else:
            target_freqs = ("DAILY", "WEEKLY") if ref_ict.weekday() == 0 else ("DAILY",)

        subs = store.list_active_subscriptions(frequencies=target_freqs)
        evaluated_subs = len(subs)

        for sub in subs:
            if not sub.get("symbols"):
                continue
            sub_job_type = "weekly" if sub["frequency"] == "WEEKLY" else "daily"
            idem_key = compute_idempotency_key(sub_job_type.upper(), sub["id"], today_str)
            if store.has_outbox_key(idem_key):
                continue

            digest = build_cross_pillar_digest(
                symbols=sub["symbols"],
                mode=sub_job_type,
                last_news_watermark=sub.get("last_news_watermark"),
                watch_ir_filings=bool(sub.get("rules", {}).get("watch_ir_filings", True)),
                duckdb_path=duckdb_path,
                now_ict=ref_ict,
            )
            urls = build_action_urls(sub)
            rendered = render_digest_email(
                digest=digest,
                mode=sub_job_type,
                manage_url=urls["manage_url"],
                unsubscribe_url=urls["web_unsubscribe_url"],
            )
            outbox_id, inserted = store.enqueue_email(
                idempotency_key=idem_key,
                subscription_id=sub["id"],
                job_type=sub_job_type,
                subject=rendered["subject"],
                html_body=rendered["html_body"],
                text_body=rendered["text_body"],
                unsubscribe_url=urls["api_unsubscribe_url"],
                now_utc=ref_utc,
            )
            if inserted and outbox_id > 0:
                enqueued_count += 1
                watermark_by_outbox_id[outbox_id] = (sub["id"], digest.get("newest_news_watermark"))

        drain_res = drain_outbox(store, provider, now_utc=(ref_utc if now_ict is not None else None))
        sent_set = set(drain_res["sent_outbox_ids"])
        for oid, (sub_id, new_wm) in watermark_by_outbox_id.items():
            if oid in sent_set:
                store.update_digest_watermark(
                    sub_id,
                    last_digest_sent_at=ref_utc.isoformat(),
                    last_news_watermark=new_wm,
                    now_utc=ref_utc,
                )

        store.prune_stale_records(now_utc=ref_utc)
        status = "PARTIAL_ERROR" if drain_res["failed_count"] > 0 else "OK"
        duration = round(time.monotonic() - t0, 4)
        store.finish_dispatch_run(
            run_id,
            status=status,
            duration_seconds=duration,
            evaluated_subs=evaluated_subs,
            enqueued_count=enqueued_count,
            sent_count=drain_res["sent_count"],
            failed_count=drain_res["failed_count"],
            now_utc=ref_utc,
        )
        return {
            "run_id": run_id,
            "job_type": run_job_type,
            "status": status,
            "duration_seconds": duration,
            "evaluated_subs": evaluated_subs,
            "enqueued_count": enqueued_count,
            "sent_count": drain_res["sent_count"],
            "failed_count": drain_res["failed_count"],
        }
    except Exception as exc:
        duration = round(time.monotonic() - t0, 4)
        store.finish_dispatch_run(
            run_id,
            status="FAILED",
            duration_seconds=duration,
            evaluated_subs=evaluated_subs,
            enqueued_count=enqueued_count,
            error_summary=sanitize_error_for_log(exc),
            now_utc=ref_utc,
        )
        raise


def _load_reference_baselines(
    symbols: Sequence[str],
    today_date: date,
    duckdb_path: Optional[Path | str] = None,
) -> Dict[str, Dict[str, float]]:
    """Load previous trading day VND close and 20-day average daily volume from DuckDB (:ro)."""
    db_file = Path(duckdb_path) if duckdb_path is not None else Path(DUCKDB_LAKEHOUSE_PATH)
    if not db_file.exists() or not symbols:
        return {}

    placeholders = ",".join("?" for _ in symbols)
    con = duckdb.connect(str(db_file), read_only=True)
    try:
        rows = con.execute(
            f"""
            SELECT symbol, date_id, close_vnd_norm, volume
            FROM (
                SELECT symbol,
                       date_id,
                       COALESCE(close_vnd, CASE WHEN close < 500 THEN close * 1000.0 ELSE close END) AS close_vnd_norm,
                       volume,
                       ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date_id DESC, bar_time DESC) AS rn
                FROM gold.fact_market_bars
                WHERE timeframe = '1D'
                  AND symbol IN ({placeholders})
                  AND date_id < CAST(? AS DATE)
            )
            WHERE rn <= 20
            ORDER BY symbol ASC, date_id DESC
            """,
            [*symbols, today_date.isoformat()],
        ).fetchall()
    finally:
        con.close()

    grouped: Dict[str, List[tuple[float, float]]] = {}
    for sym, _, c_vnd, vol in rows:
        if c_vnd is not None:
            grouped.setdefault(str(sym), []).append((float(c_vnd), float(vol or 0.0)))

    baselines: Dict[str, Dict[str, float]] = {}
    for sym, items in grouped.items():
        prev_close = items[0][0]
        vols = [v for _, v in items if v > 0]
        ma20_vol = (sum(vols) / len(vols)) if vols else 0.0
        baselines[sym] = {"prev_close_vnd": prev_close, "ma20_vol": ma20_vol}
    return baselines


def _default_market_fetcher(symbol: str, today_str: str) -> Optional[pd.DataFrame]:
    from src.layer1_bronze_ingestion.market_collector import MarketCollector

    collector = MarketCollector(timeout=12, max_retries=2)
    return collector.fetch_bars(symbol=symbol, start_date=today_str, end_date=today_str, timeframe="15m")


def _default_news_fetcher() -> List[Dict[str, Any]]:
    from src.layer1_bronze_ingestion.news_adapters.cafef_adapter import CafeFAdapter

    return CafeFAdapter(timeout=12).fetch_feed(limit=40)


def _is_recent_intraday_article(published_at: str, ref_ict: datetime) -> bool:
    """Keep only articles published today (ICT) or within the last 6 hours so stale RSS items never flood."""
    raw = (published_at or "").strip()
    if not raw:
        return False
    parsed: Optional[datetime] = None
    for candidate in (raw, raw.replace("Z", "+00:00")):
        try:
            parsed = datetime.fromisoformat(candidate)
            break
        except ValueError:
            continue
    if parsed is None:
        return False
    if parsed.tzinfo is None:
        parsed_ict = parsed.replace(tzinfo=TZ_ICT)
    else:
        parsed_ict = parsed.astimezone(TZ_ICT)
    day_start = ref_ict.replace(hour=0, minute=0, second=0, microsecond=0)
    cutoff = min(day_start, ref_ict - timedelta(hours=6))
    return cutoff <= parsed_ict <= (ref_ict + timedelta(minutes=15))


def _classify_intraday_articles(
    raw_articles: List[Dict[str, Any]],
    watched_symbols: set[str],
    ref_ict: datetime,
) -> Dict[str, List[Dict[str, Any]]]:
    """Filter stale RSS articles, match watched bank tickers, and apply news_rules + BankingSentimentScorer."""
    if not raw_articles or not watched_symbols:
        return {}

    from src.layer2_silver_curation.news_nlp.news_rules import classify_news_dataframe
    from src.layer2_silver_curation.news_nlp.sentiment_scorer import BankingSentimentScorer
    from src.layer2_silver_curation.news_nlp.ticker_matcher import TickerMatcher

    matcher = TickerMatcher()
    scorer = BankingSentimentScorer()

    expanded_rows: List[Dict[str, Any]] = []
    for art in raw_articles:
        title = str(art.get("title") or "").strip()
        summary = str(art.get("summary") or "").strip()
        url = str(art.get("url") or "").strip()
        pub_at = str(art.get("published_at") or "").strip()
        if not title or not _is_recent_intraday_article(pub_at, ref_ict):
            continue
        matched = [t for t in matcher.extract_tickers(title, summary) if t in watched_symbols]
        if not matched:
            continue
        art_id = str(
            art.get("article_id")
            or hashlib.sha256((url or title).encode("utf-8")).hexdigest()[:24]
        )
        for sym in matched:
            sent = scorer.score_text(f"{title}. {summary}", target_ticker=sym)
            expanded_rows.append(
                {
                    "article_id": art_id,
                    "symbol": sym,
                    "title": title,
                    "summary": summary,
                    "url": url,
                    "published_at": pub_at,
                    "source_domain": str(art.get("source_domain") or ""),
                    "sentiment_label": sent.label,
                    "sentiment_score": sent.score,
                }
            )

    if not expanded_rows:
        return {}

    df = classify_news_dataframe(pd.DataFrame(expanded_rows))
    out: Dict[str, List[Dict[str, Any]]] = {}
    for rec in df.to_dict(orient="records"):
        nr = rec.get("noise_reason")
        if pd.notna(nr) and str(nr).strip():
            continue
        out.setdefault(str(rec["symbol"]), []).append(rec)
    return out


def run_intraday_watcher(
    *,
    store: AlertsStore,
    provider: Optional[EmailProvider] = None,
    duckdb_path: Optional[Path | str] = None,
    now_ict: Optional[datetime] = None,
    market_fetcher: Optional[MarketFetcher] = None,
    news_fetcher: Optional[NewsFetcher] = None,
) -> Dict[str, Any]:
    """Evaluate live 15m intraday moves & breaking RSS news with TIER1/TIER2 cooldown."""
    t0 = time.monotonic()
    ref_ict = _now_ict(now_ict)
    ref_utc = ref_ict.astimezone(timezone.utc)
    today_date = ref_ict.date()
    today_str = today_date.isoformat()

    run_id = store.start_dispatch_run("intraday", now_utc=ref_utc)

    try:
        if not is_vn_trading_day(today_date, duckdb_path=duckdb_path):
            duration = round(time.monotonic() - t0, 4)
            store.finish_dispatch_run(
                run_id,
                status="SKIPPED_HOLIDAY",
                duration_seconds=duration,
                now_utc=ref_utc,
            )
            return {
                "run_id": run_id,
                "job_type": "intraday",
                "status": "SKIPPED_HOLIDAY",
                "duration_seconds": duration,
                "evaluated_subs": 0,
                "enqueued_count": 0,
                "sent_count": 0,
                "failed_count": 0,
            }

        subs = store.list_active_subscriptions(intraday_only=True)
        evaluated_subs = len(subs)
        watched_symbols = sorted({sym for sub in subs for sym in sub.get("symbols") or []})
        if not watched_symbols:
            duration = round(time.monotonic() - t0, 4)
            store.finish_dispatch_run(
                run_id,
                status="OK",
                duration_seconds=duration,
                evaluated_subs=evaluated_subs,
                now_utc=ref_utc,
            )
            return {
                "run_id": run_id,
                "job_type": "intraday",
                "status": "OK",
                "duration_seconds": duration,
                "evaluated_subs": evaluated_subs,
                "enqueued_count": 0,
                "sent_count": 0,
                "failed_count": 0,
            }

        baselines = _load_reference_baselines(watched_symbols, today_date, duckdb_path=duckdb_path)
        m_fetcher = market_fetcher if market_fetcher is not None else _default_market_fetcher
        n_fetcher = news_fetcher if news_fetcher is not None else _default_news_fetcher
        progress_ratio = compute_session_progress_ratio(ref_ict)

        live_snapshots: Dict[str, Dict[str, float]] = {}
        for sym in watched_symbols:
            base = baselines.get(sym)
            if not base or base["prev_close_vnd"] <= 0:
                continue
            try:
                df_bars = m_fetcher(sym, today_str)
            except Exception as exc:
                logger.warning("Intraday market fetch failed for %s: %s", sym, sanitize_error_for_log(exc))
                continue
            if df_bars is None or df_bars.empty:
                continue
            if market_fetcher is None:
                time.sleep(0.05)

            if "timestamp" in df_bars.columns:
                df_bars = df_bars.sort_values("timestamp")
            closes = pd.to_numeric(df_bars["close"], errors="coerce").dropna()
            closes = closes[closes > 0]
            vols = pd.to_numeric(df_bars["volume"], errors="coerce").fillna(0.0)
            if closes.empty:
                continue
            latest_close = float(closes.iloc[-1])
            if latest_close < 500.0:
                latest_close *= 1000.0
            cum_vol = float(vols.clip(lower=0.0).sum())
            price_ret_pct = ((latest_close - base["prev_close_vnd"]) / base["prev_close_vnd"]) * 100.0
            expected_vol = max(base["ma20_vol"] * progress_ratio, 1.0)
            vol_ratio = (cum_vol / expected_vol) if base["ma20_vol"] > 0 else 0.0
            live_snapshots[sym] = {
                "latest_close_vnd": latest_close,
                "price_ret_pct": price_ret_pct,
                "vol_ratio": vol_ratio,
            }

        try:
            raw_news = n_fetcher()
        except Exception as exc:
            logger.warning("Intraday RSS news fetch failed: %s", sanitize_error_for_log(exc))
            raw_news = []
        news_by_sym = _classify_intraday_articles(raw_news, set(watched_symbols), ref_ict)

        enqueued_count = 0
        triggered_at_str = ref_ict.strftime("%Y-%m-%d %H:%M ICT")

        for sub in subs:
            rules = sub.get("rules") or {}
            price_thr = float(rules.get("price_change_pct", 3.0))
            vol_thr = float(rules.get("volume_spike_ratio", 2.0))
            watch_neg = bool(rules.get("watch_negative_news", True))
            watch_npl = bool(rules.get("watch_npl_news", True))
            urls = build_action_urls(sub)

            for sym in sub.get("symbols") or []:
                snap = live_snapshots.get(sym)
                if snap is not None:
                    ret_pct = snap["price_ret_pct"]
                    vol_ratio = snap["vol_ratio"]
                    t1_key = compute_idempotency_key("INTRADAY", sub["id"], sym, today_str, "TIER1")
                    t2_key = compute_idempotency_key("INTRADAY", sub["id"], sym, today_str, "TIER2")
                    t1_exists = store.has_outbox_key(t1_key)
                    t2_exists = store.has_outbox_key(t2_key)

                    if not t2_exists and abs(ret_pct) >= (price_thr + 2.0):
                        # Direct TIER2 on strong initial gap OR escalation after TIER1 (avoids double false-escalation)
                        reasons = [
                            f"Biến động leo thang lên {ret_pct:+.2f}% (vượt ngưỡng leo thang {price_thr + 2.0:.1f}%)."
                        ]
                        rendered = render_intraday_alert_email(
                            symbol=sym,
                            trigger_tier="TIER2",
                            reasons=reasons,
                            latest_close_vnd=snap["latest_close_vnd"],
                            price_ret_pct=ret_pct,
                            vol_ratio=vol_ratio,
                            manage_url=urls["manage_url"],
                            unsubscribe_url=urls["web_unsubscribe_url"],
                            triggered_at_ict=triggered_at_str,
                        )
                        _, inserted = store.enqueue_email(
                            idempotency_key=t2_key,
                            subscription_id=sub["id"],
                            job_type="intraday",
                            symbol=sym,
                            trigger_tier="TIER2",
                            subject=rendered["subject"],
                            html_body=rendered["html_body"],
                            text_body=rendered["text_body"],
                            unsubscribe_url=urls["api_unsubscribe_url"],
                            now_utc=ref_utc,
                        )
                        if inserted:
                            enqueued_count += 1
                    elif not t1_exists and not t2_exists and (abs(ret_pct) >= price_thr or vol_ratio >= vol_thr):
                        reasons = []
                        if abs(ret_pct) >= price_thr:
                            reasons.append(f"Giá biến động {ret_pct:+.2f}% (vượt ngưỡng {price_thr:.1f}%).")
                        if vol_ratio >= vol_thr:
                            reasons.append(
                                f"Thanh khoản trong phiên đạt {vol_ratio:.2f}x trung bình 20 phiên (vượt ngưỡng {vol_thr:.1f}x)."
                            )
                        rendered = render_intraday_alert_email(
                            symbol=sym,
                            trigger_tier="TIER1",
                            reasons=reasons,
                            latest_close_vnd=snap["latest_close_vnd"],
                            price_ret_pct=ret_pct,
                            vol_ratio=vol_ratio,
                            manage_url=urls["manage_url"],
                            unsubscribe_url=urls["web_unsubscribe_url"],
                            triggered_at_ict=triggered_at_str,
                        )
                        _, inserted = store.enqueue_email(
                            idempotency_key=t1_key,
                            subscription_id=sub["id"],
                            job_type="intraday",
                            symbol=sym,
                            trigger_tier="TIER1",
                            subject=rendered["subject"],
                            html_body=rendered["html_body"],
                            text_body=rendered["text_body"],
                            unsubscribe_url=urls["api_unsubscribe_url"],
                            now_utc=ref_utc,
                        )
                        if inserted:
                            enqueued_count += 1

                for art in news_by_sym.get(sym, []):
                    is_npl = art.get("topic_code") == "ASSET_QUALITY_NPL"
                    is_neg = art.get("sentiment_label") in ("NEGATIVE", "VERY_NEGATIVE")
                    if not ((watch_npl and is_npl) or (watch_neg and is_neg)):
                        continue
                    news_key = compute_idempotency_key("NEWS", sub["id"], sym, str(art["article_id"]))
                    if store.has_outbox_key(news_key):
                        continue
                    reasons = []
                    if is_npl:
                        reasons.append("Chủ đề liên quan đến chất lượng tài sản / nợ xấu.")
                    if is_neg:
                        reasons.append("Cảm xúc tin tức ở mức tiêu cực theo bộ phân loại ngân hàng.")
                    rendered = render_intraday_alert_email(
                        symbol=sym,
                        trigger_tier="NEWS",
                        reasons=reasons,
                        article=art,
                        manage_url=urls["manage_url"],
                        unsubscribe_url=urls["web_unsubscribe_url"],
                        triggered_at_ict=triggered_at_str,
                    )
                    _, inserted = store.enqueue_email(
                        idempotency_key=news_key,
                        subscription_id=sub["id"],
                        job_type="intraday",
                        symbol=sym,
                        trigger_tier="NEWS",
                        subject=rendered["subject"],
                        html_body=rendered["html_body"],
                        text_body=rendered["text_body"],
                        unsubscribe_url=urls["api_unsubscribe_url"],
                        now_utc=ref_utc,
                    )
                    if inserted:
                        enqueued_count += 1

        drain_res = drain_outbox(store, provider, now_utc=(ref_utc if now_ict is not None else None))
        status = "PARTIAL_ERROR" if drain_res["failed_count"] > 0 else "OK"
        duration = round(time.monotonic() - t0, 4)
        store.finish_dispatch_run(
            run_id,
            status=status,
            duration_seconds=duration,
            evaluated_subs=evaluated_subs,
            enqueued_count=enqueued_count,
            sent_count=drain_res["sent_count"],
            failed_count=drain_res["failed_count"],
            now_utc=ref_utc,
        )
        return {
            "run_id": run_id,
            "job_type": "intraday",
            "status": status,
            "duration_seconds": duration,
            "evaluated_subs": evaluated_subs,
            "enqueued_count": enqueued_count,
            "sent_count": drain_res["sent_count"],
            "failed_count": drain_res["failed_count"],
        }
    except Exception as exc:
        duration = round(time.monotonic() - t0, 4)
        store.finish_dispatch_run(
            run_id,
            status="FAILED",
            duration_seconds=duration,
            error_summary=sanitize_error_for_log(exc),
            now_utc=ref_utc,
        )
        raise


def send_preview_digest(
    *,
    store: AlertsStore,
    subscription: Dict[str, Any],
    provider: Optional[EmailProvider] = None,
    duckdb_path: Optional[Path | str] = None,
    now_ict: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compile and immediately send a preview digest respecting global quota and isolated outbox claim."""
    ref_ict = _now_ict(now_ict)
    ref_utc = ref_ict.astimezone(timezone.utc)
    cap = get_daily_quota_cap()
    if store.count_sent_today_utc(now_utc=ref_utc) >= cap:
        raise DailyQuotaExceededError("Daily global email quota cap reached.")

    digest = build_cross_pillar_digest(
        symbols=subscription["symbols"],
        mode="preview",
        watch_ir_filings=bool(subscription.get("rules", {}).get("watch_ir_filings", True)),
        duckdb_path=duckdb_path,
        now_ict=ref_ict,
    )
    urls = build_action_urls(subscription)
    rendered = render_digest_email(
        digest=digest,
        mode="preview",
        manage_url=urls["manage_url"],
        unsubscribe_url=urls["web_unsubscribe_url"],
    )
    idem_key = compute_idempotency_key("PREVIEW", subscription["id"], str(int(ref_utc.timestamp() * 1000)))
    outbox_id, _ = store.enqueue_email(
        idempotency_key=idem_key,
        subscription_id=subscription["id"],
        job_type="preview",
        subject=rendered["subject"],
        html_body=rendered["html_body"],
        text_body=rendered["text_body"],
        unsubscribe_url=urls["api_unsubscribe_url"],
        max_attempts=1,
        now_utc=ref_utc,
    )

    drain_res = drain_outbox(
        store,
        provider,
        outbox_id=outbox_id,
        quota_cap=cap,
        now_utc=(ref_utc if now_ict is not None else None),
    )
    if drain_res["quota_deferred"]:
        raise DailyQuotaExceededError("Daily global email quota cap reached.")
    if outbox_id not in drain_res["sent_outbox_ids"]:
        raise RuntimeError("Preview email delivery failed via email provider.")

    return {
        "status": "SENT",
        "symbols_included": list(subscription["symbols"]),
        "snapshot_at": digest["snapshot_at"],
        "provider_message_id": drain_res["provider_message_ids"].get(outbox_id, ""),
    }
