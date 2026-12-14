"""Động cơ Tính toán Tỷ số Tài chính Ngân hàng Lịch sử theo Quý (2008–2026).

Trích xuất từ 122.611 dòng BCTC thô trong bảng financial_statements:
1. Xoay bảng (Pivot) các chỉ tiêu kế toán cốt lõi:
   - Tổng tài sản có (BS_21c590d125)
   - Vốn chủ sở hữu (BS_1dd052ade7)
   - Cho vay khách hàng (BS_71d1924f81 / BS_c87cc77b51)
   - Tiền gửi khách hàng (BS_44e3331dd6)
   - Dự phòng rủi ro cho vay (BS_ccc2a44531)
   - Thu nhập lãi thuần (IS_b56f30c58a)
   - Lợi nhuận sau thuế (IS_283c5e7416)
   - Lợi nhuận trước thuế (IS_400b58ecce)

2. Tính toán các tỷ số tài chính chuẩn ngành ngân hàng theo quý (hóa năm):
   - ROE (%): (Net Profit * 4 / Equity) * 100
   - ROA (%): (Net Profit * 4 / Total Assets) * 100
   - NIM (%): (Net Interest Income * 4 / Total Assets) * 100
   - LDR (%): (Customer Loans / Customer Deposits) * 100
   - Equity Ratio (%): (Equity / Total Assets) * 100

3. Thiết lập mốc thời gian công bố thực tế (publish_date):
   - Q1: ngày 30/04 cùng năm
   - Q2 (Bán niên): ngày 30/07 cùng năm
   - Q3: ngày 30/10 cùng năm
   - Q4 / Cả năm: ngày 30/03 năm tiếp theo
   Triệt tiêu 100% Lookahead Bias khi ghép nối vào nến giá lịch sử.
"""

import os
import sys
import sqlite3
import duckdb
import pandas as pd
import numpy as np
import logging
from typing import Optional

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)

logger = logging.getLogger("QuarterlyRatios")
from config.paths import SQLITE_OPERATIONAL_PATH, DUCKDB_LAKEHOUSE_PATH
SQLITE_PATH = str(SQLITE_OPERATIONAL_PATH)
DUCKDB_PATH = str(DUCKDB_LAKEHOUSE_PATH)


def extract_quarterly_financial_ratios(sqlite_path: str = SQLITE_PATH) -> pd.DataFrame:
    """Trích xuất và tính toán tỷ số tài chính theo quý cho 27 ngân hàng suốt 19 năm."""
    logger.info("Đang đọc chỉ tiêu kế toán từ financial_statements...")
    conn = sqlite3.connect(sqlite_path)
    
    query = """
        SELECT symbol, period_type, year, quarter, item_code, item_value
        FROM financial_statements
        WHERE item_code IN (
            'BS_21c590d125', 'BS_1dd052ade7', 'BS_71d1924f81', 'BS_c87cc77b51',
            'BS_44e3331dd6', 'BS_80d4cc3e55', 'BS_0fde3876a5', 'BS_46c2b80e12',
            'BS_ccc2a44531', 'IS_b56f30c58a', 'IS_283c5e7416', 'IS_400b58ecce'
        )
    """
    df_raw = pd.read_sql_query(query, conn)
    conn.close()

    if df_raw.empty:
        logger.warning("Không có dữ liệu trong financial_statements!")
        return pd.DataFrame()

    # Chuẩn hóa mã cho vay khách hàng nếu có nhiều mã
    df_raw["item_code"] = df_raw["item_code"].replace("BS_c87cc77b51", "BS_71d1924f81")

    # Xoay bảng (Pivot Table)
    pivot = df_raw.pivot_table(
        index=["symbol", "year", "quarter"],
        columns="item_code",
        values="item_value",
        aggfunc="first"
    ).reset_index()

    # Đổi tên cột chuẩn nghiệp vụ
    rename_map = {
        "BS_21c590d125": "total_assets",
        "BS_1dd052ade7": "equity",
        "BS_71d1924f81": "customer_loans",
        "BS_44e3331dd6": "customer_deposits",
        "BS_80d4cc3e55": "valuable_papers",
        "BS_0fde3876a5": "sbv_deposits",
        "BS_46c2b80e12": "interbank_loans",
        "BS_ccc2a44531": "loan_loss_reserve",
        "IS_b56f30c58a": "net_interest_income",
        "IS_283c5e7416": "net_profit",
        "IS_400b58ecce": "profit_before_tax"
    }
    pivot = pivot.rename(columns=rename_map)

    # Đảm bảo các cột số tồn tại
    for col in rename_map.values():
        if col not in pivot.columns:
            pivot[col] = np.nan
        else:
            pivot[col] = pd.to_numeric(pivot[col], errors="coerce")

    # Xác định Tài sản sinh lãi (Earning Assets) = Cho vay KH + Cho vay/tiền gửi liên ngân hàng + Tiền gửi NHNN
    earning_assets_calc = (
        pivot["customer_loans"].fillna(0) +
        pivot["interbank_loans"].fillna(0) +
        pivot["sbv_deposits"].fillna(0)
    )
    pivot["earning_assets"] = np.where(
        earning_assets_calc > 0,
        earning_assets_calc,
        pivot["total_assets"] * 0.88
    )

    # Tính LDR theo Thông tư 22/2019/TT-NHNN: Mẫu số = Tiền gửi KH + Giấy tờ có giá (CDs/Trái phiếu)
    deposits_and_papers = pivot["customer_deposits"].fillna(0) + pivot["valuable_papers"].fillna(0)
    deposits_pos = pivot["customer_deposits"] > 0
    pivot["ldr"] = np.where(
        deposits_and_papers > 0,
        (pivot["customer_loans"] / deposits_and_papers) * 100.0,
        np.where(deposits_pos, (pivot["customer_loans"] / pivot["customer_deposits"]) * 100.0, np.nan)
    )

    # Đảm bảo điều kiện tài sản và vốn chủ dương
    equity_pos = pivot["equity"] > 0
    assets_pos = pivot["total_assets"] > 0
    pivot["equity_ratio"] = np.where(assets_pos, (pivot["equity"] / pivot["total_assets"]) * 100.0, np.nan)

    # Sắp xếp theo chuỗi thời gian tăng dần để áp dụng Rolling TTM (Trailing Twelve Months)
    pivot = pivot.sort_values(["symbol", "year", "quarter"]).reset_index(drop=True)
    pivot["roe"] = np.nan
    pivot["roa"] = np.nan
    pivot["nim"] = np.nan
    pivot["net_profit_ttm"] = np.nan
    pivot["net_interest_income_ttm"] = np.nan
    pivot["q_count"] = np.nan

    # Báo cáo năm (quarter == 0: đã là lũy kế 12 tháng)
    year_mask = pivot["quarter"] == 0
    if year_mask.any():
        pivot.loc[year_mask & equity_pos, "roe"] = (pivot.loc[year_mask, "net_profit"] / pivot.loc[year_mask, "equity"]) * 100.0
        pivot.loc[year_mask & assets_pos, "roa"] = (pivot.loc[year_mask, "net_profit"] / pivot.loc[year_mask, "total_assets"]) * 100.0
        pivot.loc[year_mask & (pivot["earning_assets"] > 0), "nim"] = (
            pivot.loc[year_mask, "net_interest_income"] / pivot.loc[year_mask, "earning_assets"]
        ) * 100.0
        pivot.loc[year_mask, "net_profit_ttm"] = pivot.loc[year_mask, "net_profit"]
        pivot.loc[year_mask, "net_interest_income_ttm"] = pivot.loc[year_mask, "net_interest_income"]
        pivot.loc[year_mask, "q_count"] = 4

    # Báo cáo quý (quarter > 0): Áp dụng Rolling TTM 4 quý trượt và Bình quân Tài sản / Vốn CSH
    q_mask = pivot["quarter"] > 0
    for sym, idxs in pivot[q_mask].groupby("symbol").groups.items():
        sub = pivot.loc[idxs].sort_values(["year", "quarter"])
        
        # Dòng tiền Flow: TTM 4 quý trượt (chuẩn hóa tỷ lệ nếu cửa sổ khởi đầu có ít hơn 4 quý)
        np_ttm = sub["net_profit"].rolling(4, min_periods=1).apply(lambda s: s.sum() * (4.0 / len(s)))
        nii_ttm = sub["net_interest_income"].rolling(4, min_periods=1).apply(lambda s: s.sum() * (4.0 / len(s)))
        np_ttm_exact = sub["net_profit"].rolling(4, min_periods=4).sum()
        nii_ttm_exact = sub["net_interest_income"].rolling(4, min_periods=4).sum()
        q_cnt = sub["net_profit"].rolling(4, min_periods=1).count()
        
        # Số dư Thời điểm Stock: Bình quân 4 quý trượt
        avg_eq = sub["equity"].rolling(4, min_periods=1).mean()
        avg_ast = sub["total_assets"].rolling(4, min_periods=1).mean()
        avg_ea = sub["earning_assets"].rolling(4, min_periods=1).mean()
        
        roe_calc = np.where(avg_eq > 0, (np_ttm / avg_eq) * 100.0, np.nan)
        roa_calc = np.where(avg_ast > 0, (np_ttm / avg_ast) * 100.0, np.nan)
        nim_calc = np.where(avg_ea > 0, (nii_ttm / avg_ea) * 100.0, np.nan)
        
        pivot.loc[sub.index, "roe"] = roe_calc
        pivot.loc[sub.index, "roa"] = roa_calc
        pivot.loc[sub.index, "nim"] = nim_calc
        pivot.loc[sub.index, "net_profit_ttm"] = np_ttm_exact
        pivot.loc[sub.index, "net_interest_income_ttm"] = nii_ttm_exact
        pivot.loc[sub.index, "q_count"] = q_cnt

    # Thiết lập mốc thời gian công bố Point-in-Time (publish_date)
    def calculate_publish_date(row) -> str:
        y = int(row["year"])
        q = int(row["quarter"])
        if q == 1:
            return f"{y}-04-30 00:00:00"
        elif q == 2:
            # Hạn công bố BCTC bán niên soát xét: 45 ngày (Điều 14 Thông tư 96/2020/TT-BTC)
            return f"{y}-08-15 00:00:00"
        elif q == 3:
            return f"{y}-10-30 00:00:00"
        else:
            # Q4 hoặc Cả năm: công bố vào cuối tháng 3 năm tiếp theo
            return f"{y+1}-03-30 00:00:00"

    pivot["publish_date"] = pivot.apply(calculate_publish_date, axis=1)
    pivot["publish_time"] = pd.to_datetime(pivot["publish_date"])
    
    # Sắp xếp theo thứ tự thời gian tăng dần với quarter làm tie-breaker để đảm bảo tính tất định (100% Deterministic)
    pivot = pivot.sort_values(["symbol", "publish_time", "quarter"]).reset_index(drop=True)
    
    logger.info(f"Đã trích xuất và tính toán {len(pivot):,} bản ghi tỷ số tài chính theo quý.")
    return pivot


def sync_quarterly_ratios_table(
    df_ratios: pd.DataFrame,
    sqlite_path: str = SQLITE_PATH,
    duckdb_path: str = DUCKDB_PATH
):
    """Lưu trữ bảng tỷ số tài chính theo quý vào CSDL SQLite và DuckDB."""
    if df_ratios.empty:
        return

    table_name = "silver_financial_ratios_quarterly"
    logger.info(f"Đang đồng bộ bảng {table_name} vào SQLite...")
    
    conn_sql = sqlite3.connect(sqlite_path)
    cur = conn_sql.cursor()
    cur.execute(f"DROP TABLE IF EXISTS {table_name}")
    
    df_sql = df_ratios.copy()
    if "publish_time" in df_sql.columns:
        df_sql = df_sql.drop(columns=["publish_time"])
        
    df_sql.to_sql(table_name, conn_sql, if_exists="replace", index=False)
    cur.execute(f"CREATE INDEX IF NOT EXISTS idx_qr_sym_pub ON {table_name}(symbol, publish_date)")
    cur.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_slv_ratios_sym_yr_qtr ON {table_name}(symbol, year, quarter)")
    conn_sql.commit()
    conn_sql.close()

    logger.info(f"Đang đồng bộ bảng {table_name} vào DuckDB...")
    con_duck = duckdb.connect(duckdb_path)
    con_duck.execute("CREATE SCHEMA IF NOT EXISTS silver;")
    con_duck.execute("DROP TABLE IF EXISTS silver.silver_financial_ratios_quarterly;")
    con_duck.execute("CREATE TABLE silver.silver_financial_ratios_quarterly AS SELECT * FROM df_sql;")
    con_duck.execute("CREATE OR REPLACE VIEW main.silver_financial_ratios_quarterly AS SELECT * FROM silver.silver_financial_ratios_quarterly;")
    
    # Cập nhật an toàn các cột roe, roa, nim, ldr vào silver.camels_ratios_quarterly mà không xóa bỏ các trường OCR đã trích xuất (car, npl, llr, casa)
    table_exists = con_duck.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='silver' AND table_name='camels_ratios_quarterly'").fetchone()[0] > 0
    if table_exists:
        con_duck.execute("""
            UPDATE silver.camels_ratios_quarterly AS c
            SET roe = u.roe,
                roa = u.roa,
                nim = u.nim,
                ldr = u.ldr
            FROM df_sql AS u
            WHERE c.symbol = u.symbol AND c.year = u.year AND c.quarter = u.quarter;
        """)
    con_duck.execute("CHECKPOINT;")
    con_duck.close()
    
    logger.info(f"Hoàn tất đồng bộ bảng {table_name} ({len(df_ratios):,} dòng).")