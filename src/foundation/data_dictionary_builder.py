"""
src/foundation/data_dictionary_builder.py
=========================================
Automated Data Dictionary & Governance Metadata Builder for Banking Lakehouse.
Generates:
1. `meta_data_dictionary.parquet`: Complete business definitions, formulas, units, classifications for 100% of columns.
2. `meta_data_sources.parquet`: Canonical registry of data vendors and ingestion protocols.
3. `meta_data_sla.parquet`: Data freshness SLA rules per Circular 96/2020/TT-BTC & trading regulations.
"""
from __future__ import annotations

import datetime
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from config.paths import (
    CATALOG_ADMIN_META_DIR,
    META_DATA_DICTIONARY_PARQUET,
    META_DATA_SOURCES_PARQUET,
    META_DATA_SLA_PARQUET,
    DUCKDB_LAKEHOUSE_PATH,
    LAKEHOUSE_DATA_ROOT,
)

# Comprehensive Domain Glossary & Metadata Enrichment Dictionary
DOMAIN_DICTIONARY: Dict[str, Dict[str, str]] = {
    # CAMELS & Banking Financial Metrics
    "nim": {
        "name_vi": "Tỷ lệ thu nhập lãi thuần (Net Interest Margin)",
        "desc_vi": "Đo lường mức chênh lệch giữa thu nhập từ lãi và chi phí trả lãi của ngân hàng so với tổng tài sản sinh lời bình quân.",
        "formula": "(Thu nhập lãi thuần lũy kế 4 quý / Tổng tài sản sinh lời bình quân) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "casa_ratio": {
        "name_vi": "Tỷ lệ tiền gửi không kỳ hạn (CASA)",
        "desc_vi": "Tỷ trọng tiền gửi không kỳ hạn trên tổng tiền gửi của khách hàng, phản ánh lợi thế chi phí vốn rẻ.",
        "formula": "(Tiền gửi không kỳ hạn / Tổng tiền gửi khách hàng) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "npl_ratio": {
        "name_vi": "Tỷ lệ nợ xấu (Non-Performing Loans)",
        "desc_vi": "Tỷ lệ nợ nhóm 3, 4, 5 trên tổng dư nợ cho vay khách hàng theo chuẩn phân loại nợ của NHNN.",
        "formula": "((Nợ dưới tiêu chuẩn + Nợ nghi ngờ + Nợ có khả năng mất vốn) / Tổng dư nợ cho vay) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "cir": {
        "name_vi": "Tỷ lệ chi phí trên thu nhập (Cost-to-Income Ratio)",
        "desc_vi": "Đo lường hiệu quả quản lý chi phí hoạt động của ngân hàng.",
        "formula": "(Chi phí hoạt động / Tổng thu nhập hoạt động) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "car": {
        "name_vi": "Tỷ lệ an toàn vốn (Capital Adequacy Ratio)",
        "desc_vi": "Hệ số an toàn vốn theo quy định của Thông tư 41/2016/TT-NHNN (chuẩn Basel II).",
        "formula": "(Vốn tự có / Tổng tài sản có rủi ro) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "llr": {
        "name_vi": "Tỷ lệ bao phủ nợ xấu (Loan Loss Reserve Ratio)",
        "desc_vi": "Đo lường mức độ dự phòng rủi ro cho vay mà ngân hàng trích lập so với quy mô nợ xấu.",
        "formula": "(Số dư dự phòng rủi ro cho vay / Tổng nợ xấu) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "roe": {
        "name_vi": "Tỷ suất sinh lời trên vốn chủ sở hữu (ROE)",
        "desc_vi": "Đo lường khả năng sinh lời trên mỗi đồng vốn chủ sở hữu của cổ đông ngân hàng.",
        "formula": "(Lợi nhuận sau thuế lũy kế 4 quý / Vốn chủ sở hữu bình quân) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "roa": {
        "name_vi": "Tỷ suất sinh lời trên tổng tài sản (ROA)",
        "desc_vi": "Đo lường hiệu quả sử dụng toàn bộ tài sản để tạo ra lợi nhuận của ngân hàng.",
        "formula": "(Lợi nhuận sau thuế lũy kế 4 quý / Tổng tài sản bình quân) * 100",
        "unit": "PERCENT",
        "class": "PUBLIC",
    },
    "pe": {
        "name_vi": "Hệ số giá trên thu nhập mỗi cổ phần (P/E)",
        "desc_vi": "Hệ số định giá so sánh giá thị trường hiện tại với lợi nhuận trên mỗi cổ phiếu 4 quý gần nhất.",
        "formula": "Thị giá cổ phiếu / Thu nhập mỗi cổ phần (EPS)",
        "unit": "RATIO",
        "class": "PUBLIC",
    },
    "pb": {
        "name_vi": "Hệ số giá trên giá trị sổ sách (P/B)",
        "desc_vi": "Hệ số định giá so sánh giá trị thị trường cổ phiếu với giá trị sổ sách của ngân hàng.",
        "formula": "Thị giá cổ phiếu / Giá trị sổ sách mỗi cổ phần (BVPS)",
        "unit": "RATIO",
        "class": "PUBLIC",
    },
    "eps": {
        "name_vi": "Thu nhập trên mỗi cổ phần (EPS)",
        "desc_vi": "Lợi nhuận ròng phân bổ cho mỗi cổ phần đang lưu hành của ngân hàng trong 4 quý gần nhất.",
        "formula": "Lợi nhuận sau thuế cổ đông mẹ / Số lượng cổ phiếu lưu hành bình quân",
        "unit": "VND",
        "class": "PUBLIC",
    },
    "bvps": {
        "name_vi": "Giá trị sổ sách mỗi cổ phần (BVPS)",
        "desc_vi": "Giá trị tài sản ròng thuộc sở hữu của cổ đông trên mỗi cổ phần đang lưu hành.",
        "formula": "Vốn chủ sở hữu / Số lượng cổ phiếu đang lưu hành",
        "unit": "VND",
        "class": "PUBLIC",
    },
    # Universal Provenance & Envelope
    "ingestion_id": {
        "name_vi": "Mã định danh duy nhất mẻ nạp (UUID v4)",
        "desc_vi": "Chuỗi UUID v4 sinh ngẫu nhiên khi bản ghi được thu thập từ nguồn bên ngoài.",
        "formula": "UUIDv4()",
        "unit": "UUID",
        "class": "INTERNAL",
    },
    "dedup_key": {
        "name_vi": "Khóa tự nhiên chống trùng lặp (SHA-256)",
        "desc_vi": "Mã băm SHA-256 tính toán từ các trường tự nhiên của bản ghi để đảm bảo tính bất biến và idempotent.",
        "formula": "SHA256(canonical_natural_keys)",
        "unit": "HASH_SHA256",
        "class": "INTERNAL",
    },
    "batch_id": {
        "name_vi": "Mã định danh phiên chạy pipeline",
        "desc_vi": "Mã định danh phiên thực thi ingestion/curation phục vụ truy vết và rollback khi xảy ra lỗi.",
        "formula": "BATCH_YYYYMMDD_SESSION",
        "unit": "TEXT",
        "class": "INTERNAL",
    },
    "ingested_by": {
        "name_vi": "Danh tính người/worker thu thập",
        "desc_vi": "Tên agent, crawler daemon, worker host hoặc cron task thực thi tác vụ nạp dữ liệu.",
        "formula": "worker_identity_str",
        "unit": "TEXT",
        "class": "INTERNAL",
    },
    "schema_version": {
        "name_vi": "Phiên bản hợp đồng lược đồ",
        "desc_vi": "Phiên bản SemVer của hợp đồng dữ liệu tại thời điểm thu thập (ví dụ: v1.0, v2.0).",
        "formula": "semver_str",
        "unit": "TEXT",
        "class": "INTERNAL",
    },
    "execution_host": {
        "name_vi": "Máy chủ/Container thực thi",
        "desc_vi": "Hostname hoặc container ID nơi tiến trình thu thập và xử lý hoạt động.",
        "formula": "os.uname().nodename",
        "unit": "TEXT",
        "class": "INTERNAL",
    },
    "source_name": {
        "name_vi": "Tên nhà cung cấp nguồn dữ liệu",
        "desc_vi": "Tên nhà cung cấp chính thức (VD: CAFEF, VIETSTOCK, SSI_IBOARD, SBV).",
        "formula": "vendor_name",
        "unit": "TEXT",
        "class": "PUBLIC",
    },
    "source_url": {
        "name_vi": "Đường dẫn URL / API gốc",
        "desc_vi": "URL chính xác hoặc API endpoint nơi dữ liệu được tải về.",
        "formula": "canonical_url",
        "unit": "URL",
        "class": "PUBLIC",
    },
    "ingested_at": {
        "name_vi": "Thời điểm nạp dữ liệu (UTC)",
        "desc_vi": "Mốc thời gian theo định dạng ISO-8601 UTC khi bản ghi được lưu trữ vào tầng Bronze thô.",
        "formula": "datetime.now(timezone.utc)",
        "unit": "TIMESTAMP_UTC",
        "class": "INTERNAL",
    },
    "raw_storage_path": {
        "name_vi": "Đường dẫn lưu trữ vật lý thô",
        "desc_vi": "Đường dẫn tương đối tới tệp nhị phân hoặc Parquet trong kho lưu trữ dữ liệu.",
        "formula": "relative_path",
        "unit": "PATH",
        "class": "INTERNAL",
    },
    "checksum_md5": {
        "name_vi": "Mã kiểm tra toàn vẹn MD5",
        "desc_vi": "Mã băm MD5 32 ký tự để kiểm tra tính toàn vẹn của tệp hoặc payload thô ban đầu.",
        "formula": "MD5(payload)",
        "unit": "HASH_MD5",
        "class": "INTERNAL",
    },
    "http_status": {
        "name_vi": "Mã phản hồi HTTP",
        "desc_vi": "Mã trạng thái HTTP trả về khi thực hiện request thu thập dữ liệu (200, 206, 304).",
        "formula": "response.status_code",
        "unit": "COUNT",
        "class": "INTERNAL",
    },
    # Common Market & Stock Fields
    "ticker": {
        "name_vi": "Mã chứng khoán ngân hàng",
        "desc_vi": "Mã cổ phiếu của ngân hàng thương mại niêm yết trên HOSE, HNX hoặc UPCoM (3 ký tự).",
        "formula": "bank_symbol",
        "unit": "TEXT",
        "class": "PUBLIC",
    },
    "open_raw": {
        "name_vi": "Giá mở cửa thô",
        "desc_vi": "Giá khớp lệnh đầu tiên trong phiên giao dịch của cổ phiếu ngân hàng.",
        "formula": "open_price",
        "unit": "VND",
        "class": "PUBLIC",
    },
    "high_raw": {
        "name_vi": "Giá cao nhất thô",
        "desc_vi": "Mức giá cao nhất được khớp trong phiên giao dịch.",
        "formula": "high_price",
        "unit": "VND",
        "class": "PUBLIC",
    },
    "low_raw": {
        "name_vi": "Giá thấp nhất thô",
        "desc_vi": "Mức giá thấp nhất được khớp trong phiên giao dịch.",
        "formula": "low_price",
        "unit": "VND",
        "class": "PUBLIC",
    },
    "close_raw": {
        "name_vi": "Giá đóng cửa thô",
        "desc_vi": "Mức giá đóng cửa chính thức của phiên giao dịch.",
        "formula": "close_price",
        "unit": "VND",
        "class": "PUBLIC",
    },
    "volume_raw": {
        "name_vi": "Khối lượng khớp lệnh thô",
        "desc_vi": "Tổng số lượng cổ phiếu ngân hàng được khớp lệnh thành công trong phiên.",
        "formula": "total_volume",
        "unit": "SHARES",
        "class": "PUBLIC",
    },
    "trading_date": {
        "name_vi": "Ngày giao dịch",
        "desc_vi": "Ngày diễn ra phiên giao dịch chứng khoán theo lịch làm việc của các Sở giao dịch.",
        "formula": "date_yyyy_mm_dd",
        "unit": "DATE",
        "class": "PUBLIC",
    },
}


def build_meta_data_dictionary() -> pa.Table:
    """Scan DuckDB information schema and build meta_data_dictionary table."""
    con = duckdb.connect(str(DUCKDB_LAKEHOUSE_PATH), read_only=True)
    try:
        query = """
            SELECT 
                table_schema, 
                table_name, 
                column_name, 
                data_type, 
                is_nullable,
                ordinal_position
            FROM information_schema.columns
            WHERE table_schema IN ('mdm', 'bronze', 'silver', 'quarantine', 'gold')
            ORDER BY table_schema, table_name, ordinal_position;
        """
        rows = con.execute(query).fetchall()
    finally:
        con.close()

    dict_rows = []
    for r in rows:
        schema_name, tbl_name, col_name, dtype, is_null_str, _ = r
        col_lower = col_name.lower()
        info = DOMAIN_DICTIONARY.get(col_lower, {})

        name_vi = info.get("name_vi", col_name.replace("_", " ").title())
        desc_vi = info.get(
            "desc_vi",
            f"Trường dữ liệu {col_name} thuộc bảng {schema_name}.{tbl_name} trên Banking Lakehouse."
        )
        formula = info.get("formula", "Trực tiếp từ nguồn dữ liệu (Direct ingestion)")
        unit = info.get("unit", "TEXT" if "VARCHAR" in dtype.upper() else "NUMBER")
        classification = info.get("class", "INTERNAL" if col_lower.startswith("_") else "PUBLIC")
        
        # Determine source layer
        if schema_name == "mdm":
            source_layer = "MDM_REFERENCE"
        elif schema_name == "bronze":
            source_layer = "BRONZE_ENVELOPE" if col_lower in (
                "ingestion_id", "dedup_key", "batch_id", "ingested_by", "schema_version",
                "source_name", "source_url", "ingested_at", "checksum_md5", "http_status"
            ) else "SOURCE_RAW"
        elif schema_name == "silver":
            source_layer = "SILVER_CURATED"
        elif schema_name == "quarantine":
            source_layer = "DEAD_LETTER_QUARANTINE"
        elif schema_name == "gold":
            source_layer = "GOLD_ANALYTICS"
        else:
            source_layer = "GENERAL"

        dict_rows.append({
            "table_schema": schema_name,
            "table_name": tbl_name,
            "column_name": col_name,
            "data_type": dtype,
            "is_nullable": (is_null_str == "YES"),
            "business_name_vi": name_vi,
            "business_description_vi": desc_vi,
            "calculation_formula": formula,
            "unit_of_measure": unit,
            "classification": classification,
            "source_layer": source_layer,
            "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        })

    schema = pa.schema([
        ("table_schema", pa.string()),
        ("table_name", pa.string()),
        ("column_name", pa.string()),
        ("data_type", pa.string()),
        ("is_nullable", pa.bool_()),
        ("business_name_vi", pa.string()),
        ("business_description_vi", pa.string()),
        ("calculation_formula", pa.string()),
        ("unit_of_measure", pa.string()),
        ("classification", pa.string()),
        ("source_layer", pa.string()),
        ("updated_at", pa.string()),
    ])

    return pa.Table.from_pylist(dict_rows, schema=schema)


def build_meta_data_sources() -> pa.Table:
    """Build canonical registry of external data sources."""
    sources = [
        {
            "source_id": "SRC_CAFEF_API",
            "source_name": "CafeF Financial Portal",
            "protocol": "HTTPS_REST",
            "domain": "MARKET_AND_NEWS",
            "base_url": "https://cafef.vn",
            "update_frequency": "REALTIME_1M",
            "sla_deadline_utc": "09:30:00Z",
            "data_owner": "Market Ingestion Team",
            "description": "Cổng thông tin tài chính và dữ liệu giá chứng khoán niêm yết các ngân hàng",
        },
        {
            "source_id": "SRC_VIETSTOCK_BCTC",
            "source_name": "Vietstock Finance Database",
            "protocol": "HTTPS_REST",
            "domain": "FINANCIAL_STATEMENTS",
            "base_url": "https://finance.vietstock.vn",
            "update_frequency": "QUARTERLY",
            "sla_deadline_utc": "11:00:00Z",
            "data_owner": "Fundamental Analysis Team",
            "description": "Cơ sở dữ liệu báo cáo tài chính kiểm toán và soát xét của 27 ngân hàng",
        },
        {
            "source_id": "SRC_SSI_IBOARD",
            "source_name": "SSI iBoard Trading Engine",
            "protocol": "WEBSOCKET_REST",
            "domain": "ORDER_BOOK_AND_BARS",
            "base_url": "https://iboard.ssi.com.vn",
            "update_frequency": "REALTIME",
            "sla_deadline_utc": "09:00:00Z",
            "data_owner": "Algorithmic Trading Team",
            "description": "Dữ liệu khớp lệnh trực tiếp và nến giá lịch sử chuẩn HOSE/HNX/UPCoM",
        },
        {
            "source_id": "SRC_SBV_OFFICIAL",
            "source_name": "Ngân hàng Nhà nước Việt Nam (SBV)",
            "protocol": "HTTPS_OFFICIAL",
            "domain": "MACRO_AND_POLICY",
            "base_url": "https://sbv.gov.vn",
            "update_frequency": "MONTHLY",
            "sla_deadline_utc": "17:00:00Z",
            "data_owner": "Macro Research Team",
            "description": "Thông tư, tỷ giá trung tâm, lãi suất điều hành và thống kê tiền tệ quốc gia",
        },
        {
            "source_id": "SRC_HOSE_EXCHANGE",
            "source_name": "Sở Giao dịch Chứng khoán TP.HCM",
            "protocol": "HTTPS_OFFICIAL",
            "domain": "OFFICIAL_FILINGS",
            "base_url": "https://hsx.vn",
            "update_frequency": "DAILY",
            "sla_deadline_utc": "10:30:00Z",
            "data_owner": "Compliance & Governance Team",
            "description": "Kênh công bố thông tin chính thức của các ngân hàng niêm yết sàn HOSE",
        },
    ]

    schema = pa.schema([
        ("source_id", pa.string()),
        ("source_name", pa.string()),
        ("protocol", pa.string()),
        ("domain", pa.string()),
        ("base_url", pa.string()),
        ("update_frequency", pa.string()),
        ("sla_deadline_utc", pa.string()),
        ("data_owner", pa.string()),
        ("description", pa.string()),
    ])

    return pa.Table.from_pylist(sources, schema=schema)


def build_meta_data_sla() -> pa.Table:
    """Build SLA Freshness and Quality Contracts per Circular 96/2020/TT-BTC."""
    sla_records = [
        {
            "dataset_name": "bronze_market_bars",
            "table_schema": "bronze",
            "frequency": "DAILY",
            "expected_update_time_utc": "09:30:00Z",
            "max_delay_hours": 2.0,
            "legal_basis": "Quy chế giao dịch Sở GDCK Việt Nam",
            "alert_channel": "TELEGRAM_ALERTS",
            "is_enforced": True,
        },
        {
            "dataset_name": "silver_financial_statements_std",
            "table_schema": "silver",
            "frequency": "QUARTERLY",
            "expected_update_time_utc": "17:00:00Z",
            "max_delay_hours": 720.0,
            "legal_basis": "Thông tư 96/2020/TT-BTC về công bố thông tin trên TTCK (30 ngày sau quý)",
            "alert_channel": "TELEGRAM_ALERTS",
            "is_enforced": True,
        },
        {
            "dataset_name": "silver_news_articles_enriched",
            "table_schema": "silver",
            "frequency": "HOURLY",
            "expected_update_time_utc": "00:00:00Z",
            "max_delay_hours": 1.0,
            "legal_basis": "Giám sát thông tin bất thường theo Luật Chứng khoán 2019",
            "alert_channel": "OPS_CONTROL_DASHBOARD",
            "is_enforced": True,
        },
        {
            "dataset_name": "gold_fact_camels_ratios",
            "table_schema": "gold",
            "frequency": "QUARTERLY",
            "expected_update_time_utc": "23:59:59Z",
            "max_delay_hours": 744.0,
            "legal_basis": "Chuẩn mực an toàn vốn Basel II & Thông tư 41/2016/TT-NHNN",
            "alert_channel": "TELEGRAM_ALERTS",
            "is_enforced": True,
        },
    ]

    schema = pa.schema([
        ("dataset_name", pa.string()),
        ("table_schema", pa.string()),
        ("frequency", pa.string()),
        ("expected_update_time_utc", pa.string()),
        ("max_delay_hours", pa.float64()),
        ("legal_basis", pa.string()),
        ("alert_channel", pa.string()),
        ("is_enforced", pa.bool_()),
    ])

    return pa.Table.from_pylist(sla_records, schema=schema)


def materialize_all_governance_metadata():
    """Materialize all metadata tables to Parquet at _catalog_and_state/admin_meta/."""
    CATALOG_ADMIN_META_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Meta Data Dictionary
    tbl_dict = build_meta_data_dictionary()
    pq.write_table(tbl_dict, str(META_DATA_DICTIONARY_PARQUET), compression="ZSTD")
    print(f"Materialized {len(tbl_dict)} columns into {META_DATA_DICTIONARY_PARQUET}")

    # 2. Meta Data Sources
    tbl_src = build_meta_data_sources()
    pq.write_table(tbl_src, str(META_DATA_SOURCES_PARQUET), compression="ZSTD")
    print(f"Materialized {len(tbl_src)} sources into {META_DATA_SOURCES_PARQUET}")

    # 3. Meta Data SLA
    tbl_sla = build_meta_data_sla()
    pq.write_table(tbl_sla, str(META_DATA_SLA_PARQUET), compression="ZSTD")
    print(f"Materialized {len(tbl_sla)} SLA rules into {META_DATA_SLA_PARQUET}")


if __name__ == "__main__":
    materialize_all_governance_metadata()
