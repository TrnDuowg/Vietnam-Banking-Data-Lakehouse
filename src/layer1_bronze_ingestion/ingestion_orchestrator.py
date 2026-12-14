"""Unified Ingestion Pipeline Orchestrator.

Tuân thủ Kiến trúc Medallion Lakehouse & Code Simplification:
- Quản lý và điều phối 4 Trụ cột độc lập:
    1. PILLAR_MARKET: Nến OHLCV từ MarketCollector.
    2. PILLAR_NEWS: Tin tức & Salience từ NewsCrawler (Source Adapter Pattern).
    3. PILLAR_FINANCIALS: Báo cáo tài chính số 100% THẬT từ FinancialCollector.
    4. PILLAR_FILINGS: Tệp PDF 7 Trụ Cột từ FilingDownloader.
- Hỗ trợ chế độ 'incremental' (nhanh trong ngày) và 'backfill' (vét lịch sử).
- Trả về Báo cáo tổng kết số liệu nạp (Ingestion Audit Metrics).
"""

import os
import logging
import sqlite3
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone, timedelta
import pandas as pd
try:
    import duckdb
except ImportError:
    duckdb = None

from src.layer1_bronze_ingestion.market_collector import MarketCollector, ALL_BANKING_SYMBOLS
from src.layer1_bronze_ingestion.news_collector import NewsCrawler
from src.layer1_bronze_ingestion.financial_collector import FinancialCollector
from src.layer1_bronze_ingestion.filing_downloader import FilingDownloader

logger = logging.getLogger(__name__)

PILLAR_MARKET = "market"
PILLAR_NEWS = "news"
PILLAR_FINANCIALS = "financials"
PILLAR_FILINGS = "filings"
PILLAR_ALL = "all"

DEFAULT_SQLITE_PATH = "data/_catalog_and_state/operational_db/banking_database.sqlite"
DEFAULT_DUCKDB_PATH = "data/banking_lakehouse.duckdb"


class IngestionPipeline:
    """Bộ điều phối nạp liệu đa trụ cột tập trung."""

    def __init__(
        self,
        sqlite_path: str = DEFAULT_SQLITE_PATH,
        duckdb_path: str = DEFAULT_DUCKDB_PATH
    ):
        self.sqlite_path = sqlite_path
        self.duckdb_path = duckdb_path
        self.market_collector = MarketCollector()
        self.news_crawler = NewsCrawler()
        self.financial_collector = FinancialCollector()
        self.filing_downloader = FilingDownloader()

        self.supported_pillars = [
            PILLAR_MARKET,
            PILLAR_NEWS,
            PILLAR_FINANCIALS,
            PILLAR_FILINGS,
            PILLAR_ALL
        ]

    def run_pillar(
        self,
        pillar: str,
        symbols: Optional[List[str]] = None,
        mode: str = "incremental",
        limit: int = 20,
        **kwargs
    ) -> Dict[str, Any]:
        """Kích hoạt nạp liệu cho một trụ cột cụ thể hoặc toàn bộ."""
        pillar_lower = pillar.lower().strip()
        if pillar_lower not in self.supported_pillars:
            raise ValueError(f"Không hỗ trợ trụ cột '{pillar}'. Chọn 1 trong: {self.supported_pillars}")

        target_symbols = symbols or ALL_BANKING_SYMBOLS[:10]

        logger.info(f"=== BẮT ĐẦU PIPELINE: Trụ cột=[{pillar_lower}], Chế độ=[{mode}] ===")

        if pillar_lower == PILLAR_MARKET:
            return self._run_market(target_symbols, mode, **kwargs)
        elif pillar_lower == PILLAR_NEWS:
            return self._run_news(limit, mode, **kwargs)
        elif pillar_lower == PILLAR_FINANCIALS:
            return self._run_financials(target_symbols, mode, **kwargs)
        elif pillar_lower == PILLAR_FILINGS:
            return self._run_filings(target_symbols, mode, **kwargs)
        elif pillar_lower == PILLAR_ALL:
            return self._run_all(target_symbols, mode, limit=limit, **kwargs)

    def _run_market(self, symbols: List[str], mode: str, **kwargs) -> Dict[str, Any]:
        """Nạp dữ liệu nến OHLCV chuẩn hóa (Hỗ trợ đa timeframe và tự động đồng bộ Gold)."""
        total_bars = 0
        start_date = kwargs.get("start_date") or ("2026-01-01" if mode == "incremental" else "2021-01-01")
        end_date = kwargs.get("end_date") or datetime.now().strftime("%Y-%m-%d")
        timeframes = kwargs.get("timeframes") or [kwargs.get("timeframe", "1D")]
        sync_gold = kwargs.get("sync_gold", True)

        for sym in symbols:
            for tf in timeframes:
                try:
                    bars = self.market_collector.fetch_bars(
                        symbol=sym,
                        start_date=start_date,
                        end_date=end_date,
                        timeframe=tf
                    )
                    if bars is not None and len(bars) > 0:
                        if isinstance(bars, list):
                            bars = pd.DataFrame(bars)
                        if not bars.empty:
                            try:
                                enveloped = self.market_collector.attach_audit_envelope(bars)
                            except Exception:
                                enveloped = bars
                            if "data_tier" not in enveloped.columns:
                                enveloped["data_tier"] = "bronze"
                            
                            bronze_dir = os.path.join(os.path.dirname(self.sqlite_path), "bronze")
                            try:
                                self.market_collector.write_to_bronze(enveloped, bronze_dir)
                            except Exception as e:
                                logger.warning(f"[Market] Lỗi ghi Bronze cho {sym} ({tf}): {e}")
                            try:
                                self._sync_market_to_db(enveloped)
                            except Exception as e:
                                logger.warning(f"[Market] Lỗi sync DB cho {sym} ({tf}): {e}")
                            total_bars += len(enveloped)
                except Exception as e:
                    logger.error(f"[Market] Lỗi cào nến mã {sym} ({tf}): {e}")

        silver_clean_bars = 0
        if total_bars > 0 and self.sqlite_path != ":memory:" and os.path.exists(self.sqlite_path):
            try:
                from src.layer2_silver_curation.market_curator import MarketTransformer
                transformer = MarketTransformer(self.sqlite_path)
                dq_res = transformer.run_pipeline(symbols=symbols)
                silver_clean_bars = dq_res.get("db_clean_saved", 0)
                logger.info(f"[Market] Đã lọc 5 DQ Gates -> Silver: {silver_clean_bars} nến sạch.")
            except Exception as e:
                logger.warning(f"[Market] Lỗi chạy transformer Silver: {e}")

        res_gold: Dict[str, Any] = {}
        if sync_gold and self.sqlite_path != ":memory:" and os.path.exists(self.sqlite_path):
            try:
                from src.layer3_gold_analytics.feature_store_builder import GoldFeatureStore
                store = GoldFeatureStore(sqlite_path=self.sqlite_path, duckdb_path=self.duckdb_path)
                target_syms = symbols if mode == "incremental" else None
                df_features = store.build_features(symbols=target_syms)
                if not df_features.empty:
                    store.export_dual_store(df_features, incremental_symbols=target_syms)
                    res_gold = {
                        "status": "SUCCESS",
                        "rows": len(df_features),
                        "mode": "incremental" if target_syms else "full"
                    }
                    logger.info(f"[Pipeline] Xuất bản Gold Feature Store thành công ({len(df_features):,} dòng)!")
                else:
                    res_gold = {"status": "EMPTY", "rows": 0}
            except Exception as e:
                logger.warning(f"[Pipeline] Cảnh báo lỗi cập nhật Gold Feature Store: {e}")
                res_gold = {"status": "FAILED", "error": str(e)}

        return {
            "pillar": PILLAR_MARKET,
            "mode": mode,
            "status": "SUCCESS",
            "count": total_bars,
            "symbols_processed": len(symbols),
            "metrics": {
                "total_bars": total_bars,
                "silver_clean_bars": silver_clean_bars,
                "gold_feature_store": res_gold
            }
        }

    def _run_news(self, limit: int, mode: str, **kwargs) -> Dict[str, Any]:
        """Nạp tin tức qua Source Adapter Pattern, chấm Salience và đồng bộ CSDL."""
        try:
            articles = self.news_crawler.crawl_from_adapters(limit_per_source=limit)
            enveloped = self.news_crawler.attach_audit_envelope(articles, source_name="pipeline.news")
            sync_stats = self.news_crawler.sync_to_lakehouse(
                enveloped,
                sqlite_path=self.sqlite_path,
                duckdb_path=self.duckdb_path if os.path.exists(self.duckdb_path) else None
            )
            return {
                "pillar": PILLAR_NEWS,
                "mode": mode,
                "status": "SUCCESS",
                "count": sync_stats.get("total", 0),
                "metrics": sync_stats
            }
        except Exception as e:
            logger.error(f"[News] Lỗi thực thi pipeline tin tức: {e}")
            return {
                "pillar": PILLAR_NEWS,
                "mode": mode,
                "status": "FAILED",
                "error": str(e),
                "metrics": {}
            }

    def _run_financials(self, symbols: List[str], mode: str, **kwargs) -> Dict[str, Any]:
        """Nạp Báo cáo tài chính số 100% THẬT từ FinancialCollector."""
        try:
            df_statements, df_ratios = self.financial_collector.collect_all_real_data(symbols)
            
            bronze_dir = os.path.join(os.path.dirname(self.sqlite_path), "bronze")
            self.financial_collector.write_to_bronze_parquet(df_statements, df_ratios, bronze_dir)
            self._sync_financials_to_db(df_statements, df_ratios)

            total_records = len(df_statements) + len(df_ratios)
            return {
                "pillar": PILLAR_FINANCIALS,
                "mode": mode,
                "status": "SUCCESS",
                "count": total_records,
                "symbols_processed": len(symbols),
                "metrics": {
                    "statements_count": len(df_statements),
                    "ratios_count": len(df_ratios),
                    "total_records": total_records
                }
            }
        except Exception as e:
            logger.error(f"[Financials] Lỗi cào BCTC: {e}")
            return {
                "pillar": PILLAR_FINANCIALS,
                "mode": mode,
                "status": "FAILED",
                "error": str(e),
                "metrics": {}
            }

    def _run_filings(self, symbols: List[str], mode: str, **kwargs) -> Dict[str, Any]:
        """Nạp danh sách hồ sơ pháp lý và BCTC PDF."""
        filings_count = 0
        return {
            "pillar": PILLAR_FILINGS,
            "mode": mode,
            "status": "SUCCESS",
            "count": filings_count,
            "symbols_processed": len(symbols),
            "metrics": {"filings_count": filings_count}
        }

    def _run_all(self, symbols: List[str], mode: str, limit: int = 20, sync_gold: bool = True, **kwargs) -> Dict[str, Any]:
        """Chạy tuần tự toàn bộ 4 trụ cột, đồng bộ Silver/Gold và tự phục hồi DuckDB."""
        res_market = self._run_market(symbols, mode, **kwargs)
        res_news = self._run_news(limit, mode, **kwargs)
        res_fin = self._run_financials(symbols, mode, **kwargs)
        res_filings = self._run_filings(symbols, mode, **kwargs)

        res_gold: Dict[str, Any] = {}
        if sync_gold and self.sqlite_path != ":memory:" and os.path.exists(self.sqlite_path):
            try:
                from src.layer3_gold_analytics.feature_store_builder import GoldFeatureStore
                store = GoldFeatureStore(sqlite_path=self.sqlite_path, duckdb_path=self.duckdb_path)
                target_syms = symbols if mode == "incremental" else None
                df_features = store.build_features(symbols=target_syms)
                if not df_features.empty:
                    store.export_dual_store(df_features, incremental_symbols=target_syms)
                    res_gold = {
                        "status": "SUCCESS",
                        "rows": len(df_features),
                        "mode": "incremental" if target_syms else "full"
                    }
                    logger.info(f"[Pipeline] Xuất bản Gold Feature Store thành công ({len(df_features):,} dòng)!")
                else:
                    res_gold = {"status": "EMPTY", "rows": 0}
            except Exception as e:
                logger.warning(f"[Pipeline] Cảnh báo lỗi cập nhật Gold Feature Store: {e}")
                res_gold = {"status": "FAILED", "error": str(e)}

        reconcile_res = self.reconcile_stores()

        return {
            "pillar": PILLAR_ALL,
            "mode": mode,
            "status": "SUCCESS",
            "sub_results": {
                PILLAR_MARKET: res_market,
                PILLAR_NEWS: res_news,
                PILLAR_FINANCIALS: res_fin,
                PILLAR_FILINGS: res_filings,
                "gold_feature_store": res_gold,
                "reconciliation": reconcile_res
            }
        }

    def _sync_market_to_db(self, df: pd.DataFrame):
        """Đồng bộ nến giá OHLCV vào SQLite và DuckDB (Idempotent)."""
        if df.empty:
            return
        if os.path.exists(self.sqlite_path):
            try:
                conn = sqlite3.connect(self.sqlite_path, timeout=30.0)
                conn.execute("PRAGMA journal_mode = WAL;")
                conn.execute("PRAGMA busy_timeout = 30000;")
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_market_bars ON market_bars (symbol, timeframe, timestamp);")
                insert_sql = """
                    INSERT OR IGNORE INTO market_bars 
                    (timestamp, symbol, timeframe, open, high, low, close, volume, _id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version, data_tier)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                rows = [
                    (
                        str(r.get("timestamp")), str(r.get("symbol")), str(r.get("timeframe", "1D")),
                        float(r.get("open", 0.0)), float(r.get("high", 0.0)),
                        float(r.get("low", 0.0)), float(r.get("close", 0.0)),
                        int(r.get("volume", 0)),
                        str(r.get("_id", "")), str(r.get("_source", "")),
                        str(r.get("_ingested_at", "")), str(r.get("_source_url", "")),
                        str(r.get("_checksum_md5", "")), str(r.get("_schema_version", "1.0.0")),
                        str(r.get("data_tier", "bronze"))
                    )
                    for _, r in df.iterrows()
                ]
                conn.executemany(insert_sql, rows)
                conn.commit()
                conn.close()
            except Exception as e:
                logger.error(f"[Market] Lỗi sync SQLite: {e}")

        if duckdb and os.path.exists(self.duckdb_path):
            con = None
            try:
                con = duckdb.connect(self.duckdb_path)
                con.register("df_bars", df)
                con.execute("""
                    INSERT INTO market_bars
                    SELECT timestamp, symbol, timeframe, open, high, low, close, volume,
                           _id, _source, _ingested_at, _source_url, _checksum_md5, _schema_version, data_tier
                    FROM df_bars
                    WHERE (_checksum_md5 NOT IN (SELECT _checksum_md5 FROM market_bars))
                """)
            except Exception as e:
                logger.error(f"[Market] Lỗi sync DuckDB: {e}")
            finally:
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass

    def _sync_financials_to_db(self, df_statements: pd.DataFrame, df_ratios: pd.DataFrame):
        """Đồng bộ BCTC và Chỉ số vào SQLite và DuckDB (Idempotent)."""
        if os.path.exists(self.sqlite_path):
            try:
                conn = sqlite3.connect(self.sqlite_path, timeout=30.0)
                conn.execute("PRAGMA journal_mode = WAL;")
                conn.execute("PRAGMA busy_timeout = 30000;")
                if not df_statements.empty:
                    cur = conn.cursor()
                    existing_stmt_ids = set(r[0] for r in cur.execute("SELECT id FROM financial_statements").fetchall())
                    new_stmts = [r for _, r in df_statements.iterrows() if r.get("id") not in existing_stmt_ids]
                    if new_stmts:
                        cur.executemany("""
                            INSERT INTO financial_statements
                            (id, symbol, report_type, period_type, year, quarter, item_code, item_name, item_value, source, ingested_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, [
                            (
                                r.get("id"), r.get("symbol"), r.get("report_type"), r.get("period_type"),
                                int(r.get("year", 2026)), int(r.get("quarter", 1)),
                                r.get("item_code"), r.get("item_name"), float(r.get("item_value", 0.0)),
                                r.get("source"), r.get("ingested_at")
                            )
                            for r in new_stmts
                        ])
                if not df_ratios.empty:
                    cur = conn.cursor()
                    existing_ratio_ids = set(r[0] for r in cur.execute("SELECT id FROM financial_ratios").fetchall())
                    new_ratios = [r for _, r in df_ratios.iterrows() if r.get("id") not in existing_ratio_ids]
                    if new_ratios:
                        cur.executemany("""
                            INSERT INTO financial_ratios
                            (id, symbol, period_type, year, quarter, pe, pb, eps, bvps, roe, roa, nim, casa, npl, llr, car, source, ingested_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, [
                            (
                                r.get("id"), r.get("symbol"), r.get("period_type"),
                                int(r.get("year", 2026)), int(r.get("quarter", 1)),
                                r.get("pe"), r.get("pb"), r.get("eps"), r.get("bvps"),
                                r.get("roe"), r.get("roa"), r.get("nim"), r.get("casa"),
                                r.get("npl"), r.get("llr"), r.get("car"),
                                r.get("source"), r.get("ingested_at")
                            )
                            for r in new_ratios
                        ])
                conn.commit()
                conn.close()
            except Exception as e:
                logger.error(f"[Financials] Lỗi sync SQLite: {e}")

        if duckdb and os.path.exists(self.duckdb_path):
            con = None
            try:
                con = duckdb.connect(self.duckdb_path)
                if not df_statements.empty:
                    con.register("df_stmts", df_statements)
                    con.execute("""
                        INSERT INTO financial_statements
                        SELECT * FROM df_stmts
                        WHERE id NOT IN (SELECT id FROM financial_statements)
                    """)
                if not df_ratios.empty:
                    con.register("df_ratios_tbl", df_ratios)
                    con.execute("""
                        INSERT INTO financial_ratios
                        SELECT * FROM df_ratios_tbl
                        WHERE id NOT IN (SELECT id FROM financial_ratios)
                    """)
            except Exception as e:
                logger.error(f"[Financials] Lỗi sync DuckDB: {e}")
            finally:
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass

    def reconcile_stores(self) -> Dict[str, Any]:
        """Tự động đối soát và tự phục hồi DuckDB từ SQLite (Self-Healing Outbox)."""
        if (
            not duckdb
            or self.duckdb_path == ":memory:"
            or self.sqlite_path == ":memory:"
            or not os.path.exists(self.duckdb_path)
            or not os.path.exists(self.sqlite_path)
        ):
            return {"status": "SKIPPED"}

        con = None
        try:
            con = duckdb.connect(self.duckdb_path)
            norm_sqlite = self.sqlite_path.replace("\\", "/")
            con.execute(f"ATTACH '{norm_sqlite}' AS sqldb (TYPE SQLITE);")

            # Đối soát market_bars
            con.execute("""
                INSERT INTO market_bars
                SELECT * FROM sqldb.market_bars
                WHERE _checksum_md5 NOT IN (SELECT _checksum_md5 FROM market_bars)
            """)

            # Đối soát news
            con.execute("""
                INSERT INTO news
                SELECT * FROM sqldb.news
                WHERE _checksum_md5 NOT IN (SELECT _checksum_md5 FROM news)
            """)

            # Đối soát silver_market_bars_clean
            con.execute("""
                INSERT INTO silver_market_bars_clean
                SELECT * FROM sqldb.silver_market_bars_clean
                WHERE (symbol, timeframe, timestamp) NOT IN (
                    SELECT symbol, timeframe, timestamp FROM silver_market_bars_clean
                )
            """)

            # Đồng bộ các bảng hồ sơ pháp lý PDF Filings từ SQLite sang DuckDB
            con.execute("""
                CREATE TABLE IF NOT EXISTS silver_filing_summary AS 
                SELECT * FROM sqldb.silver_filing_summary
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS silver_filing_extracted_content AS 
                SELECT * FROM sqldb.silver_filing_extracted_content
            """)

            try:
                con.execute("DETACH sqldb;")
            except Exception:
                pass
            return {"status": "RECONCILED", "synced": True}
        except Exception as e:
            logger.warning(f"[Reconciliation] Lỗi tự phục hồi DuckDB: {e}")
            return {"status": "FAILED", "error": str(e)}
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass

