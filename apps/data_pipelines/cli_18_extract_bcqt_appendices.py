"""CLI Stage 18: Bóc tách toàn bộ kho PDF Báo cáo Tình hình Quản trị (2010–2026) & Chuẩn hóa Cổ đông >= 1%.

@spec F:/DA2/dac-ta-ky-thuat/SPEC_24_GOVERNANCE_OWNERSHIP_DATA_COVERAGE_SPEC.md
- Chạy song song an toàn với GeminiKeyPool tách pool cho từng worker + Checkpoint JSONL lũy đẳng (--resume).
- Cách ly tệp sai công ty (TBC/STG) và quy chế nội bộ sang quarantine_ir_filings.parquet.
- Xuất Parquet Silver & Gold + cập nhật View DuckDB.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    BRONZE_IR_FILINGS_PDF_DIR,
    BRONZE_NEWS_ARTICLES_DIR,
    BRONZE_OWNERSHIP_GOV_DIR,
    BRONZE_SHAREHOLDERS_1PCT_PARQUET,
    CATALOG_CHECKPOINTS_DIR,
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACTS_DIR,
    GOLD_LEADERSHIP_DIRECTORY_PARQUET,
    GOLD_OWNERSHIP_1PCT_PARQUET,
    QUARANTINE_FILINGS_PARQUET,
    SILVER_FILINGS_EXTRACTED_DIR,
    SILVER_GOVERNANCE_INSIDERS_PARQUET,
    SILVER_GOVERNANCE_RELATED_PARQUET,
    SILVER_GOVERNANCE_TX_PARQUET,
    SILVER_NEWS_CURATED_DIR,
    SILVER_OWNERSHIP_GOV_DIR,
    SILVER_SHAREHOLDERS_1PCT_PARQUET,
    ensure_lakehouse_directories,
)
from src.layer2_silver_curation.filings_ocr.gemini_vision_extractor import GeminiKeyPool
from src.layer2_silver_curation.governance_appendix_extractor import BANK_ISSUER_ALIASES, GovernanceAppendixExtractor
from src.layer2_silver_curation.shareholder_1pct_extractor import Shareholder1PctExtractor, fetch_article_full_text

CHECKPOINT_JSONL = CATALOG_CHECKPOINTS_DIR / "governance_appendix_extraction_checkpoint.jsonl"
SLICE_CACHE_JSONL = CATALOG_CHECKPOINTS_DIR / "governance_appendix_slices.jsonl"


def _load_slice_cache(slice_path: Path, exclude_file_ids: Set[str]) -> Dict[tuple[str, str], Dict[str, Any]]:
    cache: Dict[tuple[str, str], Dict[str, Any]] = {}
    if not slice_path.exists():
        return cache
    with open(slice_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                fid = str(rec.get("file_id") or "")
                lbl = str(rec.get("label") or "")
                res = rec.get("res")
                if fid and lbl and isinstance(res, dict) and fid not in exclude_file_ids:
                    cache[(fid, lbl)] = res
            except Exception:
                continue
    return cache


def _load_target_governance_pdfs(gold_filings_pq: Path, bronze_meta_pq: Path) -> pd.DataFrame:
    df_gf = pd.read_parquet(gold_filings_pq)
    df_bm = pd.read_parquet(bronze_meta_pq)[
        ["ingestion_id", "dedup_key", "announcement_title", "source_url", "raw_storage_path"]
    ].drop_duplicates("ingestion_id")
    merged = df_gf.merge(df_bm, left_on="file_id", right_on="ingestion_id", how="left")

    mask = (
        merged["doc_type"].fillna("").str.lower().str.contains("governance")
        | merged["file_name"].fillna("").str.lower().str.contains("corporate_governance|bao-cao-quan-tri|bao-cao-tinh-hinh-quan-tri")
        | merged["announcement_title"].fillna("").str.lower().str.contains("corporate governance|tình hình quản trị|quản trị công ty")
    )
    gov_df = merged[mask].copy()
    gov_df = gov_df.drop_duplicates(subset=["file_id"], keep="first")

    # Build fast in-memory filename lookup once for legacy 'data/bronze/filings/...' paths
    name_index: Dict[str, str] = {}
    for pdf_p in BRONZE_IR_FILINGS_PDF_DIR.rglob("*.pdf"):
        name_index.setdefault(pdf_p.name, str(pdf_p))

    def _resolve_path(row: pd.Series) -> str:
        for cand in (str(row.get("file_path") or ""), str(row.get("raw_storage_path") or "")):
            if not cand or cand == "None":
                continue
            p_cand = Path(cand)
            if p_cand.exists():
                return str(p_cand)
            norm = cand.replace("\\", "/")
            if "data/bronze/filings/" in norm:
                rel = norm.split("data/bronze/filings/", 1)[1]
                mapped = BRONZE_IR_FILINGS_PDF_DIR / rel
                if mapped.exists():
                    return str(mapped)
        fname = str(row.get("file_name") or "")
        return name_index.get(fname, str(row.get("file_path") or ""))

    gov_df["file_path"] = gov_df.apply(_resolve_path, axis=1)
    # Prioritize 2020-2026 first, then older history
    gov_df = gov_df.sort_values(["fiscal_year", "symbol"], ascending=[False, True]).reset_index(drop=True)
    return gov_df


def _load_checkpoint(ckpt_path: Path) -> Dict[str, Dict[str, Any]]:
    done: Dict[str, Dict[str, Any]] = {}
    if not ckpt_path.exists():
        return done
    with open(ckpt_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                fid = rec.get("file_id")
                if fid and rec.get("status") == "SUCCESS":
                    has_data = bool(rec.get("insiders") or rec.get("related_parties"))
                    if has_data or int(rec.get("total_pages") or 0) <= 5:
                        done[fid] = rec
                elif fid and rec.get("status") == "QUARANTINE" and rec.get("reason") != "FILE_NOT_FOUND":
                    done[fid] = rec
            except Exception:
                continue
    return done


def _materialize_silver_parquets(done_map: Dict[str, Dict[str, Any]]) -> tuple[int, int, int, List[Dict[str, Any]]]:
    all_insiders: List[Dict[str, Any]] = []
    all_related: List[Dict[str, Any]] = []
    all_tx: List[Dict[str, Any]] = []
    quarantine_rows: List[Dict[str, Any]] = []
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for rec in done_map.values():
        if rec.get("status") == "SUCCESS":
            all_insiders.extend(rec.get("insiders") or [])
            all_related.extend(rec.get("related_parties") or [])
            all_tx.extend(rec.get("transactions") or [])
        elif rec.get("status") == "QUARANTINE":
            quarantine_rows.append(
                {
                    "file_id": rec.get("file_id"),
                    "symbol": rec.get("symbol"),
                    "file_path": "",
                    "failure_reason": rec.get("reason") or "ISSUER_MISMATCH",
                    "quarantined_at": now_utc,
                }
            )

    def _save_silver(rows: List[Dict[str, Any]], cols: List[str], out_path: Path) -> int:
        df = pd.DataFrame(rows) if rows else pd.DataFrame(columns=cols)
        tmp = out_path.with_suffix(".tmp.parquet")
        df.to_parquet(tmp, index=False, compression="zstd")
        tmp.replace(out_path)
        return len(df)

    c_ins = _save_silver(
        all_insiders,
        [
            "file_id", "symbol", "fiscal_year", "report_period", "report_date",
            "person_key", "full_name", "birth_year", "id_masked", "position",
            "board_group", "appointment_date", "dismissal_date", "shares_end",
            "ownership_pct_end", "extraction_mode", "confidence_score",
        ],
        SILVER_GOVERNANCE_INSIDERS_PARQUET,
    )
    c_rel = _save_silver(
        all_related,
        [
            "file_id", "symbol", "fiscal_year", "report_period", "report_date",
            "insider_person_key", "insider_name", "related_entity_key", "related_entity_name",
            "entity_type", "relationship", "related_position_org", "shares_end",
            "ownership_pct_end", "id_masked", "extraction_mode",
        ],
        SILVER_GOVERNANCE_RELATED_PARQUET,
    )
    c_tx = _save_silver(
        all_tx,
        [
            "file_id", "symbol", "fiscal_year", "report_period", "report_date",
            "trader_name", "related_to", "relationship", "shares_before",
            "shares_after", "ownership_pct_after", "transaction_date", "reason", "extraction_mode",
        ],
        SILVER_GOVERNANCE_TX_PARQUET,
    )
    return c_ins, c_rel, c_tx, quarantine_rows


def run_extraction(
    workers: int = 2,
    limit: int = 0,
    skip_1pct_news: bool = False,
    slice_workers: int = 1,
    only_1pct: bool = False,
) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    ensure_lakehouse_directories()
    SILVER_FILINGS_EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
    SILVER_OWNERSHIP_GOV_DIR.mkdir(parents=True, exist_ok=True)
    BRONZE_OWNERSHIP_GOV_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_CHECKPOINTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 72)
    print("STAGE 18: EXTRACT BCQT APPENDICES (2010-2026) & >=1% SHAREHOLDERS")
    print("=" * 72)

    gold_filings_pq = GOLD_FACTS_DIR / "gold_fact_ir_filings.parquet"
    bronze_meta_pq = BRONZE_IR_FILINGS_PDF_DIR / "bronze_ir_filings_metadata.parquet"

    gov_df = _load_target_governance_pdfs(gold_filings_pq, bronze_meta_pq)
    print(f"  [1/4] Target BCQT PDFs discovered: {len(gov_df)} files across {gov_df['symbol'].nunique()} banks.")

    if skip_1pct_news and GOLD_OWNERSHIP_1PCT_PARQUET.exists():
        df_1pct = pd.read_parquet(GOLD_OWNERSHIP_1PCT_PARQUET)
        print(f"  [2/4] Preserved existing >=1% disclosures -> {len(df_1pct)} rows across {df_1pct['symbol'].nunique()} banks.")
    else:
        s1_ext = Shareholder1PctExtractor()
        own_pq = GOLD_FACTS_DIR / "gold_dim_ownership.parquet"
        own_df = pd.read_parquet(own_pq) if own_pq.exists() else pd.DataFrame()
        s1_rows = s1_ext.from_ownership_dataframe(own_df)
        print(f"  [2/4] Extracted {len(s1_rows)} >=1% rows from CoCauSoHuu.")

        existing_news_pairs: Set[tuple[str, str]] = set()
        if GOLD_OWNERSHIP_1PCT_PARQUET.exists():
            df_existing_1p = pd.read_parquet(GOLD_OWNERSHIP_1PCT_PARQUET)
            prev_news = df_existing_1p[df_existing_1p["source_name"] != "CAFEF_COCAU_SOHUU"]
            if not prev_news.empty:
                s1_rows.extend(prev_news.to_dict("records"))
                existing_news_pairs = {
                    (str(r.get("symbol") or ""), str(r.get("source_url") or ""))
                    for _, r in prev_news.iterrows()
                    if r.get("source_url")
                }

        if not skip_1pct_news:
            valid_banks = set(own_df["symbol"].unique()) if not own_df.empty else (set(BANK_ISSUER_ALIASES.keys()))
            news_frames: List[pd.DataFrame] = []
            news_pq = SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet"
            if news_pq.exists():
                sndf = pd.read_parquet(news_pq)
                news_frames.append(
                    pd.DataFrame(
                        {
                            "published_date_str": sndf["published_date"].astype(str).str[:10],
                            "primary_ticker": sndf["primary_ticker"].fillna("").astype(str),
                            "tagged_tickers": sndf.get("tagged_tickers", pd.Series([[] for _ in range(len(sndf))])),
                            "title": sndf["title"].fillna("").astype(str),
                            "summary": sndf["summary"].fillna("").astype(str),
                            "content": sndf["content"].fillna("").astype(str),
                            "url": sndf["url"].fillna("").astype(str),
                            "source": sndf["source"].fillna("NEWS_1PCT").astype(str),
                        }
                    )
                )
            for b_pq in sorted(BRONZE_NEWS_ARTICLES_DIR.rglob("*.parquet")):
                bdf = pd.read_parquet(b_pq)
                if bdf.empty:
                    continue
                src_fallback = next((p.split("=", 1)[1] for p in b_pq.parts if p.startswith("source_name=")), "NEWS_1PCT")
                news_frames.append(
                    pd.DataFrame(
                        {
                            "published_date_str": bdf["published_at_utc"].astype(str).str[:10],
                            "primary_ticker": "",
                            "tagged_tickers": bdf["tagged_tickers"],
                            "title": bdf["title"].fillna("").astype(str),
                            "summary": bdf["summary_raw"].fillna("").astype(str),
                            "content": bdf["content_raw"].fillna("").astype(str),
                            "url": bdf["source_url"].fillna("").astype(str),
                            "source": (
                                bdf["source_name"].fillna(src_fallback).astype(str)
                                if "source_name" in bdf.columns
                                else pd.Series([src_fallback] * len(bdf))
                            ),
                        }
                    )
                )

            jobs_1pct: List[Dict[str, Any]] = []
            if news_frames:
                all_news = pd.concat(news_frames, ignore_index=True)
                all_news = all_news[all_news["url"] != ""].drop_duplicates(subset=["url"], keep="first")
                txt_low = (all_news["title"] + " " + all_news["summary"]).str.lower()
                mask_1pct = (
                    (all_news["published_date_str"] >= "2024-07-01")
                    & txt_low.str.contains(
                        r"1%\s*vốn|1%\s*cổ phần|trên 1%|từ 1%|dưới 1%|sở hữu từ 1%|nắm trên 1%|lộ diện.*ông chủ",
                        regex=True,
                    )
                    & txt_low.str.contains(r"cổ đông|vốn điều lệ|cổ phần|thoái vốn|ông chủ nhà băng", regex=True)
                )
                seen_jobs: Set[tuple[str, str]] = set(existing_news_pairs)
                for _, art in all_news[mask_1pct].iterrows():
                    u = str(art["url"])
                    raw_content = str(art.get("content") or art.get("summary") or "")
                    ticks_raw = art.get("tagged_tickers")
                    cand_syms: List[str] = []
                    pt = str(art.get("primary_ticker") or "").strip()
                    if pt in valid_banks:
                        cand_syms.append(pt)
                    if hasattr(ticks_raw, "__iter__") and not isinstance(ticks_raw, str):
                        for t in ticks_raw:
                            ts = str(t).strip()
                            if ts in valid_banks and ts not in cand_syms:
                                cand_syms.append(ts)
                    title_low = str(art.get("title") or "").lower()
                    is_multi_summary = "ngân hàng" in title_low or "nhà băng" in title_low or not cand_syms
                    full_text = raw_content
                    if len(full_text) < 500 and any(d in u.lower() for d in ("vietnambiz.vn", "vietstock.vn")):
                        fetched = fetch_article_full_text(u)
                        if len(fetched) > len(full_text):
                            full_text = fetched
                    if is_multi_summary:
                        body_low = (title_low + " " + full_text).lower()
                        for sym, aliases in BANK_ISSUER_ALIASES.items():
                            if sym in valid_banks and sym not in cand_syms and any(a in body_low for a in aliases):
                                cand_syms.append(sym)
                    for sym in cand_syms:
                        if (sym, u) in seen_jobs:
                            continue
                        seen_jobs.add((sym, u))
                        scoped_content = (
                            f"[PHẠM VI: Chỉ trích xuất cổ đông sở hữu của riêng ngân hàng {sym}. Bỏ qua số liệu của ngân hàng khác.]\n\n{full_text}"
                            if len(cand_syms) > 1
                            else full_text
                        )
                        jobs_1pct.append(
                            {
                                "symbol": sym,
                                "published_date": str(art["published_date_str"])[:10],
                                "title": f"[{sym}] {art.get('title') or ''}" if len(cand_syms) > 1 else str(art.get("title") or ""),
                                "content": scoped_content,
                                "source_url": u,
                                "source_name": str(art.get("source") or "NEWS_1PCT"),
                            }
                        )

            if jobs_1pct:
                print(f"       Parsing {len(jobs_1pct)} missing (bank, article) >=1% disclosures via Gemini ({workers} workers)...", flush=True)
                pools_1pct = GeminiKeyPool.create_split_pools(num_workers=max(1, min(workers, len(jobs_1pct))))

                def _parse_art(idx_job):
                    idx, job = idx_job
                    local_ext = Shareholder1PctExtractor(key_pool=pools_1pct[idx % len(pools_1pct)])
                    return local_ext.extract_from_text_with_gemini(
                        symbol=job["symbol"],
                        published_date=job["published_date"],
                        title=job["title"],
                        content=job["content"],
                        source_url=job["source_url"],
                        source_name=job["source_name"],
                    )

                with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs_1pct)))) as ex_1p:
                    for res_list in ex_1p.map(_parse_art, list(enumerate(jobs_1pct))):
                        s1_rows.extend(res_list)
            else:
                print("       All >=1% bank news articles already materialized cleanly.", flush=True)

        df_1pct = s1_ext.build_merged_table(s1_rows)
        for out_pq in (BRONZE_SHAREHOLDERS_1PCT_PARQUET, SILVER_SHAREHOLDERS_1PCT_PARQUET, GOLD_OWNERSHIP_1PCT_PARQUET):
            out_pq.parent.mkdir(parents=True, exist_ok=True)
            tmp = out_pq.with_suffix(".tmp.parquet")
            df_1pct.to_parquet(tmp, index=False, compression="zstd")
            tmp.replace(out_pq)
        print(f"       Saved >=1% disclosures -> {len(df_1pct)} rows across {df_1pct['symbol'].nunique() if not df_1pct.empty else 0} banks.")

    # Step B: BCQT Appendix Extraction across all 523 files with Checkpoint
    done_map = _load_checkpoint(CHECKPOINT_JSONL)
    pending_rows = [] if only_1pct else [row for _, row in gov_df.iterrows() if row["file_id"] not in done_map]
    # Prioritize recent years first and lighter PDFs within each year for rapid multi-bank coverage
    import pymupdf
    def _page_sort_key(r: pd.Series) -> tuple[int, int]:
        try:
            pgs = pymupdf.open(str(r.get("file_path") or "")).page_count
        except Exception:
            pgs = 999
        return (-int(r.get("fiscal_year") or 0), pgs)

    pending_rows.sort(key=_page_sort_key)
    if limit > 0:
        pending_rows = pending_rows[:limit]
    print(f"  [3/4] BCQT Checkpoint: {len(done_map)} already completed, {len(pending_rows)} pending.", flush=True)

    if pending_rows:
        shared_pool = GeminiKeyPool()
        key_lock = threading.Lock()
        pair_cooldowns: Dict[tuple[str, str], float] = {}
        dispatch_state: Dict[str, Any] = {"cursor": 0, "last_ts": 0.0}
        slice_cache_map = _load_slice_cache(SLICE_CACHE_JSONL, set(done_map.keys()))
        slice_cache_lock = threading.Lock()
        if slice_cache_map:
            print(f"       Loaded {len(slice_cache_map)} cached PDF slices from previous partial runs.", flush=True)
        lock = threading.Lock()
        processed_cnt = 0

        def _worker_job(worker_idx: int, chunk_rows: List[pd.Series]) -> None:
            nonlocal processed_cnt
            ext = GovernanceAppendixExtractor(
                key_pool=shared_pool,
                key_lock=key_lock,
                slice_workers=slice_workers,
                pair_cooldowns=pair_cooldowns,
                dispatch_state=dispatch_state,
                slice_cache_path=SLICE_CACHE_JSONL,
                slice_cache_map=slice_cache_map,
                slice_cache_lock=slice_cache_lock,
            )
            for row in chunk_rows:
                fid = str(row["file_id"])
                sym = str(row["symbol"])
                yr = int(row["fiscal_year"] or 0)
                fpath = str(row["file_path"] or "")
                fname = str(row["file_name"] or "")
                try:
                    res = ext.extract_single_pdf(fid, sym, yr, fpath, fname)
                except Exception as exc:
                    res = {"file_id": fid, "symbol": sym, "status": "ERROR", "reason": str(exc)[:300]}

                with lock:
                    if res.get("status") in ("SUCCESS", "QUARANTINE"):
                        with open(CHECKPOINT_JSONL, "a", encoding="utf-8") as cf:
                            cf.write(json.dumps(res, ensure_ascii=False) + "\n")
                            cf.flush()
                        done_map[fid] = res
                    processed_cnt += 1
                    print(
                        f"       Progress: {processed_cnt}/{len(pending_rows)} "
                        f"({sym} {yr} -> {res.get('status')} [{res.get('reason', 'ok')}]: ins={len(res.get('insiders', []))}, rel={len(res.get('related_parties', []))})",
                        flush=True,
                    )
                    if processed_cnt % 10 == 0:
                        ci, cr, ct, _ = _materialize_silver_parquets(done_map)
                        print(f"       [Auto-Save @ {processed_cnt}] insiders={ci:,}, related={cr:,}, tx={ct:,}", flush=True)

        buckets: List[List[pd.Series]] = [[] for _ in range(max(1, workers))]
        for idx, r in enumerate(pending_rows):
            buckets[idx % max(1, workers)].append(r)

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = [ex.submit(_worker_job, i, b) for i, b in enumerate(buckets) if b]
            for f in futs:
                f.result()

    # Step C: Materialize Silver Parquets & Quarantine updates + DuckDB views
    c_ins, c_rel, c_tx, quarantine_rows = _materialize_silver_parquets(done_map)

    # Append quarantine records idempotently
    if quarantine_rows and QUARANTINE_FILINGS_PARQUET.exists():
        df_q_old = pd.read_parquet(QUARANTINE_FILINGS_PARQUET)
        df_q_new = pd.concat([df_q_old, pd.DataFrame(quarantine_rows)], ignore_index=True).drop_duplicates(
            subset=["file_id"], keep="last"
        )
        tmp_q = QUARANTINE_FILINGS_PARQUET.with_suffix(".tmp.parquet")
        df_q_new.to_parquet(tmp_q, index=False, compression="zstd")
        tmp_q.replace(QUARANTINE_FILINGS_PARQUET)

    # Register DuckDB tables/views safely matching existing object type
    con = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=False)
    try:
        for schema in ("silver", "gold", "quarantine"):
            con.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")
        existing_tables = {
            (r[0], r[1])
            for r in con.execute(
                "SELECT table_schema, table_name FROM information_schema.tables WHERE table_type = 'BASE TABLE'"
            ).fetchall()
        }
        for sch, tbl, pq_path in [
            ("silver", "governance_insiders", SILVER_GOVERNANCE_INSIDERS_PARQUET),
            ("silver", "governance_related_parties", SILVER_GOVERNANCE_RELATED_PARQUET),
            ("silver", "governance_transactions", SILVER_GOVERNANCE_TX_PARQUET),
            ("silver", "shareholders_1pct", SILVER_SHAREHOLDERS_1PCT_PARQUET),
            ("gold", "ownership_1pct_disclosures", GOLD_OWNERSHIP_1PCT_PARQUET),
            ("gold", "leadership_directory", GOLD_LEADERSHIP_DIRECTORY_PARQUET),
            ("quarantine", "ir_filings", QUARANTINE_FILINGS_PARQUET),
        ]:
            if not pq_path.exists():
                continue
            p_str = str(pq_path).replace("\\", "/")
            if (sch, tbl) in existing_tables:
                con.execute(f"CREATE OR REPLACE TABLE {sch}.{tbl} AS SELECT * FROM read_parquet('{p_str}');")
            else:
                con.execute(f"CREATE OR REPLACE VIEW {sch}.{tbl} AS SELECT * FROM read_parquet('{p_str}');")
    finally:
        con.close()

    print(
        f"  [4/4] Materialized Silver/Gold: insiders={c_ins:,}, related={c_rel:,}, "
        f"transactions={c_tx:,}, quarantine={len(quarantine_rows)}, 1pct={len(df_1pct):,}."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--slice-workers", type=int, default=1)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--skip-1pct-news", action="store_true")
    parser.add_argument("--only-1pct", action="store_true")
    args = parser.parse_args()
    run_extraction(
        workers=args.workers,
        limit=args.limit,
        skip_1pct_news=args.skip_1pct_news,
        slice_workers=args.slice_workers,
        only_1pct=args.only_1pct,
    )
