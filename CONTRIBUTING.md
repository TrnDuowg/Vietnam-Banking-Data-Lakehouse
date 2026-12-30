# HƯỚNG DẪN QUẢN TRỊ MÃ NGUỒN & QUY CHUẨN ĐÓNG GÓP (CONTRIBUTING.md)
## ĐỒ ÁN 2: HỆ THỐNG DATA LAKEHOUSE DỮ LIỆU CHỨNG KHOÁN NGÂN HÀNG VIỆT NAM

> Tài liệu này hướng dẫn quy trình phát triển, quy chuẩn phân nhánh Git, định dạng thông điệp commit và quy trình kiểm thử trước khi bàn giao từng lát cắt kỹ thuật (Slice).

---

## 1. QUY CHUẨN PHÂN NHÁNH GIT (BRANCHING STRATEGY)

Dự án áp dụng mô hình phân nhánh chuẩn **Git Flow tinh gọn**:

* `main`: Nhánh ổn định cao nhất (Production-ready). Chỉ chứa các phiên bản đã vượt qua 100% kiểm thử và nghiệm thu hoàn tất một lát cắt lớn (Slice).
* `develop`: Nhánh tích hợp chính. Toàn bộ tính năng mới đều được merge vào đây trước khi release sang `main`.
* `feature/<tên-tính-năng>`: Nhánh phát triển các module độc lập.
  * Ví dụ: `feature/ingest-ticks`, `feature/aho-corasick-ner`, `feature/dollar-bars`, `feature/asof-join`, `feature/streamlit-dashboard`.
* `fix/<tên-lỗi>`: Nhánh sửa lỗi phát sinh.
  * Ví dụ: `fix/lookahead-bias-timestamp`, `fix/iceberg-catalog-lock`.

---

## 2. QUY CHUẨN THÔNG ĐIỆP COMMIT (CONVENTIONAL COMMITS)

Mọi commit bắt buộc phải tuân theo cú pháp:
```
<loại-thay-đổi>(<phạm-vi>): <mô tả ngắn gọn bằng tiếng Anh hoặc tiếng Việt không dấu>
```

### Các loại thay đổi (Commit Types):
| Loại | Mục đích | Ví dụ |
| :--- | :--- | :--- |
| `feat` | Thêm tính năng mới | `feat(quant): implement welford O(1) sliding window algorithm` |
| `fix` | Sửa lỗi hệ thống | `fix(asof-join): prevent future news leaking into closed bars` |
| `test` | Thêm hoặc sửa unit test | `test(nlp): add false-positive test cases for banking ticker NER` |
| `perf` | Tối ưu hóa hiệu năng | `perf(iceberg): enable z-order sorting and zstd compression` |
| `refactor` | Tái cấu trúc code (không đổi logic) | `refactor(spark): extract common spark session factory` |
| `docs` | Viết tài liệu, ADRs, PRD | `docs(adrs): add ADR-002 on dollar bars vs time bars` |
| `ci` | Cấu hình CI, kiểm thử | `ci(github): align CI python version with pyproject.toml` |

---

## 3. CHECKLIST KIỂM SOÁT TRƯỚC KHI MERGE CODE (PRE-MERGE CHECKLIST)

Trước khi merge bất kỳ thay đổi nào từ nhánh `feature/*` vào `develop` hoặc `main`, hãy đảm bảo hoàn thành checklist sau:

- [ ] **Linter & Code Style:** Đã chạy `ruff check .` và không còn lỗi vi phạm style.
- [ ] **Type Checking:** Đã kiểm tra `mypy src/` và không có lỗi kiểu dữ liệu.
- [ ] **Unit Tests:** Đã chạy `pytest tests/unit/` và 100% test cases đều pass (xanh).
- [ ] **Financial Audit (Doubt Check):** Nếu chạm vào module `src/layer3_gold_analytics/point_in_time_asof_join.py`, đã chạy `tests/integration/test_asof_join_leakage.py` để đảm bảo không rò rỉ dữ liệu tương lai.
- [ ] **Secrets & Data:** Đảm bảo không vô tình commit file `.env` hoặc file dữ liệu lớn (`.parquet`, `.csv`, `.pdf`) vào Git.

---

## 4. QUY TRÌNH PHÁT TRIỂN 1 LÁT CẮT KỸ THUẬT (DEVELOPMENT LOOP)

```
1. Tạo nhánh:       git checkout -b feature/ten-tinh-nang develop
2. Viết Test trước: Tạo file test trong tests/unit/ (Red)
3. Cài đặt Logic:   Viết code tương ứng trong src/ (Green)
4. Tối ưu:          Refactor code cho sạch, type hints đầy đủ
5. Chạy kiểm tra:   .\run.bat test
6. Commit:          git commit -m "feat(...): ..."
7. Merge:           Merge vào develop sau khi test pass
```
