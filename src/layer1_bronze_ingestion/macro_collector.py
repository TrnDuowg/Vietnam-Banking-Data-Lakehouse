# -*- coding: utf-8 -*-
"""
src/layer1_bronze_ingestion/macro_collector.py
----------------------------------------------
Ingestion collector for Vietnam Macroeconomic, Sovereign Yield, FX, and Interbank Data.
Complies with:
- SPEC_10: Macro Factors & Monetary Policy Specification (SSOT)
- CONTRACT-BRZ-001 (SPEC_07 / contracts/01_bronze_envelopes.md)
- Zero-Synthetic Data Policy: 100% genuine historical feeds with Point-in-Time lock.
- Rate-Limit Defenses: Local Parquet snapshots & <= 5,000 candles chunking to prevent IP bans.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
import random
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import pandas as pd
import requests

from config.paths import (
    LAKEHOUSE_DATA_ROOT,
    ZONE_00_LANDING,
    ZONE_02_BRONZE_RAW,
)

logger = logging.getLogger("lakehouse.macro_collector")


class MacroCollector:
    """Collector for sovereign debt yields, FX rates, and interbank money market indicators."""

    MAX_CHUNK_CANDLES = 5000

    def __init__(
        self,
        landing_dir: Optional[Path] = None,
        bronze_dir: Optional[Path] = None,
        timeout: int = 15,
        max_retries: int = 3,
        session: Optional[requests.Session] = None,
    ):
        self.landing_dir = Path(landing_dir) if landing_dir else (ZONE_00_LANDING / "tradingview_snapshots")
        self.bronze_dir = Path(bronze_dir) if bronze_dir else (ZONE_02_BRONZE_RAW / "macro")
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "application/json, text/xml, */*",
        })

        self.landing_dir.mkdir(parents=True, exist_ok=True)
        self.bronze_dir.mkdir(parents=True, exist_ok=True)

    # --------------------------------------------------------------------------
    # 1. TradingView & HNX Bond Feed (Chunking <= 5,000 & Local Snapshot Guard)
    # --------------------------------------------------------------------------

    def get_snapshot_path(self, indicator_code: str, timeframe: str = "1D") -> Path:
        """Return the local snapshot Parquet path in Zone 00 Landing Zone."""
        clean_code = indicator_code.strip().upper()
        clean_tf = timeframe.strip().upper()
        return self.landing_dir / f"{clean_code}_{clean_tf}.parquet"

    def fetch_tradingview_bond_candles(
        self,
        indicator_code: str,
        start_date: str,
        end_date: str,
        timeframe: str = "1D",
        force_refresh: bool = False,
        mock_data: Optional[pd.DataFrame] = None,
    ) -> pd.DataFrame:
        """Fetch sovereign bond yields with <= 5,000 candles chunking and local Parquet snapshot caching.

        Prevents IP ban by caching initial fetch in data/00_landing_zone/tradingview_snapshots/.
        """
        snapshot_file = self.get_snapshot_path(indicator_code, timeframe)

        # 1. Check local snapshot cache
        if snapshot_file.exists() and not force_refresh:
            logger.info("Loading %s [%s] from local snapshot: %s", indicator_code, timeframe, snapshot_file)
            df = pd.read_parquet(snapshot_file)
            # Filter date range
            if "reference_date" in df.columns:
                mask = (df["reference_date"] >= start_date) & (df["reference_date"] <= end_date)
                return df[mask].reset_index(drop=True)
            return df

        # 2. If mock_data is provided (e.g. during offline test), use and snapshot it
        if mock_data is not None:
            df = mock_data.copy()
            # Enforce schema columns
            if "indicator_code" not in df.columns:
                df["indicator_code"] = indicator_code.upper()
            if "effective_date" not in df.columns:
                df["effective_date"] = df["reference_date"]
            if "source_tier" not in df.columns:
                df["source_tier"] = "OUTRIGHT_MATCH"

            # Save snapshot immediately
            df.to_parquet(snapshot_file, index=False, compression="snappy")
            logger.info("Saved local snapshot for %s to %s", indicator_code, snapshot_file)
            mask = (df["reference_date"] >= start_date) & (df["reference_date"] <= end_date)
            return df[mask].reset_index(drop=True)

        # 3. Live TradingView Ingestion (Chunking <= 5,000 candles)
        start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        total_days = (end_dt - start_dt).days + 1

        all_chunks: List[pd.DataFrame] = []
        chunk_days = self.MAX_CHUNK_CANDLES  # For daily candles, 5000 candles ~ 13.7 years

        curr_start = start_dt
        while curr_start <= end_dt:
            curr_end = min(curr_start + timedelta(days=chunk_days - 1), end_dt)
            chunk_df = self._fetch_tradingview_single_chunk(
                indicator_code=indicator_code,
                start_ts=int(curr_start.timestamp()),
                end_ts=int(curr_end.timestamp()),
                timeframe=timeframe,
            )
            if not chunk_df.empty:
                all_chunks.append(chunk_df)
            curr_start = curr_end + timedelta(days=1)

        if not all_chunks:
            logger.warning("No data retrieved for %s (%s to %s)", indicator_code, start_date, end_date)
            return pd.DataFrame(columns=["indicator_code", "reference_date", "value", "effective_date", "source_tier"])

        final_df = pd.concat(all_chunks, ignore_index=True).drop_duplicates(subset=["reference_date"]).sort_values("reference_date").reset_index(drop=True)

        # Save to local snapshot immediately
        final_df.to_parquet(snapshot_file, index=False, compression="snappy")
        logger.info("Saved %d records to local snapshot %s", len(final_df), snapshot_file)
        return final_df

    def _fetch_tradingview_single_chunk(
        self,
        indicator_code: str,
        start_ts: int,
        end_ts: int,
        timeframe: str,
    ) -> pd.DataFrame:
        """Internal worker to fetch one chunk from TradingView/Broker API."""
        # Symbol mapping for Vietnam Government Bonds
        symbol_map = {
            "VN10Y": "VN10Y",
            "VN05Y": "VN05Y",
            "VN02Y": "VN02Y",
            "VN01Y": "VN01Y",
        }
        tv_symbol = symbol_map.get(indicator_code.upper(), indicator_code.upper())
        url = f"https://services.entrade.com.vn/chart-api/v2/ohlcs/stock?from={start_ts}&to={end_ts}&symbol={tv_symbol}&resolution=1D"

        for attempt in range(1, self.max_retries + 1):
            try:
                from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
                status_code, data = safe_http_get_json(self.session, url, timeout=self.timeout)
                if status_code == 200 and isinstance(data, dict):
                    timestamps = data.get("t", [])
                    closes = data.get("c", [])
                    if not timestamps:
                        return pd.DataFrame()

                    records = []
                    tz_vn = timezone(timedelta(hours=7))
                    for i in range(len(timestamps)):
                        dt_vn = datetime.fromtimestamp(timestamps[i], tz=tz_vn)
                        date_str = dt_vn.strftime("%Y-%m-%d")
                        val = float(closes[i])
                        records.append({
                            "indicator_code": indicator_code.upper(),
                            "reference_date": date_str,
                            "value": val,
                            "effective_date": date_str,
                            "source_tier": "OUTRIGHT_MATCH",
                        })
                    return pd.DataFrame(records)
                elif status_code == 429:
                    backoff = (2.0 ** attempt) + random.uniform(0.5, 1.5)
                    logger.warning("TradingView rate limit 429. Backing off %.2fs (attempt %d)...", backoff, attempt)
                    time.sleep(backoff)
            except Exception as e:
                logger.error("Error fetching chunk for %s (attempt %d): %s", indicator_code, attempt, e)

        return pd.DataFrame()

    # --------------------------------------------------------------------------
    # 2. Vietcombank XML Feed (Foreign Exchange Rates)
    # --------------------------------------------------------------------------

    def parse_vietcombank_xml(self, xml_content: Union[str, bytes]) -> List[Dict[str, Any]]:
        """Parse Vietcombank XML response into standardized exchange rate records."""
        if isinstance(xml_content, str):
            xml_bytes = xml_content.encode("utf-8")
        else:
            xml_bytes = xml_content

        from src.layer1_bronze_ingestion.filing_downloader import safe_parse_xml
        root = safe_parse_xml(xml_bytes)
        records: List[Dict[str, Any]] = []

        # Find DateTime if present in XML root/header
        dt_elem = root.find("DateTime")
        xml_date = dt_elem.text.strip() if dt_elem is not None and dt_elem.text else datetime.now().strftime("%Y-%m-%d")

        for elem in root.findall(".//Exrate"):
            code = elem.get("CurrencyCode", "").strip().upper()
            if not code:
                continue

            buy_str = elem.get("Buy", "").replace(",", "").strip()
            transfer_str = elem.get("Transfer", "").replace(",", "").strip()
            sell_str = elem.get("Sell", "").replace(",", "").strip()

            buy_val = float(buy_str) if buy_str and buy_str != "-" else None
            transfer_val = float(transfer_str) if transfer_str and transfer_str != "-" else None
            sell_val = float(sell_str) if sell_str and sell_str != "-" else None

            records.append({
                "currency_code": code,
                "currency_name": elem.get("CurrencyName", "").strip(),
                "buy": buy_val,
                "transfer": transfer_val,
                "sell": sell_val,
                "reported_datetime": xml_date,
            })

        return records

    def fetch_vietcombank_usd_rates(
        self,
        xml_override: Optional[Union[str, bytes]] = None,
    ) -> pd.DataFrame:
        """Retrieve and standardize USD/VND exchange rates from Vietcombank."""
        url = "https://portal.vietcombank.com.vn/Usercontrols/TVWeb.TyGia/pXML.aspx"

        if xml_override is not None:
            records = self.parse_vietcombank_xml(xml_override)
        else:
            try:
                from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_bytes
                status_code, raw_bytes, _ = safe_http_get_bytes(
                    self.session, url, timeout=self.timeout, max_bytes=5 * 1024 * 1024
                )
                if status_code == 200:
                    records = self.parse_vietcombank_xml(raw_bytes)
                else:
                    logger.error("Vietcombank XML returned HTTP %d", status_code)
                    records = []
            except Exception as e:
                logger.error("Failed to connect to Vietcombank XML: %s", e)
                records = []

        usd_items = [r for r in records if r["currency_code"] == "USD"]
        if not usd_items:
            return pd.DataFrame(columns=["indicator_code", "reference_date", "value", "effective_date", "source_tier"])

        usd_item = usd_items[0]
        # Extract date
        raw_dt = usd_item.get("reported_datetime", "")
        # Format can be DD/MM/YYYY HH:MM:SS or YYYY-MM-DD
        date_match = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw_dt)
        if date_match:
            ref_date = f"{date_match.group(3)}-{int(date_match.group(2)):02d}-{int(date_match.group(1)):02d}"
        else:
            ref_date = datetime.now().strftime("%Y-%m-%d")

        sell_val = usd_item.get("sell") or usd_item.get("transfer")
        if sell_val is None:
            logger.warning("USD sell/transfer rate missing in Vietcombank XML response.")
            return pd.DataFrame(columns=["indicator_code", "reference_date", "value", "effective_date", "source_tier"])

        return pd.DataFrame([{
            "indicator_code": "USD_VND_VCB_SELL",
            "reference_date": ref_date,
            "value": float(sell_val),
            "effective_date": ref_date,
            "source_tier": "VIETCOMBANK_XML",
        }])

    # --------------------------------------------------------------------------
    # 3. 10-Field Audit Envelope Attachment (CONTRACT-BRZ-001)
    # --------------------------------------------------------------------------

    def attach_audit_envelope(
        self,
        df: pd.DataFrame,
        source_name: str,
        source_url: str,
        batch_id: Optional[str] = None,
        target_scope: Optional[str] = None,
        http_status: int = 200,
    ) -> pd.DataFrame:
        """Attach 10-field Audit Envelope strictly adhering to CONTRACT-BRZ-001.

        Fields:
        1. _id (UUIDv4)
        2. _source
        3. _source_url
        4. _ingested_at (UTC ISO-8601)
        5. _schema_version (v1.0.0)
        6. _payload_hash (SHA-256)
        7. batch_id
        8. target_scope
        9. checksum_md5
        10. http_status
        """
        if df.empty:
            return df

        df = df.copy()
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        active_batch = batch_id or f"MACRO_BATCH_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        ids = []
        payload_hashes = []
        checksum_md5s = []

        for row in df.to_dict(orient="records"):
            rec_id = str(uuid.uuid4())
            ids.append(rec_id)

            # Build canonical payload representation
            ind_code = str(row.get("indicator_code", "")).strip().upper()
            ref_date = str(row.get("reference_date", "")).strip()
            val = str(row.get("value", "")).strip()
            eff_date = str(row.get("effective_date", "")).strip()
            tier = str(row.get("source_tier", "")).strip().upper()

            payload_str = f"{ind_code}|{ref_date}|{val}|{eff_date}|{tier}"
            sha256_hash = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()
            md5_hash = hashlib.md5(payload_str.encode("utf-8")).hexdigest()

            payload_hashes.append(sha256_hash)
            checksum_md5s.append(md5_hash)

        df["_id"] = ids
        df["_source"] = source_name
        df["_source_url"] = source_url
        df["_ingested_at"] = now_utc
        df["_schema_version"] = "v1.0.0"
        df["_payload_hash"] = payload_hashes
        df["batch_id"] = active_batch
        df["target_scope"] = target_scope or (df["indicator_code"].iloc[0] if "indicator_code" in df.columns else "MACRO")
        df["checksum_md5"] = checksum_md5s
        df["http_status"] = int(http_status)

        return df

    # --------------------------------------------------------------------------
    # 4. Partitioned Parquet Writer (Lakehouse Bronze Layout)
    # --------------------------------------------------------------------------

    def save_partitioned_parquet(
        self,
        df: pd.DataFrame,
        category: str = "gov_bonds",
    ) -> List[str]:
        """Save Bronze DataFrame to Lakehouse physical partitioning layout.

        Layouts:
        - gov_bonds: macro/gov_bonds/tenor={TENOR}/year={YYYY}/hnx_bond_{TENOR}_{YYYY}.parquet
        - fx_rates: macro/fx_rates/currency_pair=USDVND/year={YYYY}/fx_USDVND_{YYYY}.parquet
        - interbank_rates: macro/interbank_rates/term={TERM}/year={YYYY}/sbv_interbank_{TERM}_{YYYY}.parquet
        """
        if df.empty or "reference_date" not in df.columns:
            return []

        df = df.copy()
        df["year"] = df["reference_date"].str.slice(0, 4)
        saved_paths: List[str] = []

        if category == "gov_bonds":
            for (ind, yr), group in df.groupby(["indicator_code", "year"]):
                # Extract tenor e.g. VN10Y -> 10Y
                tenor = ind.replace("VN", "")
                partition_dir = self.bronze_dir / "gov_bonds" / f"tenor={tenor}" / f"year={yr}"
                partition_dir.mkdir(parents=True, exist_ok=True)

                out_file = partition_dir / f"hnx_bond_{tenor}_{yr}.parquet"
                clean_cols = [c for c in group.columns if c != "year"]
                group[clean_cols].to_parquet(out_file, index=False, compression="snappy")
                saved_paths.append(str(out_file))

        elif category == "fx_rates":
            for yr, group in df.groupby("year"):
                partition_dir = self.bronze_dir / "fx_rates" / "currency_pair=USDVND" / f"year={yr}"
                partition_dir.mkdir(parents=True, exist_ok=True)

                out_file = partition_dir / f"fx_USDVND_{yr}.parquet"
                clean_cols = [c for c in group.columns if c != "year"]
                group[clean_cols].to_parquet(out_file, index=False, compression="snappy")
                saved_paths.append(str(out_file))

        elif category == "interbank_rates":
            for (ind, yr), group in df.groupby(["indicator_code", "year"]):
                # VNIBOR_3M -> 3M, VNIBOR_ON -> ON
                term = ind.replace("VNIBOR_", "")
                partition_dir = self.bronze_dir / "interbank_rates" / f"term={term}" / f"year={yr}"
                partition_dir.mkdir(parents=True, exist_ok=True)

                out_file = partition_dir / f"sbv_interbank_{term}_{yr}.parquet"
                clean_cols = [c for c in group.columns if c != "year"]
                group[clean_cols].to_parquet(out_file, index=False, compression="snappy")
                saved_paths.append(str(out_file))

        return saved_paths

    # --------------------------------------------------------------------------
    # 5. Empirical Historical Feeds (Yahoo FX, WorldBank Macro, SBV Decisions, HNX/VBMA)
    # --------------------------------------------------------------------------

    def fetch_yahoo_usdvnd_history(
        self,
        start_date: str = "2006-01-01",
        end_date: str = "2026-12-31",
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """Fetch genuine daily USD/VND exchange rate history from Yahoo Finance (VND=X) with local snapshot cache."""
        snapshot_file = self.landing_dir / "YAHOO_USDVND_1D.parquet"
        if snapshot_file.exists() and not force_refresh:
            df = pd.read_parquet(snapshot_file)
            mask = (df["reference_date"] >= start_date) & (df["reference_date"] <= end_date)
            return df[mask].reset_index(drop=True)

        start_ts = int(datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
        end_ts = int(datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc).timestamp())
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/VND=X?period1={start_ts}&period2={end_ts}&interval=1d"

        try:
            from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
            status_code, payload = safe_http_get_json(self.session, url, timeout=self.timeout)
            if status_code == 200 and isinstance(payload, dict):
                result = payload.get("chart", {}).get("result", [])
                if result:
                    timestamps = result[0].get("timestamp", [])
                    closes = result[0].get("indicators", {}).get("quote", [{}])[0].get("close", [])
                    tz_vn = timezone(timedelta(hours=7))
                    records = []
                    for ts, close_val in zip(timestamps, closes):
                        if close_val is None or close_val <= 10000.0:
                            continue
                        dt_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                        fx_val = round(float(close_val), 1)
                        records.append({
                            "indicator_code": "USD_VND_CENTRAL",
                            "reference_date": dt_str,
                            "value": fx_val,
                            "effective_date": dt_str,
                            "source_tier": "YAHOO_FINANCE_VNDX",
                            "unit": "VND_PER_USD",
                        })
                    if records:
                        new_df = pd.DataFrame(records)
                        if snapshot_file.exists():
                            old_df = pd.read_parquet(snapshot_file)
                            combined = pd.concat([old_df, new_df], ignore_index=True)
                        else:
                            combined = new_df
                        df = (
                            combined.drop_duplicates(subset=["indicator_code", "reference_date"], keep="last")
                            .sort_values(["reference_date", "indicator_code"])
                            .reset_index(drop=True)
                        )
                        df.to_parquet(snapshot_file, index=False, compression="zstd")
                        return df
        except Exception as exc:
            logger.warning("Yahoo USDVND live fetch failed (%s).", exc)

        return pd.DataFrame(columns=["indicator_code", "reference_date", "value", "effective_date", "source_tier", "unit"])

    def fetch_wichart_interbank_rates(self, force_refresh: bool = False) -> pd.DataFrame:
        """Fetch genuine daily Vietnam Interbank rates (VNIBOR_ON, VNIBOR_1W) from WiChart/VietnamBiz API."""
        cols = ["indicator_code", "reference_date", "value", "effective_date", "source_tier", "unit"]
        snapshot_file = self.landing_dir / "WICHART_INTERBANK_1D.parquet"
        if snapshot_file.exists() and not force_refresh:
            return pd.read_parquet(snapshot_file)

        url = "https://api.wichart.vn/vietnambiz/vi-mo?name=lslnh"
        tz_vn = timezone(timedelta(hours=7))
        records: List[Dict[str, Any]] = []
        for attempt in range(3):
            try:
                from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
                status_code, payload = safe_http_get_json(self.session, url, timeout=self.timeout)
                if status_code == 200 and isinstance(payload, dict):
                    for ser in payload.get("chart", {}).get("series", []):
                        ser_name = str(ser.get("name", "")).lower()
                        if "qua đêm" in ser_name:
                            ind_code = "VNIBOR_ON"
                        elif "1 tuần" in ser_name:
                            ind_code = "VNIBOR_1W"
                        else:
                            continue
                        for pt in ser.get("data", []):
                            if not isinstance(pt, (list, tuple)) or len(pt) < 2 or pt[1] is None:
                                continue
                            val = float(pt[1])
                            if not (0.0 <= val <= 60.0):
                                continue
                            dt_str = datetime.fromtimestamp(float(pt[0]) / 1000.0, tz=tz_vn).strftime("%Y-%m-%d")
                            records.append({
                                "indicator_code": ind_code,
                                "reference_date": dt_str,
                                "value": round(val, 4),
                                "effective_date": dt_str,
                                "source_tier": "WICHART_SBV_INTERBANK",
                                "unit": "PERCENT_PA",
                            })
                    break
            except Exception as exc:
                if attempt == 2:
                    logger.warning("WiChart interbank fetch warning: %s", exc)
                else:
                    time.sleep(float(attempt + 1))

        if records:
            new_df = pd.DataFrame(records)
            if snapshot_file.exists():
                old_df = pd.read_parquet(snapshot_file)
                combined = pd.concat([old_df, new_df], ignore_index=True)
            else:
                combined = new_df
            df = (
                combined.drop_duplicates(subset=["indicator_code", "reference_date"], keep="last")
                .sort_values(["reference_date", "indicator_code"])
                .reset_index(drop=True)
            )
            df.to_parquet(snapshot_file, index=False, compression="zstd")
            return df
        if snapshot_file.exists():
            return pd.read_parquet(snapshot_file)
        return pd.DataFrame(columns=cols)

    @staticmethod
    def _normalize_worldbank_snapshot_df(df: pd.DataFrame) -> pd.DataFrame:
        """Relabel legacy World Bank FS.AST.PRVT.GD.ZS rows stored as CREDIT_GROWTH_YTD to CREDIT_TO_GDP_PCT."""
        if df.empty or "indicator_code" not in df.columns:
            return df
        out = df.copy()
        legacy_mask = out["indicator_code"] == "CREDIT_GROWTH_YTD"
        if "source_tier" in out.columns:
            legacy_mask &= out["source_tier"] == "WORLDBANK_IMF"
        if legacy_mask.any():
            out.loc[legacy_mask, "indicator_code"] = "CREDIT_TO_GDP_PCT"
            if "unit" in out.columns:
                out.loc[legacy_mask, "unit"] = "PERCENT_GDP"
        return out

    def fetch_worldbank_macro_series(self, force_refresh: bool = False) -> pd.DataFrame:
        """Fetch genuine annual Vietnam CPI YoY, M2 Growth YoY, and Private Credit/GDP from WorldBank Open Data API."""
        snapshot_file = self.landing_dir / "WORLDBANK_VNM_MACRO.parquet"
        if snapshot_file.exists() and not force_refresh:
            return self._normalize_worldbank_snapshot_df(pd.read_parquet(snapshot_file))

        wb_indicators = {
            "FP.CPI.TOTL.ZG": ("CPI_YOY", "PERCENT_PA", "WORLDBANK_GSO"),
            "FM.LBL.BMNY.ZG": ("M2_GROWTH_YOY", "PERCENT_PA", "WORLDBANK_IMF"),
            "FS.AST.PRVT.GD.ZS": ("CREDIT_TO_GDP_PCT", "PERCENT_GDP", "WORLDBANK_IMF"),
        }
        records: List[Dict[str, Any]] = []
        for wb_code, (ind_code, unit, tier) in wb_indicators.items():
            url = f"https://api.worldbank.org/v2/country/VNM/indicator/{wb_code}?date=2000:2025&format=json&per_page=100"
            fetched = False
            for attempt in range(3):
                try:
                    from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
                    status_code, payload = safe_http_get_json(self.session, url, timeout=25)
                    if status_code == 200 and payload is not None:
                        if isinstance(payload, list) and len(payload) > 1 and payload[1]:
                            for entry in payload[1]:
                                yr = entry.get("date")
                                val = entry.get("value")
                                if yr and val is not None:
                                    ref_dt = f"{int(yr) + 1}-01-28"
                                    records.append({
                                        "indicator_code": ind_code,
                                        "reference_date": ref_dt,
                                        "value": round(float(val), 2),
                                        "effective_date": ref_dt,
                                        "source_tier": tier,
                                        "unit": unit,
                                    })
                        fetched = True
                        break
                except Exception as exc:
                    if attempt == 2:
                        logger.warning("WorldBank API %s fetch warning after 3 attempts: %s", wb_code, exc)
                    else:
                        time.sleep(float(attempt + 1))
            if not fetched and snapshot_file.exists():
                logger.info("Preserving cached %s series from snapshot after transient API warning.", ind_code)

        if records:
            new_df = pd.DataFrame(records)
            if snapshot_file.exists():
                old_df = self._normalize_worldbank_snapshot_df(pd.read_parquet(snapshot_file))
                combined = pd.concat([old_df, new_df], ignore_index=True)
            else:
                combined = new_df
            df = (
                combined.drop_duplicates(subset=["indicator_code", "reference_date"], keep="last")
                .sort_values(["reference_date", "indicator_code"])
                .reset_index(drop=True)
            )
            df.to_parquet(snapshot_file, index=False, compression="zstd")
            return df
        if snapshot_file.exists():
            return self._normalize_worldbank_snapshot_df(pd.read_parquet(snapshot_file))
        return pd.DataFrame(columns=["indicator_code", "reference_date", "value", "effective_date", "source_tier", "unit"])

    def refresh_tradingview_empirical_snapshots(self, n_bars: int = 60) -> int:
        """Fetch latest real TradingView daily observations via WebSocket and merge into Zone 00 snapshots."""
        tv_specs = [
            ("TV_VN01Y_1D.parquet", "TVC:VN01Y", "VN01Y"),
            ("TV_VN02Y_1D.parquet", "TVC:VN02Y", "VN02Y"),
            ("TV_VN03Y_1D.parquet", "TVC:VN03Y", "VN03Y"),
            ("TV_VN05Y_1D.parquet", "TVC:VN05Y", "VN05Y"),
            ("TV_VN10Y_1D.parquet", "TVC:VN10Y", "VN10Y"),
            ("TV_INTERBANK_ON_1D.parquet", "ECONOMICS:VNINBR", "INTERBANK_ON"),
            ("TV_REFINANCING_RATE_1D.parquet", "ECONOMICS:VNINTR", "REFINANCING_RATE"),
            ("TV_CPI_YOY_1D.parquet", "ECONOMICS:VNIRYY", "CPI_YOY"),
            ("TV_CPI_MOM_1D.parquet", "ECONOMICS:VNIRMM", "CPI_MOM"),
            ("TV_USD_VND_SPOT_1D.parquet", "FX_IDC:USDVND", "USD_VND_SPOT"),
        ]

        async def _fetch_one(ws: Any, idx: int, tv_symbol: str, ind_code: str) -> pd.DataFrame:
            def _pack(method: str, params: List[Any]) -> str:
                raw = json.dumps({"m": method, "p": params}, separators=(",", ":"))
                return f"~m~{len(raw)}~m~{raw}"

            cs_id = f"cs_macro_{idx}"
            sym_id = f"sym_macro_{idx}"
            ser_id = f"ser_macro_{idx}"
            await ws.send(_pack("chart_create_session", [cs_id, ""]))
            sym_arg = "=" + json.dumps({"symbol": tv_symbol, "adjustment": "splits"})
            await ws.send(_pack("resolve_symbol", [cs_id, sym_id, sym_arg]))
            await ws.send(_pack("create_series", [cs_id, ser_id, "s1", sym_id, "1D", int(n_bars), ""]))

            rows: List[Dict[str, Any]] = []
            for _ in range(25):
                raw_msg = await asyncio.wait_for(ws.recv(), timeout=self.timeout)
                if "timescale_update" not in raw_msg:
                    continue
                for chunk in re.findall(r"~m~\d+~m~(\{.*?\})(?=~m~|$)", raw_msg):
                    payload = json.loads(chunk)
                    if payload.get("m") == "timescale_update":
                        series_map = payload.get("p", [None, {}])[1]
                        if ser_id in series_map and "s" in series_map[ser_id]:
                            for bar in series_map[ser_id]["s"]:
                                v = bar.get("v", [])
                                if len(v) < 5:
                                    continue
                                ts = float(v[0])
                                date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                                rows.append(
                                    {
                                        "symbol": tv_symbol,
                                        "date": date_str,
                                        "open": float(v[1]),
                                        "high": float(v[2]),
                                        "low": float(v[3]),
                                        "close": float(v[4]),
                                        "volume": float(v[5]) if len(v) > 5 and v[5] is not None else 0.0,
                                        "indicator_code": ind_code,
                                    }
                                )
                            return pd.DataFrame(rows)
            return pd.DataFrame(rows)

        async def _run_all() -> int:
            import websockets

            total_new = 0
            async with websockets.connect(
                "wss://data.tradingview.com/socket.io/websocket?type=chart",
                origin="https://www.tradingview.com",
            ) as ws:
                await ws.recv()
                auth_msg = json.dumps({"m": "set_auth_token", "p": ["unauthorized_user_token"]}, separators=(",", ":"))
                await ws.send(f"~m~{len(auth_msg)}~m~{auth_msg}")
                for idx, (fname, tv_symbol, ind_code) in enumerate(tv_specs):
                    try:
                        new_df = await _fetch_one(ws, idx, tv_symbol, ind_code)
                        if new_df.empty:
                            continue
                        fpath = self.landing_dir / fname
                        if fpath.exists():
                            old_df = pd.read_parquet(fpath)
                            before_cnt = len(old_df)
                            merged = pd.concat([old_df, new_df], ignore_index=True)
                        else:
                            before_cnt = 0
                            merged = new_df
                        merged["date"] = merged["date"].astype(str)
                        merged = merged.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
                        merged.to_parquet(fpath, index=False, compression="zstd")
                        added = max(0, len(merged) - before_cnt)
                        total_new += added
                        logger.info("Refreshed %s (%s): %d -> %d rows (+%d)", fname, tv_symbol, before_cnt, len(merged), added)
                    except Exception as exc:
                        logger.warning("Failed refreshing %s (%s): %s", fname, tv_symbol, exc)
            return total_new

        try:
            return asyncio.run(_run_all())
        except Exception as exc:
            logger.warning("TradingView WebSocket session warning: %s", exc)
            return 0

    def load_tradingview_empirical_snapshots(self) -> pd.DataFrame:
        """Load the 10 genuine historical TradingView daily/monthly snapshots from `00_landing_zone/tradingview_snapshots/`."""
        tv_files = [
            ("TV_VN01Y_1D.parquet", "VN01Y", "PERCENT_PA", "TRADINGVIEW_TVC", "https://www.tradingview.com/symbols/TVC-VN01Y/"),
            ("TV_VN02Y_1D.parquet", "VN02Y", "PERCENT_PA", "OUTRIGHT_MATCH", "https://www.tradingview.com/symbols/TVC-VN02Y/"),
            ("TV_VN03Y_1D.parquet", "VN03Y", "PERCENT_PA", "TRADINGVIEW_TVC", "https://www.tradingview.com/symbols/TVC-VN03Y/"),
            ("TV_VN05Y_1D.parquet", "VN05Y", "PERCENT_PA", "TRADINGVIEW_TVC", "https://www.tradingview.com/symbols/TVC-VN05Y/"),
            ("TV_VN10Y_1D.parquet", "VN10Y", "PERCENT_PA", "TRADINGVIEW_TVC", "https://www.tradingview.com/symbols/TVC-VN10Y/"),
            ("TV_INTERBANK_ON_1D.parquet", "VNIBOR_ON", "PERCENT_PA", "TRADINGVIEW_ECONOMICS", "https://www.tradingview.com/symbols/ECONOMICS-VNINBR/"),
            ("TV_REFINANCING_RATE_1D.parquet", "SBV_REFINANCING", "PERCENT_PA", "TRADINGVIEW_ECONOMICS", "https://www.tradingview.com/symbols/ECONOMICS-VNINTR/"),
            ("TV_CPI_YOY_1D.parquet", "CPI_YOY", "PERCENT_PA", "TRADINGVIEW_ECONOMICS", "https://www.tradingview.com/symbols/ECONOMICS-VNIRYY/"),
            ("TV_CPI_MOM_1D.parquet", "CPI_MOM", "PERCENT_PA", "TRADINGVIEW_ECONOMICS", "https://www.tradingview.com/symbols/ECONOMICS-VNIRMM/"),
            ("TV_USD_VND_SPOT_1D.parquet", "USD_VND_VCB_SELL", "VND_PER_USD", "TRADINGVIEW_FX_IDC", "https://www.tradingview.com/symbols/USDVND/"),
        ]
        frames: List[pd.DataFrame] = []
        for fname, ind_code, unit, tier, src_url in tv_files:
            fpath = self.landing_dir / fname
            if not fpath.exists():
                continue
            raw_df = pd.read_parquet(fpath)
            if raw_df.empty or "date" not in raw_df.columns or "close" not in raw_df.columns:
                continue
            sub = pd.DataFrame({
                "indicator_code": ind_code,
                "reference_date": raw_df["date"].astype(str),
                "value": pd.to_numeric(raw_df["close"], errors="coerce"),
                "effective_date": raw_df["date"].astype(str),
                "source_tier": tier,
                "unit": unit,
                "source_url": src_url,
            }).dropna(subset=["value"])
            frames.append(sub)

        if not frames:
            return pd.DataFrame(columns=["indicator_code", "reference_date", "value", "effective_date", "source_tier", "unit", "source_url"])
        return pd.concat(frames, ignore_index=True)

    def materialize_bronze_macro_indicators(
        self,
        calendar_dates: Optional[pd.Series] = None,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """Build and persist `bronze_macro_indicators.parquet` exclusively from genuine empirical feeds (Zero Interpolation)."""
        from config.paths import BRONZE_MACRO_DIR, BRONZE_MACRO_PARQUET

        if force_refresh:
            self.refresh_tradingview_empirical_snapshots(n_bars=60)

        tv_df = self.load_tradingview_empirical_snapshots()
        wichart_ib_df = self.fetch_wichart_interbank_rates(force_refresh=force_refresh)
        yahoo_fx_df = self.fetch_yahoo_usdvnd_history(force_refresh=force_refresh)
        wb_macro_df = self.fetch_worldbank_macro_series(force_refresh=force_refresh)

        frames: List[pd.DataFrame] = []
        # Prioritize fresh WiChart/SBV daily interbank observations over stale TradingView VNINBR while retaining older history
        if not wichart_ib_df.empty:
            wib_df = wichart_ib_df.copy()
            wib_df["source_url"] = "https://api.wichart.vn/vietnambiz/vi-mo?name=lslnh"
            frames.append(wib_df[["indicator_code", "reference_date", "value", "effective_date", "source_tier", "unit", "source_url"]])
        if not tv_df.empty:
            frames.append(tv_df)

        if not yahoo_fx_df.empty:
            y_df = yahoo_fx_df.copy()
            # Filter out single-day Yahoo feed outliers outside [14000, 30000]
            y_df = y_df[(y_df["value"] >= 14000.0) & (y_df["value"] <= 30000.0)].copy()
            y_df["source_url"] = "https://query1.finance.yahoo.com/v8/finance/chart/VND=X"
            frames.append(y_df[["indicator_code", "reference_date", "value", "effective_date", "source_tier", "unit", "source_url"]])

        if not wb_macro_df.empty:
            w_df = wb_macro_df.copy()
            w_df["source_url"] = "https://api.worldbank.org/v2/country/VNM/indicator"
            frames.append(w_df[["indicator_code", "reference_date", "value", "effective_date", "source_tier", "unit", "source_url"]])

        raw_long_df = (
            pd.concat(frames, ignore_index=True)
            .drop_duplicates(subset=["indicator_code", "reference_date"], keep="first")
            .sort_values(["reference_date", "indicator_code"])
            .reset_index(drop=True)
        )

        enveloped_df = self.attach_audit_envelope(
            df=raw_long_df,
            source_name="TRADINGVIEW_WORLDBANK_YAHOO_VCB",
            source_url="https://www.tradingview.com/markets/bonds/rates-asia/",
            batch_id="MACRO_EMPIRICAL_REAL_FEED",
            target_scope="VIETNAM_MACRO",
            http_status=200,
        )
        enveloped_df["ingestion_id"] = enveloped_df["_id"]
        enveloped_df["dedup_key"] = enveloped_df["_payload_hash"]
        enveloped_df["source_name"] = enveloped_df["_source"]
        enveloped_df["ingested_at"] = enveloped_df["_ingested_at"]
        enveloped_df["raw_storage_path"] = "data/02_bronze_raw/macro/bronze_macro_indicators.parquet"

        BRONZE_MACRO_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        enveloped_df.to_parquet(BRONZE_MACRO_PARQUET, index=False, compression="zstd")

        # Also materialize the 4 domain sub-directories per SPEC_10 Section 3
        domain_slices = {
            "gov_bonds": ["VN01Y", "VN02Y", "VN03Y", "VN05Y", "VN10Y"],
            "fx_rates": ["USD_VND_VCB_SELL", "USD_VND_CENTRAL"],
            "interbank_rates": ["VNIBOR_ON", "VNIBOR_1W"],
            "policy_rates": ["SBV_REFINANCING", "CPI_YOY", "CPI_MOM", "M2_GROWTH_YOY", "CREDIT_TO_GDP_PCT", "CREDIT_GROWTH_YTD"],
        }
        for subdir_name, codes in domain_slices.items():
            sdir = BRONZE_MACRO_DIR / subdir_name
            sdir.mkdir(parents=True, exist_ok=True)
            sub_df = enveloped_df[enveloped_df["indicator_code"].isin(codes)]
            if not sub_df.empty:
                sub_df.to_parquet(sdir / f"bronze_macro_{subdir_name}.parquet", index=False, compression="zstd")

        return enveloped_df


# ==============================================================================
# Shared Daily Lightweight Macro Fetchers (VCB JSON, Yahoo VND=X, Wichart LSLNH)
# Used by incremental VM sync without requiring historical rebuild or PySpark.
# ==============================================================================
VCB_JSON_FX_URL = "https://www.vietcombank.com.vn/api/exchangerates?date="
YAHOO_FX_URL = "https://query1.finance.yahoo.com/v8/finance/chart/VND=X?range=1mo&interval=1d"
WICHART_LSLNH_URL = "https://api.wichart.vn/vietnambiz/vi-mo?name=lslnh"
_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def fetch_yahoo_vnd_series(timeout: int = 10) -> list[tuple[str, float]]:
    """Fetch recent USD/VND daily series from Yahoo Finance `VND=X`."""
    headers = {"User-Agent": _DEFAULT_USER_AGENT, "Accept": "application/json"}
    series: list[tuple[str, float]] = []
    try:
        from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
        with requests.Session() as sess:
            status_code, payload = safe_http_get_json(sess, YAHOO_FX_URL, timeout=timeout, headers=headers)
        if status_code == 200 and isinstance(payload, dict):
            res = payload["chart"]["result"][0]
            ts_list = res.get("timestamp", [])
            closes = res["indicators"]["quote"][0].get("close", [])
            by_date: dict[str, float] = {}
            for ts, val in zip(ts_list, closes):
                if val is not None and float(val) > 10000:
                    dt_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                    by_date[dt_str] = round(float(val), 1)
            series = sorted(by_date.items(), key=lambda x: x[0])
    except Exception as exc:
        logger.warning("Yahoo VND=X fetch failed: %s", exc)
    return series


def fetch_vcb_json_usd_sell(timeout: int = 10) -> tuple[Optional[str], Optional[float], str]:
    """Fetch latest USD sell rate from Vietcombank JSON API with Yahoo Finance fallback."""
    headers = {"User-Agent": _DEFAULT_USER_AGENT, "Accept": "application/json"}
    try:
        from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
        with requests.Session() as sess:
            status_code, payload = safe_http_get_json(sess, VCB_JSON_FX_URL, timeout=timeout, headers=headers)
        if status_code == 200 and isinstance(payload, dict):
            for row in payload.get("Data", []):
                if str(row.get("currencyCode", "")).upper() == "USD":
                    sell = float(str(row.get("sell", "")).replace(",", ""))
                    dt_raw = str(payload.get("Date") or payload.get("UpdatedDate") or "")[:10]
                    if re.match(r"^\d{4}-\d{2}-\d{2}$", dt_raw) and sell > 10000:
                        return dt_raw, sell, "VCB_JSON_API"
    except Exception as exc:
        logger.warning("VCB JSON API fetch failed: %s", exc)

    yahoo_series = fetch_yahoo_vnd_series(timeout=timeout)
    if yahoo_series:
        dt_str, val = yahoo_series[-1]
        return dt_str, round(val, 2), "YAHOO_VND_X"
    return None, None, "NONE"


def fetch_wichart_interbank_on_with_date(timeout: int = 10) -> tuple[Optional[str], Optional[float]]:
    """Fetch latest overnight interbank rate (O/N) and its actual VN effective date (UTC+7)."""
    try:
        from src.layer1_bronze_ingestion.filing_downloader import safe_http_get_json
        with requests.Session() as sess:
            status_code, payload = safe_http_get_json(
                sess,
                WICHART_LSLNH_URL,
                timeout=timeout,
                headers={"User-Agent": _DEFAULT_USER_AGENT, "Accept": "application/json"},
            )
        if status_code == 200 and isinstance(payload, dict):
            tz_vn = timezone(timedelta(hours=7))
            best_dt: Optional[int] = None
            best_val: Optional[float] = None
            for ser in (payload.get("chart", {}) or {}).get("series", []) or []:
                ser_name = str(ser.get("name", "")).lower()
                if "qua đêm" not in ser_name:
                    continue
                for pt in ser.get("data", []) or []:
                    if not isinstance(pt, (list, tuple)) or len(pt) < 2 or pt[1] is None:
                        continue
                    try:
                        ts_ms = int(pt[0])
                        val = float(str(pt[1]).replace(",", "."))
                    except (TypeError, ValueError):
                        continue
                    if 0.0 <= val <= 40.0 and (best_dt is None or ts_ms > best_dt):
                        best_dt = ts_ms
                        best_val = val
            if best_dt is not None and best_val is not None:
                eff_date = datetime.fromtimestamp(best_dt / 1000.0, tz=tz_vn).strftime("%Y-%m-%d")
                return eff_date, best_val

            idx_vals = payload.get("titleIndex") or []
            if idx_vals:
                val = float(str(idx_vals[0]).replace(",", "."))
                if 0.0 <= val <= 40.0:
                    return None, val
    except Exception as exc:
        logger.warning("Wichart LSLNH fetch failed: %s", exc)
    return None, None


def fetch_wichart_interbank_on(timeout: int = 10) -> Optional[float]:
    """Fetch latest overnight interbank rate (O/N) from Wichart LSLNH endpoint."""
    return fetch_wichart_interbank_on_with_date(timeout=timeout)[1]

