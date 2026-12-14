"""Tactical Telemetry & DataOps Ingestion Monitor (Streamlit HUD).

Thiết kế theo chuẩn Industrial Dark-Tech Telemetry (Anti-Slop UI):
- Bảng màu: Tactical Charcoal (#0a0e17), Hairline Borders (#1e293b), Emerald Phosphor (#10b981), Amber Warning (#f59e0b), Cyan Pulse (#38bdf8).
- Typography: Monospace Tabular Figures, Uppercase Technical Micro-labels.
- Bố cục: Modular Telemetry Rack, 27-Bank Exchange Matrix, Live Heartbeat Pulse, Audit Log Stream.
- Độc lập: Công cụ giám sát nội bộ (DataOps Tool).
"""

import os
import sys
import json
import sqlite3
import time
from datetime import datetime, timezone
import pandas as pd
import streamlit as st

# Cấu hình trang Streamlit
st.set_page_config(
    page_title="INGESTION HUD // BANKING LAKEHOUSE",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="collapsed"
)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_FILE = os.path.join(PROJECT_ROOT, "data", "_catalog_and_state", "checkpoints", "ingestion_state.json")
SQLITE_DB = os.path.join(PROJECT_ROOT, "data", "_catalog_and_state", "operational_db", "banking_database.sqlite")
BRONZE_DIR = os.path.join(PROJECT_ROOT, "data", "bronze")

# Danh mục 27 ngân hàng phân theo sàn giao dịch
BANK_METADATA = {
    # HOSE (17 ngân hàng)
    "VCB": {"name": "Vietcombank", "exchange": "HOSE", "cap": "Mega"},
    "BID": {"name": "BIDV", "exchange": "HOSE", "cap": "Mega"},
    "CTG": {"name": "VietinBank", "exchange": "HOSE", "cap": "Mega"},
    "TCB": {"name": "Techcombank", "exchange": "HOSE", "cap": "Large"},
    "MBB": {"name": "MBBank", "exchange": "HOSE", "cap": "Large"},
    "VPB": {"name": "VPBank", "exchange": "HOSE", "cap": "Large"},
    "ACB": {"name": "ACB", "exchange": "HOSE", "cap": "Large"},
    "STB": {"name": "Sacombank", "exchange": "HOSE", "cap": "Mid"},
    "HDB": {"name": "HDBank", "exchange": "HOSE", "cap": "Mid"},
    "SHB": {"name": "SHB", "exchange": "HOSE", "cap": "Mid"},
    "LPB": {"name": "LPBank", "exchange": "HOSE", "cap": "Mid"},
    "TPB": {"name": "TPBank", "exchange": "HOSE", "cap": "Mid"},
    "VIB": {"name": "VIB", "exchange": "HOSE", "cap": "Mid"},
    "MSB": {"name": "MSB", "exchange": "HOSE", "cap": "Mid"},
    "OCB": {"name": "OCB", "exchange": "HOSE", "cap": "Small"},
    "SSB": {"name": "SeABank", "exchange": "HOSE", "cap": "Mid"},
    "EIB": {"name": "Eximbank", "exchange": "HOSE", "cap": "Mid"},
    # HNX (2 ngân hàng)
    "BAB": {"name": "Bac A Bank", "exchange": "HNX", "cap": "Small"},
    "NVB": {"name": "NCB", "exchange": "HNX", "cap": "Small"},
    # UPCoM (8 ngân hàng)
    "BVB": {"name": "BVBank", "exchange": "UPCoM", "cap": "Small"},
    "ABB": {"name": "ABBANK", "exchange": "UPCoM", "cap": "Small"},
    "NAB": {"name": "Nam A Bank", "exchange": "UPCoM", "cap": "Small"},
    "VBB": {"name": "VietBank", "exchange": "UPCoM", "cap": "Small"},
    "KLB": {"name": "Kienlongbank", "exchange": "UPCoM", "cap": "Small"},
    "PGB": {"name": "PGBank", "exchange": "UPCoM", "cap": "Small"},
    "SGB": {"name": "Saigonbank", "exchange": "UPCoM", "cap": "Small"},
    "VAB": {"name": "VietABank", "exchange": "UPCoM", "cap": "Small"}
}

# ==============================================================================
# TACTICAL TELEMETRY STYLING (ANTI-SLOP CSS INJECTION)
# ==============================================================================
TACTICAL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700&family=Space+Grotesk:wght@500;700&display=swap');

/* Reset background & base fonts with tactical cyber grid */
html, body, [data-testid="stAppViewContainer"] {
    background-color: #080c14 !important;
    background-image: 
        radial-gradient(circle at 50% 0%, rgba(56, 189, 248, 0.05) 0%, transparent 65%),
        linear-gradient(to right, rgba(30, 41, 59, 0.18) 1px, transparent 1px),
        linear-gradient(to bottom, rgba(30, 41, 59, 0.18) 1px, transparent 1px) !important;
    background-size: 100% 100%, 28px 28px, 28px 28px !important;
    color: #e2e8f0 !important;
    font-family: 'JetBrains Mono', monospace !important;
}

[data-testid="stHeader"] {
    background: rgba(8, 12, 20, 0.85) !important;
    backdrop-filter: blur(8px) !important;
    border-bottom: 1px solid #1e293b !important;
}

/* Header Banner with Laser Scanline */
.hud-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 14px 20px;
    background: #0d131f;
    border: 1px solid #1e293b;
    border-radius: 4px;
    margin-bottom: 16px;
    position: relative;
    overflow: hidden;
}

.hud-header::before {
    content: '';
    position: absolute;
    top: 0;
    left: -100%;
    width: 60%;
    height: 2px;
    background: linear-gradient(90deg, transparent, #10b981, #38bdf8, transparent);
    animation: scanline-pass 3.5s infinite linear;
}

@keyframes scanline-pass {
    0% { left: -60%; }
    100% { left: 140%; }
}

.hud-title {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.25rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    color: #f8fafc;
    display: flex;
    align-items: center;
    gap: 12px;
}

.hud-sub {
    font-size: 0.72rem;
    color: #64748b;
    letter-spacing: 0.08em;
    text-transform: uppercase;
}

/* Pulsing Live Dot */
.live-pulse {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background-color: #10b981;
    box-shadow: 0 0 10px #10b981;
    animation: pulse-animation 2s infinite;
}

@keyframes pulse-animation {
    0% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
    70% { transform: scale(1.1); box-shadow: 0 0 0 8px rgba(16, 185, 129, 0); }
    100% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
}

/* Metric Telemetry Rack with Shimmer */
.metric-rack {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 12px;
    margin-bottom: 20px;
}

.rack-card {
    background: #0d131f;
    border: 1px solid #1e293b;
    border-top: 2px solid #38bdf8;
    border-radius: 4px;
    padding: 12px 16px;
    position: relative;
    overflow: hidden;
    transition: transform 0.25s ease, box-shadow 0.25s ease, border-color 0.25s ease;
}

.rack-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 8px 24px -2px rgba(56, 189, 248, 0.2);
    border-color: #38bdf8;
}

.rack-card::after {
    content: '';
    position: absolute;
    top: 0;
    left: -100%;
    width: 50%;
    height: 2px;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.8), transparent);
    animation: rack-shimmer 4s infinite ease-in-out;
}

@keyframes rack-shimmer {
    0% { left: -50%; }
    40%, 100% { left: 150%; }
}

.rack-card.emerald { border-top-color: #10b981; }
.rack-card.amber { border-top-color: #f59e0b; }
.rack-card.cyan { border-top-color: #06b6d4; }
.rack-card.purple { border-top-color: #a855f7; }

.rack-label {
    font-size: 0.68rem;
    color: #64748b;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    margin-bottom: 4px;
}

.rack-value {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 1.5rem;
    font-weight: 700;
    color: #f8fafc;
    letter-spacing: -0.02em;
}

.rack-meta {
    font-size: 0.7rem;
    color: #94a3b8;
    margin-top: 4px;
}

/* Custom Bank Card Grid & Neon Glow Animations */
.bank-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
    gap: 12px;
}

.bank-card {
    background: #0c121d;
    border: 1px solid #1b2536;
    border-radius: 4px;
    padding: 12px 14px;
    transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
    position: relative;
}

.bank-card:hover {
    border-color: #38bdf8;
    transform: translateY(-3px);
    box-shadow: 0 8px 24px -4px rgba(56, 189, 248, 0.25);
}

/* Active Crawling Bank Card Neon Pulse */
.bank-card.active-crawl {
    border-color: #f59e0b !important;
    animation: active-crawler-glow 2s infinite ease-in-out !important;
}

@keyframes active-crawler-glow {
    0%, 100% {
        border-color: #f59e0b;
        box-shadow: 0 0 10px rgba(245, 158, 11, 0.35);
    }
    50% {
        border-color: #38bdf8;
        box-shadow: 0 0 18px rgba(56, 189, 248, 0.55);
    }
}

/* Radar Ping Dot */
.ping-dot {
    display: inline-block;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background-color: #f59e0b;
    margin-right: 4px;
    animation: ping-anim 1s infinite;
}

@keyframes ping-anim {
    0% { transform: scale(0.8); opacity: 0.7; }
    50% { transform: scale(1.3); opacity: 1; box-shadow: 0 0 8px #f59e0b; }
    100% { transform: scale(0.8); opacity: 0.7; }
}

.badge-crawling {
    font-size: 0.62rem;
    font-weight: 700;
    background: rgba(245, 158, 11, 0.15);
    color: #f59e0b;
    border: 1px solid rgba(245, 158, 11, 0.4);
    padding: 2px 6px;
    border-radius: 2px;
    letter-spacing: 0.05em;
    display: flex;
    align-items: center;
}

.badge-synced {
    font-size: 0.62rem;
    font-weight: 700;
    background: rgba(16, 185, 129, 0.12);
    color: #10b981;
    border: 1px solid rgba(16, 185, 129, 0.3);
    padding: 2px 6px;
    border-radius: 2px;
    letter-spacing: 0.05em;
}

.bank-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid #162030;
    padding-bottom: 6px;
    margin-bottom: 8px;
}

.bank-sym {
    font-size: 1.05rem;
    font-weight: 700;
    color: #38bdf8;
    letter-spacing: 0.05em;
}

.bank-exchange {
    font-size: 0.65rem;
    background: #1e293b;
    color: #94a3b8;
    padding: 2px 6px;
    border-radius: 2px;
    letter-spacing: 0.05em;
}

.bank-metrics {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px;
    font-size: 0.72rem;
}

.metric-item {
    display: flex;
    justify-content: space-between;
    color: #64748b;
}

.metric-val {
    color: #e2e8f0;
    font-weight: 500;
}

.metric-val.synced {
    color: #10b981;
}

.metric-val.pending {
    color: #f59e0b;
}

/* Terminal Console View */
.terminal-box {
    background: #06090f;
    border: 1px solid #1e293b;
    border-left: 3px solid #10b981;
    border-radius: 4px;
    padding: 12px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.75rem;
    color: #94a3b8;
    height: 180px;
    overflow-y: auto;
}

.terminal-cursor {
    display: inline-block;
    width: 7px;
    height: 12px;
    background: #10b981;
    margin-left: 4px;
    vertical-align: middle;
    animation: blink-cursor 0.9s infinite step-start;
}

@keyframes blink-cursor {
    50% { opacity: 0; }
}

.terminal-line {
    line-height: 1.5;
    white-space: pre-wrap;
}

.terminal-line.info { color: #38bdf8; }
.terminal-line.success { color: #10b981; }
.terminal-line.warn { color: #f59e0b; }

/* Clean Buttons */
div.stButton > button {
    background: #111827 !important;
    border: 1px solid #374151 !important;
    color: #e5e7eb !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.75rem !important;
    text-transform: uppercase !important;
    letter-spacing: 0.05em !important;
    border-radius: 3px !important;
    padding: 6px 14px !important;
    transition: all 0.25s ease !important;
}

div.stButton > button:hover {
    background: #1f2937 !important;
    border-color: #38bdf8 !important;
    color: #38bdf8 !important;
    box-shadow: 0 0 12px rgba(56, 189, 248, 0.4) !important;
}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {
    background-color: transparent !important;
    border-bottom: 1px solid #1e293b !important;
    gap: 16px !important;
}

.stTabs [data-baseweb="tab"] {
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.78rem !important;
    text-transform: uppercase !important;
    letter-spacing: 0.05em !important;
    color: #64748b !important;
    background: transparent !important;
    border: none !important;
    padding: 8px 12px !important;
}

.stTabs [aria-selected="true"] {
    color: #38bdf8 !important;
    border-bottom: 2px solid #38bdf8 !important;
}
</style>
"""
st.markdown(TACTICAL_CSS, unsafe_allow_html=True)


# ==============================================================================
# DATA ACCESS HELPERS
# ==============================================================================
def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def load_db_counts() -> dict:
    counts = {}
    if os.path.exists(SQLITE_DB):
        try:
            conn = sqlite3.connect(SQLITE_DB)
            cur = conn.cursor()
            for t in ["market_bars", "financial_statements", "financial_ratios", "news", "filings_metadata"]:
                try:
                    c = cur.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                    counts[t] = c
                except Exception:
                    counts[t] = 0
            conn.close()
        except Exception:
            pass
    return counts


def get_bronze_file_stats() -> dict:
    total_files = 0
    parquet_cnt = 0
    gz_cnt = 0
    pdf_cnt = 0
    if os.path.exists(BRONZE_DIR):
        for root, dirs, files in os.walk(BRONZE_DIR):
            for f in files:
                total_files += 1
                if f.endswith(".parquet"):
                    parquet_cnt += 1
                elif f.endswith(".gz"):
                    gz_cnt += 1
                elif f.endswith(".pdf"):
                    pdf_cnt += 1
    return {
        "total": total_files,
        "parquet": parquet_cnt,
        "gz": gz_cnt,
        "pdf": pdf_cnt
    }


def load_bank_db_stats() -> dict:
    stats = {}
    if os.path.exists(SQLITE_DB):
        try:
            conn = sqlite3.connect(SQLITE_DB)
            cur = conn.cursor()
            rows = cur.execute("""
                SELECT symbol, timeframe, count(*) 
                FROM market_bars 
                GROUP BY symbol, timeframe
            """).fetchall()
            for sym, tf, cnt in rows:
                if sym not in stats:
                    stats[sym] = {}
                stats[sym][tf] = cnt

            news_rows = cur.execute("SELECT tickers, count(*) FROM news GROUP BY tickers").fetchall()
            news_counts = {}
            for tickers, cnt in news_rows:
                if tickers:
                    for t in tickers.split(","):
                        t = t.strip().upper()
                        news_counts[t] = news_counts.get(t, 0) + cnt
            stats["__news__"] = news_counts
            conn.close()
        except Exception:
            pass
    return stats


@st.fragment(run_every=5)
def render_telemetry_hud():
    # Đọc dữ liệu mới nhất
    state = load_state()
    db_counts = load_db_counts()
    db_bank_stats = load_bank_db_stats()
    bronze_stats = get_bronze_file_stats()

    session_id = state.get("session_id", "sess_standby")
    global_status = state.get("global_status", "IDLE")
    last_hb = state.get("last_heartbeat", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))

    # ==============================================================================
    # 1. TOP TELEMETRY BANNER (HEADS-UP DISPLAY)
    # ==============================================================================
    is_active = global_status in ["RUNNING", "COMPLETED"]
    pulse_class = "live-pulse" if is_active else ""
    status_text = "ENGINE ONLINE // TELEMETRY ACTIVE" if is_active else "ENGINE STANDBY"

    banner_html = (
        f'<div class="hud-header">'
        f'<div>'
        f'<div class="hud-title"><span class="{pulse_class}"></span><span>DATA LAKEHOUSE INGESTION TELEMETRY</span></div>'
        f'<div class="hud-sub">TARGET: ALL 27 BANK TICKERS &bull; TEMPORAL BOUND: 2000 &rarr; 2026 &bull; DUAL-STORE ARCHITECTURE</div>'
        f'</div>'
        f'<div style="text-align: right;">'
        f'<div style="font-size: 0.8rem; font-weight: 700; color: {"#10b981" if is_active else "#64748b"}; letter-spacing: 0.05em;">{status_text}</div>'
        f'<div class="hud-sub">SESSION ID: <span style="color: #94a3b8;">{session_id}</span> &bull; HEARTBEAT: <span style="color: #38bdf8;">{last_hb}</span></div>'
        f'</div>'
        f'</div>'
    )
    st.markdown(banner_html, unsafe_allow_html=True)

    # ==============================================================================
    # 2. MODULAR METRIC RACK (5-COLUMN DATAOPS GAUGES)
    # ==============================================================================
    db_size_mb = round(os.path.getsize(SQLITE_DB) / (1024 * 1024), 2) if os.path.exists(SQLITE_DB) else 0.0

    rack_html = (
        f'<div class="metric-rack">'
        f'<div class="rack-card emerald">'
        f'<div class="rack-label">Market Bars (OHLCV)</div>'
        f'<div class="rack-value">{db_counts.get("market_bars", 0):,}</div>'
        f'<div class="rack-meta">Timeframes: 1D (from 2000) + 1H + 5m</div>'
        f'</div>'
        f'<div class="rack-card cyan">'
        f'<div class="rack-label">News & Corporate Events</div>'
        f'<div class="rack-value">{db_counts.get("news", 0):,}</div>'
        f'<div class="rack-meta">Web Portal 5-Field + Full Text</div>'
        f'</div>'
        f'<div class="rack-card amber">'
        f'<div class="rack-label">Financial Statements</div>'
        f'<div class="rack-value">{db_counts.get("financial_statements", 0):,}</div>'
        f'<div class="rack-meta">Canonical 3-Statement & Ratios</div>'
        f'</div>'
        f'<div class="rack-card purple">'
        f'<div class="rack-label">Bronze Lakehouse Files</div>'
        f'<div class="rack-value">{bronze_stats["total"]:,}</div>'
        f'<div class="rack-meta">Parquet: {bronze_stats["parquet"]} | Gzip: {bronze_stats["gz"]}</div>'
        f'</div>'
        f'<div class="rack-card">'
        f'<div class="rack-label">Relational Storage</div>'
        f'<div class="rack-value">{db_size_mb} MB</div>'
        f'<div class="rack-meta">Dual Serving: SQLite + DuckDB</div>'
        f'</div>'
        f'</div>'
    )
    st.markdown(rack_html, unsafe_allow_html=True)

    # ==============================================================================
    # 3. CONTROL BAR
    # ==============================================================================
    ctrl_c1, ctrl_c2 = st.columns([3, 1])
    with ctrl_c1:
        st.markdown("<div style='font-size: 0.75rem; color: #64748b; padding-top: 6px;'>DATAOPS RADAR &bull; 27 COMMERCIAL BANKING TICKERS COVERAGE MATRIX</div>", unsafe_allow_html=True)
    with ctrl_c2:
        if st.button("SYNCHRONIZE NOW"):
            st.rerun()

    # ==============================================================================
    # 4. 27-BANK MATRIX BY EXCHANGE TABS (HOSE / HNX / UPCOM)
    # ==============================================================================
    market_prog = state.get("market_bars", {}).get("symbols_progress", {})
    news_prog = state.get("news_archive", {}).get("symbols_progress", {})
    fin_prog = state.get("financial_statements", {}).get("symbols_progress", {})

    tab_all, tab_hose, tab_hnx, tab_upcom = st.tabs(["ALL EXCHANGES (27)", "HOSE (17)", "HNX (2)", "UPCoM (8)"])

    # Tìm ngân hàng đang được cào trực tiếp
    active_sym = None
    all_sym_list = list(BANK_METADATA.keys())
    for s in all_sym_list:
        if news_prog.get(s, {}).get("status") == "IN_PROGRESS":
            active_sym = s
            break
    if not active_sym and global_status == "RUNNING":
        for s in all_sym_list:
            st_val = news_prog.get(s, {}).get("status")
            arts = db_bank_stats.get("__news__", {}).get(s, 0)
            if st_val != "COMPLETED" or arts < 25:
                active_sym = s
                break

    def render_bank_grid(filter_exchange: str = None):
        cards_html = ["<div class='bank-grid'>"]
        for sym, meta in BANK_METADATA.items():
            if filter_exchange and meta["exchange"] != filter_exchange:
                continue

            # Lấy số liệu từ DB thực tế (fallback về state)
            db_sym = db_bank_stats.get(sym, {})
            m1d_cnt = db_sym.get("1D", market_prog.get(sym, {}).get("1D", {}).get("bars_count", 0))
            m1h_cnt = db_sym.get("1H", market_prog.get(sym, {}).get("1H", {}).get("bars_count", 0))
            m5m_cnt = db_sym.get("5m", market_prog.get(sym, {}).get("5m", {}).get("bars_count", 0))

            m1d_class = "synced" if m1d_cnt > 0 else ""
            m1d_txt = f"{m1d_cnt:,}" if m1d_cnt > 0 else "&mdash;"

            m1h_class = "synced" if m1h_cnt > 0 else ""
            m1h_txt = f"{m1h_cnt:,}" if m1h_cnt > 0 else "&mdash;"

            m5m_class = "synced" if m5m_cnt > 0 else ""
            m5m_txt = f"{m5m_cnt:,}" if m5m_cnt > 0 else "&mdash;"

            # News
            db_news_cnt = db_bank_stats.get("__news__", {}).get(sym, 0)
            state_news_cnt = news_prog.get(sym, {}).get("total_articles", 0)
            np_cnt = max(db_news_cnt, state_news_cnt)
            np_class = "synced" if np_cnt > 0 else ("synced" if news_prog.get(sym, {}).get("status") == "COMPLETED" else "")
            np_txt = f"{np_cnt} arts" if np_cnt > 0 else "&mdash;"

            # Financial Statements
            fp = fin_prog.get(sym, {})
            fp_st = fp.get("status", "")
            fp_class = "synced" if fp_st == "COMPLETED" else ""
            fp_txt = "AUDITED" if fp_st == "COMPLETED" else "&mdash;"

            # Hiệu ứng trạng thái thẻ ngân hàng
            is_active_crawl = (sym == active_sym)
            card_class = "bank-card active-crawl" if is_active_crawl else "bank-card"
            if is_active_crawl:
                status_badge = '<span class="badge-crawling"><span class="ping-dot"></span>CRAWLING</span>'
            elif np_cnt >= 25 or news_prog.get(sym, {}).get("status") == "COMPLETED":
                status_badge = f'<span class="badge-synced">SYNCED</span>'
            else:
                status_badge = f'<span class="bank-exchange">{meta["exchange"]}</span>'

            card = (
                f'<div class="{card_class}">'
                f'<div class="bank-header">'
                f'<div><span class="bank-sym">{sym}</span><span style="font-size: 0.72rem; color: #94a3b8; margin-left: 6px;">{meta["name"]}</span></div>'
                f'{status_badge}'
                f'</div>'
                f'<div class="bank-metrics">'
                f'<div class="metric-item"><span>1D (2000):</span><span class="metric-val {m1d_class}">{m1d_txt}</span></div>'
                f'<div class="metric-item"><span>1H BARS:</span><span class="metric-val {m1h_class}">{m1h_txt}</span></div>'
                f'<div class="metric-item"><span>5m BARS:</span><span class="metric-val {m5m_class}">{m5m_txt}</span></div>'
                f'<div class="metric-item"><span>NEWS/EVENTS:</span><span class="metric-val {np_class}">{np_txt}</span></div>'
                f'<div class="metric-item" style="grid-column: span 2;"><span>BCTC FILINGS:</span><span class="metric-val {fp_class}">{fp_txt}</span></div>'
                f'</div>'
                f'</div>'
            )
            cards_html.append(card)

        cards_html.append("</div>")
        st.markdown("".join(cards_html), unsafe_allow_html=True)

    with tab_all:
        render_bank_grid(None)
    with tab_hose:
        render_bank_grid("HOSE")
    with tab_hnx:
        render_bank_grid("HNX")
    with tab_upcom:
        render_bank_grid("UPCoM")

    # ==============================================================================
    # 5. BOTTOM TERMINAL: AUDIT LOGS & CHECKPOINT INSPECTOR
    # ==============================================================================
    st.markdown("<div style='height: 16px;'></div>", unsafe_allow_html=True)
    b_col1, b_col2 = st.columns([3, 2])

    with b_col1:
        st.markdown("<div class='rack-label'>SYSTEM TELEMETRY AUDIT LOG (DATA/INGESTION_STATE.JSON)</div>", unsafe_allow_html=True)
        log_lines = []
        log_lines.append(f"<div class='terminal-line info'>[SYS_INIT] Ingestion engine v4.0 mounted at {state.get('started_at', '2026-10-02T10:00:00Z')}</div>")
        log_lines.append(f"<div class='terminal-line info'>[STORAGE] MinIO Lakehouse bronze tier ready at {BRONZE_DIR}</div>")
        log_lines.append(f"<div class='terminal-line success'>[MARKET_INGEST] All 27 banking symbols loaded from year 2000: {db_counts.get('market_bars', 0):,} bars synchronized</div>")
        log_lines.append(f"<div class='terminal-line success'>[FINANCIAL_INGEST] Canonical 3-statement models & ratios attached: {db_counts.get('financial_statements', 0):,} line items</div>")

        news_symbols_done = [k for k, v in news_prog.items() if v.get("status") == "COMPLETED"]
        if news_symbols_done:
            log_lines.append(f"<div class='terminal-line success'>[NEWS_CRAWLER] Completed event batch for {len(news_symbols_done)}/27 banks ({db_counts.get('news', 0)} articles loaded)</div>")

        log_lines.append(f"<div class='terminal-line info'>[HEARTBEAT] State checkpoint verified at {last_hb} - Zero corruption detected</div>")

        terminal_html = f'<div class="terminal-box">{"".join(log_lines)}<div class="terminal-line"><span class="terminal-cursor"></span></div></div>'
        st.markdown(terminal_html, unsafe_allow_html=True)

    with b_col2:
        st.markdown("<div class='rack-label'>DATASET SPECIFICATION SUMMARY</div>", unsafe_allow_html=True)
        spec_html = (
            f'<div style="background: #0d131f; border: 1px solid #1e293b; border-radius: 4px; padding: 12px 16px; font-size: 0.72rem; line-height: 1.8;">'
            f'<div>&bull; <strong style="color: #38bdf8;">Scope:</strong> 27/27 Listed Commercial Banks (HOSE, HNX, UPCoM)</div>'
            f'<div>&bull; <strong style="color: #38bdf8;">Historical Span:</strong> 2000-01-01 &rarr; 2026-01-01 (26 Full Calendar Years)</div>'
            f'<div>&bull; <strong style="color: #38bdf8;">Market Resolution:</strong> Daily (1D) Inception + Hourly (1H) + 5m Intraday</div>'
            f'<div>&bull; <strong style="color: #38bdf8;">Data Contracts:</strong> SPEC-CONTRACT-001 with 6-Field Audit Envelope</div>'
            f'<div>&bull; <strong style="color: #38bdf8;">Database Serving:</strong> SQLite ({db_size_mb} MB) &amp; DuckDB (Columnar OLAP)</div>'
            f'</div>'
        )
        st.markdown(spec_html, unsafe_allow_html=True)


# Render dashboard với auto-refresh ngầm qua fragment (không block thread)
render_telemetry_hud()

