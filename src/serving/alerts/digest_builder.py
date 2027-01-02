"""Cross-pillar DuckDB (:ro) digest compiler and XSS-safe HTML/text email renderers."""

from __future__ import annotations

import html
import logging
import math
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence
from urllib.parse import urlparse

import duckdb

from config.paths import DUCKDB_LAKEHOUSE_PATH

logger = logging.getLogger(__name__)

TZ_ICT = timezone(timedelta(hours=7))

RRG_LABELS_VI: Dict[str, str] = {
    "LEADING": "Dẫn dắt",
    "WEAKENING": "Suy yếu",
    "LAGGING": "Tụt hậu",
    "IMPROVING": "Cải thiện",
}

FILING_SOURCE_LABELS_VI: Dict[str, str] = {
    "OCR_HEADER": "Trích xuất OCR",
    "FILENAME": "Từ tên tệp",
    "METADATA": "Nguồn công bố",
    "FALLBACK_YEAR": "Ước lượng theo năm",
}

PROVENANCE_TABLES: List[str] = [
    "gold.fact_market_bars",
    "gold.ta_cross_stock_rrg",
    "gold.fact_news_signals",
    "gold.news_ml_scores",
    "gold.fact_ir_filings",
    "gold.fact_insider_trades",
    "gold.fact_macro_daily",
]


def get_web_base_url() -> str:
    """Return frontend origin used for human-clickable email links."""
    return (os.getenv("ALERTS_WEB_BASE_URL") or "http://localhost:5173").strip().rstrip("/")


def get_api_base_url() -> str:
    """Return backend API origin used strictly for RFC 8058 List-Unsubscribe header."""
    return (os.getenv("ALERTS_API_BASE_URL") or "http://localhost:8000").strip().rstrip("/")


def esc(value: Any) -> str:
    """Escape untrusted external strings for safe HTML embedding."""
    return html.escape(str(value if value is not None else ""), quote=True)


def safe_http_url(url: Optional[str]) -> str:
    """Allow only http:// or https:// URLs with a valid hostname; return empty string otherwise."""
    raw = (url or "").strip()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\x00")):
        return ""
    try:
        parsed = urlparse(raw)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return raw


def _now_ict(now_ict: Optional[datetime] = None) -> datetime:
    if now_ict is None:
        return datetime.now(TZ_ICT)
    if now_ict.tzinfo is None:
        return now_ict.replace(tzinfo=TZ_ICT)
    return now_ict.astimezone(TZ_ICT)


def _format_vnd(val: Optional[float]) -> str:
    if val is None or not math.isfinite(val):
        return "—"
    return f"{val:,.0f} đ"


def _format_pct(val: Optional[float]) -> str:
    if val is None or not math.isfinite(val):
        return "—"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.2f}%"


def _table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    row = con.execute(
        """
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = ? AND table_name = ?
        LIMIT 1
        """,
        [schema, table],
    ).fetchone()
    return row is not None


def _normalize_symbols(symbols: Sequence[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for s in symbols:
        sym = str(s or "").strip().upper()
        if sym and sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def build_cross_pillar_digest(
    *,
    symbols: Sequence[str],
    mode: str = "daily",
    last_news_watermark: Optional[str] = None,
    watch_ir_filings: bool = True,
    duckdb_path: Optional[Path | str] = None,
    now_ict: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Query DuckDB (strictly read_only=True) to compile a personalized cross-pillar banking briefing."""
    clean_symbols = _normalize_symbols(symbols)
    ref_ict = _now_ict(now_ict)
    today_ict_str = ref_ict.strftime("%Y-%m-%d")
    mode_norm = (mode or "daily").strip().lower()
    if mode_norm == "daily":
        lookback_hours = 72 if ref_ict.weekday() == 0 else 36
        lookback_days = 4 if ref_ict.weekday() == 0 else 2
    else:
        lookback_hours = 168
        lookback_days = 7
    lookback_dt_naive = (ref_ict - timedelta(hours=lookback_hours)).replace(tzinfo=None)
    lookback_date = (ref_ict.date() - timedelta(days=lookback_days))
    lookback_date_str = lookback_date.isoformat()

    watermark_dt_naive = lookback_dt_naive
    if last_news_watermark and mode_norm != "preview":
        try:
            parsed_wm = datetime.fromisoformat(last_news_watermark.replace("Z", "+00:00"))
            if parsed_wm.tzinfo is not None:
                parsed_wm = parsed_wm.astimezone(TZ_ICT).replace(tzinfo=None)
            watermark_dt_naive = max(watermark_dt_naive, parsed_wm)
        except ValueError:
            pass

    db_file = Path(duckdb_path) if duckdb_path is not None else Path(DUCKDB_LAKEHOUSE_PATH)
    banks_out: List[Dict[str, Any]] = []
    macro_out: Optional[Dict[str, Any]] = None
    newest_news_ts: Optional[str] = None
    data_as_of_date: Optional[str] = None

    if not db_file.exists() or not clean_symbols:
        return {
            "mode": mode_norm,
            "snapshot_at": ref_ict.isoformat(),
            "data_as_of_date": data_as_of_date,
            "macro": macro_out,
            "banks": banks_out,
            "newest_news_watermark": newest_news_ts,
            "provenance_tables": PROVENANCE_TABLES,
        }

    con = duckdb.connect(str(db_file), read_only=True)
    try:
        placeholders = ",".join("?" for _ in clean_symbols)

        # 1. Macro snapshot (strictly realized date <= today_ict_str)
        if _table_exists(con, "gold", "fact_macro_daily"):
            m_row = con.execute(
                """
                SELECT date, usd_vnd_vcb_sell, interbank_on, vn10y, yield_slope_10_2, macro_regime_label
                FROM gold.fact_macro_daily
                WHERE date <= ? AND usd_vnd_vcb_sell IS NOT NULL
                ORDER BY date DESC
                LIMIT 1
                """,
                [today_ict_str],
            ).fetchone()
            if m_row:
                macro_out = {
                    "date": str(m_row[0]),
                    "usd_vnd_vcb_sell": float(m_row[1]) if m_row[1] is not None else None,
                    "interbank_on": float(m_row[2]) if m_row[2] is not None else None,
                    "vn10y": float(m_row[3]) if m_row[3] is not None else None,
                    "yield_slope_10_2": float(m_row[4]) if m_row[4] is not None else None,
                    "macro_regime_label": str(m_row[5]) if m_row[5] is not None else None,
                }

        # 2. Topic map for Vietnamese labels
        topic_labels: Dict[str, str] = {}
        if _table_exists(con, "mdm", "banking_news_topics"):
            for code, label_vi in con.execute(
                "SELECT topic_code, topic_name_vi FROM mdm.banking_news_topics"
            ).fetchall():
                if code:
                    topic_labels[str(code)] = str(label_vi or code)

        # 3. Latest RRG quadrant per symbol
        rrg_map: Dict[str, Dict[str, Any]] = {}
        if _table_exists(con, "gold", "ta_cross_stock_rrg"):
            rrg_rows = con.execute(
                f"""
                SELECT symbol, quadrant, rs_ratio, rs_momentum, relative_return_20d
                FROM (
                    SELECT symbol, quadrant, rs_ratio, rs_momentum, relative_return_20d,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY bar_time DESC) AS rn
                    FROM gold.ta_cross_stock_rrg
                    WHERE timeframe = '1D' AND symbol IN ({placeholders})
                )
                WHERE rn = 1
                """,
                clean_symbols,
            ).fetchall()
            for sym, quad, rs_rat, rs_mom, rel20 in rrg_rows:
                q_str = str(quad or "").upper()
                rrg_map[str(sym)] = {
                    "quadrant": q_str,
                    "quadrant_vi": RRG_LABELS_VI.get(q_str, q_str or "Chưa phân loại"),
                    "rs_ratio": float(rs_rat) if rs_rat is not None else None,
                    "rs_momentum": float(rs_mom) if rs_mom is not None else None,
                    "relative_return_20d": float(rel20) if rel20 is not None else None,
                }

        # 4. Daily market bars (last 65 sessions per symbol for 1D, 5D, MA20 vol, 95th pctile return)
        bars_by_sym: Dict[str, List[Dict[str, Any]]] = {sym: [] for sym in clean_symbols}
        if _table_exists(con, "gold", "fact_market_bars"):
            bar_rows = con.execute(
                f"""
                SELECT symbol, date_id, close_vnd_norm, volume
                FROM (
                    SELECT symbol,
                           date_id,
                           COALESCE(close_vnd, CASE WHEN close < 500 THEN close * 1000.0 ELSE close END) AS close_vnd_norm,
                           volume,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date_id DESC, bar_time DESC) AS rn
                    FROM gold.fact_market_bars
                    WHERE timeframe = '1D' AND symbol IN ({placeholders}) AND date_id <= CAST(? AS DATE)
                )
                WHERE rn <= 65
                ORDER BY symbol ASC, date_id DESC
                """,
                [*clean_symbols, today_ict_str],
            ).fetchall()
            for sym, d_id, c_vnd, vol in bar_rows:
                bars_by_sym.setdefault(str(sym), []).append(
                    {
                        "date_id": str(d_id),
                        "close_vnd": float(c_vnd) if c_vnd is not None else None,
                        "volume": int(vol) if vol is not None else 0,
                    }
                )

        # 5. News + ML scores
        news_by_sym: Dict[str, List[Dict[str, Any]]] = {sym: [] for sym in clean_symbols}
        if _table_exists(con, "gold", "fact_news_signals"):
            has_ml = _table_exists(con, "gold", "news_ml_scores")
            if has_ml:
                news_sql = f"""
                    SELECT s.article_id, s.symbol, s.title, s.published_time, s.banking_topic_code,
                           s.url, s.source_domain, s.sentiment_label,
                           m.ml_impact_class, m.ml_impact_confidence
                    FROM gold.fact_news_signals s
                    LEFT JOIN gold.news_ml_scores m
                      ON s.article_id = m.article_id AND s.symbol = m.symbol
                    WHERE s.symbol IN ({placeholders})
                      AND s.published_time > ?
                    ORDER BY s.symbol ASC, COALESCE(m.ml_impact_confidence, 0.0) DESC, s.published_time DESC
                """
            else:
                news_sql = f"""
                    SELECT s.article_id, s.symbol, s.title, s.published_time, s.banking_topic_code,
                           s.url, s.source_domain, s.sentiment_label,
                           NULL AS ml_impact_class, NULL AS ml_impact_confidence
                    FROM gold.fact_news_signals s
                    WHERE s.symbol IN ({placeholders})
                      AND s.published_time > ?
                    ORDER BY s.symbol ASC, s.published_time DESC
                """
            news_rows = con.execute(news_sql, [*clean_symbols, watermark_dt_naive]).fetchall()
            max_pub: Optional[datetime] = None
            for row in news_rows:
                sym = str(row[1])
                pub_val = row[3]
                if isinstance(pub_val, datetime):
                    if max_pub is None or pub_val > max_pub:
                        max_pub = pub_val
                    pub_str = pub_val.strftime("%Y-%m-%d %H:%M")
                else:
                    pub_str = str(pub_val or "")
                if len(news_by_sym.setdefault(sym, [])) >= 3:
                    continue
                topic_code = str(row[4] or "")
                news_by_sym[sym].append(
                    {
                        "article_id": str(row[0]),
                        "title": str(row[2] or ""),
                        "published_time": pub_str,
                        "topic_code": topic_code,
                        "topic_label_vi": topic_labels.get(topic_code, topic_code or "Ngân hàng"),
                        "url": safe_http_url(row[5]),
                        "source_domain": str(row[6] or ""),
                        "sentiment_label": str(row[7] or "NEUTRAL"),
                        "ml_impact_class": str(row[8]) if row[8] is not None else None,
                        "ml_impact_confidence": float(row[9]) if row[9] is not None else None,
                    }
                )
            if max_pub is not None:
                if max_pub.tzinfo is not None:
                    newest_news_ts = max_pub.astimezone(timezone.utc).isoformat()
                else:
                    newest_news_ts = max_pub.replace(tzinfo=TZ_ICT).astimezone(timezone.utc).isoformat()

        # 6. IR Filings (exact schema: no HTTP url column fabricated)
        filings_by_sym: Dict[str, List[Dict[str, Any]]] = {sym: [] for sym in clean_symbols}
        if watch_ir_filings and _table_exists(con, "gold", "fact_ir_filings"):
            filing_rows = con.execute(
                f"""
                SELECT file_id, symbol, filing_category, file_name, published_date, published_date_source
                FROM gold.fact_ir_filings
                WHERE symbol IN ({placeholders})
                  AND published_date >= CAST(? AS DATE)
                  AND published_date <= CAST(? AS DATE)
                ORDER BY symbol ASC, published_date DESC, file_id DESC
                """,
                [*clean_symbols, lookback_date_str, today_ict_str],
            ).fetchall()
            for f_id, sym, cat, fname, pdate, psrc in filing_rows:
                bucket = filings_by_sym.setdefault(str(sym), [])
                if len(bucket) >= 3:
                    continue
                src_code = str(psrc or "METADATA")
                bucket.append(
                    {
                        "file_id": str(f_id or ""),
                        "filing_category": str(cat or "IR"),
                        "file_name": str(fname or ""),
                        "published_date": str(pdate or ""),
                        "published_date_source": src_code,
                        "published_date_source_vi": FILING_SOURCE_LABELS_VI.get(src_code, src_code),
                    }
                )

        # 7. Insider trades
        insiders_by_sym: Dict[str, List[Dict[str, Any]]] = {sym: [] for sym in clean_symbols}
        if _table_exists(con, "gold", "fact_insider_trades"):
            ins_rows = con.execute(
                f"""
                SELECT symbol, insider_name, position, action, plan_volume, executed_volume, published_date
                FROM gold.fact_insider_trades
                WHERE symbol IN ({placeholders})
                  AND published_date >= ?
                  AND published_date <= ?
                ORDER BY symbol ASC, published_date DESC
                """,
                [*clean_symbols, lookback_date_str, today_ict_str],
            ).fetchall()
            for sym, name, pos, act, plan_v, exec_v, pdate in ins_rows:
                bucket = insiders_by_sym.setdefault(str(sym), [])
                if len(bucket) >= 3:
                    continue
                bucket.append(
                    {
                        "insider_name": str(name or ""),
                        "position": str(pos or ""),
                        "action": str(act or ""),
                        "plan_volume": float(plan_v) if plan_v is not None else None,
                        "executed_volume": float(exec_v) if exec_v is not None else None,
                        "published_date": str(pdate or ""),
                    }
                )

        # Assemble per-symbol cards
        for sym in clean_symbols:
            bars = bars_by_sym.get(sym, [])
            latest = bars[0] if bars else None
            close_vnd = latest["close_vnd"] if latest else None
            latest_date = latest["date_id"] if latest else None
            if latest_date and (data_as_of_date is None or latest_date > data_as_of_date):
                data_as_of_date = latest_date

            ret_1d_pct: Optional[float] = None
            ret_5d_pct: Optional[float] = None
            vol_ratio_ma20: Optional[float] = None
            is_p95_move = False

            if len(bars) >= 2 and close_vnd is not None and bars[1]["close_vnd"]:
                prev_c = bars[1]["close_vnd"]
                ret_1d_pct = ((close_vnd - prev_c) / prev_c) * 100.0
            if len(bars) >= 6 and close_vnd is not None and bars[5]["close_vnd"]:
                c5 = bars[5]["close_vnd"]
                ret_5d_pct = ((close_vnd - c5) / c5) * 100.0
            if len(bars) >= 2:
                prev_vols = [b["volume"] for b in bars[1:21] if b["volume"] and b["volume"] > 0]
                if prev_vols:
                    ma20_vol = sum(prev_vols) / len(prev_vols)
                    if ma20_vol > 0:
                        vol_ratio_ma20 = bars[0]["volume"] / ma20_vol

            if len(bars) >= 21 and ret_1d_pct is not None:
                abs_rets: List[float] = []
                for idx in range(len(bars) - 1):
                    c_cur = bars[idx]["close_vnd"]
                    c_prv = bars[idx + 1]["close_vnd"]
                    if c_cur and c_prv and c_prv > 0:
                        abs_rets.append(abs((c_cur - c_prv) / c_prv) * 100.0)
                if len(abs_rets) >= 20:
                    abs_rets_sorted = sorted(abs_rets)
                    p95_idx = min(len(abs_rets_sorted) - 1, int(0.95 * (len(abs_rets_sorted) - 1)))
                    is_p95_move = abs(ret_1d_pct) >= abs_rets_sorted[p95_idx] and abs(ret_1d_pct) > 0

            rrg = rrg_map.get(sym, {})
            banks_out.append(
                {
                    "symbol": sym,
                    "latest_date": latest_date,
                    "close_vnd": close_vnd,
                    "volume": latest["volume"] if latest else None,
                    "ret_1d_pct": ret_1d_pct,
                    "ret_5d_pct": ret_5d_pct,
                    "vol_ratio_ma20": vol_ratio_ma20,
                    "is_p95_move": is_p95_move,
                    "rrg_quadrant": rrg.get("quadrant"),
                    "rrg_quadrant_vi": rrg.get("quadrant_vi"),
                    "news": news_by_sym.get(sym, []),
                    "ir_filings": filings_by_sym.get(sym, []),
                    "insider_trades": insiders_by_sym.get(sym, []),
                }
            )
    finally:
        con.close()

    return {
        "mode": mode_norm,
        "snapshot_at": ref_ict.isoformat(),
        "data_as_of_date": data_as_of_date,
        "macro": macro_out,
        "banks": banks_out,
        "newest_news_watermark": newest_news_ts,
        "provenance_tables": PROVENANCE_TABLES,
    }


def render_digest_email(
    *,
    digest: Dict[str, Any],
    mode: str,
    manage_url: str,
    unsubscribe_url: str,
) -> Dict[str, str]:
    """Render XSS-safe HTML and plain-text email for DAILY, WEEKLY, or PREVIEW digests."""
    mode_norm = (mode or "daily").strip().lower()
    title_map = {
        "daily": "Bản tin Ngân hàng Sáng nay",
        "weekly": "Bản tin Tổng hợp Ngân hàng Tuần",
        "preview": "Bản tin Xem trước — Vietnam Banking Lakehouse",
    }
    heading = title_map.get(mode_norm, "Bản tin Ngân hàng")
    banks = digest.get("banks") or []
    sym_preview = ", ".join(b["symbol"] for b in banks[:5])
    if len(banks) > 5:
        sym_preview += f" (+{len(banks) - 5})"
    date_tag = digest.get("data_as_of_date") or str(digest.get("snapshot_at", ""))[:10]
    subject = f"[VietBanking] {heading} ({date_tag}) — {sym_preview or 'Ngành Ngân hàng'}"

    safe_manage = safe_http_url(manage_url)
    safe_unsub = safe_http_url(unsubscribe_url)

    macro = digest.get("macro")
    macro_html = ""
    macro_text = ""
    if macro:
        usd = f"{macro['usd_vnd_vcb_sell']:,.0f}" if macro.get("usd_vnd_vcb_sell") is not None else "—"
        on_rate = f"{macro['interbank_on']:.2f}%" if macro.get("interbank_on") is not None else "—"
        vn10y = f"{macro['vn10y']:.2f}%" if macro.get("vn10y") is not None else "—"
        slope = f"{macro['yield_slope_10_2']:+.2f}%" if macro.get("yield_slope_10_2") is not None else "—"
        regime = esc(macro.get("macro_regime_label") or "—")
        macro_html = (
            "<div style='background:#131720;color:#e2e8f0;padding:12px 16px;border-radius:8px;margin-bottom:16px;"
            "font-family:monospace;font-size:13px;'>"
            f"<strong>Vĩ mô ({esc(macro.get('date'))}):</strong> "
            f"USD/VND VCB: <strong>{esc(usd)}</strong> | "
            f"Liên ngân hàng ON: <strong>{esc(on_rate)}</strong> | "
            f"TPCP 10Y: <strong>{esc(vn10y)}</strong> (Độ dốc 10Y-2Y: {esc(slope)}) | "
            f"Trạng thái: <strong>{regime}</strong>"
            "</div>"
        )
        macro_text = (
            f"Vi mo ({macro.get('date')}): USD/VND VCB={usd} | ON={on_rate} | "
            f"VN10Y={vn10y} (10Y-2Y={slope}) | Regime={macro.get('macro_regime_label')}\n\n"
        )

    bank_cards_html: List[str] = []
    bank_cards_text: List[str] = []
    for b in banks:
        sym = esc(b["symbol"])
        close_str = _format_vnd(b.get("close_vnd"))
        ret1_str = _format_pct(b.get("ret_1d_pct"))
        ret5_str = _format_pct(b.get("ret_5d_pct"))
        vol_ratio = b.get("vol_ratio_ma20")
        vol_str = f"{vol_ratio:.2f}x TB 20 phiên" if vol_ratio is not None else "—"
        rrg_vi = esc(b.get("rrg_quadrant_vi") or "Chưa phân loại")
        rrg_code = esc(b.get("rrg_quadrant") or "")
        ret_color = "#16a34a" if (b.get("ret_1d_pct") or 0) >= 0 else "#dc2626"
        p95_badge = (
            " <span style='background:#f97316;color:#fff;padding:2px 6px;border-radius:4px;font-size:11px;'>Biến động top 5%</span>"
            if b.get("is_p95_move")
            else ""
        )

        # News list
        news_items_html = []
        news_items_text = []
        for n in b.get("news") or []:
            t_esc = esc(n.get("title"))
            topic_esc = esc(n.get("topic_label_vi"))
            safe_url = safe_http_url(n.get("url"))
            if safe_url:
                title_part = f"<a href='{esc(safe_url)}' style='color:#0f172a;text-decoration:underline;'>{t_esc}</a>"
            else:
                title_part = f"<span>{t_esc}</span>"
            ml_tag = ""
            if n.get("ml_impact_confidence") is not None:
                ml_tag = f" <em>(Tin cậy ML: {n['ml_impact_confidence']*100:.0f}%)</em>"
            news_items_html.append(
                f"<li style='margin-bottom:4px;'>[{topic_esc}] {title_part}{ml_tag}</li>"
            )
            news_items_text.append(f"  - [{n.get('topic_label_vi')}] {n.get('title')} {safe_url}")

        # IR filings (no fabricated URL)
        ir_items_html = []
        ir_items_text = []
        for f in b.get("ir_filings") or []:
            ir_items_html.append(
                f"<li style='margin-bottom:4px;'>[{esc(f.get('filing_category'))}] "
                f"<strong>{esc(f.get('file_name'))}</strong> — Ngày công bố: {esc(f.get('published_date'))} "
                f"<em>({esc(f.get('published_date_source_vi'))})</em></li>"
            )
            ir_items_text.append(
                f"  - IR [{f.get('filing_category')}] {f.get('file_name')} ({f.get('published_date')}, {f.get('published_date_source')})"
            )

        # Insider trades
        ins_items_html = []
        ins_items_text = []
        for ins in b.get("insider_trades") or []:
            plan_v = f"{ins['plan_volume']:,.0f}" if ins.get("plan_volume") is not None else "—"
            exec_v = f"{ins['executed_volume']:,.0f}" if ins.get("executed_volume") is not None else "—"
            ins_items_html.append(
                f"<li style='margin-bottom:4px;'>{esc(ins.get('insider_name'))} ({esc(ins.get('position'))}): "
                f"<strong>{esc(ins.get('action'))}</strong> — ĐK: {esc(plan_v)} / Khớp: {esc(exec_v)} ({esc(ins.get('published_date'))})</li>"
            )
            ins_items_text.append(
                f"  - Noi bo: {ins.get('insider_name')} {ins.get('action')} DK={plan_v} Khop={exec_v}"
            )

        news_block = (
            f"<p style='margin:8px 0 4px;font-size:13px;font-weight:600;'>Tin tức đáng chú ý:</p>"
            f"<ul style='margin:0 0 8px;padding-left:18px;font-size:13px;'>{''.join(news_items_html)}</ul>"
            if news_items_html
            else "<p style='margin:6px 0;font-size:12px;color:#64748b;'>Không có tin mới nổi bật trong kỳ.</p>"
        )
        ir_block = (
            f"<p style='margin:8px 0 4px;font-size:13px;font-weight:600;'>Hồ sơ công bố thông tin (IR):</p>"
            f"<ul style='margin:0 0 8px;padding-left:18px;font-size:13px;'>{''.join(ir_items_html)}</ul>"
            if ir_items_html
            else ""
        )
        ins_block = (
            f"<p style='margin:8px 0 4px;font-size:13px;font-weight:600;'>Giao dịch nội bộ:</p>"
            f"<ul style='margin:0 0 8px;padding-left:18px;font-size:13px;'>{''.join(ins_items_html)}</ul>"
            if ins_items_html
            else ""
        )

        extra_5d = f" | 5 phiên: <strong>{esc(ret5_str)}</strong>" if mode_norm == "weekly" else ""
        bank_cards_html.append(
            "<div style='border:1px solid #e2e8f0;border-radius:8px;padding:14px 16px;margin-bottom:12px;background:#ffffff;'>"
            f"<div style='display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid #f1f5f9;padding-bottom:8px;'>"
            f"<span style='font-size:18px;font-weight:700;color:#0f172a;font-family:monospace;'>{sym}{p95_badge}</span>"
            f"<span style='font-family:monospace;font-size:14px;'>"
            f"Giá: <strong>{esc(close_str)}</strong> | "
            f"1 phiên: <strong style='color:{ret_color};'>{esc(ret1_str)}</strong>{extra_5d}"
            f"</span></div>"
            f"<div style='margin-top:6px;font-size:12px;color:#475569;font-family:monospace;'>"
            f"Thanh khoản: <strong>{esc(vol_str)}</strong> | "
            f"Vùng sức mạnh tương đối (JdK RRG): <strong>{rrg_vi}</strong> ({rrg_code})"
            f"</div>"
            f"{news_block}{ir_block}{ins_block}"
            "</div>"
        )

        bank_cards_text.append(
            f"[{b['symbol']}] Gia: {close_str} | 1D: {ret1_str} | Vol: {vol_str} | RRG: {b.get('rrg_quadrant_vi')}\n"
            + ("\n".join(news_items_text) + "\n" if news_items_text else "")
            + ("\n".join(ir_items_text) + "\n" if ir_items_text else "")
            + ("\n".join(ins_items_text) + "\n" if ins_items_text else "")
        )

    provenance_list = ", ".join(digest.get("provenance_tables") or PROVENANCE_TABLES)
    footer_links_html = (
        f"<a href='{esc(safe_manage)}' style='color:#ea580c;font-weight:600;'>Chỉnh sửa danh sách mã &amp; ngưỡng</a>"
        if safe_manage
        else ""
    )
    if safe_unsub:
        sep = " &nbsp;|&nbsp; " if footer_links_html else ""
        footer_links_html += f"{sep}<a href='{esc(safe_unsub)}' style='color:#64748b;'>Hủy đăng ký nhận tin</a>"

    html_body = (
        "<!doctype html><html lang='vi'><body style='margin:0;padding:16px;background:#f8fafc;"
        "font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;color:#0f172a;'>"
        "<div style='max-width:680px;margin:0 auto;'>"
        "<div style='background:#0f172a;color:#ffffff;padding:18px 20px;border-radius:10px 10px 0 0;'>"
        f"<div style='font-size:12px;text-transform:uppercase;letter-spacing:1px;color:#fb923c;'>Vietnam Banking Data Lakehouse</div>"
        f"<h1 style='margin:6px 0 0;font-size:20px;'>{esc(heading)}</h1>"
        f"<div style='font-size:12px;color:#94a3b8;margin-top:4px;'>Dữ liệu chốt đến: {esc(date_tag)} | Thời điểm tạo: {esc(digest.get('snapshot_at'))}</div>"
        "</div>"
        "<div style='padding:16px;background:#f8fafc;border:1px solid #e2e8f0;border-top:none;border-radius:0 0 10px 10px;'>"
        f"{macro_html}"
        f"{''.join(bank_cards_html)}"
        "<div style='margin-top:16px;padding-top:12px;border-top:1px solid #cbd5e1;font-size:12px;color:#475569;'>"
        f"<div style='margin-bottom:8px;'>{footer_links_html}</div>"
        f"<div style='color:#64748b;'>Nguồn dữ liệu (Provenance): {esc(provenance_list)}</div>"
        "</div></div></div></body></html>"
    )

    text_body = (
        f"{heading} ({date_tag})\n"
        f"Thoi diem tao: {digest.get('snapshot_at')}\n\n"
        f"{macro_text}"
        + "\n".join(bank_cards_text)
        + f"\nQuan ly dang ky: {safe_manage}\nHuy dang ky: {safe_unsub}\n"
        + f"Nguon du lieu: {provenance_list}\n"
    )
    return {"subject": subject, "html_body": html_body, "text_body": text_body}


def render_intraday_alert_email(
    *,
    symbol: str,
    trigger_tier: str,
    reasons: Sequence[str],
    latest_close_vnd: Optional[float] = None,
    price_ret_pct: Optional[float] = None,
    vol_ratio: Optional[float] = None,
    article: Optional[Dict[str, Any]] = None,
    manage_url: str,
    unsubscribe_url: str,
    triggered_at_ict: str,
) -> Dict[str, str]:
    """Render XSS-safe intraday event alert email for TIER1, TIER2 escalation, or breaking NEWS."""
    sym_esc = esc(symbol)
    tier_upper = (trigger_tier or "TIER1").upper()
    if tier_upper == "TIER2":
        subject = f"[CẢNH BÁO LEO THANG MỨC 2] {symbol}: Biến động mạnh trong phiên ({_format_pct(price_ret_pct)})"
        badge = "LEO THANG MỨC 2"
        badge_bg = "#b91c1c"
    elif tier_upper == "NEWS":
        clean_title = " ".join(str((article or {}).get("title") or "").split())[:90]
        subject = f"[TIN NÓNG NGÂN HÀNG] {symbol}: {clean_title}"
        badge = "TIN NÓNG TRONG PHIÊN"
        badge_bg = "#d97706"
    else:
        subject = f"[CẢNH BÁO TRONG PHIÊN] {symbol}: {_format_pct(price_ret_pct)} | Thanh khoản {f'{vol_ratio:.1f}x' if vol_ratio else '—'}"
        badge = "CẢNH BÁO BIẾN ĐỘNG"
        badge_bg = "#ea580c"

    reasons_html = "".join(f"<li>{esc(r)}</li>" for r in reasons)
    metrics_html = ""
    if latest_close_vnd is not None or price_ret_pct is not None or vol_ratio is not None:
        metrics_html = (
            "<div style='background:#f1f5f9;padding:12px;border-radius:6px;font-family:monospace;font-size:14px;margin:12px 0;'>"
            f"Giá hiện tại: <strong>{esc(_format_vnd(latest_close_vnd))}</strong> | "
            f"Biến động so với tham chiếu: <strong>{esc(_format_pct(price_ret_pct))}</strong> | "
            f"Thanh khoản ước tính: <strong>{f'{vol_ratio:.2f}x TB 20 phiên' if vol_ratio is not None else '—'}</strong>"
            "</div>"
        )

    article_html = ""
    article_text = ""
    if article:
        a_url = safe_http_url(article.get("url"))
        a_title = esc(article.get("title"))
        a_summary = esc(article.get("summary"))
        link_html = (
            f"<p><a href='{esc(a_url)}' style='color:#ea580c;font-weight:600;'>Đọc bài gốc &rarr;</a></p>"
            if a_url
            else ""
        )
        article_html = (
            "<div style='border-left:3px solid #ea580c;padding:8px 12px;margin:12px 0;background:#fff7ed;'>"
            f"<div style='font-weight:700;font-size:15px;'>{a_title}</div>"
            f"<div style='font-size:13px;color:#334155;margin-top:4px;'>{a_summary}</div>"
            f"{link_html}</div>"
        )
        article_text = f"\nBai bao: {article.get('title')}\n{article.get('summary')}\n{a_url}\n"

    safe_manage = safe_http_url(manage_url)
    safe_unsub = safe_http_url(unsubscribe_url)

    html_body = (
        "<!doctype html><html lang='vi'><body style='margin:0;padding:16px;background:#f8fafc;"
        "font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;color:#0f172a;'>"
        "<div style='max-width:620px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;'>"
        f"<div style='background:#0f172a;color:#ffffff;padding:16px 20px;'>"
        f"<span style='background:{badge_bg};color:#fff;padding:3px 8px;border-radius:4px;font-size:11px;font-weight:700;'>{badge}</span>"
        f"<h2 style='margin:10px 0 0;font-size:20px;'>Mã ngân hàng {sym_esc}</h2>"
        f"<div style='font-size:12px;color:#94a3b8;margin-top:4px;'>Thời điểm ghi nhận: {esc(triggered_at_ict)}</div>"
        "</div>"
        "<div style='padding:16px 20px;'>"
        f"{metrics_html}"
        f"<ul style='padding-left:18px;font-size:14px;'>{reasons_html}</ul>"
        f"{article_html}"
        "<div style='margin-top:16px;padding-top:12px;border-top:1px solid #e2e8f0;font-size:12px;'>"
        f"<a href='{esc(safe_manage)}' style='color:#ea580c;font-weight:600;'>Điều chỉnh ngưỡng cảnh báo</a>"
        f" &nbsp;|&nbsp; <a href='{esc(safe_unsub)}' style='color:#64748b;'>Hủy đăng ký</a>"
        "</div></div></div></body></html>"
    )

    text_body = (
        f"[{badge}] {symbol} ({triggered_at_ict})\n"
        + "\n".join(f"- {r}" for r in reasons)
        + f"\nGia: {_format_vnd(latest_close_vnd)} | Bien dong: {_format_pct(price_ret_pct)}\n"
        + article_text
        + f"\nQuan ly: {safe_manage}\nHuy dang ky: {safe_unsub}\n"
    )
    return {"subject": subject, "html_body": html_body, "text_body": text_body}


def render_confirm_email(
    *,
    symbols: Sequence[str],
    frequency: str,
    confirm_url: str,
    unsubscribe_url: str,
) -> Dict[str, str]:
    """Render Double Opt-in verification email (24h TTL link)."""
    safe_confirm = safe_http_url(confirm_url)
    safe_unsub = safe_http_url(unsubscribe_url)
    sym_str = ", ".join(esc(s) for s in symbols)
    freq_labels = {
        "DAILY": "Bản tin sáng 07:30 (Thứ 2 – Thứ 6)",
        "WEEKLY": "Bản tin tổng hợp tuần (Thứ 2 lúc 07:30)",
        "ALERTS_ONLY": "Chỉ cảnh báo khi có biến động mạnh trong phiên",
    }
    freq_vi = freq_labels.get(frequency, frequency)
    subject = "[VietBanking] Xác nhận đăng ký bản tin & cảnh báo ngân hàng"

    html_body = (
        "<!doctype html><html lang='vi'><body style='margin:0;padding:16px;background:#f8fafc;"
        "font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;color:#0f172a;'>"
        "<div style='max-width:580px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:24px;'>"
        "<h2 style='margin:0 0 12px;font-size:20px;'>Xác nhận nhận bản tin ngân hàng</h2>"
        "<p style='font-size:14px;line-height:1.6;'>Bạn vừa đăng ký theo dõi các mã ngân hàng: "
        f"<strong>{sym_str}</strong> ({esc(freq_vi)}).</p>"
        "<p style='font-size:14px;line-height:1.6;'>Vui lòng nhấn nút bên dưới để kích hoạt (liên kết có hiệu lực trong 24 giờ):</p>"
        f"<p style='margin:20px 0;'><a href='{esc(safe_confirm)}' style='background:#ea580c;color:#ffffff;"
        "padding:12px 20px;border-radius:6px;text-decoration:none;font-weight:600;display:inline-block;'>"
        "Xác nhận đăng ký ngay</a></p>"
        "<p style='font-size:12px;color:#64748b;'>Nếu bạn không thực hiện yêu cầu này, bạn có thể bỏ qua email này "
        f"hoặc <a href='{esc(safe_unsub)}' style='color:#64748b;'>hủy đăng ký</a>.</p>"
        "</div></body></html>"
    )
    text_body = (
        "Xac nhan dang ky ban tin Vietnam Banking Lakehouse\n\n"
        f"Cac ma theo doi: {', '.join(symbols)} ({freq_vi})\n"
        f"Lien ket xac nhan (het han sau 24 gio): {safe_confirm}\n"
        f"Huy dang ky: {safe_unsub}\n"
    )
    return {"subject": subject, "html_body": html_body, "text_body": text_body}


def render_manage_link_email(
    *,
    symbols: Sequence[str],
    manage_url: str,
    unsubscribe_url: str,
) -> Dict[str, str]:
    """Render anti-enumeration manage link email when an already-ACTIVE email re-submits."""
    safe_manage = safe_http_url(manage_url)
    safe_unsub = safe_http_url(unsubscribe_url)
    sym_str = ", ".join(esc(s) for s in symbols)
    subject = "[VietBanking] Liên kết quản lý bản tin ngân hàng của bạn"

    html_body = (
        "<!doctype html><html lang='vi'><body style='margin:0;padding:16px;background:#f8fafc;"
        "font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;color:#0f172a;'>"
        "<div style='max-width:580px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:24px;'>"
        "<h2 style='margin:0 0 12px;font-size:20px;'>Quản lý cấu hình nhận tin</h2>"
        f"<p style='font-size:14px;line-height:1.6;'>Địa chỉ email này hiện đang theo dõi: <strong>{sym_str}</strong>. "
        "Nhấn nút bên dưới để thay đổi danh sách mã, ngưỡng cảnh báo hoặc gửi bản tin xem trước:</p>"
        f"<p style='margin:20px 0;'><a href='{esc(safe_manage)}' style='background:#0f172a;color:#ffffff;"
        "padding:12px 20px;border-radius:6px;text-decoration:none;font-weight:600;display:inline-block;'>"
        "Mở trang quản lý</a></p>"
        f"<p style='font-size:12px;color:#64748b;'><a href='{esc(safe_unsub)}' style='color:#64748b;'>Hủy đăng ký nhận tin</a></p>"
        "</div></body></html>"
    )
    text_body = (
        "Quan ly ban tin Vietnam Banking Lakehouse\n\n"
        f"Danh sach ma hien tai: {', '.join(symbols)}\n"
        f"Trang quan ly: {safe_manage}\n"
        f"Huy dang ky: {safe_unsub}\n"
    )
    return {"subject": subject, "html_body": html_body, "text_body": text_body}
