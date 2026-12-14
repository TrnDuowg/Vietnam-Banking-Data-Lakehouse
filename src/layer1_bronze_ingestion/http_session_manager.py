"""Bộ Quản lý Phiên cào Dài hạn & Checkpoint Trạng thái (Ingestion Session Manager).

Tuân thủ SPEC-INGEST-003 v4.0 Mục 7:
- Quản trị tệp checkpoint 'data/ingestion_state.json' nguyên tử.
- Cho phép cắm máy chạy ngày đêm 24/7, tự động khôi phục (Resume) vị trí đang cào dở dang.
- Theo dõi tiến độ độc lập cho từng ngân hàng, từng khung thời gian, từng trang tin tức và từng quý BCTC.
"""

import os
import sys
import json
import time
import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_FILE_PATH = os.path.join(PROJECT_ROOT, "data", "_catalog_and_state", "checkpoints", "ingestion_state.json")


class IngestionSessionManager:
    """Quản trị trạng thái và checkpoint cho phiên cào dài hạn."""

    def __init__(self, state_file: str = STATE_FILE_PATH):
        self.state_file = state_file
        self.state: Dict[str, Any] = self._load_or_create_state()

    def _load_or_create_state(self) -> Dict[str, Any]:
        """Tải trạng thái từ tệp json hoặc tạo mới cấu trúc chuẩn nếu chưa có."""
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    logger.info(f"Đã nạp checkpoint phiên từ: {self.state_file}")
                    return data
            except Exception as e:
                logger.warning(f"Không thể đọc file checkpoint ({e}). Tạo checkpoint mới.")

        # Khởi tạo khung state mặc định
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        default_state = {
            "engine_version": "4.0.0",
            "session_id": f"session_{int(time.time())}",
            "started_at": now_str,
            "last_heartbeat": now_str,
            "global_status": "INITIALIZED",
            "market_bars": {
                "symbols_progress": {}  # symbol -> { "1D": status, "1H": status, "5m": status }
            },
            "news_archive": {
                "symbols_progress": {}  # symbol -> { "crawled_pages": N, "total_articles": M, "status": "..." }
            },
            "financial_statements": {
                "symbols_progress": {}  # symbol -> { "status": "...", "years_crawled": [...] }
            },
            "metrics": {
                "total_records_ingested": 0,
                "total_http_requests": 0,
                "total_errors_retried": 0,
                "total_bytes_written_mb": 0.0
            }
        }
        self._write_state_to_disk(default_state)
        return default_state

    def _write_state_to_disk(self, state_data: Dict[str, Any]):
        """Ghi an toàn nguyên tử xuống đĩa."""
        os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
        temp_file = f"{self.state_file}.tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(state_data, f, ensure_ascii=False, indent=2)
        # Thay thế nguyên tử
        if os.path.exists(self.state_file):
            os.replace(temp_file, self.state_file)
        else:
            os.rename(temp_file, self.state_file)

    def heartbeat(self):
        """Cập nhật nhịp tim (heartbeat) thời gian thực."""
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.state["last_heartbeat"] = now_str
        self._write_state_to_disk(self.state)

    # -------------------------------------------------------------
    # QUẢN TRỊ TRẠNG THÁI NẾN THỊ TRƯỜNG
    # -------------------------------------------------------------
    def is_market_done(self, symbol: str, timeframe: str) -> bool:
        sym_p = self.state["market_bars"]["symbols_progress"].get(symbol, {})
        tf_p = sym_p.get(timeframe, {})
        return tf_p.get("status") == "COMPLETED"

    def update_market_progress(
        self,
        symbol: str,
        timeframe: str,
        status: str,
        bars_count: int = 0,
        extra_info: Dict[str, Any] = None
    ):
        if symbol not in self.state["market_bars"]["symbols_progress"]:
            self.state["market_bars"]["symbols_progress"][symbol] = {}

        entry = {
            "status": status,
            "bars_count": bars_count,
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        }
        if extra_info:
            entry.update(extra_info)

        self.state["market_bars"]["symbols_progress"][symbol][timeframe] = entry
        self.state["metrics"]["total_records_ingested"] += bars_count
        self.heartbeat()

    # -------------------------------------------------------------
    # QUẢN TRỊ TRẠNG THÁI TIN TỨC ARCHIVE
    # -------------------------------------------------------------
    def get_news_page_cursor(self, symbol: str) -> int:
        """Lấy số trang đã cào gần nhất để tiếp tục lật trang."""
        sym_p = self.state["news_archive"]["symbols_progress"].get(symbol, {})
        return sym_p.get("last_crawled_page", 0)

    def is_news_done(self, symbol: str) -> bool:
        sym_p = self.state["news_archive"]["symbols_progress"].get(symbol, {})
        return sym_p.get("status") == "COMPLETED"

    def get_news_articles_count(self, symbol: str) -> int:
        sym_p = self.state["news_archive"]["symbols_progress"].get(symbol, {})
        return sym_p.get("total_articles", 0)

    def update_news_progress(
        self,
        symbol: str,
        last_page: int,
        added_articles: int,
        status: str = "IN_PROGRESS"
    ):
        if symbol not in self.state["news_archive"]["symbols_progress"]:
            self.state["news_archive"]["symbols_progress"][symbol] = {
                "last_crawled_page": 0,
                "total_articles": 0,
                "status": "IN_PROGRESS"
            }

        curr = self.state["news_archive"]["symbols_progress"][symbol]
        curr["last_crawled_page"] = last_page
        curr["total_articles"] = curr.get("total_articles", 0) + added_articles
        curr["status"] = status
        curr["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        self.state["metrics"]["total_records_ingested"] += added_articles
        self.heartbeat()

    # -------------------------------------------------------------
    # QUẢN TRỊ TRẠNG THÁI BÁO CÁO TÀI CHÍNH
    # -------------------------------------------------------------
    def is_financial_done(self, symbol: str) -> bool:
        sym_p = self.state["financial_statements"]["symbols_progress"].get(symbol, {})
        return sym_p.get("status") == "COMPLETED"

    def update_financial_progress(
        self,
        symbol: str,
        items_count: int,
        status: str = "COMPLETED"
    ):
        self.state["financial_statements"]["symbols_progress"][symbol] = {
            "status": status,
            "items_count": items_count,
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        }
        self.state["metrics"]["total_records_ingested"] += items_count
        self.heartbeat()

    def get_summary(self) -> Dict[str, Any]:
        """Tóm tắt nhanh tiến độ hiện tại."""
        m_prog = self.state["market_bars"]["symbols_progress"]
        n_prog = self.state["news_archive"]["symbols_progress"]
        f_prog = self.state["financial_statements"]["symbols_progress"]
        
        m_done = sum(1 for sym in m_prog.values() if sym.get("1D", {}).get("status") == "COMPLETED")
        n_articles = sum(v.get("total_articles", 0) for v in n_prog.values())
        f_done = sum(1 for v in f_prog.values() if v.get("status") == "COMPLETED")
        
        return {
            "session_id": self.state["session_id"],
            "started_at": self.state["started_at"],
            "last_heartbeat": self.state["last_heartbeat"],
            "market_1d_completed_symbols": m_done,
            "news_total_articles": n_articles,
            "financial_completed_symbols": f_done,
            "total_records_ingested": self.state["metrics"]["total_records_ingested"]
        }
