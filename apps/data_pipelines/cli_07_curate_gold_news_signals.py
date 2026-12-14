"""CLI 07: Curate and Segregate News Signals for Gold Analytical Layer.

Hợp đồng kỹ thuật (SPEC-META-006 & ARCH_01):
1. Khử ô nhiễm (Purge Noise): Cách ly tin giá vàng, tội phạm/lừa đảo dân sự, khuyến mại tiếp thị, myshop, hộ kinh doanh, hàng hóa sang `quarantine_news_articles.parquet`.
2. Phân định thực thể (Entity Segregation):
   - Tin gắn với ngân hàng cụ thể: symbol = 'VCB', 'ACB', ... (27 mã ngân hàng)
   - Tin vĩ mô / chính sách tiền tệ NHNN / thanh khoản hệ thống: symbol = 'SECTOR'
   - 100% dòng trong gold_fact_news_signals có symbol hợp lệ, ZERO dòng symbol rỗng.
3. Phân loại chủ đề chuẩn theo MDM Taxonomy (mdm_banking_news_topics.parquet):
   - Phân loại đa nhãn sang 6 chủ đề nghiệp vụ ngân hàng chuẩn:
     1. ASSET_QUALITY_NPL
     2. SBV_MONETARY_POLICY
     3. EARNINGS_CAPITAL_DIVIDEND
     4. GOVERNANCE_EXECUTIVE_LEGAL
     5. DIGITAL_RETAIL_ECOSYSTEM
     6. CREDIT_DEPOSIT_RATES
"""

import sys
import os
from pathlib import Path
import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config.paths import (
    DUCKDB_LAKEHOUSE_PATH,
    SILVER_NEWS_CURATED_DIR,
    SILVER_QUARANTINE_DIR,
    GOLD_FACTS_DIR,
    MDM_TAXONOMY_DIR,
    SQLITE_OPERATIONAL_PATH,
)

SILVER_MENTIONS_PQ = SILVER_NEWS_CURATED_DIR / "silver_news_ticker_mentions.parquet"
SILVER_ENRICHED_PQ = SILVER_NEWS_CURATED_DIR / "silver_news_articles_enriched.parquet"
QUARANTINE_NEWS_PQ = SILVER_QUARANTINE_DIR / "quarantine_news_articles.parquet"
GOLD_NEWS_PQ = GOLD_FACTS_DIR / "gold_fact_news_signals.parquet"
MDM_TOPICS_PQ = MDM_TAXONOMY_DIR / "mdm_banking_news_topics.parquet"


def run_news_curation(sync_duckdb: bool = True) -> dict[str, int]:
    print(f"[*] Starting News Signals Curation Pipeline (CLI 07)...")
    con = duckdb.connect()
    q_cnt = 0
    gold_cnt = 0

    # 1. Định nghĩa phân loại chủ đề (Topic Classification Logic) theo từ khóa MDM
    topic_classification_sql = """
    CASE
        -- 1. NỢ XẤU & TRÍCH LẬP DỰ PHÒNG (ASSET_QUALITY_NPL)
        WHEN lower(full_text) LIKE '%nợ xấu%' 
          OR lower(full_text) LIKE '%npl%' 
          OR lower(full_text) LIKE '%nợ nhóm 3%' 
          OR lower(full_text) LIKE '%nợ nhóm 4%' 
          OR lower(full_text) LIKE '%nợ nhóm 5%' 
          OR lower(full_text) LIKE '%trích lập dự phòng%' 
          OR lower(full_text) LIKE '%bao phủ nợ xấu%' 
          OR lower(full_text) LIKE '%llr%' 
          OR lower(full_text) LIKE '%tài sản đảm bảo%' 
          OR lower(full_text) LIKE '%thu giữ nợ%' 
          OR lower(full_text) LIKE '%đấu giá khoản nợ%' 
          OR lower(full_text) LIKE '%vamc%'
          OR lower(full_text) LIKE '%thông tư 02%'
        THEN 'ASSET_QUALITY_NPL'

        -- 2. VĨ MÔ & ĐIỀU HÀNH CHÍNH SÁCH TIỀN TỆ NHNN (SBV_MONETARY_POLICY)
        WHEN lower(full_text) LIKE '%ngân hàng nhà nước%' 
          OR lower(full_text) LIKE '%nhnn%' 
          OR lower(full_text) LIKE '%lãi suất điều hành%' 
          OR lower(full_text) LIKE '%tín phiếu%' 
          OR lower(full_text) LIKE '%omo%' 
          OR lower(full_text) LIKE '%tỷ giá trung tâm%' 
          OR lower(full_text) LIKE '%room tín dụng%' 
          OR lower(full_text) LIKE '%dự trữ bắt buộc%' 
          OR lower(full_text) LIKE '%lãi suất liên ngân hàng%' 
          OR lower(full_text) LIKE '%bơm thanh khoản%' 
          OR lower(full_text) LIKE '%hút ròng%'
          OR lower(full_text) LIKE '%thông tư nhnn%'
        THEN 'SBV_MONETARY_POLICY'

        -- 3. KQKD, TĂNG VỐN & CỔ TỨC (EARNINGS_CAPITAL_DIVIDEND)
        WHEN lower(full_text) LIKE '%lợi nhuận trước thuế%' 
          OR lower(full_text) LIKE '%lợi nhuận sau thuế%' 
          OR lower(full_text) LIKE '%kết quả kinh doanh%' 
          OR lower(full_text) LIKE '%kqkd%' 
          OR lower(full_text) LIKE '%báo cáo tài chính%' 
          OR lower(full_text) LIKE '%cổ tức%' 
          OR lower(full_text) LIKE '%tăng vốn điều lệ%' 
          OR lower(full_text) LIKE '%phát hành riêng lẻ%' 
          OR lower(full_text) LIKE '%cổ phiếu thưởng%' 
          OR lower(full_text) LIKE '%hệ số an toàn vốn%' 
          OR lower(full_text) LIKE '%bán vốn%' 
          OR lower(full_text) LIKE '%thoái vốn%'
        THEN 'EARNINGS_CAPITAL_DIVIDEND'

        -- 4. QUẢN TRỊ THƯỢNG TẦNG, ĐHĐCĐ & PHÁP LÝ (GOVERNANCE_EXECUTIVE_LEGAL)
        WHEN lower(full_text) LIKE '%đại hội đồng cổ đông%' 
          OR lower(full_text) LIKE '%đhđcđ%' 
          OR lower(full_text) LIKE '%hội đồng quản trị%' 
          OR lower(full_text) LIKE '%hđqt%' 
          OR lower(full_text) LIKE '%chủ tịch hđqt%' 
          OR lower(full_text) LIKE '%tổng giám đốc%' 
          OR lower(full_text) LIKE '%bổ nhiệm%' 
          OR lower(full_text) LIKE '%miễn nhiệm%' 
          OR lower(full_text) LIKE '%thanh tra%' 
          OR lower(full_text) LIKE '%sai phạm%' 
          OR lower(full_text) LIKE '%khởi tố%' 
          OR lower(full_text) LIKE '%vạn thịnh phát%' 
          OR lower(full_text) LIKE '%scb%'
        THEN 'GOVERNANCE_EXECUTIVE_LEGAL'

        -- 5. NGÂN HÀNG SỐ, CHUYỂN ĐỔI SỐ & BANCASSURANCE (DIGITAL_RETAIL_ECOSYSTEM)
        WHEN lower(full_text) LIKE '%ngân hàng số%' 
          OR lower(full_text) LIKE '%chuyển đổi số%' 
          OR lower(full_text) LIKE '%ekyc%' 
          OR lower(full_text) LIKE '%sinh trắc học%' 
          OR lower(full_text) LIKE '%khuôn mặt%' 
          OR lower(full_text) LIKE '%bancassurance%' 
          OR lower(full_text) LIKE '%bảo hiểm%' 
          OR lower(full_text) LIKE '%app ngân hàng%' 
          OR lower(full_text) LIKE '%qr pay%' 
          OR lower(full_text) LIKE '%thanh toán không tiền mặt%'
        THEN 'DIGITAL_RETAIL_ECOSYSTEM'

        -- 6. TĂNG TRƯỞNG TÍN DỤNG, TIỀN GỬI & LÃI SUẤT (CREDIT_DEPOSIT_RATES)
        WHEN lower(full_text) LIKE '%lãi suất tiết kiệm%' 
          OR lower(full_text) LIKE '%lãi suất huy động%' 
          OR lower(full_text) LIKE '%lãi suất cho vay%' 
          OR lower(full_text) LIKE '%tiền gửi%' 
          OR lower(full_text) LIKE '%huy động vốn%' 
          OR lower(full_text) LIKE '%cho vay khách hàng%' 
          OR lower(full_text) LIKE '%dư nợ tín dụng%' 
          OR lower(full_text) LIKE '%casa%' 
          OR lower(full_text) LIKE '%nim%' 
          OR lower(full_text) LIKE '%biên lãi ròng%' 
          OR lower(full_text) LIKE '%gói tín dụng%'
        THEN 'CREDIT_DEPOSIT_RATES'

        -- Fallback: Nếu không match cụ thể, ưu tiên vĩ mô nếu là SECTOR, ngược lại là tín dụng
        ELSE CASE WHEN symbol = 'SECTOR' THEN 'SBV_MONETARY_POLICY' ELSE 'CREDIT_DEPOSIT_RATES' END
    END
    """

    # 2. Định nghĩa nhận diện Rác thông tin (Noise Identification Logic)
    noise_condition_sql = """
    (
        -- Tin giá vàng & kim loại quý
        lower(full_text) LIKE '%giá vàng%' OR lower(full_text) LIKE '%vàng sjc%' OR lower(full_text) LIKE '%vàng miếng%' 
        OR lower(full_text) LIKE '%vàng nhẫn%' OR lower(full_text) LIKE '%vàng thế giới%' OR lower(full_text) LIKE '%doji%' 
        OR lower(full_text) LIKE '%bảo tín minh châu%' OR lower(full_text) LIKE '%thị trường vàng%'
    )
    OR (
        -- Tin án sự nhỏ lẻ, lừa đảo cá nhân, cây ATM (ngoại trừ đại án SCB/Vạn Thịnh Phát/Lãnh đạo)
        (
            lower(full_text) LIKE '%lừa đảo qua mạng%' OR lower(full_text) LIKE '%chiếm đoạt tài sản%' OR lower(full_text) LIKE '%cây atm%' 
            OR lower(full_text) LIKE '%chuyển khoản nhầm%' OR lower(full_text) LIKE '%rơi tiền%' OR lower(full_text) LIKE '%đánh bạc%'
            OR lower(full_text) LIKE '%nhặt được tiền%' OR lower(full_text) LIKE '%mạo danh công an%'
        )
        AND lower(full_text) NOT LIKE '%vạn thịnh phát%' AND lower(full_text) NOT LIKE '%scb%' 
        AND lower(full_text) NOT LIKE '%chủ tịch%' AND lower(full_text) NOT LIKE '%hđqt%' 
        AND lower(full_text) NOT LIKE '%tổng giám đốc%' AND lower(full_text) NOT LIKE '%nguyên chủ tịch%'
    )
    OR (
        -- Tin tiếp thị bán lẻ, quà tặng, giải chạy thể thao, MyShop, hộ kinh doanh
        lower(full_text) LIKE '%khuyến mại%' OR lower(full_text) LIKE '%khuyến mãi%' OR lower(full_text) LIKE '%mở thẻ tặng%' 
        OR lower(full_text) LIKE '%mở thẻ nhận%' OR lower(full_text) LIKE '%trúng thưởng%' OR lower(full_text) LIKE '%tri ân khách hàng%' 
        OR lower(full_text) LIKE '%giải chạy%' OR lower(full_text) LIKE '%marathon%' OR lower(full_text) LIKE '%lịch nghỉ tết%' 
        OR lower(full_text) LIKE '%thông báo nghỉ lễ%' OR lower(full_text) LIKE '%thay đổi địa điểm hoạt động%'
        OR lower(full_text) LIKE '%khai trương phòng giao dịch%' OR lower(full_text) LIKE '%khai trương chi nhánh%'
        OR lower(full_text) LIKE '%myshop%' OR lower(full_text) LIKE '%hộ kinh doanh%'
    )
    OR (
        -- Tin hàng hóa phi ngân hàng
        (
            lower(full_text) LIKE '%giá xăng%' OR lower(full_text) LIKE '%giá dầu%' OR lower(full_text) LIKE '%giá heo hơi%' 
            OR lower(full_text) LIKE '%giá cà phê%' OR lower(full_text) LIKE '%thị trường lúa gạo%'
        )
        AND lower(full_text) NOT LIKE '%ngân hàng%' AND lower(full_text) NOT LIKE '%tín dụng%'
    )
    """

    # 3. Gom nguồn bài viết:
    # Source A: Từ silver_news_ticker_mentions (đã có mã ngân hàng rõ ràng)
    # Source B: Từ silver_news_articles_enriched chưa có ticker, nhưng chứa từ khóa vĩ mô ngân hàng nhà nước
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
            source AS source_domain,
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
            lower(clean_title || ' ' || clean_summary) AS full_text,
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
            ne.stream_type,
            lower(ne.title || ' ' || COALESCE(ne.summary, '')) AS full_text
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
    print(f"[+] Loaded unified candidate news pool.")

    # 4. Phân tách Clean vs Quarantined
    filter_sql = f"""
    CREATE OR REPLACE TEMP TABLE categorized_news AS
    SELECT 
        article_id,
        symbol,
        inferred_tickers,
        title,
        summary,
        source_domain,
        url,
        image_url,
        published_at,
        published_date,
        sentiment_score,
        sentiment_label,
        sentiment_confidence,
        salience_score,
        is_quant_relevant,
        stream_type,
        full_text,
        CASE WHEN {noise_condition_sql} THEN 1 ELSE 0 END AS is_noise,
        {topic_classification_sql} AS banking_topic_code
    FROM raw_unified_news
    """
    con.execute(filter_sql)

    # 5. Xuất Quarantined News Articles (11-column schema aligned with cli_03)
    try:
        esc_sqlite = str(SQLITE_OPERATIONAL_PATH).replace("\\", "/")
        con.execute("INSTALL sqlite; LOAD sqlite;")
        con.execute(f"ATTACH '{esc_sqlite}' AS sqlite_db (TYPE SQLITE, READ_ONLY);")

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
                    CAST(source_domain AS VARCHAR) AS source,
                    CAST(image_url AS VARCHAR) AS image_url,
                    COALESCE(TRY_CAST(salience_score AS DOUBLE), 0.0) AS salience_score,
                    'NOISE_FILTER_RULE_VIOLATION' AS quarantine_reason,
                    CAST(CURRENT_TIMESTAMP AS VARCHAR) AS quarantined_at
                FROM categorized_news
                WHERE is_noise = 1
                UNION ALL
                SELECT
                    CAST(_id AS VARCHAR) AS article_id,
                    COALESCE(NULLIF(TRIM(CAST(primary_ticker AS VARCHAR)), ''), 'SECTOR') AS symbol,
                    CAST(published_at AS VARCHAR) AS published_at,
                    CAST(title AS VARCHAR) AS title,
                    CAST(summary AS VARCHAR) AS summary,
                    CAST(url AS VARCHAR) AS url,
                    CAST(COALESCE(source_domain, source) AS VARCHAR) AS source,
                    CAST(image_url AS VARCHAR) AS image_url,
                    COALESCE(TRY_CAST(salience_score AS DOUBLE), 0.0) AS salience_score,
                    'MISSING_SOURCE_URL' AS quarantine_reason,
                    CAST(CURRENT_TIMESTAMP AS VARCHAR) AS quarantined_at
                FROM sqlite_db.news
                WHERE _id IS NOT NULL
                  AND (url IS NULL OR LOWER(TRIM(CAST(url AS VARCHAR))) NOT LIKE 'http%')
                UNION ALL
                SELECT
                    CAST(article_id AS VARCHAR) AS article_id,
                    CAST(symbol AS VARCHAR) AS symbol,
                    CAST(published_at AS VARCHAR) AS published_at,
                    CAST(title AS VARCHAR) AS title,
                    CAST(summary AS VARCHAR) AS summary,
                    CAST(url AS VARCHAR) AS url,
                    CAST(source AS VARCHAR) AS source,
                    CAST(image_url AS VARCHAR) AS image_url,
                    COALESCE(TRY_CAST(salience_score AS DOUBLE), 0.0) AS salience_score,
                    COALESCE(CAST(quarantine_reason AS VARCHAR), 'NOISE_FILTER_RULE_VIOLATION') AS quarantine_reason,
                    CAST(quarantined_at AS VARCHAR) AS quarantined_at
                FROM sqlite_db.silver_quarantine_news
            )
            SELECT
                article_id, symbol, published_at, title, summary, url, source, image_url, salience_score, quarantine_reason, quarantined_at
            FROM combined_q
            QUALIFY ROW_NUMBER() OVER (PARTITION BY article_id ORDER BY quarantined_at DESC) = 1
        ) TO '{QUARANTINE_NEWS_PQ.as_posix()}' (FORMAT 'PARQUET', COMPRESSION 'ZSTD')
        """
        con.execute(quarantine_export_sql)
        q_cnt = con.execute(f"SELECT count(*) FROM read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}')").fetchone()[0]
        print(f"[+] Quarantined noise articles: {q_cnt} rows saved to {QUARANTINE_NEWS_PQ.name}")

        # 5b. Purge quarantined articles from Silver Enriched & Ticker Mentions (Zero Quarantine Leakage Invariant)
        tmp_enriched = SILVER_ENRICHED_PQ.with_suffix(".clean.parquet")
        con.execute(
            f"""
            COPY (
                SELECT s.*
                FROM read_parquet('{SILVER_ENRICHED_PQ.as_posix()}') s
                LEFT JOIN read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}') q
                  ON CAST(s.article_id AS VARCHAR) = COALESCE(TRY_CAST(q.article_id AS VARCHAR), '')
                WHERE q.article_id IS NULL
            ) TO '{tmp_enriched.as_posix()}' (FORMAT 'PARQUET', COMPRESSION 'ZSTD')
            """
        )
        tmp_enriched.replace(SILVER_ENRICHED_PQ)

        tmp_mentions = SILVER_MENTIONS_PQ.with_suffix(".clean.parquet")
        con.execute(
            f"""
            COPY (
                SELECT m.*
                FROM read_parquet('{SILVER_MENTIONS_PQ.as_posix()}') m
                LEFT JOIN read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}') q
                  ON CAST(m.article_id AS VARCHAR) = COALESCE(TRY_CAST(q.article_id AS VARCHAR), '')
                WHERE q.article_id IS NULL
            ) TO '{tmp_mentions.as_posix()}' (FORMAT 'PARQUET', COMPRESSION 'ZSTD')
            """
        )
        tmp_mentions.replace(SILVER_MENTIONS_PQ)

        # 6. Xuất Gold Fact News Signals (Strict Anti-Join với Quarantine)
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
                    c.published_date AS date_id,
                    c.summary,
                    c.summary AS content,
                    c.url,
                    c.source_domain,
                    c.image_url,
                    c.stream_type,
                    c.salience_score,
                    c.is_quant_relevant,
                    c.sentiment_score,
                    c.sentiment_label,
                    c.sentiment_confidence,
                    ROW_NUMBER() OVER(PARTITION BY c.article_id, c.symbol ORDER BY c.salience_score DESC) as rn
                FROM categorized_news c
                LEFT JOIN read_parquet('{QUARANTINE_NEWS_PQ.as_posix()}') q
                  ON CAST(c.article_id AS VARCHAR) = CAST(q.article_id AS VARCHAR)
                WHERE c.is_noise = 0
                  AND q.article_id IS NULL
                  AND c.symbol IS NOT NULL AND c.symbol != ''
                  AND c.url IS NOT NULL AND LOWER(TRIM(CAST(c.url AS VARCHAR))) LIKE 'http%'
            )
            SELECT 
                article_id,
                symbol,
                inferred_tickers,
                banking_topic_code,
                title,
                published_time,
                date_id,
                summary,
                content,
                url,
                source_domain,
                image_url,
                stream_type,
                salience_score,
                is_quant_relevant,
                sentiment_score,
                sentiment_label,
                sentiment_confidence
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

    # Sync materialized Parquets into DuckDB catalog if unlocked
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


if __name__ == "__main__":
    run_news_curation()
