"""Shared Gold news curation and quarantine anti-leakage engine.

Delegates noise filtering and 6-topic MDM classification to `news_rules.py`.
"""
from __future__ import annotations

import duckdb

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    GOLD_FACTS_DIR,
    SILVER_NEWS_CURATED_DIR,
    SILVER_QUARANTINE_DIR,
    SQLITE_OPERATIONAL_PATH,
)
from src.layer2_silver_curation.news_nlp.news_rules import (
    classify_news_dataframe,
    normalize_news_url,
    sanitize_news_image_url_value,
    sql_resolved_news_url,
    sql_sanitized_image_url,
)

SILVER_MENTIONS_PQ = SILVER_NEWS_CURATED_DIR / "silver_news_ticker_mentions.parquet"
SILVER_ENRICHED_PQ = SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet"
QUARANTINE_NEWS_PQ = SILVER_QUARANTINE_DIR / "quarantine_news_articles.parquet"
GOLD_NEWS_PQ = GOLD_FACTS_DIR / "gold_fact_news_signals.parquet"


def run_news_curation(sync_duckdb: bool = True) -> dict[str, int]:
    """Curate news signals from Silver Parquet into Gold Fact & Quarantine with anti-join purge."""
    print("[*] Starting News Signals Curation Pipeline (unified news_rules)...")
    con = duckdb.connect()
    q_cnt = 0
    gold_cnt = 0

    prep_sql = f"""
    CREATE OR REPLACE TEMP TABLE raw_unified_news AS
    WITH mentions_tagged AS (
        SELECT
            article_id,
            ticker,
            COUNT(DISTINCT ticker) OVER (PARTITION BY article_id) AS ticker_cnt,
            STRING_AGG(DISTINCT ticker, ',') OVER (PARTITION BY article_id) AS all_tickers,
            TRIM(regexp_replace(title, '^(TRỰC TIẾP|TIN NÓNG|VIDEO|ẢNH|PHOTO|INFOGRAPHIC)[:\\s-]*', '')) AS clean_title,
            TRIM(regexp_replace(COALESCE(summary, ''), '^(TRỰC TIẾP|TIN NÓNG|VIDEO|ẢNH|PHOTO|INFOGRAPHIC)[:\\s-]*', '')) AS clean_summary,
            source,
            url,
            image_url,
            published_at,
            published_date,
            sentiment_score,
            sentiment_label,
            sentiment_confidence,
            signal_tier,
            signal_weight
        FROM read_parquet('{SILVER_MENTIONS_PQ.as_posix()}')
    ),
    mentions_resolved AS (
        SELECT
            article_id,
            CASE
                WHEN ticker_cnt >= 3
                  OR regexp_matches(lower(clean_title), '(top\\s*\\d+\\s*ngân hàng|2[78]\\s*ngân hàng|các\\s*ngân hàng|toàn\\s*ngành\\s*ngân hàng|hệ thống\\s*ngân hàng|nhóm\\s*ngân hàng|big\\s*4)')
                THEN 'SECTOR'
                ELSE ticker
            END AS symbol,
            all_tickers AS inferred_tickers,
            clean_title AS title,
            clean_summary AS summary,
            source,
            COALESCE(NULLIF(TRIM(CAST(source AS VARCHAR)), ''), '') AS source_domain,
            url,
            image_url,
            published_at,
            published_date,
            sentiment_score,
            sentiment_label,
            sentiment_confidence,
            CASE
                WHEN ticker_cnt >= 3
                  OR regexp_matches(lower(clean_title), '(top\\s*\\d+\\s*ngân hàng|2[78]\\s*ngân hàng|các\\s*ngân hàng|toàn\\s*ngành\\s*ngân hàng|hệ thống\\s*ngân hàng|nhóm\\s*ngân hàng|big\\s*4)')
                THEN 'TIER_3_MACRO'
                ELSE signal_tier
            END AS signal_tier,
            signal_weight AS salience_score,
            1 AS is_quant_relevant,
            'FINANCIAL_NEWS' AS stream_type,
            signal_weight
        FROM mentions_tagged
    ),
    mentions AS (
        SELECT * EXCLUDE (signal_weight)
        FROM mentions_resolved
        QUALIFY ROW_NUMBER() OVER (PARTITION BY article_id, symbol ORDER BY signal_weight DESC) = 1
    ),
    macro_unassigned AS (
        SELECT
            ne.article_id,
            'SECTOR' AS symbol,
            'SECTOR' AS inferred_tickers,
            TRIM(regexp_replace(ne.title, '^(TRỰC TIẾP|TIN NÓNG|VIDEO|ẢNH|PHOTO|INFOGRAPHIC)[:\\s-]*', '')) AS title,
            TRIM(regexp_replace(COALESCE(ne.summary, ''), '^(TRỰC TIẾP|TIN NÓNG|VIDEO|ẢNH|PHOTO|INFOGRAPHIC)[:\\s-]*', '')) AS summary,
            ne.source,
            ne.source_domain,
            ne.url,
            ne.image_url,
            ne.published_at,
            ne.published_date,
            ne.sentiment_score,
            ne.sentiment_label,
            ne.sentiment_confidence,
            'TIER_3_MACRO' AS signal_tier,
            ne.salience_score,
            ne.is_quant_relevant,
            ne.stream_type
        FROM read_parquet('{SILVER_ENRICHED_PQ.as_posix()}') ne
        LEFT JOIN read_parquet('{SILVER_MENTIONS_PQ.as_posix()}') tm
          ON ne.article_id = tm.article_id
        WHERE tm.article_id IS NULL
          AND (
            lower(ne.title || ' ' || COALESCE(ne.summary, '')) LIKE '%ngân hàng nhà nước%'
            OR lower(ne.title || ' ' || COALESCE(ne.summary, '')) LIKE '%nhnn%'
            OR lower(ne.title || ' ' || COALESCE(ne.summary, '')) LIKE '%lãi suất điều hành%'
            OR lower(ne.title || ' ' || COALESCE(ne.summary, '')) LIKE '%tín phiếu%'
            OR lower(ne.title || ' ' || COALESCE(ne.summary, '')) LIKE '%room tín dụng%'
            OR lower(ne.title || ' ' || COALESCE(ne.summary, '')) LIKE '%lãi suất liên ngân hàng%'
            OR lower(ne.title || ' ' || COALESCE(ne.summary, '')) LIKE '%thanh khoản hệ thống%'
          )
    )
    SELECT * FROM mentions
    UNION ALL
    SELECT * FROM macro_unassigned
    """
    con.execute(prep_sql)

    try:
        candidates_df = con.execute("SELECT * FROM raw_unified_news").fetchdf()
        if "url" in candidates_df.columns:
            candidates_df["url"] = candidates_df["url"].fillna("").astype(str).map(normalize_news_url)
        if "image_url" in candidates_df.columns:
            candidates_df["image_url"] = candidates_df["image_url"].map(
                lambda v: sanitize_news_image_url_value(v if isinstance(v, str) else None)
            )
        classified_df = classify_news_dataframe(candidates_df)
        classified_df["is_noise"] = classified_df["noise_reason"].notna().astype(int)
        classified_df["banking_topic_code"] = classified_df["topic_code"]
        classified_df["quarantine_reason_rule"] = classified_df["noise_reason"].fillna("NOISE_FILTER_RULE_VIOLATION")

        # Enforce news_articles.yaml Circuit Breaker on FULL candidate rows BEFORE purging Silver/Gold
        from src.layer2_silver_curation.contracts.batch_guard import guard_batch_before_write

        cb_res = guard_batch_before_write(
            "news_articles",
            classified_df,
            dlq_root=QUARANTINE_NEWS_PQ.parent / "dlq_v2",
            batch_id="news_gold_curator",
            enqueue_invalid=True,
        )
        if cb_res.blocked:
            msgs = "; ".join(v.message for v in cb_res.violations if v.severity == "BLOCK")
            raise RuntimeError(f"News Data Contract Circuit Breaker tripped before Silver/Gold write: {msgs}")
        if not cb_res.invalid_df.empty:
            classified_df = classified_df.iloc[list(cb_res.valid_positions)].reset_index(drop=True)
            if "image_url" in cb_res.valid_df.columns and "image_url" in classified_df.columns:
                classified_df["image_url"] = cb_res.valid_df["image_url"].tolist()

        con.register("categorized_news_df", classified_df)
        con.execute("CREATE OR REPLACE TEMP TABLE categorized_news AS SELECT * FROM categorized_news_df")
        print(f"[+] Classified {len(classified_df):,} candidate rows using unified news_rules.py")

        esc_sqlite = str(SQLITE_OPERATIONAL_PATH).replace("\\", "/").replace("'", "''")
        has_sqlite = SQLITE_OPERATIONAL_PATH.exists()
        if has_sqlite:
            con.execute("INSTALL sqlite; LOAD sqlite;")
            con.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE, READ_ONLY);")

        sqlite_union = ""
        if has_sqlite:
            resolved_url_expr = sql_resolved_news_url()
            sanitized_img_expr = sql_sanitized_image_url("image_url")
            sqlite_union = f"""
                UNION ALL
                SELECT
                    CAST(_id AS VARCHAR) AS article_id,
                    COALESCE(NULLIF(TRIM(CAST(primary_ticker AS VARCHAR)), ''), 'SECTOR') AS symbol,
                    CAST(published_at AS VARCHAR) AS published_at,
                    CAST(title AS VARCHAR) AS title,
                    CAST(summary AS VARCHAR) AS summary,
                    CAST({resolved_url_expr} AS VARCHAR) AS url,
                    CAST(COALESCE(NULLIF(TRIM(CAST(source_domain AS VARCHAR)), ''), NULLIF(TRIM(CAST(source AS VARCHAR)), '')) AS VARCHAR) AS source,
                    CAST({sanitized_img_expr} AS VARCHAR) AS image_url,
                    COALESCE(TRY_CAST(salience_score AS DOUBLE), 0.0) AS salience_score,
                    'MISSING_SOURCE_URL' AS quarantine_reason,
                    CAST(CURRENT_TIMESTAMP AS VARCHAR) AS quarantined_at
                FROM sqlite_db.news
                WHERE _id IS NOT NULL
                  AND (
                    ({resolved_url_expr}) IS NULL
                    OR NOT (
                        LOWER(TRIM(CAST(({resolved_url_expr}) AS VARCHAR))) LIKE 'http://%'
                        OR LOWER(TRIM(CAST(({resolved_url_expr}) AS VARCHAR))) LIKE 'https://%'
                    )
                  )
                UNION ALL
                SELECT
                    CAST(article_id AS VARCHAR) AS article_id,
                    CAST(symbol AS VARCHAR) AS symbol,
                    CAST(published_at AS VARCHAR) AS published_at,
                    CAST(title AS VARCHAR) AS title,
                    CAST(summary AS VARCHAR) AS summary,
                    CAST(url AS VARCHAR) AS url,
                    CAST(source AS VARCHAR) AS source,
                    CAST({sanitized_img_expr} AS VARCHAR) AS image_url,
                    COALESCE(TRY_CAST(salience_score AS DOUBLE), 0.0) AS salience_score,
                    COALESCE(CAST(quarantine_reason AS VARCHAR), 'NOISE_FILTER_RULE_VIOLATION') AS quarantine_reason,
                    CAST(quarantined_at AS VARCHAR) AS quarantined_at
                FROM sqlite_db.silver_quarantine_news
            """

        existing_q_union = ""
        if QUARANTINE_NEWS_PQ.exists():
            con.execute(
                f"CREATE OR REPLACE TEMP TABLE existing_quarantine_prev AS "
                f"SELECT * FROM read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}')"
            )
            existing_q_union = """
                UNION ALL
                SELECT
                    CAST(eq.article_id AS VARCHAR) AS article_id,
                    CAST(eq.symbol AS VARCHAR) AS symbol,
                    CAST(eq.published_at AS VARCHAR) AS published_at,
                    CAST(eq.title AS VARCHAR) AS title,
                    CAST(eq.summary AS VARCHAR) AS summary,
                    CAST(eq.url AS VARCHAR) AS url,
                    CAST(eq.source AS VARCHAR) AS source,
                    CAST(eq.image_url AS VARCHAR) AS image_url,
                    COALESCE(TRY_CAST(eq.salience_score AS DOUBLE), 0.0) AS salience_score,
                    COALESCE(CAST(eq.quarantine_reason AS VARCHAR), 'NOISE_FILTER_RULE_VIOLATION') AS quarantine_reason,
                    CAST(eq.quarantined_at AS VARCHAR) AS quarantined_at
                FROM existing_quarantine_prev eq
                LEFT JOIN categorized_news c_ok
                  ON CAST(eq.article_id AS VARCHAR) = CAST(c_ok.article_id AS VARCHAR)
                 AND c_ok.is_noise = 0
                WHERE eq.article_id IS NOT NULL
                  AND c_ok.article_id IS NULL
                  AND COALESCE(CAST(eq.quarantine_reason AS VARCHAR), '') != 'MISSING_SOURCE_URL'
            """

        quarantine_export_sql = f"""
        COPY (
            WITH combined_q AS (
                SELECT
                    CAST(article_id AS VARCHAR) AS article_id,
                    CAST(symbol AS VARCHAR) AS symbol,
                    CAST(published_at AS VARCHAR) AS published_at,
                    CAST(title AS VARCHAR) AS title,
                    CAST(summary AS VARCHAR) AS summary,
                    CAST(url AS VARCHAR) AS url,
                    CAST(COALESCE(NULLIF(TRIM(CAST(source_domain AS VARCHAR)), ''), NULLIF(TRIM(CAST(source AS VARCHAR)), '')) AS VARCHAR) AS source,
                    CAST(image_url AS VARCHAR) AS image_url,
                    COALESCE(TRY_CAST(salience_score AS DOUBLE), 0.0) AS salience_score,
                    CAST(quarantine_reason_rule AS VARCHAR) AS quarantine_reason,
                    CAST(CURRENT_TIMESTAMP AS VARCHAR) AS quarantined_at
                FROM categorized_news
                WHERE is_noise = 1
                {sqlite_union}
                {existing_q_union}
            )
            SELECT
                article_id, symbol, published_at, title, summary, url, source, image_url, salience_score, quarantine_reason, quarantined_at
            FROM combined_q
            QUALIFY ROW_NUMBER() OVER (PARTITION BY article_id ORDER BY TRY_CAST(quarantined_at AS TIMESTAMP) DESC NULLS LAST) = 1
        ) TO '{QUARANTINE_NEWS_PQ.as_posix()}' (FORMAT 'PARQUET', COMPRESSION 'ZSTD')
        """
        con.execute(quarantine_export_sql)
        q_cnt = con.execute(f"SELECT count(*) FROM read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}')").fetchone()[0]
        print(f"[+] Quarantined noise articles: {q_cnt} rows saved to {QUARANTINE_NEWS_PQ.name}")

        for pq_path in (SILVER_ENRICHED_PQ, SILVER_MENTIONS_PQ):
            tmp_pq = pq_path.with_suffix(".clean.parquet")
            con.execute(
                f"""
                COPY (
                    SELECT s.*
                    FROM read_parquet('{pq_path.as_posix()}') s
                    LEFT JOIN read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}') q
                      ON CAST(s.article_id AS VARCHAR) = COALESCE(TRY_CAST(q.article_id AS VARCHAR), '')
                    WHERE q.article_id IS NULL
                ) TO '{tmp_pq.as_posix()}' (FORMAT 'PARQUET', COMPRESSION 'ZSTD')
                """
            )
            tmp_pq.replace(pq_path)

        gold_export_sql = f"""
        COPY (
            WITH deduped AS (
                SELECT
                    c.article_id,
                    c.symbol,
                    c.inferred_tickers,
                    c.banking_topic_code,
                    c.title,
                    COALESCE(
                        TRY_CAST(c.published_at AS TIMESTAMP),
                        TRY_CAST(c.published_date AS TIMESTAMP)
                    ) AS published_time,
                    TRY_CAST(c.published_date AS DATE) AS date_id,
                    c.summary,
                    c.summary AS content,
                    c.url,
                    COALESCE(NULLIF(TRIM(CAST(c.source_domain AS VARCHAR)), ''), NULLIF(TRIM(CAST(c.source AS VARCHAR)), '')) AS source_domain,
                    c.image_url,
                    c.stream_type,
                    c.salience_score,
                    c.is_quant_relevant,
                    c.sentiment_score,
                    c.sentiment_label,
                    c.sentiment_confidence,
                    ROW_NUMBER() OVER(PARTITION BY c.article_id, c.symbol ORDER BY c.salience_score DESC) AS rn
                FROM categorized_news c
                LEFT JOIN read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}') q
                  ON CAST(c.article_id AS VARCHAR) = CAST(q.article_id AS VARCHAR)
                WHERE c.is_noise = 0
                  AND q.article_id IS NULL
                  AND c.symbol IS NOT NULL AND c.symbol != ''
                  AND c.url IS NOT NULL
                  AND (
                    LOWER(TRIM(CAST(c.url AS VARCHAR))) LIKE 'http://%'
                    OR LOWER(TRIM(CAST(c.url AS VARCHAR))) LIKE 'https://%'
                  )
            )
            SELECT
                article_id, symbol, inferred_tickers, banking_topic_code, title,
                published_time, date_id, summary, content, url, source_domain,
                image_url, stream_type, salience_score, is_quant_relevant,
                sentiment_score, sentiment_label, sentiment_confidence
            FROM deduped
            WHERE rn = 1
            ORDER BY published_time DESC
        ) TO '{GOLD_NEWS_PQ.as_posix()}' (FORMAT 'PARQUET', COMPRESSION 'ZSTD')
        """
        con.execute(gold_export_sql)
        gold_cnt = con.execute(f"SELECT count(*) FROM read_parquet('{GOLD_NEWS_PQ.as_posix()}')").fetchone()[0]
        print(f"[+] Materialized Clean Gold Fact News Signals: {gold_cnt} rows saved to {GOLD_NEWS_PQ.name}")
    finally:
        con.close()

    if sync_duckdb:
        try:
            dconn = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH))
            try:
                for schema_name, obj_name, pq_path in (
                    ("quarantine", "news_articles", QUARANTINE_NEWS_PQ),
                    ("silver", "news_articles_enriched", SILVER_ENRICHED_PQ),
                    ("silver", "news_ticker_mentions", SILVER_MENTIONS_PQ),
                    ("gold", "fact_news_signals", GOLD_NEWS_PQ),
                ):
                    for drop_stmt in (
                        f"DROP VIEW IF EXISTS {schema_name}.{obj_name};",
                        f"DROP TABLE IF EXISTS {schema_name}.{obj_name};",
                    ):
                        try:
                            dconn.execute(drop_stmt)
                        except Exception:
                            pass
                    dconn.execute(
                        f"CREATE OR REPLACE VIEW {schema_name}.{obj_name} AS SELECT * FROM read_parquet('{pq_path.as_posix()}');"
                    )
                print("[+] Synchronized quarantine.news_articles and gold.fact_news_signals views in DuckDB catalog.")
            finally:
                dconn.close()
        except Exception as exc:
            print(f"[!] Warning: Could not sync news tables into DuckDB catalog ({exc})")

    return {
        "gold.fact_news_signals": int(gold_cnt),
        "quarantine.news_articles": int(q_cnt),
    }
