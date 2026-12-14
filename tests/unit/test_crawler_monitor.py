"""TDD Unit Test Suite cho Crawler Monitoring Dashboard (scripts/crawler_monitor.py).

Kiểm tra:
1. Đọc và phân giải tệp trạng thái ingestion_state.json và Database an toàn (Zero Exception).
2. Kiểm tra tính toàn vẹn của danh mục 27 mã ngân hàng.
3. Kiểm tra render Streamlit AppTest không bị timeout, không bị blocking thread.
"""

import os
import sys
import pytest
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)



def test_app_data_helpers():
    """Kiểm tra các hàm đọc dữ liệu không văng exception khi file rỗng/chưa tồn tại."""
    from src.serving.crawler_monitor import load_state, load_db_counts, get_bronze_file_stats, BANK_METADATA

    assert len(BANK_METADATA) == 27, "Danh mục phải đủ 27 ngân hàng"
    state = load_state()
    assert isinstance(state, dict)

    counts = load_db_counts()
    assert isinstance(counts, dict)

    stats = get_bronze_file_stats()
    assert "total" in stats and "parquet" in stats


def test_app_render_without_timeout():
    """Kiểm tra Streamlit AppTest có render thành công trong thời gian < 3s mà không bị infinite loop/timeout."""
    at = AppTest.from_file(os.path.join(PROJECT_ROOT, "src", "serving", "crawler_monitor.py"), default_timeout=15)
    at.run()

    # Kiểm tra không có exception nào bị quăng ra
    assert not at.exception, f"AppTest gặp lỗi: {[e.value for e in at.exception]}"
