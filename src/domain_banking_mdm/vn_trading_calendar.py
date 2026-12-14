"""Vietnamese Stock Market Trading Calendar (HOSE / HNX / UPCoM: 2006–2026).

Populates:
- `data/01_reference_mdm/calendar/mdm_vn_trading_calendar.parquet`
"""

import datetime
from typing import Any, Dict, List, Optional, Set

# Fixed annual Vietnamese public holidays (MM-DD) when HOSE/HNX/UPCoM are closed
_FIXED_VN_HOLIDAYS: Set[str] = {
    "01-01",  # Tết Dương lịch
    "04-30",  # Ngày Giải phóng miền Nam
    "05-01",  # Ngày Quốc tế Lao động
    "09-02",  # Ngày Quốc khánh
}


def is_vn_stock_trading_day(
    d: datetime.date,
    observed_trading_dates: Optional[Set[datetime.date]] = None,
    min_observed: Optional[datetime.date] = None,
    max_observed: Optional[datetime.date] = None,
) -> bool:
    """Return True if date `d` is a valid Vietnamese stock exchange trading day."""
    # Saturday (5) and Sunday (6) are always closed
    if d.weekday() in (5, 6):
        return False

    mm_dd = d.strftime("%m-%d")
    if mm_dd in _FIXED_VN_HOLIDAYS:
        return False

    if observed_trading_dates is not None and len(observed_trading_dates) > 0:
        lo = min_observed or min(observed_trading_dates)
        hi = max_observed or max(observed_trading_dates)
        if lo <= d <= hi:
            return d in observed_trading_dates

    return True


def build_vn_trading_calendar_records(
    start_date: datetime.date = datetime.date(2006, 1, 1),
    end_date: datetime.date = datetime.date(2026, 12, 31),
    observed_trading_dates: Optional[Set[datetime.date]] = None,
) -> List[Dict[str, Any]]:
    """Build the complete calendar dimension table from 2006-01-01 to 2026-12-31."""
    records: List[Dict[str, Any]] = []
    cur = start_date
    one_day = datetime.timedelta(days=1)
    min_obs = min(observed_trading_dates) if observed_trading_dates else None
    max_obs = max(observed_trading_dates) if observed_trading_dates else None

    while cur <= end_date:
        is_wknd = cur.weekday() in (5, 6)
        is_fixed_hol = cur.strftime("%m-%d") in _FIXED_VN_HOLIDAYS
        is_trading = is_vn_stock_trading_day(cur, observed_trading_dates, min_obs, max_obs)

        quarter = (cur.month - 1) // 3 + 1

        if is_wknd:
            session_status = "WEEKEND_CLOSED"
        elif is_fixed_hol or not is_trading:
            session_status = "HOLIDAY_CLOSED"
        else:
            session_status = "OPEN_TRADING_DAY"

        records.append(
            {
                "date_id": cur,
                "year": cur.year,
                "quarter": quarter,
                "month": cur.month,
                "week_of_year": int(cur.strftime("%W")),
                "day_of_month": cur.day,
                "day_of_week_iso": cur.isoweekday(),
                "quarter_label": f"{cur.year}-Q{quarter}",
                "month_label": cur.strftime("%Y-%m"),
                "is_trading_day": 1 if is_trading else 0,
                "is_weekend": 1 if is_wknd else 0,
                "session_status": session_status,
            }
        )
        cur += one_day

    return records
